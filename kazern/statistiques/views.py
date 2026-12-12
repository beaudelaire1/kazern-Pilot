"""Module Statistiques (spec P2) : graphiques du centre sur une période commune, export Excel par graphique."""

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import render

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.comptes.models import Role
from kazern.comptes.perimetre import a_role
from kazern.core.vues import choisir_cis
from kazern.echanges import classeurs

from . import donnees

ROLES = (Role.CHEF_GARDE, Role.CHEF_CENTRE, Role.GESTIONNAIRE_RH, Role.ENCADREMENT, Role.ADMINISTRATEUR)
# Les effectifs par aptitude (agrégés, sans détail médical) restent dans le périmètre de la synthèse par grade.
ROLES_APTITUDE = (Role.CHEF_GARDE, Role.CHEF_CENTRE, Role.GESTIONNAIRE_RH, Role.ADMINISTRATEUR)


def _graphiques(request, cis, periode, seulement=None) -> list:
    """Graphiques visibles, dans l'ordre d'affichage. `seulement` : une clé, pour l'export."""
    fabriques = [
        ("effectif-statut", None),
        ("effectif-aptitude", ROLES_APTITUDE),
        ("activite-mensuelle", None),
        ("interventions-tranche", None),
        ("taux-confirmation", None),
        ("taux-verification", None),
        ("disponibilites-creneau", None),
    ]
    voulues = [cle for cle, roles in fabriques if (roles is None or a_role(request.user, roles, cis.pk))]
    if seulement is not None:
        voulues = [cle for cle in voulues if cle == seulement]
    partage = {}

    def agents():
        if "agents" not in partage:
            partage["agents"] = donnees._agents(cis, periode.fin)
        return partage["agents"]

    def interventions():
        if "interventions" not in partage:
            partage["interventions"] = donnees._interventions(cis, periode)
        return partage["interventions"]

    construire = {
        "effectif-statut": lambda: donnees.effectif_par_statut(cis, periode, agents()),
        "effectif-aptitude": lambda: donnees.effectif_par_aptitude(cis, periode, agents()),
        "activite-mensuelle": lambda: donnees.activite_mensuelle(cis, periode, interventions()),
        "interventions-tranche": lambda: donnees.interventions_par_tranche(cis, periode, interventions()),
        "taux-confirmation": lambda: donnees.taux_confirmation(cis, periode),
        "taux-verification": lambda: donnees.taux_verification(cis, periode),
        "disponibilites-creneau": lambda: donnees.disponibilites_par_creneau(cis, periode),
    }
    return [construire[cle]() for cle in voulues]


@login_required
def index(request):
    cis, centres = choisir_cis(request, ROLES)
    periode = donnees.periode_demandee(request.GET)
    contexte = {
        "cis": cis,
        "centres": centres,
        "periode": periode,
        "periodes": donnees.PERIODES,
        "graphiques": _graphiques(request, cis, periode),
        "requete": request.GET.urlencode(),
    }
    return render(request, "statistiques/index.html", contexte)


@login_required
def export(request, cle):
    cis, _ = choisir_cis(request, ROLES)
    periode = donnees.periode_demandee(request.GET)
    graphiques = _graphiques(request, cis, periode, seulement=cle)
    if not graphiques:
        raise Http404("Graphique inconnu")
    g = graphiques[0]
    journaliser(
        EvenementAudit.Action.EXPORT,
        acteur=request.user,
        objet=cis,
        apres={"format": "xlsx", "graphique": cle, "debut": str(periode.debut), "fin": str(periode.fin)},
    )
    contenu = classeurs.ecrire(
        g.titre, g.entetes, g.lignes, notes=[g.titre, g.description, f"Période : {periode.libelle}"]
    )
    reponse = HttpResponse(contenu, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    reponse["Content-Disposition"] = f'attachment; filename="{cle}-{periode.debut:%Y%m%d}-{periode.fin:%Y%m%d}.xlsx"'
    return reponse
