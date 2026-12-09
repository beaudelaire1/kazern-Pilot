"""E-mails transactionnels (spec 14.1) : texte + HTML, à partir de gabarits."""

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string


def envoyer(modele: str, destinataires: list[str], contexte: dict) -> int:
    contexte = {"nom_instance": settings.KAZERN_NOM_INSTANCE, **contexte}
    sujet = render_to_string(f"emails/{modele}.sujet.txt", contexte).strip()
    texte = render_to_string(f"emails/{modele}.txt", contexte)
    html = render_to_string(f"emails/{modele}.html", contexte)
    message = EmailMultiAlternatives(sujet, texte, settings.DEFAULT_FROM_EMAIL, destinataires)
    message.attach_alternative(html, "text/html")
    return message.send()
