"""Écran de l'arborescence du matériel (P4) : un type d'engin ou un engin, ses emplacements et son matériel."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from kazern.comptes.perimetre import a_role, acces_verifications, cis_accessibles
from kazern.core.vues import refuser

from . import arborescence as arbo
from .models import Article, Compartiment, Engin, MaterielAttendu, PhotoMateriel, TypeEngin


def _proprietaire(request, genre: str, pk: int):
    if genre == "engin":
        engin = get_object_or_404(Engin.objects.select_related("type", "cis"), pk=pk)
        if engin.cis_id not in _cis_lisibles(request):
            refuser(request, "engin hors périmètre", engin)
        return engin, a_role(request.user, arbo.ROLES_ARBORESCENCE, engin.cis_id)
    if genre == "type":
        type_engin = get_object_or_404(TypeEngin, pk=pk)
        if not _cis_lisibles(request):
            refuser(request, "aucun centre dans le périmètre", type_engin)
        return type_engin, a_role(request.user, arbo.ROLES_ARBORESCENCE)
    raise Http404


def _url(genre, pk, ancre=""):
    return reverse("materiel:arborescence", args=[genre, pk]) + (f"#{ancre}" if ancre else "")


@login_required
def arborescence(request, genre, pk):
    proprietaire, modifiable = _proprietaire(request, genre, pk)
    noeuds = arbo.arbre(proprietaire)
    tous = arbo.aplatir(noeuds)
    archives = Compartiment.objects.filter(**arbo._filtre(proprietaire), actif=False).order_by("libelle")
    sdis = proprietaire.type.sdis_id if genre == "engin" else proprietaire.sdis_id
    contexte = {
        "genre": genre,
        "proprietaire": proprietaire,
        "modifiable": modifiable,
        "noeuds": noeuds,
        "tous": tous,
        "archives": archives,
        "articles": Article.objects.filter(sdis_id=sdis, actif=True).order_by("libelle") if modifiable else [],
        "nb_attendus": sum(len(n.attendus) for n in tous),
        "herite": genre == "engin" and not tous,
        "type_engin": proprietaire.type if genre == "engin" else proprietaire,
    }
    return render(request, "materiel/arborescence.html", contexte)


@login_required
@require_POST
def action(request, genre, pk):
    """Toutes les modifications passent ici : une action nommée, un objet, des droits vérifiés."""
    proprietaire, modifiable = _proprietaire(request, genre, pk)
    if not modifiable:
        refuser(request, "modification de l'arborescence réservée", proprietaire)
    nom = request.POST.get("action", "")
    filtre = arbo._filtre(proprietaire)

    def compartiment(cle="compartiment"):
        valeur = request.POST.get(cle)
        return get_object_or_404(Compartiment, pk=valeur, **filtre) if valeur else None

    def attendu():
        return get_object_or_404(
            MaterielAttendu, pk=request.POST.get("attendu"), **{f"compartiment__{k}": v for k, v in filtre.items()}
        )

    def article():
        valeur = request.POST.get("article")
        return get_object_or_404(Article, pk=valeur, actif=True) if valeur else None

    ancre = ""
    try:
        if nom == "ajouter":
            c = arbo.ajouter_compartiment(
                proprietaire, request.POST.get("libelle", ""), request.user, compartiment("parent")
            )
            ancre, message = f"c{c.pk}", f"Emplacement « {c.libelle} » ajouté."
        elif nom == "renommer":
            c = compartiment()
            arbo.renommer(c, request.POST.get("libelle", ""), request.user)
            ancre, message = f"c{c.pk}", "Emplacement renommé."
        elif nom in ("monter", "descendre"):
            c = compartiment()
            arbo.deplacer(c, -1 if nom == "monter" else 1, request.user)
            ancre, message = f"c{c.pk}", ""
        elif nom == "ranger":
            c = compartiment()
            arbo.changer_parent(c, compartiment("parent"), request.user)
            ancre, message = f"c{c.pk}", "Emplacement déplacé."
        elif nom == "archiver":
            n = arbo.archiver(compartiment(), request.user)
            message = f"{n} emplacement{'s' if n > 1 else ''} archivé{'s' if n > 1 else ''}."
        elif nom == "restaurer":
            c = get_object_or_404(Compartiment, pk=request.POST.get("compartiment"), **filtre)
            arbo.restaurer(c, request.user)
            ancre, message = f"c{c.pk}", "Emplacement restauré."
        elif nom == "photo":
            objet = attendu() if request.POST.get("attendu") else compartiment()
            if request.POST.get("retirer"):
                arbo.retirer_photo(objet, request.user)
                message = "Photo retirée."
            else:
                fichier = request.FILES.get("photo")
                if fichier is None:
                    raise ValidationError("Choisissez une photo.")
                arbo.definir_photo(objet, fichier, request.user)
                message = "Photo enregistrée."
            ancre = f"a{objet.pk}" if isinstance(objet, MaterielAttendu) else f"c{objet.pk}"
        elif nom in ("ajouter_attendu", "modifier_attendu"):
            existant = attendu() if nom == "modifier_attendu" else None
            c = existant.compartiment if existant else compartiment()
            donnees = {k: request.POST.get(k) for k in ("libelle", "quantite", "pression_min", "carburant_min")}
            donnees |= {"article": article(), "peremption": request.POST.get("peremption")}
            a = arbo.enregistrer_attendu(c, donnees, request.user, existant)
            ancre, message = f"a{a.pk}", f"« {a.nom} » enregistré."
        elif nom in ("monter_attendu", "descendre_attendu"):
            a = attendu()
            arbo.deplacer_attendu(a, -1 if nom == "monter_attendu" else 1, request.user)
            ancre, message = f"a{a.pk}", ""
        elif nom == "archiver_attendu":
            a = attendu()
            arbo.archiver_attendu(a, request.user)
            ancre, message = f"c{a.compartiment_id}", f"« {a.nom} » retiré."
        elif nom == "generer":
            version = arbo.generer_gabarit(proprietaire, request.user)
            messages.success(
                request,
                f"Fiche « {version.gabarit.nom} » générée en brouillon v{version.numero} : relisez-la puis publiez-la.",
            )
            from kazern.verifications.views import ROLES_CONCEPTION

            if a_role(request.user, ROLES_CONCEPTION) and acces_verifications(request.user):
                return redirect("verifications:concepteur", version.gabarit_id)
            return redirect(_url(genre, pk))
        else:
            raise Http404("Action inconnue")
    except ValidationError as erreur:
        messages.error(request, " ".join(erreur.messages))
    else:
        if message:
            messages.success(request, message)
    return redirect(_url(genre, pk, ancre))


def _cis_lisibles(request) -> set[int]:
    ids = set(cis_accessibles(request.user))
    agent = getattr(request.user, "agent", None)
    if agent is not None:
        ids |= set(agent.affectations.values_list("cis_id", flat=True))
    return ids


@login_required
def photo(request, pk):
    """Photo privée : servie seulement à qui peut lire l'engin (ou un engin du type) qu'elle illustre."""
    image = get_object_or_404(PhotoMateriel, pk=pk)
    porteur = (
        Compartiment.objects.filter(photo=image).select_related("engin", "type_engin").first()
        or MaterielAttendu.objects.filter(photo=image)
        .select_related("compartiment__engin", "compartiment__type_engin")
        .first()
    )
    if porteur is None:
        raise Http404
    c = porteur if isinstance(porteur, Compartiment) else porteur.compartiment
    lisibles = _cis_lisibles(request)
    if c.engin_id:
        autorise = c.engin.cis_id in lisibles
    else:
        autorise = Engin.objects.filter(type_id=c.type_engin_id, cis_id__in=lisibles).exists() or bool(
            lisibles and a_role(request.user, arbo.ROLES_ARBORESCENCE)
        )
    if not autorise:
        refuser(request, "photo de matériel hors périmètre", porteur)
    reponse = HttpResponse(bytes(image.contenu), content_type="image/jpeg")
    reponse["Cache-Control"] = "private, max-age=86400"
    reponse["X-Content-Type-Options"] = "nosniff"
    return reponse
