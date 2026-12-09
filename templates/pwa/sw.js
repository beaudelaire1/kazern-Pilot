{% load static %}/* Service worker Kazern Pilot — écrit en interne (spec 21.1). Version {{ version }}.
 * Stratégie du socle : coquille statique en cache, pages en réseau d'abord avec repli
 * hors ligne. Le cache de la garde du jour et la file de synchronisation (IndexedDB)
 * arriveront avec les incréments 3 et 5. */
const CACHE = "kazern-{{ version }}";
const COQUILLE = [
  "{% static 'css/kazern.css' %}",
  "{% static 'js/kazern.js' %}",
  "{% static 'vendor/htmx.min.js' %}",
  "{% static 'fonts/inter-latin-wght-normal.woff2' %}",
  "{% static 'img/icone.svg' %}",
  "/hors-ligne/",
];

self.addEventListener("install", (evenement) => {
  evenement.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(COQUILLE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (evenement) => {
  evenement.waitUntil(
    caches.keys()
      .then((cles) => Promise.all(cles.filter((cle) => cle !== CACHE).map((cle) => caches.delete(cle))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (evenement) => {
  const requete = evenement.request;
  if (requete.method !== "GET" || new URL(requete.url).origin !== self.location.origin) return;

  if (requete.mode === "navigate") {
    evenement.respondWith(fetch(requete).catch(() => caches.match("/hors-ligne/")));
    return;
  }
  if (requete.url.includes("/static/")) {
    evenement.respondWith(caches.match(requete).then((reponse) => reponse || fetch(requete)));
  }
});
