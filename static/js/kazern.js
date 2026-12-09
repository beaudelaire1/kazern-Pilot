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

  /* PWA installable (spec 19.1). */
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js").catch(function () {});
    });
  }
})();
