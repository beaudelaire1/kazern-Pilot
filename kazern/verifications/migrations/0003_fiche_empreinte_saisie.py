from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("verifications", "0002_gabarit_fonction")]

    operations = [
        migrations.AddField(
            model_name="fiche",
            name="empreinte_saisie",
            field=models.CharField(blank=True, default="", editable=False, max_length=64),
        ),
    ]
