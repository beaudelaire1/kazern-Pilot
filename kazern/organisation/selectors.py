"""Lectures de l'organisation et des paramètres."""

from datetime import date

from django.db.models import F, Q

from .models import CIS, Parametre

_ABSENT = object()


class ParametreIntrouvable(LookupError):
    pass


def valeur_parametre(cle: str, cis: CIS, a_la_date: date, defaut=_ABSENT):
    """Valeur en vigueur à `a_la_date` pour ce CIS, sinon celle du SDIS."""
    # Une seule requête : la valeur propre au CIS l'emporte sur celle du SDIS, la plus récente d'abord.
    candidats = (
        Parametre.objects.filter(cle=cle, sdis_id=cis.groupement.sdis_id, date_effet__lte=a_la_date)
        .filter(Q(cis=cis) | Q(cis__isnull=True))
        .order_by(F("cis_id").desc(nulls_last=True), "-date_effet")
        .values_list("valeur", flat=True)[:1]
    )
    for valeur in candidats:
        return valeur
    if defaut is _ABSENT:
        raise ParametreIntrouvable(f"Aucun paramètre « {cle} » en vigueur le {a_la_date:%d/%m/%Y} pour {cis}")
    return defaut


def valeurs_parametres(defauts: dict, cis: CIS, a_la_date: date) -> dict:
    """Plusieurs clés en une requête, mêmes règles que `valeur_parametre` (CIS d'abord, puis la plus récente)."""
    resultat = dict(defauts)
    trouvees = set()
    lignes = (
        Parametre.objects.filter(cle__in=list(defauts), sdis_id=cis.groupement.sdis_id, date_effet__lte=a_la_date)
        .filter(Q(cis=cis) | Q(cis__isnull=True))
        .order_by("cle", F("cis_id").desc(nulls_last=True), "-date_effet")
        .values_list("cle", "valeur")
    )
    for cle, valeur in lignes:
        if cle not in trouvees:
            resultat[cle] = valeur
            trouvees.add(cle)
    return resultat


def sdis_de_l_instance():
    """Une instance = un SDIS (spec 21.3)."""
    from .models import SDIS

    return SDIS.objects.order_by("pk").first()


def cis_du_perimetre(cis_ids):
    from .models import CIS

    return CIS.objects.filter(id__in=cis_ids, actif=True).order_by("nom")
