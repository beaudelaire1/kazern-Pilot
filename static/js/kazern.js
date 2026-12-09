/* Kazern Pilot — JavaScript natif minimal (spec 21.1 : aucun framework). */
(function () {
  "use strict";

  var racine = document.documentElement;

  /* Thème : le serveur mémorise le choix (cookie), on l'applique sans recharger. */
  document.body.addEventListener("kp:theme", function (evenement) {
    var theme = evenement.detail && evenement.detail.value;
    if (theme) racine.dataset.theme = theme;
  });

  /* Navigation latérale repliable sur mobile. */
  var bouton = document.querySelector("[data-bascule-navigation]");
  var navigation = document.querySelector("[data-navigation]");
  if (bouton && navigation) {
    bouton.addEventListener("click", function () {
      var ouverte = navigation.classList.toggle("est-ouverte");
      bouton.setAttribute("aria-expanded", String(ouverte));
    });
    document.addEventListener("keydown", function (evenement) {
      if (evenement.key === "Escape" && navigation.classList.contains("est-ouverte")) {
        navigation.classList.remove("est-ouverte");
        bouton.setAttribute("aria-expanded", "false");
        bouton.focus();
      }
    });
  }

  /* Bandeau hors ligne (spec 19.2). */
  var bandeau = document.querySelector("[data-bandeau-hors-ligne]");
  function majReseau() {
    if (bandeau) bandeau.hidden = navigator.onLine;
  }
  window.addEventListener("online", majReseau);
  window.addEventListener("offline", majReseau);
  majReseau();

  /* Filtres : un changement de liste recharge la page (sans JS, un bouton « Afficher » reste disponible). */
  document.addEventListener("change", function (evenement) {
    var cible = evenement.target;
    if (cible.matches && cible.matches("[data-soumission-auto]") && cible.form) cible.form.submit();
  });

  document.addEventListener("click", function (evenement) {
    var cible = evenement.target.closest ? evenement.target.closest("[data-imprimer], [data-ouvre-panneau]") : null;
    if (!cible) return;
    if (cible.hasAttribute("data-imprimer")) window.print();
    if (cible.hasAttribute("data-ouvre-panneau")) {
      var panneau = document.getElementById("panneau-candidats");
      if (panneau) panneau.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  });

  /* Déconnexion : la garde du jour mise en cache ne doit pas rester sur un poste partagé. */
  document.addEventListener("submit", function (evenement) {
    var action = evenement.target.getAttribute("action") || "";
    if (action.indexOf("deconnexion") !== -1 && window.caches) window.caches.delete("kazern-garde");
  });

  /* Champ à copier : sélection au focus. */
  document.addEventListener("focusin", function (evenement) {
    if (evenement.target.matches && evenement.target.matches("[data-selection-auto]")) evenement.target.select();
  });

  /* Abonnement aux notifications push (spec 14.1). */
  function octetsDepuisBase64(texte) {
    var rembourre = (texte + "===".slice((texte.length + 3) % 4)).replace(/-/g, "+").replace(/_/g, "/");
    var brut = window.atob(rembourre);
    var sortie = new Uint8Array(brut.length);
    for (var i = 0; i < brut.length; i++) sortie[i] = brut.charCodeAt(i);
    return sortie;
  }
  var boutonPush = document.querySelector("[data-activer-push]");
  if (boutonPush) {
    var etatPush = document.querySelector("[data-etat-push]");
    var dire = function (texte) { if (etatPush) etatPush.textContent = texte; };
    if (!("serviceWorker" in navigator) || !("PushManager" in window)) {
      boutonPush.disabled = true;
      dire("Ce navigateur ne gère pas les notifications push. Sur iPhone, ajoutez d'abord l'application à l'écran d'accueil.");
    }
    boutonPush.addEventListener("click", function () {
      var jeton = "";
      try { jeton = JSON.parse(document.body.getAttribute("hx-headers"))["X-CSRFToken"]; } catch (e) { jeton = ""; }
      Notification.requestPermission().then(function (permission) {
        if (permission !== "granted") { dire("Autorisation refusée : réactivez-la dans les réglages du navigateur."); return null; }
        return navigator.serviceWorker.ready.then(function (enregistrement) {
          return enregistrement.pushManager.subscribe({
            userVisibleOnly: true,
            applicationServerKey: octetsDepuisBase64(boutonPush.dataset.cle)
          });
        }).then(function (abonnement) {
          return fetch(boutonPush.dataset.url, {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json", "X-CSRFToken": jeton },
            body: JSON.stringify(abonnement)
          });
        }).then(function (reponse) {
          if (reponse && reponse.ok) { dire("Notifications activées sur cet appareil."); window.location.reload(); }
          else dire("L'abonnement n'a pas pu être enregistré.");
        });
      }).catch(function () { dire("L'abonnement a échoué. Réessayez plus tard."); });
    });
  }

  /* PWA installable (spec 19.1). */
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js").catch(function () {});
    });
  }
})();
