"""Documents du centre : liste, recherche et classement, modèles à champs de fusion, rédaction guidée,
circuit de validation et de signature, versions figées, pièces jointes, aperçu identique au PDF,
diffusion, accusés de lecture, et charte (logos, coordonnées, couleur) réglée depuis le Paramétrage."""

import copy
import functools

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.utils.formats import date_format
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.core.vues import choisir_cis, refuser

from . import fusion, services
from .forms import (
    FormulaireCharte,
    FormulaireClassement,
    FormulaireDiffusion,
    FormulaireDocument,
    FormulaireModele,
    FormulairePiece,
    FormulaireRenvoi,
    FormulaireValidation,
    classeurs_du_cis,
)
from .models import Charte, DocumentCIS, ModeleDocument, PieceJointe, VersionDocument
from .nettoyage import nettoyer
from .types import ROLES_LECTEURS, TYPES, gabarit

Action = EvenementAudit.Action
LIBELLES_ROLES = dict(ROLES_LECTEURS)
# Page d'aperçu autonome (affichée dans un cadre) : aucun script, styles du document, images en ligne.
CSP_APERCU = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; "
    "frame-ancestors 'self'; base-uri 'none'"
)


def _document(uid) -> DocumentCIS:
    return get_object_or_404(
        DocumentCIS.objects.select_related("cis__groupement__sdis", "agent_concerne", "auteur"), uid=uid
    )


def _lisible(request, uid) -> DocumentCIS:
    document = _document(uid)
    if not services.peut_lire(request.user, document):
        refuser(request, "document hors de vos droits", document)
    return document


def _gere(request, uid) -> DocumentCIS:
    document = _document(uid)
    if not services.peut_gerer(request.user, document):
        refuser(request, "gestion du document réservée", document)
    return document


# --- Mise en page commune à l'aperçu et au PDF ----------------------------------------------------


def _valeur_lisible(champ, brute) -> str:
    if not brute:
        return ""
    if champ.nature == "date":
        jour = parse_date(str(brute))
        return date_format(jour, "j F Y") if jour else str(brute)
    if champ.nature == "dateheure":
        instant = parse_datetime(str(brute))
        return date_format(instant, "l j F Y \\à H\\hi") if instant else str(brute)
    return str(brute)


def _lignes(document, valeurs: dict) -> list[tuple[str, str]]:
    """Bloc d'informations sous le titre, propre à chaque type de document."""
    agent = document.agent_concerne
    nom_agent = f"{agent.grade} {agent.nom.upper()} {agent.prenom}".strip() if agent else ""
    signataire = ", ".join(v for v in (document.signataire, document.qualite_signataire) if v)
    par_type = {
        "note_service": [("Objet", document.objet), ("Date d'application", valeurs.get("application"))],
        "compte_rendu": [
            ("Objet", document.objet),
            ("Date", valeurs.get("date_reunion")),
            ("Lieu", valeurs.get("lieu")),
            ("Participants", valeurs.get("participants")),
        ],
        "rapport": [
            ("De", signataire),
            ("À l'attention de", valeurs.get("a_l_attention")),
            ("Objet", document.objet),
            ("Événement", valeurs.get("evenement")),
        ],
        "convocation": [("Destinataire", nom_agent), ("Objet", document.objet)],
        "remarque": [("Concerne", valeurs.get("concerne")), ("Agent", nom_agent), ("Objet", document.objet)],
        "courrier": [("Objet", document.objet)],
        "attestation": [("Bénéficiaire", valeurs.get("beneficiaire") or nom_agent)],
    }
    return [(libelle, valeur) for libelle, valeur in par_type.get(document.type, []) if valeur]


def contexte_feuille(document: DocumentCIS, charte: Charte, *, mode: str) -> dict:
    definition = document.definition
    if not document.fige:
        # Brouillon ou document soumis : champs de fusion remplacés à l'aperçu, les manques restent visibles.
        document = copy.copy(document)
        document.objet = fusion.remplacer(document.objet, document, html=False, marquer=True)
        document.corps = fusion.remplacer(document.corps, document, html=True, marquer=True)
    valeurs = {c.cle: _valeur_lisible(c, document.champs.get(c.cle)) for c in definition.champs}
    destinataires = []
    lecture_concerne = None
    if document.pk:
        for d in document.destinataires.select_related("utilisateur__agent__grade"):
            destinataires.append(services.nom_affiche(d.utilisateur))
            if document.agent_concerne_id and document.agent_concerne.utilisateur_id == d.utilisateur_id:
                lecture_concerne = d
    return {
        "document": document,
        "definition": definition,
        "charte": charte,
        "valeurs": valeurs,
        "lignes": (lignes := _lignes(document, valeurs)),
        # Gabarits (RF-36) : l'objet est le titre ; la grille porte les autres informations.
        "lignes_sans_objet": [(libelle, valeur) for libelle, valeur in lignes if libelle != "Objet"],
        "infos": dict(lignes),
        "destinataires": destinataires,
        "lecteurs": [LIBELLES_ROLES.get(r, r) for r in document.roles_lecteurs or ()],
        "lecture_concerne": lecture_concerne,
        "date_longue": date_format(document.date_document, "j F Y") if document.date_document else "",
        "projet": not document.fige,
        "signature": services.version_signee(document) if document.pk and document.fige else None,
        "pieces": list(document.pieces.order_by("deposee_le", "pk")) if document.pk else [],
        "mode": mode,
        # RF-36 : gabarit de la nature du document et polices locales (CSP : aucune ressource externe).
        "gabarit": gabarit(document.type),
        "gabarit_modele": f"documents/feuille/gabarits/{gabarit(document.type)}.html",
        "polices": polices_documents(),
    }


@functools.cache
def polices_documents() -> dict[str, str]:
    """Polices livrées avec l'application, en URI data : l'aperçu (CSP font-src data:) et le PDF les lisent."""
    import base64
    from pathlib import Path

    from django.conf import settings

    dossier = Path(settings.BASE_DIR) / "static" / "fonts"
    fichiers = {
        "texte": "inter-latin-wght-normal.woff2",
        "titre": "barlow-condensed-latin-600-normal.woff2",
        "titre_gras": "barlow-condensed-latin-700-normal.woff2",
    }
    polices = {}
    for cle, nom in fichiers.items():
        chemin = dossier / nom
        if chemin.exists():
            polices[cle] = "data:font/woff2;base64," + base64.b64encode(chemin.read_bytes()).decode("ascii")
    return polices


def _rendu_feuille(request, document, *, mode: str) -> str:
    charte = services.charte_de(document.cis)
    return render_to_string("documents/feuille.html", contexte_feuille(document, charte, mode=mode), request=request)


# --- Liste ----------------------------------------------------------------------------------------


@login_required
def index(request):
    cis, centres = choisir_cis(request, None)
    type_choisi = request.GET.get("type", "")
    annee = request.GET.get("annee", "")
    classeur = request.GET.get("classeur", "")
    recherche = request.GET.get("q", "").strip()[:200]
    lisibles = services.documents_lisibles(
        request.user,
        cis,
        type_cle=type_choisi,
        annee=int(annee) if annee.isdigit() else None,
        classeur_id=classeur if classeur == "aucun" or classeur.isdigit() else None,
        recherche=recherche,
    )
    lectures = dict(
        request.user.documents_recus.filter(document__in=[d.pk for d in lisibles]).values_list("document_id", "lu_le")
    )
    gerables = {d.pk for d in lisibles if services.peut_gerer(request.user, d)}
    suivi = {
        pk: (lus, total)
        for pk, lus, total in DocumentCIS.objects.filter(pk__in=gerables)
        .annotate(
            total=Count("destinataires"), lus=Count("destinataires", filter=Q(destinataires__lu_le__isnull=False))
        )
        .values_list("pk", "lus", "total")
    }
    lignes = [
        {
            "document": d,
            "recu": d.pk in lectures,
            "lu_le": lectures.get(d.pk),
            "suivi": suivi.get(d.pk),
        }
        for d in lisibles
    ]
    redigeables = services.types_redigeables(request.user, cis)
    return render(
        request,
        "documents/index.html",
        {
            "cis": cis,
            "centres": centres,
            "a_lire": list(services.a_lire(request.user)),
            "a_valider": services.a_valider(request.user, cis),
            "brouillons": services.brouillons(request.user, cis),
            "lignes": lignes,
            "types": TYPES.values(),
            "type_choisi": type_choisi,
            "annees": services.annees_documents(cis),
            "annee": annee,
            "classeurs": list(classeurs_du_cis(cis)),
            "classeur": classeur,
            "recherche": recherche,
            "filtre": bool(type_choisi or annee or classeur or recherche),
            "peut_rediger": bool(redigeables),
            "extra_get": [],
        },
    )


# --- Rédaction guidée -----------------------------------------------------------------------------


def _signataire_par_defaut(utilisateur) -> str:
    return services.nom_affiche(utilisateur)


@login_required
def nouveau(request):
    cis, centres = choisir_cis(request, services.ROLES_REDACTION)
    types = services.types_redigeables(request.user, cis)
    if not types:
        refuser(request, "rédaction réservée")
    cle = request.GET.get("type") or request.POST.get("type")
    definition = TYPES.get(cle) if cle else None
    if definition is None:
        modeles = {}
        for m in ModeleDocument.objects.filter(cis=cis, actif=True, type__in=[t.cle for t in types]):
            modeles.setdefault(m.type, []).append(m)
        return render(
            request,
            "documents/choix_type.html",
            {
                "cis": cis,
                "centres": centres,
                "types": [(t, modeles.get(t.cle, [])) for t in types],
                "extra_get": [],
            },
        )
    if definition not in types:
        refuser(request, f"rédaction « {definition.libelle} » réservée")
    document = DocumentCIS(
        cis=cis,
        type=definition.cle,
        date_document=timezone.localdate(),
        signataire=_signataire_par_defaut(request.user),
        corps=definition.trame,
    )
    modele_uid = request.GET.get("modele") or request.POST.get("modele")
    if modele_uid:
        modele = ModeleDocument.objects.filter(uid=modele_uid, cis=cis, type=definition.cle, actif=True).first()
        if modele is None:
            refuser(request, "modèle introuvable dans ce centre")
        services.depuis_modele(document, modele)
    initial = {"corps": nettoyer(document.corps), "objet": document.objet, "classeur": document.classeur_id}
    formulaire = FormulaireDocument(
        request.POST or None, instance=document, definition=definition, cis=cis, initial=initial
    )
    if request.method == "POST" and formulaire.is_valid():
        document = formulaire.save(commit=False)
        try:
            services.enregistrer_brouillon(document, request.user)
        except ValidationError as erreur:
            formulaire.add_error(None, erreur)
        else:
            messages.success(request, "Brouillon enregistré. Relisez l'aperçu, puis diffusez-le.")
            return redirect("documents:document", uid=document.uid)
    return render(
        request,
        "documents/redaction.html",
        {
            "cis": cis,
            "centres": [],
            "definition": definition,
            "formulaire": formulaire,
            "document": None,
            "modele": document.modele,
            "champs_fusion": fusion.CHAMPS,
        },
    )


@login_required
def modifier(request, uid):
    document = _gere(request, uid)
    if document.etat != DocumentCIS.Etat.BROUILLON:
        messages.error(request, "Seul un brouillon se modifie. Un document soumis se retire d'abord de la validation.")
        return redirect("documents:document", uid=document.uid)
    formulaire = FormulaireDocument(
        request.POST or None, instance=document, definition=document.definition, cis=document.cis
    )
    if request.method == "POST" and formulaire.is_valid():
        try:
            services.enregistrer_brouillon(formulaire.save(commit=False), request.user)
        except ValidationError as erreur:
            formulaire.add_error(None, erreur)
        else:
            messages.success(request, "Brouillon mis à jour.")
            return redirect("documents:document", uid=document.uid)
    return render(
        request,
        "documents/redaction.html",
        {
            "cis": document.cis,
            "definition": document.definition,
            "formulaire": formulaire,
            "document": document,
            "champs_fusion": fusion.CHAMPS,
        },
    )


# --- Consultation, aperçu, PDF --------------------------------------------------------------------


@login_required
def document(request, uid):
    document = _lisible(request, uid)
    gestion = services.peut_gerer(request.user, document)
    validation = services.peut_valider(request.user, document)
    if document.definition.confidentiel and document.auteur_id != request.user.id:
        journaliser(Action.CONSULTATION, acteur=request.user, objet=document)
    ma_lecture = document.destinataires.filter(utilisateur=request.user).first()
    suivi = []
    if gestion and document.etat in (DocumentCIS.Etat.DIFFUSE, DocumentCIS.Etat.ARCHIVE):
        suivi = [
            {"nom": services.nom_affiche(d.utilisateur), "lu_le": d.lu_le}
            for d in document.destinataires.select_related("utilisateur__agent__grade")
        ]
    brouillon = document.etat == DocumentCIS.Etat.BROUILLON
    return render(
        request,
        "documents/document.html",
        {
            "document": document,
            "cis": document.cis,
            "gestion": gestion,
            "validation": validation,
            "brouillon": brouillon,
            "peut_diffuser": gestion
            and (document.etat == DocumentCIS.Etat.VALIDE or (brouillon and validation))
            and services.peut_rediger(request.user, document.type, document.cis),
            "ma_lecture": ma_lecture,
            "suivi": suivi,
            "lus": sum(1 for s in suivi if s["lu_le"]),
            "lecteurs": [LIBELLES_ROLES.get(r, r) for r in document.roles_lecteurs or ()],
            "pieces": list(document.pieces.select_related("deposee_par").order_by("deposee_le", "pk")),
            "formulaire_piece": FormulairePiece() if gestion and brouillon else None,
            "versions": list(document.versions.select_related("par__agent__grade")) if gestion or validation else [],
            "integre": services.integre(document) if document.fige else None,
            "manquants": fusion.manquants(document) if not document.fige else [],
            "formulaire_validation": FormulaireValidation(initial={"qualite": document.qualite_signataire})
            if validation and document.etat in (DocumentCIS.Etat.SOUMIS, DocumentCIS.Etat.BROUILLON)
            else None,
            "formulaire_renvoi": FormulaireRenvoi()
            if validation and document.etat == DocumentCIS.Etat.SOUMIS
            else None,
            "formulaire_classement": FormulaireClassement(
                cis=document.cis, actuel=document.classeur, initial={"classeur": document.classeur_id}
            )
            if gestion
            else None,
        },
    )


@login_required
@xframe_options_sameorigin
def apercu(request, uid):
    document = _lisible(request, uid)
    reponse = HttpResponse(_rendu_feuille(request, document, mode="ecran"))
    reponse["Content-Security-Policy"] = CSP_APERCU
    return reponse


def _nom_fichier(document) -> str:
    base = document.reference or f"projet-{document.get_type_display()}"
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in base)


@login_required
def pdf(request, uid):
    document = _lisible(request, uid)
    from weasyprint import HTML

    contenu = HTML(string=_rendu_feuille(request, document, mode="pdf")).write_pdf()
    journaliser(Action.EXPORT, acteur=request.user, objet=document, apres={"format": "pdf"})
    reponse = HttpResponse(contenu, content_type="application/pdf")
    reponse["Content-Disposition"] = f'inline; filename="{_nom_fichier(document)}.pdf"'
    return reponse


# --- Diffusion et lectures ------------------------------------------------------------------------


@login_required
def diffuser(request, uid):
    document = _gere(request, uid)
    if not services.peut_rediger(request.user, document.type, document.cis):
        refuser(request, "diffusion réservée", document)
    if document.etat in (DocumentCIS.Etat.DIFFUSE, DocumentCIS.Etat.ARCHIVE):
        messages.info(request, "Ce document est déjà diffusé.")
        return redirect("documents:document", uid=document.uid)
    if document.etat != DocumentCIS.Etat.VALIDE and not (
        document.etat == DocumentCIS.Etat.BROUILLON and services.peut_valider(request.user, document)
    ):
        messages.error(request, "Le document doit d'abord être validé et signé.")
        return redirect("documents:document", uid=document.uid)
    personnes = services.personnes_du_cis(document.cis, elargi=True)
    formulaire = FormulaireDiffusion(
        request.POST or None,
        groupes=[(cle, libelle) for cle, libelle, _ in services.GROUPES],
        personnes=[(str(p.pk), services.nom_affiche(p)) for p in personnes],
        initial={"groupes": ["tous"] if document.type == "note_service" else []},
    )
    if request.method == "POST" and formulaire.is_valid():
        ids = {int(pk) for pk in formulaire.cleaned_data["personnes"]}
        for groupe in formulaire.cleaned_data["groupes"]:
            ids |= services.membres_du_groupe(document.cis, groupe)
        par_id = {p.pk: p for p in personnes}
        choisis = [par_id[i] for i in ids if i in par_id]
        try:
            document = services.diffuser(document, choisis, request.user)
        except ValidationError as erreur:
            formulaire.add_error(None, erreur)
        else:
            nombre = document.destinataires.count()
            messages.success(request, f"{document.reference} diffusé à {nombre} destinataire(s).")
            return redirect("documents:document", uid=document.uid)
    concerne = document.agent_concerne.utilisateur if document.agent_concerne_id else None
    return render(
        request,
        "documents/diffusion.html",
        {
            "document": document,
            "cis": document.cis,
            "formulaire": formulaire,
            "concerne": concerne,
            "concerne_sans_compte": document.agent_concerne_id and concerne is None,
            "lecteurs": [LIBELLES_ROLES.get(r, r) for r in document.roles_lecteurs or ()],
        },
    )


@login_required
@require_POST
def lu(request, uid):
    document = _lisible(request, uid)
    if services.accuser_lecture(document, request.user):
        messages.success(request, "Lecture confirmée.")
    return redirect("documents:document", uid=document.uid)


@login_required
@require_POST
def relancer(request, uid):
    document = _gere(request, uid)
    nombre = services.relancer(document, request.user)
    messages.success(
        request, f"Rappel envoyé à {nombre} personne(s)." if nombre else "Tout le monde a confirmé sa lecture."
    )
    return redirect("documents:document", uid=document.uid)


@login_required
@require_POST
def archiver(request, uid):
    document = _gere(request, uid)
    try:
        services.archiver(document, request.user)
        messages.success(request, f"{document.reference} archivé.")
    except ValidationError as erreur:
        messages.error(request, " ".join(erreur.messages))
    return redirect("documents:document", uid=document.uid)


@login_required
@require_POST
def supprimer(request, uid):
    document = _gere(request, uid)
    cis = document.cis
    try:
        services.supprimer_brouillon(document, request.user)
    except ValidationError as erreur:
        messages.error(request, " ".join(erreur.messages))
        return redirect("documents:document", uid=document.uid)
    messages.success(request, "Brouillon supprimé.")
    return redirect(reverse("documents:index") + f"?cis={cis.pk}")


# --- Circuit de validation et de signature (P7.2) -------------------------------------------------


def _executer(request, document, action, succes: str):
    try:
        action()
    except ValidationError as erreur:
        messages.error(request, " ".join(erreur.messages))
    except PermissionError as erreur:
        refuser(request, str(erreur), document)
    else:
        messages.success(request, succes)
    return redirect("documents:document", uid=document.uid)


@login_required
@require_POST
def soumettre(request, uid):
    document = _gere(request, uid)
    return _executer(
        request,
        document,
        lambda: services.soumettre(document, request.user),
        "Document soumis à validation : les valideurs sont prévenus.",
    )


@login_required
@require_POST
def retirer(request, uid):
    document = _gere(request, uid)
    return _executer(
        request, document, lambda: services.retirer(document, request.user), "Document retiré : il redevient brouillon."
    )


@login_required
@require_POST
def renvoyer(request, uid):
    document = _lisible(request, uid)
    if not services.peut_valider(request.user, document):
        refuser(request, "validation réservée", document)
    formulaire = FormulaireRenvoi(request.POST)
    motif = formulaire.cleaned_data["motif"] if formulaire.is_valid() else ""
    return _executer(
        request,
        document,
        lambda: services.renvoyer(document, request.user, motif),
        "Document renvoyé à son auteur avec votre motif.",
    )


@login_required
@require_POST
def valider(request, uid):
    document = _lisible(request, uid)
    if not services.peut_valider(request.user, document):
        refuser(request, "validation réservée", document)
    formulaire = FormulaireValidation(request.POST)
    qualite = formulaire.cleaned_data["qualite"] if formulaire.is_valid() else ""
    return _executer(
        request,
        document,
        lambda: services.valider(document, request.user, qualite=qualite),
        "Document validé et signé : il est numéroté et ne se modifie plus.",
    )


@login_required
@require_POST
def classer(request, uid):
    document = _gere(request, uid)
    formulaire = FormulaireClassement(request.POST, cis=document.cis, actuel=document.classeur)
    if not formulaire.is_valid():
        messages.error(request, "Classeur inconnu dans ce centre.")
        return redirect("documents:document", uid=document.uid)
    classeur = formulaire.cleaned_data["classeur"]
    return _executer(
        request,
        document,
        lambda: services.classer(document, classeur, request.user),
        f"Classé dans « {classeur} »." if classeur else "Document retiré de son classeur.",
    )


@login_required
def version(request, uid, numero):
    document = _lisible(request, uid)
    if not (services.peut_gerer(request.user, document) or services.peut_valider(request.user, document)):
        refuser(request, "historique des versions réservé", document)
    version = get_object_or_404(VersionDocument.objects.select_related("par"), document=document, numero=numero)
    return render(
        request,
        "documents/version.html",
        {"document": document, "cis": document.cis, "version": version, "contenu": version.contenu},
    )


# --- Pièces jointes (P7.3) -------------------------------------------------------------------------


@login_required
@require_POST
def joindre(request, uid):
    document = _gere(request, uid)
    formulaire = FormulairePiece(request.POST, request.FILES)
    if not formulaire.is_valid():
        messages.error(request, "Choisissez un fichier à joindre.")
        return redirect("documents:document", uid=document.uid)
    fichier = formulaire.cleaned_data["fichier"]
    return _executer(
        request,
        document,
        lambda: services.joindre(document, fichier, request.user),
        f"Pièce jointe ajoutée : {services.nom_de_fichier_sur(fichier.name)}.",
    )


def _piece(request, uid, piece_uid) -> PieceJointe:
    return get_object_or_404(PieceJointe.objects.select_related("document"), uid=piece_uid, document__uid=uid)


@login_required
def piece(request, uid, piece_uid):
    document = _lisible(request, uid)
    piece = _piece(request, uid, piece_uid)
    try:
        contenu = services.lire_piece(piece, request.user)
    except ValidationError as erreur:
        messages.error(request, " ".join(erreur.messages))
        return redirect("documents:document", uid=document.uid)
    reponse = HttpResponse(contenu, content_type=piece.type_mime)
    nom = "".join(c if c.isalnum() or c in "-_." else "_" for c in piece.nom_fichier)
    reponse["Content-Disposition"] = f'attachment; filename="{nom}"'
    reponse["Cache-Control"] = "private, no-store"
    reponse["X-Content-Type-Options"] = "nosniff"
    return reponse


@login_required
@require_POST
def piece_retirer(request, uid, piece_uid):
    document = _gere(request, uid)
    piece = _piece(request, uid, piece_uid)
    return _executer(
        request,
        document,
        lambda: services.retirer_piece(piece, request.user),
        f"Pièce jointe retirée : {piece.nom_fichier}.",
    )


# --- Modèles de documents (P7.1) -----------------------------------------------------------------


@login_required
def modeles(request):
    cis, centres = choisir_cis(request, services.ROLES_REDACTION)
    types = services.types_modeles(request.user, cis)
    if not types:
        refuser(request, "modèles réservés aux rédacteurs")
    cles = [t.cle for t in types]
    liste = list(
        ModeleDocument.objects.filter(cis=cis, type__in=cles)
        .select_related("classeur")
        .annotate(utilisations=Count("documents"))
        .order_by("-actif", "type", "nom")
    )
    return render(
        request,
        "documents/modeles.html",
        {"cis": cis, "centres": centres, "modeles": liste, "extra_get": [], "champs_fusion": fusion.CHAMPS},
    )


def _modele(request, uid) -> ModeleDocument:
    modele = get_object_or_404(ModeleDocument.objects.select_related("cis"), uid=uid)
    if not services.peut_gerer_modele(request.user, modele):
        refuser(request, "modèle hors de vos droits", modele)
    return modele


@login_required
def modele_edition(request, uid=None):
    if uid is None:
        cis, _ = choisir_cis(request, services.ROLES_REDACTION)
        modele = ModeleDocument(cis=cis)
    else:
        modele = _modele(request, uid)
        cis = modele.cis
    types = services.types_modeles(request.user, cis)
    if not types:
        refuser(request, "modèles réservés aux rédacteurs")
    initial = {"type": request.GET.get("type")} if uid is None and request.GET.get("type") in TYPES else {}
    if uid is None and initial:
        initial["corps"] = nettoyer(TYPES[initial["type"]].trame)
    formulaire = FormulaireModele(request.POST or None, instance=modele, types=types, cis=cis, initial=initial)
    if request.method == "POST" and formulaire.is_valid():
        modele = formulaire.save(commit=False)
        try:
            services.enregistrer_modele(modele, request.user)
        except ValidationError as erreur:
            for champ, erreurs in (
                erreur.message_dict.items() if hasattr(erreur, "error_dict") else [(None, erreur.messages)]
            ):
                formulaire.add_error(champ if champ in formulaire.fields else None, erreurs)
        else:
            messages.success(request, f"Modèle enregistré : {modele.nom}.")
            return redirect(reverse("documents:modeles") + f"?cis={cis.pk}")
    return render(
        request,
        "documents/modele.html",
        {"cis": cis, "modele": modele if uid else None, "formulaire": formulaire, "champs_fusion": fusion.CHAMPS},
    )


@login_required
@require_POST
def modele_basculer(request, uid):
    modele = _modele(request, uid)
    services.basculer_modele(modele, request.user)
    messages.success(request, f"Modèle {'réactivé' if modele.actif else 'archivé'} : {modele.nom}.")
    return redirect(reverse("documents:modeles") + f"?cis={modele.cis_id}")


@login_required
@require_POST
def modele_supprimer(request, uid):
    modele = _modele(request, uid)
    try:
        services.supprimer_modele(modele, request.user)
    except ValidationError as erreur:
        messages.error(request, " ".join(erreur.messages))
    else:
        messages.success(request, f"Modèle supprimé : {modele.nom}.")
    return redirect(reverse("documents:modeles") + f"?cis={modele.cis_id}")


# --- Charte du centre (Paramétrage) ---------------------------------------------------------------


@login_required
def charte(request):
    cis, centres = choisir_cis(request, services.ROLES_CHARTE)
    charte = services.charte_de(cis)
    avant = {f: getattr(charte, f) for f in FormulaireCharte.Meta.fields} if charte.pk else None
    formulaire = FormulaireCharte(request.POST or None, request.FILES or None, instance=charte)
    if request.method == "POST" and formulaire.is_valid():
        charte = formulaire.save(commit=False)
        logos = {}
        try:
            for nom in ("logo_pompiers", "logo_cis"):
                if formulaire.cleaned_data.get(f"retirer_{nom}"):
                    setattr(charte, nom, None)
                    logos[nom] = "retiré"
                elif fichier := formulaire.cleaned_data.get(f"fichier_{nom}"):
                    fichier.seek(0)
                    setattr(charte, nom, services.preparer_logo(fichier))
                    logos[nom] = "remplacé"
        except ValidationError as erreur:
            formulaire.add_error(None, erreur)
        else:
            with transaction.atomic():
                charte.save()
                journaliser(
                    Action.MODIFICATION if avant else Action.CREATION,
                    acteur=request.user,
                    objet=charte,
                    avant=avant,
                    apres={f: getattr(charte, f) for f in FormulaireCharte.Meta.fields} | logos,
                )
            messages.success(request, "Charte des documents enregistrée.")
            return redirect(reverse("documents:charte") + f"?cis={cis.pk}")
    return render(
        request,
        "documents/charte.html",
        {"cis": cis, "centres": centres, "charte": charte, "formulaire": formulaire, "extra_get": []},
    )


@login_required
@xframe_options_sameorigin
def charte_apercu(request):
    """Note de service fictive mise en page avec la charte enregistrée du centre."""
    cis, _ = choisir_cis(request, services.ROLES_CHARTE)
    exemple = DocumentCIS(
        cis=cis,
        type="note_service",
        reference=f"{cis.code}-NS-{timezone.localdate().year}-000",
        objet="Exemple de mise en page",
        date_document=timezone.localdate(),
        corps=nettoyer(
            "Ce document montre l'en-tête, les logos, la couleur et le pied de page de vos documents.\n\n"
            "- Les logos sont ceux que vous avez déposés.\n- L'adresse et le téléphone viennent de la charte."
        ),
        champs={"application": timezone.localdate().isoformat()},
        signataire=services.nom_affiche(request.user),
        qualite_signataire="Chef de centre",
        etat=DocumentCIS.Etat.DIFFUSE,
    )
    html = render_to_string(
        "documents/feuille.html", contexte_feuille(exemple, services.charte_de(cis), mode="ecran"), request=request
    )
    reponse = HttpResponse(html)
    reponse["Content-Security-Policy"] = CSP_APERCU
    return reponse
