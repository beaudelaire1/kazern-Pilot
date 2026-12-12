"""Import et export Excel : réservés aux RH et à l'administrateur, bornés à leur périmètre."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.comptes.models import Role
from kazern.comptes.perimetre import a_role, cis_accessibles
from kazern.core.vues import refuser
from kazern.organisation.models import CIS
from kazern.organisation.selectors import sdis_de_l_instance

from . import classeurs, exports
from .imports import IMPORTS, LIBELLES_ACTIONS, Contexte, bilan
from .models import ImportExcel

ROLES = (Role.GESTIONNAIRE_RH, Role.ADMINISTRATEUR)
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _exiger(request):
    if not a_role(request.user, ROLES):
        refuser(request, "import et export réservés aux RH et à l'administrateur")


def _contexte(request) -> Contexte:
    centres = CIS.objects.filter(pk__in=cis_accessibles(request.user, ROLES))
    return Contexte(sdis=sdis_de_l_instance(), utilisateur=request.user, centres={c.code.lower(): c for c in centres})


def _fichier(contenu: bytes, nom: str) -> HttpResponse:
    reponse = HttpResponse(contenu, content_type=XLSX)
    reponse["Content-Disposition"] = f'attachment; filename="{nom}"'
    reponse["Cache-Control"] = "no-store"
    return reponse


@login_required
def index(request):
    _exiger(request)
    return render(
        request,
        "echanges/index.html",
        {
            "imports": IMPORTS.values(),
            "exports": exports.EXPORTS.values(),
            "mois": timezone.localdate().strftime("%Y-%m"),
            "historique": ImportExcel.objects.filter(par=request.user)[:10]
            if not a_role(request.user, [Role.ADMINISTRATEUR])
            else ImportExcel.objects.select_related("par")[:10],
        },
    )


@login_required
def modele(request, cle):
    _exiger(request)
    definition = IMPORTS.get(cle) or _introuvable()
    contenu = classeurs.modele(definition.titre, definition.colonnes, definition.notice)
    return _fichier(contenu, f"modele-import-{cle}.xlsx")


def _introuvable():
    raise Http404("Import inconnu")


@login_required
@require_POST
def deposer(request, cle):
    _exiger(request)
    definition = IMPORTS.get(cle) or _introuvable()
    fichier = request.FILES.get("fichier")
    if fichier is None:
        messages.error(request, "Choisissez un fichier Excel (.xlsx).")
        return redirect("echanges:index")
    if fichier.size > classeurs.TAILLE_MAX:
        messages.error(request, "Fichier trop lourd : 5 Mo au plus.")
        return redirect("echanges:index")
    contenu = fichier.read()
    ctx = _contexte(request)
    try:
        lignes = definition.analyser(classeurs.lire(contenu, definition.colonnes), ctx)
    except ValidationError as erreur:
        messages.error(request, " ".join(erreur.messages))
        return redirect("echanges:index")
    if not lignes:
        messages.error(request, "Aucune ligne à importer dans ce fichier.")
        return redirect("echanges:index")
    import_ = ImportExcel.objects.create(
        sdis=ctx.sdis,
        nature=cle,
        nom_fichier=fichier.name[:200],
        contenu=contenu,
        bilan=bilan(lignes),
        par=request.user,
    )
    return redirect("echanges:apercu", uid=import_.uid)


def _import(request, uid) -> ImportExcel:
    _exiger(request)
    import_ = get_object_or_404(ImportExcel, uid=uid)
    if import_.par_id != request.user.id and not a_role(request.user, [Role.ADMINISTRATEUR]):
        refuser(request, "import d'un autre utilisateur", import_)
    return import_


@login_required
def apercu(request, uid):
    import_ = _import(request, uid)
    definition = IMPORTS[import_.nature]
    return render(
        request,
        "echanges/apercu.html",
        {"import": import_, "definition": definition, "bilan": import_.bilan, "actions": LIBELLES_ACTIONS},
    )


@login_required
@require_POST
def confirmer(request, uid):
    import_ = _import(request, uid)
    if import_.etat != ImportExcel.Etat.ANALYSE:
        messages.info(request, "Cet import a déjà été traité.")
        return redirect("echanges:apercu", uid=import_.uid)
    definition = IMPORTS[import_.nature]
    ctx = _contexte(request)
    # La validation est rejouée : la base a pu changer depuis l'aperçu.
    lignes = definition.analyser(classeurs.lire(bytes(import_.contenu), definition.colonnes), ctx)
    resultat = definition.appliquer(lignes, ctx)
    import_.bilan, import_.etat, import_.contenu = resultat, ImportExcel.Etat.APPLIQUE, None
    import_.applique_le = timezone.now()
    import_.save(update_fields=["bilan", "etat", "contenu", "applique_le"])
    journaliser(
        EvenementAudit.Action.CREATION,
        acteur=request.user,
        objet=import_,
        apres={k: resultat[k] for k in ("crees", "maj", "rejets")} | {"nature": import_.nature},
    )
    messages.success(
        request,
        f"Import appliqué : {resultat['crees']} création(s), {resultat['maj']} mise(s) à jour, {resultat['rejets']} rejet(s).",
    )
    return redirect("echanges:apercu", uid=import_.uid)


@login_required
@require_POST
def abandonner(request, uid):
    import_ = _import(request, uid)
    if import_.etat == ImportExcel.Etat.ANALYSE:
        import_.etat, import_.contenu = ImportExcel.Etat.ABANDONNE, None
        import_.save(update_fields=["etat", "contenu"])
        messages.info(request, "Import abandonné : rien n'a été modifié.")
    return redirect("echanges:index")


@login_required
def exporter(request, cle):
    _exiger(request)
    definition = exports.EXPORTS.get(cle)
    if definition is None:
        raise Http404("Export inconnu")
    ctx = _contexte(request)
    mois = exports.mois_demande(request.GET.get("mois"))
    options = {"utilisateur": request.user} if cle == "personnel" else {}
    entetes, lignes = definition.produire([c.pk for c in ctx.centres.values()], ctx.sdis, mois, **options)
    journaliser(
        EvenementAudit.Action.CONSULTATION,
        acteur=request.user,
        apres={"export": cle, "lignes": len(lignes), "mois": mois.isoformat() if definition.par_mois else None},
    )
    suffixe = f"-{mois:%Y-%m}" if definition.par_mois else f"-{timezone.localdate():%Y-%m-%d}"
    return _fichier(classeurs.ecrire(definition.titre, entetes, lignes), f"kazern-{cle}{suffixe}.xlsx")
