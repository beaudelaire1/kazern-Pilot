from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils import timezone

from kazern.comptes.models import Role
from kazern.comptes.perimetre import a_role, cis_accessibles
from kazern.core.vues import refuser
from kazern.organisation.selectors import sdis_de_l_instance
from kazern.personnel.selectors import agents_du_cis

from .eligibilite import A_MAINTENIR, VALIDE, Exigence, etat_competence
from .forms import FormulaireTestEligibilite
from .models import Competence
from .selectors import charger_contextes, charger_regles, evaluer_lot

ROLES_PILOTAGE = (Role.CHEF_CENTRE, Role.REFERENT_FORMATION, Role.GESTIONNAIRE_RH, Role.CHEF_GARDE)


@login_required
def referentiel(request):
    sdis = sdis_de_l_instance()
    competences = Competence.objects.filter(sdis=sdis).prefetch_related("prerequis", "titres_requis")
    return render(request, "competences/referentiel.html", {"competences": competences})


@login_required
def conformite(request):
    """Taux de conformité du centre par compétence (spec 3.4)."""
    if not a_role(request.user, ROLES_PILOTAGE):
        refuser(request, "réservé à l'encadrement du centre")
    sdis = sdis_de_l_instance()
    jour = timezone.localdate()
    agents = list(agents_du_cis(cis_accessibles(request.user, ROLES_PILOTAGE)))
    regles = charger_regles(sdis.id) if sdis else {}
    contextes = charger_contextes([a.id for a in agents])
    lignes = []
    for regle in sorted(regles.values(), key=lambda r: r.libelle):
        detenteurs = [c for c in contextes.values() if regle.id in c.competences]
        if not detenteurs:
            continue
        etats = [etat_competence(c, regle, regles, jour)[0] for c in detenteurs]
        valides = sum(1 for e in etats if e == VALIDE)
        a_maintenir = sum(1 for e in etats if e == A_MAINTENIR)
        lignes.append(
            {
                "regle": regle,
                "detenteurs": len(detenteurs),
                "valides": valides,
                "a_maintenir": a_maintenir,
                "hors_conformite": len(detenteurs) - valides - a_maintenir,
                "taux": round(100 * valides / len(detenteurs)),
            }
        )
    return render(request, "competences/conformite.html", {"lignes": lignes})


@login_required
def tester_eligibilite(request):
    """Interroge le moteur d'éligibilité pour tous les agents du périmètre (spec 3.2)."""
    if not a_role(request.user, ROLES_PILOTAGE):
        refuser(request, "réservé à l'encadrement du centre")
    sdis = sdis_de_l_instance()
    formulaire = FormulaireTestEligibilite(request.GET or None, sdis=sdis)
    resultats = None
    if request.GET and formulaire.is_valid():
        donnees = formulaire.cleaned_data
        exigence = Exigence(
            libelle="Test", competences=tuple(c.id for c in donnees["competences"]), fonction=donnees["fonction"]
        )
        agents = list(agents_du_cis(cis_accessibles(request.user, ROLES_PILOTAGE)))
        verdicts = evaluer_lot(agents, exigence, donnees["debut"], donnees["fin"])
        resultats = sorted(((a, verdicts[a.id]) for a in agents), key=lambda av: (not av[1].eligible, av[0].nom))
    return render(request, "competences/eligibilite.html", {"formulaire": formulaire, "resultats": resultats})
