"""Champs de fusion des documents (P7.1) : `{{agent.nom}}`, `{{centre.nom}}`, `{{date.jour}}`…

Un modèle ou un brouillon peut contenir des champs de fusion. Ils sont remplacés à l'aperçu, et
définitivement à la signature : le texte signé ne contient plus que des valeurs. La liste est fermée :
un champ inconnu est refusé à l'enregistrement, un champ sans valeur bloque la signature.
Les valeurs sont échappées : une donnée d'agent ne peut jamais injecter de balise.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from html import escape

from django.utils import timezone
from django.utils.formats import date_format

MOTIF = re.compile(r"\{\{\s*([a-z_]+\.[a-z_]+)\s*\}\}")


@dataclass(frozen=True)
class ChampFusion:
    cle: str
    libelle: str
    exemple: str


CHAMPS = (
    ChampFusion("agent.nom", "Nom de l'agent concerné", "DUPONT"),
    ChampFusion("agent.prenom", "Prénom de l'agent concerné", "Marie"),
    ChampFusion("agent.grade", "Grade de l'agent concerné", "Sergent"),
    ChampFusion("agent.matricule", "Matricule de l'agent concerné", "9730012"),
    ChampFusion("agent.identite", "Grade, nom et prénom de l'agent concerné", "Sergent DUPONT Marie"),
    ChampFusion("centre.nom", "Nom du centre", "Matoury"),
    ChampFusion("centre.code", "Code du centre", "MAT"),
    ChampFusion("document.date", "Date du document, en toutes lettres", "9 décembre 2026"),
    ChampFusion("document.objet", "Objet du document", "Tenue de garde"),
    ChampFusion("date.jour", "Date du jour, en toutes lettres", "10 décembre 2026"),
    ChampFusion("signataire.nom", "Nom du signataire", "Lieutenant CHEF Paul"),
    ChampFusion("signataire.qualite", "Qualité du signataire", "Chef de centre"),
)
CLES = {c.cle for c in CHAMPS}


def champs_utilises(*textes: str) -> list[str]:
    vus = []
    for texte in textes:
        for cle in MOTIF.findall(texte or ""):
            if cle not in vus:
                vus.append(cle)
    return vus


def inconnus(*textes: str) -> list[str]:
    return [c for c in champs_utilises(*textes) if c not in CLES]


def valeurs(document) -> dict[str, str]:
    """Valeur de chaque champ pour ce document ; chaîne vide quand elle manque (agent non choisi…)."""
    agent = document.agent_concerne if document.agent_concerne_id else None
    grade = str(agent.grade) if agent is not None and agent.grade_id else ""
    base = {
        "agent.nom": agent.nom.upper() if agent else "",
        "agent.prenom": agent.prenom if agent else "",
        "agent.grade": grade,
        "agent.matricule": agent.matricule if agent else "",
        "agent.identite": " ".join(x for x in (grade, agent.nom.upper(), agent.prenom) if x) if agent else "",
        "centre.nom": document.cis.nom if document.cis_id else "",
        "centre.code": document.cis.code if document.cis_id else "",
        "document.date": date_format(document.date_document, "j F Y") if document.date_document else "",
        "date.jour": date_format(timezone.localdate(), "j F Y"),
        "signataire.nom": document.signataire or "",
        "signataire.qualite": document.qualite_signataire or "",
    }
    # L'objet peut lui-même contenir des champs : il vaut son texte fusionné, s'il est complet.
    objet = MOTIF.sub(lambda m: base.get(m.group(1)) or m.group(0), document.objet or "")
    base["document.objet"] = "" if MOTIF.search(objet) else objet
    return base


def manquants(document) -> list[str]:
    """Champs utilisés dans l'objet ou le texte, sans valeur pour ce document."""
    disponibles = valeurs(document)
    return [c for c in champs_utilises(document.objet, document.corps) if not disponibles.get(c)]


def remplacer(texte: str, document, *, html: bool, marquer: bool = False) -> str:
    """Remplace les champs connus. `html` : valeurs échappées. `marquer` : un manque reste visible."""
    disponibles = valeurs(document)

    def valeur(correspondance):
        cle = correspondance.group(1)
        brute = disponibles.get(cle, "")
        if not brute:
            if not marquer:
                return correspondance.group(0)
            repere = f"[{cle} ?]"
            return f'<mark class="fusion-manquante">{escape(repere)}</mark>' if html else repere
        return escape(brute) if html else brute

    return MOTIF.sub(valeur, texte or "")


def appliquer(document) -> None:
    """Fige les valeurs dans l'objet et le texte (à la signature)."""
    document.objet = remplacer(document.objet, document, html=False)
    document.corps = remplacer(document.corps, document, html=True)
