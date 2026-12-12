/* Déconnexion après inactivité (P10.4) : avertissement 60 s avant, « Rester connecté » ou
 * « Se déconnecter ». L'activité (clavier, souris, toucher, défilement, requêtes htmx) prolonge la
 * session côté serveur par un appel léger, au plus une fois par minute. Écrit en interne, sans
 * dépendance, compatible avec la CSP stricte. */
(function () {
  "use strict";
  var corps = document.body;
  var limite = parseInt(corps.getAttribute("data-inactivite-secondes") || "0", 10);
  var urlProlonger = corps.getAttribute("data-inactivite-prolonger");
  var modale = document.querySelector("[data-modale-inactivite]");
  if (!limite || !urlProlonger || !modale || typeof modale.showModal !== "function") return;

  var AVERTISSEMENT = 60;
  var derniereActivite = Date.now();
  var dernierAppel = Date.now();
  var compte = modale.querySelector("[data-inactivite-compte]");
  var minuteur = null;

  function jeton() {
    var champ = document.querySelector("input[name=csrfmiddlewaretoken]");
    return champ ? champ.value : "";
  }

  function prolonger() {
    dernierAppel = Date.now();
    return fetch(urlProlonger, {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRFToken": jeton(), "X-Requested-With": "fetch" },
    }).then(function (reponse) {
      if (reponse.status === 401) return reponse.json().then(function (d) { window.location.assign(d.connexion); });
    }).catch(function () {});
  }

  function activite() {
    if (modale.open) return; // pendant l'avertissement, seul un choix explicite compte
    derniereActivite = Date.now();
    if (Date.now() - dernierAppel > 60000) prolonger();
  }

  ["keydown", "mousedown", "mousemove", "touchstart", "scroll", "wheel"].forEach(function (nom) {
    window.addEventListener(nom, activite, { passive: true });
  });
  document.addEventListener("htmx:afterRequest", function () { derniereActivite = Date.now(); dernierAppel = Date.now(); });

  function deconnecter() {
    var formulaire = document.querySelector("form[data-formulaire-deconnexion]");
    if (formulaire) formulaire.submit();
    else window.location.reload();
  }

  modale.querySelector("[data-inactivite-rester]").addEventListener("click", function () {
    derniereActivite = Date.now();
    modale.close();
    prolonger();
  });
  modale.querySelector("[data-inactivite-quitter]").addEventListener("click", deconnecter);
  modale.addEventListener("cancel", function (e) { e.preventDefault(); }); // Échap ne vaut pas « rester »

  minuteur = window.setInterval(function () {
    var restant = Math.round(limite - (Date.now() - derniereActivite) / 1000);
    if (restant <= 0) {
      window.clearInterval(minuteur);
      window.location.reload(); // le serveur a fermé la session : retour à la connexion
      return;
    }
    if (restant <= AVERTISSEMENT) {
      compte.textContent = String(restant);
      if (!modale.open) modale.showModal();
    }
  }, 1000);
})();
