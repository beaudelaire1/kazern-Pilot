"""Jeu de données fictif pour la démonstration et la recette (jamais de données réelles, spec 23.1)."""

import random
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
        self.stdout.write(
            self.style.SUCCESS(
                f"Démo prête : comptes chef, garde, rh, agent, aptitude (mot de passe : {mot_de_passe})."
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
