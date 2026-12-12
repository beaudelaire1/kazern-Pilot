"""T40 (RF-13, A06, CA-13c, CA-13e) : le stockage hors ligne d'un compte n'est ni lisible ni envoyé par un autre.

Les scénarios « navigateur » pilotent Chrome sur un vrai serveur : service worker, IndexedDB et coupures
réseau ne se vérifient pas autrement. Sans Chrome ils sont ignorés, sauf en CI où leur absence est un échec.
"""

import os
import re
from datetime import timedelta

import pytest
from django.contrib.sessions.models import Session
from django.db import connections
from django.urls import reverse
from django.utils import timezone

from conftest import MDP, connecter, envoyer_saisie
from kazern.comptes.hors_ligne import ANONYME, ENTETE_CENTRE, ENTETE_COMPTE
from kazern.comptes.models import Role
from kazern.planning.models import AffectationGarde, Creneau
from kazern.verifications.models import Fiche, Periodicite, Planification

from .test_verifications import _garde_du_jour, _payload
from .test_verifications import base as base  # fixture partagée


@pytest.fixture
def de_garde(base, fabrique):
    """L'agent A est de garde maintenant, une fiche l'attend ; B est un collègue du même centre."""
    jour = timezone.localtime(timezone.now() - timedelta(hours=7, minutes=31)).date()
    _garde_du_jour(base, jour)
    Planification.objects.create(gabarit=base["gabarit"], cis=base["cis"], periodicite=Periodicite.PRISE_DE_GARDE)
    u_b = fabrique.utilisateur(Role.AGENT, cis=base["cis"])
    fabrique.agent(base["cis"], utilisateur=u_b)
    return base | {"a": base["u_agres"], "b": u_b}


# --- Serveur ---------------------------------------------------------------------------------


def test_chaque_page_annonce_son_compte_et_son_centre(client, de_garde):
    assert client.get(reverse("comptes:connexion"))[ENTETE_COMPTE] == ANONYME
    connecter(client, de_garde["a"])
    reponse = client.get(reverse("verifications:a_faire"))
    assert reponse[ENTETE_COMPTE] == str(de_garde["a"].uid)
    assert reponse[ENTETE_CENTRE] == str(de_garde["cis"].pk)
    assert reponse["Cache-Control"] == "private, no-store"
    assert f'data-compte="{de_garde["a"].uid}"' in reponse.content.decode()


def test_une_saisie_d_un_autre_compte_ou_sans_compte_n_est_pas_attribuee(client, de_garde):
    connecter(client, de_garde["a"])
    client.get(reverse("verifications:a_faire"))
    fiche = Fiche.objects.get()
    assert envoyer_saisie(client, _payload(fiche), compte=de_garde["b"]).status_code == 409
    sans_compte = client.post(reverse("verifications:synchro"), _payload(fiche), content_type="application/json")
    assert sans_compte.status_code == 409
    fiche.refresh_from_db()
    assert fiche.statut == Fiche.Statut.A_FAIRE
    assert envoyer_saisie(client, _payload(fiche)).json()["etat"] == "enregistree"


def test_le_service_worker_demande_la_page_de_secours_sans_identite(client):
    script = client.get("/sw.js").content.decode()
    assert 'new Request("/hors-ligne/", { credentials: "omit"' in script
    assert "ignoreSearch" not in script
    assert "DUREE_MAX = 24 * 3600 * 1000" in script
    assert f'data-compte="{ANONYME}"' in client.get("/hors-ligne/").content.decode()


# --- Navigateur ------------------------------------------------------------------------------


@pytest.fixture
def chrome(monkeypatch):
    from playwright.sync_api import Error, sync_playwright

    monkeypatch.setenv("DJANGO_ALLOW_ASYNC_UNSAFE", "true")  # Playwright synchrone tourne dans une boucle asyncio
    with sync_playwright() as p:
        try:
            navigateur = p.chromium.launch(channel="chrome")
        except Error:
            if os.environ.get("CI"):
                raise
            pytest.skip("Chrome absent")
        yield navigateur
        navigateur.close()


class Appareil:
    """Un téléphone partagé : un seul profil de navigateur, plusieurs comptes successifs."""

    def __init__(self, navigateur, url):
        self.url = url
        self.contexte = navigateur.new_context()
        self.page = self.contexte.new_page()
        self.page.set_default_timeout(15_000)
        self.erreurs = []
        self.page.on("pageerror", lambda e: self.erreurs.append(str(e)))

    def aller(self, chemin):
        self.page.goto(self.url + chemin, wait_until="load")

    def connecter(self, utilisateur):
        self.aller(reverse("comptes:connexion"))
        self.page.fill("[name=username]", utilisateur.username)
        self.page.fill("[name=password]", MDP)
        self.page.click("button[type=submit]")
        self.page.wait_for_url(lambda url: "connexion" not in url)

    def preparer(self, fiche_attendue=True):
        """Ouvre la liste sous contrôle du service worker et attend que les fiches du jour soient gardées."""
        self.page.evaluate("navigator.serviceWorker.ready.then(() => true)")
        self.aller(reverse("verifications:a_faire"))
        self.attendre("navigator.serviceWorker.controller !== null")
        if fiche_attendue:
            self.attendre_cache("/verifications/saisie/")

    def attendre(self, expression):
        """Comme wait_for_function, que la CSP stricte interdit (eval)."""
        for _ in range(100):
            if self.page.evaluate(expression):
                return
            self.page.wait_for_timeout(100)
        raise AssertionError(f"jamais vrai : {expression}")

    def attendre_cache(self, morceau):
        for _ in range(60):
            if any(morceau in u for u in self.pages_gardees()):
                return
            self.page.wait_for_timeout(100)
        raise AssertionError(f"{morceau} jamais mis en cache : {self.pages_gardees()}")

    def pages_gardees(self):
        return self.page.evaluate(
            """async () => {
              const urls = [];
              for (const nom of await caches.keys()) {
                if (!nom.startsWith("kazern-prive-")) continue;
                for (const cle of await (await caches.open(nom)).keys()) urls.push(nom + " " + cle.url);
              }
              return urls;
            }"""
        )

    def hors_ligne(self):
        return self.page.locator("[data-page-hors-ligne]").count() == 1

    def saisies_locales(self):
        """Lignes de « Sur cet appareil », une fois la base du compte relue."""
        self.page.evaluate("window.KazernHorsLigne.envoyer()")
        self.page.wait_for_timeout(300)
        return self.page.locator("[data-sur-cet-appareil] li").all_text_contents()

    def remplir(self, fiche):
        self.aller(reverse("verifications:saisie", args=[fiche.uid]))
        self.attendre("!document.querySelector('[data-formulaire-saisie]').inert")
        p = self.page
        p.click("[data-element=gyro] .choix--ok")
        p.click("[data-element=feux] .choix--ok")
        p.click("[data-suivant]")
        p.fill("[name=o2-valeur]", "3")
        p.fill("[name=pression-valeur]", "180")

    def signer(self):
        p = self.page
        p.click("[data-suivant]")
        toile = p.locator("[data-signature]")
        toile.scroll_into_view_if_needed()
        p.wait_for_timeout(600)  # défilement animé
        cadre = toile.bounding_box()
        p.mouse.move(cadre["x"] + 20, cadre["y"] + 20)
        p.mouse.down()
        p.mouse.move(cadre["x"] + 120, cadre["y"] + 60, steps=5)
        p.mouse.up()
        p.click("[data-signer]")

    def se_deconnecter(self, choix=None):
        self.page.click("form[data-formulaire-deconnexion] button")
        self.page.click("[data-modale-confirmation] [data-modale-confirmer]")
        if choix:
            self.page.click(f"[data-modale-saisies] button[value={choix}]")


@pytest.fixture
def appareil(chrome, live_server):
    a = Appareil(chrome, live_server.url)
    yield a
    a.contexte.close()
    connections.close_all()  # connexion propre à la boucle de Playwright : la base de test doit pouvoir être supprimée
    assert a.erreurs == []


def _attendre_statut(appareil, fiche, statut):
    for _ in range(50):
        fiche.refresh_from_db()
        if fiche.statut == statut:
            return
        appareil.page.wait_for_timeout(100)
    raise AssertionError(f"{fiche.statut} au lieu de {statut}")


def test_fiche_signee_hors_ligne_puis_session_expiree_jamais_envoyee_par_b(appareil, de_garde):
    """A signe sans réseau, sa session expire, B prend l'appareil : rien de A n'est lisible ni envoyé."""
    appareil.connecter(de_garde["a"])
    appareil.preparer()
    fiche = Fiche.objects.get()
    page_saisie = reverse("verifications:saisie", args=[fiche.uid])

    appareil.contexte.set_offline(True)
    appareil.remplir(fiche)  # la page vient du cache de A
    appareil.signer()
    appareil.page.wait_for_selector("text=Fiche signée et gardée sur l'appareil")

    Session.objects.all().delete()  # expiration côté serveur
    appareil.contexte.set_offline(False)
    appareil.page.evaluate("window.KazernHorsLigne.envoyer()")
    appareil.aller(reverse("verifications:a_faire"))
    assert "connexion" in appareil.page.url
    appareil.page.wait_for_timeout(300)
    assert appareil.pages_gardees() == []  # la page de connexion a effacé les pages de A

    appareil.connecter(de_garde["b"])
    appareil.preparer(fiche_attendue=False)
    assert appareil.saisies_locales() == []
    fiche.refresh_from_db()
    assert fiche.statut == Fiche.Statut.A_FAIRE
    assert all(str(de_garde["b"].uid) in u for u in appareil.pages_gardees())

    appareil.contexte.set_offline(True)
    appareil.aller(page_saisie)
    assert appareil.hors_ligne()
    appareil.contexte.set_offline(False)

    # A revient sur l'appareil : sa fiche part toute seule, sous son nom.
    appareil.aller(reverse("verifications:a_faire"))
    appareil.se_deconnecter()
    appareil.page.wait_for_url(re.compile("connexion"))
    appareil.connecter(de_garde["a"])
    _attendre_statut(appareil, fiche, Fiche.Statut.SIGNEE)
    assert fiche.auteur == de_garde["a"] and fiche.hors_ligne


def test_reseau_revenu_apres_la_releve_le_chef_de_garde_valide(appareil, de_garde):
    """T41 : signée sans réseau pendant la garde, reçue après ; elle ne compte qu'une fois validée."""
    appareil.connecter(de_garde["a"])
    appareil.preparer()
    fiche = Fiche.objects.get()
    appareil.contexte.set_offline(True)
    appareil.remplir(fiche)
    appareil.signer()
    appareil.page.wait_for_selector("text=Fiche signée et gardée sur l'appareil")

    releve = timezone.now()
    AffectationGarde.objects.update(fin=releve)
    Creneau.objects.update(fin=releve)
    appareil.contexte.set_offline(False)
    appareil.page.evaluate("window.KazernHorsLigne.envoyer()")
    appareil.page.wait_for_selector("text=Fiche reçue après votre garde")
    assert appareil.saisies_locales() == []
    fiche.refresh_from_db()
    assert fiche.statut == Fiche.Statut.A_FAIRE

    appareil.aller(reverse("verifications:a_faire"))
    appareil.se_deconnecter()
    appareil.page.wait_for_url(re.compile("connexion"))
    appareil.connecter(de_garde["chef_garde"])
    appareil.page.set_viewport_size({"width": 390, "height": 844})
    appareil.aller(reverse("verifications:conflits"))
    if dossier := os.environ.get("KAZERN_CAPTURES"):
        appareil.page.screenshot(path=f"{dossier}/t41.png", full_page=True)
    appareil.page.click("text=Valider la vérification")
    _attendre_statut(appareil, fiche, Fiche.Statut.SIGNEE)
    assert fiche.auteur == de_garde["a"]


def test_deconnexion_sans_reseau_garde_le_brouillon_et_ferme_la_session_au_retour(appareil, de_garde):
    appareil.connecter(de_garde["a"])
    appareil.preparer()
    fiche = Fiche.objects.get()
    appareil.remplir(fiche)
    appareil.contexte.set_offline(True)
    appareil.se_deconnecter("garder")
    appareil.page.wait_for_selector("text=Pas de réseau")
    assert appareil.pages_gardees() == []
    appareil.aller(reverse("verifications:a_faire"))
    assert appareil.hors_ligne()

    # Au retour du réseau, la session restée ouverte sur le serveur est fermée avant tout autre usage.
    appareil.contexte.set_offline(False)
    appareil.page.wait_for_url(re.compile("connexion"))

    appareil.connecter(de_garde["b"])
    appareil.preparer(fiche_attendue=False)
    assert appareil.saisies_locales() == []
    appareil.se_deconnecter()  # rien en attente pour B : aucune question
    appareil.page.wait_for_url(re.compile("connexion"))

    appareil.connecter(de_garde["a"])
    appareil.preparer()
    assert len(appareil.saisies_locales()) == 1
    appareil.page.click("text=Reprendre")
    appareil.page.wait_for_selector("text=Saisie reprise là où vous l'aviez laissée")
    assert appareil.page.input_value("[name=pression-valeur]") == "180"


def test_deconnexion_annulee_puis_suppression_explicite(appareil, de_garde):
    appareil.connecter(de_garde["a"])
    appareil.preparer()
    appareil.remplir(Fiche.objects.get())
    appareil.se_deconnecter("annuler")
    assert "/verifications/saisie/" in appareil.page.url
    appareil.se_deconnecter("supprimer")
    appareil.page.wait_for_url(re.compile("connexion"))
    appareil.connecter(de_garde["a"])
    appareil.preparer()
    assert appareil.saisies_locales() == []


def test_memoire_pleine_signalee_et_fiche_envoyee_directement(appareil, de_garde):
    """Quota dépassé : l'écran le dit, et la fiche signée part sans passer par le stockage."""
    appareil.connecter(de_garde["a"])
    appareil.preparer()
    fiche = Fiche.objects.get()
    appareil.page.add_init_script(
        "IDBObjectStore.prototype.put = () => { throw new DOMException('plein', 'QuotaExceededError'); };"
    )
    appareil.remplir(fiche)
    appareil.page.wait_for_selector("text=Saisie NON enregistrée")
    appareil.contexte.set_offline(True)
    appareil.signer()
    appareil.page.wait_for_selector("text=Fiche NON enregistrée")
    appareil.contexte.set_offline(False)
    appareil.page.click("[data-signer]")
    _attendre_statut(appareil, fiche, Fiche.Statut.SIGNEE)


def test_brouillon_avec_photos_au_dela_de_la_limite_de_localstorage(appareil, de_garde):
    """CA-13e : localStorage plafonnait vers 5 Mo, tous comptes confondus."""
    appareil.connecter(de_garde["a"])
    appareil.preparer()
    taille = appareil.page.evaluate(
        """async () => {
          const photos = {};
          for (let i = 0; i < 12; i++) photos["p" + i] = "x".repeat(2 * 1024 * 1024);
          const base = window.KazernHorsLigne;
          await base.ecrireBrouillon({ cle: "gros", titre: "t", page: "/", le: "", contenu: { photos } });
          const lu = await base.lireBrouillon("gros");
          return Object.values(lu.contenu.photos).join("").length;
        }"""
    )
    assert taille == 24 * 1024 * 1024


def test_page_gardee_jamais_presentee_pour_un_autre_centre(appareil, de_garde):
    liste = reverse("verifications:a_faire")
    appareil.connecter(de_garde["a"])
    appareil.preparer()
    appareil.contexte.set_offline(True)
    appareil.aller(f"{liste}?cis={de_garde['cis'].pk}")  # même centre, autre adresse
    assert appareil.page.locator("#titre-mes").count() == 1
    appareil.aller(f"{liste}?cis={de_garde['cis'].pk + 1000}")
    assert appareil.hors_ligne()


def test_inactivite_sans_reseau_efface_les_pages_gardees(appareil, de_garde):
    appareil.connecter(de_garde["a"])
    appareil.preparer()
    appareil.page.clock.install()
    appareil.aller(reverse("verifications:a_faire"))
    appareil.contexte.set_offline(True)
    appareil.page.clock.fast_forward("21:00")
    appareil.page.wait_for_selector("text=Pas de réseau")
    assert appareil.pages_gardees() == []


def test_anciennes_saisies_sans_auteur_effacees_sans_etre_envoyees(appareil, de_garde):
    appareil.connecter(de_garde["a"])
    appareil.page.evaluate("localStorage.setItem('kp-boite-envoi', '[]'); localStorage.setItem('kp-saisie-x', '{}')")
    appareil.aller(reverse("verifications:a_faire"))
    assert appareil.page.evaluate("Object.keys(localStorage).filter((c) => c.startsWith('kp-'))") == []
