# POJ par type d'engin (décision H3, 2026-12-10) — étape 1 : nouveaux champs, anciennes contraintes retirées.

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("materiel", "0004_arborescence"),
        ("planning", "0004_poj_groupes"),
    ]

    operations = [
        migrations.RemoveConstraint(model_name="objectifpoj", name="objectif_poj_unique"),
        migrations.RemoveConstraint(model_name="objectifpoj", name="objectif_poj_unique_tous"),
        migrations.AddField(
            model_name="objectifpoj",
            name="type_engin",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="objectifs_poj",
                to="materiel.typeengin",
                verbose_name="type d'engin",
            ),
        ),
        migrations.AddField(
            model_name="objectifpoj",
            name="engins_a_armer",
            field=models.PositiveSmallIntegerField(
                blank=True,
                help_text="Nombre d'engins du type à armer. Vide : tous les engins du type présents au centre",
                null=True,
                verbose_name="engins à armer",
            ),
        ),
        migrations.AlterField(
            model_name="objectifpoj",
            name="engin",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="objectifs_poj",
                to="materiel.engin",
            ),
        ),
    ]
