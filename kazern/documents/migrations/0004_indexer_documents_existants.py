# P7 : texte de recherche des documents déjà enregistrés (même normalisation que DocumentCIS.indexer).

import re
import unicodedata
from html import unescape

from django.db import migrations

LIBELLES = {
    "note_service": "Note de service",
    "compte_rendu": "Compte rendu",
    "rapport": "Rapport",
    "convocation": "Convocation",
    "remarque": "Remarque",
    "courrier": "Courrier",
    "attestation": "Attestation",
}


def _normaliser(texte):
    texte = unescape(re.sub(r"<[^>]+>", " ", texte or ""))
    texte = unicodedata.normalize("NFKD", texte)
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texte).strip().lower()


def indexer(apps, schema_editor):
    DocumentCIS = apps.get_model("documents_cis", "DocumentCIS")
    for d in DocumentCIS.objects.select_related("agent_concerne"):
        agent = d.agent_concerne
        morceaux = [
            d.reference,
            LIBELLES.get(d.type, d.type),
            d.objet,
            d.corps,
            " ".join(str(v) for v in (d.champs or {}).values()),
            f"{agent.nom} {agent.prenom} {agent.matricule}" if agent else "",
            d.signataire,
        ]
        DocumentCIS.objects.filter(pk=d.pk).update(texte_recherche=_normaliser(" ".join(m for m in morceaux if m)))


class Migration(migrations.Migration):
    dependencies = [("documents_cis", "0003_circuit_modeles_versions_pieces")]

    operations = [migrations.RunPython(indexer, migrations.RunPython.noop)]
