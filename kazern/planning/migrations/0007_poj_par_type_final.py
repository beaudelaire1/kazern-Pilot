# POJ par type d'engin (décision H3, 2026-12-10) — étape 3 : l'engin disparaît, le type devient obligatoire.

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("planning", "0006_poj_par_type_donnees")]

    operations = [
        migrations.RemoveField(model_name="objectifpoj", name="engin"),
        migrations.AlterField(
            model_name="objectifpoj",
            name="type_engin",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="objectifs_poj",
                to="materiel.typeengin",
                verbose_name="type d'engin",
            ),
        ),
        migrations.AlterField(
            model_name="objectifpoj",
            name="effectif_min",
            field=models.PositiveSmallIntegerField(
                help_text="Nombre d'agents à affecter au minimum sur chaque engin armé du type",
                verbose_name="effectif minimal par engin",
            ),
        ),
        migrations.AlterModelOptions(
            name="objectifpoj",
            options={"ordering": ["cis", "type_engin__code", "modele__ordre"], "verbose_name": "objectif POJ"},
        ),
        migrations.AddConstraint(
            model_name="objectifpoj",
            constraint=models.UniqueConstraint(
                fields=("cis", "type_engin", "modele"),
                name="objectif_poj_type_unique",
                violation_error_message="Ce type d'engin a déjà un objectif pour ce créneau type.",
            ),
        ),
        migrations.AddConstraint(
            model_name="objectifpoj",
            constraint=models.UniqueConstraint(
                condition=models.Q(("modele__isnull", True)),
                fields=("cis", "type_engin"),
                name="objectif_poj_type_unique_tous",
                violation_error_message="Ce type d'engin a déjà un objectif « tous les créneaux ».",
            ),
        ),
        migrations.AddConstraint(
            model_name="objectifpoj",
            constraint=models.CheckConstraint(
                condition=models.Q(("engins_a_armer__isnull", True), ("engins_a_armer__gte", 1), _connector="OR"),
                name="objectif_poj_engins_positif",
            ),
        ),
    ]
