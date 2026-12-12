import uuid

from django import template
from django.utils.html import format_html

register = template.Library()


@register.simple_tag
def icone(nom: str, classe: str = "icone", libelle: str = ""):
    """Pictogramme du sprite SVG. Décoratif par défaut ; `libelle` le rend lisible."""
    if libelle:
        return format_html(
            '<svg class="{}" role="img" aria-label="{}"><use href="#i-{}"></use></svg>', classe, libelle, nom
        )
    return format_html(
        '<svg class="{}" aria-hidden="true" focusable="false"><use href="#i-{}"></use></svg>', classe, nom
    )


@register.simple_tag
def infobulle(texte, libelle: str = "Aide", ident: str = ""):
    """Aide au survol, au focus clavier et au toucher (Échap la ferme), lue par les lecteurs d'écran.

    Le texte porte l'identifiant `ident` : le champ ou le bouton concerné s'y relie par aria-describedby.
    """
    if not texte:
        return ""
    ident = ident or f"infobulle-{uuid.uuid4().hex[:10]}"
    return format_html(
        '<span class="infobulle" data-infobulle>'
        '<button class="infobulle-bouton" type="button" aria-label="{}" aria-describedby="{}" aria-expanded="false"'
        " data-infobulle-bouton>{}</button>"
        '<span class="infobulle-texte" role="tooltip" id="{}">{}</span></span>',
        libelle,
        ident,
        icone("aide"),
        ident,
        texte,
    )


# États normalisés de la charte (spec 19.4) : couleur + pictogramme + libellé.
ETATS = {
    "ok": ("ok", "coche"),
    "maintenance": ("maintenance", "cle"),
    "attente": ("attente", "horloge"),
    "alerte": ("alerte", "alerte"),
    "inactif": ("inactif", "barre"),
    "a_faire": ("a-faire", "liste"),
}
CORRESPONDANCES = {
    # compétences
    "valide": "ok",
    "a_maintenir": "attente",
    "expiree": "alerte",
    "suspendue": "inactif",
    "non_detenue": "inactif",
    # aptitude
    "apte": "ok",
    "apte_restrictions": "attente",
    "inapte_temp": "alerte",
    "inapte_def": "inactif",
    # engins (spec 7.3)
    "en_service": "ok",
    "indisponible": "alerte",
    "reforme": "inactif",
    # anomalies (spec 9.4)
    "ouverte": "alerte",
    "transmise": "attente",
    "en_cours": "maintenance",
    "resolue": "ok",
    "cloturee": "inactif",
    # fiches de vérification
    "signee": "ok",
    "a_arbitrer": "attente",
    "validee": "ok",
    "refusee": "alerte",
    "annulee": "inactif",
    # rapports d'intervention (spec 8.4)
    "brouillon": "a_faire",
    "a_valider": "attente",
    "verrouille": "ok",
    "remplace": "inactif",
}


@register.simple_tag
def etat(code: str, libelle: str):
    """Pastille d'état normalisée : `{% etat "valide" "Valide" %}`."""
    classe, pictogramme = ETATS.get(CORRESPONDANCES.get(code, code), ETATS["inactif"])
    return format_html(
        '<span class="etat etat--{}"><svg class="icone" aria-hidden="true" focusable="false"><use href="#i-{}"></use></svg><span>{}</span></span>',
        classe,
        pictogramme,
        libelle,
    )


@register.filter
def echeance_etat(jours: int) -> str:
    if jours < 0:
        return "alerte"
    if jours <= 30:
        return "attente"
    return "a_faire"


@register.filter
def libelle_echeance(jours: int) -> str:
    if jours < 0:
        return f"Dépassée de {-jours} j"
    if jours == 0:
        return "Aujourd'hui"
    return f"Dans {jours} j"


@register.filter
def make_list_int(valeur: str) -> list[int]:
    return [int(v) for v in valeur.split()]


@register.filter
def slice_namespace(nom_url: str) -> str:
    return nom_url.split(":", 1)[0] if ":" in nom_url else ""


@register.filter
def jours_avant(jour) -> int | None:
    """Nombre de jours entre aujourd'hui et `jour` (négatif si dépassé)."""
    from django.utils import timezone

    return (jour - timezone.localdate()).days if jour else None


@register.filter
def cle(dictionnaire, nom):
    return dictionnaire.get(nom) if hasattr(dictionnaire, "get") else None


@register.filter
def duree_minutes(minutes) -> str:
    """122 → « 2 h 02 », 45 → « 45 min »."""
    if minutes is None or minutes == "":
        return "—"
    minutes = int(minutes)
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h {minutes % 60:02d}"


@register.simple_tag(takes_context=True)
def avatar(context, agent, taille: str = ""):
    """Photo du sapeur si le lecteur a le droit de la voir, sinon ses initiales.

    La vue de la photo contrôle elle-même les droits ; ici on choisit seulement quoi afficher, en
    calculant une fois par page si le lecteur a un rôle qui donne à voir les photos.
    """
    classes = "avatar" + (f" avatar--{taille}" if taille else "")
    initiales = f"{(agent.prenom or ' ')[0]}{(agent.nom or ' ')[0]}".upper()
    request = context.get("request")
    utilisateur = getattr(request, "user", None)
    if agent.photo_maj and utilisateur is not None and utilisateur.is_authenticated:
        if "_kp_voit_photos" not in context.dicts[0]:
            from kazern.personnel.photos import voit_des_photos

            context.dicts[0]["_kp_voit_photos"] = voit_des_photos(utilisateur)
        if agent.utilisateur_id == utilisateur.id or context.dicts[0]["_kp_voit_photos"]:
            from django.urls import reverse

            return format_html(
                '<img class="{} avatar--photo" src="{}?v={}" alt="Photo de {} {}" width="96" height="96" loading="lazy">',
                classes,
                reverse("personnel:photo", args=[agent.uid]),
                int(agent.photo_maj.timestamp()),
                agent.prenom,
                agent.nom,
            )
    return format_html('<span class="{}" aria-hidden="true">{}</span>', classes, initiales)


@register.simple_tag
def sparkline(valeurs, libelle: str = ""):
    """Petite courbe SVG (sans style en ligne, compatible CSP) : tendance d'un indicateur."""
    points = [float(v) for v in (valeurs or []) if v is not None]
    if len(points) < 2:
        return ""
    largeur, hauteur = 100, 30
    bas, haut = min(points), max(points)
    ecart = (haut - bas) or 1
    coords = [
        (round(i * largeur / (len(points) - 1), 2), round(hauteur - 2 - (v - bas) / ecart * (hauteur - 4), 2))
        for i, v in enumerate(points)
    ]
    trace = " ".join(f"{x},{y}" for x, y in coords)
    aire = f"0,{hauteur} {trace} {largeur},{hauteur}"
    dernier = coords[-1]
    return format_html(
        '<svg class="sparkline" viewBox="0 0 {} {}" preserveAspectRatio="none" role="img" aria-label="{}">'
        '<polygon class="sparkline-aire" points="{}"/><polyline class="sparkline-ligne" points="{}"/>'
        '<circle class="sparkline-point" cx="{}" cy="{}" r="2.2"/></svg>',
        largeur,
        hauteur,
        libelle or "Tendance : " + ", ".join(f"{v:g}" for v in points),
        aire,
        trace,
        dernier[0],
        dernier[1],
    )
