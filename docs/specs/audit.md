# KAZERN PILOT — Audit d'ingénierie logicielle

Trait d'Union Studio · CIS Matoury · 12 décembre 2026  
Version 0.2 — v0.1 (audit statique) complétée par une passe d'exécution : contrôles techniques rejoués sur trois révisions, parcours simulés sur la base de démonstration, lecture page par page du PDF d'armement. Recette métier Matoury toujours à faire.

> **Ce qui change en v0.2.** Les constats A01–A25 sont conservés avec leurs identifiants ; ceux qui ont évolué portent une ligne « v0.2 ». Les preuves exécutées sont au § 2.3, les mises à jour des constats existants au § 4.1, les nouveaux constats A26–A38 au § 4.2, l'analyse du PDF original au § 5, les parcours exécutés au § 6. Les preuves de type **X** de la v0.2 ont été produites dans un conteneur isolé (PostgreSQL 16.x local, Python 3.12, base de démonstration générée par `donnees_demo`), jamais sur une base réelle.

## 1. Décision de synthèse

**Ne pas repartir de zéro. Ne pas mettre en production sur la seule foi de la documentation.** Le monolithe Django modulaire, les services métier, la base PostgreSQL, les mécanismes de périmètre, la saisie terrain et les composants d'interface constituent un socle à conserver. Le travail prioritaire consiste à lever les risques de sécurité et de fiabilité, stabiliser les règles effectivement applicables à Matoury, recetter les parcours déjà implémentés, puis compléter les chaînes métier interrompues. Le produit est une aide à la gestion avant et après intervention, et non un système de commandement, d'alerte ou de départ opérationnel.

L'audit initial du dépôt ne doit pas se réduire à sa branche par défaut : celle-ci ne contient pas la version la plus avancée. Les conclusions fonctionnelles ci-dessous portent principalement sur `main`, et non sur la branche Claude.

**v0.2.** La situation a changé le 12/12 entre 05:00 et 05:14 UTC : la branche Claude a été fusionnée dans `main` (PR #3), la branche par défaut est désormais `main` (`0eaac11`), GitHub Actions s'exécute à nouveau (job `docker` vert) et les premiers correctifs G1 (T12–T14) sont sur `main`, T39 sur `tus/g1-synchronisation-verifications`. Mais **`main` est rouge pour des causes logicielles réelles** : formatage `ruff` (5 fichiers) et trois régressions de tests introduites par T14 (budget de requêtes dépassé sur 12 pages, `requetes_bornees` de l'arborescence, `qui_est_qui_hors_centre` passé de 200 à 403), plus deux tests qui dépendent de l'heure (§ 2.3, A26, A37). Ces écarts sont petits à corriger mais ils empêchent toute gate tant qu'ils ne le sont pas.

## 2. Périmètre, sources et méthode

| Source | Référence / constat |
|---|---|
| Dépôt GitHub | [beaudelaire1/kazern-Pilot](https://github.com/beaudelaire1/kazern-Pilot) |
| Référence principale | [main — 305597bd2930ee0ee3764c4751710d85e3ec5028](https://github.com/beaudelaire1/kazern-Pilot/tree/305597bd2930ee0ee3764c4751710d85e3ec5028) ; arbre récursif : 574 entrées (fichiers et répertoires), non tronqué |
| Branche par défaut | [claude/project-thread-1cq6iy — 5f89e92a151edf10991a6568ec70c08e7f3c6e18](https://github.com/beaudelaire1/kazern-Pilot/tree/5f89e92a151edf10991a6568ec70c08e7f3c6e18) ; arbre récursif : 355 entrées, non tronqué |
| Comparaison | `main` : 32 commits propres et 1 commit de retard relativement à la branche par défaut ; branches divergentes. Ne pas fusionner automatiquement. |
| Cahier des charges | `spec.md`, v2.0 du 08/12/2026, projet pour validation client : sections 0–24 inventoriées, extraits de cadrage et de recette relus. |
| Mémoire opérationnelle | `plan.md` sur `main`, mise à jour annoncée au 10/12/2026 ; historique, décisions D1–D13, backlog P1–P10 et B, mesures antérieures. |
| Standards | `standard.md` et `skills.md` fournis séparément : discipline de preuve, simplicité, sécurité, validation par gates, cible 95/100 pour chaque domaine critique. |
| Armement | `kazern/materiel/donnees/armement_type_matoury.json` sur `main` (transcription de `fiche_armement_type.pdf`), son équivalent `donnees/armement_type_matoury.json` sur la branche Claude. Aucun PDF dans les deux arbres inspectés ; recherche ciblée de fichiers sans résultat pertinent. |
| CI | [Run 48914314377](https://github.com/beaudelaire1/kazern-Pilot/actions/runs/48914314377), push du commit `main` de référence : `failure`, jobs `tests` et `docker` en échec. Cause précisée par le porteur du projet le 12/12/2026 : facturation GitHub Actions non réglée ; il ne s’agit pas d’une régression logicielle démontrée. Logs non récupérables (404 BlobNotFound), cause non corroborable par les logs. Aucun run push/PR ni statut combiné retourné pour le commit Claude. |

### 2.1 Nature des preuves

- **C** : constat direct de code, route, template ou configuration ; ne prouve pas une exécution réussie.
- **D** : déclaration dans `spec.md` / `plan.md` ; à vérifier indépendamment, et à confirmer par le métier si normative.
- **T** : test présent ou rapport de test antérieur ; présence ne signifie pas passage sur le commit courant.
- **X** : exécution effectivement observée par cet audit (requêtes GitHub, résultat CI). Aucun test applicatif exécuté dans le présent audit.
- **I** : inférence ou scénario à reproduire ; ce n'est pas une fuite ou un incident observé en production.

Investigation : inventaire récursif des deux révisions ; lecture ciblée de README, spécification et plan, configuration et navigation ; examen des routes, modèles, services, sélecteurs, composants de permissions et de PWA, du moteur POJ, de l'import armement, des interfaces documentaires et RH et des noms des tests de plusieurs domaines. Les références de chemins suivantes sont relatives à `main`, sauf mention expresse. Le détail de certaines lectures est limité aux signatures ou extraits. **Le clonage local a échoué (résolution DNS GitHub indisponible dans le conteneur).** Le connecteur permet la lecture de fichiers mais pas un environnement d'exécution de l'application. Les migrations, tous les templates, les fichiers CSS/JS complets, captures d'écran et chaque corps de test n'ont pas fait l'objet d'une revue ligne par ligne. Le contenu des PDF originaux, la base réelle, le déploiement, le règlement local et les utilisateurs réels ne sont pas accessibles. Cet audit ne saurait être qualifié d'intégral ou de recette.

### 2.2 Carte du dépôt et couverture de revue

| Zone | Éléments identifiés | Couverture / limites |
|---|---|---|
| Racine, config, Docker, CI | README, spec, plan, requirements, package, Compose, réglages, URL, workflow | README/spec/plan et CI inspectés ; réglages partiels, build non exécuté |
| `core`, `comptes`, `organisation`, `audit` | cockpit, profils, kiosque, droits, sessions, paramètres, journal | fonctions de contrôle et navigation examinées ; tests et infrastructure non rejoués |
| `personnel`, `competences`, `rh` | annuaire, fiche, espace agent, aptitude, formation, visites, habillement, dossier | sélecteurs, annuaire, routes, fonctions formation et droits examinés ; revue RH approfondie restante |
| `planning`, `notifications` | cycles, génération, disponibilités, confirmations, POJ, canaux | services et POJ ciblés ; versions actuelles des canaux et jobs à recetter |
| `materiel`, `verifications` | inventaire, mouvements, arbre, import, gabarits, sync, arbitrage | import, services, routes et synchronisation examinés ; origines papier et compatibilité mobile non vérifiées |
| `registre`, `documents`, `echanges`, `statistiques`, `parametrage` | rapports, passation, circuit documentaire, import/export, graphiques et CRUD | routes et services ciblés ; intégration des flux, contrôles d'accès par objet et exhaustivité des CRUD à terminer |
| `templates`, `assets`, `static`, `docs/captures` | rendu SSR, HTMX, JS natif, styles, captures historiques | extraits de templates et logique JS ; pas de revue visuelle instrumentée ni de mesure navigateur |
| migrations, tests, données de démonstration | tests pytest/Hypothesis, historique DB, seed | inventaire et noms de tests ciblés ; pas de validation de passage, migration ni seed réelle |

### 2.3 Preuves exécutées en v0.2 (type X)

Environnement : conteneur Linux isolé, Python 3.12, PostgreSQL 16 local, Node 22, dépendances `requirements/dev.txt` figées. Variables : `DJANGO_DEBUG=1`, clé de chiffrement de test. Les trois révisions ont été extraites en arbres de travail séparés, chacune avec sa base de test.

| Contrôle | `305597b` (baseline v0.1) | `0eaac11` (`main` au 12/12 05:08 UTC) | `d1ae33c` (`tus/g1-synchronisation-verifications`) |
|---|---|---|---|
| `ruff check .` | vert | vert | vert |
| `ruff format --check .` | vert (237 fichiers) | **rouge : 5 fichiers** (`core/vues.py`, `echanges/imports.py`, `echanges/tests/test_echanges.py`, `personnel/selectors.py`, `personnel/tests/test_cloisonnement.py`) ; c'est l'étape qui fait échouer le job CI `tests` du run 48934583643 | **rouge : 8 fichiers** (les 5 précédents + `verifications/services.py` et deux fichiers de test) |
| `makemigrations --check --dry-run` | aucune migration manquante | aucune | aucune |
| `check --deploy --fail-level WARNING` (DEBUG=0, clé aléatoire) | — | 0 problème (1 silencieux : `security.W021`, HSTS preload, choix documenté) | — |
| `npm ci && npm run css`, `npm audit` | — | CSS compilée (Tailwind 4.3.5) ; 0 vulnérabilité | — |
| `pip-audit -r requirements/base.txt` | — | aucune vulnérabilité connue | — |
| Build Docker | — | job CI `docker` **vert** (run 48934583643) | job CI `docker` vert (run 48935105384) |
| `pytest --cov=kazern` | **490 verts, 2 rouges, 1 ignoré** ; couverture 92 % (18 383 instructions) | **507 verts, 4 rouges, 1 ignoré** ; couverture 92 % (18 614 instructions) | **520 verts, 4 rouges, 1 ignoré** |

Échecs, classés :

| Test | Révisions | Cause établie | Nature |
|---|---|---|---|
| `verifications/tests/test_verifications.py::test_synchro_par_http_et_perimetre` | les trois | La garde du test commence à 07 h 30 heure de Cayenne le jour même ; exécuté entre minuit et 07 h 30, l'agent n'est pas encore de garde, `saisie` redirige vers la lecture seule (302). | Test dépendant de l'horloge (A26) |
| `registre/tests/test_registre.py::test_saisie_en_heures_passe_minuit` | `305597b` à 00 h 30 (Cayenne) ; vert à 02 h 35 | L'heure de retour (01 h 05) tombe dans le futur quand le test tourne entre minuit et 01 h 05 ; le formulaire refuse à juste titre un horaire futur. | Test dépendant de l'horloge (A26) |
| `core/tests/test_budget_requetes.py::test_budget_de_requetes_des_pages_courantes` | `0eaac11`, `d1ae33c` | +2 à +7 requêtes sur 12 pages (ex. accueil du chef 61 pour un budget de 54, `/planning/` 34/27, `/verifications/` du chef de garde 51/44). Coïncide avec le retrait du cache d'habilitations par T14 (`plan.md`, « Complément T14 »). | Régression de performance (A37) |
| `materiel/tests/test_arborescence.py::test_requetes_bornees` | `0eaac11`, `d1ae33c` | 23 requêtes pour un plafond de 20, même cause probable. | Régression de performance (A37) |
| `parametrage/tests/test_planning_centre.py::test_qui_est_qui_hors_centre` | `0eaac11`, `d1ae33c` | « Qui est qui » demandé avec le CIS d'un autre centre : 403 au lieu de rester dans son centre. T14 a remplacé le repli silencieux par un refus ; ce test n'a pas été mis à jour, ou bien la page de lecture devait garder le repli. | Écart entre test et comportement à arbitrer (A37) |

Le test ignoré est `core/tests/test_captures.py` (captures Playwright déclenchées seulement par `KAZERN_CAPTURES`).

Conséquence : les notes de `plan.md` (« 292 tests verts », « 408 tests verts ») restent historiques. Sur le `main` actuel, la gate « tests verts » n'est pas franchie. Les correctifs T12–T14 et T39, annoncés « non exécutés » dans `plan.md`, sont désormais exécutés : leurs propres tests (`test_cloisonnement.py`, `test_perimetre_courant.py`, tests T39 de `test_verifications.py` et `test_droit_saisie.py`) passent ; ce sont les effets de bord ci-dessus qui échouent.

Parcours (§ 6) : base de démonstration générée par `python manage.py donnees_demo` (Matoury, 40 agents, 4 engins), connexion de chaque compte de démonstration par le client de test Django, double authentification considérée comme validée, mesure du statut HTTP, du nombre de requêtes SQL, du temps serveur et du poids HTML de chaque entrée de menu, puis extraction du texte de l'accueil de chaque profil.

PDF : `fiche_armement_type.pdf` (12 pages, scan CamScanner, 8,96 Mo) a été trouvé à la racine du dossier de travail du porteur (`C:\Dev\kazernPilot`, non versionné) et lu page par page (§ 5).

## 3. Architecture existante : ce qui mérite d'être conservé

- Django 5.2 LTS / Python 3.12, PostgreSQL 16, HTMX, Tailwind compilé, JS natif, Celery/Redis, WeasyPrint, openpyxl, Docker/Coolify (README et plan). Pile adaptée aux transactions, formulaires, exports et usage mobile ; aucune raison établie d'adopter SPA, microservices ou event sourcing généralisé.
- Découpage par responsabilités : organisation/comptes/audit, personnel/compétences/RH, planning/notifications, matériel/vérifications, registre, documents, échanges, statistiques, paramétrage. Les dépendances transversales sont réelles et doivent être explicitées plutôt que dupliquées.
- `SDIS → Groupement → CIS`, affectations agent datées, habilitations à portée CIS/groupement/SDIS, paramètres à date d'effet. Bonne préparation structurelle du multicentre ; les contrôles d'isolement restent à renforcer.
- Moteur d'éligibilité partagé, règles paramétrées, contraintes DB de non-chevauchement des affectations documentées et testées dans les sources, génération déterministe. Garder les contrôles finaux côté serveur.
- Inventaire par mouvements, mécanisme d'idempotence, anomalies, versionnement des fiches, saisie hors ligne, rapports verrouillés/versionnés, journalisation, réutilisation des consommations : de bons choix qui réduisent la ressaisie.
- `main` a déjà un cockpit et une navigation métier, un CRUD de référentiels, un module RH avec formations et habillement, un circuit documentaire, des imports/exports Excel et un module statistiques. Il ne faut pas les reconstruire comme s'ils n'existaient pas.
- Les assets locaux, thèmes clair/sombre, état couleur + texte + icône, CSP, TOTP, cookies sécurisés et chiffrement de champs sont des fondations pertinentes. Aucun résultat de conformité sécurité ou accessibilité n'est déduit de leur seule existence.

## 4. Constats priorisés

P0 = sécurité, intégrité, décision opérationnelle ou porte de livraison bloquante ; P1 = rupture importante de parcours ; P2 = amélioration après stabilisation. La gravité désigne l'impact plausible, pas un incident constaté. Les identifiants sont repris dans `requirements.md` et `tasks.md`.

| ID | Priorité | Constat et preuve | Risque / action attendue |
|---|---|---|---|
| A01 | P0 | X — branches divergentes ; CI `main` en échec pour raison de facturation selon le porteur ; aucune défaillance du code établie, logs indisponibles. `.github/workflows/ci.yml` limite le trigger push à `main` ; branche par défaut différente. | Baseline incertaine ; définir branche canonique, vérifier le diff armement, rétablir l’accès CI ou exécuter les contrôles équivalents localement, exécuter les gates sur SHA candidat. |
| A02 | P0 | C — `personnel/views.py::annuaire` prend `cis_accessibles(user)` tous rôles, puis `voir_coordonnees = a_role(user, ROLES_COORDONNEES)` sans CIS ; `_annuaire_lignes.html` affiche le téléphone à chaque carte avec ce booléen global. | Un cadre du CIS A également agent du CIS B pourrait voir des coordonnées de B sans rôle adéquat. Reproduction multicentre requise ; décision d'accès par agent/centre, projections et test combinatoire. |
| A03 | P0 | C — `personnel/selectors.py::peut_voir` retourne vrai pour soi-même quel que soit `roles` ; `peut_gerer` combine ce résultat avec un rôle RH global. | Possible gestion de sa propre fiche à partir d'une habilitation RH d'un autre centre ; séparer droit de consultation personnelle et autorisation d'écriture. Confirmer quelles écritures personnelles sont autorisées. |
| A04 | P0 | C — `core/vues.py::choisir_cis` ajoute toutes les affectations de l'agent (sans dates) si `roles is None`; `_cis_par_defaut` choisit une affectation non filtrée par période ; `personnel/selectors.py::agents_visibles` s'appuie aussi sur les affectations historiques. `cis_accessibles` ne filtre pas systématiquement `CIS.actif`. | Ancien centre ou centre fermé peut rester dans le choix de travail/lecture. Distinguer consultation historique autorisée et accès courant, jamais élargir une permission par simple affectation. Cartographier les appels. |
| A05 | P0 | C — `verifications/services.py::synchroniser` renvoie une fiche existante ou un conflit sur `saisie_uid` avant `peut_saisir`. `views.py::synchro` sérialise résultat et lien (branche Claude ; vérifier même réponse sur `main`). Nouvelle fiche : version publiée chargée indépendamment de l'engin et du CIS ; le test `version.gabarit_id != fiche.version.gabarit_id` est tautologique pour la fiche qui vient d'être instanciée avec `version`. | Rejeu d'identifiant hors périmètre et association incohérente fiche/gabarit : risque statique ; tester absence de fuite et rejet des combinaisons inter-CIS/type, y compris version ancienne. Un UUID n'est pas une autorisation. |
| A06 | P0 | C — `static/js/kazern.js` : file `kp-boite-envoi` et rejets en `localStorage` sous clés globales, envoi avec session/CSRF courants ; déconnexion ne supprime que deux caches, sans attendre. Branche Claude `verification.js` : brouillon `kp-saisie-<fiche>` ; revue exacte du fichier sur `main` à compléter. | Changement d'utilisateur / expiration / révocation : risque de divulgation et d'attribution erronée d'une fiche, perte silencieuse si quota. Isoler compte/CIS/appareil, suspendre les envois après changement de session ; reprise contrôlée sans perdre les saisies. |
| A07 | P0 | C — `planning/services.py::verifier_lot` sépare motifs bloquants d'éligibilité et dérogations de planning (repos/plafond/équité). `planning/previsions.py::prevoir` n'évalue pas l'éligibilité si `justification_derogation` existe. | Une dérogation historique à une règle de planning ne doit pas masquer une nouvelle inéligibilité (aptitude, compétence, absence). Recalculer les blocages non dérogeables ; scénario ciblé. |
| A08 | P0 | C/D — `planning/previsions.py` construit les prévisions à partir des créneaux existants et distingue les jours non planifiés ; `plan.md` D12 indique contrôle applicatif des chevauchements de masques jour/mois sans contrainte DB. | Un jour non planifié ne doit pas devenir vert ; risque de deux objectifs concurrents. Tester création concurrente, fermeture/réactivation, périodes partielles et disponibilité datée d'engin. |
| A09 | P0 | C — `organisation/selectors.py::sdis_de_l_instance` sélectionne le premier SDIS dans la version Claude ; `main` utilise ce helper dans `parametrage/views.py::_contexte` et `echanges/views.py::_contexte`. Pour les référentiels SDIS, `_contexte` vérifie un rôle global, et les rôles PARC/FORMATION incluent des profils locaux. | Une instance par SDIS est la décision existante. À l'intérieur d'un SDIS, une édition locale de référentiel partagé (type engin, compétence, armement type) peut affecter d'autres CIS. Définir qui peut écrire le commun, vérifier la portée, verrouiller l'instance à un SDIS. |
| A10 | P0 | C — `audit/models.py` interdit `save` sur objet existant et `delete` instance ; permissions admin view seulement ; les opérations QuerySet/update, SQL et accès DB ne sont pas neutralisées par ces surcharges. | Immutabilité applicative partielle. Vérifier politiques réelles, droits DB/administration, événements sensibles et rétention ; ne pas présenter le journal comme inviolable. |
| A11 | P0 | D/C — JSON de Matoury contient huit réserves explicites ; `armement.importer` charge les types et parties ; `charger_armement_type --generer` crée des brouillons, à publier. | Une transcription incertaine n'est pas une dotation certifiée. Interdire publication comme référence validée avant arbitrage ; conserver provenance et exceptions. |
| A12 | P1 | C/D — `core/tableau_de_bord.py::construire` sélectionne et compose plusieurs blocs par rôles directs, garde et profil ; ordre fixe des profils ; `core/navigation.py` définit un menu de pilotage et des entrées à venir. | Bonne direction métier. Les profils formation, encadrement, admin et support ont besoin de scénarios spécifiques ; vérifier cumul de rôles, priorité de travail, signaux et retours au contexte. Éviter la simple multiplication de menus. |
| A13 | P1 | C — `personnel/views.py::annuaire` tronque à 300 lignes, filtres q/statut/compétence/CIS ; template cartes filtre `not a.fin` plutôt que période réelle et compte les compétences brutes. `plan.md` P10.5 prévoit tableau/cartes et filtres supplémentaires. | Une liste silencieusement tronquée et des badges datés inexacts nuisent à la gestion. Pagination serveur, filtres grade/équipe et indicateurs calculés à date. Ne pas afficher des restrictions médicales. |
| A14 | P1 | C — `parametrage/referentiels.py` expose de nombreuses catégories de référentiels (engins, types, postes, articles, emplacements, dotations, seuils, gabarits, planifications, créneaux, POJ, classeurs, équipes, chefs, compétences, tenues, grades, titres, motifs, messages, utilisateurs, habilitations, CIS/groupements — inventaire fonctionnel, pas un décompte contractuel). CRUD générique avec archive et vérification des dépendances dans `parametrage/views.py`. | Ne pas construire un deuxième CRUD. Vérifier champ par champ la modification, l'archivage, l'impact historique et la réactivation ; distinguer « supprimer » d'« annuler/corriger ». |
| A15 | P1 | C/D — `registre/services.py::enregistrer_intervention` utilise numéro Systel unique par SDIS, crée rapports par engin et trace main courante ; `valider` verrouille puis applique matériel, `corriger` conserve l'ancienne version. Aucun adaptateur Systel identifié dans l'arbre. | Ressaisie ou duplication inter-CIS possible selon la cardinalité réelle des interventions ; import des données terminées à définir avec SDIS, sans toucher au temps réel. Recetter corrections et consommations. |
| A16 | P1 | C — `echanges/imports.py::IMPORTS` contient `ImportPersonnel`, `ImportCompetences`, `ImportArticles` ; exports personnel, compétences, aptitudes, gardes, interventions, stocks et rapports RH. | La reprise AGATT/Excel des engins et historiques de garde et la réversibilité intégrale (§16) ne sont pas démontrées. Étendre l'existant uniquement après validation des fichiers réels et schémas. |
| A17 | P1 | C/D — `documents/types.py` comprend `note_service`; services de diffusion, accusé lecture et relance existent. `plan.md` P9.3 dit consignes à faire ; `core/kiosque.py` lit des événements de main courante de catégorie CONSIGNE sur 72 h. | Éviter un deuxième système de diffusion. Compléter dates d'effet/expiration, ciblages et consignes de garde via documents et passation, après arbitrage sur la distinction entre consigne permanente et note de service. |
| A18 | P1 | C/D — `rh/urls.py` expose visites, aptitude, formations, émargement, habillement, dossiers, rapports ; `rh/formations.py` organise sessions, inscriptions, clôture, report. `personnel/competences` porte aussi les compétences et obligations. | Sources de vérité à vérifier : clôture de session versus saisie manuelle de maintien/compétence, aptitude/visite, dossier RH et document agent. Ne pas dupliquer. Tests de propagation et de correction. |
| A19 | P1 | C/D — `core/kiosque.py` lecture seule, rafraîchissement, plannings publiés uniquement ; `ProchaineGarde.etat` renvoie « Tous confirmés » si compteurs attente/refus à zéro, même sans demande. Compte dédié reporté (plan B9). | Une absence de données n'est pas une confirmation ; afficher le dénominateur, demandes pas encore émises, non affectés et fraîcheur. Poste partagé à restreindre ; ne pas contourner B9 sans validation. |
| A20 | P1 | C/D — `statistiques/views.py` fournit sept graphiques, filtres et export XLSX par graphique ; `plan.md` P9.4 reste ouvert, P10.6 propose ECharts. | Rapport d'activité mensuel/annuel et état SPV pas couverts de bout en bout ; graphes existants à conserver tant qu'un besoin démontré ne justifie pas une bibliothèque. |
| A21 | P0 | D/C — `spec.md` §20 fixe exigences de DPO/DSI, rétention, minimisation et support sans accès nominatif par défaut. Certaines durées explicitement à valider. Le dépôt ne suffit pas à démontrer leur application. | Traiter données d'aptitude, pièces, signatures, géolocalisation et fichiers importés comme sensibles ; contrôler par projection et journalisation. Aucun dossier médical ni bilan médical victime. Pas de données réelles sans gate. |
| A22 | P0 | D/C — `/sante/` vérifie PostgreSQL ; CI définie, Docker/worker/beat présents. Pas de preuve de restauration, mesure de charge, supervision et déploiement candidat lors de cet audit. | Les engagements de continuité du cahier des charges restent des cibles ; recette de restauration et alertes worker/beat avant exploitation. |
| A23 | P1 | D — `plan.md` rapporte des campagnes du 09/12 (292 tests verts, 91 % global après corrections), mesures de requêtes et scores. Ces données précèdent le SHA courant ; la facturation bloque la preuve CI actuelle ; une campagne locale équivalente reste possible. | Refaire mesures selon §22.1 ; vérifier E2E, a11y, charge, propriétés et packaging. Ne pas convertir ces anciennes mesures en 95/100 actuel. |
| A24 | P1 | C/D — `organisation/referentiels.py` dans le socle contient des valeurs pré-remplies de compétences, FMPA, postes ; chargement réexécutable avec `update_or_create` pour plusieurs listes. `plan.md` D10 lie FPT SR→FPT et CCFM→CCF. | Les valeurs de démonstration ne sont pas des prescriptions du SDIS 973. Valider chaque règle (pas seulement la dotation) et empêcher réinitialisation de paramètres métier validés. |
| A25 | P1 | C — `parametrage/referentiels.py` expose `ObjectifPOJ`, `ModeleCreneau`, `Equipe`; `organisation.models.Parametre` fournit date d'effet ; les règles de planning et de POJ ne partagent pas nécessairement la même version. | Vérifier impact des modifications sur un planning publié et indicateurs historiques. Figurer référence/version applicable dans les calculs historiques. |

### 4.1 Mise à jour v0.2 des constats existants

| ID | État au 12/12, 05:30 UTC | Preuve |
|---|---|---|
| A01 | Divergence résolue (PR #3 fusionnée, branche par défaut = `main`). CI de nouveau exécutée. `main` rouge pour des causes logicielles : format `ruff` et trois tests (A37). | X : API GitHub (runs 48934583643, 48935105384, jobs `tests` rouge à l'étape « Lint », `docker` vert) ; § 2.3 |
| A02, A03 | Correctif sur `main` (`e6b5516`, T12–T13) : `annoter_droit_coordonnees` par agent, `peut_gerer` évalué sur le périmètre de l'agent. Les 7 tests de `personnel/tests/test_cloisonnement.py` passent. | X : pytest sur `0eaac11` |
| A04 | Correctif sur `main` (`2f13a5a`, `0ad9b2c`, T14) : sélection commune du centre, CIS inactifs exclus, refus au lieu du repli sur mutation. 7 tests `test_perimetre_courant.py` verts ; effets de bord : +2 à +7 requêtes par page et `qui_est_qui_hors_centre` en 403 (A37). | X : pytest sur `0eaac11` |
| A05 | Correctif sur `tus/g1-synchronisation-verifications` (`44d6c32`, `d1ae33c`, T39), non fusionné : rejeu borné au périmètre et au contenu, qualification de la partie contrôlée. Tests T39 verts ; même trois régressions héritées de `main`, plus 3 fichiers non formatés. | X : pytest sur `d1ae33c` |
| A06 | Confirmé à la lecture : file d'envoi (`kp-boite-envoi`) et brouillons (`kp-saisie-<fiche>`) en `localStorage`, photos encodées dans le brouillon ; la déconnexion vide `kazern-garde` et `kazern-verifs` mais pas `localStorage`. Le quota `localStorage` (≈ 5 Mo selon navigateur) est incompatible avec plusieurs photos par fiche. La spec 21.1 prévoit IndexedDB. | C : `static/js/kazern.js` l. 160, 228–231, 272 ; `static/js/verification.js` l. 24–27, 302–303 |
| A11 | Le PDF original existe et a été lu (§ 5). Les huit réserves sont bien présentes dans la source ; deux erreurs de provenance dans le JSON (numéros de page VSAV et VSAV HR) ; la page 10 est identifiée. | X : lecture du PDF |
| A19 | Inchangé (code `core/kiosque.py` identique sur `main`). | C |
| A23 | Mesures refaites : § 2.3. Le `plan.md` annonçait des tests verts ; sur `main` actuel, 4 échecs. | X |
| A24 | Confirmé et étendu : outre les compétences et FMPA (`organisation/referentiels.py`), des **valeurs de règles** s'appliquent silencieusement quand aucun `Parametre` n'existe (A27). Les postes d'armement en personnel ne couvrent ni VSAV HR, ni VID, ni la spécificité « SR » du FPT SR (A38). | C : `planning/regles.py::DEFAUTS`, `organisation/referentiels.py::TYPES_ENGINS` |

### 4.2 Nouveaux constats v0.2

| ID | Priorité | Constat et preuve | Risque / action attendue |
|---|---|---|---|
| A26 | P0 | X — deux tests dépendent de l'heure réelle d'exécution (§ 2.3) : ils échouent la nuit, heure de Cayenne. Les tests ne figent pas l'horloge (`timezone.now()` / `localdate()` appelés directement par le code et par les fixtures). | Une gate qui passe le jour et échoue la nuit n'est pas une preuve ; la CI de GitHub tourne à toute heure. Figer l'horloge dans les tests concernés, puis rechercher les autres tests sensibles (exécution de toute la suite à plusieurs heures simulées, dont minuit et 07 h 29). |
| A27 | P1 | C — règles appliquées par défaut sans paramètre daté : `planning/regles.py::DEFAUTS` (repos 11 h, plafond 72 h sur 7 jours, écart d'équité 3, férié local 10 juin, saisie des disponibilités jusqu'au 15, confirmation J-5, relance H-6, horizon POJ 30 j, anticipation 7 j) ; `registre` (`DELAI_RAPPORT_HEURES`) ; seuils d'échéances. Le modèle `Parametre` n'a aucun écran : seuls l'administration Django et le shell permettent de les dater ou les changer (`plan.md` P5.5 l'admet). | Ces valeurs ne sont pas des règles de Matoury validées (RNF-12) ; le chef de centre ne peut ni les voir ni les modifier. Inventorier toutes les valeurs par défaut, les rendre visibles avec leur source et leur date d'effet, faire valider (V04/V05), puis offrir un écran de paramètres datés à l'autorité désignée. |
| A28 | P1 | C — les natures d'intervention sont une énumération codée (`registre/models.py::Nature` : secours à personne, incendie, accident de la route, opération diverse) et pilotent les champs du rapport (`CHAMPS_PAR_NATURE`) ; la spec 15.1 les range parmi les référentiels SDIS. | Les natures et sous-natures réellement utilisées par le SDIS 973 / Systel sont inconnues (V06/V07). Ne pas figer une typologie générique : la valider, puis décider si elle devient un référentiel. |
| A29 | P1 | C/X — seul fournisseur SMS présent : `SMSConsole`, qui journalise le texte du message, lien de confirmation signé compris, dans la sortie standard. Le push Web est implémenté en interne (chiffrement RFC 8291, VAPID) avec la bibliothèque `cryptography`. | Le repli SMS de la spec (5.1, 14.1) n'est pas opérationnel. Choisir et intégrer un fournisseur couvrant la Guyane (V05, coût), ne jamais journaliser un lien signé, et faire relire l'implémentation push (code cryptographique maison) ou la tester contre un service push réel. |
| A30 | P1 | C — l'isolement entre CIS est purement applicatif : aucune politique Row-Level Security dans les migrations ou le code, alors que la spec 17.2 et 21.3 l'exigent. | Pour un centre seul, sans impact. Avant le second centre, décider (ADR) : appliquer la RLS ou acter que la matrice d'étanchéité (T20/T72) la remplace, avec l'accord DSI. |
| A31 | P2 | C — HTMX n'est utilisé que dans 10 gabarits sur 148 (31 attributs `hx-*` au total) ; la plupart des actions (confirmer, valider, filtrer, paginer) rechargent la page entière. | Gains de fluidité possibles sur les actions fréquentes et en réseau faible, sans nouvelle dépendance. À cibler sur les parcours mesurés (T74), pas en généralisation. |
| A32 | P1 | X — le chef de garde n'a pas d'espace de garde propre : son accueil s'intitule du poste qu'il tient (« Chef d'agrès » quand il arme le FPT) ; aucune entrée de menu « Garde du jour » ; main courante et passation sont dans « Registre et rapports » ; sa navigation reprend en plus les entrées personnelles de l'agent (16 liens hors accueil dont 5 personnels, mesure § 6.1). Le référent formation, l'encadrement et l'administrateur n'ont aucun bloc d'accueil spécifique (`core/tableau_de_bord.py::construire`). | Le parcours de relève demande de connaître l'organisation des modules. Concevoir l'espace du chef de garde autour de la garde en cours et de la relève (design § 4), à valider avec un chef de garde de Matoury. |
| A33 | P1 | X — signaux peu discriminants sur la démo : « 40 agents en formation incomplète » pour 40 agents, « FMPA 0 h sur 12 h » pour chaque compétence de chaque agent, « 29 confirmations en attente » sur l'accueil du chef de garde. | Une alerte qui concerne tout le monde n'aide pas à décider. Les seuils FMPA viennent du référentiel non validé (A24) ; revoir les définitions avec le métier et ne montrer que ce qui appelle une action (T55, T61). |
| A34 | P0 | C — le dépôt est **public** ; le `README` publie les identifiants et le mot de passe commun des comptes de démonstration, et `donnees_demo` réinitialise ces mots de passe. La double authentification des comptes de démo est désactivée (`plan.md` R2). | Si une instance est un jour initialisée avec `donnees_demo` et exposée, ses comptes sont connus. Interdire la commande hors environnement de démonstration, retirer le mot de passe du README, décider de la visibilité du dépôt (T78). |
| A35 | P1 | C — les absences, titres et engagements n'ont qu'une action « ajouter » (`personnel:ajouter/<nature>`) : ni modification, ni annulation, ni fin anticipée depuis l'interface. | Une absence saisie par erreur bloque l'agent au planning et aux prévisions sans moyen de la corriger sauf administration technique. Compléter selon T22. |
| A36 | P2 | C — documentation désalignée : le README décrit une interface « glassmorphism » alors que la spec 19.3 demande une interface sobre ; il annonce que les applications « arrivent avec leurs incréments » (déjà livrées). Le `spec.md` reprend des exigences pensées pour l'Hexagone (durée des gardes au changement d'heure : Cayenne n'en a pas ; cycles SPP 24/48) qui ne décrivent pas Matoury. | Sans effet sur le code, mais source de confusion pour un nouvel arrivant. Mettre à jour le README ; marquer dans la spec ce qui relève du multi-SDIS et ce qui est validé pour Matoury. |
| A37 | P0 | X — `main` rouge : format `ruff` (5 fichiers) et 3 tests en échec liés à T14 (§ 2.3). | Corriger avant toute nouvelle fonctionnalité : formatage, budget de requêtes (rétablir une mémoïsation des habilitations limitée à la requête, ADR-12, puis remesurer), arbitrer le 403 de « Qui est qui ». |
| A38 | P1 | X — le parc de la démo (VSAV, FPT, CCF, VL) ne correspond pas au parc décrit par les fiches (VSAV, VSAV HR `GT 576 TQ`, FPT SR `GJ-257-QS` ID 187, CCFM, VID `GZ-204-VM` ID 120). Aucun poste d'armement en personnel n'existe pour VSAV HR et VID ; le FPT SR est rattaché au FPT générique (D10), dont les postes n'exigent que des compétences incendie. | Le POJ, les éligibilités et les vérifications de Matoury ne peuvent pas être recettés sur ce parc. Obtenir l'inventaire réel des engins et la composition des équipages par type (V02/V04) avant la recette ; ne pas déduire l'armement en personnel des fiches de matériel. |

## 5. Fiches d'armement : analyse locale, sans extrapolation

Le terme « armement » a deux sens dans le projet : (1) postes et personnes nécessaires pour armer un engin dans le planning/POJ, (2) dotation et points de contrôle embarqués. Les PDF transcrits concernent le second ; ils **ne permettent pas** de déduire le nombre de personnels, leurs qualifications, les seuils POJ, ni la périodicité des contrôles. Ces deux référentiels doivent être reliés sans être confondus.

| Type dans JSON | Date de MAJ rapportée | Pages rapportées | Décision technique existante / réserve |
|---|---|---|---|
| VSAV | 12/03/2024 | 1, 2, 3, 9 | conducteur + équipier ; quantités illisibles signalées |
| VSAV HR | 12/03/2024 | 9, 8 | conducteur repris du VSAV par hypothèse ; double libellé masque adulte |
| FPT SR | 23/10/2024 | 4, 7, 8 | alias FPT (D10) ; quatre lignes à quantité 0 |
| CCFM | 20/08/2024 | 5, 6 | alias CCF (D10) ; partie conducteur non fournie, une ligne sans désignation |
| VID | 11/12/2024 | 11, 12 | fusion de deux compartiments droits ; quantités déduites |

La référence JSON annonce un scan de 12 pages. Les associations de pages se recouvrent et la page 10 n'apparaît pas dans la liste ci-dessus : il s'agit d'un signal de contrôle documentaire, pas d'une preuve d'omission (les pages peuvent être doublons ou contenir d'autres informations). Ne pas corriger arbitrairement.

Les huit points à confirmer listés par le JSON sont : A1 reprise conducteur VSAV pour HR sans reprendre tiroirs/latéraux ; A2 masque adulte en double HR ; A3 quatre articles FPT SR à zéro ; A4 absence conducteur CCFM ; A5 ligne CCFM à quantité 1 sans libellé ; A6 fusion compartiments droits VID ; A7 quantités déduites VSAV/VID ; A8 alias CCF/CCFM. `plan.md` D10/D11 documente des décisions d'implémentation, non une validation de terrain des valeurs. Le standard demande une validation de source : comparer l'arbre, les lignes, les quantités, les contrôles sans quantité, les sous-contenants, les unités et les éventuelles exceptions véhicule avec les originaux et un référent désigné. Les quantités à zéro restent visibles comme non doté jusqu'à confirmation ; aucune ligne illisible ne devient une règle obligatoire par défaut.

Fonction existante sur `main` : `armement.py` importe la structure, gère personnalisation/différentiel/application ; `arborescence.py` et `views_arborescence.py` assurent l'arbre éditable ; `charger_armement_type --generer` crée les brouillons de fiches conducteur/équipier. Les tests d'armement/arbre/en ligne sont inventoriés. Ce n'est donc pas un projet de développement d'import de zéro, mais de qualification des données, d'intégrité et de recette. Ne pas lancer la commande sur une base réelle dans l'audit.

### 5.1 v0.2 : lecture du PDF original, page par page

Le PDF `fiche_armement_type.pdf` (12 pages) a été retrouvé dans le dossier local du porteur (`C:\Dev\kazernPilot`) et lu page par page. Il n'est toujours pas versionné dans le dépôt. Carte des pages constatée :

| Page | Contenu lu | Date de MAJ portée |
|---|---|---|
| 1 | VSAV — cellule sanitaire | — |
| 2 | VSAV — tiroirs 1 à 5 et compartiments latéraux | — |
| 3 | VSAV — cabine conducteur / contrôles | 12/03/2024 |
| 4 | FPT SR — cabine / contrôles | 23/10/2024 |
| 5 | CCFM — cabine, coffres, arrière | 20/08/2024 |
| 6 | CCFM — toit, caisses | — |
| 7 | FPT SR GJ-257-QS (ID 187) — coffres | — |
| 8 | FPT SR — suite : plate-forme, coffres gauche, cabines, sous siège | — |
| 9 | VASHR 002 GT-576-TQ — cellule | 12/03/2024 |
| 10 | doublon de la page 3 (VSAV cabine conducteur) | 12/03/2024 |
| 11 | VID GZ-204-VM (ID 120) — compartiments | 11/12/2024 |
| 12 | VID — cabine / contrôles | — |

Écarts de provenance dans le JSON (champ « pages ») : le VSAV est rattaché aux pages 1, 2, 3, 9 alors que la page 9 est la cellule du VSAV HR (provenance attendue : 1, 2, 3, avec 10 en doublon) ; le VSAV HR est rattaché aux pages 9 et 8 alors que la page 8 appartient au FPT SR (provenance attendue : 9, et éventuellement 10 si la cabine VSAV vaut aussi pour le HR, ce que le document ne dit pas). Le **contenu** transcrit sondé (cabine VSAV, cellule HR, coffres FPT SR, compartiments VID) est cohérent avec les pages ; l'erreur porte sur la métadonnée de provenance, pas sur les lignes. À corriger dans le JSON une fois la carte validée par le référent (T07).

Les huit points A1–A8 du JSON sont **tous présents dans la source** et ne sont pas des erreurs de transcription : le masque HC « Adulte » figure deux fois sur la page 9 ; la cabine FPT SR porte quatre lignes à 0 ; le CCFM n'a pas de page conducteur et une ligne arrière porte la quantité 1 sans désignation ; la page 11 comporte deux sections « Compartiment droit » ; plusieurs quantités sont difficilement lisibles au scan. Ils restent des questions de terrain (V03), pas des corrections à faire par le développeur.

Autres constats liés (A38) : les fiches portent des immatriculations et identifiants d'engins réels (GJ-257-QS, GT-576-TQ, GZ-204-VM) alors que le parc de démonstration (`donnees_demo`) en est indépendant ; `organisation/referentiels.py` ne définit des postes d'armement (planning/POJ) que pour VSAV, FPT, CCF et VL : aucun poste pour VSAV HR ni VID, et le FPT SR, alias du FPT (D10), hérite de postes à compétences INC seules. Le lien entre dotation (fiches) et armement en personnels reste à valider sans extrapolation.

## 6. Parcours utilisateurs simulés

v0.1 : scénarios de revue documentaire (tableau ci-dessous, conservé). v0.2 : les parcours ont été rejoués avec le client de test Django sur la base `kazern_demo` (comptes de démonstration admin, agent, aptitude, chef, garde, materiel, rh), à `0eaac11` ; résultats au § 6.1. Il s'agit de requêtes HTTP serveur, pas d'un navigateur : ni rendu, ni JavaScript, ni hors-ligne, ni chronométrage utilisateur ne sont revendiqués.

| Profil / situation | Chaîne existante | Rupture à tester ou traiter | Résultat cible |
|---|---|---|---|
| Chef de centre, revue du mois | cockpit → calendrier/prévisions → créneau/candidats → publication → suivi | visibilité des jours non planifiés, dérogations, décisions en attente ; retour cockpit ; rapport d'activité absent | décision argumentée, plan publié, écarts explicites, historique, pas de gestes terrain imposés |
| Chef de garde, relève | garde du jour, confirmations, main courante, passation, kiosque, anomalies | couverture incomplète/confirmation non émise, passation non reçue, disponibilité technique distinguée du temps réel | feuille publiée fiable, faits horodatés, actions à prendre, réception tracée |
| SPV hors garde | espace agent → disponibilités/plages → mes gardes → confirmer/échange → obligations/documents | session expirée, garde modifiée après réponse, conflit avec absence, même agent dans deux CIS | actions personnelles simples, retour clair, aucun accès RH indu |
| Conducteur/équipier, en garde | engins et matériel → choisir engin → fiche/partie → signer → synchroniser | mauvais gabarit, double compte sur appareil, version modifiée, quota, photo, perte réseau | saisie terrain fiable, différenciation brouillon/signée localement/reçue, anomalies tracées sans fausse conformité |
| Chef d'agrès, après intervention | registre → rapport engin → soumettre → retour/correction | accès selon engagement et garde, validation concurrente, consommation unique | rédiger une fois, correction versionnée, effets stock atomiques |
| Référent matériel | parc → armement type/personnalisé → différentiel → gabarit → anomalies/stock/péremptions | changement partagé, historique d'attendus, cycle de réassort, permissions photos | maîtriser la dotation sans modifier les fiches signées, suivi jusqu'à clôture |
| Gestionnaire RH | tableau → agent/visite → dossier/import → formation/habillement → export | coordonnée inter-CIS, correction d'une absence, traçabilité dossier, nouveaux agents | traitement des échéances et dossiers, aucune donnée médicale hors projection prévue |
| Référent aptitude | tableau SSSM → visite → décision → impact éligibilité | accès aux restrictions, séparation dossier agent et dossier de santé, date d'effet | seuls les destinataires autorisés voient le détail admissible ; cadre reçoit une décision utile et non un diagnostic |
| Référent formation | conformité → session/calendrier → inscription → émargement → clôture | session annulée/replanifiée, doublon de maintien, propagation POJ | compétences et obligations à jour à partir d'une validation unique |
| Encadrement / admin / support | statistiques/paramétrage/exploitation selon rôle | cockpit propre, consolidation, modification d'un type commun, accès support nominatif | rôle explicite, périmètre contrôlé ; accès support exceptionnel seulement si autorisé |
| RH et chef, fin de mois | compteurs planning + interventions + formation + statistiques | absence de chaîne dédiée état SPV, export paie et rapport complet | état contrôlable et verrouillable selon règles locales ; aucune paie calculée sans validation |

### 6.1 v0.2 : résultats exécutés sur la base de démonstration

| Constat | Mesure | Lecture |
|---|---|---|
| Accès aux entrées de menu | toutes en 200 pour les 7 comptes, sauf `aptitude` → `/rh/` en 302 | menus cohérents avec les droits ; l'entrée RH proposée au référent aptitude redirige (lien à masquer ou page à ouvrir, à arbitrer) |
| Coût de l'accueil (`/`) | chef 61 requêtes SQL / 54 Ko ; garde 51 / 38 Ko ; materiel 43 ; agent 28 ; rh 25 ; aptitude 23 ; admin 12 | chef et garde au-dessus des budgets de `test_budget_de_requetes_des_pages_courantes` (54 et 50) depuis T14 (A37) ; temps serveur local 12–87 ms, non représentatif de la production |
| Prévisions POJ | `/planning/previsions/` : 48 requêtes / 91 Ko (garde), 52 / 96 Ko (admin) | page la plus lourde parcourue ; à suivre avec RNF performance |
| Cockpit chef de centre | POJ 8 jours, 5 alertes, « 40 agents en formation incomplète », « 25 échéances » | contenu présent ; les compteurs massifs ne disent pas quoi traiter en premier (A33) |
| Tableau de bord chef de garde | intitulé « Chef d'agrès » (poste tenu), 29 confirmations en attente, FMPA « 0 h sur 12 h » pour chaque compétence | pas d'espace centré sur la garde et la relève ; le bloc FMPA personnel occupe l'écran du responsable de garde (A32) |
| Navigation chef de garde | 16 liens hors accueil, dont 5 personnels (« Mes compétences », « Mes données », « Visite médicale et obligations », « Mes tenues », « Mon dossier ») ; aucun lien « Garde du jour » | navigation par accumulation de rôles plutôt que par métier (A32) |
| Espace agent | prochaines gardes + obligations FMPA | parcours personnel lisible ; confirmation/échange non rejoués en navigateur |
| Référent formation, encadrement, admin | aucun bloc dédié dans `core/tableau_de_bord.py::construire` | accueil générique pour ces profils (A32) |
| Données de démonstration | parc et comptes générés, mot de passe commun affiché dans le README | démo ≠ parc réel (A38) ; secret de démo public (A34) |

Non rejoué en v0.2 et donc toujours non prouvé : saisie terrain hors ligne et synchronisation sur appareil réel, notifications réelles (SMS/push), génération PDF de bout en bout dans un navigateur, parcours multi-CIS. Ces points relèvent de la recette (T06/G2), pas d'une lecture de code.

## 7. État fonctionnel global sur `main`

« Implémenté » signifie code et routes observés ou inventoriés, jamais « terminé et recetté ». v0.1 n'attribuait aucun `[v]` faute d'exécution. **v0.2** : la suite a été exécutée (§ 2.3) et les écrans parcourus sur la démo (§ 6.1). Une fonctionnalité est notée `[v]` dans `tasks.md` (PARTIE 0) seulement si ses tests passent à `0eaac11` **et** si son écran répond sur la démo ; cela vaut « vérifié techniquement », pas « accepté par Matoury ». L'acceptation métier reste suivie séparément (V01–V10, gate G5). Tant que `main` est rouge (A37), aucune gate de livraison n'est franchie.

| Domaine de spec.md | État observé | Reste / vérification |
|---|---|---|
| §1 comptes, sécurité, organisation | implémenté substantiellement ; A02–A04 corrigés sur `main` (v0.2) | A05 (branche G1), A06, A09–A10, A21, A30, A34 ; séparation support, démo/2FA, récupération comptes |
| §2 personnel/RH | implémenté, compléments RH développés | A13, A18, A35 (absences/titres/engagements sans modification ni annulation) ; accès champs et exports |
| §3 compétences/formation | moteur + sessions/maintien développés | données réglementaires locales, corrections et clôture, test intermodules |
| §4 planning | génération, affectation, publication, échanges, disponibilités et plages | recettes blocages, historique, publication/annulation, dérives de date |
| §5 confirmations | suivi, liens, relances et notifications | D7 à confirmer métier ; rejouabilité/ancienne affectation/canaux ; SMS non opérationnel (A29) |
| §6 POJ | `previsions.py`, `ObjectifPOJ`, carte/frise et alertes | A07–A08, disponibilités techniques datées, non planifiés |
| §7–8 registre/rapports | saisie, main courante, passation, rapports PDF, kiosque | A15/A19, A28 (natures codées), import et correction, protection victime et export |
| §9–10 engins/vérifications | arbres, stocks, anomalies, gabarits, hors-ligne | A05–A06/A11 ; provenance armement et versionnement, CRUD et couverture terrain |
| §11 consignes | briques documents/notes/lecture et main courante | dates, ciblage, expiration et synchronisation kiosque/passation à définir |
| §12 activité SPV | sources et compteurs partiels | état mensuel consolidé, règles locales datées, corrections, export RH/paie |
| §13 pilotage/rapports | cockpit + statistiques + exports partiels | rapport d'activité PDF/XLSX/CSV complet, périodicité et consolidation |
| §14 notifications | préférences, push/SMS/email, suivi et tâches | SMS : seul `SMSConsole` (A29) ; push maison à éprouver ; plafonds, retries, sécurité liens |
| §15 administration multicentre | référentiels et portée organisationnelle existants | distinction CIS/SDIS, deuxième centre de recette, duplication sûre, paramètres datés sans écran (A27), RLS absente (A30) |
| §16 échanges | import/exports Excel partiels | formats réels AGATT/Systel, import des engins et gardes, réversibilité complète |
| §17–22 transverses | fondations, tests et CI existants ; CI rétablie, 507 tests verts sur 511 exécutés, couverture 92 % | A26, A37 (main rouge), A21–A23 ; gates, mesures et validation DSI/DPO |

Le plan P10.2bis contient aussi des pistes entretien bâtiment, demandes groupement, réunions, plan d'actions, avancement, intégration et entretiens. Elles ne sont pas considérées comme des besoins validés de Matoury : les qualifier à partir des responsabilités et documents réels. Certaines peuvent être couvertes par anomalies, documents, formation ou tâches existantes, sans créer un module distinct.

## 8. Registre des risques et validations métier

| Risque | Impact | Probabilité estimée (qualitative) | Mesure / preuve |
|---|---|---|---|
| R01 fuite de données ou droits croisés | critique | plausible sur multicentre ou multi-rôle | A02–A06/A09 ; matrice d'accès et essais appareil partagé |
| R02 POJ faussement couvert | critique | plausible si dérogation/absence/non planifié | A07–A08 ; scénario absence et qualification expirée |
| R03 dotation erronée | élevée | élevée tant que les originaux manquent | A11/A24 ; validation des 5 fiches et huit points |
| R04 régression non détectée | élevée | élevée (v0.2 : CI rétablie mais `main` rouge, 3 régressions T14 et 2 tests dépendants de l'horloge) | A01/A23/A26/A37 ; SHA et résultats CI/QA |
| R05 indisponibilité, perte de données | élevée | non quantifiée | A06/A22 ; restauration, réseau faible, sauvegarde et file de tâches |
| R06 données personnelles non minimisées | élevée | plausible | A21 ; cartographie, projections, politiques de conservation, DPO |
| R07 doublons/ressaisie entre Systel/AGATT/Kazern | élevée | plausible (formats non accessibles) | A15/A16 ; accords interfaces, imports idempotents |
| R09 recette sur un parc fictif | élevée | élevée (démo VSAV/FPT/CCF/VL ≠ parc des fiches) | A38 ; inventaire réel des engins et équipages avant G5 |
| R10 règle générique appliquée comme règle locale | élevée | élevée (valeurs par défaut invisibles) | A24/A27/A28 ; inventaire visible des valeurs par défaut, validation V04/V05 |
| R08 dérive du produit/complexité | moyenne | élevée si toutes pistes P10 implémentées sans arbitrage | A12/A17/A20 ; privilégier extension et recette des chaînes |

Questions de validation (elles conditionnent le développement, pas une invitation à inventer) :
- V01 : DSI/DPO, propriétaire des référentiels, rôle du centre et autorisation de traitement/hébergement ; circuit du support et archivage public.
- V02 : effectifs, types/identifiants de parc, régimes et heures réels de garde ; correspondance des rôles et cumuls, accès lors des affectations multiples et anciennes.
- V03 : documents originaux d'armement, huit ambiguïtés JSON, qualification des contrôles critiques, fréquence et signatures/contre-signatures, responsables d'anomalies.
- V04 : référentiel officiel des emplois, permis, aptitudes, FMPA, dérogations, POJ par type, créneau/saison, absence et remplacement ; qui valide et à quelle date.
- V05 : délais de confirmation, règles de relance et budget/canaux ; limites d'information sur les écrans partagés.
- V06 : documents/papier réels de passation, registre/rapports, notes/consignes, circuit de validation et correction ; participation de plusieurs CIS à une intervention.
- V07 : formats réels d'exports AGATT, Systel, mySTART+, RH/paie ; fréquence et possibilités d'import, droit d'utilisation. Aucun endpoint ni schéma supposé.
- V08 : décompte SPV : natures, taux/arrondis et dates d'effet, validation et traitement des régularisations ; pas de rémunération automatique sans règles approuvées.
- V09 : priorités des outils P10.2bis, modèle de rapport d'activité, KPI et définitions, destinataires des exports.
- V10 : poste/mobiles/réseau réels, gestion des appareils partagés, conservation locale des brouillons, procédures dégradées, règles de reprise.
- V11 (v0.2) : inventaire réel des engins du CIS (dont VSAV HR, FPT SR, CCFM, VID), immatriculations et composition des équipages par type ; le FPT SR et le VID requièrent-ils des compétences propres (secours routier, interventions diverses) ?
- V12 (v0.2) : visibilité du dépôt GitHub (public aujourd'hui) et fournisseur SMS autorisé et budgété pour la Guyane.

## 9. Qualité : gates plutôt que notes fictives

| Domaine standard.md | Note actuelle | Preuve disponible / seuil de validation (mesures v0.2 à `0eaac11`) |
|---|---|---|
| Sécurité | NE | `check --deploy` sans alerte, `pip-audit` et `npm audit` sans vulnérabilité connue ; A02–A04 corrigés, A05 en branche ; ouverts : A06, A09, A10, A29, A30, A34 ; threat model et revue restent à faire |
| Performance | NE | régression mesurée : budget de requêtes dépassé sur 12 pages (A37) ; accueil chef 61 requêtes, prévisions 48–52 requêtes / 91–96 Ko ; temps local non représentatif ; p95 < 300 ms, mobile < 200 Ko, charge spec §18.2 à reproduire |
| Maintenabilité / architecture | NE | découpage pertinent ; vérifier frontières, transactions, référentiels et migrations |
| UX/UI et accessibilité | NE | templates/cockpit/composants présents ; pas de test réel ni audit visuel indépendant |
| Infrastructure / exploitation | NE | CI rétablie le 12/12 ; build Docker vert ; restauration, rollback, surveillance à prouver |
| SEO | NE / périmètre limité | middleware `X-Robots-Tag: noindex, nofollow` présent sur main ; contrôler absence d'indexation des pages privées |
| Qualité du code | NE | `ruff check` vert ; `ruff format` rouge sur 5 fichiers (A37) ; aucune migration manquante |
| Documentation | NE | spec, plan et README existants mais divergent par branche ; validation métier manquante |
| Tests | NE | 507 verts, 4 rouges, 1 ignoré ; couverture 92 % ; 2 tests dépendants de l'horloge (A26) ; pas d'E2E navigateur, a11y ni charge exécutés |

NE = non évalué numériquement. Le standard exige 95/100 dans les domaines critiques ; il est plus rigoureux de ne pas attribuer une note sans mesure. Les méthodes, jalons et preuves de sortie sont définis dans `requirements.md`, `design.md`, `tasks.md`. Ne pas abaisser la cible pour déclarer le projet terminé.

## 10. Conclusion et priorité d'exécution

**v0.2 — ordre recommandé.** (1) Remettre `main` au vert : formatage, régressions T14, tests dépendants de l'horloge (A37, A26) ; sans cela, aucune autre preuve ne tient. (2) Fusionner T39 (A05) une fois rebasée sur un `main` vert. (3) Traiter les P0 restants : stockage local (A06), secret de démo public (A34), référentiels communs (A09). (4) Avant la recette Matoury, obtenir le parc réel et les compositions d'équipage (A38), l'inventaire validé des règles par défaut (A27) et les huit réserves d'armement (A11). (5) Seulement ensuite : espace chef de garde (A32), alertes utiles (A33), corrections RH (A35), consignes, activité SPV. Le texte v0.1 ci-dessous reste valable.

Geler la référence `main`, établir la convergence des branches et produire les preuves de recette localement ou via CI rétablie ; corriger les quatre axes les plus sensibles (périmètre par action, hors ligne, contrôle d'éligibilité dans POJ, validation des données locales). Recetter les chaînes existantes avec les acteurs concernés. Compléter consignes, activité SPV, rapports, interopérabilité et industrialisation selon des exigences approuvées. Le dossier de spécifications fourni est exploitable pour organiser ces travaux, mais demeure provisoire jusqu'à l'examen exhaustif et à la validation terrain.

Aucun fichier applicatif n'a été modifié. v0.2 : les quatre documents sont versionnés dans `docs/specs/` sur une branche dédiée, sans changement de code. Les spécifications sont des livrables séparés. `plan.md` devra être synchronisé avec les IDs de tâches une fois la baseline et les arbitrages acceptés ; il n'est pas remplacé par une autre mémoire de projet.
