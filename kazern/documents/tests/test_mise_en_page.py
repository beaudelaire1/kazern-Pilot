"""RF-36 (exigence du porteur, 12/12/2026) : documents mis en page selon les modèles eebc et iteag."""

from datetime import date

import pytest
from django.template.loader import render_to_string
from django.urls import reverse

from conftest import connecter
from kazern.documents import services
from kazern.documents.models import DocumentCIS
from kazern.documents.types import GABARITS, TYPES
from kazern.documents.views import contexte_feuille

from .test_documents import _brouillon, centre  # noqa: F401  (fixture partagée)

pytestmark = pytest.mark.django_db


def _rendu(document):
    return render_to_string(
        "documents/feuille.html", contexte_feuille(document, services.charte_de(document.cis), mode="pdf")
    )


def _pages(document) -> int:
    from weasyprint import HTML

    return len(HTML(string=_rendu(document)).render().pages)


def test_chaque_type_a_son_gabarit(centre):  # noqa: F811
    """CA-36a : chaque type de document est rattaché à un gabarit, rendu avec en-tête et pied courants."""
    assert set(GABARITS) == set(TYPES)
    for cle in TYPES:
        document = DocumentCIS(
            cis=centre["cis"],
            type=cle,
            objet="Objet du test",
            date_document=date(2026, 12, 12),
            corps="<p>Texte.</p>",
            signataire="Lt TEST",
            qualite_signataire="Chef de centre",
            agent_concerne=centre["agent"],
        )
        html = _rendu(document)
        assert f"doc--{GABARITS[cle]}" in html, cle
        assert 'class="doc-letterhead"' in html and 'class="doc-footer"' in html
        assert "element(doc-letterhead)" in html and 'counter(page) " / " counter(pages)' in html
        assert "Objet du test" in html and "Lt TEST" in html


def test_document_long_sur_plusieurs_pages_et_contenus_conserves(client, centre):  # noqa: F811
    """CA-36b/c : un document long tient sur plusieurs pages ; filigrane, diffusion, visa et signature restent."""
    corps = "\n\n".join(["Paragraphe de consigne détaillée à appliquer en garde. " * 12] * 14)
    note = _brouillon(centre, "note_service", corps=corps)
    connecter(client, centre["chef"])
    apercu = client.get(reverse("documents:apercu", args=[note.uid]))
    contenu = apercu.content.decode()
    assert "PROJET" in contenu and "doc--memo" in contenu
    assert "font-src data:" in apercu["Content-Security-Policy"]
    assert "http://" not in contenu and "https://" not in contenu  # aucune ressource externe
    pdf = client.get(reverse("documents:pdf", args=[note.uid])).content
    assert pdf.startswith(b"%PDF") and _pages(note) >= 2

    convocation = services.diffuser(
        _brouillon(centre, "convocation", agent_concerne=centre["agent"], champs={"lieu": "CIS", "motif": "Visite"}),
        [],
        centre["chef"],
    )
    html = client.get(reverse("documents:apercu", args=[convocation.uid])).content.decode()
    assert "doc--convocation" in html and "doc-rdv" in html and "Prise de connaissance" in html
    assert "PROJET" not in html and "Signé électroniquement" in html
