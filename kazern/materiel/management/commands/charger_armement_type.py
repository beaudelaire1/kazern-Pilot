"""Charge les fiches d'armement type (JSON) dans l'armement des types d'engins. Rejouable sans doublon."""

from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from kazern.materiel import arborescence, armement
from kazern.materiel.models import Compartiment
from kazern.organisation.models import SDIS


class Command(BaseCommand):
    help = "Importe les fiches d'armement type (par défaut celles de Matoury) : emplacements, matériel, contrôles."

    def add_arguments(self, parser):
        parser.add_argument("--fichier", default=str(armement.FICHIER_MATOURY), help="Fichier JSON des fiches")
        parser.add_argument("--sdis", help="Code du SDIS (facultatif s'il n'y en a qu'un)")
        parser.add_argument(
            "--generer",
            action="store_true",
            help="Crée ou met à jour les brouillons des fiches de vérification conducteur et équipier (à publier)",
        )

    def handle(self, *args, **options):
        sdis = self._sdis(options.get("sdis"))
        try:
            donnees = armement.lire_fichier(Path(options["fichier"]))
            bilan = armement.importer(sdis, donnees)
        except (OSError, ValueError, KeyError, ValidationError) as erreur:
            raise CommandError(f"Import impossible : {erreur}") from erreur
        self.stdout.write(f"Armement type : {bilan}.")
        if options["generer"]:
            codes = {armement.ALIAS_TYPES.get(f["type"], f["type"]) for f in donnees["types"]} | {
                f["type"] for f in donnees["types"]
            }
            for type_engin in sdis.types_engins.filter(code__in=codes):
                if not Compartiment.objects.filter(type_engin=type_engin, actif=True).exists():
                    continue
                versions = arborescence.generer_fiches(type_engin, None)
                noms = ", ".join(v.gabarit.nom for v in versions)
                self.stdout.write(f"Fiches en brouillon : {noms}.")

    def _sdis(self, code):
        if code:
            sdis = SDIS.objects.filter(code=code).first()
            if sdis is None:
                raise CommandError(f"SDIS « {code} » introuvable.")
            return sdis
        tous = list(SDIS.objects.all()[:2])
        if len(tous) != 1:
            raise CommandError("Précisez le SDIS avec --sdis.")
        return tous[0]
