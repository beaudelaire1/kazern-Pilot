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
    Module("Calendrier des formations", "agenda", "rh:calendrier_formations", 8, (R.AGENT,), exact=True),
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
    # T106 (A32) : les référents n'ont pas le tableau RH (il les redirigeait) ; chacun ouvre son écran.
    Module("Ressources humaines", "rh", "rh:tableau", 11, (R.GESTIONNAIRE_RH, R.CHEF_CENTRE)),
    Module("Aptitude SSSM", "aptitude", "rh:aptitude", 11, (R.REFERENT_APTITUDE,), exact=True),
    Module("Sessions de formation", "liste", "rh:formations", 11, (R.REFERENT_FORMATION,)),
    Module("Import et export Excel", "echanges", "echanges:index", 11, (R.GESTIONNAIRE_RH, R.ADMINISTRATEUR)),
    Module(
        "Prévisions POJ", "poj", "planning:previsions", 7, (R.CHEF_GARDE, R.CHEF_CENTRE, R.ADMINISTRATEUR), exact=True
    ),
    Module("Consignes", "consigne", None, 8, PILOTAGE),
    Module("Activité SPV", "activite", None, 9, PILOTAGE),
)

# Chef de centre et adjoint : un menu de pilotage, sans vérification, armement, gardes ni
# disponibilités personnelles, même quand il est de garde (P6.1). Les modules de ses autres rôles
# directs (RH, formation, aptitude…) s'ajoutent à la suite.
MENU_PILOTAGE = (
    Module("Pilotage", "tableau", "core:accueil", 6, exact=True),
    Module("Effectifs et POJ", "poj", "planning:calendrier", 6, couvre=("planning", "confirmations")),
    Module("Engins", "engin", "materiel:parc", 6, couvre=("materiel",)),
    Module("Registre et rapports à valider", "registre", "registre:registre", 6, couvre=("registre",)),
    Module(
        "Personnel et RH",
        "personnes",
        "personnel:annuaire",
        6,
        couvre=("personnel", "rh", "competences"),
    ),
    Module("Documents", "document", "documents:index", 6),
    Module("Statistiques", "statistiques", "statistiques:index", 6, couvre=("personnel:par_grade",)),
    Module("Paramétrage", "reglages", "parametrage:index", 6),
)
DEJA_AU_MENU_PILOTAGE = {m.url for m in MENU_PILOTAGE} | {
    "personnel:qui_est_qui",
    "confirmations:suivi",
    "rh:tableau",
    "rh:formations",
    "competences:referentiel",
    "planning:previsions",
    "rh:calendrier_formations",
}


def modules_pour(utilisateur, est_agent: bool = False) -> list[Module]:
    """Les modules utiles au profil. Un agent sans habilitation garde les modules de terrain."""
    from kazern.comptes.perimetre import pilote_le_centre, roles_directs, roles_effectifs

    if not getattr(utilisateur, "is_authenticated", False):
        return []
    if pilote_le_centre(utilisateur):
        autres = set(roles_directs(utilisateur)) - {Role.CHEF_CENTRE}
        return list(MENU_PILOTAGE) + [
            m
            for m in MODULES
            if m.url and m.roles and m.url not in DEJA_AU_MENU_PILOTAGE and autres & (set(m.roles) - set(TERRAIN))
        ]
    roles = roles_effectifs(utilisateur)
    if est_agent:
        roles.add(Role.AGENT)
    modules = [m for m in MODULES if m.roles is None or roles & set(m.roles)]
    if any(m.url == "rh:tableau" for m in modules):  # le tableau RH mène déjà aux formations
        modules = [m for m in modules if m.url != "rh:formations"]
    return modules
