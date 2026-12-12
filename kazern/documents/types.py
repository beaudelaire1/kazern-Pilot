"""Types de documents et rédaction guidée : champs propres à chaque type, trame proposée."""

from dataclasses import dataclass, field

from kazern.comptes.models import Role

R = Role


@dataclass(frozen=True)
class Champ:
    cle: str
    libelle: str
    nature: str = "texte"  # texte, long, date, dateheure
    obligatoire: bool = False
    aide: str = ""


@dataclass(frozen=True)
class TypeDocument:
    cle: str
    libelle: str
    prefixe: str
    icone: str
    aide: str
    champs: tuple[Champ, ...] = field(default_factory=tuple)
    trame: str = ""
    redacteurs: tuple[str, ...] = (R.CHEF_CENTRE, R.ADMINISTRATEUR)
    # Valident et signent (P7.2) : le chef de centre et ses adjoints ; les RH pour leurs propres actes.
    valideurs: tuple[str, ...] = (R.CHEF_CENTRE,)
    lecteurs: tuple[str, ...] = ()  # rôles qui lisent le document une fois diffusé (proposés par défaut)
    nominatif: bool = False  # vise un agent : il devient destinataire d'office
    confidentiel: bool = False  # aucun rôle ne le lit en bloc : auteur, encadrement et destinataires seulement


TYPES = {
    t.cle: t
    for t in (
        TypeDocument(
            "note_service",
            "Note de service",
            "NS",
            "message",
            "Consigne ou information à porter à la connaissance du personnel ; numérotée, avec accusé de lecture.",
            (Champ("application", "Date d'application", "date"),),
            "Objet de la note :\n\nÀ compter du …, il est demandé à l'ensemble du personnel de …\n\n"
            "Les chefs de garde veillent à l'application de la présente note.",
            lecteurs=(R.AGENT,),
        ),
        TypeDocument(
            "compte_rendu",
            "Compte rendu",
            "CR",
            "registre",
            "Réunion, manœuvre, exercice ou retour d'expérience.",
            (
                Champ("date_reunion", "Date de la réunion", "dateheure", True),
                Champ("lieu", "Lieu"),
                Champ("participants", "Participants", "long", aide="Un nom par ligne"),
            ),
            "1. Points abordés\n- …\n\n2. Décisions\n- …\n\n3. Suites à donner (qui, quand)\n- …",
            redacteurs=(R.CHEF_GARDE, R.CHEF_CENTRE, R.REFERENT_FORMATION, R.REFERENT_MATERIEL, R.ADMINISTRATEUR),
            lecteurs=(R.CHEF_AGRES,),
        ),
        TypeDocument(
            "rapport",
            "Rapport",
            "RAP",
            "liste",
            "Rapport circonstancié adressé à la hiérarchie.",
            (
                Champ("a_l_attention", "À l'attention de", aide="Ex. Monsieur le chef de centre"),
                Champ("evenement", "Événement ou période concernés", obligatoire=True),
            ),
            "Faits :\n…\n\nAnalyse :\n…\n\nPropositions :\n…",
            redacteurs=(
                R.CHEF_AGRES,
                R.CHEF_GARDE,
                R.CHEF_CENTRE,
                R.REFERENT_FORMATION,
                R.REFERENT_MATERIEL,
                R.ADMINISTRATEUR,
            ),
            lecteurs=(R.CHEF_CENTRE,),
        ),
        TypeDocument(
            "convocation",
            "Convocation",
            "CONV",
            "calendrier",
            "Convocation nominative : visite médicale, formation, entretien, commission.",
            (
                Champ("rendez_vous", "Date et heure", "dateheure", True),
                Champ("lieu", "Lieu", obligatoire=True),
                Champ("motif", "Motif", obligatoire=True),
                Champ("a_prevoir", "À prévoir (tenue, pièces)", "long"),
            ),
            "Vous êtes prié(e) de vous présenter à la date, à l'heure et au lieu indiqués ci-dessus.\n\n"
            "En cas d'empêchement, prévenez votre chef de centre au plus tôt.",
            redacteurs=(R.CHEF_CENTRE, R.GESTIONNAIRE_RH, R.REFERENT_FORMATION, R.ADMINISTRATEUR),
            valideurs=(R.CHEF_CENTRE, R.GESTIONNAIRE_RH),
            nominatif=True,
            confidentiel=True,
        ),
        TypeDocument(
            "remarque",
            "Remarque",
            "REM",
            "alerte",
            "Remarque ou observation portée au dossier d'un agent ou d'un service.",
            (Champ("concerne", "Personne ou service concerné", obligatoire=True),),
            "Constat :\n…\n\nRappel attendu :\n…",
            redacteurs=(R.CHEF_GARDE, R.CHEF_CENTRE, R.ADMINISTRATEUR),
            nominatif=True,
            confidentiel=True,
        ),
        TypeDocument(
            "courrier",
            "Courrier",
            "COU",
            "message",
            "Courrier à un destinataire extérieur ou interne.",
            (Champ("destinataire", "Destinataire (nom et adresse)", "long", True),),
            "Madame, Monsieur,\n\n…\n\nJe vous prie d'agréer, Madame, Monsieur, l'expression de mes salutations distinguées.",
            redacteurs=(R.CHEF_CENTRE, R.GESTIONNAIRE_RH, R.ADMINISTRATEUR),
            valideurs=(R.CHEF_CENTRE, R.GESTIONNAIRE_RH),
        ),
        TypeDocument(
            "attestation",
            "Attestation",
            "ATT",
            "diplome",
            "Attestation de présence, de service ou de formation.",
            (Champ("beneficiaire", "Bénéficiaire", obligatoire=True),),
            "Je soussigné(e), …, atteste que …\n\nAttestation délivrée pour servir et valoir ce que de droit.",
            redacteurs=(R.CHEF_CENTRE, R.GESTIONNAIRE_RH, R.ADMINISTRATEUR),
            valideurs=(R.CHEF_CENTRE, R.GESTIONNAIRE_RH),
            nominatif=True,
            confidentiel=True,
        ),
    )
}


# Rôles proposés pour la lecture d'un document diffusé (les droits se cumulent : « chefs d'agrès » inclut
# les chefs de garde et de centre).
ROLES_LECTEURS = (
    (R.AGENT, "Tout le personnel du centre"),
    (R.CHEF_AGRES, "Chefs d'agrès, de garde et de centre"),
    (R.CHEF_GARDE, "Chefs de garde et de centre"),
    (R.CHEF_CENTRE, "Chef de centre et adjoints"),
    (R.GESTIONNAIRE_RH, "Gestionnaires RH"),
    (R.ENCADREMENT, "Encadrement"),
)


# Mise en page par nature (RF-36, design § 8.6) : gabarits repris des modèles eebc et iteag.
GABARITS = {
    "note_service": "memo",
    "compte_rendu": "minutes",
    "rapport": "report",
    "attestation": "certificate",
    "courrier": "letter",
    "convocation": "convocation",
    "remarque": "standard",
}


def gabarit(type_cle: str) -> str:
    return GABARITS.get(type_cle, "standard")
