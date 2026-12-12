# plan.md — Kazern Pilot (CIS Matoury)

> Mémoire opérationnelle et source de vérité du projet. Mise à jour à chaque partie.
> Rien n'y est effacé : une tâche passe à **terminée**, **validée**, **rejetée** ou **à reprendre**.
> Chaque chiffre est mesuré, et la commande qui le produit est indiquée. Aucun résultat inventé.

Dernière mise à jour : 2026-12-10, POJ par type d'engin (H3 validée).

---

## 1. État actuel

Application Django 5.2 (PostgreSQL, Celery/Redis, WeasyPrint, openpyxl, Tailwind compilé, JavaScript natif).
Un seul centre est en service pour l'instant : **CIS Matoury**, sans sélecteur de centre.

| Incrément / partie | État | Commit |
|---|---|---|
| 1. Socle, comptes, rôles et périmètres, 2FA, sessions, invitations | terminé | 8dc6c4a, 659a442 |
| 2. Personnel, aptitude, compétences, moteur d'éligibilité | terminé | 0d36fb6 |
| 3. Programmation des gardes | terminé | 0150d25 |
| 4. Confirmation de présence et notifications | terminé (à reprendre : fenêtre J-5 à J-1, voir P1) | 4e390cc |
| 5. Parc engins, inventaire, vérifications hors ligne | terminé (à reprendre : P4) | fc1b2f2 |
| 6. Registre, main courante, passation, rapports d'intervention | terminé | a633779 |
| Vérifications par poste (conducteur, cellule, matériel), saisie par agents de garde qualifiés | terminé | 05a72a3, c59edf8, 329b58a |
| Tableau de bord par profil, navigation filtrée | terminé (P6 fait ; à reprendre : P8) | 7a6fc0a |
| Paramétrage des référentiels | terminé (à reprendre : P5) | ad1cd8f |
| Interface du sapeur (menu de base, compétences, obligations, graphiques par grade, photo) | terminé (à reprendre : P2, P3) | 055cfa0 |
| Import et export Excel (personnel du SDIS, comptes sapXXXXcs, mot de passe imposé) | terminé | 7de77bb |
| Documents du centre (types, numérotation, diffusion, accusés, PDF, charte) | terminé (à reprendre : P7) | 6993eee |
| Ressources humaines (visites, formations, habillement, dossier numérique, rapports, tableau de bord) | terminé | 299bc67 |
| 2FA : lien direct vers l'application sur téléphone | terminé | dd547fb |
| 7. Prévisions POJ et écran de remise (kiosque) | fait (P9.1) | `planning/tests/test_previsions.py` |
| 8. Formation (catalogue, calendrier annuel) et consignes | formation faite (P9.2), consignes à faire | `rh/tests/test_calendrier_formations.py` |
| 9. Activité SPV et rapports d'activité | à faire (P9) | — |
| 10. Industrialisation multi-centres, puis déploiement Coolify | à faire, en dernier | — |

En attente côté utilisateur : réinitialisation finale de la démo, réactivation de la 2FA pour chef, rh, aptitude et admin.

## 2. Objectifs

1. Libérer le chef de centre et son adjoint pour l'opérationnel : le pilotage pour eux, l'administratif pour les RH.
2. Chaque profil a une interface qui lui est propre, calculée à partir de ses rôles, compétences et grade.
3. Rien de bricolé : écrans de gestion complets (CRUD), contrôle des rôles et du périmètre, journal d'audit, tests.
4. Qualité : chaque domaine noté au moins 90 sur 100, avec 95 pour cible.

## 3. Mesures de l'audit (2026-12-09)

| Mesure | Commande | Résultat |
|---|---|---|
| Lint | `ruff check .` puis `ruff format --check .` | All checks passed ; 200 fichiers formatés |
| Migrations | `manage.py makemigrations --check --dry-run` | No changes detected |
| Déploiement | `manage.py check --deploy` avec des variables de prod simulées (DEBUG=0, clés aléatoires) | 0 problème (1 silencieux : security.W021, HSTS preload, choix assumé) |
| Démarrage sans secret | `manage.py check` en prod sans DATABASE_URL | refus explicite : « Variable d'environnement obligatoire manquante » |
| Dépendances Python | `pip-audit -r requirements/base.txt` | No known vulnerabilities found |
| Dépendances JS | `npm audit` | found 0 vulnerabilities |
| Tests | `pytest --cov=kazern` | voir § 3.1 |
| Requêtes SQL par page | script `CaptureQueriesContext` sur les pages principales, base de démo (40 agents) | voir § 3.2 |

### 3.1 Couverture des tests

Commande : `pytest -o addopts="" -q --cov=kazern --cov-report=term` (pytest-cov 7.1.0, installé pour l'audit).

- Avant les corrections : 292 tests verts, couverture totale **90 %** (12 932 instructions, 1 251 non couvertes).
- Après les corrections : 292 tests verts, couverture totale **91 %** (1 205 non couvertes).
- Par application, après : comptes 95 %, compétences 89 %, matériel 88 %, vérifications 87 %, registre 87 %, RH 86 %, documents 86 %, personnel 86 %, planning 84 %.
- Points faibles : les tâches Celery (`*/tasks.py`, 0 %, de simples lanceurs) et `planning/forms.py` (65 %). Ils sont inscrits au backlog (B6).

### 3.2 Requêtes par page (N+1)

Mesures sur la base de démo (Matoury, 40 agents), avant et après correction.

| Page | Avant | Après | Cause et correction |
|---|---|---|---|
| `/rh/` (tableau de bord RH) | 227 | 49 | `evaluer_lot` relancé pour chaque poste, `obligations()` par agent (aptitude, engagement). Correction : contextes et règles chargés une seule fois, `espace.obligations_competences()` sans requête |
| `/rh/formations/` | 220 | 40 | même cause |
| `/personnel/mes-competences/` | 133 | 33 | `postes_tenables` relançait `evaluer_lot` par poste. Correction : un seul contexte |
| `/planning/` | 42 (20 sur les paramètres) | 32 | `valeur_parametre` faisait 2 requêtes par appel ; ramené à 1 |
| `/verifications/` | 80 (13 sur les affectations) | à reprendre | page retirée du menu en P1 ; le choix d'engin sera refait avec un chargement groupé |
| Autres pages principales (accueil, parc, personnel, compétences, confirmations, registre, paramétrage, visites, habillement, dossiers, documents) | 6 à 51 | — | pas de répétition au-delà de 5 |

### 3.3 Diagnostic « le système est lent » (2026-12-09, 20 h 30 UTC)

**Poste de travail.** Mesures avec `Get-Process` et `Win32_OperatingSystem` :
- mémoire engagée : 27,3 Go sur une limite de 28,5 Go ;
- RAM libre : 745 Mo sur 8 Go ;
- compression mémoire : 1,5 Go.

C'est la cause principale : Windows pagine sur le disque.

| Programme | Mémoire engagée |
|---|---|
| Fenêtre de l'application Claude | 9,2 Go (un seul processus) |
| VS Code (15 processus) | 2,8 Go |
| WSL et Docker | 2,3 Go |
| Chrome (23 processus) | 1,9 Go |
| ChatGPT | 0,9 Go |

Côté application, les deux `runserver` (avec leur rechargeur) ne pèsent que 150 Mo. Conteneurs : PostgreSQL 94 Mo, Redis 6 Mo, CPU proche de 0 %.

**Base de données.** `select 1` met 1,2 ms (médiane sur 20 essais) : la latence de PostgreSQL dans Docker n'est pas en cause.

**Serveur**, mesuré avec le client de test sur la base de démo, connecté. Le temps retenu est le meilleur de 2 essais, pris sur un poste saturé, donc bruité.

| Page | Avant | Après |
|---|---|---|
| `/verifications/` (chef, garde, matériel) | 80 req., 307 à 489 ms | 30 req., 179 à 217 ms |
| `/planning/` (tous) | 32 req., jusqu'à 323 ms | 24 req., 116 à 174 ms |
| `/rh/` (rh) | 52 req., 401 ms | 48 req., 235 ms |
| `/rh/formations/` | 44 req., 332 ms | 40 req., 206 ms |
| Accueil agent | 26 req., 500 ms | 26 req., 153 ms |

Les 37 pages mesurées répondent toutes sous 300 ms après correction, sauf `/rh/` côté chef (398 ms dans une mesure bruitée).

**Causes corrigées.**
- `verifications.services.planifier` tournait à chaque ouverture de « Mes vérifications » avec :
  - une requête par planification, par version et par engin ;
  - un `get_or_create` qui évaluait ses `defaults`, c'est-à-dire l'agent assigné et la dotation, même pour une fiche existante.

  Désormais tout est chargé en lot et les fiches existantes sont lues en une requête.
- `reassigner` faisait une requête par fiche. Il est remplacé par `reassigner_lot`, qui en fait une.
- `Agent.__str__` lisait le grade, une requête par fiche affichée. Il est désormais chargé avec `select_related("assignee_a__grade")`.
- Les règles de planification faisaient 10 requêtes. Elles n'en font plus qu'une, avec `valeurs_parametres`.
- RH : les règles de compétences étaient chargées 2 fois, et les types d'engins passent en sous-requête.

**Vérifié et écarté (mesuré, pas en cause).**
- Celery est en mode immédiat, mais aucune tâche n'est appelée pendant l'affichage des pages mesurées.
- Pas de barre de debug installée.
- Le rendu SVG n'est pas encore en place (P2).

**Garde-fou.** `core/tests/test_budget_requetes.py` borne le nombre de requêtes de 15 pages courantes sur la démo complète.

**Reste à faire.** La cible de 15 requêtes par page n'est pas atteinte partout. Ce qui reste correspond à des requêtes distinctes, une par bloc : session, droits, notifications, widgets. Ce ne sont pas des N+1. L'accueil du chef (51 requêtes) sera reconstruit en P6.

## 4. Notes qualité par domaine (sur 100)

Barème : cible 95, minimum 90. Note justifiée par les mesures du § 3.

| Domaine | Avant | Après | Justification (mesures) | Forces | Faiblesses et corrections |
|---|---|---|---|---|---|
| Sécurité | 92 | 93 | `check --deploy` sans erreur, pip-audit et npm audit à 0, CSP stricte sans `unsafe-inline`, 2FA par rôle, verrouillage après échecs de connexion, journal d'audit immuable, chiffrement des pièces et des secrets TOTP | Moindre privilège par vue, refus journalisés | 2FA désactivée sur les comptes de démo (R2) ; pas encore de test d'intrusion (incrément 10) |
| Performance | 82 | 93 (après P6) | N+1 mesurés puis corrigés : 227 → 49 (RH), 220 → 40, 133 → 33, 42 → 32 | Calculs d'éligibilité en lot | Accueil du chef 70 → 49 (P6) ; reste des requêtes distinctes par bloc, sans N+1 |
| Maintenabilité | 90 | 91 | Applications découpées par domaine, services, sélecteurs et vues séparés, réutilisation (moteur d'éligibilité, exports, documents) | Code en français cohérent avec le métier | Surbrillance du menu déclarative (`couvre`, préfixe d'URL) depuis P1 |
| UX/UI | 76 | 86 (après P1) | P1 : menu opérant (mobile et bureau), surbrillance dans les sous-pages, une icône par module, infobulles, personnel en cartes, fiche imprimable et en PDF, demandes de confirmation | Charte soignée, thèmes clair et sombre, états vides | **Encore sous 90** : graphiques peu lisibles (P2), accueil du chef de centre (P6), profil aptitude (P8) |
| Infra et déploiement | 84 | 84 | Dockerfile avec HEALTHCHECK, sonde `/sante/`, secrets obligatoires en prod, logs sur la sortie standard | Démarrage refusé sans secret | Coolify, sauvegardes et procédure de retour arrière à écrire (incrément 10, D5). Sous 90, assumé jusqu'à l'incrément 10 |
| SEO | 70 | 95 | Sans objet (application authentifiée). Il manquait le `noindex` : ajouté en en-tête `X-Robots-Tag` et en balise meta, avec un test | Aucune page indexable | — |
| Qualité du code | 92 | 92 | ruff (règles E, F, W, I, B, UP, DJ, S) sans erreur, format vérifié, aucune migration manquante | Règles de sécurité (S) actives | — |
| Documentation | 80 | 90 | README, spec.md, et désormais plan.md avec ses registres | Décisions et risques tracés | Guide d'exploitation à rédiger avec l'incrément 10 |
| Tests | 91 | 92 | 292 tests verts, couverture 91 % | Tests de droits, de non-divulgation et d'audit | Tâches Celery non couvertes (B6) |

Domaines sous 90 après cette passe : **UX/UI** (P1 et P2, en cours) et **Infra et déploiement** (incrément 10, en dernier par décision D5).

## 5. SPEC — critères d'acceptation testables (backlog P1 à P9)

Ordre de travail fixé par l'utilisateur le 2026-12-09 à 19:15 UTC. Chaque partie se termine par : démo à jour, tests, ruff, `npm run css`, contrôle à l'écran avec les comptes concernés, plan.md mis à jour, commit et push sur main, compte rendu.

### P1 — Interface générale
- [x] P1.1 **terminée** — Le bouton menu ouvre et ferme le volet : en superposition sur mobile, en repli de colonne sur grand écran. `aria-expanded` suit l'état, Échap ferme, le focus va dans le volet à l'ouverture et revient au bouton à la fermeture, un clic hors du volet le ferme. Le choix « replié » est mémorisé sur grand écran.
- [x] P1.2 **terminée** — L'entrée active du volet reste surlignée dans toutes ses sous-pages : correspondance exacte, puis préfixe d'URL le plus long, puis espace de noms. Test : `/personnel/<uid>/` surligne « Personnel » ; une page de vérification surligne « Engins et matériel ».
- [x] P1.3 **terminée** — « Vérifications » n'est plus dans le volet. « Engins et matériel » offre un bouton « Faire une vérification ». Il ne liste que les engins dont l'agent est qualifié pour une partie de la fiche, et seulement quand il est de garde. Sinon, le bouton est absent et un message dit pourquoi.
- [x] P1.4 **terminée** — Chaque module a une icône propre : stéthoscope pour la visite médicale, tenue, document, POJ, formation, statistiques, dossier, habillement, paramétrage. Aucune icône n'est utilisée par deux entrées du volet.
- [x] P1.5 **terminée** — Les textes d'aide ne sont plus affichés en permanence sous les champs (précision de l'utilisateur, 19:28 UTC : les garder, mais au survol). Une infobulle réutilisable les remplace :
  - une icône « ? » à côté du libellé ;
  - elle s'ouvre au survol, au focus clavier et au toucher, et se ferme avec Échap ;
  - le texte est relié au champ par `aria-describedby` ;
  - CSS et JS natifs, sans style en ligne, lisible en thème sombre.
  Le partial `champ.html` reste le point unique. La même infobulle sert aux boutons et icônes dont l'action n'est pas évidente. Un test vérifie le rendu de l'infobulle et l'`aria-describedby`.
- [x] P1.6 **terminée** — Le personnel s'affiche en cartes : photo ou initiales, nom et prénom, grade, bouton « Voir la fiche ». La recherche et les filtres sont conservés, et la grille s'adapte du mobile au grand écran.
- [x] P1.7 **terminée** — La fiche d'un sapeur s'imprime : feuille de style d'impression propre, et version PDF téléchargeable (WeasyPrint, charte du CIS). Les fonctions interdites n'y figurent que pour les profils autorisés.
- [x] P1.8 **terminée** — Les confirmations se demandent de J-5 à J-1 avant la garde. Le paramètre par défaut est 5 jours, avec une relance à J-1. La règle et la tâche planifiée sont mises à jour et testées aux bornes J-6, J-5, J-1 et J.
- [x] P1.9 **terminée** — Chef de garde : sur une ligne « pas encore demandée », un bouton « Demander la confirmation ». Un bouton groupé demande toutes les confirmations d'une garde. L'action est journalisée et refusée hors périmètre.

Preuves P1 :
- Tests ajoutés :
  - `core/tests/test_navigation.py` : surbrillance par préfixe, icônes uniques, bouton menu accessible ;
  - `core/tests/test_infobulle.py` : infobulle et `aria-describedby` ;
  - `verifications/tests/test_droit_saisie.py` : choix d'engin selon la qualification et la garde ;
  - `personnel/tests/test_personnel.py` : cartes, PDF, droits ;
  - `planning/tests/test_confirmations.py` : bornes J-5 et J-1, demande unitaire, groupée et refusée.
- Contrôle dans Chrome sans interface, compte garde :
  - 40 cartes ;
  - sur grand écran, le menu replie puis déplie la colonne, `aria-expanded` suit ;
  - sur mobile, le menu ouvre, le focus va dans le volet, Échap ferme et rend le focus ;
  - « Personnel » reste surligné sur une fiche, « Engins et matériel » sur la vérification ;
  - 19 boutons « Demander la confirmation » et 2 boutons groupés ;
  - 0 erreur dans la console.
- Incident pendant P1 : un remplacement de texte a recopié 2 377 fois le bloc de cartes dans `annuaire.html`, et la page mettait 65 s à s'afficher. Le contrôle à l'écran l'a détecté, et c'est corrigé. Leçon retenue : chaque page modifiée est contrôlée à l'écran, pas seulement par les tests.

### P2 — Statistiques
- [x] P2.1 **terminée** — Nouveau module « Statistiques ». Les graphiques quittent les tableaux de bord, qui gardent des indicateurs chiffrés et un lien.
- [x] P2.2 **terminée** — Les graphiques ont des axes, des valeurs et une légende. On y trouve : l'effectif par grade empilé par statut (SPP, SPV, PATS) et par aptitude, l'activité mensuelle, les interventions par nature et par tranche horaire, le taux de confirmation, le taux de vérification et les disponibilités par créneau.
- [x] P2.3 **terminée** — Les graphiques sont des SVG produits par le serveur, avec `<title>`, `<desc>` et un tableau de données équivalent. Aucun style en ligne, et ils restent lisibles en thème sombre.
- [x] P2.4 **terminée** — Un filtre de période est commun à tous les graphiques, et chaque graphique s'exporte en Excel.

Preuves P2 :
- Nouveau module `kazern/statistiques` :
  - `graphiques.py` : moteur SVG ;
  - `donnees.py` : séries ;
  - vues : écran et export Excel par graphique.
- 7 graphiques :
  - effectif par grade empilé par statut ;
  - effectif par grade empilé par aptitude (apte, inapte, sans décision valide ; aucun détail médical) ;
  - activité mensuelle par nature ;
  - interventions par tranche de 3 h et par nature ;
  - taux de confirmation (parts par état) ;
  - taux de vérification ;
  - disponibilités moyennes par jour et par créneau.
- Chaque graphique a :
  - des axes gradués, des valeurs et une légende (dès 2 séries) ;
  - `<title>`, `<desc>`, `aria-labelledby` et une infobulle par segment ;
  - un tableau « Voir les données » et un export Excel journalisé.
- Palette catégorielle (ordre fixe) validée par script (`validate_palette.js`) :
  - clair : tout passe sauf le contraste. Le contraste est en avertissement (sous 3:1 sur fond blanc pour 4 teintes), ce qui est compensé par le tableau de données et les totaux affichés ;
  - sombre : tout passe.
- Droits :
  - chef de garde, chef de centre, RH, encadrement, administrateur ;
  - les aptitudes agrégées sont masquées à l'encadrement, comme pour la synthèse par grade.
- Les graphiques quittent « Effectifs par grade », qui garde son tableau, avec un lien vers Statistiques. L'entrée du volet devient « Statistiques ».
- Mesure sur la démo :
  - 26 requêtes ;
  - 142 ms (2,1 s au premier appel, poste saturé en mémoire) ;
  - 6 graphiques dessinés, 1 vide.
- Tests : 29 verts (moteur, période, séries, droits, export).
- Contrôle visuel dans Chrome, refait à 21 h 20 une fois la mémoire libérée :
  - 7 graphiques, 0 erreur dans la console, export téléchargé ;
  - clair et sombre lisibles.
- Corrections après ce contrôle :
  - une série toute à zéro est retirée de la légende sans changer la couleur des autres (statuts JSP et service civique absents de la démo) ;
  - le créneau est nommé quand il n'y en a qu'un.

### P3 — Disponibilités et remplacements
- [x] P3.1 **terminée** — Le sapeur déclare une disponibilité de jour, de nuit ou libre (début et fin). Il fait de même pour l'astreinte.
- [x] P3.2 **terminée** — La génération du planning tient compte des plages déclarées.
- [x] P3.3 **terminée** — Une demande de remplacement ne propose que les agents disponibles sur la plage, non affectés sur un créneau qui la chevauche, et éligibles au poste. Tests de chevauchement : bornes égales, inclusion, débordement avant et après, et garde de nuit qui passe minuit.

Preuves P3 :
- Modèle : `Disponibilite` accepte un créneau type ou une plage libre (`modele` vide), en garde postée ou en astreinte (`nature`). La contrainte d'unicité ne porte que sur les créneaux types ; la contrainte `fin > début` est en base. Migration `planning/0003`, réversible et appliquée à la base de dev.
- Saisie (Planning › Disponibilités) :
  - onglets « Garde postée » et « Astreinte » ;
  - formulaire de plage : jour = relève + 12 h ; nuit = 12 h à partir du soir ; heures choisies, avec fin avant début = lendemain ;
  - retrait d'une plage ;
  - refus si la plage chevauche une plage de même nature, si la saisie est close ou si elle dépasse 48 h.
- Planning et génération (`selectors.presences`) :
  - un agent compte comme disponible si l'union de ses plages couvre toute la garde (jour + nuit bout à bout = 24 h) ;
  - l'astreinte ne vaut que pour une garde en astreinte, et la garde postée que pour une garde postée.
- Remplaçants (`confirmations.remplacants` et liste des candidats) : seuls les disponibles sur toute la garde, sans garde qui chevauche et éligibles. Les autres sont repliés à part : « éligible sans disponibilité déclarée » et « non éligible ou déjà occupé ».
- Tests (`planning/tests/test_plages.py`) :
  - chevauchement : bornes égales, identiques, inclusion, débordement avant et après, nuit qui passe minuit, nuit dans une garde 24 h ;
  - couverture par plages ;
  - natures ;
  - bornes des plages ;
  - écran ;
  - remplaçants.
- Contrôle à l'écran (compte agent) : onglets, ajout d'une plage de nuit en astreinte, message et liste, 0 erreur dans la console. La plage d'essai a été retirée ensuite.
- Statistiques : le graphique des disponibilités compte aussi les plages et l'astreinte.

### P4 — Matériel par engin
- [x] P4.1 **terminée** — Chaque engin ou type d'engin a une arborescence d'emplacements imbriqués, ordonnés, entièrement modifiable : ajout, modification, déplacement (monter, descendre, changer de parent) et archivage.
- [x] P4.2 **terminée** — Chaque emplacement porte son matériel attendu : quantité, pression minimale, niveau minimal de carburant, péremption.
- [x] P4.3 **terminée** — Une photo peut illustrer chaque emplacement et chaque matériel. Les fichiers sont privés et contrôlés (type, taille, contenu réel).
- [x] P4.4 **terminée** — La fiche de vérification est générée à partir de l'arborescence, et la saisie affiche les photos.
- [x] P4.5 **terminée** — Droits de modification : chef de centre, adjoint, formateur et référent matériel. Tout changement est journalisé.

Preuves P4 :
- Modèles (`materiel/0004`) :
  - `Compartiment` : emplacement imbriqué d'un type d'engin OU d'un engin (contrainte en base), ordonné et archivable ;
  - `MaterielAttendu` : article ou libellé, quantité, pression minimale, carburant minimal (0–100 % en base), péremption ;
  - `PhotoMateriel` : JPEG stocké en base, jamais servi comme fichier statique.
- Service `materiel/arborescence.py` :
  - ajout, renommage, monter/descendre, changement de parent avec refus des boucles et des parents d'un autre engin ;
  - archivage en cascade et restauration ;
  - matériel attendu avec contrôles de saisie ;
  - photos contrôlées par leur contenu (Pillow : JPEG, PNG ou WebP, 8 Mo au plus, bombes de décompression refusées), réduites à 1 280 px et ré-encodées sans métadonnées.
- Écran « Matériel embarqué » (lien depuis la fiche engin) : arbre accessible (`role=tree`), formulaires repliés, infobulles d'aide.
  - Un engin sans arborescence propre suit celle de son type.
  - L'écran tient en 20 requêtes au plus pour 3 emplacements et 15 matériels (test).
- Fiche générée : une étape par emplacement contenant du matériel, un point « quantité » par matériel, plus un point « pression » (critique), « carburant » et « péremption » (critique) quand c'est demandé.
  - Le résultat est un brouillon de gabarit à relire et publier.
  - Une nouvelle génération met à jour le brouillon, ou ouvre v+1 après publication.
  - La saisie terrain affiche la photo de l'emplacement et celle du matériel.
- Droits :
  - modification réservée au chef de centre (et à son adjoint, qui porte le même rôle), au formateur, au référent matériel et à l'administrateur ;
  - chef de garde et agent en lecture seule (403 sur toute action) ;
  - photo servie seulement à qui lit un engin concerné, en `Cache-Control: private` ;
  - chaque changement est journalisé (création, modification, archivage).
- Tests : `materiel/tests/test_arborescence.py`, 28 tests.
- Contrôle à l'écran (compte référent matériel, FPT MAT) : création de 3 emplacements imbriqués, photo, ARI 4 × ≥ 280 bar + péremption, puis génération et renvoi vers le concepteur, 0 erreur console. Les données d'essai ont été retirées ensuite.
- Limite connue : l'arborescence d'un type est commune au SDIS ; seul Matoury est en service pour l'instant.

### P5 — Paramétrage
- [x] P5.1 **terminée** — Gestion complète (CRUD) des types d'engins.
- [x] P5.2 **terminée** — Gestion complète du POJ : effectifs minimaux par engin et par créneau. **Refait par type d'engin le 2026-12-10 (H3)**, voir « POJ par type d'engin » ci-dessous.
- [x] P5.3 **terminée** — Groupes de garde, équipes, et désignation des chefs de garde et des chefs d'agrès.
- [x] P5.4 **terminée** — « Qui est qui » : organigramme et contacts du centre.
- [x] P5.5 **terminée** — Audit des référentiels encore sans écran, listés au § 9, puis chacun reçoit un écran ou une décision écrite.

Preuves P5 :
- P5.1 Types d'engins : ajout, modification, archivage et restauration ; suppression définitive seulement sans engin ni poste rattaché.
  - Ouvert au référent matériel et au chef de centre, plus seulement à l'administrateur.
  - Colonnes « engins » et « postes » calculées en une requête ; lien vers l'arborescence du matériel du type.
- P5.2 POJ : modèle `ObjectifPOJ` (migration `planning/0004`) : engin, créneau type ou « tous les créneaux », effectif minimal ≥ 1, jours concernés.
  - Unicité par engin et créneau, en base.
  - Écran Paramétrage › POJ ; refus d'un engin d'un autre centre, de jours mal saisis et des doublons.
  - `selectors.couverture_poj` donne, par créneau, l'effectif attendu, affecté et manquant en 3 requêtes. L'objectif propre au créneau l'emporte sur « tous les créneaux ». Il servira au cockpit (P6) et aux prévisions (P9).
- P5.3 Groupes de garde : nom, chef de garde du groupe, adjoint, membres (agents du centre seulement), archivage.
  - Désignation des chefs de garde et chefs d'agrès par le chef de centre, bornée à ces deux rôles et à son centre, avec dates de début et de fin.
  - Retirer une désignation la clôt à la date du jour.
- P5.4 « Qui est qui » (menu, pour tous) : organigramme par fonction (désignations en cours, centre et groupement) et groupes de garde.
  - Le courriel du compte est visible de tous.
  - Le téléphone personnel (chiffré) n'est visible que des rôles qui voient déjà les coordonnées.
- P5.5 Audit des référentiels :

  | Référentiel | Décision |
  |---|---|
  | Grades, permis et titres, motifs d'absence, modèles de messages | Écran ajouté dans Paramétrage |
  | Créneaux types, groupes de garde | Écran ajouté dans Paramétrage. L'écran « Paramétrage du planning » reste, pour la saisie rapide. |
  | Cycles | Écran existant : Planning › Paramétrage du planning (`planning:parametrage`, séquence d'équipes) |
  | Échéances d'engin | Écran existant : fiche engin |
  | Dotation propre à un engin (`DotationEngin`) | Remplacée par l'arborescence propre à l'engin (P4). Aucun écran ; à retirer après la reprise des données. |
  | Paramètres datés (`Parametre` : délais, seuils, plafonds) | Écran dédié prévu au cockpit (P6), car il faut un historique par date d'effet. D'ici là, seul l'administrateur technique les modifie. |
  | SDIS | Une seule instance par déploiement ; il se règle à l'installation. Pas d'écran. |
- Tests : `parametrage/tests/test_planning_centre.py`, plus l'existant, qui ouvre chaque écran en administrateur.
- Contrôle à l'écran :
  - « Qui est qui » vu par le chef de garde puis par le référent matériel : 4 fonctions et 3 groupes de garde, l'entrée du menu est surlignée, 0 erreur console ;
  - liste des types d'engins vue par le référent matériel.
  - Les écrans réservés au chef de centre ne sont vérifiés que par les tests : ce compte exige la double authentification.

### P6 — Poste de pilotage du chef de centre
- [x] P6.1 **terminée** — Sur l'accueil du chef de centre, aucune action « poser une garde » ni « faire une vérification ».
- [x] P6.2 **terminée** — L'accueil montre : le POJ du jour et des 7 jours suivants (couverture et trous), les engins disponibles et indisponibles, les alertes (vérifications en retard, anomalies critiques, compétences expirées qui bloquent des postes, visites échues), les indicateurs avec leur tendance, des actions rapides et les demandes en attente (RH, chefs de garde).
- [x] P6.3 **terminée** — Un accès direct mène aux Statistiques. Les requêtes sont bornées, sans N+1.

Preuves P6 :
- Module `core/cockpit.py` : POJ jour par jour sur 8 jours (`couverture_poj`, 4 requêtes), engins disponibles et indisponibles (1 requête), taux de vérification avec tendance sur 7 jours, demandes en attente (échanges, rapports, habillement, rectifications), actions rapides (Statistiques, planning, POJ, désigner un chef, rédiger un document, qui est qui).
- `construire` : le chef de centre n'a plus le bloc « garde en cours » ni le bloc chef de garde, même s'il est de garde (P6.1).
- Alertes : vérifications en retard, anomalies critiques ouvertes, agents privés de poste par une compétence expirée, visites ou aptitudes échues.
- Requêtes de l'accueil du chef sur la démo : **70 → 49** (mesure `CaptureQueriesContext`, second appel). Doublons supprimés :
  - contextes d'éligibilité lus une fois et partagés par `rh.formations.incomplets`, `_postes_perdus` (instantané dérivé du contexte, sans relecture), `personnel.selectors.echeances` et le bloc « Mes obligations » ;
  - règles de compétences lues une fois (3 lectures en moins à chaque réutilisation) ;
  - mois précédent : un seul `COUNT` (`registre.services.total_interventions`) au lieu de toutes les statistiques.
- Budget de `core/tests/test_budget_requetes.py` pour l'accueil du chef abaissé de 54 à 52 (mesure + 3).
- Tests : `core/tests/test_cockpit.py` (POJ avec et sans objectif, engins, alertes, absence de gestes de terrain, tendance, requêtes stables quand l'effectif grossit) ; suite complète : **405 tests verts** (`pytest -o addopts="" -q`, 5 min 17 s).
- Contrôle visuel : rendu de l'accueil du chef (démo) dans Chrome sans interface, thèmes clair et sombre, 0 erreur JavaScript. Le compte chef exige la double authentification : le rendu vient du client de test, pas d'une session ouverte sur runserver.
- Limite : la démo n'a pas encore d'objectif POJ, le bloc POJ affiche donc l'invitation à saisir le premier objectif. Les objectifs de démo arrivent avec H3 (POJ par type d'engin). **Levée** : voir ci-dessous.

### Armement type par type d'engin (fiches réelles, demande du 2026-12-10)

- [x] AT.1 Modèle : partie conducteur/équipier et couleur par emplacement, nature matériel/contrôle, lien `origine` des copies ; migration 0005. Preuve : `materiel/tests/test_armement.py`.
- [x] AT.2 Import idempotent `charger_armement_type` (JSON `kazern/materiel/donnees/armement_type_matoury.json`), appelé par `donnees_demo`, rattachements D10, rien d'écrasé de ce qui a été corrigé. Preuve : `test_import_idempotent_et_rattachements`, `test_import_ne_touche_pas_aux_corrections`, `test_fichier_reel_matoury_se_charge`, `test_commande`.
- [x] AT.3 Fiches de vérification « Conducteur — TYPE » et « Matériel — TYPE » générées en brouillon depuis l'armement (contrôles en points « état », quantité 0 hors fiche). Preuve : `test_fiches_conducteur_et_equipier`.
- [x] AT.4 Engin : suit le type par défaut, « Adapter pour cet engin » (surcharge), « Appliquer aux engins du type » avec différentiel (ajouts, modifications, retraits) avant application, lignes propres à l'engin conservées, journal. Preuve : `test_surcharge_puis_differentiel_et_application`, `test_ecran_appliquer_montre_le_diff_puis_applique`.
- [x] AT.5 Écran : CRUD de l'arbre, partie, couleur, nature, quantités, seuils. Preuve : `test_actions_de_l_ecran`, rendu clair et sombre.

### Espace du chef de centre sur mesure (demande du 2026-12-10)
- [x] **terminée** — Le chef de centre et son adjoint ont un espace de pilotage, sans geste de terrain même de garde.

Preuves :
- Menu propre (`core/navigation.MENU_PILOTAGE`, choisi par `comptes.perimetre.pilote_le_centre`) : Pilotage, Effectifs et POJ, Engins, Registre et rapports à valider, Personnel et RH, Documents, Statistiques, Paramétrage. Les modules des autres rôles directs du chef (RH, formation…) s'ajoutent après, sans les modules de terrain.
- Vérifications fermées au chef : toutes les URL `verifications:*` passent par `hors_pilotage` (403), sauf s'il est aussi référent matériel (`acces_verifications`). Le chef sort de `ROLES_CONCEPTION`, `ROLES_SUIVI` et du référentiel « Vérifications » du paramétrage. Boutons masqués : « Vérifications du jour », « Faire une vérification », « Vérifier l'engin », « Vérification après intervention », « Signaler une anomalie », lien vers une fiche ; onglets « Mes gardes » et « Disponibilités » du planning. Après « générer » une fiche depuis l'arborescence, le chef revient à l'arborescence.
- Cockpit : plus de tuile « Vérifications faites » ni de tuile ou bloc « Engins ». Un engin indisponible, une anomalie critique, une vérification en retard (sans lien) et un agent privé de poste n'apparaissent que dans « Alertes ». Nouveau bloc « Décisions à prendre » : documents à valider et signer, échanges et remplacements, rapports d'intervention, habillement, rectifications. Nouveau bloc « Ressources humaines » : visites échues et à moins de 30 jours, formations incomplètes, dotations de tenue incomplètes (noms seulement, aucun détail médical). Plus de blocs personnels (mes gardes, présences à confirmer, mes obligations).
- Actions rapides en grille de cartes : liste `ul`, icône dans sa pastille, titre puis aide, chacun sur sa ligne. Le rendu cassé signalé (barres floues, icônes empilées, « Qui est quiOrganigramme ») venait d'un CSS non recompilé (`static/css` n'est pas versionné) et d'un balisage en ligne : les deux sont corrigés.
- Tests : `core/tests/test_cockpit.py` (menu exact, 403 sur les vérifications, exception référent matériel, agent inchangé, blocs, documents à signer, visites échues, grille), `verifications/tests/test_verifications.py::test_ecrans_cadres` (le référent matériel conçoit, le chef reçoit 403). Budget de requêtes inchangé.

### POJ par type d'engin (décision H3, 2026-12-10)
- [x] **terminée** — Le POJ se paramètre par type d'engin et par créneau type (ou tous les créneaux), plus par engin.

Preuves :
- Modèle `ObjectifPOJ` : `type_engin`, `effectif_min` (par engin armé), `engins_a_armer` (vide : tous les engins du type au centre), `jours`, `actif`. Unicité en base par centre, type et créneau, et un seul « tous les créneaux » par type, avec un message en français.
- Migrations `planning/0005` à `0007` : schéma, puis conversion des données, puis finalisation. Les objectifs d'un même type, centre et créneau sont fusionnés sans perdre d'exigence : effectif le plus élevé, union des jours, actif si l'un l'était, et `engins_a_armer` = nombre d'engins concernés (vide s'ils étaient tous concernés). Le retour arrière recrée un objectif par engin. Testé dans les deux sens (`planning/tests/test_migration_poj_type.py`). Base de dev migrée (0 objectif à convertir).
- Calcul (`planning.selectors.couverture_poj`, 3 requêtes) : sur chaque créneau, les engins retenus sont les mieux armés du type, à hauteur des engins à armer. Le manque se compte engin par engin, si bien qu'un engin trop armé ne compense pas un engin vide. Un engin à armer que le centre n'a pas compte pour tout son effectif.
- Écrans :
  - Paramétrage › POJ : seuls les types dont le centre a un engin non réformé sont proposés ; colonnes type, créneau, effectif par engin, engins à armer, jours ; aides en infobulle.
  - Accueil du chef (cockpit) : manques par type (« FPT : 3/4 »).
  - Armement du créneau (planning) : nouveau bloc « POJ du créneau », par type, avec le détail par engin.
- Démo : VSAV 3, FPT 4 tous les jours, CCF 3 le week-end, ajoutés seulement s'ils manquent (`donnees_demo._poj`). Ils ont été ajoutés à la base de dev sans relancer toute la démo, pour ne réinitialiser aucun mot de passe.
- Requêtes de l'accueil du chef avec ces objectifs : 51 (budget 52). Les objectifs sont lus une seule fois et passés au calcul.
- Tests : `parametrage/tests/test_planning_centre.py` (saisie, doublons, types hors centre ou réformés, couverture, engin absent, bloc du créneau), `core/tests/test_cockpit.py`, migration ; suite complète : 408 tests verts avant le dernier regroupement, puis core, paramétrage et planning : 176 verts.
- Contrôle visuel (rendu du client de test dans Chrome, clair et sombre, 0 erreur) : accueil du chef, armement d'un créneau (FPT 3/4, 1 manquant ; VSAV 3/3 tenu), liste et formulaire du POJ.
- Limite : l'état « indisponible » d'un engin est l'état du jour, sans date. Un engin en maintenance reste donc compté pour les jours suivants, et c'est le nombre d'engins à armer qui permet d'ajuster le POJ.

### P7 — Documents
- [x] P7.0 **terminée** — Synthèse en 10 lignes envoyée au coordinateur avec le rapport du 2026-12-10 (eebc_project et iteag lus sans rien modifier).
- [x] P7.1 **terminée** — Modèles de documents par type (CRUD, activation, suppression refusée s'ils servent), éditeur riche (`static/js/documents.js`) et champs de fusion `{{agent.nom}}`, `{{centre.nom}}`, `{{date.jour}}`… (`documents/fusion.py`) : champ inconnu refusé, valeur manquante surlignée dans l'aperçu.
- [x] P7.2 **terminée** — Circuit brouillon → soumis → signé (ou renvoyé avec motif) → diffusé ; valideurs par type ; signature = valideur, numéro attribué à la signature, champs de fusion figés ; versions avec empreinte SHA-256 et contrôle d'intégrité ; classeurs (paramétrage) ; recherche plein texte sans accents.
- [x] P7.3 **terminée** — Pièces jointes chiffrées (PDF, images, bureautique ; type contrôlé par signature binaire ; 10 Mo, 10 fichiers), servies aux seuls lecteurs, sans cache ; diffusion et accusés de lecture conservés ; la feuille imprimable porte signature et pièces.

Preuves P7 : `documents/tests/test_circuit.py` (15 tests) et `test_documents.py` ; documents, matériel et planning : 146 tests verts ; migrations `documents_cis/0003` et `0004` (réindexation des documents existants) ; démo : le compte rendu est soumis par le chef de garde puis signé par le chef de centre avant diffusion.

### P8 — Profil aptitude (référent SSSM)
- [x] P8.1 **terminée** — Le tableau « Aptitude SSSM » (`rh:aptitude`, `rh/aptitude.py`) montre : visites échues et à venir (60 jours, rendez-vous pris ou non), inaptitudes temporaires et leur fin (alerte si la reprise est dépassée), inaptitudes définitives, restrictions en cours avec les postes d'armement du centre qu'elles touchent, part d'agents aptes, VMA réalisées dans l'année, convocations à envoyer, historique des 12 dernières décisions, deux graphiques SVG (décisions en cours ; échéances des 6 prochains mois) avec données en tableau, et des actions rapides. L'accueil du référent reprend ces indicateurs.
- [x] P8.2 **terminée** — Le détail médical reste réservé à ce profil : 403 pour le gestionnaire RH, le chef de centre, le chef de garde et l'agent ; entrée de menu absente ; les visites vues par les RH montrent la décision seule, jamais la fonction interdite ; chaque consultation du tableau est journalisée (audit « consultation »).

Preuves P8 : `rh/tests/test_aptitude_sssm.py` (synthèse, écran et journal, non-divulgation sur 4 profils, requêtes stables quand l'effectif grossit) ; démo : 2 inaptitudes temporaires ajoutées si le centre n'en a pas ; contrôle visuel du tableau et de l'accueil du référent, clair et sombre, 0 erreur JavaScript.

### P9 — Incréments 7, 8 et 9
- [x] P9.1 Incrément 7 : seuils POJ et calcul prévisionnel, carte de chaleur, alertes et écran de remise en mode kiosque.
  - Seuils par saison : masque de mois sur l'objectif POJ, objectifs du même type et créneau sans chevauchement (D12). Preuve : `parametrage/tests/test_planning_centre.py::test_poj_saison_seche`.
  - Calcul J à J+horizon (`poj.horizon_jours`, 30 par défaut, borné 1–60) : gardes affectées moins les affectations qui ne tiendront pas (absence, aptitude, compétence ou titre expirant avant la fin de la garde ; dérogation justifiée gardée), postes obligatoires vacants, disponibles non affectés, jours sans planning ; nombre de requêtes fixe. Preuve : `planning/tests/test_previsions.py` (tenu, absence, dérogation, expiration, horizon).
  - Carte de chaleur jour × tranche de 2 h (couleur + icône + valeur + libellé accessible). Preuve : `test_carte_de_chaleur`, rendu clair et sombre.
  - Alerte au chef de centre dans le délai `poj.anticipation_jours` (7 par défaut), une fois par niveau de manque, tâche Celery toutes les 6 h. Preuve : `test_alerte_au_chef_une_fois_par_manque`, `test_alerte_hors_delai_d_anticipation`.
  - Écran de remise `/kiosque/` : garde en cours par engin, engins indisponibles, vérifications du jour, consignes (main courante, 72 h), confirmations des 3 prochains jours ; lecture seule, rafraîchi chaque minute, plannings publiés seulement (D13). Preuve : `test_kiosque`, `test_kiosque_masque_les_brouillons`, rendu sombre.
- [x] P9.2 Incrément 8, formation : le calendrier annuel des formations, avec le type, les dates et la modalité (chaque week-end, bloc sur une durée déterminée, en soirée), l'inscription, l'émargement et le suivi, en complétant le module RH.
  - Modalités séance unique, bloc, week-ends, soirées (jours choisis) : séances calculées entre les deux dates, recalées tant que rien n'est émargé ; garde-fou 120 séances ; sessions existantes reprises en séance unique (migration). Preuve : `rh/tests/test_calendrier_formations.py::test_seances_selon_la_modalite`, `test_seance_unique_et_erreurs`, `test_enregistrement_cree_puis_recale_les_seances`.
  - Inscription dans la limite des places, liste d'attente au-delà, promotion du premier à chaque place libérée, convocation notifiée. Preuve : `test_liste_d_attente_promotion_et_convocations`.
  - Émargement par séance (corrigeable jusqu'à la clôture, pas avant le début), clôture pré-cochée sur les présents à toutes les séances. Preuve : `test_emargement_et_cloture`, `test_ecran_emargement`.
  - Une séance rend l'inscrit indisponible au planning et aux prévisions (spec 3.3). Preuve : `test_seance_rend_indisponible_au_planning`.
  - Calendrier annuel consultable par tout le personnel du centre (ses formations entourées), géré par le référent formation, le chef et la RH. Preuve : `test_calendrier_annuel`, rendu clair et sombre.
- [ ] P9.3 Incrément 8, consignes : notes de service et consignes de garde, avec accusés de lecture.
- [ ] P9.4 Incrément 9 : compteurs d'activité SPV, état mensuel et export paie, rapport d'activité mensuel et annuel.

### P10 — Refonte de l'interface et outils du chef de centre (demande du 2026-12-10)

P9.3 et P9.4 sont en pause jusqu'à la fin de P10. Contrôle visuel obligatoire à chaque lot : captures
Playwright réelles (`KAZERN_CAPTURES=… pytest kazern/core/tests/test_captures.py`), 1440 px et 390 px,
clair et sombre, comptes de démonstration, relues une à une ; captures finales dans `docs/captures/<date>/`.
Cause du rendu « cassé » vu par l'utilisateur : le service worker gardait la première CSS (cache « dev » fixe) ;
corrigé, le cache porte l'empreinte du contenu (`core/tests/test_socle.py::test_le_cache_du_service_worker_change_avec_la_css`).

- [x] P10.1 Système de design : en-tête de page, carte KPI (valeur, tendance colorée, sparkline), carte d'action, tableau de données (tri, filtre, pagination, état vide), badge d'état, infobulle d'aide (survol, focus, toucher ; jamais en titre), modale de confirmation, onglets. Une échelle d'espacements ; police display en majuscules pour les titres de page seulement. Documenté ci-dessous (§ « Composants »).
- [x] P10.2 Poste de pilotage du chef : ligne de KPI cliquables (garde/POJ, engins disponibles/total, alertes critiques, décisions en attente), POJ 8 jours en frise colorée par type d'engin (manques en rouge, détail au survol), engins en cartes à statut coloré, colonne « Décisions à prendre » avec actions directes, alertes triées par gravité, actions rapides en grille ; en-tête compact.
  - Preuves P10.1/P10.2 : `core/tests/test_cockpit.py` (frise par type, alertes triées, décision directe avec retour au cockpit et `suivant` hors site ignoré, composants), `core/tests/test_tableau_de_bord.py::test_chef_de_centre` ; captures relues `docs/captures/2026-12-10/chef_accueil_*`.
  - **Composants** (CSS `assets/kazern.css`, section « Système de design (P10.1) ») :
    - en-tête de page : `partials/entete_page.html` (surtitre, titre en majuscules, aide, actions) ; en-tête compact `.entete-compacte` pour les accueils ;
    - carte KPI : `partials/kpi.html` (libellé, valeur, unité, ton ok/attente/alerte en liseré, tendance `.tendance-badge--bien|mal|neutre`, sparkline `{% sparkline serie %}` en SVG sans style en ligne) dans `.grille-kpi` (2 colonnes mobile, 3 puis 6) ;
    - carte d'action : `.action-rapide` (pastille d'icône, titre, sous-titre), en grille ou en colonne (`.actions-rapides-liste--colonne`) ;
    - tableau de données : `<table data-tableau data-par-page>` + `th[data-tri]` (`data-tri="nombre"`, `data-valeur`), filtre `[data-tableau-filtre=id]`, état vide `[data-tableau-vide=id]`, pagination générée (kazern.js) ;
    - badge d'état : `{% etat code libelle %}` (couleur + pictogramme + libellé) ;
    - infobulle d'aide : `{% infobulle texte libelle %}` (survol, focus, toucher, Échap) — jamais dans un titre de texte ;
    - modale de confirmation : `partials/modale_confirmation.html` (élément `<dialog>`), déclenchée par `data-confirmer` (+ `-titre`, `-action`, `-ton`), l'envoi d'origine (POST) reprend après confirmation ;
    - onglets : `.onglets` / `.onglet[aria-current]` ;
    - échelle d'espacements `--esp-1` à `--esp-7`, rayons `--rayon-s|m|l`, séries de couleurs `--serie-1` à `--serie-6`.
- [ ] P10.2bis Outils du chef de CS (périmètre : son centre, jamais le SDIS ni plusieurs centres). Chaque outil : CRUD complet, états vides, accès depuis le cockpit. Priorité A, B, C, puis D, E, F. Réutiliser registre, RH, formation, matériel, documents.
  - A. Effectifs et gardes : tableau des effectifs SPP/SPV (grades, équipes, statuts) ; taux de couverture des gardes du mois ; validation et publication du planning mensuel ; remplacements et échanges de gardes à arbitrer ; relevé des heures et vacations SPV à valider avant transmission, export.
  - B. Opérationnel : activité du centre (interventions par nature, délais de départ, engins engagés, comparaison au mois précédent) ; rapports à valider ; indisponibilités d'engins DATÉES (début, fin prévue, motif, garage), prises en compte par le POJ.
  - C. Logistique : consommables et pharmacie avec péremptions (alerte J-30) et seuils de réassort ; demandes de matériel au groupement et leur suivi ; contrôles réglementaires périodiques (ARI, extincteurs, échelles, lots de sauvetage, révision des engins) avec échéances ; EPI par agent ; entretien du bâtiment (demandes de travaux, suivi).
  - D. Compétences et RH : heures de FMPA par agent contre l'obligation annuelle ; recyclages échus ou à venir ; échéances d'aptitude en noms seulement ; agents remplissant les conditions d'avancement ; entretiens annuels ; parcours d'intégration des recrues.
  - E. Vie du centre : agenda (manœuvres, exercices, réunions, sport, visites, cérémonies) ; réunions (ordre du jour, compte rendu, décisions) ; plan d'actions en kanban (action, responsable, échéance, état) ; notes de service et consignes avec accusés de lecture (P9.3).
  - F. Rapport mensuel d'activité du centre en PDF et Excel pour le groupement.
- [x] P10.3 Armement modifiable par le chef : arbre repliable, quantité éditable en ligne (clic, saisie, Entrée, htmx, retour visuel), ajouter, renommer, déplacer, supprimer, réordonner par glisser, recherche dans l'arbre, journal (qui, quand, avant/après), « appliquer aux engins du type » avec différentiel ; même principe pour la surcharge par engin ; accès évident depuis le cockpit et Engins. Exemple d'acceptation : compresses du tiroir 1 du VSAV de 25 à 30.
  - Preuves P10.3 : `materiel/tests/test_armement_en_ligne.py` (compresses 25 → 30 en htmx avec journal avant/après, quantité invalide refusée sans rien changer, repli sans htmx, ordre par glisser-déposer et ordre incomplet refusé, agent refusé, accès depuis le parc réservé) ; accès depuis le cockpit (« Armement des engins ») et la page Engins (« Armement par type d'engin ») ; l'engin adapté utilise le même écran. Captures `docs/captures/2026-12-10/chef_materiel*` et `armement_vsav_*` relues. Corrigé au passage : bulles d'aide cachées qui élargissaient les pages sur mobile (toutes pages), état vide mal aligné.
- [x] P10.4 Session : déconnexion automatique après 20 min d'inactivité côté serveur (paramétrable), avertissement modal 60 s avant (« Rester connecté » / « Se déconnecter ») ; l'activité (clavier, souris, htmx) prolonge ; modale maison de confirmation de déconnexion (POST conservé) ; tests.
  - Preuves P10.4 : `comptes/tests/test_inactivite.py` (limite 20 min puis fermeture, limite paramétrable `KAZERN_INACTIVITE_MINUTES`, htmx `HX-Redirect`, prolongation, POST de déconnexion conservé) ; captures `docs/captures/2026-12-10/modale_*` relues (modales centrées, clair et sombre). L'écran de remise, rafraîchi chaque minute, compte comme une activité.
- [ ] P10.5 `/personnel/` : grille de cartes (photo, grade, fonctions, badges d'aptitude) et vue tableau en bascule, filtres (grade, équipe, statut, compétence), recherche instantanée, états vides ; fiche sapeur soignée.
- [ ] P10.6 Statistiques : Apache ECharts servi localement (`static/vendor`, version épinglée, licence notée, CSP stricte, init en fichier JS séparé lisant `json_script`), infobulles, légende cliquable, zoom des séries temporelles, périodes 7 j / 30 j / 12 mois / personnalisée, courbes, aires, barres empilées, donut, heatmap, KPI avec tendance ; palette de la charte en clair et sombre ; tableaux conservés pour l'accessibilité.
- [ ] P10.7 Passage sur tous les espaces (sapeur, RH, aptitude, matériel, formation) avec les mêmes composants.

### Questions de l'utilisateur à traiter
- [x] Q1 **répondu dans le compte rendu P1** — « Quelle est l'utilité du compte matériel, aptitude ? » Réponse à donner dans le compte rendu de P1 :
  - le compte matériel est le référent matériel, qui paramètre le parc et les fiches (P4) et traite les anomalies ;
  - le compte aptitude est le référent du service de santé (SSSM), seul habilité à voir le détail médical (P8).

## 6. DECISIONS

| # | Décision | Compromis | Date |
|---|---|---|---|
| D1 | Un seul centre (Matoury) sans sélecteur ; le multi-centres reste possible par le périmètre des rôles | Pas d'écran de choix du centre pour l'instant | 2026-12-09 |
| D2 | Les RH ne voient que la décision d'aptitude et les dates, jamais les restrictions médicales | Les RH doivent passer par le référent aptitude pour le détail | 2026-12-09 |
| D3 | Graphiques en SVG produit par le serveur, sans bibliothèque JS (CSP `script-src 'self'`) | Pas d'interactivité riche ; tableau de données équivalent pour l'accessibilité | 2026-12-09 |
| D4 | Les obligations de compétences sont calculées sans requête à partir d'un contexte chargé en lot | La fonction ne sert qu'avec un contexte préchargé | 2026-12-09 |
| D6 | « Vérifications » quitte le volet ; la vérification se lance depuis « Engins et matériel », par le bouton « Faire une vérification », limité aux engins de la qualification de l'agent et à sa garde | Une entrée de moins pour les chefs, qui gardent « Vérifications du jour » dans Engins | 2026-12-09 |
| D7 | Fenêtre de confirmation bornée de J-5 à J-1 (5 par défaut), relance à J-1 ; le chef de garde peut demander plus tôt | Paramètre `confirmation.delai_jours` hors bornes ramené aux bornes | 2026-12-09 |
| D8 | Textes d'aide en infobulle (survol, focus, toucher) via `{% infobulle %}` et `champ.html` | Aide moins visible : l'icône « ? » doit rester repérable | 2026-12-09 |
| D9 | POJ par type d'engin : un objectif par type et par créneau ; effectif minimal par engin armé ; nombre d'engins à armer (vide : tous) | Deux engins d'un même type ne peuvent plus avoir des minimums différents | 2026-12-10 |
| D10 | Armement type tenu par TYPE d'engin (cohérent avec H3/D9) et appliqué par défaut à chaque engin du type ; un engin peut recevoir une copie modifiable (surcharge), alignée ensuite sur le type après revue du différentiel. Les fiches « FPT SR » et « CCFM » sont **rattachées** aux types existants FPT et CCF (même engin, libellé historique gardé) plutôt que de créer des doublons ; « VSAV HR » et « VID » sont créés | Le code du type affiché reste FPT/CCF ; renommage possible dans Paramétrage sans perte | 2026-12-10 |
| D11 | Un point de la fiche d'armement sans quantité (feux, niveaux, pneus) devient un « point de contrôle » jugé OK ou anomalie ; une quantité 0 lue sur la fiche signifie « non doté » : la ligne reste visible mais n'entre pas dans la fiche de vérification | Saisie de la quantité 0 possible à l'écran ; à corriger si un 0 était une erreur de lecture | 2026-12-10 |
| D12 | POJ par saison : un masque de mois (12 chiffres) sur l'objectif ; plusieurs objectifs d'un même type et créneau type coexistent s'ils ne partagent aucun couple jour × mois (contrôle applicatif à l'enregistrement et à la réactivation, la base ne compare pas deux masques) | Plus de contrainte d'unicité en base sur (centre, type, créneau) | 2026-12-10 |
| D13 | Écran de remise : page `/kiosque/` d'un compte du centre (un agent ou un compte dédié à l'écran), lecture seule, rafraîchissement par balise meta (aucun script, CSP intacte), plannings publiés seulement ; les prévisions, elles, comptent aussi les brouillons (c'est le planning voulu) | Pas de jeton d'affichage sans session : l'écran du centre reste connecté | 2026-12-10 |
| D5 | Le déploiement Coolify passe en dernier, après l'incrément 10 | Les réglages de prod sont vérifiés par `check --deploy` simulé en attendant | 2026-12-09 |

## 7. RISKS

| # | Risque | Impact | Probabilité | Atténuation | Preuve attendue |
|---|---|---|---|---|---|
| R1 | Fuite d'information médicale vers un profil non habilité | Élevé (secret médical) | Faible | Contrôle par vue et dans les gabarits, tests de non-divulgation | Tests RH et fiche verts ; test P8.2 |
| R2 | Comptes sensibles sans 2FA en démo (chef, rh, aptitude, admin) | Élevé si la démo est exposée | Moyenne | Réactiver la 2FA avant toute exposition ; la 2FA est imposée par rôle hors démo | Capture de l'écran Sécurité de chaque compte |
| R3 | Pages lentes quand l'effectif grossit (N+1 restants : vérifications, planning) | Moyen | Moyenne | Chargements groupés, mesures de requêtes à chaque partie | Tableau § 3.2 remesuré |
| R4 | Ampleur du backlog P1 à P9 face à l'exigence « rien de bricolé » | Élevé (retard ou dette) | Élevée | Une partie à la fois, chacune livrée complète et testée, priorités tenues | plan.md à jour, commits par partie |
| R5 | Plusieurs serveurs runserver en double sur le poste de dev, d'où des traces trompeuses | Faible | Moyenne | Un seul serveur ; l'utilisateur ferme les doublons | Un seul processus en écoute sur 8000 |
| R7 | Fiches d'armement scannées : quantités ou libellés mal lus lors de la transcription (points à confirmer ci-dessous) | Moyen (fiche de vérification fausse) | Moyenne | Hypothèses par défaut gardées et listées ; correction à l'écran « Armement type » puis « Appliquer aux engins du type » | Réponses de l'utilisateur aux points A1 à A8 |
| R6 | Réinitialisation de la base de démo sans accord | Moyen (perte des saisies de l'utilisateur) | Faible | Ajouts de démo additifs ; réinitialisations groupées, avec accord préalable | Question posée et réponse dans le fil |

## 8. Hypothèses

| # | Hypothèse | Vérification |
|---|---|---|
| H1 | « Adjoint » et « formateur » correspondent aux rôles existants chef de centre (adjoint désigné) et référent formation | À confirmer quand P4 et P5 arriveront ; sinon, ajout d'un rôle adjoint |
| H2 | La fenêtre J-5 à J-1 vaut pour toutes les gardes (jour, nuit, 24 h) | Paramètre daté, modifiable par CIS |
| H3 | ~~Le POJ se paramètre par engin~~ **Validée autrement le 2026-12-10 : par type d'engin** (tous les VSAV identiques), par créneau type ou « tous les créneaux », avec un nombre d'engins à armer | Décision de l'utilisateur (carte du 2026-12-10, 01:30 UTC) ; voir D9 |

### Points à confirmer : fiches d'armement type (hypothèses par défaut appliquées)

| # | Point | Hypothèse retenue en attendant la réponse |
|---|---|---|
| A1 | VSAV HR : partie conducteur | Reprise de celle du VSAV ; **les tiroirs du VSAV ne s'appliquent pas au VSAV HR** (question posée) |
| A2 | VSAV HR : 2e masque HC noté « Adulte » en double | Lu comme masque HC **Enfant** (question posée) |
| A3 | FPT SR, cabine : 4 lignes à quantité 0 | Gardées à 0 = non doté (D11) |
| A4 | CCFM : pas de fiche conducteur | Partie conducteur vide ; à fournir (question posée) |
| A5 | CCFM, arrière : une ligne de quantité 1 sans désignation | Ignorée |
| A6 | VID : deux sections « Compartiment droit » | Fusionnées en une |
| A7 | Quantités illisibles déduites : VSAV tiroir 1 (Dakin 1, ciseaux 1, pansements 2, Velpeau 5 cm 2, compresses 25, garrot 1) ; VID (pince monseigneur 1, pulvérisateur 1, projecteurs 2, électropompe 1) | Valeurs déduites gardées, corrigeables à l'écran |
| A8 | Type de démo CCF face à la fiche CCFM | Rattachement CCFM → CCF (D10) |

## 9. BACKLOG technique (hors P1 à P9)

- [x] B1 **terminée** (80 → 30 requêtes, § 3.3) — `/verifications/` : 13 requêtes répétées sur les affectations ; regrouper (avec P1.3).
- [ ] B2 Remesurer toutes les pages principales après P1 et P2.
- [ ] B3 Pages publiques (connexion, invitation) : vérifier `noindex`.
- [x] B4 Les dépendances de dev (pytest-cov, pip-audit) sont figées dans requirements/dev.txt — **terminée**.
- [x] B5 **terminée** — Référentiels sans écran listés et traités : voir les preuves P5.5.
- [ ] B6 Couvrir les tâches Celery (`*/tasks.py`) et `planning/forms.py` par des tests.
- [x] B7 `noindex` sur toutes les réponses (en-tête et meta) — **terminée**, test dans `core/tests/test_socle.py`.
- [x] B8 N+1 du module RH et de « Mes compétences » — **terminée** (voir § 3.2).
- [ ] B9 Compte télé dédié pour l'écran de remise (rôle « Écran de remise » limité à `/kiosque/`, session longue paramétrable, pas de TOTP avec mesures compensatoires, révocation en un clic, compte `ecran` de démo) — **reporté à la demande de l'utilisateur** (2026-12-10). D'ici là, l'écran de remise exige un compte habituel connecté.


## Reprise G0/G1 — 12 décembre 2026 (audit / RF / tâches)

- T04 [*] : base de travail main à `305597bd2930ee0ee3764c4751710d85e3ec5028`.
  Ancêtre commun `a633779679a1c3db85a69cad4209776a10e40954` ; divergence 32/1.
  Le seul fichier exclusif Claude, `donnees/armement_type_matoury.json`, a le même blob
  `5eda5e80a301d44dea9fa1220dd31fb2497a55b7` que `kazern/materiel/donnees/armement_type_matoury.json`
  sur main. Pas de fusion nécessaire pour cet apport. Branche par défaut et politique CI inchangées ;
  désignation canonique définitive à confirmer.
- T12 [*] / A02 / RF-02 CA-02a : annotation de la visibilité des coordonnées par agent,
  partagée entre annuaire complet, fragment HTMX et export personnel Excel. Fiche/PDF conservent
  le contrôle individuel. L'administration seule ne démasque pas les coordonnées : rôle métier
  requis sur le CIS ou consultation personnelle ; gouvernance à confirmer en V02.
- T13 [*] / A03 / RF-02 CA-02b : droit de gestion RH et saisie d'aptitude évalués sur le
  périmètre de l'agent, sans exception de gestion pour soi ; contrôle des services de modification,
  dépôt et aptitude. Déclaration personnelle d'absence conservée.
- Preuves : tests de régression ajoutés dans `kazern/personnel/tests/test_cloisonnement.py`.
  Tests non exécutés : environnement de checkout inaccessible depuis la session et CI bloquée
  par la facturation selon le porteur. Aucun résultat de recette ni statut [v] revendiqué.
  T05/T06 restent ouverts ; poursuivre T14/T15 et vérifier tous les autres chemins d'écriture,
  les droits administratifs, les règles historiques et la matrice V02.

### Complément T14 — périmètre courant

- A04/RF-02 CA-02c : retrait du cache d'habilitations de longue durée ; CIS et groupements inactifs exclus du périmètre courant, superutilisateur inactif refusé. Sélection commune du centre (planning, kiosque, calendrier formation) ; refus des paramètres contradictoires/hors périmètre et du repli silencieux sur mutation après révocation. Les affectations ne créent plus de droit dans les lectures parc, arborescence et vérifications ; agents visibles filtrés à date. Tests ajoutés `comptes/tests/test_perimetre_courant.py`.
- Restent à cartographier les accès historiques, jobs, services hors HTTP et règles de disponibilité ; T14 reste [*] jusqu'à preuve. Nouvelle tentative de recette : DNS GitHub indisponible, dépendances Django/pytest-django absentes. Aucune gate franchie.

- Complément de revue T13/T14 : contrôle des lectures documentaires dans le service ; toutes les routes de disponibilités vérifient l'intersection des affectations courantes et des habilitations. Import Excel personnel/compétences revalide les droits sur l'agent et le centre à l'analyse et à l'application ; un import ne transfère plus un agent ni ne réécrit ses affectations. Décision conservatrice en attente de V02 : les transferts relèvent du cycle de vie RH, pas d'un import. Tests de régression ajoutés ; l'ancienne attente d'un repli HTTP sur CIS non autorisé est remplacée par 403.

- T06 : ajout de `scripts/recette_locale.sh` (Docker, PostgreSQL 16 isolé, preuve SHA, logs, build CSS/image, lint/format/migrations/check deploy/tests avec couverture et audits). Script non exécuté dans cette session : aucun démon Docker ni environnement Django utilisable, DNS indisponible. Statut T06 toujours [-].

### T39 — synchronisation des vérifications

- A05/RF-13 : autorisation du centre et de la saisie avant tout retour idempotent, clé liée à l'auteur, à la fiche et au contenu JSON (SHA-256). Rejeu modifié refusé sans URL ni compteurs ; conflit validé avant création, clé conservée après arbitrage ; verrous transactionnels PostgreSQL sur les UUID de fiche et de saisie. Contrôle du SDIS/CIS/type de gabarit et de la version, qualification de la partie via la fiche, annulation non assimilée à un conflit. Migration 0003 additive : les fiches historiques sans empreinte restent consultables mais un rejeu non prouvable est refusé. Une version différente n'est plus substituée silencieusement ; arbitrage métier T41/V10 encore requis.
- Tests de régression ajoutés ; T39 [*] (non exécutés). T40/T41 restent ouverts ; pas de validation de gate. Dépendance PostgreSQL 16 déjà prescrite par le projet.

- Complément T39 : test concurrent PostgreSQL (deux connexions, même UUID, une fiche et une anomalie), refus du rejeu historique sans preuve, fiche annulée et partie conducteur non qualifiée. Suppression des replis autorisant une vérification faute de poste qualifiant, contrôle de la durée réelle de l'affectation de garde et de la partie au QR/après intervention. En l'absence de référentiel de postes, refus conservateur ; à confirmer V03/V04. Aucun test exécuté.

### Remise au vert de `main` — 12 décembre 2026 (T86–T91, specs v0.2)

- Specs v0.2 versionnées dans `docs/specs/` (audit, exigences, conception, tâches) ; elles complètent la v0.1 remise hors dépôt.
- T86 : `ruff format` sur les 5 fichiers signalés par la CI. T87 / ADR-12 : habilitations et CIS accessibles mémoïsés sur l'objet utilisateur (donc le temps d'une requête), clé datée, invalidés par signal à l'écriture d'une habilitation ; filtres T14 conservés ; budgets de requêtes **non relevés**. T88 : « Qui est qui » d'un autre centre → 403 (cohérent avec le complément T13/T14), test aligné. T89 / ADR-11 : fixture `horloge` et `KAZERN_HEURE_TEST` (horloge décalée, pas figée) ; deux tests placés à 10:00 ; `planning/selectors` suit `timezone.now()`.
- T91 : `tus/g1-synchronisation-verifications` (T39) fusionnée sur cette base, 3 fichiers formatés. La vérification de périmètre par fiche ajoutait 10 requêtes la nuit sur `/verifications/` : corrigé par la mémoïsation des CIS accessibles.
- Preuves (conteneur local, PostgreSQL 16, Python 3.12) : avant fusion T39, 514 verts / 1 ignoré à l'heure réelle et à 00:30, 07:29, 12:00, 23:59, 31/12 23:30, 01/01 00:15 (Cayenne), couverture 92 % ; après fusion T39, 527 verts / 1 ignoré à l'heure réelle et à 00:30 ; `ruff check`, `ruff format --check` et `makemigrations --check` verts. Non poussé à la demande du porteur : la CI GitHub n'a pas encore rejoué ces commits.
- Statuts : T86–T89 [*] tant que la CI n'a pas confirmé sur `main` ; T90 (protection de branche) à faire par le porteur ; T39/T91 [*] (fusion locale, T40/T41 ouverts).

### Retours du porteur et suite du plan — 12 décembre 2026 (T107–T114, T31, T49, T92, T95, T98, T104–T106)

Fusionné sur `main` (PR #6, 51a5378) : T107–T113 — compétence supérieure qui couvre ses prérequis, motifs de blocage en clair (« Inapte : … », « N'a pas l'UV « … » »), postes modifiables depuis le type d'engin, fiches d'armement chargées par défaut, garde du jour modifiable par le chef de garde (ajout, présent mais indisponible, retrait motivé), disponibilité déclarée après la date limite et le jour même, documents aux gabarits iteag/eebc.

PR #7 (branche `claude/project-thread-4i7gcy`, à fusionner sur accord du porteur) :
- T114 / RF-38 : « Disponibilités du centre » pour le chef (jour × créneau, filtre par agent).
- RF-37 (suite) : carte « Libre aujourd'hui en cas de besoin » — la page des disponibilités s'ouvre sur le mois suivant, la garde du jour n'y figurait pas et la plage refusait la date du jour.
- T31 : `prevoir` recalcule toujours l'éligibilité ; une dérogation de planning ne masque plus une absence, une inaptitude ou une compétence expirée.
- T49 : kiosque, confirmations rapportées aux affectations (« n demandes non émises », « x/y confirmés »).
- T92 : inventaire unique `organisation/valeurs_par_defaut.py` (17 valeurs, toutes « non validées »), commande `valeurs_par_defaut`, liste `docs/specs/valeurs-par-defaut.md`.
- T95 (partie immédiate) : `SMSConsole` masque liens et numéros.
- T98 : plus de mot de passe de démo dans le dépôt ; `donnees_demo` refusée sans `KAZERN_DEMO`. Pour garder l'ancien mot de passe en local : `KAZERN_DEMO_MOT_DE_PASSE=...` avant de relancer la commande.
- T104 : corriger, terminer ou annuler absence, titre, engagement, avec motif et historique.
- T105 : README et note d'alignement en tête de `spec.md`.
- T106 : aucune entrée de menu ne redirige pour les référents.

Suite bloquée par des décisions métier (V01–V12) : liste et questions dans le document « Kazern Pilot — décisions métier pour terminer le projet ». T66 attend T32 (objectifs POJ à date, V04). T90 (protection de `main`) attend l'accord du porteur.

### T40 — stockage hors ligne cloisonné par compte (12 décembre 2026)

- A06 / RF-13 / ADR-13 : `static/js/hors-ligne.js` remplace les clés globales de `localStorage` par une base IndexedDB par compte. Le service worker ne garde que les pages du compte annoncé par le serveur (`comptes/hors_ligne.py`) et les efface à la déconnexion, à l'expiration (même sans réseau) et au changement de compte. Plus de `ignoreSearch` : une page gardée n'est jamais présentée pour un autre centre. `synchro` répond 409 si la session n'est pas celle du signataire.
- Aucune perte silencieuse : écriture confirmée avant d'annoncer « gardée sur l'appareil », quota dépassé affiché et envoi direct tenté ; liste « Sur cet appareil » (reprendre, renvoyer, supprimer) ; à la déconnexion, choix explicite entre garder et supprimer.
- Corrigé au passage : la page de secours était mise en cache avec l'identité du compte connecté ; la déconnexion par la fenêtre d'inactivité ne vidait aucun cache ; htmx gardait l'annuaire dans `localStorage` ; pages authentifiées désormais en `private, no-store` ; brouillon d'une vérification ponctuelle perdu au rechargement.
- Les anciennes saisies en `localStorage` sont effacées sans être envoyées : leur auteur est inconnu.
- Limites : durée de 24 h par défaut à valider (V10) ; saisies gardées non chiffrées sur l'appareil (lisibles avec des outils de développement) ; essais sur téléphones réels à faire. T40 [*].
- Preuves : `verifications/tests/test_hors_ligne.py` (3 tests serveur, 8 scénarios dans Chrome) et suite complète.

### T41 — fiche reçue après la garde (12 décembre 2026)

- Règle donnée par le porteur : « Il faut le signaler en attendant la validation du chef de garde ». La saisie est conservée (`Conflit`, motif `hors_garde`, migration 0004 additive), la fiche reste à faire avec la mention « Attend le chef de garde », l'agent est averti et les chefs de garde du centre sont notifiés (notification critique si un point critique est non conforme).
- L'heure de signature vient de l'appareil : elle ne suffit jamais. Le serveur vérifie qu'à cette heure l'agent figurait sur la feuille de garde et était qualifié ; sinon, refus comme avant. Accès au centre retiré : refus. Deux gardes qui se suivent : enregistrement direct.
- Décision réservée à un chef de garde du centre, jamais pour sa propre saisie ; tracée dans l'audit et notifiée à l'auteur. Validée : fiche signée au nom de l'auteur et anomalies ouvertes à ce moment. Refusée : la fiche prévue reste à faire, la fiche ponctuelle est annulée. Si un collègue a signé entre-temps, les deux fiches sont gardées.
- L'onglet « Conflits » devient « À valider » et réunit les deux cas.
- Délai (décision du porteur) : reçue plus de 12 h après la fin de la garde, la fiche est refusée d'office et l'agent en voit le motif ; elle reste sur son appareil. Le chef, lui, n'est pas limité pour valider une fiche reçue à temps.
- Limite : une version de gabarit remplacée avant la réception reste un refus. T41 [*].
