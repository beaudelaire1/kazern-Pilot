"""Écrans de gestion des référentiels : liste, ajout, modification, archivage (spec : paramétrage).

Chaque action est bornée par les rôles du référentiel et par le périmètre (CIS ou SDIS), et
journalisée. Rien n'est détruit quand des données y sont rattachées : on archive.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models.deletion import Collector, ProtectedError, RestrictedError
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.comptes.perimetre import a_role
from kazern.core.vues import choisir_cis, refuser
from kazern.organisation.selectors import sdis_de_l_instance

from .referentiels import PAR_CLE, REFERENTIELS, Contexte, Referentiel, formulaire_pour

Action = EvenementAudit.Action


def _referentiel(cle) -> Referentiel:
    ref = PAR_CLE.get(cle)
    if ref is None:
        raise Http404
    return ref


def _contexte(request, ref: Referentiel):
    """Contrôle rôle + périmètre, puis le contexte (SDIS, et CIS choisi pour un référentiel de centre)."""
    if not a_role(request.user, ref.roles):
        refuser(request, f"paramétrage « {ref.libelle} » réservé")
    if ref.portee == "cis":
        cis, centres = choisir_cis(request, ref.roles)
        return Contexte(sdis=cis.groupement.sdis, cis=cis), centres
    return Contexte(sdis=sdis_de_l_instance()), []


def _suffixe(ctx) -> str:
    return f"?cis={ctx.cis.pk}" if ctx.cis is not None else ""


def _objet(ref, ctx, pk):
    objet = ref.perimetre(ctx).filter(pk=pk).first()
    if objet is None:
        raise Http404
    return objet


def _instantane(ref, objet) -> dict:
    resultat = {}
    for champ in ref.champs:
        valeur = getattr(objet, champ, None)
        if hasattr(valeur, "all"):
            resultat[champ] = sorted(str(v) for v in valeur.all()) if objet.pk else []
        else:
            resultat[champ] = None if valeur is None else str(valeur)
    if ref.archivage:
        resultat[ref.archivage.champ] = str(getattr(objet, ref.archivage.champ))
    return resultat


def donnees_rattachees(objet) -> bool:
    """Vrai si supprimer l'objet emporterait ou toucherait d'autres données."""
    collecteur = Collector(using=objet._state.db or "default")
    try:
        collecteur.collect([objet])
    except (ProtectedError, RestrictedError):
        return True
    for modele, instances in collecteur.data.items():
        if modele._meta.auto_created:
            continue
        if any(not (modele is type(objet) and i.pk == objet.pk) for i in instances):
            return True
    if any(not qs.model._meta.auto_created and qs.exists() for qs in collecteur.fast_deletes):
        return True
    # Liens SET_NULL : la suppression ne détruirait rien mais effacerait la référence dans l'historique.
    for lots in collecteur.field_updates.values():
        for lot in lots:
            if lot.exists() if hasattr(lot, "exists") else lot:
                return True
    return False


@login_required
def index(request):
    groupes: dict[str, list] = {}
    for ref in REFERENTIELS:
        if a_role(request.user, ref.roles):
            groupes.setdefault(ref.groupe, []).append(ref)
    from kazern.documents.services import ROLES_CHARTE

    charte = a_role(request.user, ROLES_CHARTE)
    if not groupes and not charte:
        refuser(request, "paramétrage réservé")
    return render(request, "parametrage/index.html", {"groupes": groupes, "charte_documents": charte})


@login_required
def liste(request, cle):
    ref = _referentiel(cle)
    ctx, centres = _contexte(request, ref)
    archives = request.GET.get("archives") == "1"
    objets = list(ref.perimetre(ctx))
    lignes = [
        {
            "objet": o,
            "valeurs": [fonction(o) for _, fonction in ref.colonnes],
            "actif": ref.actif(o),
            "lien": ref.lien(o) if ref.lien else None,
        }
        for o in objets
    ]
    nb_archives = sum(not ligne["actif"] for ligne in lignes)
    lignes = [ligne for ligne in lignes if ligne["actif"] != archives]
    return render(
        request,
        "parametrage/liste.html",
        {
            "ref": ref,
            "cis": ctx.cis,
            "centres": centres,
            "suffixe": _suffixe(ctx),
            "colonnes": [titre for titre, _ in ref.colonnes],
            "lignes": lignes,
            "archives": archives,
            "nb_archives": nb_archives,
        },
    )


@login_required
def edition(request, cle, pk=None):
    ref = _referentiel(cle)
    ctx, centres = _contexte(request, ref)
    objet = _objet(ref, ctx, pk) if pk is not None else ref.modele()
    avant = _instantane(ref, objet) if pk is not None else None
    # Création depuis la fiche d'un objet parent (sous-liste) : le champ de rattachement est pré-rempli.
    initial = {} if pk is not None else {c: request.GET[c] for c in ref.champs if c in request.GET}
    formulaire = formulaire_pour(ref)(request.POST or None, instance=objet, initial=initial)
    retour = _retour(request)
    if ref.preparer:
        ref.preparer(formulaire, ctx)
    if request.method == "POST" and formulaire.is_valid():
        objet = formulaire.save(commit=False)
        try:
            if ref.rattacher:
                ref.rattacher(objet, ctx)  # peut refuser une valeur (ValidationError par champ)
            # Le formulaire ne voit pas le SDIS ni le CIS : unicité et contraintes revérifiées ici.
            objet.full_clean(exclude=["password"] if hasattr(objet, "password") else None)
        except ValidationError as erreur:
            for champ, erreurs in erreur.message_dict.items():
                formulaire.add_error(champ if champ in formulaire.fields else None, erreurs)
        else:
            with transaction.atomic():
                objet.save()
                formulaire.save_m2m()
                journaliser(
                    Action.MODIFICATION if avant else Action.CREATION,
                    acteur=request.user,
                    objet=objet,
                    avant=avant,
                    apres=_instantane(ref, objet),
                )
            messages.success(request, f"{ref.singulier.capitalize()} enregistré : {objet}.")
            return redirect(retour or reverse("parametrage:liste", args=[ref.cle]) + _suffixe(ctx))
    return render(
        request,
        "parametrage/formulaire.html",
        {
            "ref": ref,
            "cis": ctx.cis,
            "centres": centres,
            "suffixe": _suffixe(ctx),
            "objet": objet if pk is not None else None,
            "formulaire": formulaire,
            "actif": ref.actif(objet) if pk is not None else True,
            "supprimable": pk is not None and not donnees_rattachees(objet),
            "lien": ref.lien(objet) if ref.lien and pk is not None else None,
            "sous_liste": _sous_liste(request, ref, objet, ctx) if pk is not None else None,
            "retour": retour,
        },
    )


def _retour(request) -> str:
    """Page d'où l'on vient (fiche parente), si elle est interne au site."""
    from django.utils.http import url_has_allowed_host_and_scheme

    cible = request.POST.get("retour") or request.GET.get("retour") or ""
    if cible and url_has_allowed_host_and_scheme(cible, {request.get_host()}, require_https=request.is_secure()):
        return cible
    return ""


def _sous_liste(request, ref, objet, ctx):
    """Éléments rattachés (ex. postes d'un type d'engin), modifiables si l'on a les droits du référentiel lié."""
    sous = ref.sous_liste
    if sous is None:
        return None
    lie = PAR_CLE[sous.cle]
    if not a_role(request.user, lie.roles):
        return None
    elements = list(sous.elements(objet))
    return {
        "ref": lie,
        "titre": sous.titre,
        "colonnes": [titre for titre, _ in lie.colonnes],
        "lignes": [{"objet": e, "valeurs": [f(e) for _, f in lie.colonnes]} for e in elements],
        "ajout": f"{reverse('parametrage:nouveau', args=[lie.cle])}?{sous.champ}={objet.pk}",
        "retour": request.get_full_path(),
    }


@login_required
@require_POST
def archiver(request, cle, pk):
    ref = _referentiel(cle)
    ctx, _ = _contexte(request, ref)
    if ref.archivage is None:
        raise Http404
    objet = _objet(ref, ctx, pk)
    avant = _instantane(ref, objet)
    archivage = ref.archivage
    restaurer = not ref.actif(objet)
    if restaurer:
        valeur = archivage.actif
    else:
        valeur = archivage.archive() if callable(archivage.archive) else archivage.archive
    setattr(objet, archivage.champ, valeur)
    if restaurer and ref.rattacher:
        try:  # une réactivation repasse les contrôles de l'enregistrement (ex. chevauchement d'objectifs POJ)
            ref.rattacher(objet, ctx)
        except ValidationError as erreur:
            messages.error(request, " ".join(erreur.messages))
            return redirect(reverse("parametrage:liste", args=[ref.cle]) + _suffixe(ctx))
    objet.save(update_fields=[archivage.champ])
    journaliser(Action.MODIFICATION, acteur=request.user, objet=objet, avant=avant, apres=_instantane(ref, objet))
    libelle = archivage.libelle_restaurer if restaurer else archivage.libelle
    messages.success(request, f"{libelle} : {objet}.")
    return redirect(reverse("parametrage:liste", args=[ref.cle]) + _suffixe(ctx))


@login_required
@require_POST
def supprimer(request, cle, pk):
    ref = _referentiel(cle)
    ctx, _ = _contexte(request, ref)
    objet = _objet(ref, ctx, pk)
    if donnees_rattachees(objet):
        messages.error(
            request,
            f"{objet} est rattaché à des données existantes : il ne peut pas être supprimé"
            + (", archivez-le plutôt." if ref.archivage else "."),
        )
        return redirect(reverse("parametrage:edition", args=[ref.cle, objet.pk]) + _suffixe(ctx))
    avant = _instantane(ref, objet)
    libelle = str(objet)
    journaliser(Action.SUPPRESSION, acteur=request.user, objet=objet, avant=avant)
    objet.delete()
    messages.success(request, f"Supprimé : {libelle}.")
    return redirect(reverse("parametrage:liste", args=[ref.cle]) + _suffixe(ctx))
