"""Jeu de données fictif pour la démonstration et la recette (jamais de données réelles, spec 23.1)."""

import random
import uuid
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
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
    help = "Crée un jeu de données fictif complet (2 CIS, agents, compétences, comptes de démonstration)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--mot-de-passe", default="Demo-Kazern-973", help="Mot de passe des comptes de démonstration"
        )
        parser.add_argument("--agents", type=int, default=40)

    @transaction.atomic
    def handle(self, *args, mot_de_passe, agents, **options):
        call_command("initialiser_referentiels", stdout=self.stdout)
        aleatoire = random.Random(973)  # noqa: S311 — données fictives reproductibles
        sdis = SDIS.objects.order_by("pk").first()
        groupement, _ = Groupement.objects.get_or_create(sdis=sdis, nom="Groupement Centre")
        cayenne, _ = CIS.objects.get_or_create(groupement=groupement, code="CAY", defaults={"nom": "Cayenne"})
        matoury, _ = CIS.objects.get_or_create(groupement=groupement, code="MAT", defaults={"nom": "Matoury"})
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
        aujourd_hui = timezone.localdate()

        for i in range(agents):
            statut, grade, codes, codes_titres = PROFILS[i % len(PROFILS)]
            cis = cayenne if i % 4 else matoury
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
            if statut == "spv" and i % 3 == 0:
                AffectationCIS.objects.create(
                    agent=agent, cis=matoury if cis == cayenne else cayenne, principale=False, debut=agent.date_entree
                )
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
            ("chef", "Chef", "de centre", Role.CHEF_CENTRE, cayenne, 0),
            ("garde", "Chef", "de garde", Role.CHEF_GARDE, cayenne, 1),
            ("rh", "Gestion", "RH", Role.GESTIONNAIRE_RH, None, None),
            ("agent", "Agent", "SPV", Role.AGENT, cayenne, 5),
            ("materiel", "Référent", "matériel", Role.REFERENT_MATERIEL, cayenne, 3),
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
        self._planning(sdis, cayenne, matoury, aleatoire)
        self._materiel(sdis, cayenne)
        self.stdout.write(
            self.style.SUCCESS(
                f"Démo prête : comptes chef, garde, materiel, rh, agent, aptitude (mot de passe : {mot_de_passe})."
            )
        )

    def _planning(self, sdis, cayenne, matoury, aleatoire):
        """Engins, créneaux, équipes SPP en 24/48, disponibilités SPV, planning du mois généré et publié."""
        from datetime import time

        from dateutil.relativedelta import relativedelta

        from kazern.core.temps import periode_creneau
        from kazern.materiel.models import Engin, TypeEngin
        from kazern.planning import services
        from kazern.planning.models import Cycle, Disponibilite, Equipe, ModeleCreneau, Planning

        if ModeleCreneau.objects.filter(cis__in=[cayenne, matoury]).exists():
            return
        types = {t.code: t for t in TypeEngin.objects.filter(sdis=sdis)}
        for cis, engins in ((cayenne, ["VSAV", "FPT", "VL"]), (matoury, ["VSAV", "CCF"])):
            for ordre, code in enumerate(engins):
                Engin.objects.create(
                    cis=cis,
                    type=types[code],
                    indicatif=f"{code} {cis.code}",
                    numero_parc=f"{cis.code}-{ordre + 1:02d}",
                    ordre=ordre,
                )
        garde = ModeleCreneau.objects.create(
            cis=cayenne, libelle="Garde 24 h", code="24H", heure_debut=time(7, 30), duree_heures=24
        )
        ModeleCreneau.objects.create(
            cis=matoury, libelle="Jour", code="J", heure_debut=time(7), duree_heures=12, ordre=0
        )
        nuit = ModeleCreneau.objects.create(
            cis=matoury, libelle="Nuit", code="N", heure_debut=time(19), duree_heures=12, nuit=True, ordre=1
        )
        spp = list(
            Agent.objects.filter(affectations__cis=cayenne, affectations__principale=True, statut="spp").order_by(
                "matricule"
            )
        )
        equipes = []
        for indice, nom in enumerate("ABC"):
            equipe = Equipe.objects.create(cis=cayenne, nom=nom)
            equipe.membres.set(spp[indice::3])
            equipes.append(equipe.pk)
        aujourd_hui = timezone.localdate()
        mois = aujourd_hui.replace(day=1)
        Cycle.objects.create(cis=cayenne, libelle="SPP 24/48", modele=garde, date_reference=mois, sequence=equipes)
        # Disponibilités prévisionnelles des SPV : environ un créneau sur trois.
        for cis, modeles in ((cayenne, [garde]), (matoury, list(ModeleCreneau.objects.filter(cis=matoury)))):
            spv = Agent.objects.filter(affectations__cis=cis, statut="spv").distinct()
            for agent in spv:
                jour = mois
                while jour < mois + relativedelta(months=2):
                    for modele in modeles:
                        if aleatoire.random() < (0.45 if modele == nuit else 0.33):
                            debut, fin = periode_creneau(jour, modele.heure_debut, timedelta(hours=modele.duree_heures))
                            Disponibilite.objects.get_or_create(
                                agent=agent, modele=modele, jour=jour, defaults={"cis": cis, "debut": debut, "fin": fin}
                            )
                    jour += timedelta(days=1)
        chef = get_user_model().objects.get(username="chef")
        for cis in (cayenne, matoury):
            planning = services.creer_planning(cis, mois)
            services.appliquer_proposition(planning, chef)
            if cis == cayenne:
                services.publier(planning, chef)
            services.creer_planning(cis, mois + relativedelta(months=1))
        self.stdout.write(f"Plannings créés : {Planning.objects.count()}")
        self._confirmations(cayenne)

    def _confirmations(self, cayenne):
        """Demandes de confirmation des prochains jours, avec quelques réponses déjà reçues."""
        from kazern.planning import confirmations
        from kazern.planning.models import Confirmation

        confirmations.traiter_confirmations()
        for indice, c in enumerate(Confirmation.objects.filter(creneau__planning__cis=cayenne).order_by("debut", "pk")):
            if indice % 3 == 0:
                confirmations.repondre(c, True, canal="demo")
            elif indice == 4:
                confirmations.repondre(c, False, "Contrainte professionnelle", canal="demo")
        self.stdout.write(f"Confirmations demandées : {Confirmation.objects.count()}")

    def _materiel(self, sdis, cayenne):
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
        engins = {e.type.code: e for e in Engin.objects.filter(cis=cayenne).select_related("type")}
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

        reserve = Emplacement.objects.create(cis=cayenne, libelle="Réserve pharmacie", ordre=0)
        magasin = Emplacement.objects.create(cis=cayenne, libelle="Magasin", ordre=1)
        sac = Emplacement.objects.create(cis=cayenne, engin=vsav, libelle="Sac de premiers secours", ordre=2)
        cellule = Emplacement.objects.create(cis=cayenne, engin=vsav, libelle="Cellule sanitaire", ordre=3)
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
                cis=cayenne,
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

        structure_vsav = {
            "sections": [
                section(
                    "Extérieur et signalisation",
                    [
                        element("Gyrophares et deux-tons", "etat", critique=True),
                        element("Éclairage et clignotants", "etat"),
                        element("Pneumatiques (état, pression)", "etat"),
                        element("Carburant", "valeur", min=50, unite="%", aide="Faire le plein sous la moitié"),
                    ],
                ),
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
                    ],
                ),
                section("Pour finir", [element("Remarques", "texte"), element("Photo du tableau de bord", "photo")]),
            ]
        }
        structure_fpt = {
            "sections": [
                section(
                    "Moteur et pompe",
                    [
                        element("Niveau d'huile moteur", "etat"),
                        element("Pompe : amorçage et mise en pression", "etat", critique=True),
                        element("Niveau de la citerne", "valeur", min=90, max=100, unite="%"),
                    ],
                ),
                section(
                    "Armement",
                    [
                        element("Tuyaux DN 70", "quantite", article=a["tuyaux"].pk, attendu=8),
                        element("Lances à débit variable", "quantite", article=a["lances"].pk, attendu=4),
                        element("ARI : pression des bouteilles", "valeur", min=270, unite="bar", critique=True),
                        element("Signalisation et balisage", "etat"),
                    ],
                ),
            ]
        }
        g_vsav = verifs.creer_gabarit(
            sdis,
            "Prise de garde VSAV",
            type_engin=types["VSAV"],
            structure=structure_vsav,
            description="Contrôle complet à chaque relève",
        )
        g_fpt = verifs.creer_gabarit(sdis, "Vérification FPT", type_engin=types["FPT"], structure=structure_fpt)
        for g in (g_vsav, g_fpt):
            verifs.publier(g.brouillon(), chef)
        Planification.objects.create(gabarit=g_vsav, cis=cayenne, periodicite=Periodicite.PRISE_DE_GARDE)
        Planification.objects.create(gabarit=g_fpt, cis=cayenne, periodicite=Periodicite.PRISE_DE_GARDE)
        Planification.objects.create(
            gabarit=g_fpt,
            cis=cayenne,
            periodicite=Periodicite.HEBDOMADAIRE,
            jour_semaine=0,
            fonction="conducteur",
            delai_heures=8,
        )
        hier = aujourd_hui - timedelta(days=1)
        verifs.planifier(hier, cayenne)
        verifs.planifier(aujourd_hui, cayenne)

        def remplir(fiche, ecarts=(), auteur=None):
            reponses = {}
            for e in fiche.version.elements():
                if e["type"] == "etat":
                    reponses[e["id"]] = {"etat": "ok"}
                elif e["type"] == "quantite":
                    reponses[e["id"]] = {"valeur": str(fiche.attendus.get(e["id"], e.get("attendu", 0)))}
                elif e["type"] == "valeur":
                    reponses[e["id"]] = {"valeur": str(e.get("max") or (e.get("min", 0) + 20))}
            for libelle, reponse in ecarts:
                reponses[next(e["id"] for e in fiche.version.elements() if e["libelle"] == libelle)] = reponse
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

        for fiche in Fiche.objects.filter(cis=cayenne, prevue_le=hier, engin=vsav):
            remplir(fiche, [("Éclairage et clignotants", {"etat": "nok", "commentaire": "Feu arrière droit grillé"})])
        for fiche in Fiche.objects.filter(cis=cayenne, prevue_le=hier, engin=fpt):
            remplir(fiche)
        apres = verifs.fiche_ponctuelle(fpt, gabarit=g_fpt, par=chef)
        remplir(
            apres,
            [
                (
                    "Pompe : amorçage et mise en pression",
                    {"etat": "nok", "commentaire": "Désamorçage après 2 min, fuite au presse-étoupe"},
                ),
                ("Tuyaux DN 70", {"valeur": "6", "commentaire": "2 tuyaux restés sur intervention"}),
            ],
            auteur=get_user_model().objects.get(username="garde"),
        )
        clim = materiel.creer_anomalie(
            cayenne,
            "VSAV CAY — Climatisation de la cellule faible",
            engin=vsav,
            par=referent,
            description="Température au-dessus de 30 °C dans la cellule après 20 min.",
        )
        materiel.changer_statut(clim, Anomalie.Statut.TRANSMISE, par=referent, destinataire="Atelier départemental")
        porte = materiel.creer_anomalie(
            cayenne,
            "VSAV CAY — Porte latérale dure à fermer",
            engin=vsav,
            priorite=Anomalie.Priorite.BASSE,
            par=referent,
        )
        materiel.changer_statut(porte, Anomalie.Statut.EN_COURS, par=referent, commentaire="Graissage prévu jeudi")
        radio = materiel.creer_anomalie(cayenne, "Radio RAD-130 : la batterie ne tient plus la charge", par=referent)
        materiel.changer_statut(radio, Anomalie.Statut.RESOLUE, par=referent, commentaire="Batterie remplacée")
        self.stdout.write(
            f"Matériel et vérifications : {Fiche.objects.count()} fiches, {Anomalie.objects.count()} anomalies"
        )


# PNG 1×1 transparent : signature fictive des fiches de démonstration.
SIGNATURE_DEMO = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)
