"""Jeu de données fictif pour la démonstration et la recette (jamais de données réelles, spec 23.1)."""

import os
import random
import secrets
import uuid
from datetime import date, timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from kazern.competences.models import Competence, CompetenceAgent
from kazern.comptes.models import Habilitation, Role
from kazern.organisation.models import CIS, SDIS, Groupement
from kazern.personnel.models import AffectationCIS, Agent, Aptitude, Engagement, Grade, Titre, TypeTitre

PRENOMS = [
    "Léa",
    "Kévin",
    "Sarah",
    "Mickaël",
    "Inès",
    "Jordan",
    "Manon",
    "Dylan",
    "Chloé",
    "Steeve",
    "Laura",
    "Yannick",
    "Océane",
    "Teddy",
    "Mélissa",
    "Ludovic",
    "Émilie",
    "Rudy",
    "Nadia",
    "Fabrice",
]
NOMS = [
    "Bernard",
    "Joseph",
    "Edouard",
    "Louis",
    "Pierre",
    "Alexandre",
    "Jean-Baptiste",
    "Michel",
    "Charles",
    "Marie",
    "Félix",
    "Robert",
    "Henry",
    "Thomas",
    "Petit",
    "Lambert",
    "Laurent",
    "Simon",
    "André",
    "Leroy",
]
PROFILS = [
    ("spp", "ADC", ["EQ_SAP", "EQ_INC", "CE_INC", "CA_SAP", "CA_INC1", "CA_INC2", "COD_VL"], ["B"]),
    ("spp", "SCH", ["EQ_SAP", "EQ_INC", "CE_INC", "CA_SAP", "CA_INC1", "COD_VSAV", "COD_VL"], ["B"]),
    ("spp", "SGT", ["EQ_SAP", "EQ_INC", "CE_INC", "CA_SAP", "COD_PL", "COD_FPT"], ["B", "C"]),
    ("spp", "CCH", ["EQ_SAP", "EQ_INC", "EQ_SR", "COD_PL", "COD_FPT", "COD_CCF"], ["B", "C"]),
    ("spv", "CPL", ["EQ_SAP", "EQ_INC", "COD_VSAV"], ["B"]),
    ("spv", "SAP1", ["EQ_SAP", "EQ_INC", "EQ_SR"], ["B"]),
    ("spv", "SAP1", ["EQ_SAP", "EQ_INC", "FDF1"], []),
    ("spv", "SAP2", ["EQ_SAP"], []),
    ("spv", "SGT", ["EQ_SAP", "EQ_INC", "CE_INC", "CA_SAP", "CA_INC1", "COD_VSAV", "COD_VL"], ["B"]),
    ("spv", "CCH", ["EQ_SAP", "EQ_INC", "CE_INC", "COD_PL", "COD_FPT", "COD_VSAV", "COD_VL"], ["B", "C"]),
]


class Command(BaseCommand):
    help = "Crée un jeu de données fictif complet (CIS de Matoury, agents, compétences, comptes de démonstration)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--mot-de-passe",
            default=None,
            help="Mot de passe des comptes de démonstration (sinon KAZERN_DEMO_MOT_DE_PASSE, sinon généré et affiché)",
        )
        parser.add_argument("--agents", type=int, default=40)

    @transaction.atomic
    def handle(self, *args, mot_de_passe, agents, **options):
        # T98 (A34) : aucun secret dans le dépôt, et jamais sur une instance réelle.
        if not settings.KAZERN_DEMO:
            raise CommandError(
                "Jeu de démonstration refusé : cette instance n'est pas une instance de démonstration "
                "(réglage KAZERN_DEMO=1 requis). La commande écrase des comptes et des mots de passe."
            )
        mot_de_passe = mot_de_passe or os.environ.get("KAZERN_DEMO_MOT_DE_PASSE") or secrets.token_urlsafe(12)
        call_command("initialiser_referentiels", stdout=self.stdout)
        aleatoire = random.Random(973)  # noqa: S311 — données fictives reproductibles
        sdis = SDIS.objects.order_by("pk").first()
        groupement, _ = Groupement.objects.get_or_create(sdis=sdis, nom="Groupement Centre")
        principal, _ = CIS.objects.get_or_create(groupement=groupement, code="MAT", defaults={"nom": "Matoury"})
        competences = {c.code: c for c in Competence.objects.filter(sdis=sdis)}
        titres = {t.code: t for t in TypeTitre.objects.filter(sdis=sdis)}
        grades = {g.code: g for g in Grade.objects.filter(sdis=sdis)}
        Utilisateur = get_user_model()
        referent, _ = Utilisateur.objects.get_or_create(
            username="aptitude", defaults={"first_name": "Docteur", "last_name": "SSSM"}
        )
        referent.set_password(mot_de_passe)
        referent.save()
        Habilitation.objects.get_or_create(utilisateur=referent, role=Role.REFERENT_APTITUDE, sdis=sdis)
        # Administrateur fonctionnel : tout le paramétrage (types d'engins, postes, comptes, centres).
        administrateur, _ = Utilisateur.objects.get_or_create(
            username="admin", defaults={"first_name": "Administrateur", "last_name": "fonctionnel"}
        )
        administrateur.set_password(mot_de_passe)
        administrateur.save()
        Habilitation.objects.get_or_create(utilisateur=administrateur, role=Role.ADMINISTRATEUR, sdis=sdis)
        aujourd_hui = timezone.localdate()

        for i in range(agents):
            statut, grade, codes, codes_titres = PROFILS[i % len(PROFILS)]
            cis = principal  # Pilote sur Matoury seul ; d'autres centres s'ajoutent par le Paramétrage.
            agent, cree = Agent.objects.get_or_create(
                sdis=sdis,
                matricule=f"973{i:04d}",
                defaults={
                    "nom": NOMS[i % len(NOMS)],
                    "prenom": PRENOMS[(i + 7 * (i // len(NOMS))) % len(PRENOMS)],
                    "statut": statut,
                    "grade": grades[grade],
                    "date_entree": date(2010 + i % 12, 1 + i % 12, 1),
                    "telephone": f"0694 {aleatoire.randint(10, 99)} {aleatoire.randint(10, 99)} {aleatoire.randint(10, 99)}",
                },
            )
            if not cree:
                continue
            AffectationCIS.objects.create(agent=agent, cis=cis, principale=True, debut=agent.date_entree)
            if statut == "spv":
                fin = aujourd_hui + timedelta(days=aleatoire.choice([25, 70, 400, 900]))
                Engagement.objects.create(agent=agent, debut=fin - timedelta(days=5 * 365), fin=fin)
                agent.date_sortie = fin
                agent.save(update_fields=["date_sortie"])
            Aptitude.objects.create(
                agent=agent,
                statut="apte" if i % 9 else "apte_restrictions",
                decide_le=aujourd_hui - timedelta(days=200),
                valide_jusqu_au=aujourd_hui + timedelta(days=aleatoire.choice([20, 45, 165, 300])),
                prochaine_visite=aujourd_hui + timedelta(days=150),
                fonctions_interdites=[] if i % 9 else ["conducteur"],
                saisi_par=referent,
            )
            for code in codes_titres:
                Titre.objects.create(
                    agent=agent,
                    type=titres[code],
                    obtenu_le=date(2008, 6, 1),
                    valide_jusqu_au=aujourd_hui + timedelta(days=1500) if code == "C" else None,
                )
            for code in codes:
                obtenue = date(2012 + i % 8, 3, 1)
                derniere = aujourd_hui - timedelta(days=aleatoire.choice([100, 400, 1080]))
                CompetenceAgent.objects.create(
                    agent=agent,
                    competence=competences[code],
                    obtenue_le=obtenue,
                    derniere_validation=max(obtenue, derniere),
                )

        comptes = [
            ("chef", "Chef", "de centre", Role.CHEF_CENTRE, principal, 0),
            ("garde", "Chef", "de garde", Role.CHEF_GARDE, principal, 1),
            ("rh", "Gestion", "RH", Role.GESTIONNAIRE_RH, None, None),
            ("agent", "Agent", "SPV", Role.AGENT, principal, 5),
            ("materiel", "Référent", "matériel", Role.REFERENT_MATERIEL, principal, 3),
        ]
        for identifiant, prenom, nom, role, cis, indice in comptes:
            utilisateur, _ = Utilisateur.objects.get_or_create(
                username=identifiant, defaults={"first_name": prenom, "last_name": nom}
            )
            utilisateur.set_password(mot_de_passe)
            utilisateur.save()
            Habilitation.objects.get_or_create(
                utilisateur=utilisateur, role=role, cis=cis, groupement=None if cis else groupement
            )
            if indice is not None:
                Agent.objects.filter(matricule=f"973{indice:04d}", utilisateur__isnull=True).update(
                    utilisateur=utilisateur
                )
        self._planning(sdis, principal, aleatoire)
        self._poj(sdis, principal)
        self._comptes_de_garde(principal, mot_de_passe)
        self._materiel(sdis, principal)
        # Armement type réel de Matoury (fiches d'armement) : rejouable, n'ajoute que ce qui manque.
        call_command("charger_armement_type", sdis=sdis.code, generer=True, stdout=self.stdout)
        self._registre(principal)
        self._documents(principal)
        self._rh(sdis, principal)
        self._calendrier_formations(sdis, principal)
        self._aptitudes_sssm(principal)
        self.stdout.write(
            self.style.SUCCESS(
                "Démo prête : comptes chef, garde, materiel, rh, agent, aptitude, conducteur, equipier, admin "
                f"(mot de passe : {mot_de_passe})."
            )
        )

    def _planning(self, sdis, principal, aleatoire):
        """Engins, créneaux, équipes SPP en 24/48, disponibilités SPV, planning du mois généré et publié."""
        from datetime import time

        from dateutil.relativedelta import relativedelta

        from kazern.core.temps import periode_creneau
        from kazern.materiel.models import Engin, TypeEngin
        from kazern.planning import services
        from kazern.planning.models import Cycle, Disponibilite, Equipe, ModeleCreneau, Planning

        if ModeleCreneau.objects.filter(cis=principal).exists():
            return
        types = {t.code: t for t in TypeEngin.objects.filter(sdis=sdis)}
        for cis, engins in ((principal, ["VSAV", "FPT", "CCF", "VL"]),):
            for ordre, code in enumerate(engins):
                Engin.objects.create(
                    cis=cis,
                    type=types[code],
                    indicatif=f"{code} {cis.code}",
                    numero_parc=f"{cis.code}-{ordre + 1:02d}",
                    ordre=ordre,
                )
        garde = ModeleCreneau.objects.create(
            cis=principal, libelle="Garde 24 h", code="24H", heure_debut=time(7, 30), duree_heures=24
        )
        spp = list(
            Agent.objects.filter(affectations__cis=principal, affectations__principale=True, statut="spp").order_by(
                "matricule"
            )
        )
        equipes = []
        for indice, nom in enumerate("ABC"):
            equipe = Equipe.objects.create(cis=principal, nom=nom)
            equipe.membres.set(spp[indice::3])
            equipes.append(equipe.pk)
        aujourd_hui = timezone.localdate()
        mois = aujourd_hui.replace(day=1)
        Cycle.objects.create(cis=principal, libelle="SPP 24/48", modele=garde, date_reference=mois, sequence=equipes)
        # Disponibilités prévisionnelles des SPV : environ un créneau sur trois.
        for cis, modeles in ((principal, [garde]),):
            spv = Agent.objects.filter(affectations__cis=cis, statut="spv").distinct()
            for agent in spv:
                jour = mois
                while jour < mois + relativedelta(months=2):
                    for modele in modeles:
                        if aleatoire.random() < 0.33:
                            debut, fin = periode_creneau(jour, modele.heure_debut, timedelta(hours=modele.duree_heures))
                            Disponibilite.objects.get_or_create(
                                agent=agent, modele=modele, jour=jour, defaults={"cis": cis, "debut": debut, "fin": fin}
                            )
                    jour += timedelta(days=1)
        chef = get_user_model().objects.get(username="chef")
        planning = services.creer_planning(principal, mois)
        services.appliquer_proposition(planning, chef)
        services.publier(planning, chef)
        services.creer_planning(principal, mois + relativedelta(months=1))
        self.stdout.write(f"Plannings créés : {Planning.objects.count()}")
        self._confirmations(principal)

    def _poj(self, sdis, principal):
        """Objectifs POJ par type d'engin (décision H3) : ajoutés seulement s'ils manquent, rien n'est écrasé."""
        from kazern.materiel.models import TypeEngin
        from kazern.planning.models import ObjectifPOJ

        types = {t.code: t for t in TypeEngin.objects.filter(sdis=sdis, code__in=["VSAV", "FPT", "CCF"])}
        # Code du type, effectif minimal par engin, jours (lundi → dimanche) : le CCF n'est armé que le week-end.
        for code, effectif, jours in (("VSAV", 3, "1111111"), ("FPT", 4, "1111111"), ("CCF", 3, "0000011")):
            if code in types:
                ObjectifPOJ.objects.get_or_create(
                    cis=principal,
                    type_engin=types[code],
                    modele=None,
                    defaults={"effectif_min": effectif, "jours": jours},
                )

    def _comptes_de_garde(self, principal, mot_de_passe):
        """Comptes « conducteur » et « equipier » : les agents qui tiennent ces postes du VSAV sur la garde en cours."""
        from kazern.planning.models import AffectationGarde
        from kazern.verifications.services import creneau_en_cours

        creneau = creneau_en_cours(principal, timezone.now())
        if creneau is None:
            return
        Utilisateur = get_user_model()
        for identifiant, prenom, fonction in (
            ("conducteur", "Conducteur", "conducteur"),
            ("equipier", "Équipier", "equipier"),
        ):
            if Utilisateur.objects.filter(username=identifiant).exists():
                continue
            affectation = (
                AffectationGarde.objects.filter(
                    creneau=creneau,
                    engin__type__code="VSAV",
                    poste__fonction=fonction,
                    agent__utilisateur__isnull=True,
                )
                .select_related("agent")
                .order_by("poste__ordre")
                .first()
            )
            if affectation is None:
                continue
            utilisateur = Utilisateur.objects.create_user(
                identifiant, password=mot_de_passe, first_name=prenom, last_name="VSAV"
            )
            Habilitation.objects.create(utilisateur=utilisateur, role=Role.AGENT, cis=principal)
            affectation.agent.utilisateur = utilisateur
            affectation.agent.save(update_fields=["utilisateur"])

    def _confirmations(self, principal):
        """Demandes de confirmation des prochains jours, avec quelques réponses déjà reçues."""
        from kazern.planning import confirmations
        from kazern.planning.models import Confirmation

        confirmations.traiter_confirmations()
        for indice, c in enumerate(
            Confirmation.objects.filter(creneau__planning__cis=principal).order_by("debut", "pk")
        ):
            if indice % 3 == 0:
                confirmations.repondre(c, True, canal="demo")
            elif indice == 4:
                confirmations.repondre(c, False, "Contrainte professionnelle", canal="demo")
        self.stdout.write(f"Confirmations demandées : {Confirmation.objects.count()}")

    def _materiel(self, sdis, principal):
        """Incrément 5 : articles, dotations, stocks, matériel suivi, gabarits de vérification et fiches."""
        from kazern.materiel import services as materiel
        from kazern.materiel.models import (
            Anomalie,
            Article,
            DotationType,
            EcheanceEngin,
            Emplacement,
            Engin,
            MaterielSerialise,
            Mouvement,
            SeuilStock,
            StatutEngin,
            TypeEngin,
        )
        from kazern.verifications import services as verifs
        from kazern.verifications.models import Fiche, Gabarit, Periodicite, Planification

        if Gabarit.objects.filter(sdis=sdis).exists():
            return
        chef = get_user_model().objects.get(username="chef")
        referent = get_user_model().objects.get(username="materiel")
        aujourd_hui = timezone.localdate()
        types = {t.code: t for t in TypeEngin.objects.filter(sdis=sdis)}
        engins = {e.type.code: e for e in Engin.objects.filter(cis=principal).select_related("type")}
        vsav, fpt, vl = engins["VSAV"], engins["FPT"], engins["VL"]
        Engin.objects.filter(pk=vsav.pk).update(immatriculation="FD-973-AA", kilometrage=84210, heures_moteur=3120)
        Engin.objects.filter(pk=fpt.pk).update(immatriculation="EZ-512-KP", kilometrage=41850, heures_moteur=2210)
        Engin.objects.filter(pk=vl.pk).update(immatriculation="GA-207-TR", kilometrage=126400)

        def article(code, libelle, categorie="consommable", unite="unité", perissable=False, serialise=False):
            return Article.objects.get_or_create(
                sdis=sdis,
                code=code,
                defaults={
                    "libelle": libelle,
                    "categorie": categorie,
                    "unite": unite,
                    "perissable": perissable,
                    "serialise": serialise,
                },
            )[0]

        a = {
            "o2": article("O2-P", "Bouteille d'oxygène portable", "materiel"),
            "compresses": article("COMP", "Compresses stériles 10×10", unite="sachet", perissable=True),
            "pansements": article("PANS", "Pansements compressifs", perissable=True),
            "gants": article("GANT", "Gants nitrile (boîte)", unite="boîte", perissable=True),
            "serum": article("SERUM", "Sérum physiologique 10 ml", unite="dosette", perissable=True),
            "couvertures": article("COUV", "Couvertures de survie"),
            "colliers": article("COLL", "Lot de colliers cervicaux", "materiel", unite="lot"),
            "tuyaux": article("T70", "Tuyau DN 70 (20 m)", "materiel"),
            "lances": article("LDV", "Lance à débit variable", "materiel"),
            "ari": article("ARI", "Appareil respiratoire isolant", "epi", serialise=True),
            "dsa": article("DSA", "Défibrillateur semi-automatique", "materiel", serialise=True),
            "radio": article("RAD", "Radio portative", "materiel", serialise=True),
        }
        dotations = {
            "VSAV": [
                ("o2", 2, "Cellule sanitaire"),
                ("gants", 2, "Cellule sanitaire"),
                ("couvertures", 4, "Cellule sanitaire"),
                ("colliers", 1, "Cellule sanitaire"),
                ("compresses", 20, "Sac de premiers secours"),
                ("pansements", 6, "Sac de premiers secours"),
                ("serum", 10, "Sac de premiers secours"),
            ],
            "FPT": [("tuyaux", 8, "Coffre arrière"), ("lances", 4, "Coffre gauche")],
        }
        for type_code, lignes in dotations.items():
            for cle, quantite, emplacement in lignes:
                DotationType.objects.get_or_create(
                    type_engin=types[type_code],
                    article=a[cle],
                    emplacement=emplacement,
                    defaults={"quantite": quantite},
                )

        reserve = Emplacement.objects.create(cis=principal, libelle="Réserve pharmacie", ordre=0)
        magasin = Emplacement.objects.create(cis=principal, libelle="Magasin", ordre=1)
        sac = Emplacement.objects.create(cis=principal, engin=vsav, libelle="Sac de premiers secours", ordre=2)
        cellule = Emplacement.objects.create(cis=principal, engin=vsav, libelle="Cellule sanitaire", ordre=3)
        for cle, minimum in (("compresses", 50), ("pansements", 20), ("gants", 5), ("serum", 30)):
            SeuilStock.objects.create(article=a[cle], emplacement=reserve, minimum=minimum)

        def j(n):
            return aujourd_hui + timedelta(days=n)

        entree, transfert, conso = Mouvement.Nature.ENTREE, Mouvement.Nature.TRANSFERT, Mouvement.Nature.CONSOMMATION
        mouvements = (
            (entree, "compresses", 100, None, reserve, j(45)),
            (entree, "compresses", 40, None, reserve, j(220)),
            (entree, "pansements", 21, None, reserve, j(25)),
            (entree, "gants", 10, None, reserve, j(400)),
            (entree, "serum", 30, None, reserve, j(-3)),
            (entree, "serum", 40, None, reserve, j(6)),
            (entree, "couvertures", 16, None, magasin, None),
            (entree, "o2", 4, None, magasin, None),
            (entree, "tuyaux", 20, None, magasin, None),
            (transfert, "compresses", 20, reserve, sac, None),
            (transfert, "pansements", 6, reserve, sac, None),
            (transfert, "serum", 10, reserve, sac, j(6)),
            (transfert, "gants", 2, reserve, cellule, None),
            (transfert, "couvertures", 4, magasin, cellule, None),
            (transfert, "o2", 2, magasin, cellule, None),
            (conso, "compresses", 4, sac, None, None),
            (conso, "pansements", 2, sac, None, None),
        )
        for nature, cle, quantite, source, destination, peremption in mouvements:
            materiel.enregistrer_mouvement(
                nature=nature,
                article=a[cle],
                quantite=quantite,
                source=source,
                destination=destination,
                peremption=peremption,
                par=referent,
            )

        for cle, numero, engin, emplacement, controle in (
            ("ari", "ARI-2291", fpt, "Cabine", 20),
            ("ari", "ARI-2292", fpt, "Cabine", 20),
            ("ari", "ARI-2310", fpt, "Cabine", 190),
            ("ari", "ARI-2311", fpt, "Cabine", -4),
            ("dsa", "DSA-0457", vsav, "Cellule sanitaire", 12),
            ("radio", "RAD-118", vsav, "Cabine", 300),
            ("radio", "RAD-121", fpt, "Cabine", 300),
            ("radio", "RAD-130", None, "", 60),
        ):
            MaterielSerialise.objects.create(
                article=a[cle],
                numero_serie=numero,
                cis=principal,
                engin=engin,
                emplacement=emplacement,
                prochain_controle=j(controle),
            )
        for engin, libelle, n in (
            (vsav, "Contrôle technique", 18),
            (vsav, "Révision constructeur", 120),
            (vsav, "Contrôle cellule sanitaire", 75),
            (fpt, "Contrôle technique", -5),
            (fpt, "Contrôle annuel de la pompe", 45),
            (vl, "Révision", 3),
        ):
            EcheanceEngin.objects.create(engin=engin, libelle=libelle, date=j(n), periodicite_mois=12)
        materiel.changer_disponibilite(
            vl,
            StatutEngin.MAINTENANCE,
            motif="Révision des freins au garage",
            retour_prevu=j(3),
            par=chef,
            systel_confirme=True,
        )

        def element(libelle, type_, **extra):
            return {"id": verifs.nouvel_identifiant(), "libelle": libelle, "type": type_, "critique": False, **extra}

        def section(titre, elements):
            return {"id": verifs.nouvel_identifiant(), "titre": titre, "elements": elements}

        # Chaque engin a plusieurs parties, chacune confiée à un poste de la garde.
        parties = [
            (
                "VSAV — partie conducteur",
                "VSAV",
                "conducteur",
                "Cabine, niveaux, pneus, éclairage, carburant, radio",
                [
                    section(
                        "Extérieur et signalisation",
                        [
                            element("Gyrophares et deux-tons", "etat", critique=True),
                            element("Éclairage et clignotants", "etat"),
                            element("Pneumatiques (état, pression)", "etat"),
                        ],
                    ),
                    section(
                        "Cabine et niveaux",
                        [
                            element("Niveau d'huile moteur", "etat"),
                            element("Carburant", "valeur", min=50, unite="%", aide="Faire le plein sous la moitié"),
                            element("Radio : essai avec le CTA", "etat", critique=True),
                            element("Photo du tableau de bord", "photo"),
                        ],
                    ),
                ],
            ),
            (
                "VSAV — cellule sanitaire",
                "VSAV",
                "equipier",
                "Oxygène, DSA, sacs et consommables",
                [
                    section(
                        "Cellule sanitaire",
                        [
                            element("Pression oxygène principal", "valeur", min=150, unite="bar", critique=True),
                            element("Bouteilles d'oxygène portables", "quantite", article=a["o2"].pk, attendu=2),
                            element("Défibrillateur : voyant vert, électrodes", "etat", critique=True),
                            element("Aspirateur de mucosités", "etat", critique=True),
                            element("Couvertures de survie", "quantite", article=a["couvertures"].pk, attendu=4),
                            element("Gants nitrile", "quantite", article=a["gants"].pk, attendu=2),
                        ],
                    ),
                    section(
                        "Sac de premiers secours",
                        [
                            element("Compresses stériles", "quantite", article=a["compresses"].pk, attendu=20),
                            element("Pansements compressifs", "quantite", article=a["pansements"].pk, attendu=6),
                            element("Sérum physiologique", "quantite", article=a["serum"].pk, attendu=10),
                            element("Dates de péremption contrôlées", "etat"),
                            element("Remarques", "texte"),
                        ],
                    ),
                ],
            ),
            (
                "FPT — partie conducteur",
                "FPT",
                "conducteur",
                "Moteur, pompe, citerne, pneus, éclairage",
                [
                    section(
                        "Moteur et pompe",
                        [
                            element("Niveau d'huile moteur", "etat"),
                            element("Pompe : amorçage et mise en pression", "etat", critique=True),
                            element("Niveau de la citerne", "valeur", min=90, max=100, unite="%"),
                        ],
                    ),
                    section(
                        "Extérieur",
                        [
                            element("Gyrophares et deux-tons", "etat", critique=True),
                            element("Pneumatiques (état, pression)", "etat"),
                            element("Radio : essai avec le CTA", "etat", critique=True),
                        ],
                    ),
                ],
            ),
            (
                "FPT — matériel et ARI",
                "FPT",
                "equipier",
                "ARI, tuyaux, lances, balisage",
                [
                    section(
                        "Armement",
                        [
                            element("Tuyaux DN 70", "quantite", article=a["tuyaux"].pk, attendu=8),
                            element("Lances à débit variable", "quantite", article=a["lances"].pk, attendu=4),
                            element("ARI : pression des bouteilles", "valeur", min=270, unite="bar", critique=True),
                            element("Signalisation et balisage", "etat"),
                        ],
                    ),
                ],
            ),
            (
                "CCF — matériel feux de forêts",
                "CCF",
                "equipier",
                "Réserve d'eau, autoprotection, outils FDF : équipiers formés feux de forêts",
                [
                    section(
                        "Autoprotection et matériel",
                        [
                            element("Rampes d'autoprotection : essai", "etat", critique=True),
                            element("Niveau de la citerne", "valeur", min=90, max=100, unite="%"),
                            element("Outils FDF (battes, pelles, haches)", "etat"),
                            element("Rideaux et couvertures ignifugés", "etat", critique=True),
                        ],
                    ),
                ],
            ),
        ]
        gabarits = {}
        for nom, type_code, fonction, description, sections in parties:
            g = verifs.creer_gabarit(
                sdis,
                nom,
                type_engin=types[type_code],
                structure={"sections": sections},
                description=description,
                fonction=fonction,
            )
            verifs.publier(g.brouillon(), chef)
            Planification.objects.create(
                gabarit=g, cis=principal, periodicite=Periodicite.PRISE_DE_GARDE, fonction=fonction
            )
            gabarits[nom] = g
        hier = aujourd_hui - timedelta(days=1)
        verifs.planifier(hier, principal)
        verifs.planifier(aujourd_hui, principal)

        def remplir(fiche, ecarts=(), auteur=None):
            reponses = {}
            for e in fiche.version.elements():
                if e["type"] == "etat":
                    reponses[e["id"]] = {"etat": "ok"}
                elif e["type"] == "quantite":
                    reponses[e["id"]] = {"valeur": str(fiche.attendus.get(e["id"], e.get("attendu", 0)))}
                elif e["type"] == "valeur":
                    reponses[e["id"]] = {"valeur": str(e.get("max") or (e.get("min", 0) + 20))}
            par_libelle = {e["libelle"]: e["id"] for e in fiche.version.elements()}
            for libelle, reponse in ecarts:
                if libelle in par_libelle:  # chaque partie ne porte que ses propres points
                    reponses[par_libelle[libelle]] = reponse
            if auteur is None:
                agent = fiche.assignee_a
                auteur = agent.utilisateur if agent and agent.utilisateur else chef
            verifs.synchroniser(
                {
                    "saisie": str(uuid.uuid4()),
                    "fiche": str(fiche.uid),
                    "version": fiche.version_id,
                    "reponses": reponses,
                    "signature": SIGNATURE_DEMO,
                    "debut": (timezone.now() - timedelta(minutes=14)).isoformat(),
                    "fin": timezone.now().isoformat(),
                },
                auteur,
                peut_saisir=lambda _: True,
            )

        for fiche in Fiche.objects.filter(cis=principal, prevue_le=hier, engin=vsav):
            remplir(fiche, [("Éclairage et clignotants", {"etat": "nok", "commentaire": "Feu arrière droit grillé"})])
        for fiche in Fiche.objects.filter(cis=principal, prevue_le=hier, engin=fpt):
            remplir(fiche)
        # Retour d'intervention : le conducteur et l'équipier du FPT vérifient chacun leur partie.
        garde = get_user_model().objects.get(username="garde")
        remplir(
            verifs.fiche_ponctuelle(fpt, gabarit=gabarits["FPT — partie conducteur"], par=chef),
            [
                (
                    "Pompe : amorçage et mise en pression",
                    {"etat": "nok", "commentaire": "Désamorçage après 2 min, fuite au presse-étoupe"},
                )
            ],
            auteur=garde,
        )
        remplir(
            verifs.fiche_ponctuelle(fpt, gabarit=gabarits["FPT — matériel et ARI"], par=chef),
            [("Tuyaux DN 70", {"valeur": "6", "commentaire": "2 tuyaux restés sur intervention"})],
            auteur=garde,
        )
        clim = materiel.creer_anomalie(
            principal,
            "VSAV MAT — Climatisation de la cellule faible",
            engin=vsav,
            par=referent,
            description="Température au-dessus de 30 °C dans la cellule après 20 min.",
        )
        materiel.changer_statut(clim, Anomalie.Statut.TRANSMISE, par=referent, destinataire="Atelier départemental")
        porte = materiel.creer_anomalie(
            principal,
            "VSAV MAT — Porte latérale dure à fermer",
            engin=vsav,
            priorite=Anomalie.Priorite.BASSE,
            par=referent,
        )
        materiel.changer_statut(porte, Anomalie.Statut.EN_COURS, par=referent, commentaire="Graissage prévu jeudi")
        radio = materiel.creer_anomalie(principal, "Radio RAD-130 : la batterie ne tient plus la charge", par=referent)
        materiel.changer_statut(radio, Anomalie.Statut.RESOLUE, par=referent, commentaire="Batterie remplacée")
        self.stdout.write(
            f"Matériel et vérifications : {Fiche.objects.count()} fiches, {Anomalie.objects.count()} anomalies"
        )

    def _registre(self, principal):
        """Interventions du mois saisies a posteriori, rapports à chaque étape, main courante et passation."""
        from datetime import time

        from kazern.core.temps import instant_local
        from kazern.materiel.models import Article, Emplacement, Engin
        from kazern.registre import services as registre
        from kazern.registre.models import EvenementMainCourante, Intervention, MaterielRapport, Rapport, Victime

        if Intervention.objects.filter(cis=principal).exists():
            return
        Utilisateur = get_user_model()
        chef, garde = Utilisateur.objects.get(username="chef"), Utilisateur.objects.get(username="garde")
        maintenant = timezone.localtime()
        compresses = Article.objects.filter(code="COMP").first()
        couvertures = Article.objects.filter(code="COUV").first()
        colliers = Article.objects.filter(code="COLL").first()
        sac = Emplacement.objects.filter(cis=principal, libelle="Sac de premiers secours").first()
        reserve = Emplacement.objects.filter(cis=principal, libelle="Réserve pharmacie").first()
        # (jours avant, heure, nature, commune, adresse, engins, minutes départ/arrivée/fin/retour, étape)
        scenarios = [
            (8, "03:12", "sap", "Matoury", "Cité Copaya", ["VSAV"], (3, 11, 52, 78), "valide"),
            (7, "14:40", "incendie", "Matoury", "Route de la Levée", ["FPT"], (2, 9, 74, 96), "valide"),
            (7, "21:05", "avp", "Matoury", "RN1, rond-point Balata", ["VSAV", "FPT"], (2, 8, 65, 88), "valide"),
            (6, "09:18", "sap", "Rémire-Montjoly", "Avenue Gustave Charlery", ["VSAV"], (3, 14, 47, 70), "valide"),
            (5, "11:50", "divers", "Matoury", "Lotissement Concorde", ["VL"], (4, 12, 35, 49), "valide"),
            (5, "18:22", "sap", "Matoury", "Bourg, place de l'église", ["VSAV"], (2, 7, 41, 66), "corrige"),
            (4, "06:47", "sap", "Macouria", "Soula", ["VSAV"], (3, 16, 58, 90), "valide"),
            (3, "16:03", "incendie", "Matoury", "Savane Larivot", ["FPT"], (3, 13, 120, 141), "valide"),
            (2, "02:31", "sap", "Matoury", "Rue des Palmistes", ["VSAV"], (2, 9, 44, 71), "a_valider"),
            (1, "13:15", "avp", "Matoury", "RN2, PK 6", ["VSAV", "FPT"], (2, 10, 55, 80), "a_valider"),
            (1, "20:48", "divers", "Matoury", "Chemin Morthium", ["FPT"], (3, 15, 40, 58), "retard"),
            (0, "05:10", "sap", "Matoury", "Résidence Les Ibis", ["VSAV"], (2, 8, 37, 59), "brouillon"),
        ]
        textes = {
            "sap": (
                "Personne consciente au sol, entourage présent.",
                "Bilan, mise en sécurité, conditionnement, transport après régulation.",
            ),
            "incendie": (
                "Feu déclaré, fumées visibles à l'arrivée, aucun impliqué.",
                "Reconnaissance, établissement d'une lance, extinction, déblai et surveillance.",
            ),
            "avp": (
                "Deux véhicules impliqués, chaussée partiellement obstruée.",
                "Balisage, sécurisation des véhicules, prise en charge des impliqués.",
            ),
            "divers": ("Demande d'assistance sans urgence vitale.", "Intervention réalisée, situation normalisée."),
        }
        details = {
            "sap": {"lieu": "Domicile", "contexte": "Malaise"},
            "incendie": {"objet": "Végétation", "surface": 1200.0, "eau": 6.0},
            "avp": {"vehicules": 2.0, "balisage": True},
            "divers": {"type": "Nid d'insectes"},
        }
        numero = 260_100
        equipage = list(
            Agent.objects.filter(affectations__cis=principal, affectations__principale=True).order_by("matricule")
        )[:10]
        rang = 0
        for jours, heure, nature, commune, adresse, codes, minutes, etape in scenarios:
            jour = maintenant.date() - timedelta(days=jours)
            h, m = (int(x) for x in heure.split(":"))
            alerte = instant_local(jour, time(h, m))
            if alerte + timedelta(minutes=minutes[3]) > maintenant:
                alerte = maintenant - timedelta(minutes=minutes[3] + 30)
            pre = registre.pre_remplir(principal, alerte)
            engins = [e for e in Engin.objects.filter(cis=principal) if e.type.code in codes]
            personnel = [
                (a.agent, a.engin, a.poste.fonction if a.poste else "", a.poste.libelle if a.poste else "")
                for a in pre.personnel
                if a.engin in engins
            ]
            if not personnel:  # garde passée sans feuille de garde dans la démo : équipage type
                postes = [("chef_agres", "Chef d'agrès"), ("conducteur", "Conducteur"), ("equipier", "Équipier")]
                for engin in engins:
                    for fonction, libelle in postes:
                        personnel.append((equipage[rang % len(equipage)], engin, fonction, libelle))
                        rang += 1
            numero += 7
            intervention = registre.enregistrer_intervention(
                principal,
                {
                    "numero_systel": f"973-{numero}",
                    "nature": nature,
                    "commune": commune,
                    "adresse": adresse,
                    "alerte": alerte,
                    "depart": alerte + timedelta(minutes=minutes[0]),
                    "arrivee": alerte + timedelta(minutes=minutes[1]),
                    "fin": alerte + timedelta(minutes=minutes[2]),
                    "retour": alerte + timedelta(minutes=minutes[3]),
                },
                engins=engins,
                personnel=personnel,
                par=garde,
            )
            for rapport in intervention.rapports.all():
                if etape in ("brouillon", "retard"):
                    if etape == "retard":
                        Rapport.objects.filter(pk=rapport.pk).update(relances=1)
                    continue
                situation, actions = textes[nature]
                rapport.situation, rapport.actions, rapport.redacteur = situation, actions, garde
                rapport.details = details[nature]
                rapport.partenaires = (
                    ["SAMU / SMUR"] if nature == "sap" else (["Gendarmerie"] if nature == "avp" else [])
                )
                rapport.save()
                if nature in ("sap", "avp") and rapport.engin and rapport.engin.type.code == "VSAV":
                    Victime.objects.create(
                        rapport=rapport,
                        nombre=1,
                        tranche_age="65+" if nature == "sap" else "25-64",
                        sexe="f",
                        gravite="legere",
                        devenir="transport",
                    )
                    if compresses and sac:
                        MaterielRapport.objects.create(
                            rapport=rapport, nature="consomme", article=compresses, emplacement=sac, quantite=2
                        )
                    if couvertures and reserve and nature == "avp":
                        MaterielRapport.objects.create(
                            rapport=rapport, nature="consomme", article=couvertures, emplacement=reserve, quantite=1
                        )
                if etape == "corrige" and colliers:
                    MaterielRapport.objects.create(
                        rapport=rapport,
                        nature="endommage",
                        article=colliers,
                        quantite=1,
                        commentaire="Fermeture cassée",
                    )
                registre.soumettre(rapport, garde)
                if etape == "a_valider":
                    continue
                registre.valider(rapport, chef, "RAS")
                if etape == "corrige":
                    nouveau = registre.corriger(rapport, chef, "Devenir de la victime rectifié après appel du SAMU")
                    nouveau.victimes.update(devenir="confie")
                    registre.soumettre(nouveau, chef)
                    registre.valider(nouveau, chef, "")
        hier = maintenant - timedelta(days=1)
        for decalage, categorie, texte in [
            (
                timedelta(days=2, hours=3),
                "visite",
                "Visite du maire et de deux élus : présentation du VSAV et des locaux.",
            ),
            (
                timedelta(days=1, hours=5),
                "livraison",
                "Livraison pharmacie : 2 cartons de compresses, 1 carton de gants, rangés en réserve.",
            ),
            (
                timedelta(hours=26),
                "incident",
                "Coupure d'électricité de 20 minutes, groupe électrogène démarré, portes de remise ouvertes à la main.",
            ),
            (
                timedelta(hours=4),
                "consigne",
                "Rappel : pleins des engins à faire avant 18 h, station de Balata fermée demain.",
            ),
        ]:
            registre.ajouter_evenement(principal, categorie, texte, garde, horodatage=maintenant - decalage)
        passation = registre.creer_passation(
            principal,
            garde,
            points="Garde chargée en fin de journée (3 SAP). Rapport du chemin Morthium à rédiger. FPT : vérifier la pompe avant tout départ.",
            materiel_manquant="Couvertures de survie : 2 restantes dans le VSAV.",
        )
        EvenementMainCourante.objects.filter(categorie="passation", cis=principal).update(
            horodatage=hier.replace(hour=7, minute=25)
        )
        type(passation).objects.filter(pk=passation.pk).update(horodatage=hier.replace(hour=7, minute=25))
        self.stdout.write(f"Interventions enregistrées : {Intervention.objects.filter(cis=principal).count()}")

    def _aptitudes_sssm(self, principal):
        """Inaptitudes pour le tableau du référent SSSM (P8). Ajoutées seulement si le centre n'en a aucune."""
        from kazern.personnel.models import StatutAptitude
        from kazern.personnel.selectors import agents_du_cis

        agents = list(agents_du_cis([principal.pk]).order_by("nom", "prenom"))
        # Le statut est chiffré : impossible de filtrer en base, la vérification se fait en Python.
        if len(agents) < 6 or any(
            a.statut == StatutAptitude.INAPTE_TEMPORAIRE for a in Aptitude.objects.filter(agent__in=agents)
        ):
            return
        referent = get_user_model().objects.get(username="aptitude")
        aujourd_hui = timezone.localdate()
        for agent, jours in ((agents[2], 35), (agents[5], 12)):
            Aptitude.objects.create(
                agent=agent,
                statut=StatutAptitude.INAPTE_TEMPORAIRE,
                decide_le=aujourd_hui - timedelta(days=20),
                valide_jusqu_au=aujourd_hui + timedelta(days=jours),
                saisi_par=referent,
            )
        self.stdout.write("Aptitude : 2 inaptitudes temporaires ajoutées.")

    def _documents(self, principal):
        """Charte du centre (sans logo : le centre dépose les siens) et documents à chaque étape."""
        from kazern.documents import services as documents
        from kazern.documents.models import Charte, DocumentCIS

        Charte.objects.get_or_create(
            cis=principal,
            defaults={
                "intitule": f"Service départemental d'incendie et de secours — {principal.groupement.sdis.nom}",
                "adresse": "Adresse du centre à compléter\n97351 Matoury",
                "telephone": "0594 00 00 00",
                "ville": "Matoury",
                "pied_de_page": "Document interne au centre — ne pas diffuser à l'extérieur",
            },
        )
        if DocumentCIS.objects.filter(cis=principal).exists():
            return
        Utilisateur = get_user_model()
        chef, garde = Utilisateur.objects.get(username="chef"), Utilisateur.objects.get(username="garde")
        sapeur = Utilisateur.objects.filter(username="agent").first()
        agent_sapeur = getattr(sapeur, "agent", None)
        jour = timezone.localdate()
        personnes = documents.personnes_du_cis(principal)

        def rediger(type_, auteur, objet, corps, **champs):
            return documents.enregistrer_brouillon(
                DocumentCIS(
                    cis=principal,
                    type=type_,
                    objet=objet,
                    date_document=champs.pop("date_document", jour),
                    corps=corps,
                    signataire=documents.nom_affiche(auteur),
                    qualite_signataire=champs.pop("qualite", ""),
                    **champs,
                ),
                auteur,
            )

        note = rediger(
            "note_service",
            chef,
            "Tenue et propreté de la remise",
            "À compter du lundi, la remise est balayée et les engins lavés à chaque relève.\n\n"
            "- Chef de garde montant : contrôle visuel\n- Équipe descendante : nettoyage\n\n"
            "Les chefs de garde veillent à l'application de la présente note.",
            date_document=jour - timedelta(days=6),
            qualite="Chef de centre",
            champs={"application": (jour - timedelta(days=3)).isoformat()},
            roles_lecteurs=["agent"],
        )
        note = documents.diffuser(note, personnes, chef)
        for destinataire in note.destinataires.select_related("utilisateur")[: max(1, len(personnes) // 2)]:
            documents.accuser_lecture(note, destinataire.utilisateur)
        compte_rendu = rediger(
            "compte_rendu",
            garde,
            "Manœuvre secours routier",
            "Points abordés\n- Calage et stabilisation\n- Découpe de pavillon\n\n"
            "Décisions\n- Refaire la manœuvre de nuit le mois prochain",
            qualite="Chef de garde",
            champs={"date_reunion": f"{(jour - timedelta(days=2)).isoformat()}T19:00", "lieu": "Cour du centre"},
            roles_lecteurs=["chef_agres"],
        )
        # Circuit (P7.2) : le chef de garde soumet, le chef de centre signe, puis le chef de garde diffuse.
        compte_rendu = documents.soumettre(compte_rendu, garde)
        compte_rendu = documents.valider(compte_rendu, chef, qualite="Chef de centre")
        documents.diffuser(compte_rendu, [chef], garde)
        if agent_sapeur is not None:
            convocation = rediger(
                "convocation",
                chef,
                "Visite médicale d'aptitude",
                "Vous êtes prié(e) de vous présenter à la date, à l'heure et au lieu indiqués ci-dessus.\n\n"
                "En cas d'empêchement, prévenez votre chef de centre au plus tôt.",
                qualite="Chef de centre",
                agent_concerne=agent_sapeur,
                champs={
                    "rendez_vous": f"{(jour + timedelta(days=12)).isoformat()}T08:30",
                    "lieu": "Pôle santé du SDIS",
                    "motif": "Visite médicale périodique",
                    "a_prevoir": "Carnet de vaccination, lunettes de vue",
                },
            )
            documents.diffuser(convocation, [], chef)
        rediger(
            "rapport",
            garde,
            "Panne de la pompe du FPT",
            "Faits :\nLa pompe n'a pas amorcé lors de la vérification du matin.\n\n"
            "Propositions :\nPasser l'engin en maintenance.",
            qualite="Chef de garde",
            champs={"a_l_attention": "Monsieur le chef de centre", "evenement": "Vérification du matin"},
        )
        self.stdout.write(f"Documents du centre : {DocumentCIS.objects.filter(cis=principal).count()}")

    def _calendrier_formations(self, sdis, principal):
        """Calendrier annuel (P9.2) : une formation par week-ends, une en soirée, un bloc. Ajout seul."""
        from datetime import datetime, time

        from kazern.competences.models import Competence
        from kazern.personnel.selectors import agents_du_cis
        from kazern.rh import formations
        from kazern.rh.models import SessionFormation

        if SessionFormation.objects.filter(cis=principal).exclude(modalite="unique").exists():
            return
        chef = get_user_model().objects.get(username="chef")
        competences = list(Competence.objects.filter(sdis=sdis, active=True).order_by("code")[:3])
        if not competences:
            return
        tz = timezone.get_current_timezone()
        aujourd_hui = timezone.localdate()
        samedi = aujourd_hui + timedelta(days=(5 - aujourd_hui.weekday()) % 7 or 7)
        lundi = aujourd_hui + timedelta(days=7 - aujourd_hui.weekday())
        agents = list(agents_du_cis([principal.pk]).order_by("nom", "prenom"))
        plan = [
            (
                "initiale",
                "week_ends",
                "Formation initiale équipier — modules week-end",
                samedi,
                samedi + timedelta(days=22),
                time(8),
                time(17),
                "1111100",
                10,
                agents[:6],
            ),
            (
                "fmpa",
                "soirees",
                "FMPA en soirée — mardi et jeudi",
                lundi,
                lundi + timedelta(days=25),
                time(18, 30),
                time(21, 30),
                "0101000",
                None,
                agents[6:12],
            ),
            (
                "recyclage",
                "bloc",
                "Stage de recyclage sur trois jours",
                lundi + timedelta(days=35),
                lundi + timedelta(days=37),
                time(8),
                time(17),
                "1111100",
                8,
                agents[:10],
            ),
        ]
        for i, (nature, modalite, intitule, d0, d1, h0, h1, jours, places, inscrits) in enumerate(plan):
            session = formations.enregistrer_session(
                SessionFormation(
                    cis=principal,
                    nature=nature,
                    competence=competences[i % len(competences)],
                    intitule=intitule,
                    modalite=modalite,
                    jours=jours,
                    debut=datetime.combine(d0, h0, tzinfo=tz),
                    fin=datetime.combine(d1, h1, tzinfo=tz),
                    lieu="Plateau technique de Matoury",
                    formateurs="Cne Formateur, Sgt Moniteur",
                    places=places,
                    heures=12 if nature == "fmpa" else 0,
                ),
                chef,
            )
            formations.inscrire(session, inscrits, chef)

    def _rh(self, sdis, principal):
        """Habillement (articles, dotations, tailles, stock, demandes), visites, formations, dossiers."""
        from django.core.files.uploadedfile import SimpleUploadedFile

        from kazern.competences.models import Competence
        from kazern.personnel import services as personnel
        from kazern.personnel.models import Document
        from kazern.personnel.selectors import agents_du_cis
        from kazern.rh import formations, habillement, visites
        from kazern.rh.models import (
            ArticleTenue,
            DemandeTenue,
            DetentionTenue,
            DotationTenue,
            SessionFormation,
            TaillesAgent,
            VisiteMedicale,
        )

        if ArticleTenue.objects.filter(sdis=sdis).exists():
            return
        Utilisateur = get_user_model()
        rh = Utilisateur.objects.get(username="rh")
        chef = Utilisateur.objects.get(username="chef")
        agents = list(agents_du_cis([principal.pk]).filter(actif=True).order_by("matricule"))
        articles = {}
        for code, libelle, taille in [
            ("VESTE-F1", "Veste de protection F1", "veste"),
            ("PANT-F1", "Pantalon F1", "pantalon"),
            ("POLO", "Polo manches courtes", "haut"),
            ("TSHIRT", "Tee-shirt", "haut"),
            ("RANGERS", "Rangers d'intervention", "chaussures"),
            ("CASQ", "Casquette", "tete"),
            ("GANTS", "Gants d'intervention", "gants"),
            ("CEINT", "Ceinturon", "unique"),
        ]:
            articles[code] = ArticleTenue.objects.create(sdis=sdis, code=code, libelle=libelle, type_taille=taille)
        for code, quantite, statut in [
            ("VESTE-F1", 1, ""),
            ("PANT-F1", 2, ""),
            ("POLO", 3, ""),
            ("TSHIRT", 3, ""),
            ("RANGERS", 1, ""),
            ("CASQ", 1, ""),
            ("GANTS", 1, ""),
            ("CEINT", 1, ""),
            ("PANT-F1", 3, "spp"),
            ("POLO", 4, "spp"),
        ]:
            DotationTenue.objects.create(sdis=sdis, article=articles[code], quantite=quantite, statut=statut)
        tailles_possibles = ["S", "M", "L", "XL"]
        for i, agent in enumerate(agents):
            if i % 7 == 6:
                continue  # quelques agents sans tailles : à renseigner
            taille = tailles_possibles[i % 4]
            TaillesAgent.objects.create(
                agent=agent,
                veste=taille,
                pantalon=str(38 + 2 * (i % 5)),
                chaussures=str(39 + i % 7),
                haut=taille,
                tete=str(55 + i % 5),
                gants=str(8 + i % 3),
            )
            mesures = TaillesAgent.objects.get(agent=agent)
            for article, quantite in habillement.dotation_requise(
                agent, DotationTenue.objects.filter(sdis=sdis)
            ).items():
                manque = 1 if i % 4 == 1 and article.code in ("POLO", "RANGERS") else 0
                if quantite - manque > 0:
                    DetentionTenue.objects.create(
                        agent=agent,
                        article=article,
                        taille=mesures.taille_pour(article.type_taille),
                        quantite=quantite - manque,
                    )
        for code, taille, quantite in [
            ("POLO", "M", 6),
            ("POLO", "L", 4),
            ("TSHIRT", "M", 10),
            ("CEINT", "", 3),
            ("RANGERS", "42", 1),
            ("GANTS", "9", 2),
        ]:
            habillement.mouvement(
                principal, articles[code], taille, quantite, "entree", rh, commentaire="Stock initial"
            )
        suite = [
            ("POLO", "usure", [DemandeTenue.Etat.DISPONIBLE]),
            ("RANGERS", "usure", [DemandeTenue.Etat.COMMANDEE]),
            ("TSHIRT", "taille", [DemandeTenue.Etat.DISPONIBLE, DemandeTenue.Etat.DISTRIBUEE]),
            ("GANTS", "perte", []),
        ]
        for i, (code, motif, etapes) in enumerate(suite):
            agent = agents[1 + 4 * i] if len(agents) > 1 + 4 * i else agents[0]
            mesures = TaillesAgent.objects.filter(agent=agent).first() or TaillesAgent(agent=agent)
            article = articles[code]
            demande = habillement.demander(
                DemandeTenue(
                    agent=agent,
                    cis=principal,
                    article=article,
                    motif=motif,
                    quantite=1,
                    taille=mesures.taille_pour(article.type_taille) or "M",
                ),
                agent.utilisateur or rh,
            )
            for etape in etapes:
                try:
                    habillement.avancer(demande, etape, rh)
                except ValidationError:
                    break

        # Visites : rendez-vous pour les échues, convocation préparée pour la première.
        suivi = [s for s in visites.suivi(agents) if s.categorie != visites.A_JOUR][:3]
        for n, ligne in enumerate(suivi):
            visite = visites.planifier(
                VisiteMedicale(
                    agent=ligne.agent,
                    cis=principal,
                    nature=VisiteMedicale.Nature.PERIODIQUE,
                    rendez_vous=timezone.now().replace(hour=12, minute=0, second=0, microsecond=0)
                    + timedelta(days=7 + n),
                    lieu="Pôle santé du SDIS, Cayenne",
                ),
                rh,
            )
            if n == 0:
                visites.generer_convocation(visite, rh)

        # Formations : un recyclage à venir avec les concernés, une FMPA passée avec un absent.
        competence = (
            Competence.objects.filter(sdis=sdis, duree_validite_mois__isnull=False)
            .annotate(titulaires=Count("detenteurs"))
            .order_by("-titulaires", "code")
            .first()
        )
        if competence:
            debut = timezone.now().replace(hour=11, minute=0, second=0, microsecond=0) + timedelta(days=14)
            session = formations.enregistrer_session(
                SessionFormation(
                    cis=principal,
                    nature="recyclage",
                    competence=competence,
                    intitule=f"Recyclage {competence.libelle}",
                    debut=debut,
                    fin=debut + timedelta(hours=7),
                    lieu="Plateau technique",
                    places=12,
                ),
                chef,
            )
            concernes = [a for a, _ in formations.concernes(session, agents)]
            if not concernes:  # tous à jour : on inscrit les titulaires, comme un recyclage anticipé
                titulaires = set(competence.detenteurs.values_list("agent_id", flat=True))
                concernes = [a for a in agents if a.id in titulaires]
            formations.inscrire(session, concernes[:8], chef)
            passee = SessionFormation.objects.create(
                cis=principal,
                nature="fmpa",
                competence=competence,
                intitule=f"FMPA {competence.libelle}",
                debut=timezone.now() - timedelta(days=20),
                fin=timezone.now() - timedelta(days=20) + timedelta(hours=4),
                lieu="CIS Matoury",
                heures=4,
                cree_par=chef,
            )
            formations.inscrire(passee, agents[:5], chef)
            formations.cloturer(passee, {a.id for a in agents[:4]}, chef)

        # Dossiers : arrêtés d'engagement et de nomination, une pièce expirée.
        pdf = b"%PDF-1.4\n% Document de demonstration Kazern Pilot\n"
        for i, agent in enumerate(agents[:6]):
            for type_, titre, jour, echeance in [
                ("arrete_engagement", "Arrêté d'engagement", date(2021, 3, 1), date(2026, 3, 1) if i == 2 else None),
                ("arrete_nomination", f"Arrêté de nomination — {agent.grade or 'grade'}", date(2023, 9, 1), None),
            ]:
                if not Document.objects.filter(agent=agent, type=type_).exists():
                    personnel.deposer_document(
                        agent,
                        rh,
                        SimpleUploadedFile(f"{type_}.pdf", pdf, content_type="application/pdf"),
                        type=type_,
                        titre=titre,
                        date_document=jour,
                        echeance=echeance,
                    )
        self.stdout.write(f"RH : {len(articles)} articles de tenue, {DemandeTenue.objects.count()} demandes.")


# PNG 1×1 transparent : signature fictive des fiches de démonstration.
SIGNATURE_DEMO = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)
