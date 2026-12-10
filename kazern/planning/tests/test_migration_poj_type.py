"""Migration du POJ par engin vers le POJ par type d'engin (décision H3) : conversion et retour arrière."""

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from kazern.materiel.models import Engin, TypeEngin
from kazern.planning.models import ModeleCreneau

AVANT = [("planning", "0004_poj_groupes")]
APRES = [("planning", "0007_poj_par_type_final")]


def _migrer(cible):
    executor = MigrationExecutor(connection)
    executor.migrate(cible)
    return executor.loader.project_state(cible).apps


@pytest.mark.django_db(transaction=True)
def test_conversion_par_type_puis_retour(org):
    cis = org["a"]
    fpt_type = TypeEngin.objects.create(sdis=org["sdis"], code="FPX", libelle="Fourgon test")
    vsav_type = TypeEngin.objects.create(sdis=org["sdis"], code="VSX", libelle="VSAV test")
    fpt1 = Engin.objects.create(cis=cis, type=fpt_type, indicatif="FPX 1", ordre=1)
    fpt2 = Engin.objects.create(cis=cis, type=fpt_type, indicatif="FPX 2", ordre=2)
    vsav1 = Engin.objects.create(cis=cis, type=vsav_type, indicatif="VSX 1", ordre=3)
    Engin.objects.create(cis=cis, type=vsav_type, indicatif="VSX 2", ordre=4)
    jour = ModeleCreneau.objects.create(cis=cis, libelle="Jour", code="J", heure_debut="07:30", duree_heures=12)
    try:
        anciennes = _migrer(AVANT)
        Ancien = anciennes.get_model("planning", "ObjectifPOJ")
        # Deux FPT sur le créneau jour, effectifs et jours différents ; un seul VSAV sur deux, tous créneaux.
        Ancien.objects.create(cis_id=cis.pk, engin_id=fpt1.pk, modele_id=jour.pk, effectif_min=4, jours="1111100")
        Ancien.objects.create(
            cis_id=cis.pk, engin_id=fpt2.pk, modele_id=jour.pk, effectif_min=6, jours="0000011", actif=False
        )
        Ancien.objects.create(cis_id=cis.pk, engin_id=vsav1.pk, modele_id=None, effectif_min=3)

        nouvelles = _migrer(APRES)
        Nouveau = nouvelles.get_model("planning", "ObjectifPOJ")
        resultat = {
            (o.type_engin_id, o.modele_id): (o.effectif_min, o.engins_a_armer, o.jours, o.actif)
            for o in Nouveau.objects.all()
        }
        assert resultat == {
            # Les deux FPT fusionnés : effectif le plus exigeant, tous les engins, union des jours, actif.
            (fpt_type.pk, jour.pk): (6, None, "1111111", True),
            # Un VSAV sur deux avait un objectif : un engin à armer.
            (vsav_type.pk, None): (3, 1, "1111111", True),
        }

        retour = _migrer(AVANT)
        Retour = retour.get_model("planning", "ObjectifPOJ")
        apres_retour = sorted(
            (o.engin_id, o.modele_id, o.effectif_min, o.jours) for o in Retour.objects.order_by("engin_id")
        )
        assert apres_retour == sorted(
            [
                (fpt1.pk, jour.pk, 6, "1111111"),
                (fpt2.pk, jour.pk, 6, "1111111"),
                (vsav1.pk, None, 3, "1111111"),
            ]
        )
    finally:
        _migrer(APRES)
