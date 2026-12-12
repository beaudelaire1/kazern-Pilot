/* Kazern Pilot — saisie terrain d'une fiche de vérification (spec 10.3).
 * Une section par écran, gros boutons, « tout conforme » avec confirmation.
 * Tout est conservé sur l'appareil au fil de la saisie, dans la base du compte connecté ; la fiche
 * signée part dans la boîte d'envoi (hors-ligne.js) qui la transmet dès que le réseau est là. */
(function () {
  "use strict";

  var source = document.getElementById("donnees-saisie");
  var formulaire = document.querySelector("[data-formulaire-saisie]");
  if (!source || !formulaire) return;
  var donnees = JSON.parse(source.textContent);
  var stockage = window.KazernHorsLigne;
  var cle = donnees.brouillon;
  var titre = document.title.split(" · ")[0];
  var etapes = Array.prototype.slice.call(formulaire.querySelectorAll("[data-etape]"));
  var points = Array.prototype.slice.call(formulaire.querySelectorAll("[data-element]"));
  var boutons = {
    precedent: formulaire.querySelector("[data-precedent]"),
    suivant: formulaire.querySelector("[data-suivant]"),
    signer: formulaire.querySelector("[data-signer]")
  };
  var resultat = formulaire.querySelector("[data-resultat]");
  var brouillon = { fiche: donnees.fiche, reponses: {}, photos: {}, etape: 0, debut: new Date().toISOString() };
  var signee = false;

  /* Une écriture à la fois ; les modifications arrivées entre-temps partent dans la suivante. */
  var ecriture = false, aRefaire = false, echec = false;
  function memoriser() {
    if (signee || !(Object.keys(brouillon.reponses).length || Object.keys(brouillon.photos).length)) return;
    if (ecriture) { aRefaire = true; return; }
    ecriture = true;
    stockage.ecrireBrouillon({
      cle: cle, titre: titre, page: window.location.pathname, centre: donnees.centre, le: new Date().toISOString(), contenu: brouillon
    }).then(function () {
      if (echec) { echec = false; dire("Saisie de nouveau enregistrée sur l'appareil.", "ok"); }
    }, function () {
      echec = true;
      dire("Saisie NON enregistrée sur cet appareil (mémoire pleine ou indisponible). Gardez cette page ouverte et envoyez la fiche tant que le réseau est là.", "alerte");
    }).then(function () {
      ecriture = false;
      if (aRefaire) { aRefaire = false; memoriser(); }
    });
  }
  function uuid() {
    if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID();
    return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, function (c) {
      var r = (Math.random() * 16) | 0;
      return (c === "x" ? r : (r & 0x3) | 0x8).toString(16);
    });
  }
  function dire(texte, ton) {
    resultat.className = "resultat-saisie etat etat--" + (ton || "ok");
    resultat.textContent = texte;
  }

  /* --- Lecture d'un point ------------------------------------------------------------- */
  function reponse(point) {
    var id = point.dataset.element;
    var r = brouillon.reponses[id] || (brouillon.reponses[id] = {});
    return r;
  }
  function nonConforme(point) {
    var r = brouillon.reponses[point.dataset.element] || {};
    var type = point.dataset.type;
    var v = parseFloat(String(r.valeur || "").replace(",", "."));
    if (type === "etat") return r.etat === "nok";
    if (type === "quantite") return r.valeur !== undefined && r.valeur !== "" && v < parseFloat(point.querySelector("[data-attendu]").dataset.attendu || "0");
    if (type === "valeur") {
      var champ = point.querySelector("input");
      if (r.valeur === undefined || r.valeur === "" || isNaN(v)) return false;
      return (champ.dataset.min !== undefined && v < parseFloat(champ.dataset.min)) || (champ.dataset.max !== undefined && v > parseFloat(champ.dataset.max));
    }
    return false;
  }
  function renseigne(point) {
    var r = brouillon.reponses[point.dataset.element] || {};
    var type = point.dataset.type;
    if (type === "etat") return Boolean(r.etat);
    if (type === "quantite" || type === "valeur") return r.valeur !== undefined && r.valeur !== "";
    return true;
  }
  function actualiserPoint(point) {
    var nok = nonConforme(point);
    point.classList.toggle("point--nok", nok);
    point.classList.toggle("point--fait", renseigne(point) && !nok);
    var zone = point.querySelector("[data-zone-commentaire]");
    if (zone) zone.hidden = !nok;
  }
  function actualiserCompteur() {
    var obligatoires = points.filter(function (p) { return ["etat", "quantite", "valeur"].indexOf(p.dataset.type) !== -1; });
    var faits = obligatoires.filter(renseigne).length;
    var nok = points.filter(nonConforme).length;
    var barre = document.querySelector("[data-progression]");
    if (barre) barre.style.width = (obligatoires.length ? Math.round((100 * faits) / obligatoires.length) : 100) + "%";
    var compteur = document.querySelector("[data-compteur]");
    if (compteur) compteur.textContent = faits + " / " + obligatoires.length + " points vérifiés" + (nok ? " · " + nok + " non conforme" + (nok > 1 ? "s" : "") : "");
    return { manquants: obligatoires.filter(function (p) { return !renseigne(p); }), nok: points.filter(nonConforme) };
  }

  /* --- Restauration du brouillon ---------------------------------------------------------- */
  function restaurer() {
    var repris = false;
    points.forEach(function (point) {
      var r = brouillon.reponses[point.dataset.element];
      if (r) {
        repris = true;
        if (r.etat) { var radio = point.querySelector('input[value="' + r.etat + '"]'); if (radio) radio.checked = true; }
        var valeur = point.querySelector('[name$="-valeur"]'); if (valeur && r.valeur !== undefined) valeur.value = r.valeur;
        var commentaire = point.querySelector('[name$="-commentaire"]'); if (commentaire && r.commentaire) commentaire.value = r.commentaire;
      }
      var photo = brouillon.photos[point.dataset.element];
      if (photo) { var apercu = point.querySelector("[data-apercu]"); apercu.src = photo; apercu.hidden = false; }
      actualiserPoint(point);
    });
    if (repris) { var info = document.querySelector("[data-brouillon]"); if (info) info.hidden = false; }
  }

  /* --- Saisie ----------------------------------------------------------------------------- */
  formulaire.addEventListener("input", function (evenement) {
    var champ = evenement.target;
    var point = champ.closest("[data-element]");
    if (!point || champ.type === "file") return;
    var r = reponse(point);
    if (champ.type === "radio") r.etat = champ.value;
    else if (/-valeur$/.test(champ.name)) r.valeur = champ.value;
    else if (/-commentaire$/.test(champ.name)) r.commentaire = champ.value;
    memoriser();
    actualiserPoint(point);
    actualiserCompteur();
  });
  formulaire.addEventListener("change", function (evenement) {
    if (evenement.target.type === "radio") formulaire.dispatchEvent(new Event("input"));
  });

  formulaire.addEventListener("click", function (evenement) {
    var pas = evenement.target.closest("[data-pas]");
    if (pas) {
      var champ = pas.parentElement.querySelector("input");
      var valeur = champ.value === "" ? parseInt(champ.dataset.attendu || "0", 10) : parseInt(champ.value, 10) + parseInt(pas.dataset.pas, 10);
      champ.value = Math.max(0, valeur);
      champ.dispatchEvent(new Event("input", { bubbles: true }));
      return;
    }
    var tout = evenement.target.closest("[data-tout-conforme]");
    if (tout) {
      if (!tout.classList.contains("est-a-confirmer")) {
        tout.classList.add("est-a-confirmer");
        tout.querySelector("span").textContent = "Confirmer : tout est conforme ?";
        window.setTimeout(function () {
          tout.classList.remove("est-a-confirmer");
          tout.querySelector("span").textContent = "Tout conforme";
        }, 5000);
        return;
      }
      tout.classList.remove("est-a-confirmer");
      tout.querySelector("span").textContent = "Tout conforme";
      tout.closest("[data-etape]").querySelectorAll("[data-element]").forEach(function (point) {
        var r = reponse(point);
        if (point.dataset.type === "etat" && !r.etat) { r.etat = "ok"; point.querySelector('input[value="ok"]').checked = true; }
        if (point.dataset.type === "quantite" && (r.valeur === undefined || r.valeur === "")) {
          var champ = point.querySelector("input"); champ.value = champ.dataset.attendu; r.valeur = champ.value;
        }
        actualiserPoint(point);
      });
      memoriser();
      actualiserCompteur();
    }
  });

  /* Photos : réduites sur l'appareil (1280 px, JPEG) avant d'être conservées. */
  formulaire.addEventListener("change", function (evenement) {
    var champ = evenement.target;
    if (!champ.matches("[data-photo]") || !champ.files || !champ.files[0]) return;
    var point = champ.closest("[data-element]");
    var image = new Image();
    var lecteur = new FileReader();
    lecteur.onload = function () { image.src = lecteur.result; };
    image.onload = function () {
      var echelle = Math.min(1, 1280 / Math.max(image.width, image.height));
      var toile = document.createElement("canvas");
      toile.width = Math.round(image.width * echelle);
      toile.height = Math.round(image.height * echelle);
      toile.getContext("2d").drawImage(image, 0, 0, toile.width, toile.height);
      var url = toile.toDataURL("image/jpeg", 0.7);
      brouillon.photos[point.dataset.element] = url;
      memoriser();
      var apercu = point.querySelector("[data-apercu]");
      apercu.src = url;
      apercu.hidden = false;
    };
    lecteur.readAsDataURL(champ.files[0]);
  });

  /* --- Navigation ------------------------------------------------------------------------ */
  function afficher(rang) {
    rang = Math.max(0, Math.min(etapes.length - 1, rang));
    brouillon.etape = rang;
    memoriser();
    etapes.forEach(function (etape, i) { etape.hidden = i !== rang; });
    var finale = rang === etapes.length - 1;
    boutons.precedent.hidden = rang === 0;
    boutons.suivant.hidden = finale;
    boutons.signer.hidden = !finale;
    if (finale) resumer();
    var titre = etapes[rang].querySelector("h3");
    if (titre) { titre.setAttribute("tabindex", "-1"); titre.focus({ preventScroll: true }); }
    document.querySelector("[data-saisie]").scrollIntoView({ behavior: "smooth", block: "start" });
  }
  boutons.suivant.addEventListener("click", function () { afficher(brouillon.etape + 1); });
  boutons.precedent.addEventListener("click", function () { afficher(brouillon.etape - 1); });

  function resumer() {
    var bilan = actualiserCompteur();
    var zone = formulaire.querySelector("[data-resume]");
    zone.innerHTML = "";
    var liste = document.createElement("ul");
    liste.className = "liste-lignes";
    function ligne(texte, ton, point) {
      var li = document.createElement("li");
      li.className = "ligne";
      var bouton = document.createElement("button");
      bouton.type = "button";
      bouton.className = "lien-fort ligne-texte";
      bouton.textContent = texte;
      bouton.addEventListener("click", function () { afficher(etapes.indexOf(point.closest("[data-etape]"))); });
      var etat = document.createElement("span");
      etat.className = "etat etat--" + ton;
      etat.textContent = ton === "alerte" ? "Non conforme" : "À renseigner";
      li.appendChild(bouton);
      li.appendChild(etat);
      liste.appendChild(li);
    }
    bilan.manquants.forEach(function (p) { ligne(p.querySelector("legend").textContent.trim(), "a-faire", p); });
    bilan.nok.forEach(function (p) { ligne(p.querySelector("legend").textContent.trim(), "alerte", p); });
    var titre = document.createElement("p");
    if (bilan.manquants.length) titre.textContent = bilan.manquants.length + " point(s) à renseigner avant de signer :";
    else if (bilan.nok.length) titre.textContent = bilan.nok.length + " non-conformité(s) : une anomalie sera ouverte pour chacune.";
    else titre.textContent = "Tout est conforme. Il ne reste qu'à signer.";
    titre.className = bilan.manquants.length ? "etat etat--a-faire bloc" : bilan.nok.length ? "etat etat--alerte bloc" : "etat etat--ok bloc";
    zone.appendChild(titre);
    if (liste.children.length) zone.appendChild(liste);
    boutons.signer.disabled = bilan.manquants.length > 0;
  }

  /* --- Signature ------------------------------------------------------------------------- */
  var toile = formulaire.querySelector("[data-signature]");
  var ctx = toile.getContext("2d");
  var signe = false;
  var trace = false;
  function couleurTrait() { return getComputedStyle(toile).color || "#111"; }
  function position(evenement) {
    var cadre = toile.getBoundingClientRect();
    return { x: ((evenement.clientX - cadre.left) * toile.width) / cadre.width, y: ((evenement.clientY - cadre.top) * toile.height) / cadre.height };
  }
  toile.addEventListener("pointerdown", function (evenement) {
    trace = true;
    toile.setPointerCapture(evenement.pointerId);
    var p = position(evenement);
    ctx.strokeStyle = couleurTrait();
    ctx.lineWidth = 3;
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(p.x, p.y);
  });
  toile.addEventListener("pointermove", function (evenement) {
    if (!trace) return;
    var p = position(evenement);
    ctx.lineTo(p.x, p.y);
    ctx.stroke();
    signe = true;
  });
  ["pointerup", "pointercancel", "pointerleave"].forEach(function (nom) { toile.addEventListener(nom, function () { trace = false; }); });
  formulaire.querySelector("[data-effacer-signature]").addEventListener("click", function () {
    ctx.clearRect(0, 0, toile.width, toile.height);
    signe = false;
  });

  /* --- Envoi ---------------------------------------------------------------------------- */
  function position_gps() {
    var caseGeo = formulaire.querySelector("[data-geoloc]");
    return new Promise(function (resoudre) {
      if (!caseGeo.checked || !navigator.geolocation) return resoudre(null);
      navigator.geolocation.getCurrentPosition(
        function (pos) { resoudre([pos.coords.latitude, pos.coords.longitude]); },
        function () { resoudre(null); },
        { timeout: 5000, maximumAge: 60000 }
      );
    });
  }

  formulaire.addEventListener("submit", function (evenement) {
    evenement.preventDefault();
    var bilan = actualiserCompteur();
    if (bilan.manquants.length) { resumer(); return; }
    if (!signe) { dire("Signez la fiche dans le cadre avant d'envoyer.", "a-faire"); toile.focus(); return; }
    boutons.signer.disabled = true;
    position_gps().then(function (geo) {
      // Une signature blanche sur fond transparent : on la rend lisible sur fond clair.
      var copie = document.createElement("canvas");
      copie.width = toile.width; copie.height = toile.height;
      var c = copie.getContext("2d");
      c.fillStyle = "#fff"; c.fillRect(0, 0, copie.width, copie.height);
      c.filter = "brightness(0)";
      c.drawImage(toile, 0, 0);
      var saisie = {
        saisie: brouillon.saisie || uuid(),
        fiche: donnees.fiche,
        version: donnees.version,
        engin: donnees.engin,
        reponses: brouillon.reponses,
        photos: brouillon.photos,
        signature: copie.toDataURL("image/png"),
        debut: brouillon.debut,
        fin: new Date().toISOString(),
        geo: geo,
        hors_ligne: !navigator.onLine
      };
      var element = {
        cle: saisie.saisie, url: donnees.synchro, titre: titre, centre: donnees.centre, le: saisie.fin, corps: saisie
      };
      signee = true; // le brouillon ne doit plus être réécrit
      stockage.signer(element, cle).then(function () {
        fermerSaisie();
        if (!navigator.onLine) dire("Fiche signée et gardée sur l'appareil. Elle partira automatiquement au retour du réseau.", "attente");
        else dire("Envoi en cours…", "attente");
        stockage.envoyer();
      }, function () { envoyerSansGarder(element); });
    });
  });
  function fermerSaisie() {
    formulaire.querySelectorAll(".etape-saisie, .saisie-navigation").forEach(function (el) { el.hidden = true; });
  }
  /* L'appareil ne peut pas garder la fiche : envoi direct, et le formulaire reste ouvert s'il échoue. */
  function envoyerSansGarder(element) {
    function rouvrir() { signee = false; boutons.signer.disabled = false; }
    function echouer() {
      rouvrir();
      dire("Fiche NON enregistrée : l'appareil ne peut pas la garder et elle n'a pas été envoyée. Gardez cette page ouverte et signez de nouveau quand le réseau est là.", "alerte");
    }
    if (!navigator.onLine) { echouer(); return; }
    dire("Envoi en cours…", "attente");
    stockage.transmettre(element).then(function (issue) {
      if (issue.attente !== undefined) { echouer(); return; }
      if (issue.refusee) { rouvrir(); stockage.annoncer(element, "erreur", issue.refusee); return; }
      fermerSaisie();
      stockage.supprimerBrouillon(cle).catch(function () {});
      stockage.annoncer(element, issue.recue.etat, issue.recue);
    });
  }

  document.addEventListener("kp:synchro", function (evenement) {
    var d = evenement.detail || {};
    if (!d.corps || d.corps.fiche !== donnees.fiche) return;
    if (d.etat === "erreur") { dire("Fiche refusée : " + d.message, "alerte"); return; }
    if (d.etat === "a_valider") { dire("Fiche reçue après votre garde : elle est signalée au chef de garde et comptera quand il l'aura validée.", "attente"); return; }
    if (d.etat === "conflit") { dire("Cette fiche avait déjà été signée sur un autre appareil : votre saisie est conservée pour arbitrage par le chef de garde.", "attente"); return; }
    var texte = d.reponse && d.reponse.non_conformes
      ? "Fiche enregistrée. " + d.reponse.non_conformes + " non-conformité(s) : anomalies ouvertes et chef de garde prévenu si nécessaire."
      : "Fiche enregistrée : tout est conforme.";
    dire(texte, d.reponse && d.reponse.non_conformes ? "attente" : "ok");
    if (d.reponse && d.reponse.fiche) {
      var lien = document.createElement("a");
      lien.className = "bouton bouton--discret";
      lien.href = d.reponse.fiche;
      lien.textContent = "Voir la fiche";
      resultat.appendChild(document.createTextNode(" "));
      resultat.appendChild(lien);
    }
  });

  /* Le brouillon se lit de façon asynchrone : le formulaire est inerte jusque-là. */
  formulaire.inert = true;
  stockage.lireBrouillon(cle).catch(function () {
    dire("Cet appareil ne permet pas de garder la saisie : restez sur cette page et envoyez la fiche tant que le réseau est là.", "alerte");
    return null;
  }).then(function (garde) {
    if (garde) {
      brouillon = garde.contenu;
      donnees.fiche = brouillon.fiche; // vérification ponctuelle : l'identifiant d'origine est repris
    }
    if (!brouillon.saisie) brouillon.saisie = uuid();
    restaurer();
    formulaire.inert = false;
    afficher(Math.min(brouillon.etape || 0, etapes.length - 1));
    actualiserCompteur();
  });
})();
