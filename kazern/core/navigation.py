"""Navigation principale : un module par grande partie du cahier des charges.

`url` vaut None tant que le module n'est pas livré : l'entrée s'affiche avec
la mention « à venir » et l'incrément prévu (spec 23).

`roles` borne l'affichage aux profils à qui le module sert (None : tout utilisateur
connecté). Le contrôle d'accès reste fait par chaque vue : masquer une entrée ne
protège rien, cela évite seulement d'afficher un module inutile.
"""

from dataclasses import dataclass

from kazern.comptes.models import Role

R = Role
TERRAIN = (R.AGENT, R.CHEF_AGRES, R.CHEF_GARDE, R.CHEF_CENTRE, R.REFERENT_MATERIEL, R.ENCADREMENT, R.ADMINISTRATEUR)
PILOTAGE = (R.CHEF_CENTRE, R.ADMINISTRATEUR)


@dataclass(frozen=True)
class Module:
    libelle: str
    icone: str
    url: str | None
    increment: int
    roles: tuple[str, ...] | None = None
    exact: bool = False  # surligné seulement sur sa propre page (pas sur tout son espace de noms)
    couvre: tuple[str, ...] = ()  # autres espaces de noms (« verifications ») ou vues (« rh:tailles ») rattachés


MODULES = (
    # Socle de tout sapeur (spec « interface sapeur ») : le reste s'ajoute selon le rôle.
    Module("Tableau de bord", "tableau", "core:accueil", 1),
    Module("Planning des gardes", "calendrier", "planning:calendrier", 3, (*TERRAIN, R.GESTIONNAIRE_RH)),
    Module("Engins et matériel", "engin", "materiel:parc", 5, TERRAIN, couvre=("verifications",)),
    Module("Mes compétences", "diplome", "personnel:mes_competences", 11, (R.AGENT,), exact=True),
    Module("Mes données", "identite", "personnel:mes_donnees", 11, (R.AGENT,), exact=True),
    Module("Visite médicale et obligations", "stethoscope", "personnel:mes_obligations", 11, (R.AGENT,), exact=True),
    Module("Mes tenues", "tenue", "rh:mes_tenues", 11, (R.AGENT,), exact=True, couvre=("rh:tailles",)),
    Module("Mon dossier", "dossier", "rh:mon_dossier", 11, (R.AGENT,), exact=True),
    Module("Documents", "document", "documents:index", 11),
    Module("Qui est qui", "message", "personnel:qui_est_qui", 11, exact=True),
    # Encadrement, RH et administration.
    Module(
        "Statistiques",
        "statistiques",
        "statistiques:index",
        11,
        (R.CHEF_GARDE, R.CHEF_CENTRE, R.GESTIONNAIRE_RH, R.ENCADREMENT, R.ADMINISTRATEUR),
        couvre=("personnel:par_grade",),
    ),
    Module("Confirmations", "coche", "confirmations:suivi", 4, (R.CHEF_GARDE, R.CHEF_CENTRE, R.ADMINISTRATEUR)),
    Module(
        "Personnel",
        "personnes",
        "personnel:annuaire",
        2,
        (R.CHEF_GARDE, R.CHEF_CENTRE, R.GESTIONNAIRE_RH, R.REFERENT_APTITUDE, R.REFERENT_FORMATION, R.ADMINISTRATEUR),
    ),
    Module(
        "Compétences et formation",
        "formation",
        "competences:referentiel",
        2,
        (R.CHEF_GARDE, R.CHEF_CENTRE, R.GESTIONNAIRE_RH, R.REFERENT_FORMATION, R.ADMINISTRATEUR),
    ),
    Module(
        "Registre et rapports",
        "registre",
        "registre:registre",
        6,
        (R.CHEF_AGRES, R.CHEF_GARDE, R.CHEF_CENTRE, R.ENCADREMENT, R.ADMINISTRATEUR),
    ),
    Module(
        "Paramétrage",
        "reglages",
        "parametrage:index",
        10,
        (R.ADMINISTRATEUR, R.REFERENT_MATERIEL, R.CHEF_CENTRE, R.REFERENT_FORMATION),
    ),
    Module(
        "Ressources humaines",
        "rh",
        "rh:tableau",
        11,
        (R.GESTIONNAIRE_RH, R.CHEF_CENTRE, R.REFERENT_APTITUDE, R.REFERENT_FORMATION),
    ),
    Module("Import et export Excel", "echanges", "echanges:index", 11, (R.GESTIONNAIRE_RH, R.ADMINISTRATEUR)),
    Module("Prévisions POJ", "poj", None, 7, PILOTAGE),
    Module("Consignes", "consigne", None, 8, PILOTAGE),
    Module("Activité SPV", "activite", None, 9, PILOTAGE),
)


def modules_pour(utilisateur, est_agent: bool = False) -> list[Module]:
    """Les modules utiles au profil. Un agent sans habilitation garde les modules de terrain."""
    from kazern.comptes.perimetre import roles_effectifs

    if not getattr(utilisateur, "is_authenticated", False):
        return []
    roles = roles_effectifs(utilisateur)
    if est_agent:
        roles.add(Role.AGENT)
    return [m for m in MODULES if m.roles is None or roles & set(m.roles)]
