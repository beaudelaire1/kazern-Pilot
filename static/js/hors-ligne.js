/* Kazern Pilot — stockage hors ligne partitionné par compte (T40, RF-13, ADR-13).
 * Une base IndexedDB par compte : brouillons, fiches signées à envoyer, fiches refusées. Chaque
 * entrée porte son centre. Une page n'ouvre que la base du compte pour lequel elle a été rendue
 * (data-compte), et chaque envoi annonce ce compte : le serveur refuse la fiche d'un autre.
 * Chargé après kazern.js : les confirmations (data-confirmer) passent avant les actions d'ici. */
(function () {
  "use strict";

  var ANONYME = "anonyme";
  var compte = document.body.getAttribute("data-compte") || ANONYME;
  var connecte = compte !== ANONYME;
  var pageSecours = Boolean(document.querySelector("[data-page-hors-ligne]"));
  var MAGASINS = ["brouillons", "envois", "rejets"];
  var CLE_SORTIE = "kp_deconnexion_differee";

  /* Anciennes clés globales (avant T40) : leur auteur est inconnu, elles ne peuvent être attribuées
   * à personne. On les efface plutôt que de risquer de les envoyer sous un autre nom. */
  try {
    Object.keys(window.localStorage).forEach(function (cle) {
      if (/^kp-(boite-envoi|rejets|saisie-)/.test(cle) || cle === "htmx-history-cache") window.localStorage.removeItem(cle);
    });
  } catch (e) { /* stockage indisponible */ }

  /* --- Base du compte ------------------------------------------------------------------- */
  var baseOuverte = null;
  function ouvrir() {
    if (!connecte) return Promise.reject(new Error("Aucun compte connecté."));
    if (baseOuverte) return baseOuverte;
    baseOuverte = new Promise(function (ok, ko) {
      var demande = window.indexedDB.open("kazern-" + compte, 1);
      demande.onupgradeneeded = function () {
        MAGASINS.forEach(function (nom) { demande.result.createObjectStore(nom, { keyPath: "cle" }); });
      };
      demande.onsuccess = function () {
        var base = demande.result;
        base.onversionchange = function () { base.close(); baseOuverte = null; };
        base.onclose = function () { baseOuverte = null; };
        ok(base);
      };
      demande.onerror = function () { ko(demande.error); };
    });
    baseOuverte.catch(function () { baseOuverte = null; });
    return baseOuverte;
  }
  /* Résolue seulement quand la transaction est écrite : un quota dépassé est donc toujours signalé. */
  function transaction(mode, action) {
    return ouvrir().then(function (base) {
      return new Promise(function (ok, ko) {
        var t = base.transaction(MAGASINS, mode, { durability: "strict" });
        var demande = action(t);
        t.oncomplete = function () { ok(demande ? demande.result : undefined); };
        t.onabort = function () { ko(t.error || new Error("Écriture interrompue.")); };
      });
    });
  }
  function lister(magasin) {
    return transaction("readonly", function (t) { return t.objectStore(magasin).getAll(); }).then(function (liste) {
      return liste.sort(function (a, b) { return a.le < b.le ? -1 : 1; });
    });
  }
  function supprimer(magasin, cle) {
    return transaction("readwrite", function (t) { t.objectStore(magasin).delete(cle); });
  }
  function deplacer(de, vers, element) {
    return transaction("readwrite", function (t) {
      t.objectStore(vers).put(element);
      t.objectStore(de).delete(element.cle);
    });
  }
  function bilan() {
    return Promise.all(MAGASINS.map(lister)).then(function (l) {
      return { brouillons: l[0], envois: l[1], rejets: l[2], total: l[0].length + l[1].length + l[2].length };
    });
  }

  /* --- Affichage : état de la boîte d'envoi et liste « Sur cet appareil » ------------------- */
  var blocage = ""; // pourquoi les fiches ne partent pas alors que le réseau est là
  function s(n) { return n > 1 ? "s" : ""; }
  function afficher() {
    if (!connecte) return Promise.resolve();
    return bilan().then(function (b) {
      var n = b.envois.length, r = b.rejets.length;
      document.querySelectorAll("[data-etat-boite-envoi]").forEach(function (el) {
        var texte = el.querySelector("span");
        if (!el.dataset.texteInitial) el.dataset.texteInitial = texte.textContent;
        el.className = "etat hors-ligne-info etat--" + (n || r ? "attente" : "ok");
        if (n) texte.textContent = n + " fiche" + s(n) + " signée" + s(n) + " en attente d'envoi : " + (blocage || "elles partiront au retour du réseau.");
        else if (r) texte.textContent = r + " fiche" + s(r) + " refusée" + s(r) + " par le serveur : voir « Sur cet appareil ».";
        else texte.textContent = el.dataset.texteInitial;
      });
      afficherListe(b);
    }).catch(function () {
      document.querySelectorAll("[data-etat-boite-envoi]").forEach(function (el) {
        el.className = "etat hors-ligne-info etat--alerte";
        el.querySelector("span").textContent = "Cet appareil ne permet pas de conserver les saisies : ne travaillez pas sans réseau.";
      });
    });
  }
  function bouton(libelle, action, magasin, cle) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "bouton bouton--discret bouton--petit";
    b.textContent = libelle;
    b.dataset.actionLocale = action;
    b.dataset.magasin = magasin;
    b.dataset.cle = cle;
    return b;
  }
  function ligne(element, magasin, statut, ton) {
    var li = document.createElement("li");
    li.className = "ligne";
    var texte = document.createElement("div");
    texte.className = "ligne-texte";
    var titre = document.createElement("strong");
    titre.textContent = element.titre;
    var infos = document.createElement("span");
    infos.className = "texte-doux";
    infos.textContent = new Date(element.le).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) + (element.message ? " · " + element.message : "");
    texte.appendChild(titre);
    texte.appendChild(infos);
    li.appendChild(texte);
    var etat = document.createElement("span");
    etat.className = "etat etat--" + ton;
    etat.textContent = statut;
    li.appendChild(etat);
    if (magasin === "brouillons") {
      var lien = document.createElement("a");
      lien.className = "bouton bouton--discret bouton--petit";
      lien.href = element.page;
      lien.textContent = "Reprendre";
      li.appendChild(lien);
    }
    if (magasin === "rejets") li.appendChild(bouton("Renvoyer", "renvoyer", magasin, element.cle));
    if (magasin !== "envois") {
      var retirer = bouton("Supprimer", "supprimer", magasin, element.cle);
      retirer.setAttribute("data-confirmer", "Cette saisie n'existe que sur cet appareil. Elle sera perdue.");
      retirer.setAttribute("data-confirmer-titre", "Supprimer la saisie ?");
      retirer.setAttribute("data-confirmer-action", "Supprimer");
      li.appendChild(retirer);
    }
    return li;
  }
  function afficherListe(b) {
    var section = document.querySelector("[data-sur-cet-appareil]");
    if (!section) return;
    var liste = section.querySelector("ul");
    liste.textContent = "";
    b.envois.forEach(function (e) { liste.appendChild(ligne(e, "envois", "Signée, pas encore reçue", "attente")); });
    b.rejets.forEach(function (e) { liste.appendChild(ligne(e, "rejets", "Refusée", "alerte")); });
    b.brouillons.forEach(function (e) { liste.appendChild(ligne(e, "brouillons", "Brouillon", "a-faire")); });
    section.hidden = b.total === 0;
  }
  document.addEventListener("click", function (evenement) {
    var b = evenement.target.closest ? evenement.target.closest("[data-action-locale]") : null;
    if (!b || evenement.defaultPrevented) return;
    var magasin = b.dataset.magasin, cle = b.dataset.cle;
    if (b.dataset.actionLocale === "supprimer") { supprimer(magasin, cle).then(afficher, afficher); return; }
    lister(magasin).then(function (liste) {
      var element = liste.filter(function (e) { return e.cle === cle; })[0];
      if (!element) return null;
      delete element.message;
      return deplacer("rejets", "envois", element);
    }).then(afficher, afficher).then(envoyer);
  });

  /* --- Envoi (spec 10.3, 21.5) : le serveur applique chaque saisie une seule fois --------------- */
  function jetonCsrf() {
    try { return JSON.parse(document.body.getAttribute("hx-headers"))["X-CSRFToken"]; } catch (e) { return ""; }
  }
  function annoncer(element, etat, reponse) {
    document.dispatchEvent(new CustomEvent("kp:synchro", {
      detail: { corps: element.corps, etat: etat, reponse: reponse, message: reponse && reponse.erreur }
    }));
  }
  /* Résout { recue } ou { refusee }, ou { attente: motif } quand il faudra réessayer. */
  function transmettre(element) {
    return fetch(element.url, {
      method: "POST",
      credentials: "same-origin",
      redirect: "manual",
      headers: { "Content-Type": "application/json", "X-CSRFToken": jetonCsrf(), "X-Kazern-Compte": compte },
      body: JSON.stringify(element.corps)
    }).then(function (reponse) {
      if (reponse.ok) return reponse.json().then(function (json) { return { recue: json }; });
      if (reponse.status === 400 || reponse.status === 422) {
        return reponse.json().catch(function () { return {}; }).then(function (json) {
          return { refusee: { erreur: json.erreur || "refusée" } };
        });
      }
      if (reponse.type === "opaqueredirect" || reponse.status === 403 || reponse.status === 409) {
        return { attente: "reconnectez-vous avec le compte qui les a signées." };
      }
      return { attente: "le serveur ne répond pas, nouvel essai automatique." };
    }).catch(function () { return { attente: "" }; });
  }
  var envoiEnCours = false;
  function envoyer() {
    if (!connecte || envoiEnCours || !navigator.onLine) return Promise.resolve();
    envoiEnCours = true;
    return lister("envois").then(function (liste) {
      if (!liste.length) return false;
      var element = liste[0];
      return transmettre(element).then(function (issue) {
        blocage = issue.attente || "";
        if (issue.recue) {
          return supprimer("envois", element.cle).then(function () { annoncer(element, issue.recue.etat, issue.recue); return true; });
        }
        if (issue.refusee) {
          element.message = issue.refusee.erreur;
          return deplacer("envois", "rejets", element).then(function () { annoncer(element, "erreur", issue.refusee); return true; });
        }
        return false;
      });
    }).catch(function () { return false; }).then(function (continuer) {
      envoiEnCours = false;
      return afficher().then(function () { return continuer ? envoyer() : undefined; });
    });
  }

  /* --- Pages gardées par le service worker ---------------------------------------------------- */
  function purgerPages() {
    if (!window.caches) return Promise.resolve();
    return new Promise(function (ok) {
      var sw = navigator.serviceWorker && navigator.serviceWorker.controller;
      if (!sw) { ok(); return; }
      var canal = new MessageChannel();
      canal.port1.onmessage = ok;
      window.setTimeout(ok, 1500);
      sw.postMessage({ type: "kp:purger-pages" }, [canal.port2]);
    }).then(function () { return window.caches.keys(); }).then(function (cles) {
      return Promise.all(cles.filter(function (c) { return c.indexOf("kazern-prive-") === 0; }).map(function (c) { return window.caches.delete(c); }));
    }).catch(function () {});
  }

  /* --- Déconnexion : rien du compte sortant ne reste proposé au suivant -------------------------- */
  function demanderSort(b) {
    var modale = document.querySelector("[data-modale-saisies]");
    if (!modale || typeof modale.showModal !== "function") return Promise.resolve("garder");
    var parts = [], n = b.envois.length, r = b.rejets.length, d = b.brouillons.length;
    if (n) parts.push(n + " fiche" + s(n) + " signée" + s(n) + " non envoyée" + s(n));
    if (r) parts.push(r + " fiche" + s(r) + " refusée" + s(r));
    if (d) parts.push(d + " brouillon" + s(d));
    modale.querySelector("[data-bilan-saisies]").textContent = parts.join(", ");
    return new Promise(function (ok) {
      modale.returnValue = "";
      modale.onclose = function () { ok(modale.returnValue || "annuler"); };
      modale.showModal();
    });
  }
  function sortir(formulaire) {
    if (navigator.onLine) { formulaire.submit(); return; }
    /* Sans réseau, la session du serveur reste ouverte : elle sera fermée dès le retour du réseau. */
    try {
      window.localStorage.setItem(CLE_SORTIE, JSON.stringify({ url: formulaire.action, jeton: jetonCsrf() }));
    } catch (e) { /* stockage indisponible : l'inactivité fermera la session */ }
    window.location.replace("/hors-ligne/");
  }
  function quitter(formulaire, sansDemander) {
    return bilan().catch(function () { return { total: 0 }; }).then(function (b) {
      return !b.total || sansDemander ? "garder" : demanderSort(b);
    }).then(function (choix) {
      if (choix === "annuler") return null;
      var vidage = choix === "supprimer"
        ? transaction("readwrite", function (t) { MAGASINS.forEach(function (m) { t.objectStore(m).clear(); }); })
        : Promise.resolve();
      return vidage.then(purgerPages).then(function () { sortir(formulaire); });
    });
  }
  document.addEventListener("submit", function (evenement) {
    var action = evenement.target.getAttribute("action") || "";
    if (action.indexOf("deconnexion") === -1) return;
    evenement.preventDefault();
    quitter(evenement.target);
  });
  /* Inactivité : mêmes pages effacées ; les saisies restent dans la base de leur auteur. */
  function expirer() {
    return purgerPages().then(function () {
      if (navigator.onLine) window.location.reload();
      else window.location.replace("/hors-ligne/");
    });
  }
  function solderSortie() {
    var sortie = null;
    try { sortie = JSON.parse(window.localStorage.getItem(CLE_SORTIE)); } catch (e) { sortie = null; }
    if (!sortie || !navigator.onLine) return Promise.resolve();
    if (!connecte && !pageSecours) { // page de connexion : la session est déjà fermée
      window.localStorage.removeItem(CLE_SORTIE);
      return Promise.resolve();
    }
    return fetch(sortie.url, {
      method: "POST", credentials: "same-origin", redirect: "manual", headers: { "X-CSRFToken": sortie.jeton }
    }).then(function (reponse) {
      if (reponse.status >= 500) return;
      window.localStorage.removeItem(CLE_SORTIE);
      window.location.replace("/");
    }).catch(function () {});
  }

  window.KazernHorsLigne = {
    lireBrouillon: function (cle) {
      return transaction("readonly", function (t) { return t.objectStore("brouillons").get(cle); });
    },
    ecrireBrouillon: function (brouillon) {
      return transaction("readwrite", function (t) { t.objectStore("brouillons").put(brouillon); });
    },
    supprimerBrouillon: function (cle) { return supprimer("brouillons", cle); },
    /* Une seule transaction : la fiche signée est rangée et son brouillon retiré, ou rien ne change. */
    signer: function (element, cleBrouillon) {
      if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(function () {});
      return transaction("readwrite", function (t) {
        t.objectStore("envois").put(element);
        t.objectStore("brouillons").delete(cleBrouillon);
      }).then(afficher);
    },
    transmettre: transmettre,
    annoncer: annoncer,
    envoyer: envoyer,
    quitter: quitter,
    expirer: expirer
  };

  window.addEventListener("online", function () { solderSortie().then(envoyer); });
  window.setInterval(envoyer, 60000);
  solderSortie().then(afficher).then(envoyer);
})();
