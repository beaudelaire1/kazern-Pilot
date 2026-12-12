{% load static %}/* Service worker Kazern Pilot — écrit en interne (spec 21.1). Version {{ version }}.
 * Stratégie : coquille statique en cache, pages en réseau d'abord avec repli hors ligne.
 * La feuille de garde du jour (spec 4.6), « Mes gardes » et les vérifications (spec 10.3) sont mises
 * en cache à chaque consultation : elles restent lisibles sans réseau.
 *
 * Cloisonnement (T40, ADR-13) : le serveur annonce le compte de chaque page. Il n'existe qu'un cache
 * de pages à la fois, celui de ce compte ; une page d'un autre compte ou une page anonyme
 * (connexion, session expirée) efface le précédent. */
const CACHE = "kazern-{{ version }}";
const PREFIXE_PRIVE = "kazern-prive-";
const DUREE_MAX = {{ duree_heures }} * 3600 * 1000;
const PAGES_GARDE = ["/planning/jour/", "/planning/mes-gardes/"];
const PREFIXES_VERIFS = ["/verifications/saisie/", "/verifications/engin/"];
const ENTETE_COMPTE = "{{ entete_compte }}";
const ENTETE_CENTRE = "{{ entete_centre }}";
const ENTETE_RECU = "X-Kazern-Recu-Le";
/* Le nom du cache porte l'empreinte du contenu de la coquille : une CSS ou un script modifié
 * installe un nouveau service worker, qui jette l'ancienne coquille à l'activation. */
const COQUILLE = [
{% for f in coquille %}  "{% static f %}",
{% endfor %}];

self.addEventListener("install", (evenement) => {
  /* La page de secours est demandée sans cookie : elle ne doit porter l'identité de personne. */
  const secours = new Request("/hors-ligne/", { credentials: "omit", cache: "reload" });
  evenement.waitUntil(caches.open(CACHE).then((cache) => cache.addAll([...COQUILLE, secours])).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (evenement) => {
  evenement.waitUntil(
    caches.keys()
      .then((cles) => Promise.all(cles.filter((cle) => cle !== CACHE && !cle.startsWith(PREFIXE_PRIVE)).map((cle) => caches.delete(cle))))
      .then(() => self.clients.claim())
  );
});

/* --- Pages privées --------------------------------------------------------------------------- */
let rangs = 0; // ordre de départ des requêtes
let rangPurge = 0; // une réponse à une requête partie avant la dernière purge n'est plus gardée
let compteCourant = null;
let file = Promise.resolve();
function enSerie(travail) {
  const resultat = file.then(travail);
  file = resultat.catch(() => {});
  return resultat;
}
async function purger(sauf) {
  const cles = (await caches.keys()).filter((cle) => cle.startsWith(PREFIXE_PRIVE) && cle !== sauf);
  await Promise.all(cles.map((cle) => caches.delete(cle)));
}
function perimee(reponse) {
  return !(Date.now() - Number(reponse.headers.get(ENTETE_RECU)) < DUREE_MAX);
}
async function recevoir(url, reponse, rang, aGarder) {
  const compte = reponse.headers.get(ENTETE_COMPTE);
  if (!compte || rang < rangPurge) return;
  if (compte !== compteCourant) {
    compteCourant = compte;
    rangPurge = rang;
  }
  const anonyme = compte === "anonyme";
  const nom = PREFIXE_PRIVE + compte;
  await purger(anonyme ? null : nom);
  if (!aGarder || anonyme || !reponse.ok || reponse.redirected) return;
  const entetes = new Headers(reponse.headers);
  entetes.set(ENTETE_RECU, String(Date.now()));
  const cache = await caches.open(nom);
  await cache.put(url, new Response(await reponse.blob(), { status: reponse.status, headers: entetes }));
  for (const cle of await cache.keys()) {
    const ancienne = await cache.match(cle);
    if (ancienne && perimee(ancienne)) await cache.delete(cle);
  }
}
/* Même page, mêmes paramètres ; si seul le centre diffère, il doit être celui de la page gardée. */
function sansCentre(url) {
  const u = new URL(url);
  u.searchParams.delete("cis");
  u.searchParams.sort();
  return u.pathname + u.search;
}
async function relire(url) {
  const noms = (await caches.keys()).filter((cle) => cle.startsWith(PREFIXE_PRIVE));
  if (noms.length !== 1) return null;
  const cache = await caches.open(noms[0]);
  const exacte = await cache.match(url);
  if (exacte && !perimee(exacte)) return exacte;
  const centre = new URL(url).searchParams.get("cis");
  const candidates = [];
  for (const cle of await cache.keys()) {
    if (sansCentre(cle.url) !== sansCentre(url)) continue;
    const reponse = await cache.match(cle);
    if (reponse && !perimee(reponse)) candidates.push(reponse);
  }
  if (centre) return candidates.find((r) => r.headers.get(ENTETE_CENTRE) === centre) || null;
  return new Set(candidates.map((r) => r.headers.get(ENTETE_CENTRE))).size === 1 ? candidates[0] : null;
}
async function pageDeSecours() {
  return (await (await caches.open(CACHE)).match("/hors-ligne/")) || Response.error();
}

self.addEventListener("message", (evenement) => {
  if (!evenement.data || evenement.data.type !== "kp:purger-pages") return;
  rangPurge = ++rangs;
  compteCourant = null;
  evenement.waitUntil(
    enSerie(() => purger(null)).then(() => { if (evenement.ports[0]) evenement.ports[0].postMessage("ok"); })
  );
});

self.addEventListener("fetch", (evenement) => {
  const requete = evenement.request;
  const url = new URL(requete.url);
  if (requete.method !== "GET" || url.origin !== self.location.origin) return;

  const verif = url.pathname === "/verifications/" || PREFIXES_VERIFS.some((p) => url.pathname.startsWith(p));
  const privee = verif || (requete.mode === "navigate" && PAGES_GARDE.includes(url.pathname));
  if (privee || requete.mode === "navigate") {
    const rang = ++rangs;
    const reseau = fetch(requete);
    evenement.waitUntil(
      reseau.then((reponse) => {
        const copie = reponse.clone();
        return enSerie(() => recevoir(requete.url, copie, rang, privee));
      }).catch(() => {})
    );
    evenement.respondWith(
      reseau.catch(async () => (privee && (await enSerie(() => relire(requete.url)))) || pageDeSecours())
    );
    return;
  }
  if (url.pathname.startsWith("/static/")) {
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
