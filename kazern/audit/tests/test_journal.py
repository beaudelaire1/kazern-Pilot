import pytest

from kazern.audit.models import EvenementAudit, JournalImmuable
from kazern.audit.services import journaliser

pytestmark = pytest.mark.django_db


def test_journaliser_puis_interdire_modification_et_suppression(django_user_model):
    acteur = django_user_model.objects.create_user("rh", password="un-mot-de-passe-solide")
    evenement = journaliser(
        EvenementAudit.Action.MODIFICATION, acteur=acteur, objet=acteur, avant={"a": 1}, apres={"a": 2}
    )
    assert evenement.objet_type == "comptes.utilisateur"
    evenement.apres = {"a": 3}
    with pytest.raises(JournalImmuable):
        evenement.save()
    with pytest.raises(JournalImmuable):
        evenement.delete()
    assert EvenementAudit.objects.get().apres == {"a": 2}
