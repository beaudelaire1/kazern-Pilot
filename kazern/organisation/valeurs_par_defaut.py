"""Inventaire unique des valeurs appliquées par défaut (T92, RF-25, A27).

Chaque valeur qui influence une décision et qui s'applique quand aucun `Parametre` daté n'existe est
déclarée ici, avec sa source. Sauf décision citée en source, aucune n'est validée pour Matoury : ce sont des
valeurs techniques de départ, à faire valider (V04 planning, V05 confirmations et notifications,
V03 matériel, V06 registre, V10 hors ligne) puis à dater par l'autorité désignée (V01).

Les modules lisent leur valeur par défaut avec `defaut(cle)` : une valeur absente de l'inventaire
lève une erreur, et le test `test_valeurs_par_defaut` vérifie que toute clé lue dans le code y figure.
"""

from __future__ import annotations

from dataclasses import dataclass

NON_VALIDEE = "Valeur technique par défaut, non validée"
PORTEUR = "Décision du porteur, 12/12/2026"


@dataclass(frozen=True)
class ValeurParDefaut:
    cle: str
    valeur: object
    libelle: str
    domaine: str
    unite: str = ""
    validation: str = ""  # point de validation métier (audit § 8)
    parametrable: bool = True  # False : constante du code, pas encore lisible depuis un `Parametre`
    source: str = NON_VALIDEE


_VALEURS = (
    # Planning (planning/regles.py)
    ValeurParDefaut("planning.repos_min_heures", 11, "Repos minimal entre deux gardes", "Planning", "h", "V04"),
    ValeurParDefaut(
        "planning.plafond_heures_7j", 72, "Plafond d'heures de garde sur 7 jours glissants", "Planning", "h", "V04"
    ),
    ValeurParDefaut(
        "planning.ecart_equite", 3, "Écart d'équité toléré (gardes au-dessus de la moyenne)", "Planning", "", "V04"
    ),
    ValeurParDefaut("planning.feries_locaux", ["06-10"], "Jours fériés locaux (MM-JJ)", "Planning", "", "V04"),
    ValeurParDefaut(
        "disponibilites.jour_limite",
        15,
        "Date limite de saisie des disponibilités du mois suivant",
        "Planning",
        "jour du mois",
        "V04",
    ),
    ValeurParDefaut("poj.horizon_jours", 30, "Horizon des prévisions POJ", "POJ", "j", "V04"),
    ValeurParDefaut("poj.anticipation_jours", 7, "Anticipation des alertes POJ au chef", "POJ", "j", "V04"),
    # Confirmations (planning/confirmations.py)
    ValeurParDefaut(
        "confirmation.delai_jours", 5, "Demande de confirmation avant la garde", "Confirmations", "j", "V05"
    ),
    ValeurParDefaut(
        "confirmation.delai_jours.<régime>",
        None,
        "Délai de confirmation propre à un régime (sinon le délai général)",
        "Confirmations",
        "j",
        "V05",
    ),
    ValeurParDefaut(
        "confirmation.relance_heures", 6, "Relance avant la garde sans réponse", "Confirmations", "h", "V05"
    ),
    # Notifications (notifications/services.py)
    ValeurParDefaut("sms.plafond_mensuel", 300, "Plafond mensuel de SMS par centre", "Notifications", "SMS", "V05"),
    # Registre (registre/services.py)
    ValeurParDefaut(
        "rapport.delai_heures", 24, "Délai de rédaction d'un rapport avant relance", "Registre", "h", "V06"
    ),
    # Échéances du personnel (personnel/tasks.py)
    ValeurParDefaut(
        "echeances.paliers_jours",
        [90, 60, 30],
        "Paliers d'alerte des échéances (aptitude, compétences, titres)",
        "Personnel",
        "j",
        "V04",
    ),
    # Matériel (materiel/services.py) : constantes du code, pas encore paramétrables
    ValeurParDefaut(
        "materiel.paliers_peremption",
        (7, 30, 60),
        "Paliers d'alerte de péremption",
        "Matériel",
        "j",
        "V03",
        parametrable=False,
    ),
    ValeurParDefaut(
        "materiel.paliers_echeance",
        (7, 30),
        "Paliers d'alerte des contrôles périodiques",
        "Matériel",
        "j",
        "V03",
        parametrable=False,
    ),
    # Hors ligne (templates/pwa/sw.js) : au-delà, une page gardée sur l'appareil n'est plus affichée
    ValeurParDefaut(
        "hors_ligne.duree_heures",
        24,
        "Durée de consultation hors ligne d'une page gardée sur l'appareil",
        "Vérifications",
        "h",
        "V10",
        parametrable=False,
    ),
    # Fiche signée pendant la garde, reçue après (verifications/services.py, T41)
    ValeurParDefaut(
        "verifications.delai_reception_heures",
        12,
        "Délai après la fin de la garde au-delà duquel une fiche reçue est refusée d'office",
        "Vérifications",
        "h",
        "V10",
        parametrable=False,
        source=PORTEUR,
    ),
    # Relève (planning/services.py, verifications/services.py) quand le centre n'a aucun créneau type
    ValeurParDefaut(
        "planning.heure_releve",
        "07:30",
        "Heure de relève sans créneau type actif",
        "Planning",
        "",
        "V04",
        parametrable=False,
    ),
)

INVENTAIRE: dict[str, ValeurParDefaut] = {v.cle: v for v in _VALEURS}


def defaut(cle: str):
    """Valeur par défaut déclarée ; une clé non inventoriée est une erreur de programmation."""
    return INVENTAIRE[cle].valeur


def defauts(*cles: str) -> dict:
    return {cle: defaut(cle) for cle in cles}
