from django.core.management.base import BaseCommand

from kazern.materiel import armement
from kazern.organisation import referentiels
from kazern.organisation.models import SDIS


class Command(BaseCommand):
    help = "Crée le SDIS de l'instance s'il n'existe pas et charge les référentiels types (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument("--code", default="973")
        parser.add_argument("--nom", default="SDIS de la Guyane")
        parser.add_argument("--fuseau", default="America/Cayenne")
        parser.add_argument(
            "--sans-armement",
            action="store_true",
            help="Ne pas charger les fiches d'armement type (matériel attendu par type d'engin)",
        )

    def handle(self, *args, code, nom, fuseau, sans_armement=False, **options):
        sdis, cree = SDIS.objects.get_or_create(code=code, defaults={"nom": nom, "fuseau_horaire": fuseau})
        resultat = referentiels.charger(sdis)
        self.stdout.write(
            self.style.SUCCESS(
                f"{'Créé' if cree else 'Mis à jour'} : {sdis} — {len(resultat['competences'])} compétences chargées."
            )
        )
        if not sans_armement:
            # RF-34 / T110 : le matériel attendu par défaut des engins vient des fiches d'armement.
            bilan = armement.importer(sdis, armement.lire_fichier())
            self.stdout.write(f"Fiches d'armement : {bilan}.")
