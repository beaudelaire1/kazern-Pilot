"""Dates, heures et fuseaux (spec 1.4).

Tout est stocké en UTC. Les créneaux se décrivent en heure murale du CIS
(ex. relève à 07:30) puis sont convertis : une garde de 24 h qui traverse un
changement d'heure dure réellement 23 h ou 25 h, et c'est cette durée qui compte.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone


def fuseau(nom: str | None = None) -> ZoneInfo:
    return ZoneInfo(nom or settings.TIME_ZONE)


def instant_local(jour: date, heure: time, nom_fuseau: str | None = None) -> datetime:
    """Instant UTC correspondant à `jour` `heure` en heure murale du fuseau.

    Heure inexistante (saut de printemps) : décalée après le saut.
    Heure ambiguë (retour d'automne) : première occurrence.
    """
    tz = fuseau(nom_fuseau)
    naif = datetime.combine(jour, heure)
    local = naif.replace(tzinfo=tz, fold=0)
    # Heure inexistante : l'aller-retour UTC ne retombe pas sur la même heure murale.
    if local.astimezone(UTC).astimezone(tz).replace(tzinfo=None) != naif:
        local = (naif + timedelta(hours=1)).replace(tzinfo=tz, fold=0)
    return local.astimezone(UTC)


def periode_creneau(jour: date, heure_debut: time, duree_murale: timedelta, nom_fuseau: str | None = None):
    """(début, fin) en UTC d'un créneau défini en heure murale : 24 h = « même heure le lendemain »."""
    debut = instant_local(jour, heure_debut, nom_fuseau)
    fin_murale = datetime.combine(jour, heure_debut) + duree_murale
    fin = instant_local(fin_murale.date(), fin_murale.time(), nom_fuseau)
    return debut, fin


def duree_heures(debut: datetime, fin: datetime) -> float:
    """Durée réelle écoulée, en heures, entre deux instants conscients du fuseau."""
    return (fin - debut).total_seconds() / 3600


def maintenant() -> datetime:
    return timezone.now()


def aujourd_hui(nom_fuseau: str | None = None) -> date:
    return timezone.now().astimezone(fuseau(nom_fuseau)).date()
