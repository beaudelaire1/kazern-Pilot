/* Kazern Pilot — JavaScript natif minimal (spec 21.1 : aucun framework). */
(function () {
  "use strict";

  var racine = document.documentElement;

  /* Thème : le serveur mémorise le choix (cookie), on l'applique sans recharger. */
  document.body.addEventListener("kp:theme", function (evenement) {
    var theme = evenement.detail && evenement.detail.value;
    if (theme) racine.dataset.theme = theme;
  });

  /* Navigation latérale : superposée sur mobile, colonne repliable sur grand écran (choix mémorisé). */
  var bouton = document.querySelector("[data-bascule-navigation]");
  var navigation = document.querySelector("[data-navigation]");
  var coque = document.querySelector(".coque");
  var grandEcran = window.matchMedia("(min-width: 64rem)");
  var CLE_REPLI = "kp_navigation_repliee";

  function lireRepli() {
    try { return window.localStorage.getItem(CLE_REPLI) === "1"; } catch (e) { return false; }
  }
  function ecrireRepli(valeur) {
    try { window.localStorage.setItem(CLE_REPLI, valeur ? "1" : "0"); } catch (e) { /* stockage indisponible */ }
  }
  function navigationVisible() {
    return grandEcran.matches ? !coque.classList.contains("est-repliee") : navigation.classList.contains("est-ouverte");
  }
  function synchroniser() {
    var visible = navigationVisible();
    bouton.setAttribute("aria-expanded", String(visible));
    var libelle = visible ? "Masquer la navigation" : "Afficher la navigation";
    bouton.setAttribute("aria-label", libelle);
    bouton.setAttribute("title", libelle);
  }
  function fermerMobile(rendreFocus) {
    if (!navigation.classList.contains("est-ouverte")) return;
    navigation.classList.remove("est-ouverte");
    synchroniser();
    if (rendreFocus) bouton.focus();
  }

  if (bouton && navigation && coque) {
    coque.classList.toggle("est-repliee", lireRepli());
    synchroniser();
    bouton.addEventListener("click", function () {
      if (grandEcran.matches) {
        var repliee = coque.classList.toggle("est-repliee");
        ecrireRepli(repliee);
      } else {
        var ouverte = navigation.classList.toggle("est-ouverte");
        if (ouverte) {
          var premier = navigation.querySelector("a, button");
          if (premier) premier.focus();
        }
      }
      synchroniser();
    });
    document.addEventListener("keydown", function (evenement) {
      if (evenement.key === "Escape") fermerMobile(true);
    });
    /* Un clic hors du volet, ou sur un de ses liens, le referme (mobile). */
    document.addEventListener("click", function (evenement) {
      if (grandEcran.matches || !navigation.classList.contains("est-ouverte")) return;
      if (bouton.contains(evenement.target)) return;
      if (!navigation.contains(evenement.target) || evenement.target.closest("a")) fermerMobile(false);
    });
    var changement = function () {
      navigation.classList.remove("est-ouverte");
      synchroniser();
    };
    if (grandEcran.addEventListener) grandEcran.addEventListener("change", changement);
  }

  /* Infobulles : le toucher ouvre et ferme, Échap ferme, un clic ailleurs ferme. */
  function fermerInfobulles(sauf) {
    document.querySelectorAll("[data-infobulle].est-ouverte").forEach(function (bulle) {
      if (bulle === sauf) return;
      bulle.classList.remove("est-ouverte");
      var b = bulle.querySelector("[data-infobulle-bouton]");
      if (b) b.setAttribute("aria-expanded", "false");
    });
  }
  document.addEventListener("click", function (evenement) {
    var bouton = evenement.target.closest ? evenement.target.closest("[data-infobulle-bouton]") : null;
    if (!bouton) { fermerInfobulles(null); return; }
    evenement.preventDefault();
    var bulle = bouton.closest("[data-infobulle]");
    fermerInfobulles(bulle);
    bulle.classList.remove("est-fermee");
    var ouverte = bulle.classList.toggle("est-ouverte");
    bouton.setAttribute("aria-expanded", String(ouverte));
  });
  document.addEventListener("keydown", function (evenement) {
    if (evenement.key !== "Escape") return;
    fermerInfobulles(null);
    var active = document.activeElement && document.activeElement.closest ? document.activeElement.closest("[data-infobulle]") : null;
    document.querySelectorAll("[data-infobulle]:hover").forEach(function (b) { b.classList.add("est-fermee"); });
    if (active) active.classList.add("est-fermee");
  });
  /* Une bulle fermée par Échap se rouvre au prochain survol ou focus. */
  ["mouseleave", "focusout"].forEach(function (type) {
    document.addEventListener(type, function (evenement) {
      var bulle = evenement.target.closest ? evenement.target.closest("[data-infobulle]") : null;
      if (bulle) bulle.classList.remove("est-fermee");
    }, true);
  });

  /* Une bulle affichée reste dans l'écran : décalée si elle déborde à gauche ou à droite. */
  function recadrerInfobulle(bulle) {
    var texte = bulle.querySelector(".infobulle-texte");
    if (!texte) return;
    texte.style.transform = "";
    window.requestAnimationFrame(function () {
      var r = texte.getBoundingClientRect();
      if (!r.width) return;
      var marge = 8, decalage = 0;
      var largeur = document.documentElement.clientWidth;
      if (r.right > largeur - marge) decalage = largeur - marge - r.right;
      if (r.left + decalage < marge) decalage = marge - r.left;
      if (decalage) texte.style.transform = "translateX(calc(-50% + " + Math.round(decalage) + "px))";
    });
  }
  ["mouseover", "focusin", "click"].forEach(function (type) {
    document.addEventListener(type, function (evenement) {
      var bulle = evenement.target.closest ? evenement.target.closest("[data-infobulle]") : null;
      if (bulle) recadrerInfobulle(bulle);
    }, true);
  });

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

  /* Liste des candidats d'un poste : filtre par nom (les groupes restent dépliés, motifs visibles). */
  document.addEventListener("input", function (evenement) {
    var champ = evenement.target;
    if (!champ.matches || !champ.matches("[data-filtre-candidats]")) return;
    var panneau = champ.closest(".panneau-candidats") || document;
    var texte = champ.value.trim().toLowerCase();
    var visibles = 0;
    panneau.querySelectorAll("[data-groupe-candidats]").forEach(function (groupe) {
      var dans = 0;
      groupe.querySelectorAll("li[data-nom]").forEach(function (ligne) {
        var ok = !texte || ligne.getAttribute("data-nom").indexOf(texte) !== -1;
        ligne.hidden = !ok;
        if (ok) dans += 1;
      });
      groupe.hidden = dans === 0;
      if (dans) groupe.open = true;
      visibles += dans;
    });
    var vide = panneau.querySelector("[data-filtre-vide]");
    if (vide) vide.hidden = visibles !== 0;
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

  /* Action irréversible : le bouton (ou lien) porte data-confirmer="Question ?" ; une modale maison
   * demande confirmation, puis l'envoi d'origine reprend (POST conservé). Options :
   * data-confirmer-titre, data-confirmer-action (libellé du bouton), data-confirmer-ton="info". */
  var modale = document.querySelector("[data-modale-confirmation]");
  var confirme = null;
  function ouvrirConfirmation(declencheur, suite) {
    if (!modale || typeof modale.showModal !== "function") {
      if (window.confirm(declencheur.getAttribute("data-confirmer"))) suite();
      return;
    }
    modale.querySelector("[data-modale-titre]").textContent = declencheur.getAttribute("data-confirmer-titre") || "Confirmer";
    modale.querySelector("[data-modale-texte]").textContent = declencheur.getAttribute("data-confirmer");
    var bouton = modale.querySelector("[data-modale-confirmer]");
    bouton.textContent = declencheur.getAttribute("data-confirmer-action") || "Confirmer";
    var info = declencheur.getAttribute("data-confirmer-ton") === "info";
    modale.querySelector("[data-modale-icone]").classList.toggle("modale-icone--info", info);
    modale.returnValue = "";
    modale.onclose = function () { if (modale.returnValue === "confirmer") suite(); };
    modale.showModal();
    bouton.focus();
  }
  document.addEventListener("click", function (evenement) {
    var declencheur = evenement.target.closest ? evenement.target.closest("[data-confirmer]") : null;
    if (!declencheur || declencheur === confirme) { confirme = null; return; }
    evenement.preventDefault();
    ouvrirConfirmation(declencheur, function () {
      if (declencheur.form && declencheur.type === "submit") { declencheur.form.requestSubmit(declencheur); return; }
      confirme = declencheur;
      declencheur.click();
    });
  });
  /* Un clic sur le voile ferme la modale sans confirmer. */
  if (modale) modale.addEventListener("click", function (e) { if (e.target === modale) modale.close("annuler"); });

  /* Tableau de données : <table data-tableau data-par-page="20"> ; th[data-tri] (data-tri="nombre"
   * pour un tri numérique, data-valeur sur la cellule pour une clé de tri) ; un champ
   * [data-tableau-filtre="id-du-tableau"] filtre les lignes ; [data-tableau-vide] s'affiche à zéro ligne. */
  document.querySelectorAll("table[data-tableau]").forEach(function (table) {
    var corps = table.tBodies[0];
    if (!corps) return;
    var lignes = Array.prototype.slice.call(corps.rows);
    var parPage = parseInt(table.getAttribute("data-par-page") || "0", 10);
    var page = 1;
    var filtre = document.querySelector('[data-tableau-filtre="' + table.id + '"]');
    var vide = document.querySelector('[data-tableau-vide="' + table.id + '"]');
    var pied = document.createElement("div");
    pied.className = "tableau-pied";
    table.closest(".table-defilante, .tableau-donnees, .carte").appendChild(pied);
    function visibles() {
      var q = filtre ? filtre.value.trim().toLowerCase() : "";
      return lignes.filter(function (l) { return !q || l.textContent.toLowerCase().indexOf(q) !== -1; });
    }
    function rendre() {
      var retenues = visibles();
      var pages = parPage ? Math.max(1, Math.ceil(retenues.length / parPage)) : 1;
      page = Math.min(page, pages);
      lignes.forEach(function (l) { l.hidden = true; });
      retenues.forEach(function (l, i) {
        l.hidden = parPage ? (i < (page - 1) * parPage || i >= page * parPage) : false;
        corps.appendChild(l);
      });
      if (vide) vide.hidden = retenues.length !== 0;
      pied.textContent = "";
      var compte = document.createElement("span");
      compte.textContent = retenues.length + " ligne" + (retenues.length > 1 ? "s" : "") + (retenues.length !== lignes.length ? " sur " + lignes.length : "");
      pied.appendChild(compte);
      if (pages > 1) {
        var nav = document.createElement("nav");
        nav.className = "pagination";
        nav.setAttribute("aria-label", "Pagination");
        function bouton(libelle, cible, courant, inactif) {
          var b = document.createElement("button");
          b.type = "button";
          b.textContent = libelle;
          if (courant) b.setAttribute("aria-current", "page");
          b.disabled = inactif;
          b.addEventListener("click", function () { page = cible; rendre(); });
          nav.appendChild(b);
        }
        bouton("‹", page - 1, false, page === 1);
        for (var p = 1; p <= pages; p++) bouton(String(p), p, p === page, false);
        bouton("›", page + 1, false, page === pages);
        pied.appendChild(nav);
      }
    }
    table.querySelectorAll("th[data-tri]").forEach(function (th) {
      var libelle = th.textContent.trim();
      th.textContent = "";
      var b = document.createElement("button");
      b.type = "button";
      b.textContent = libelle;
      th.appendChild(b);
      th.setAttribute("aria-sort", "none");
      b.addEventListener("click", function () {
        var index = Array.prototype.indexOf.call(th.parentNode.children, th);
        var sens = th.getAttribute("aria-sort") === "ascending" ? -1 : 1;
        var numerique = th.getAttribute("data-tri") === "nombre";
        table.querySelectorAll("th[data-tri]").forEach(function (t) { t.setAttribute("aria-sort", "none"); });
        th.setAttribute("aria-sort", sens === 1 ? "ascending" : "descending");
        lignes.sort(function (a, c) {
          var x = a.cells[index], y = c.cells[index];
          x = x ? (x.getAttribute("data-valeur") || x.textContent.trim()) : "";
          y = y ? (y.getAttribute("data-valeur") || y.textContent.trim()) : "";
          if (numerique) return sens * ((parseFloat(x.replace(",", ".")) || 0) - (parseFloat(y.replace(",", ".")) || 0));
          return sens * x.localeCompare(y, "fr", { numeric: true, sensitivity: "base" });
        });
        page = 1;
        rendre();
      });
    });
    if (filtre) filtre.addEventListener("input", function () { page = 1; rendre(); });
    rendre();
  });

  /* PWA installable (spec 19.1). */
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js").catch(function () {});
    });
  }
})();
