/* Documents du centre : éditeur de texte riche et hauteur de l'aperçu (JavaScript natif, sans dépendance).
   Sans JavaScript, le texte se saisit dans un simple champ : le serveur le met en forme et le nettoie. */
(function () {
  "use strict";

  var COMMANDES = [
    { libelle: "G", titre: "Gras", commande: "bold" },
    { libelle: "I", titre: "Italique", commande: "italic" },
    { libelle: "S", titre: "Souligné", commande: "underline" },
    { libelle: "Titre", titre: "Titre de partie", commande: "formatBlock", valeur: "h3" },
    { libelle: "Sous-titre", titre: "Sous-titre", commande: "formatBlock", valeur: "h4" },
    { libelle: "¶", titre: "Paragraphe normal", commande: "formatBlock", valeur: "p" },
    { libelle: "• Liste", titre: "Liste à puces", commande: "insertUnorderedList" },
    { libelle: "1. Liste", titre: "Liste numérotée", commande: "insertOrderedList" },
    { libelle: "« »", titre: "Citation", commande: "formatBlock", valeur: "blockquote" },
    { libelle: "Effacer", titre: "Retirer la mise en forme", commande: "removeFormat" },
  ];

  function creerEditeur(champ) {
    var cadre = document.createElement("div");
    cadre.className = "editeur";
    var barre = document.createElement("div");
    barre.className = "editeur-barre";
    barre.setAttribute("role", "toolbar");
    barre.setAttribute("aria-label", "Mise en forme du texte");
    var zone = document.createElement("div");
    zone.className = "editeur-zone";
    zone.contentEditable = "true";
    zone.setAttribute("role", "textbox");
    zone.setAttribute("aria-multiline", "true");
    var etiquette = document.querySelector('label[for="' + champ.id + '"]');
    if (etiquette) {
      etiquette.id = etiquette.id || champ.id + "_etiquette";
      zone.setAttribute("aria-labelledby", etiquette.id);
      etiquette.addEventListener("click", function () { zone.focus(); });
    }
    // Le texte vient du serveur, déjà nettoyé (ou de la saisie de l'utilisateur lui-même).
    zone.innerHTML = champ.value;

    COMMANDES.forEach(function (c) {
      var bouton = document.createElement("button");
      bouton.type = "button";
      bouton.textContent = c.libelle;
      bouton.title = c.titre;
      bouton.setAttribute("aria-label", c.titre);
      bouton.addEventListener("mousedown", function (e) { e.preventDefault(); });
      bouton.addEventListener("click", function () {
        zone.focus();
        document.execCommand(c.commande, false, c.valeur ? "<" + c.valeur + ">" : null);
        synchroniser();
      });
      barre.appendChild(bouton);
    });

    function synchroniser() { champ.value = zone.innerHTML; }
    zone.addEventListener("input", synchroniser);
    // Collage : texte brut seulement, la mise en forme d'un traitement de texte n'est pas reprise.
    zone.addEventListener("paste", function (e) {
      var texte = (e.clipboardData || window.clipboardData).getData("text/plain");
      if (texte) {
        e.preventDefault();
        document.execCommand("insertText", false, texte);
      }
    });
    try { document.execCommand("defaultParagraphSeparator", false, "p"); } catch (erreur) { /* ancien navigateur */ }

    cadre.appendChild(barre);
    cadre.appendChild(zone);
    champ.hidden = true;
    champ.parentNode.insertBefore(cadre, champ.nextSibling);
    if (champ.form) champ.form.addEventListener("submit", synchroniser);
  }

  Array.prototype.forEach.call(document.querySelectorAll("textarea[data-editeur]"), creerEditeur);

  /* Aperçu : le cadre prend la hauteur de la feuille (même origine). */
  function ajuster(cadre) {
    try {
      var doc = cadre.contentDocument;
      if (doc && doc.documentElement) cadre.style.height = doc.documentElement.scrollHeight + 4 + "px";
    } catch (erreur) { /* hauteur par défaut */ }
  }
  Array.prototype.forEach.call(document.querySelectorAll("[data-apercu-document]"), function (cadre) {
    cadre.addEventListener("load", function () { ajuster(cadre); });
    window.addEventListener("resize", function () { ajuster(cadre); });
    ajuster(cadre);
  });
})();
