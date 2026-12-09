"""Référentiels livrés pré-remplis (spec 3.1, 15.1) — tous modifiables ensuite par SDIS."""

GRADES = [
    ("SAP2", "Sapeur 2e classe"),
    ("SAP1", "Sapeur 1re classe"),
    ("CPL", "Caporal"),
    ("CCH", "Caporal-chef"),
    ("SGT", "Sergent"),
    ("SCH", "Sergent-chef"),
    ("ADJ", "Adjudant"),
    ("ADC", "Adjudant-chef"),
    ("LTN", "Lieutenant"),
    ("CNE", "Capitaine"),
    ("CDT", "Commandant"),
    ("LCL", "Lieutenant-colonel"),
    ("COL", "Colonel"),
]

TITRES = [
    ("B", "Permis B", "permis"),
    ("C", "Permis C (poids lourd)", "permis"),
    ("CE", "Permis CE", "permis"),
    ("D", "Permis D", "permis"),
    ("BATEAU", "Permis bateau", "permis"),
    ("HAB_ELEC", "Habilitation électrique", "habilitation"),
]

MOTIFS_ABSENCE = [
    ("PERSO", "Personnel"),
    ("PRO", "Professionnel"),
    ("FORM", "Formation"),
    ("ARRET", "Arrêt"),
    ("CONGE", "Congés"),
]

# code, libellé, catégorie, domaine, validité (mois), FMPA (h / 12 mois), prérequis, titres requis
COMPETENCES = [
    ("EQ_SAP", "Équipier secours à personne", "emploi", "SAP", None, 12, [], []),
    ("EQ_INC", "Équipier incendie", "emploi", "INC", None, 12, [], []),
    ("EQ_SR", "Équipier secours routier", "emploi", "SR", None, 8, [], []),
    ("EQ_DIV", "Équipier opérations diverses", "emploi", "DIV", None, 6, [], []),
    ("CE_INC", "Chef d'équipe incendie", "emploi", "INC", None, 12, ["EQ_INC"], []),
    ("CA_SAP", "Chef d'agrès secours à personne", "emploi", "SAP", None, 12, ["EQ_SAP"], []),
    ("CA_INC1", "Chef d'agrès incendie une équipe", "emploi", "INC", None, 12, ["CE_INC"], []),
    ("CA_INC2", "Chef d'agrès incendie tout engin", "emploi", "INC", None, 12, ["CA_INC1"], []),
    ("CA_SR", "Chef d'agrès secours routier", "emploi", "SR", None, 8, ["EQ_SR"], []),
    ("CG", "Chef de groupe", "emploi", "", None, 16, ["CA_INC2"], []),
    ("COD_VL", "Conducteur VL", "conduite", "", None, None, [], ["B"]),
    ("COD_VSAV", "Conducteur VSAV", "conduite", "SAP", 36, None, [], ["B"]),
    ("COD_PL", "Conducteur poids lourd", "conduite", "", 36, None, [], ["C"]),
    ("COD_FPT", "Conducteur FPT", "conduite", "INC", 36, None, ["COD_PL"], ["C"]),
    ("COD_CCF", "Conducteur CCF tout-terrain", "conduite", "FDF", 36, None, ["COD_PL"], ["C"]),
    ("COD_EPA", "Conducteur échelle (EPA)", "conduite", "INC", 36, None, ["COD_PL"], ["C"]),
    ("FDF1", "Feux de forêts — équipier", "specialite", "FDF", None, 6, ["EQ_INC"], []),
    ("FDF2", "Feux de forêts — chef d'agrès", "specialite", "FDF", None, 8, ["FDF1"], []),
    ("SAV", "Sauvetage aquatique", "specialite", "", 12, None, [], []),
    ("SD", "Sauvetage déblaiement", "specialite", "", 12, 10, [], []),
    ("GRIMP", "Intervention en milieu périlleux", "specialite", "", 12, 30, [], []),
    ("RCH", "Risques chimiques", "specialite", "", 12, 10, [], []),
    ("CYNO", "Cynotechnie", "specialite", "", 12, 20, [], []),
]

# Types d'engins et postes d'armement : code, libellé, [(poste, fonction, compétences, titres)]
TYPES_ENGINS = [
    (
        "VSAV",
        "Véhicule de secours et d'assistance aux victimes",
        [
            ("Chef d'agrès", "chef_agres", ["CA_SAP"], []),
            ("Conducteur", "conducteur", ["COD_VSAV"], ["B"]),
            ("Équipier", "equipier", ["EQ_SAP"], []),
        ],
    ),
    (
        "FPT",
        "Fourgon pompe-tonne",
        [
            ("Chef d'agrès", "chef_agres", ["CA_INC1"], []),
            ("Conducteur", "conducteur", ["COD_FPT"], ["C"]),
            ("Chef d'équipe", "chef_equipe", ["CE_INC"], []),
            ("Équipier", "equipier", ["EQ_INC"], []),
        ],
    ),
    (
        "CCF",
        "Camion-citerne feux de forêts",
        [
            ("Chef d'agrès", "chef_agres", ["FDF2"], []),
            ("Conducteur", "conducteur", ["COD_CCF"], ["C"]),
            ("Équipier", "equipier", ["FDF1"], []),
        ],
    ),
    ("VL", "Véhicule léger", [("Conducteur", "conducteur", ["COD_VL"], ["B"], False)]),
]


def charger(sdis) -> dict:
    from kazern.competences.models import Competence
    from kazern.personnel.models import Grade, MotifAbsence, TypeTitre

    for ordre, (code, libelle) in enumerate(GRADES):
        Grade.objects.update_or_create(sdis=sdis, code=code, defaults={"libelle": libelle, "ordre": ordre})
    titres = {}
    for code, libelle, categorie in TITRES:
        titres[code], _ = TypeTitre.objects.update_or_create(
            sdis=sdis, code=code, defaults={"libelle": libelle, "categorie": categorie}
        )
    for code, libelle in MOTIFS_ABSENCE:
        MotifAbsence.objects.update_or_create(sdis=sdis, code=code, defaults={"libelle": libelle})
    competences = {}
    for code, libelle, categorie, domaine, validite, fmpa, _, _ in COMPETENCES:
        competences[code], _ = Competence.objects.update_or_create(
            sdis=sdis,
            code=code,
            defaults={
                "libelle": libelle,
                "categorie": categorie,
                "domaine": domaine,
                "duree_validite_mois": validite,
                "fmpa_heures": fmpa,
            },
        )
    for code, *_, prerequis, titres_requis in COMPETENCES:
        competences[code].prerequis.set([competences[p] for p in prerequis])
        competences[code].titres_requis.set([titres[t] for t in titres_requis])
    types_engins = charger_types_engins(sdis, competences, titres)
    return {"competences": competences, "titres": titres, "types_engins": types_engins}


def charger_types_engins(sdis, competences, titres) -> dict:
    from kazern.materiel.models import PosteArmement, TypeEngin

    types = {}
    for code, libelle, postes in TYPES_ENGINS:
        types[code], cree = TypeEngin.objects.get_or_create(sdis=sdis, code=code, defaults={"libelle": libelle})
        if not cree:
            continue  # postes déjà paramétrés : on ne touche pas au paramétrage local
        for ordre, (poste, fonction, codes_comp, codes_titres, *option) in enumerate(postes):
            p = PosteArmement.objects.create(
                type_engin=types[code],
                libelle=poste,
                fonction=fonction,
                ordre=ordre,
                obligatoire=option[0] if option else True,
            )
            p.competences.set([competences[c] for c in codes_comp])
            p.titres.set([titres[t] for t in codes_titres])
    return types
