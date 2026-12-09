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
