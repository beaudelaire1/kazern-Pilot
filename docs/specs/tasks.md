# KAZERN PILOT — Plan d'implémentation, de correction et de finalisation

Trait d'Union Studio · CIS Matoury · 12 décembre 2026 · v0.2 — plan recalé sur une passe d'exécution (tests, parcours démo, PDF)

> **v0.2.** Ajout de la **PARTIE 0 — État vérifié de l'existant** (inventaire par domaine des fonctions réellement opérationnelles à `0eaac11`). Statuts mis à jour avec preuve pour T03–T07, T12–T14, T22, T35, T39, T40, T55–T57. Tâches nouvelles T86–T106, rangées dans les parties existantes et marquées « (v0.2) ». Les IDs v0.1 sont inchangés. Références : audit v0.2 (A01–A38, V01–V12), requirements v0.2 (RF-01–30, RNF-01–17), design v0.2 (ADR-01–13).

Baseline : [main — 305597bd2930ee0ee3764c4751710d85e3ec5028](https://github.com/beaudelaire1/kazern-Pilot/tree/305597bd2930ee0ee3764c4751710d85e3ec5028). Références : [audit.md](audit.md) (A01–A25, validations V01–V10), [requirements.md](requirements.md) (RF-01–24, RNF-01–13), [design.md](design.md). `spec.md` et `plan.md` restent les références historiques du dépôt. Aucun changement de code pendant la phase de spécification.

## Convention et organisation du travail

- `[v]` : terminé et vérifié par preuve identifiable, sur le périmètre et la révision indiqués. Une vérification documentaire ne vaut pas recette logicielle.
- `[*]` : implémentation ou travail partiellement établi, reste de réalisation ou de validation ; le statut ne certifie pas le fonctionnement.
- `[-]` : action à implémenter, corriger ou améliorer, y compris vérification manquante.

v0.1 : aucune fonctionnalité applicative n'est marquée `[v]` à partir de sa seule présence dans Git : ni tests indépendants, ni navigateur, ni recette Matoury n'ont été exécutés pour cet audit. Les `[v]` de la partie I ne portent que sur des opérations d'investigation réalisées. La facturation GitHub Actions non réglée (précision du porteur le 12/12) explique le statut CI selon le porteur ; le journal des jobs est inaccessible. Cela n'est pas une anomalie logicielle constatée. Exécuter les contrôles localement si nécessaire. Les fonctions décrites par `plan.md` comme terminées demeurent historiquement déclarées telles ; le présent plan ajoute une gate de validation, ne supprime pas leurs traces.

Priorités P0 : blocage de mise en service (sécurité, intégrité, règles locales, qualité critique) ; P1 : livraison fonctionnelle et usage ; P2 : améliorations conditionnelles. Les responsables ci-dessous sont des rôles de travail proposés, non des personnes désignées : TUS-dev, TUS-UX, TUS-QA, TUS-ops, référent métier, DSI/DPO, service RH/paie. Les validations V désignent les questions métier de l'audit, pas des réponses acquises. Les dépendances numériques font référence aux IDs T ci-dessous. Les critères après « Acceptation » constituent les preuves de terminé ; le passage à `[v]` exige de consigner SHA, test/recette, date, résultat et validateur dans `plan.md`.

# PARTIE 0 — ÉTAT VÉRIFIÉ DE L'EXISTANT (v0.2, à `0eaac11`)

Règle de statut propre à cette partie. `[v]` : les tests du domaine passent à `0eaac11` **et** les écrans concernés répondent 200 pour les profils prévus sur la base de démonstration (audit § 2.3 et § 6.1), **et** aucun constat P0/P1 ouvert ne porte sur la fonction elle-même. Cela veut dire « vérifié techniquement », pas « accepté par Matoury » : la colonne « Règle locale » rappelle la validation métier qui reste due (gate G5). `[*]` : la fonction marche mais une réserve est ouverte (test rouge, constat, chaîne incomplète ou règle générique appliquée). `[-]` : absente ou non opérationnelle. Suite à `0eaac11` : 512 tests collectés, 507 verts, 4 rouges, 1 ignoré, couverture 92 %. Cette partie est un état, pas une liste de travaux : les actions sont dans les parties I à X.

## 1. Comptes, sécurité, organisation (tests : comptes 31, organisation 5, audit 1, parametrage 55 dont 1 rouge, core 75 dont 1 rouge)

- [v] **Connexion, double authentification TOTP, expiration de session par inactivité.** Tests `comptes` verts ; écrans de connexion et de vérification fonctionnels. Règle locale : durée d'inactivité (V01).
- [*] **Habilitations et périmètre par CIS.** A02–A04 corrigés (T12–T14), leurs tests verts ; réserves : +2 à +7 requêtes par page (A37), isolement purement applicatif (A30), référentiels communs modifiables par des rôles locaux (A09).
- [*] **Choix du centre courant.** Refus des centres hors périmètre (T14) ; `qui_est_qui_hors_centre` rouge, comportement à arbitrer (T88).
- [*] **Journal d'audit.** Écriture et consultation présentes ; immutabilité seulement applicative (A10).
- [*] **Organisation SDIS / groupement / CIS et référentiels de paramétrage.** CRUD générique avec archivage, écran `/parametrage/` 200 ; réserves A09, A14.
- [-] **Paramètres datés consultables et modifiables par le métier.** Modèle `Parametre` sans écran ; valeurs par défaut appliquées silencieusement (A27).

## 2. Personnel, RH, aptitude, formation (tests : personnel 35, rh 42, competences 9)

- [*] **Annuaire et fiche agent.** Coordonnées cloisonnées par agent (T12, tests verts), écran 200 ; réserves : liste tronquée à 300 sans pagination (A13).
- [*] **Absences, titres, engagements.** Ajout seulement : ni modification, ni annulation, ni fin anticipée (A35).
- [v] **Espace personnel de l'agent** (mes données, mes compétences, visite médicale et obligations, mes tenues, mon dossier). Écrans 200 pour tous les profils ; tests verts. Règle locale : obligations FMPA affichées (V04, voir A33).
- [*] **Visites médicales et aptitude.** Écrans du référent aptitude 200 ; l'entrée « Ressources humaines » de son menu redirige (302) ; séparation des détails médicaux à recetter (A21).
- [*] **Formations : sessions, calendrier, inscriptions, émargement, clôture.** Écrans 200, tests verts ; propagation clôture → compétence → éligibilité non prouvée de bout en bout (A18).
- [v] **Habillement.** Écrans et tests verts. Règle locale : dotations types (V02).
- [*] **Moteur d'éligibilité.** Tests verts ; compétences, heures FMPA et postes issus d'un référentiel générique non validé (A24, A38).

## 3. Gardes, confirmations, POJ (tests : planning 71, notifications 10)

- [*] **Génération, affectation, publication, échanges, disponibilités et plages.** Tests verts, écrans 200 ; repos, plafond, équité, fériés, date limite appliqués depuis des valeurs par défaut non validées (A27).
- [*] **Confirmations et relances.** Écran 200 (29 en attente sur la démo) ; délai J-5 et relance H-6 par défaut (A27, V05) ; repli SMS non opérationnel (A29).
- [*] **Prévisions POJ.** Écran 200 (48–52 requêtes, 91–96 Ko) ; dérogation qui masque une inéligibilité (A07), jours non planifiés (A08), parc et équipages non réels (A38).
- [*] **Notifications courriel et push.** Tests verts ; push à chiffrement maison non éprouvé contre des services réels, SMS console seulement (A29).

## 4. Parc, armement, vérifications (tests : materiel 61 dont 1 rouge, verifications 33 dont 1 rouge)

- [*] **Parc, arborescence d'armement, différentiel type/engin.** Écrans 200 ; `test_requetes_bornees` rouge (A37) ; données d'armement non validées (A11, provenance de pages erronée, § 5.1 de l'audit).
- [*] **Saisie des vérifications, signature, synchronisation.** Tests verts sauf un test dépendant de l'heure (A26) ; rejeu hors périmètre corrigé sur la branche G1 seulement (A05, T39) ; stockage local non isolé (A06).
- [*] **Stocks, anomalies, péremptions.** Écrans 200, tests verts ; cycle de réassort et responsabilités à valider (V03).

## 5. Registre, rapports, documents (tests : registre 20, documents 33)

- [*] **Saisie d'intervention, rapports par engin, validation et correction versionnée, PDF.** Tests verts (un test dépendant de l'heure, A26) ; natures codées en dur (A28).
- [*] **Main courante, passation, kiosque.** Écrans 200 ; « Tous confirmés » sans demande émise (A19) ; aucune entrée « Garde du jour » (A32).
- [v] **Documents : versions, diffusion, accusés de lecture, relances.** Écran 200 pour tous les profils, tests verts. Règle locale : circuit de validation (V06).
- [-] **Consignes de service datées et ciblées.** Non couvertes (A17, P9.3).

## 6. Pilotage, statistiques, échanges (tests : statistiques 15, echanges 16)

- [*] **Cockpit du chef de centre.** Écran 200, 61 requêtes (budget 54, A37) ; alertes peu discriminantes (A33).
- [*] **Accueil des autres profils.** Blocs chef de garde centrés sur le poste tenu (A32) ; aucun bloc référent formation, encadrement, admin.
- [v] **Statistiques : graphiques, filtres, export XLSX par graphique.** Écran 200, tests verts. Règle locale : définitions des KPI (V09).
- [*] **Imports Excel personnel, compétences, articles ; exports.** Tests verts (format `ruff` rouge sur 2 fichiers, A37) ; engins, historique de gardes et réversibilité complète absents (A16).
- [-] **Activité SPV mensuelle et rapport d'activité complet.** Absents (P9.4, A20).

## 7. Transverse

- [*] **Qualité.** `ruff check` vert, `ruff format` rouge (5 fichiers), migrations à jour, couverture 92 %, 4 tests rouges (A26, A37).
- [v] **Dépendances et configuration de déploiement.** `pip-audit` et `npm audit` sans vulnérabilité connue ; `check --deploy` sans alerte ; build Docker vert en CI.
- [*] **CI.** Rétablie le 12/12 ; job `tests` rouge à l'étape Lint (A37).
- [-] **E2E navigateur, accessibilité, charge, restauration.** Non exécutés (A22, A23).

# PARTIE I — BASELINE, AUDIT COMPLET ET CADRAGE

## 1. Référence du dépôt et preuves

- [v] **T01 (P0) — Inventorier et comparer les branches visibles.** Preuve : arbres récursifs non tronqués (574 entrées sur `main`, 355 sur la branche Claude) et divergence 32/1, SHA dans audit §2. Opération documentaire uniquement.
- [v] **T02 (P0) — Identifier le cahier des charges, la mémoire et le référentiel d'armement.** Preuve : `spec.md`, `plan.md`, fichiers standards joints, JSON Matoury sur les deux révisions. Absence de PDF dans les arbres et absence de résultat pertinent dans les fichiers recherchés documentées ; fidélité du JSON non vérifiée.
- [v] **T03 (P0) — Consulter le statut CI des révisions.** Preuve : run 48914314377 sur `main`, deux jobs en échec, logs non récupérables ; aucun run push/PR retourné pour la branche Claude. Cause de facturation précisée par le porteur ; ne pas diagnostiquer le code à partir du statut. **v0.2 :** CI rétablie le 12/12 vers 05:00 UTC ; run 48934583643 sur `0eaac11` : `tests` rouge à l'étape Lint (cause logicielle : `ruff format`), `docker` vert.
- [*] **T04 (P0, RF-01) — Désigner la baseline canonique et résoudre la divergence.** TUS-dev, dépend T01. Comparer les diffs depuis l'ancêtre commun, en particulier le commit armement et la provenance du JSON déplacé ; identifier les changements exclusifs utiles. Acceptation : choix de branche consigné, arbre de référence et stratégie de convergence non destructive ; aucune perte de changements ni fusion automatique. Aligner la branche par défaut et la politique CI uniquement après accord. **v0.2 :** PR #3 fusionnée, branche par défaut = `main` (`0eaac11`). Reste : consigner le choix dans `plan.md` et confirmer qu'aucun changement de la branche Claude n'a été perdu (le commit restant portait le JSON déjà présent sur `main`).
- [*] **T05 (P0, RNF-10/13) — Achever la revue exhaustive.** TUS-dev/QA, dépend T04. Checkout isolé ; inventorier tous les fichiers, lire migrations, modèles, vues, services, sélecteurs, templates, CSS/JS, tests, configuration et commandes ; cartographier routes/permissions/actions/transactions et référentiels ; inspecter captures et dépendances. Acceptation : matrice fichier/domaine/revu/preuve, éléments exclus et raison ; constats A actualisés sans extrapolation. **v0.2 :** revue complétée sur les zones des constats A26–A38 ; la matrice fichier/domaine exhaustive reste à produire.
- [*] **T06 (P0, RNF-10) — Rejouer la campagne technique de référence.** TUS-QA, dépend T04. Utiliser PostgreSQL 16 et config de recette, installer dépendances, compiler CSS, lint/format, migrations, tests avec couverture, check deploy, build Docker et audits dépendances. CI hébergée ou commandes locales équivalentes. Acceptation : résultats réels, SHA et versions, logs et artefacts conservés, erreurs reproduites et classées ; distinction avec les 292 tests/91 % historiques de `plan.md`. **v0.2 :** campagne rejouée sur `305597b`, `0eaac11` et `d1ae33c` : lint, format, migrations, `check --deploy`, CSS, `npm audit`, `pip-audit`, tests et couverture (audit § 2.3). Reste : exécuter `scripts/recette_locale.sh` tel quel, conserver logs et artefacts avec le SHA.
- [*] **T07 (P0, RNF-12) — Obtenir les originaux et la réalité métier Matoury.** Référents/DSI, dépend T02. Recueillir PDF d'armement, exemples anonymisés de feuilles de garde, passation, rapports, règles de qualification, horaires, seuils et processus ; inventaire AGATT/Excel/Systel. Acceptation : sources datées, responsables de validation, V01–V10 instruits ; toute règle non disponible explicitement bloquée ou reportée, aucune valeur supposée. **v0.2 :** `fiche_armement_type.pdf` (12 pages) obtenu et lu, carte des pages établie (audit § 5.1). Restent : référent désigné, feuilles de garde, passation, rapports, règles, inventaire du parc réel (V11).
- [-] **T08 (P0, RNF-13) — Maintenir `plan.md` comme mémoire opérationnelle.** TUS-dev/QA, dépend T04–T07. Réconcilier P1–P10/B, anciennes décisions, constats A et IDs RF/RNF/T ; conserver historique et mesures antérieures. Acceptation : liens entre exigence, tâche, preuve, risque et décision ; statut révisé après chaque lot, pas d'effacement des anciennes validations.

## 2. Cadre d'acceptation et limites

- [-] **T09 (P0, RNF-02) — Valider mandat, responsabilités et données.** DSI/DPO/métier, V01–V02. Identifier responsable du traitement, délégations, sous-traitance, finalités, hébergement, règles de rétention, accès support et classification du dépôt public ; fixer les modalités de recette avec données synthétiques/anonymisées. Acceptation : autorisation écrite avant donnée réelle, conditions de traitement et liste de points ouverts.
- [-] **T10 (P1, RF-18/24) — Prioriser le périmètre au-delà du socle.** Métier/TUS-UX, V09, dépend T07. Confirmer les outils P10.2bis, distinguer obligatoire, amélioration et option ; expliciter les usages exclus (dispatch, temps réel Systel, dossier médical, paie autonome). Acceptation : priorisation approuvée avec scénarios, dénominateurs et indicateurs ; aucune fonctionnalité ajoutée pour elle-même.

## 3. Remise au vert de `main` (v0.2)

- [*] **T86 (P0, RNF-15, A37) — Formater les 5 fichiers signalés par `ruff format`.** TUS-dev, aucune dépendance. Commit isolé, sans changement de logique. Acceptation : `ruff format --check .` vert sur `main` ; étape Lint du job CI verte. **Fait (local) :** commit `82beea2` ; `ruff format --check` vert. `[v]` quand la CI le confirme sur `main`.
- [*] **T87 (P0, RNF-15, A37, ADR-12) — Corriger les régressions de requêtes introduites par T14.** TUS-dev, dépend T86. Mémoïser les habilitations sur l'objet utilisateur de la requête, invalidé par `oublier_cache` ; garder les filtres T14. Acceptation : `test_budget_de_requetes_des_pages_courantes` et `test_requetes_bornees` verts **sans relever les budgets** ; tests T14 verts ; test ajouté : révocation dans la même requête prise en compte. **Fait (local) :** `059d949`, `c10a70d` (habilitations et CIS accessibles mémoïsés par requête) ; budgets inchangés et verts, y compris de nuit après fusion T39 ; 3 tests ajoutés.
- [*] **T88 (P0, A37) — Arbitrer « Qui est qui » d'un autre centre.** Porteur du projet puis TUS-dev, dépend T86. Choisir 403 (cohérent T14, recommandé) ou repli sur son centre (design § 7.1) ; aligner le test ou la vue. Acceptation : décision consignée dans `plan.md`, `test_qui_est_qui_hors_centre` vert. **Fait (local) :** 403 retenu, cohérent avec le complément T13/T14 de `plan.md` ; test aligné (`595e247`).
- [*] **T89 (P0, RNF-14, A26, ADR-11) — Rendre les tests indépendants de l'heure.** TUS-dev/QA, dépend T86. Fixture `horloge` ; corriger `test_synchro_par_http_et_perimetre` et `test_saisie_en_heures_passe_minuit` ; faire passer `planning/selectors.py:239` par `timezone.localdate()`. Acceptation : suite verte aux six instants de RNF-14, preuve consignée. **Fait (local) :** `57ce38e` ; suite verte aux 7 instants de RNF-14 (dont réel), 514 tests.
- [-] **T90 (P0, RNF-15) — Protéger `main`.** Porteur/TUS-ops, dépend T86–T89. Règle de branche : job `tests` et `docker` obligatoires avant fusion. Acceptation : une PR rouge ne peut pas être fusionnée ; `main` vert sur deux commits consécutifs.

# PARTIE II — SOCLE, IDENTITÉ, SÉCURITÉ ET HISTORIQUE

## 1. Organisation, périmètres et comptes

- [*] **T11 (P0, RF-01/02/23) — Socle SDIS/groupement/CIS et habilitations.** Existant : `organisation/models.py`, `comptes/models.py`, `perimetre.py`, tests de sécurité. Dépend T05/T06. Acceptation : instance explicitement bornée à un SDIS, centre actif et période autorisée ; cas un/deux CIS, groupement, absence de rôle, utilisateur inactif, aucune fuite de données.
- [*] **T12 (P0, RF-02, A02) — Corriger le droit de voir les coordonnées de l'annuaire.** TUS-dev, dépend T11. Calculer par agent et périmètre, pas `voir_coordonnees` global ; appliquer même règle au fragment HTMX, fiche et PDF/export. Acceptation : chef A + agent B ne voit pas le téléphone d'un agent B sans habilitation adéquate ; test positif A et test négatif B, cas agent lui-même validé. **v0.2 :** corrigé sur `main` (`e6b5516`) ; 7 tests `test_cloisonnement.py` verts. Passe à `[v]` quand `main` est vert (T86–T89) et la preuve consignée.
- [*] **T13 (P0, RF-02/05, A03) — Dissocier consultation personnelle et gestion RH.** TUS-dev, dépend T11, V02. Corriger `peut_gerer` et les services concernés ; cartographier les écritures personnelles autorisées. Acceptation : rôle RH dans A ne confère pas d'écriture sur sa fiche rattachée uniquement à B, ni aptitude/document/affectation non autorisés ; scénario de déclaration d'absence personnelle légitime conservé. **v0.2 :** corrigé sur `main` (`e6b5516`) ; tests verts. Même condition que T12 pour `[v]`.
- [*] **T14 (P0, RF-02, A04) — Borner centre de travail et historique.** TUS-dev, dépend T11. Revoir `choisir_cis`, `_cis_par_defaut`, `planning._cis`, sélecteurs, cache d'habilitations et fonctions de lecture de vérifications. Acceptation : affectation future/terminée, centre fermé, changement de rôle et identifiant explicite hors périmètre ; aucune mutation dans un centre de repli silencieux ; accès historique uniquement approuvé. **v0.2 :** corrigé sur `main` (`2f13a5a`, `0ad9b2c`) ; 7 tests `test_perimetre_courant.py` verts ; effets de bord : trois tests rouges (T87, T88).
- [-] **T15 (P0, RF-02/23, A09) — Séparer droits sur référentiel SDIS et droits locaux.** TUS-dev/métier, dépend T11, V01–V03. Cartographier `parametrage`, arborescence, compétences, imports, administration. Acceptation : modification d'un type commun depuis A interdite sans délégation ; surcharge locale autorisée n'affecte pas B ; opérations communes journalisées et impact affiché.
- [*] **T16 (P0, RF-03) — Cycle de vie identité, invitation, TOTP, sessions et inactivité.** Existant : `comptes`, `personnel/tasks.py`, tests de connexion, sécurité et inactivité. Recetter invitation consommée sous concurrence, activation, rôles sensibles, changement de mot de passe, anti-bruteforce, 2FA, expiration et révocation, fin d'engagement, récupération de compte par procédure approuvée. Acceptation : tous cas négatifs/positifs rejoués, aucune session privilégiée sans 2FA requise ; pas de compte de démo exposé en production.
- [-] **T17 (P0, RF-03/21) — Sécuriser l'attribution des comptes importés.** TUS-dev, dépend T16/T09. Examiner `echanges.imports.envoyer_identifiants` et l'émission des mots de passe provisoires ; réutiliser invitation à usage unique ou procédure validée. Acceptation : identifiants jamais consignés dans logs/exports, activation à usage unique, aucun privilège généré sans mapping approuvé, réimport ne réinitialise pas les comptes arbitrairement.

## 2. Audit et données sensibles

- [*] **T18 (P0, RF-04, A10) — Durcir le journal d'audit.** TUS-dev/QA, dépend T05/T09. Vérifier tous les chemins `journaliser`, opérations bulk, accès DB, admin, corrélation, avant/après, lectures sensibles et exports ; distinguer rétention approuvée de l'édition non autorisée. Acceptation : tests de mutation/suppression refusées pour l'acteur applicatif, actions sensibles tracées, aucune donnée médicale/secrète en clair inutile ; limites DBA explicites.
- [-] **T19 (P0, RNF-01/02, A21) — Inventorier actifs et menaces, puis appliquer les mesures de confidentialité.** TUS-dev/DSI/DPO, dépend T09/T11. Revue des projections aptitude, fichiers, signature, géolocalisation, exports, cache, backups, logs et accès support. Vérifier contrôle CSRF/CSP, upload, MIME, tailles, chiffrage et rotation, secrets, dépendances, rétention. Acceptation : modèle de menaces et tests négatifs par frontière ; procédures approuvées ; pas de données réelles non autorisées ni donnée nominative accessible au support par défaut.
- [-] **T20 (P0, RNF-01/03/10) — Construire la matrice systématique d'étanchéité.** TUS-QA, dépend T12–T19. Toutes routes de lecture/écriture, HTMX, PDF, fichiers/photos, exports, imports, commandes/jobs et admin ; rôles simples/cumulés, A/B, anciens membres, droits révoqués. Acceptation : matrice explicite avec résultats et tests automatiques de chaque opération sensible, aucun contournement par UUID, identifiant ou session.

- [-] **T97 (P1, RNF-17, A30, ADR-10) — Décider de la Row-Level Security.** TUS-dev/DSI, dépend T20, V01. Chiffrer la RLS (rôle DB, variable de session, migrations) et la comparer à la matrice applicative. Acceptation : ADR-10 signée avant l'ouverture d'un second centre ; si RLS retenue, tâche d'implémentation créée avec test sans filtre applicatif.

# PARTIE III — PERSONNEL, RH, APTITUDE ET FORMATION

## 1. Annuaire et gestion du dossier

- [*] **T21 (P1, RF-05, A13) — Finaliser l'annuaire et la fiche agent.** TUS-UX/dev, dépend T12–T14. Préserver les cartes actuelles et ajouter bascule tableau si utile, recherche HTMX, filtres grade/équipe/statut/compétence/CIS, pagination serveur, états actifs calculés à date, fonctions autorisées, export respectant les mêmes projections. Acceptation : >300 agents accessibles sans troncature silencieuse ; filtre et pagination stables, permissions ligne par ligne, ergonomie mobile/clavier.
- [*] **T22 (P1, RF-05) — Compléter les cycles de vie RH.** TUS-dev/métier, dépend T13, V02. Inventorier création/modification, affectation principale/secondaire, grade, titre, engagement, absence, documents, rectification et sortie ; terminer les opérations de correction, fin, archive, réactivation qui manquent. Acceptation : chaque objet a une action explicite selon état, les liens historiques et calculs publiés restent intacts, écriture concurrente et dates incohérentes refusées ou arbitrées. **v0.2 :** absences, titres et engagements n'ont qu'une action « ajouter » (A35) ; voir T104.
- [*] **T23 (P0, RF-06, A18/A21) — Recetter aptitude, visite et échéances.** TUS-dev/QA et référent aptitude, dépend T19/V04. Distinguer visite administrative et décision ; corrections datées, contrôle des droits et notifications sans détail sensible ; vérifier date d'effet, expiration et restriction admissible. Acceptation : tests de non-divulgation agent A/B et RH/SSSM, décision future non utilisée prématurément, propagation au moteur d'éligibilité et échéances sans doublon.

- [-] **T104 (P1, RF-29, A35) — Corriger, annuler ou terminer une absence, un titre, un engagement.** TUS-dev, dépend T13/T22, V02. Formulaires de modification et d'annulation motivée, historique conservé, recalcul planning/prévisions. Acceptation : CA-29.

## 2. Compétences, formation, habillement

- [*] **T24 (P0, RF-07/09, A24) — Valider les référentiels de qualification.** Référent formation/TUS-dev, dépend T07/V04. Revoir `organisation/referentiels.py`, titres, postes, durées et FMPA ; protéger les règles approuvées du réexécutable `initialiser_referentiels`. Acceptation : tableau règle/source/date/validation, démonstration isolée ; aucune compétence/périodicité/grade présumé applicable à Matoury ; réinitialisation ne détruit pas les choix validés.
- [*] **T25 (P1, RF-07) — Recetter formation du catalogue à l'éligibilité.** TUS-dev/formation, dépend T24. Scénarios session, inscriptions, désinscription, planning séances, émargement, clôture, annulation/report, corrections et maintien ; réunir les chemins `rh` et `competences`. Acceptation : clôture comptabilisée une fois, correction justifiée, absence/conflit visibles, obligations recalculées, pas de double saisie entre formation et fiche.
- [*] **T26 (P1, RF-08) — Finaliser habillement et dossier numérique.** TUS-dev/RH, dépend T19/T22, V02/V09. Recetter demandes, tailles, dotations, stock, étapes de remise/retour, dossiers, pièces, rapports ; identifier et compléter opérations manquantes sans supposer de nouvelles étapes. Acceptation : stock cohérent après traitement, historique et justificatifs protégés, état lisible par l'agent, tests accès direct pièce jointe.

# PARTIE IV — GARDES, CONFIRMATIONS ET POJ

## 1. Programmation et disponibilités

- [*] **T27 (P0, RF-09) — Recetter règles et génération de garde.** TUS-dev/QA, dépend T11/T24, V04. Configurer modèles, équipes, cycles, créneaux, règles datées ; tester génération déterministe, prévisualisation, validation, affectations manuelles, heures et chevauchement PostgreSQL, fin de mois et créneau nocturne. Acceptation : aucun agent non éligible affecté, aucune double affectation même inter-CIS, dérogations uniquement sur règles approuvées, résultats reproductibles.
- [*] **T28 (P1, RF-09/10) — Terminer publication et échanges.** TUS-dev/métier, dépend T27, V04/V05. Revoir brouillon/publication/verrouillage, modification après publication, transfert, échanges et remplacements, confirmation de l'agent et notification ; exports PDF/ICS révoquables. Acceptation : contrôle de la règle de publication sous POJ approuvée, changement tracé, ancien titulaire notifié, aucune fuite de calendrier, historique cohérent.
- [*] **T29 (P1, RF-10) — Recetter disponibilités SPV et plages.** TUS-UX/dev, dépend T27, V04. Vérifier créneaux, garde/astreinte, plages libres, copie semaine, clôture, conflits et affectations multi-CIS. Acceptation : mobile rapide, dates locales, validation des recouvrements, changement de période sans perte, aucune confusion avec disponibilité temps réel mySTART+.
- [*] **T30 (P1, RF-10/22) — Confirmer, décliner, relancer et remplacer.** TUS-dev/QA, dépend T28/T29, V05. Recetter règle J-5/J-1 documentée dans plan D7 (valider Matoury), lien à usage unique, réponse en application, refus et candidats, replanification, relance manuelle, canaux. Acceptation : double clic/rejeu sans double effet, refus libère uniquement ce qui est autorisé, confirmation non demandée distincte d'acceptée, candidature de remplacement réévaluée.

- [v] **T107 (P0, RF-31, ADR-14) — Une compétence supérieure vaut ses prérequis.** TUS-dev, demande du porteur du 12/12. `etat_competence` : couverture par la fermeture des prérequis d'une compétence détenue valide ; un prérequis non détenu ne suspend plus la compétence supérieure. Acceptation : CA-31a à CA-31d, tests unitaires du moteur et test de la liste des candidats. **Fait :** `e3de9c8`.
- [v] **T108 (P1, RF-32) — Motif d'aptitude daté et juste.** TUS-dev, dépend T107. « aptitude valable jusqu'au … (visite à renouveler) » si l'échéance tombe pendant ou avant la fin de la garde ; « expirée » seulement si elle est passée. Acceptation : CA-32. **Fait :** `e3de9c8`, `f274276` (motifs en clair, candidats dépliés).

## 2. Prévisions POJ et données datées

- [-] **T31 (P0, RF-11, A07) — Corriger le contournement d'éligibilité de `previsions.prevoir`.** TUS-dev, dépend T24/T27. Recalculer systématiquement aptitude, absence, compétence et titres malgré une justification de repos/plafond antérieure. Acceptation : agent initialement affecté avec dérogation autorisée puis inapte/absent/compétence expirée n'est plus compté comme éligible ; motif et impact visibles ; dérogation valide de planning reste traitée conformément à V04.
- [-] **T32 (P0, RF-11/23, A08/A25) — Fiabiliser objectifs POJ à date.** TUS-dev, dépend T27, V04. Vérifier masques jour/mois, priorité spécifique/générique, chevauchements, activation concurrente et version des règles ; distinguer jours non planifiés/non paramétrés. Acceptation : impossibilité de créer deux objectifs incompatibles sous concurrence, résultats historiques stables, jour sans créneau n'est pas couvert, manque de véhicule ou poste visible.
- [*] **T33 (P1, RF-11) — Recetter prévision, carte de chaleur et alertes.** TUS-dev/UX, dépend T31/T32, V04. Conserver `previsions.py`, `couverture_poj`, cockpit et frise ; vérifier prévision des brouillons distinguée du publié, effectif vs postes, indisponibilité technique datée et horizon approuvé. Acceptation : données cohérentes entre créneau/cockpit/rapport, alerte non dupliquée, aucun état vert trompeur, tests de changement de règle et d'absence.
- [-] **T34 (P2, RF-11/24) — Étudier simulation « et si » et prévisions consolidées.** Métier, dépend T33/V09. Sans mutation du planning, comparer scénarios seulement si besoin validé. Acceptation : décision documentée de développer ou reporter ; si retenu, aucune écriture, résultats explicables et portée autorisée.

## 3. Garde du jour (demande du porteur du 12/12)

- [v] **T111 (P1, RF-35, design § 8.5) — Le chef de garde ajuste la garde du jour.** TUS-dev/UX, dépend T107. Modèle `IndisponibiliteGarde` (migration additive), services `planning/garde_du_jour.py`, actions sur la feuille de garde du jour (ajouter, retirer, indisponible / disponible), kiosque et couverture du jour. Acceptation : CA-35a à CA-35d, tests de service et de vues (droits, garde passée, autre centre, notification, journal). **Fait :** `e7da4ee`, 6 tests (`test_garde_du_jour.py`) ; réserve V-RF35.
- [v] **T113 (P1, RF-37) — Disponibilité tardive, même le jour même.** `services.controler_saisie` ; boutons et plages actifs pour ce qui n'est pas terminé. Acceptation : CA-37a à CA-37c, tests `test_plages.py`.
- [v] **T114 (P1, RF-38) — Disponibilités du centre.** `selectors.disponibles_du_mois`, vue `planning:disponibilites_centre`, onglet cadre. Acceptation : CA-38a à CA-38c, tests `test_disponibilites_centre.py`.

# PARTIE V — PARC, ARMEMENT, STOCKS ET VÉRIFICATIONS

## 1. Référentiels Matoury et armement par engin

- [*] **T35 (P0, RF-12/13, A11) — Valider les huit réserves A1–A8 de la transcription.** Référent matériel, dépend T07/V03. Contrôler avec PDF originaux chaque page, contenant, ligne, quantité, contrôle, date et alias VSAV HR/FPT SR/CCFM/VID ; compléter fiche conducteur CCFM si fournie, ne pas inventer ce qui manque. Acceptation : correspondance source→arbre, écarts et corrections approuvés, aucune hypothèse publiée comme référence certifiée. **v0.2 :** les huit réserves sont confirmées présentes dans le PDF original (ce ne sont pas des erreurs de transcription) ; reste l'arbitrage terrain par le référent (V03).
- [*] **T36 (P0, RF-12) — Recetter chargement et version d'armement.** TUS-dev, dépend T15/T35. Conserver `materiel/armement.py`, JSON et `charger_armement_type`; effectuer un import à blanc en recette puis comparer, rejouer, vérifier générateur des brouillons. Acceptation : pas de doublon, lignes à quantité 0 distinctes, contrôles sans quantité, compte rendu des écarts, génération des parties compatible avec les types ; pas de mutation des engins B par un chef A.
- [*] **T37 (P1, RF-12/23) — Recetter l'arbre et le différentiel type/engin.** TUS-dev/UX, dépend T36. Ajouter, renommer, déplacer, rechercher, quantité en ligne HTMX, suppression/archivage, ordre et repli clavier, surcharge, aperçu et application au parc autorisé. Acceptation : exemple 25→30 documenté par plan seulement après validation du besoin ; journal avant/après, erreur/annulation sans mutation, différentiel préserve les exceptions autorisées, aucune modification des fiches signées.
- [*] **T38 (P1, RF-12/14) — Terminer cycles de vie du parc.** TUS-dev/matériel, dépend T15/T35, V03. Création, modification, réforme, disponibilité technique, retour prévu, historique, compteurs, échéances et pièces ; contrôler impact sur POJ. Acceptation : dates cohérentes, motif et acteur, absence d'écrasement d'historique, disponibilité technique jamais présentée comme disponibilité instantanée Systel.

- [-] **T101 (P1, RF-30, A38) — Aligner le parc de recette et l'armement en personnels sur le réel.** Référent/TUS-dev, dépend T07, V11. Obtenir l'inventaire des engins et les compositions validées ; créer le jeu « recette Matoury » ; signaler au POJ les types sans composition validée. Acceptation : CA-30a, CA-30b ; aucune composition déduite des fiches de matériel.
- [-] **T102 (P1, RF-12 CA-12a bis) — Corriger la provenance des pages dans le JSON d'armement.** TUS-dev, dépend T35. VSAV : pages 1, 2, 3 (10 en doublon) ; VSAV HR : 9 ; décider où conserver le PDF original (V12). Acceptation : JSON corrigé, rechargement à blanc sans changement de lignes, provenance relue par le référent.

- [v] **T109 (P1, RF-33) — Modifier les postes d'armement en personnel depuis le type d'engin.** TUS-dev, demande du porteur. Postes listés sur la fiche du type avec modification, ajout, suppression ; référentiel « Postes » ouvert aux rôles de parc. Acceptation : CA-33. **Fait :** `477c6e6`.
- [v] **T110 (P1, RF-34) — Armement matériel par défaut issu des fiches.** TUS-dev, dépend T102 pour la provenance. Import appelé par `initialiser_referentiels` et action « Charger les fiches d'armement » sur l'écran du parc. Acceptation : CA-34a, CA-34b ; réserves A1–A8 toujours signalées. **Fait :** `fdae8e3`.

## 2. Sécurité et fiabilité des vérifications

- [*] **T39 (P0, RF-13, A05) — Autoriser avant tout retour idempotent.** TUS-dev, dépend T20. Dans `verifications.services.synchroniser`, borner le rejeu de `saisie_uid` et les conflits à l'acteur/objet autorisé, valider le type/CIS/SDIS/partie/version du gabarit pour saisie ponctuelle ; distinguer même clé même contenu et conflit. Acceptation : rejeu hors CIS ou auteur non autorisé ne révèle ni URL ni nombre de non-conformités ; combinaison gabarit/engin invalide refusée ; rejeu légitime exact sans effet supplémentaire. **v0.2 :** implémenté sur `tus/g1-synchronisation-verifications` (`44d6c32`, `d1ae33c`), tests T39 verts, non fusionné ; voir T91.
- [-] **T40 (P0, RF-13, A06) — Isoler stockage et cache hors ligne.** TUS-dev/UX, dépend T19/T39, V10. Revoir service worker, `kazern.js` et `verification.js`; partitions compte/CIS, purge contrôlée, quotas et reprise, expiration/révocation ; ne jamais synchroniser la file d'A sous session B. Acceptation : scénario A→déconnexion/expiration→B hors ligne et en ligne, aucune donnée d'A accessible ni envoyée par B, saisie non envoyée récupérable selon procédure, quota saturé explicitement signalé. **v0.2 :** conception retenue ADR-13 (IndexedDB partitionnée par compte et centre, purge à la déconnexion) ; acceptation complétée par CA-13e.
- [-] **T41 (P0, RF-13) — Formaliser l'autorisation différée des fiches.** TUS-dev/métier, dépend T39/T40, V02/V10. Traiter changement de garde, droits retirés, version publiée remplacée, photo/signature invalide, date et taille non conformes. Acceptation : tests sur coupure couvrant relève et expiration ; règle validée de reprise/arbitrage, signature locale jamais assimilée à la réception serveur ; aucune attribution rétroactive sur seule déclaration client.
- [*] **T42 (P1, RF-13) — Recetter gabarits, planification et saisie par partie.** TUS-dev/UX, dépend T35–T41. Conception, version publiée, affectation à agent qualifié, choix d'engin, conducteur/équipier, fiche du jour/ponctuelle/après intervention, signature, conflit, arbitrage et relance. Acceptation : parcours terrain avec réseau faible, sauvegarde durable, deux téléphones en concurrence, validation version et attendus, fiche signée non modifiée, anomalie créée une seule fois.

- [*] **T91 (P0, RF-13, A05) — Fusionner T39 sur un `main` vert.** TUS-dev, dépend T39 et T86–T89. Rebaser `tus/g1-synchronisation-verifications`, formater ses 3 fichiers, rejouer la suite. Acceptation : PR verte, tests T39 verts, aucun test rouge hérité. **Fait (local) :** fusion `2be3d05` + format `3d47f94` ; 527 verts à l'heure réelle et à 00:30. Reste : pousser et faire valider par la CI.

## 3. Inventaire, anomalies et maintenance

- [*] **T43 (P1, RF-14) — Recetter mouvements, lots, sérialisation et péremptions.** TUS-dev/QA, dépend T36/T38. Tester entrées/sorties/transferts/ajustements, stock insuffisant selon politique V03, seuils et lots, mouvements simultanés et rejoués. Acceptation : état de stock = mouvements valides, aucune sortie double, anomalies et alertes dédupliquées, cohérence article/emplacement/CIS ; correction traçable et pas de suppression des mouvements historiques.
- [*] **T44 (P1, RF-14) — Achever le cycle des anomalies.** TUS-dev/métier, dépend T42/T43. De la vérification/rapport/stock à création, affectation, traitement, proposition d'indisponibilité, résolution et clôture ; réouverture/correction selon besoin. Acceptation : chaque anomalie ouverte a responsable/état, preuve de résolution, notification et date ; aucune décision opérationnelle envoyée automatiquement à Systel.
- [-] **T45 (P2, RF-24) — Arbitrer logistique étendue P10.2bis.** Métier, dépend T44/V09. Demandes groupement, réassort, contrôles périodiques et bâtiment : inventorier pratiques ; réutiliser anomalies/échéances/documents si suffisant. Acceptation : décision par besoin réel, pas de périodicité inventée, critères de suivi si développement approuvé.

# PARTIE VI — REGISTRE, RAPPORTS, DOCUMENTS ET COMMUNICATION

## 1. Registre, rapports et passation

- [*] **T46 (P1, RF-15, A15) — Recetter l'enregistrement a posteriori.** TUS-dev/métier, dépend T27/V06/V07. Saisie et préremplissage, numéro source, dates traversant minuit, association engins/personnels, correction d'une erreur de saisie, filtre et historique. Acceptation : numéro dupliqué traité selon cardinalité Systel confirmée, données temporelles cohérentes, aucun objet inter-CIS introduit par formulaire, trace unique en main courante.
- [*] **T47 (P1, RF-15) — Recetter rédaction, validation et corrections des rapports.** TUS-dev/QA, dépend T43/T46. Rapports par engin, victimes minimisées, PDF, retour pour correction, verrouillage, correction versionnée, effets stock. Acceptation : accès chef d'agrès limité aux engagements autorisés, validation concurrente sans double consommation, ajustement stock exact après correction, ancienne version consultable par rôle autorisé.
- [*] **T48 (P1, RF-16) — Recetter garde du jour, main courante et passation.** TUS-dev/UX, dépend T28/T44/T46, V06. Lecture du planning publié, trace chronologique, événements rectificatifs, points transmis, état du parc et réception de la garde suivante. Acceptation : événements non réécrits silencieusement, passation et réception identifiées, informations sensibles minimisées, feuille de garde hors ligne recettée.
- [-] **T49 (P1, RF-16, A19) — Corriger les confirmations du kiosque.** TUS-dev, dépend T30/T48. Revoir `core.kiosque.ProchaineGarde.etat` et dénominateur des affectations concernées ; distinguer demandes non émises et réponses. Acceptation : zéro demande n'affiche jamais « Tous confirmés » ; cas partiel, refus, attente, complet et planning non publié testés ; horodatage de fraîcheur visible.
- [*] **T50 (P1, RF-16) — Sécuriser la recette kiosque.** TUS-dev/ops, dépend T40/T49, V10. Vérifier lecture seule, informations affichables, renouvellement session et poste partagé. Respecter B9 (compte TV dédié reporté) : ne pas créer un accès permanent sans arbitrage. Acceptation : session et données limitées à l'usage approuvé, aucune information confidentielle, validation DSI avant écran réel.

- [-] **T94 (P1, RF-26, A28) — Faire valider les natures d'intervention.** Référent/TUS-dev, dépend T07, V06/V07. Recueillir la typologie SDIS 973 et la correspondance Systel ; décider référentiel ou énumération. Acceptation : CA-26 ; aucun champ obligatoire par nature sans validation.

## 2. Documents, consignes et communication

- [*] **T51 (P1, RF-17) — Recetter le circuit documentaire existant.** TUS-dev/QA, dépend T19, V06. Types, rédaction/modèles, charte, fusion, soumission, validation, numéro, diffusion, accusé, archive, pièces/PDF, relance, suppression du seul brouillon autorisé. Acceptation : test de concurrence numérotation, version figée, audience, confidentialité, pièces et rôles mixtes ; accès refusé après changement de droits selon politique approuvée.
- [*] **T52 (P1, RF-17, A17) — Unifier consignes et notes de service.** TUS-dev/métier, dépend T48/T50/T51, V06. Partir de `documents.note_service` et diffusion, définir date d'effet/expiration, ciblages autorisés, accusés, renouvellement, projection sur agent/passation/kiosque. Acceptation : consigne saisie une fois, visibilité et expiration correctes, accusés et relances traçables ; aucune double base documentaire ; consigne confidentielle absente du kiosque.
- [*] **T53 (P1, RF-22) — Recetter notifications et canaux.** TUS-dev/ops, dépend T16/T30/T42/T51, V05. Vérifier push, SMS/e-mail de repli, plafonds, préférences, plages de silence, retries, lien sécurisé, erreurs et confidentialité sur écran verrouillé. Acceptation : fournisseurs simulés puis test autorisé, tâche relancée sans double effet, échec visible, journal et alerte ; pas d'usage réel sans accord coûts/données.
- [-] **T54 (P2, RF-24) — Valider les besoins de vie du centre.** Métier, dépend T10/T51, V09. Agenda non formation, réunions, comptes rendus, plan d'action, bibliothèque : comparer avec documents/calendrier existants. Acceptation : décision motivée pour chaque besoin, nouvelles exigences seulement si un parcours réel non couvert est identifié.

- [-] **T95 (P1, RF-27, A29) — Rendre le SMS opérationnel et protéger les liens.** TUS-dev/porteur, dépend V05/V12. Masquer liens et numéros dans `SMSConsole` (immédiat) ; adaptateur du fournisseur retenu. Acceptation : CA-27a, CA-27b.
- [-] **T96 (P1, RF-27 CA-27c, A29) — Éprouver ou remplacer le chiffrement push maison.** TUS-dev, aucune dépendance métier. Tests contre au moins deux services push réels, ou bibliothèque maintenue. Acceptation : décision documentée, envoi réel reçu sur deux navigateurs.

- [v] **T112 (P1, RF-36, design § 8.6) — Mettre les documents en page selon les modèles iteag et eebc.** TUS-dev/UX, exigence du porteur sans dérogation. Gabarits par nature, en-tête et pied répétés, signature par variante, charte du centre. Acceptation : CA-36a à CA-36c ; tests de rendu (une page et plusieurs pages) et PDF généré. **Fait :** gabarits `templates/documents/feuille/` (memo, minutes, report, certificate, letter, convocation, standard), en-tête et pied courants, signature par variante, polices locales en URI data ; tests `test_mise_en_page.py`.

# PARTIE VII — PILOTAGE, ACTIVITÉ SPV ET STATISTIQUES

## 1. Espaces métiers et cockpit

- [*] **T55 (P1, RF-18, A12) — Recetter le cockpit du chef de centre.** TUS-UX/dev, dépend T21/T33/T44/T47/T52. Conserver cockpit, frise, décisions directes et navigation déjà présents ; vérifier indicateurs, liens, état vide, priorisation, filtres et retour au centre/période. Acceptation : chef réalise scénario mensuel sans tâche terrain imposée, définitions de KPI identiques aux sources, aucun lien interdit, décisions traçables. **v0.2 :** parcours rejoué sur la démo : cockpit 200, 61 requêtes, compteurs massifs peu actionnables (A33) ; voir T100.
- [*] **T56 (P1, RF-18) — Recetter le chef de garde et les espaces terrain.** TUS-UX/dev, dépend T28/T30/T42/T48. Garde en cours, prochaines actions, vérification, rapport, relève ; tester agent hors garde, SPV, conducteur, équipier, chef d'agrès, chef de garde. Acceptation : flux direct adapté au rôle, mobile et clavier, progression claire et retour après action, pas de boutons incohérents avec les droits ni de fausse présence. **v0.2 :** accueil du chef de garde intitulé du poste tenu, pas d'entrée « Garde du jour » (A32) ; conception design § 7.4, réalisation T99.
- [*] **T57 (P1, RF-18) — Finaliser les autres espaces et le cumul de fonctions.** TUS-UX/dev, dépend T21/T23/T25/T26/T44/T51, V02. RH, aptitude, formation, matériel, encadrement, admin, support ; distinguer contexte de travail et habilitation ; arbitrer espaces multiples seulement si besoin. Acceptation : chaque profil réussit son scénario principal, aucune donnée inutile ou médicale, navigation cohérente, cumul A/B testé, accès support minimal. **v0.2 :** aucun bloc d'accueil pour référent formation, encadrement, admin ; entrée RH du référent aptitude en 302 (T106).

- [-] **T99 (P1, RF-28, A32) — Construire l'espace du chef de garde.** TUS-UX/dev, dépend T56, T87, V02. Réutiliser les blocs existants selon design § 7.4 ; menu « Mon espace » replié pour les entrées personnelles. Acceptation : CA-28a, CA-28b, CA-28d ; budget de requêtes de l'accueil respecté.
- [-] **T100 (P1, RF-28 CA-28c, A33) — Ne montrer que les alertes qui appellent une action.** TUS-dev/métier, dépend T55, T93, V04. Agréger les signaux universels en constat de configuration pour le chef de centre. Acceptation : CA-28c ; plus aucune ligne FMPA identique répétée pour tous les agents.
- [-] **T106 (P2, A32) — Cohérence du menu du référent aptitude.** TUS-dev, dépend V02. L'entrée « Ressources humaines » redirige (302) : la masquer ou ouvrir la vue utile. Acceptation : aucune entrée de menu ne redirige pour le profil qui la voit.

## 2. Activité et états mensuels

- [-] **T58 (P1, RF-19) — Valider les règles d'activité SPV et l'export attendu.** RH/paie et métier, V08, dépend T07. Documenter natures, origine, chevauchements, corrections, taux/arrondis si requis et dates d'effet, périmètre et format d'export. Acceptation : cas de référence chiffrés validés, règles inconnues explicitement bloquées ; aucune règle de rémunération présumée.
- [-] **T59 (P1, RF-19) — Construire la consolidation d'activité sans ressaisie.** TUS-dev, dépend T28/T25/T47/T58. Réutiliser gardes, interventions validées, formations et sources approuvées ; distinguer prévision et activité réelle. Acceptation : exemples V08 reproduits, dédoublonnage par source et période, origine et calcul explicables, données de plusieurs CIS agrégées sans compter deux fois le même fait.
- [-] **T60 (P1, RF-19) — Implémenter état mensuel, correction, validation, verrouillage et export.** TUS-dev/RH, dépend T59. Contrôle ligne par ligne, ajustements justifiés, validation par responsable habilité, sortie conforme au format approuvé ; pas de paiement. Acceptation : état validé stable et exportable, correction ultérieure traçable, même export rejoué sans effet financier, test d'accès agent/RH/chef selon V08.

## 3. Statistiques et rapports d'activité

- [*] **T61 (P1, RF-20) — Unifier les définitions de KPI.** TUS-dev/métier, dépend T33/T43/T47/T59, V09. Inventorier graphiques, compteurs, cockpit, statistiques registre et RH ; construire catalogue formule, dénominateur, période, filtre, états et exclusions. Acceptation : valeurs écran/Excel/PDF concordantes sur dataset de référence, zéro dénominateur = non applicable, pas de données hors CIS.
- [*] **T62 (P1, RF-20) — Recetter le module statistiques existant.** TUS-dev/UX, dépend T61. Filtres de période, comparaisons, séries, tableaux accessibles, XLSX ; vérifier graphiques et filtres supplémentaires utiles. Acceptation : tests des dates/fuseaux, confidentialité des agrégats, cohérence de l'export ; pagination et performance sur dataset représentatif.
- [-] **T63 (P1, RF-20) — Produire rapports d'activité mensuel et annuel.** TUS-dev, dépend T60/T61, V09. Modèle de rapport validé ; consolider interventions, délais, engins, POJ, heures, formation, vérifications et disponibilité technique selon définitions approuvées ; PDF/Excel/CSV requis. Acceptation : rapport test rapproché des sources, filtres et période, génération <60 s selon spec sur dataset de référence, export autorisé et versionné.
- [-] **T64 (P2, RF-20/24) — Arbitrer l'enrichissement graphique P10.6.** TUS-UX/dev, dépend T62. Comparer SVG existant et besoin d'interaction (zoom, légende, infobulles) ; ne retenir ECharts ou autre dépendance que sur justification. Acceptation : décision coût/poids/CSP/a11y, si retenu licence/version épinglée et mesure comparative, table équivalente maintenue.

# PARTIE VIII — PARAMÉTRAGE, INTEROPÉRABILITÉ ET MULTICENTRE

## 1. CRUD et règles versionnées

- [*] **T65 (P1, RF-23, A14/A25) — Recetter le CRUD `parametrage` existant.** TUS-dev/QA, dépend T15/T24/T32. Revue par catégorie (engins, types/postes, articles, emplacements, dotations/seuils, gabarits/planification, créneaux/POJ, équipes/chefs, classeurs, compétences, habillement, grades/titres, motifs, messages, comptes/habilitations, CIS/groupements). Acceptation : lecture, création, modification, archive/réactivation, suppression protégée lorsque pertinente, filtres, contrôles croisés, rôle et historique testés par catégorie ; aucune deuxième interface CRUD redondante.
- [-] **T66 (P0, RF-04/23) — Garantir le calcul historique après changement de référentiel.** TUS-dev, dépend T18/T24/T32/T65. Identifier les règles qui affectent calculs passés et documents publiés ; dater/figer les références nécessaires, sans versionner artificiellement tout objet. Acceptation : cas historique rejoué après changement de seuil, poste, compétence ou créneau ; résultat original conservé et recalcul éventuel explicitement distingué.

- [-] **T92 (P0, RF-25, A27) — Inventorier les valeurs par défaut appliquées.** TUS-dev, aucune dépendance. Module unique déclarant chaque clé (planning, registre, échéances, FMPA) avec source « non validée ». Acceptation : CA-25a ; liste remise au porteur pour V04/V05.
- [-] **T93 (P1, RF-25, A27) — Écran des règles et paramètres datés.** TUS-dev/UX, dépend T92, T15, V01. Lecture pour le chef de centre, ajout daté par l'autorité désignée, historique, bloc unique au cockpit. Acceptation : CA-25b à CA-25d.

## 2. Imports et exports

- [*] **T67 (P1, RF-21, A16) — Recetter import Excel et exports existants.** TUS-dev/QA, dépend T17/T20. Personnel, compétences, articles, aperçu et confirmation, rejet par ligne, droits revalidés, réimport ; exports gardes/interventions/stocks/RH et documents. Acceptation : fichier de test avec doublons, ligne invalide, tentative inter-CIS, formules, taille et rejeu ; aucune mise à jour inattendue, bilan concordant, téléchargement sécurisé.
- [-] **T68 (P1, RF-21) — Compléter reprise AGATT/Excel approuvée.** TUS-dev/métier, dépend T07/T67, V07. Identifier fichiers et mappings réels des engins, historiques de garde et autres données autorisées ; procédure à blanc et corrections. Acceptation : rapport d'anomalies, mapping validé, reprise rejouable, compte-rendu des lignes non reprises ; aucune donnée réelle dans démo.
- [-] **T69 (P1, RF-15/21, A15) — Concevoir puis implémenter les échanges différés Systel autorisés.** DSI/métier/TUS-dev, dépend T46/T67, V07. Contrat de format, cardinalité, identifiants, fréquence, sens d'échange et permissions ; traiter participation multicentre si nécessaire. Acceptation : fixtures anonymisées, aucun doublon, contrôle des corrections et erreurs, aucun flux temps réel ni écriture Systel sans accord. Si aucun export accessible, conserver saisie préremplie et documenter blocage.
- [-] **T70 (P1, RF-21) — Garantir la réversibilité des données.** TUS-dev/ops, dépend T67/T09. Export complet autorisé, schéma documenté, documents et références, manifeste et rétention ; test de restauration/import séparé. Acceptation : inventaire des entités et pièces exportées, rapprochement cardinalités/empreintes, accès réservé, récupération indépendante documentée ; ne pas présenter un export par graphique comme export complet.

## 3. Extension à un second centre

- [-] **T71 (P1, RF-01/23) — Créer le parcours de configuration d'un CIS.** TUS-dev/UX, dépend T15/T65/T66, V01–V04. Réutiliser CRUD centres/groupements, modèle de centre, paramètres communs/localisés, références et prévisualisation. Acceptation : création d'un CIS B sans changement de code, aucun agent/stock/intervention/historique de A copié, données spécifiques validées ; mesure de la cible <1 journée.
- [-] **T72 (P0, RF-02/23, RNF-10) — Recette multicentre intégrale.** TUS-QA, dépend T20/T40/T66/T67/T71. Jeux A/B, agent partagé, rôles distincts et cumulés, type partagé/surcharge, double affectation, changement de centre, exports et jobs, cache hors ligne. Acceptation : aucun accès ni mutation inter-CIS non autorisé ; pas de régression mono-CIS ; synthèse et projections consolidées selon périmètre approuvé.
- [-] **T73 (P2, RF-24) — Évaluer extension multi-SDIS et options.** Produit/DSI, dépend T72. Examiner SSO, API externe, consolidation groupement/SDIS, intégrations et industrialisation d'instances distinctes seulement selon besoins validés. Acceptation : analyse coûts/risques/contrats ; une instance par SDIS demeure la cible tant qu'un besoin différent n'est pas approuvé.

# PARTIE IX — QUALITÉ D'INTERFACE, INFRASTRUCTURE ET LIVRAISON

## 1. Cohérence visuelle et UX transverse

- [*] **T74 (P1, RNF-04/05) — Recetter design system et HTMX.** TUS-UX/dev, dépend T55–T57. Inventorier composants existants, cohérence titres, cartes, états, modales, tableaux, fragments, erreurs, CSRF, focus, chargement, navigation et mode sans JS applicable ; animations fonctionnelles sobres et reduced-motion. Acceptation : captures réelles 390/1440 et largeur intermédiaire clair/sombre, aucun débordement, parcours clavier et repli, tests HTMX erreurs/session/concurrence ; charte existante conservée.
- [-] **T75 (P1, RNF-05) — Audit accessibilité et terrain.** TUS-UX/QA, dépend T74. Mesures contrastes sur fonds translucides, focus, ordre, libellés, état non coloriel, lecteurs d'écran, zoom, boutons de déplacement alternatifs, mobile bas de gamme et 3G simulée ; revue RGAA/WCAG applicable. Acceptation : rapport axe + manuel avec correctifs et preuves, aucune rupture critique sur parcours de recette ; validation utilisateurs terrain, pas de certification proclamée.

- [-] **T103 (P2, A31) — HTMX sur les actions fréquentes mesurées.** TUS-dev/UX, dépend T74. Confirmer/refuser une garde, ajouter un fait en main courante, filtres et pagination des listes, traitement d'anomalie (design § 7.5). Acceptation : équivalent pleine page conservé, même contrôle de permission, focus et annonces conformes (§ 4.2).
- [-] **T105 (P2, RNF-09 bis, A36) — Aligner README et spec sur l'état réel.** TUS-dev, dépend T98. Retirer « glassmorphism », décrire les modules livrés ; marquer dans `spec.md` les exigences sans objet à Cayenne (changement d'heure) ou non validées pour Matoury. Acceptation : relecture par le porteur.

## 2. Tests, performances et exploitation

- [-] **T76 (P0, RNF-10) — Renforcer et exécuter la suite de recette automatisée.** TUS-QA, dépend T06 et lots fonctionnels concernés. Couverture des règles ≥80 %, moteur ≥90 %, propriétés spec §21.6, concurrence DB, tests des tâches Celery et formulaires (backlog B6), HTTP/HTMX, Playwright offline, imports, notifications, PDF, régressions. Acceptation : résultats verts sur SHA candidat, couverture par domaine/règle, chaque constat critique couvert, rapport d'échecs/résolutions, tests réels et non seuls noms de tests.
- [-] **T77 (P1, RNF-06) — Mesurer et optimiser sous charge représentative.** TUS-dev/QA, dépend T62/T72/T74. Reprendre budgets SQL, p95 serveur <300 ms, kiosque <1 s, mobile <200 Ko, 50 CIS/3 000 agents/100 000 interventions annuelles (cibles spec) ; tests de charge et concurrence, requêtes lentes, taille réelle, cache isolé. Acceptation : protocole, résultats bruts et comparaison aux cibles, goulots justifiés et corrigés ; aucune extrapolation depuis les meilleures mesures d'une démo de 40 agents.
- [-] **T78 (P0, RNF-01/02/08/11) — Durcir la configuration et la chaîne de livraison.** TUS-ops/dev, dépend T06/T19/T20. Revoir secrets et historique Git, dépendances, comptes de démo, TOTP, HTTPS, CSP/CSRF, stockage fichiers, droits DB, logs, noindex (middleware existant), configuration Docker et `check --deploy`. Alignement CI après T04 ; si GitHub Actions bloquée, exécution locale équivalente. Acceptation : check deploy sans défaut critique, scans datés avec décisions, images construites et identifiées par SHA, aucun secret réel commité, pages privées non indexables et authentifiées.
- [-] **T79 (P0, RNF-07/08) — Tester sauvegardes, restauration et rollback.** TUS-ops/DSI, dépend T78. Base, fichiers, clés, copie hors site chiffrée, restauration isolée, migrations sur copie anonymisée, procédure de rollback. Acceptation : perte et reprise mesurées contre RPO 1 h/RTO 4 h, intégrité des pièces et données, journal de test, plan de restauration trimestriel ; pas de notification réelle lors d'une restauration.
- [-] **T80 (P0, RNF-08) — Supervision et procédures d'exploitation.** TUS-ops, dépend T78/T79. Compléter santé DB par worker/beat, files et erreurs, échecs notifications, stockage, TLS, alertes et corrélation sans donnée sensible. Acceptation : simulation pannes contrôlée, alertes <5 min selon cible spec, responsable et runbook, mesure disponibilité et procédure de maintenance hors relève.

- [-] **T98 (P0, RNF-16, A34) — Retirer le secret de démonstration et verrouiller `donnees_demo`.** TUS-dev/porteur, dépend V12 ; précise T78. Mot de passe généré à l'exécution, commande refusée hors environnement « démo », README sans secret ; décider la visibilité du dépôt. Acceptation : recherche du mot de passe actuel dans le dépôt sans résultat hors historique ; commande refusée sans le réglage.

## 3. Recette et mise en service

- [-] **T81 (P0, RNF-02/10/13) — Recette métier Matoury sur le candidat.** Métier/TUS-QA/DSI/DPO, dépend T07/T09, T20, T23–T33, T35–T44, T46–T53, T55–T57, T60–T63, T65–T72, T75–T80 pour le périmètre indispensable approuvé. Rejouer les scénarios spec §22.2 et audit §6, y compris offline, compétence expirée, garde refusée, anomalies, import, isolation, rapport, restauration. Acceptation : PV par rôle, écarts classés et résolus, règles locales approuvées ; aucune donnée réelle sans autorisation.
- [-] **T82 (P0, RNF-13) — Évaluer la qualité et décider go/no-go.** TUS-QA indépendant autant que possible, dépend T81. Évaluer performance, sécurité, maintenabilité, UX/a11y, infra, SEO interne, code, documentation et tests sur grille 0–100 justifiée ; cible 95/100 par domaine critique du standard, critères de gate §22.4. Acceptation : score avec preuves ou NE si non mesurable ; aucun critique ouvert, aucune note fabriquée, no-go si seuil non atteint ou validation manquante. Reboucler correction/mesure/plan.
- [-] **T83 (P1, RF-01/23, RNF-09/13) — Documenter et former.** TUS-dev/UX/métier, dépend T81. Guides par rôle, référentiels, procédures import, correction, relève, indisponibilité, réseau faible, support et exploitation ; formation de référents. Acceptation : parcours suivi sans connaissance du code, procédures de reprise validées, documentation alignée sur SHA et décisions.
- [-] **T84 (P0, RNF-07/08/13) — Bascule et déploiement contrôlés.** TUS-ops/DSI/métier, dépend T82/T83. Coolify selon arbitrage, version immuable, migration testée, sauvegarde, annonce 48 h et fenêtre hors relève, surveillance 2 h, vérifications connexion/feuille/notification ; stratégie de coexistence et arrêt AGATT/cahiers seulement après validation. Acceptation : procédure et rollback approuvés, contrôles post-déploiement réussis, incidents et limites tracés, aucun départ dépendant de Kazern Pilot.
- [-] **T85 (P1, RNF-13) — Mesurer adoption et efficacité après bascule.** Produit/métier, dépend T84. Suivre objectifs O1–O7 de requirements §9 selon définitions approuvées ; recueillir retours, incidents, temps de parcours, écarts et besoins réels. Acceptation : rapport de mesures avec dénominateurs et limites, backlog ajusté sans gonfler le périmètre ; révision des options P2 selon usage réel.

# PARTIE X — JALONS, DÉPENDANCES ET CRITÈRES DE FIN

## 1. Séquence recommandée

| Jalon | Condition de sortie | Dépendances principales |
|---|---|---|
| G0 — Baseline probante | Branche canonique, audit exhaustif et preuves locales/CI, sources métier disponibles ou blocages tracés ; v0.2 : `main` vert | T04–T10, T86–T90 |
| G1 — Sécurité et vérité des règles | Permissions, compte, audit, hors ligne, POJ, armement et données sensibles traités | T11–T20, T23/T24, T31/T32, T35/T36, T39–T41, T66 ; v0.2 : T91, T92, T98, T102 |
| G2 — Socle Matoury recetté | Gardes, RH, matériel, vérifications, registre, documents, kiosque, notifications, cockpit | Parties III–VII sur composants existants ; v0.2 : T93–T96, T99–T101, T104 |
| G3 — Chaînes manquantes finalisées | Consignes, activité SPV, rapport d'activité, imports et export selon périmètre approuvé | T52, T58–T63, T67–T70 |
| G4 — Multicentre et qualité | Configuration CIS B, matrice étanchéité, tests, charge, accessibilité et exploitation | T71–T80 ; v0.2 : T97, T103, T105 |
| G5 — Validation et bascule | PV métier/DSI/DPO, scores prouvés, guides et rollback | T81–T84 |
| G6 — Amélioration continue | Mesures d'usage et décisions sur options | T85 et tâches P2 retenues |

Le travail G1 peut démarrer sur reproduction des constats statiques avant que toutes les questions fonctionnelles P1 soient résolues, sans coder de règle métier inconnue. Les tâches de conception/recette peuvent être parallélisées lorsque leurs dépendances ne sont pas bloquantes. La charge et les dates de livraison ne sont pas estimées à ce stade : un chiffrage fiable suppose checkout, mesures, arbitrage du périmètre et capacité de l'équipe.

## 2. Registres à maintenir

Dans `plan.md`, maintenir SPEC (RF/RNF, cas de recette et état), DECISIONS (ADR et décisions validées, date et responsable), RISKS (risques A, gravité/probabilité, mitigation et preuve), BACKLOG (T, P, dépendances, responsable, preuve, blocage). Le document d'audit est une photographie, le plan est la mémoire de travail. Les statuts `[v]` sont accordés après revue de preuve et ne sont pas modifiés pour donner une impression d'avancement. La définition de terminé inclut, selon la nature du travail : code, migration, tests, documentation, sécurité, accessibilité, performance, validation métier et exploitation.

## 3. Décision de livraison actuelle

**v0.2 — toujours no-go**, pour des raisons désormais mesurées : `main` rouge (T86–T89), P0 ouverts (A05 non fusionné, A06, A09, A34), règles appliquées sans validation locale (A27), parc et équipages de recette fictifs (A38), V01–V12 non instruites. Prochaine étape recommandée : G0 en terminant T86–T90, ce qui ne demande aucune décision métier sauf T88.

**No-go pour une qualification production indépendante à ce stade**, non jugement de l'état réel du code : audit statique non exhaustif, absence d'exécution de recette sur le SHA, originaux armement indisponibles, V01–V10 non entièrement validées. La facturation CI ne constitue pas un défaut applicatif et n'empêche pas de produire les preuves localement. Les spécifications sont remises pour exécution et validation, non comme certificat de conformité ou garantie de fonctionnement.
