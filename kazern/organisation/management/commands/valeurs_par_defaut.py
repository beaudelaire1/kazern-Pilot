"""Liste des valeurs appliquées par défaut, à remettre au porteur pour validation (T92, RF-25)."""

from django.core.management.base import BaseCommand

from kazern.organisation.valeurs_par_defaut import INVENTAIRE


class Command(BaseCommand):
    help = "Affiche l'inventaire des valeurs par défaut (Markdown) : clé, valeur, source, validation attendue."

    def handle(self, *args, **options):
        self.stdout.write(tableau_markdown())


def tableau_markdown() -> str:
    lignes = [
        "| Domaine | Valeur | Clé | Défaut | Unité | Source | Validation | Paramétrable |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for v in sorted(INVENTAIRE.values(), key=lambda v: (v.domaine, v.cle)):
        defaut = "délai général" if v.valeur is None else v.valeur
        lignes.append(
            f"| {v.domaine} | {v.libelle} | `{v.cle}` | {defaut} | {v.unite} | {v.source} | {v.validation} | "
            f"{'oui' if v.parametrable else 'non (constante du code)'} |"
        )
    return "\n".join(lignes) + "\n"
