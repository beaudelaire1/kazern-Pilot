/* Armement (P10.3) : arbre repliable, recherche, réordonnancement par glisser-déposer.
 * La quantité en ligne est envoyée par htmx (Entrée ou sortie du champ). Sans dépendance. */
(function () {
  "use strict";

  function basculer(noeud, ouvert) {
    noeud.classList.toggle("est-replie", !ouvert);
    noeud.setAttribute("aria-expanded", ouvert ? "true" : "false");
  }
  document.addEventListener("click", function (e) {
    var bouton = e.target.closest("[data-bascule-noeud]");
    if (bouton) {
      var noeud = bouton.closest("[data-noeud]");
      basculer(noeud, noeud.classList.contains("est-replie"));
      return;
    }
    if (e.target.closest("[data-tout-deplier]")) document.querySelectorAll("[data-noeud]").forEach(function (n) { basculer(n, true); });
    if (e.target.closest("[data-tout-replier]")) document.querySelectorAll("[data-noeud]").forEach(function (n) { basculer(n, false); });
  });

  /* Vue d'ensemble à l'ouverture : emplacements principaux repliés, sauf celui visé par l'ancre
   * (retour après enregistrement). Sans JavaScript, tout reste déplié. */
  var cible = window.location.hash ? document.querySelector(window.location.hash) : null;
  document.querySelectorAll(".arbre[role=tree] > [data-noeud]").forEach(function (n) {
    if (!cible || !n.contains(cible)) basculer(n, false);
  });

  /* Recherche : garde les lignes et emplacements qui correspondent, ouvre leurs parents. */
  var champ = document.querySelector("[data-recherche-arbre]");
  var compte = document.querySelector("[data-recherche-compte]");
  function normaliser(t) { return t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase(); }
  if (champ) {
    champ.addEventListener("input", function () {
      var q = normaliser(champ.value.trim());
      var trouvees = 0;
      document.querySelectorAll("[data-noeud]").forEach(function (n) { n.classList.remove("hors-recherche"); });
      document.querySelectorAll("tr[data-ligne]").forEach(function (l) {
        var ok = !q || normaliser(l.getAttribute("data-recherche")).indexOf(q) !== -1;
        l.classList.toggle("hors-recherche", !ok);
        l.classList.toggle("dans-recherche", Boolean(q) && ok);
        if (q && ok) trouvees++;
      });
      if (q) {
        var noeuds = Array.prototype.slice.call(document.querySelectorAll("[data-noeud]")).reverse();
        noeuds.forEach(function (n) {
          var titre = normaliser(n.getAttribute("data-recherche")).indexOf(q) !== -1;
          var contenu = n.querySelector("tr.dans-recherche, [data-noeud]:not(.hors-recherche)");
          var garde = titre || contenu;
          n.classList.toggle("hors-recherche", !garde);
          if (garde) basculer(n, true);
          if (titre) n.querySelectorAll("tr[data-ligne]").forEach(function (l) { l.classList.remove("hors-recherche"); });
        });
      }
      if (compte) compte.textContent = q ? trouvees + " matériel" + (trouvees > 1 ? "s" : "") + " trouvé" + (trouvees > 1 ? "s" : "") : "";
    });
  }

  /* Glisser-déposer des lignes dans leur emplacement, enregistré aussitôt. */
  var glisse = null;
  document.querySelectorAll("tbody[data-glisser]").forEach(function (corps) {
    corps.addEventListener("dragstart", function (e) {
      glisse = e.target.closest("tr[data-ligne]");
      if (!glisse || e.target.closest("input, button, select, details")) { e.preventDefault(); glisse = null; return; }
      glisse.classList.add("en-deplacement");
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", glisse.getAttribute("data-ligne"));
    });
    corps.addEventListener("dragover", function (e) {
      if (!glisse || glisse.parentNode !== corps) return;
      e.preventDefault();
      var cible = e.target.closest("tr[data-ligne]");
      if (!cible || cible === glisse) return;
      var milieu = cible.getBoundingClientRect().top + cible.offsetHeight / 2;
      corps.insertBefore(glisse, e.clientY < milieu ? cible : cible.nextSibling);
    });
    corps.addEventListener("dragend", function () {
      if (!glisse) return;
      glisse.classList.remove("en-deplacement");
      var donnees = new FormData();
      donnees.append("action", "ordonner");
      donnees.append("compartiment", corps.getAttribute("data-compartiment"));
      corps.querySelectorAll("tr[data-ligne]").forEach(function (l) { donnees.append("ordre", l.getAttribute("data-ligne")); });
      var jeton = document.querySelector("input[name=csrfmiddlewaretoken]");
      var ligne = glisse;
      glisse = null;
      fetch(corps.getAttribute("data-url"), {
        method: "POST", body: donnees, credentials: "same-origin",
        headers: { "X-CSRFToken": jeton ? jeton.value : "", "HX-Request": "true" },
      }).then(function (r) {
        ligne.classList.add(r.ok ? "ligne-enregistree" : "ligne-erreur");
        window.setTimeout(function () { ligne.classList.remove("ligne-enregistree", "ligne-erreur"); }, 1600);
        if (!r.ok) window.location.reload();
      });
    });
  });
})();
