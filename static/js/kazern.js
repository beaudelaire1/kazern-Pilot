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

  /* PWA installable (spec 19.1). */
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js").catch(function () {});
    });
  }
})();
