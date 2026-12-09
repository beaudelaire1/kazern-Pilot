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
