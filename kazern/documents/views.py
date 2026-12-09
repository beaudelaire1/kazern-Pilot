"""Documents du centre : liste, rédaction guidée, aperçu identique au PDF, diffusion, accusés de lecture,
et charte (logos, coordonnées, couleur) réglée depuis le Paramétrage."""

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

from . import services
from .forms import FormulaireCharte, FormulaireDiffusion, FormulaireDocument
from .models import Charte, DocumentCIS
from .nettoyage import nettoyer
from .types import ROLES_LECTEURS, TYPES

Action = EvenementAudit.Action
LIBELLES_ROLES = dict(ROLES_LECTEURS)
# Page d'aperçu autonome (affichée dans un cadre) : aucun script, styles du document, images en ligne.
CSP_APERCU = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; frame-ancestors 'self'; base-uri 'none'"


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
        "lignes": _lignes(document, valeurs),
        "destinataires": destinataires,
        "lecteurs": [LIBELLES_ROLES.get(r, r) for r in document.roles_lecteurs or ()],
        "lecture_concerne": lecture_concerne,
        "date_longue": date_format(document.date_document, "j F Y") if document.date_document else "",
        "projet": document.etat == DocumentCIS.Etat.BROUILLON,
        "mode": mode,
    }


def _rendu_feuille(request, document, *, mode: str) -> str:
    charte = services.charte_de(document.cis)
    return render_to_string("documents/feuille.html", contexte_feuille(document, charte, mode=mode), request=request)


# --- Liste ----------------------------------------------------------------------------------------


@login_required
def index(request):
    cis, centres = choisir_cis(request, None)
    lisibles = services.documents_lisibles(request.user, cis)
    type_choisi = request.GET.get("type", "")
    annee = request.GET.get("annee", "")
    recherche = request.GET.get("q", "").strip()
    annees = sorted({d.date_document.year for d in lisibles}, reverse=True)
    if type_choisi in TYPES:
        lisibles = [d for d in lisibles if d.type == type_choisi]
    if annee.isdigit():
        lisibles = [d for d in lisibles if d.date_document.year == int(annee)]
    if recherche:
        cle = recherche.lower()
        lisibles = [d for d in lisibles if cle in d.objet.lower() or cle in d.reference.lower()]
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
    return render(
        request,
        "documents/index.html",
        {
            "cis": cis,
            "centres": centres,
            "a_lire": list(services.a_lire(request.user)),
            "brouillons": services.brouillons(request.user, cis),
            "lignes": lignes,
            "types": TYPES.values(),
            "type_choisi": type_choisi,
            "annees": annees,
            "annee": annee,
            "recherche": recherche,
            "peut_rediger": bool(services.types_redigeables(request.user, cis)),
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
        return render(
            request, "documents/choix_type.html", {"cis": cis, "centres": centres, "types": types, "extra_get": []}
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
    initial = {"corps": nettoyer(definition.trame)}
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
        {"cis": cis, "centres": [], "definition": definition, "formulaire": formulaire, "document": None},
    )


@login_required
def modifier(request, uid):
    document = _gere(request, uid)
    if document.etat != DocumentCIS.Etat.BROUILLON:
        messages.error(request, "Un document diffusé ne se modifie plus.")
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
        {"cis": document.cis, "definition": document.definition, "formulaire": formulaire, "document": document},
    )


# --- Consultation, aperçu, PDF --------------------------------------------------------------------


@login_required
def document(request, uid):
    document = _lisible(request, uid)
    gestion = services.peut_gerer(request.user, document)
    if document.definition.confidentiel and document.auteur_id != request.user.id:
        journaliser(Action.CONSULTATION, acteur=request.user, objet=document)
    ma_lecture = document.destinataires.filter(utilisateur=request.user).first()
    suivi = []
    if gestion and document.etat != DocumentCIS.Etat.BROUILLON:
        suivi = [
            {"nom": services.nom_affiche(d.utilisateur), "lu_le": d.lu_le}
            for d in document.destinataires.select_related("utilisateur__agent__grade")
        ]
    return render(
        request,
        "documents/document.html",
        {
            "document": document,
            "cis": document.cis,
            "gestion": gestion,
            "peut_diffuser": gestion and services.peut_rediger(request.user, document.type, document.cis),
            "ma_lecture": ma_lecture,
            "suivi": suivi,
            "lus": sum(1 for s in suivi if s["lu_le"]),
            "lecteurs": [LIBELLES_ROLES.get(r, r) for r in document.roles_lecteurs or ()],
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
    if document.etat != DocumentCIS.Etat.BROUILLON:
        messages.info(request, "Ce document est déjà diffusé.")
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
