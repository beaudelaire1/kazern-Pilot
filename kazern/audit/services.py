from kazern.core.middleware import id_requete_courant

from .models import EvenementAudit


def journaliser(action, *, acteur=None, objet=None, avant=None, apres=None) -> EvenementAudit:
    """Ajoute un événement au journal d'audit. Seule porte d'écriture autorisée."""
    return EvenementAudit.objects.create(
        action=action,
        acteur=acteur if acteur is not None and acteur.is_authenticated else None,
        objet_type=objet._meta.label_lower if objet is not None else "",
        objet_id=str(objet.pk) if objet is not None else "",
        avant=avant,
        apres=apres,
        id_requete=id_requete_courant(),
    )
