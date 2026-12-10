{% load static %}/* Service worker Kazern Pilot — écrit en interne (spec 21.1). Version {{ version }}.
 * Stratégie : coquille statique en cache, pages en réseau d'abord avec repli hors ligne.
 * La feuille de garde du jour (spec 4.6) et « Mes gardes » sont mises en cache à chaque
 * consultation : elles restent lisibles et imprimables sans réseau. */
const CACHE = "kazern-{{ version }}";
const CACHE_GARDE = "kazern-garde";
const PAGES_GARDE = ["/planning/jour/", "/planning/mes-gardes/"];
/* Vérifications (spec 10.3) : la liste, les fiches et l'accès par engin restent ouvrables hors ligne. */
const CACHE_VERIFS = "kazern-verifs";
const PREFIXES_VERIFS = ["/verifications/saisie/", "/verifications/engin/"];
/* Le nom du cache porte l'empreinte du contenu de la coquille : une CSS ou un script modifié
 * installe un nouveau service worker, qui jette l'ancienne coquille à l'activation. */
const COQUILLE = [
{% for f in coquille %}  "{% static f %}",
{% endfor %}  "/hors-ligne/",
];

self.addEventListener("install", (evenement) => {
  evenement.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(COQUILLE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (evenement) => {
  evenement.waitUntil(
    caches.keys()
      .then((cles) => Promise.all(cles.filter((cle) => cle !== CACHE && cle !== CACHE_GARDE && cle !== CACHE_VERIFS).map((cle) => caches.delete(cle))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (evenement) => {
  const requete = evenement.request;
  if (requete.method !== "GET" || new URL(requete.url).origin !== self.location.origin) return;

  const chemin = new URL(requete.url).pathname;
  const verif = chemin === "/verifications/" || PREFIXES_VERIFS.some((p) => chemin.startsWith(p));
  if (verif) {
    evenement.respondWith(
      fetch(requete)
        .then((reponse) => {
          if (reponse.ok && reponse.type === "basic" && !reponse.redirected) {
            const copie = reponse.clone();
            caches.open(CACHE_VERIFS).then((cache) => cache.put(new Request(requete.url), copie));
          }
          return reponse;
        })
        .catch(() =>
          caches.open(CACHE_VERIFS).then((cache) =>
            cache.match(requete.url).then((r) => r || cache.match(requete.url, { ignoreSearch: true })).then((r) => r || caches.match("/hors-ligne/"))
          )
        )
    );
    return;
  }
  if (requete.mode === "navigate" && PAGES_GARDE.includes(chemin)) {
    evenement.respondWith(
      fetch(requete)
        .then((reponse) => {
          if (reponse.ok) {
            const copie = reponse.clone();
            caches.open(CACHE_GARDE).then((cache) => cache.put(requete, copie));
          }
          return reponse;
        })
        .catch(() =>
          caches.open(CACHE_GARDE).then((cache) =>
            cache.match(requete).then((r) => r || cache.match(requete, { ignoreSearch: true })).then((r) => r || caches.match("/hors-ligne/"))
          )
        )
    );
    return;
  }
  if (requete.mode === "navigate") {
    evenement.respondWith(fetch(requete).catch(() => caches.match("/hors-ligne/")));
    return;
  }
  if (requete.url.includes("/static/")) {
    evenement.respondWith(caches.open(CACHE).then((cache) => cache.match(requete)).then((reponse) => reponse || fetch(requete)));
  }
});

/* Notifications push (spec 14.1) : affichage, puis ouverture de l'écran concerné au toucher. */
self.addEventListener("push", (evenement) => {
  let donnees = {};
  try { donnees = evenement.data ? evenement.data.json() : {}; } catch (e) { donnees = { titre: "Kazern Pilot" }; }
  evenement.waitUntil(
    self.registration.showNotification(donnees.titre || "Kazern Pilot", {
      body: donnees.message || "",
      icon: "{% static 'img/icone.svg' %}",
      badge: "{% static 'img/icone.svg' %}",
      tag: donnees.id ? "kp-" + donnees.id : undefined,
      requireInteraction: Boolean(donnees.critique),
      data: { lien: donnees.lien || "/notifications/" },
    })
  );
});

self.addEventListener("notificationclick", (evenement) => {
  evenement.notification.close();
  const cible = new URL(evenement.notification.data.lien, self.location.origin).href;
  evenement.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((fenetres) => {
      for (const fenetre of fenetres) {
        if (fenetre.url === cible && "focus" in fenetre) return fenetre.focus();
      }
      return self.clients.openWindow(cible);
    })
  );
});
