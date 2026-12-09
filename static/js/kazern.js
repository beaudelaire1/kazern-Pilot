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
    if (action.indexOf("deconnexion") !== -1 && window.caches) {
      window.caches.delete("kazern-garde");
      window.caches.delete("kazern-verifs");
    }
  });

  /* Bouton « Copier » : copie le texte de l'élément visé par data-copier (id). */
  document.addEventListener("click", function (evenement) {
    var bouton = evenement.target.closest ? evenement.target.closest("[data-copier]") : null;
    if (!bouton) return;
    var source = document.getElementById(bouton.getAttribute("data-copier"));
    if (!source || !navigator.clipboard) return;
    var libelle = bouton.textContent;
    navigator.clipboard.writeText(source.textContent.trim()).then(function () {
      bouton.textContent = "Copiée";
      window.setTimeout(function () { bouton.textContent = libelle; }, 2000);
    });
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

  /* Boîte d'envoi hors ligne (spec 10.3, 21.5) : chaque saisie porte son identifiant ; le
   * serveur l'applique une seule fois, on peut donc la renvoyer sans risque jusqu'au succès. */
  var CLE_BOITE = "kp-boite-envoi";
  function boite() {
    try { return JSON.parse(window.localStorage.getItem(CLE_BOITE)) || []; } catch (e) { return []; }
  }
  function ranger(liste) {
    try { window.localStorage.setItem(CLE_BOITE, JSON.stringify(liste)); } catch (e) { /* mémoire pleine */ }
    majBoite();
  }
  function majBoite() {
    var n = boite().length;
    document.querySelectorAll("[data-etat-boite-envoi]").forEach(function (el) {
      if (!el.dataset.texteInitial) el.dataset.texteInitial = el.querySelector("span").textContent;
      el.className = "etat hors-ligne-info etat--" + (n ? "attente" : "ok");
      el.querySelector("span").textContent = n
        ? n + " fiche" + (n > 1 ? "s" : "") + " signée" + (n > 1 ? "s" : "") + " en attente d'envoi : elles partiront au retour du réseau."
        : el.dataset.texteInitial;
    });
  }
  function jetonCsrf() {
    try { return JSON.parse(document.body.getAttribute("hx-headers"))["X-CSRFToken"]; } catch (e) { return ""; }
  }
  var envoiEnCours = false;
  function envoyerBoite() {
    if (envoiEnCours || !navigator.onLine) return;
    var liste = boite();
    if (!liste.length) return;
    envoiEnCours = true;
    var element = liste[0];
    fetch(element.url, {
      method: "POST",
      credentials: "same-origin",
      redirect: "manual",
      headers: { "Content-Type": "application/json", "X-CSRFToken": jetonCsrf() },
      body: JSON.stringify(element.corps)
    }).then(function (reponse) {
      if (reponse.ok) {
        return reponse.json().then(function (json) {
          ranger(boite().filter(function (e) { return e.corps.saisie !== element.corps.saisie; }));
          document.dispatchEvent(new CustomEvent("kp:synchro", { detail: { corps: element.corps, etat: json.etat, reponse: json } }));
          return true;
        });
      }
      if (reponse.status === 400 || reponse.status === 422) {
        return reponse.json().catch(function () { return {}; }).then(function (json) {
          ranger(boite().filter(function (e) { return e.corps.saisie !== element.corps.saisie; }));
          var rejets = [];
          try { rejets = JSON.parse(window.localStorage.getItem("kp-rejets")) || []; } catch (e) { rejets = []; }
          rejets.push({ corps: element.corps, message: json.erreur || "refusée", le: new Date().toISOString() });
          try { window.localStorage.setItem("kp-rejets", JSON.stringify(rejets.slice(-10))); } catch (e) { /* plein */ }
          document.dispatchEvent(new CustomEvent("kp:synchro", { detail: { corps: element.corps, etat: "erreur", message: json.erreur || "refusée" } }));
          return true;
        });
      }
      return false; // session expirée ou serveur indisponible : on garde et on réessaiera
    }).catch(function () { return false; }).then(function (continuer) {
      envoiEnCours = false;
      if (continuer) envoyerBoite();
    });
  }
  window.KazernBoite = {
    ajouter: function (element) {
      var liste = boite().filter(function (e) { return e.corps.saisie !== element.corps.saisie; });
      liste.push(element);
      ranger(liste);
    },
    envoyer: envoyerBoite
  };
  window.addEventListener("online", envoyerBoite);
  window.setInterval(envoyerBoite, 60000);
  majBoite();
  envoyerBoite();

  /* Préchargement des fiches du jour : elles restent ouvrables sans réseau. */
  var precharger = document.querySelector("[data-precharger]");
  if (precharger && navigator.onLine && "serviceWorker" in navigator) {
    navigator.serviceWorker.ready.then(function () {
      precharger.dataset.precharger.split(" ").filter(Boolean).forEach(function (url) {
        fetch(url, { credentials: "same-origin", headers: { "X-Kazern-Prechargement": "1" } }).catch(function () {});
      });
    });
  }

  /* Photo d'identité : recadrage carré et compression sur l'appareil avant l'envoi (le serveur
   * refait le recadrage et retire les métadonnées). Aperçu immédiat dans l'avatar. */
  document.querySelectorAll("[data-photo-agent]").forEach(function (formulaire) {
    var champ = formulaire.querySelector("[data-photo-fichier]");
    if (!champ || !window.DataTransfer) return;
    champ.addEventListener("change", function () {
      var fichier = champ.files && champ.files[0];
      if (!fichier || !/^image\/(jpeg|png)$/.test(fichier.type)) return;
      var image = new Image();
      var adresse = URL.createObjectURL(fichier);
      image.onload = function () {
        var cote = Math.min(image.naturalWidth, image.naturalHeight);
        var toile = document.createElement("canvas");
        toile.width = toile.height = 600;
        toile.getContext("2d").drawImage(
          image, (image.naturalWidth - cote) / 2, (image.naturalHeight - cote) * 0.4, cote, cote, 0, 0, 600, 600
        );
        URL.revokeObjectURL(adresse);
        toile.toBlob(function (blob) {
          if (!blob) return;
          var reduit = new File([blob], "photo.jpg", { type: "image/jpeg" });
          var transfert = new DataTransfer();
          transfert.items.add(reduit);
          champ.files = transfert.files;
          var apercu = formulaire.querySelector(".avatar");
          if (apercu && apercu.tagName === "IMG") apercu.src = URL.createObjectURL(blob);
          else if (apercu) {
            var img = document.createElement("img");
            img.className = apercu.className + " avatar--photo";
            img.alt = "Aperçu de la photo";
            img.src = URL.createObjectURL(blob);
            apercu.replaceWith(img);
          }
        }, "image/jpeg", 0.85);
      };
      image.src = adresse;
    });
  });

  /* PWA installable (spec 19.1). */
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js").catch(function () {});
    });
  }
})();
