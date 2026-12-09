"""Lectures de l'organisation et des paramètres."""

from datetime import date

from .models import CIS, Parametre

_ABSENT = object()


class ParametreIntrouvable(LookupError):
    pass


def valeur_parametre(cle: str, cis: CIS, a_la_date: date, defaut=_ABSENT):
    """Valeur en vigueur à `a_la_date` pour ce CIS, sinon celle du SDIS."""
    candidats = Parametre.objects.filter(cle=cle, sdis_id=cis.groupement.sdis_id, date_effet__lte=a_la_date)
    for parametre in (
        candidats.filter(cis=cis).order_by("-date_effet").first(),
        candidats.filter(cis__isnull=True).order_by("-date_effet").first(),
    ):
        if parametre is not None:
            return parametre.valeur
    if defaut is _ABSENT:
        raise ParametreIntrouvable(f"Aucun paramètre « {cle} » en vigueur le {a_la_date:%d/%m/%Y} pour {cis}")
    return defaut
