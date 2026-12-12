"""Imports Excel : un cadre commun (modèle, lecture, validation ligne par ligne, aperçu, bilan).

Chaque import décrit ses colonnes, valide une ligne (création, mise à jour ou rejet avec ses
motifs) et applique les lignes valides. L'aperçu et l'application rejouent la même validation :
rien n'est écrit tant que l'utilisateur n'a pas confirmé, et une ligne rejetée n'arrête pas les
autres.
"""

import secrets
from dataclasses import dataclass, field

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from kazern.audit.models import EvenementAudit
from kazern.audit.services import journaliser
from kazern.comptes.models import Role
from kazern.comptes.perimetre import cis_accessibles
from kazern.personnel.selectors import cis_de_l_agent

from .classeurs import Colonne, _normaliser, en_date, en_texte

CREER, MAJ, REJET = "creer", "maj", "rejet"
ROLES_IMPORT = (Role.GESTIONNAIRE_RH, Role.ADMINISTRATEUR)


def _cis_autorises(ctx) -> set[int]:
    return {c.pk for c in ctx.centres.values()} & cis_accessibles(ctx.utilisateur, ROLES_IMPORT)


def _verifier_agent(ctx, agent):
    if not cis_de_l_agent(agent) & _cis_autorises(ctx):
        raise ValueError("Matricule inconnu ou hors de votre périmètre")


def _verifier_centre_principal(ctx, agent, cis_id):
    """Un import n'est pas une procédure de transfert inter-centres."""
    if cis_id not in _cis_autorises(ctx):
        raise ValueError("Caserne inconnue ou hors de votre périmètre")
    if agent is None:
        return
    _verifier_agent(ctx, agent)
    if cis_id not in cis_de_l_agent(agent):
        raise ValueError("Changement de centre : utilisez la procédure RH dédiée")
    jour = timezone.localdate()
    principales = agent.affectations.filter(principale=True, debut__lte=jour).filter(
        Q(fin__isnull=True) | Q(fin__gte=jour)
    )
    if principales.exclude(cis_id=cis_id).exists():
        raise ValueError("Changement de centre principal : utilisez la procédure RH dédiée")


LIBELLES_ACTIONS = {CREER: "Création", MAJ: "Mise à jour", REJET: "Rejetée"}


@dataclass
class Contexte:
    sdis: object
    utilisateur: object
    centres: dict  # code CIS en minuscules → CIS autorisé à l'utilisateur


@dataclass
class Ligne:
    numero: int
    action: str
    libelle: str
    motifs: list = field(default_factory=list)
    donnees: dict = field(default_factory=dict)

    def resume(self) -> dict:
        return {"numero": self.numero, "action": self.action, "libelle": self.libelle, "motifs": self.motifs}


class Import:
    cle = ""
    titre = ""
    description = ""
    colonnes: list[Colonne] = []
    notice: list[str] = []

    def analyser(self, lignes, ctx: Contexte) -> list[Ligne]:
        resultat, vus = [], {}
        for numero, valeurs in lignes:
            try:
                ligne = self.valider(numero, valeurs, ctx)
            except ValueError as erreur:
                ligne = Ligne(numero, REJET, self.libelle(valeurs), [str(erreur)])
            cle = self.cle_unicite(ligne) if ligne.action != REJET else None
            if cle is not None:
                if cle in vus:
                    ligne = Ligne(numero, REJET, ligne.libelle, [f"En double dans le fichier (déjà ligne {vus[cle]})"])
                else:
                    vus[cle] = numero
            resultat.append(ligne)
        return resultat

    def libelle(self, valeurs) -> str:
        return " ".join(en_texte(valeurs.get(c.cle)) for c in self.colonnes[:3]).strip() or "(ligne vide)"

    def cle_unicite(self, ligne: Ligne):
        return None

    def valider(self, numero, valeurs, ctx: Contexte) -> Ligne:
        raise NotImplementedError

    def appliquer_ligne(self, ligne: Ligne, ctx: Contexte) -> None:
        raise NotImplementedError

    @transaction.atomic
    def appliquer(self, lignes: list[Ligne], ctx: Contexte) -> dict:
        for ligne in lignes:
            if ligne.action == REJET:
                continue
            try:
                with transaction.atomic():
                    self.appliquer_ligne(ligne, ctx)
            except ValueError as erreur:
                ligne.action, ligne.motifs = REJET, [str(erreur)]
        return bilan(lignes)


def bilan(lignes: list[Ligne]) -> dict:
    return {
        "crees": sum(lig.action == CREER for lig in lignes),
        "maj": sum(lig.action == MAJ for lig in lignes),
        "rejets": sum(lig.action == REJET for lig in lignes),
        "lignes": [lig.resume() for lig in lignes],
    }


def _obligatoire(valeurs, cle, libelle) -> str:
    texte = en_texte(valeurs.get(cle))
    if not texte:
        raise ValueError(f"{libelle} manquant")
    return texte


def _oui(valeur) -> bool:
    return _normaliser(valeur) in {"oui", "o", "x", "1", "vrai", "true", "yes"}


# --- Personnel ------------------------------------------------------------------------------------


def identifiant(matricule: str, cis) -> str:
    """Identifiant de connexion : « sap » + matricule + code de la caserne, en minuscules (sap1234mat)."""
    return f"sap{_normaliser(matricule)}{_normaliser(cis.code)}"


def mot_de_passe_provisoire(longueur: int = 14) -> str:
    """Mot de passe aléatoire solide : majuscules, minuscules, chiffres et symboles, sans caractère ambigu."""
    groupes = ["ABCDEFGHJKLMNPQRSTUVWXYZ", "abcdefghijkmnopqrstuvwxyz", "23456789", "-_.!?@#"]
    tous = "".join(groupes)
    caracteres = [secrets.choice(g) for g in groupes] + [secrets.choice(tous) for _ in range(longueur - 4)]
    secrets.SystemRandom().shuffle(caracteres)
    return "".join(caracteres)


class ImportPersonnel(Import):
    cle = "personnel"
    titre = "Personnel"
    description = (
        "Agents de tout le SDIS, rapprochés par matricule. Chaque nouvel agent reçoit un compte "
        "(identifiant sap + matricule + caserne) et un mot de passe provisoire par e-mail, à changer à la "
        "première connexion."
    )
    colonnes = [
        Colonne("matricule", "Matricule", True, "Identifiant unique de l'agent dans le SDIS", "1234"),
        Colonne("nom", "Nom", True, "", "DUPONT"),
        Colonne("prenom", "Prénom", True, "", "Marie"),
        Colonne("statut", "Statut", True, "SPP, SPV, PATS, JSP ou service civique", "SPV"),
        Colonne("grade", "Grade", False, "Code ou libellé (SAP1, Caporal…)", "SAP1"),
        Colonne("centre", "Caserne", True, "Code du centre d'affectation principale (MAT…)", "MAT"),
        Colonne("email", "E-mail", True, "Adresse où envoyer l'identifiant et le mot de passe provisoire", ""),
        Colonne("telephone", "Téléphone", False, "", "0694 00 00 00"),
        Colonne("date_entree", "Date d'entrée", False, "JJ/MM/AAAA", "01/09/2020"),
    ]
    notice = [
        "Import du personnel : une ligne par agent, rapprochée par matricule (un agent existant est mis à jour).",
        "Chaque nouvel agent reçoit un compte : identifiant « sap » + matricule + code de sa caserne "
        "(ex. sap1234mat), mot de passe provisoire envoyé par e-mail et changé à la première connexion.",
        "Ne modifiez pas les en-têtes de colonne. La ligne d'exemple peut être supprimée ou remplacée.",
    ]

    def libelle(self, valeurs) -> str:
        return f"{en_texte(valeurs.get('matricule'))} {en_texte(valeurs.get('nom')).upper()} {en_texte(valeurs.get('prenom'))}".strip()

    def cle_unicite(self, ligne):
        return ligne.donnees["matricule"]

    def valider(self, numero, valeurs, ctx):
        from kazern.personnel.models import Agent, Grade, Statut

        matricule = _obligatoire(valeurs, "matricule", "Matricule")
        nom = _obligatoire(valeurs, "nom", "Nom")
        prenom = _obligatoire(valeurs, "prenom", "Prénom")
        statut_brut = _normaliser(_obligatoire(valeurs, "statut", "Statut"))
        statuts = {_normaliser(s.value): s.value for s in Statut} | {_normaliser(s.label): s.value for s in Statut}
        statuts |= {"servicecivique": Statut.SERVICE_CIVIQUE}
        if statut_brut not in statuts:
            raise ValueError(f"Statut inconnu « {valeurs.get('statut')} » (SPP, SPV, PATS, JSP)")
        grade = None
        if texte := en_texte(valeurs.get("grade")):
            grades = {_normaliser(g.code): g for g in Grade.objects.filter(sdis=ctx.sdis)}
            grades |= {_normaliser(g.libelle): g for g in Grade.objects.filter(sdis=ctx.sdis)}
            grade = grades.get(_normaliser(texte))
            if grade is None:
                raise ValueError(f"Grade inconnu « {texte} »")
        code = _obligatoire(valeurs, "centre", "Caserne").lower()
        cis = ctx.centres.get(code)
        if cis is None:
            raise ValueError(f"Caserne « {code.upper()} » inconnue ou hors de votre périmètre")
        email = en_texte(valeurs.get("email")).lower()
        if email and ("@" not in email or "." not in email.split("@")[-1]):
            raise ValueError(f"E-mail invalide « {email} »")
        date_entree = en_date(valeurs.get("date_entree"), "Date d'entrée")
        agent = Agent.objects.filter(sdis=ctx.sdis, matricule=matricule).select_related("utilisateur").first()
        _verifier_centre_principal(ctx, agent, cis.pk)
        login = identifiant(matricule, cis)
        if agent is None or agent.utilisateur is None:
            if not email:
                raise ValueError("E-mail manquant : il faut une adresse pour envoyer l'identifiant")
            proprietaire = get_user_model().objects.filter(username=login).first()
            if proprietaire is not None and (agent is None or getattr(proprietaire, "agent", None) != agent):
                raise ValueError(f"L'identifiant {login} est déjà pris par un autre compte")
        donnees = {
            "matricule": matricule,
            "nom": nom.upper(),
            "prenom": prenom,
            "statut": statuts[statut_brut],
            "grade": grade.pk if grade else None,
            "cis": cis.pk,
            "email": email,
            "telephone": en_texte(valeurs.get("telephone")),
            "date_entree": date_entree.isoformat() if date_entree else None,
            "identifiant": login if agent is None or agent.utilisateur is None else agent.utilisateur.username,
        }
        motifs = [] if agent else [f"Compte {login} créé, mot de passe envoyé à {email}"]
        if agent is not None and agent.utilisateur is None:
            motifs = [f"Compte {login} créé, mot de passe envoyé à {email}"]
        return Ligne(numero, MAJ if agent else CREER, self.libelle(valeurs), motifs, donnees)

    def appliquer_ligne(self, ligne, ctx):
        from datetime import date

        from kazern.comptes.models import Habilitation
        from kazern.organisation.models import CIS
        from kazern.personnel.models import AffectationCIS, Agent

        d = ligne.donnees
        cis = CIS.objects.get(pk=d["cis"])
        agent = Agent.objects.select_for_update().filter(sdis=ctx.sdis, matricule=d["matricule"]).first()
        _verifier_centre_principal(ctx, agent, cis.pk)
        creation = agent is None
        if creation:
            agent = Agent(sdis=ctx.sdis, matricule=d["matricule"])
        agent.nom, agent.prenom, agent.statut, agent.grade_id = d["nom"], d["prenom"], d["statut"], d["grade"]
        if d["telephone"]:
            agent.telephone = d["telephone"]
        if d["email"]:
            agent.email_personnel = d["email"]
        if d["date_entree"]:
            agent.date_entree = date.fromisoformat(d["date_entree"])
        agent.save()
        if creation:
            AffectationCIS.objects.create(
                agent=agent, cis=cis, principale=True, debut=agent.date_entree or timezone.localdate()
            )
        # Pour une fiche existante, l'import ne réécrit jamais les affectations.
        journaliser(
            EvenementAudit.Action.CREATION if creation else EvenementAudit.Action.MODIFICATION,
            acteur=ctx.utilisateur,
            objet=agent,
            apres={"import": "personnel", "matricule": agent.matricule},
        )
        if agent.utilisateur is None:
            mot_de_passe = mot_de_passe_provisoire()
            utilisateur = get_user_model().objects.create_user(
                d["identifiant"],
                email=d["email"],
                password=mot_de_passe,
                first_name=d["prenom"],
                last_name=d["nom"],
                doit_changer_mot_de_passe=True,
            )
            Habilitation.objects.create(utilisateur=utilisateur, role=Role.AGENT, cis=cis)
            agent.utilisateur = utilisateur
            agent.save(update_fields=["utilisateur"])
            journaliser(EvenementAudit.Action.CREATION, acteur=ctx.utilisateur, objet=utilisateur)
            transaction.on_commit(lambda: envoyer_identifiants(utilisateur, mot_de_passe, cis))
        elif d["email"] and agent.utilisateur.email != d["email"]:
            agent.utilisateur.email = d["email"]
            agent.utilisateur.save(update_fields=["email"])


def envoyer_identifiants(utilisateur, mot_de_passe: str, cis) -> None:
    from django.conf import settings

    from kazern.core import emails

    lien = settings.KAZERN_URL_PUBLIQUE.rstrip("/") + reverse("comptes:connexion")
    emails.envoyer(
        "identifiants",
        [utilisateur.email],
        {"utilisateur": utilisateur, "mot_de_passe": mot_de_passe, "lien": lien, "cis": cis},
    )


# --- Compétences ----------------------------------------------------------------------------------


class ImportCompetences(Import):
    cle = "competences"
    titre = "Compétences des agents"
    description = "Compétences détenues, par matricule et code de compétence : création ou mise à jour des dates."
    colonnes = [
        Colonne("matricule", "Matricule", True, "", "1234"),
        Colonne("competence", "Code compétence", True, "Code du référentiel (EQ_SAP, COD_VSAV…)", "EQ_SAP"),
        Colonne("obtenue_le", "Obtenue le", True, "JJ/MM/AAAA", "15/06/2019"),
        Colonne(
            "derniere_validation",
            "Dernière validation",
            False,
            "JJ/MM/AAAA (recyclage) ; vide : date d'obtention",
            "10/03/2026",
        ),
    ]
    notice = ["Une ligne par compétence détenue. Une compétence déjà enregistrée voit ses dates mises à jour."]

    def cle_unicite(self, ligne):
        return (ligne.donnees["agent"], ligne.donnees["competence"])

    def valider(self, numero, valeurs, ctx):
        from kazern.competences.models import Competence, CompetenceAgent
        from kazern.personnel.models import Agent

        matricule = _obligatoire(valeurs, "matricule", "Matricule")
        agent = Agent.objects.filter(sdis=ctx.sdis, matricule=matricule).first()
        if agent is None:
            raise ValueError(f"Matricule {matricule} inconnu ou hors de votre périmètre")
        _verifier_agent(ctx, agent)
        code = _obligatoire(valeurs, "competence", "Code compétence").upper()
        competence = Competence.objects.filter(sdis=ctx.sdis, code=code).first()
        if competence is None:
            raise ValueError(f"Compétence « {code} » absente du référentiel")
        obtenue = en_date(valeurs.get("obtenue_le"), "Obtenue le")
        if obtenue is None:
            raise ValueError("Date d'obtention manquante")
        validation = en_date(valeurs.get("derniere_validation"), "Dernière validation") or obtenue
        if validation < obtenue:
            raise ValueError("La dernière validation précède l'obtention")
        if obtenue > timezone.localdate():
            raise ValueError("Date d'obtention dans le futur")
        existe = CompetenceAgent.objects.filter(agent=agent, competence=competence).exists()
        return Ligne(
            numero,
            MAJ if existe else CREER,
            f"{matricule} {agent.nom} — {competence.libelle}",
            [],
            {
                "agent": agent.pk,
                "competence": competence.pk,
                "obtenue": obtenue.isoformat(),
                "validation": validation.isoformat(),
            },
        )

    def appliquer_ligne(self, ligne, ctx):
        from datetime import date

        from kazern.competences.models import CompetenceAgent
        from kazern.personnel.models import Agent

        d = ligne.donnees
        agent = Agent.objects.select_for_update().filter(pk=d["agent"], sdis=ctx.sdis).first()
        if agent is None:
            raise ValueError("Matricule inconnu ou hors de votre périmètre")
        _verifier_agent(ctx, agent)
        detenue, _ = CompetenceAgent.objects.update_or_create(
            agent_id=d["agent"],
            competence_id=d["competence"],
            defaults={
                "obtenue_le": date.fromisoformat(d["obtenue"]),
                "derniere_validation": date.fromisoformat(d["validation"]),
            },
        )
        journaliser(
            EvenementAudit.Action.MODIFICATION, acteur=ctx.utilisateur, objet=detenue, apres={"import": "competences"}
        )


# --- Articles -------------------------------------------------------------------------------------


class ImportArticles(Import):
    cle = "articles"
    titre = "Articles du matériel"
    description = "Référentiel des articles (consommables, matériel), rapprochés par code."
    colonnes = [
        Colonne("code", "Code", True, "Code unique de l'article", "COMP-10"),
        Colonne("libelle", "Libellé", True, "", "Compresses stériles 10x10"),
        Colonne("categorie", "Catégorie", False, "Consommable, matériel…", "Consommable"),
        Colonne("unite", "Unité", False, "", "boîte"),
        Colonne("perissable", "Périssable", False, "oui / non", "oui"),
        Colonne("serialise", "Suivi par numéro de série", False, "oui / non", "non"),
    ]
    notice = ["Une ligne par article. Un code déjà connu met à jour l'article."]

    def cle_unicite(self, ligne):
        return ligne.donnees["code"]

    def valider(self, numero, valeurs, ctx):
        from kazern.materiel.models import Article

        code = _obligatoire(valeurs, "code", "Code").upper()
        libelle = _obligatoire(valeurs, "libelle", "Libellé")
        categorie = Article.Categorie.CONSOMMABLE
        if texte := en_texte(valeurs.get("categorie")):
            choix = {_normaliser(c.value): c.value for c in Article.Categorie}
            choix |= {_normaliser(c.label): c.value for c in Article.Categorie}
            if _normaliser(texte) not in choix:
                raise ValueError(f"Catégorie inconnue « {texte} »")
            categorie = choix[_normaliser(texte)]
        existe = Article.objects.filter(sdis=ctx.sdis, code=code).exists()
        return Ligne(
            numero,
            MAJ if existe else CREER,
            f"{code} — {libelle}",
            [],
            {
                "code": code,
                "libelle": libelle,
                "categorie": categorie,
                "unite": en_texte(valeurs.get("unite")) or "unité",
                "perissable": _oui(valeurs.get("perissable")),
                "serialise": _oui(valeurs.get("serialise")),
            },
        )

    def appliquer_ligne(self, ligne, ctx):
        from kazern.materiel.models import Article

        d = dict(ligne.donnees)
        article, cree = Article.objects.update_or_create(sdis=ctx.sdis, code=d.pop("code"), defaults=d)
        journaliser(
            EvenementAudit.Action.CREATION if cree else EvenementAudit.Action.MODIFICATION,
            acteur=ctx.utilisateur,
            objet=article,
            apres={"import": "articles"},
        )


IMPORTS = {i.cle: i for i in (ImportPersonnel(), ImportCompetences(), ImportArticles())}
