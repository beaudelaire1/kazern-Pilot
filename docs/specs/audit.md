# KAZERN PILOT — Audit d'ingénierie logicielle

Trait d'Union Studio · CIS Matoury · 12 décembre 2026  
Version 0.1 — audit statique approfondi, non exhaustif ; recette et audit des originaux à compléter.

## 1. Décision de synthèse

**Ne pas repartir de zéro. Ne pas mettre en production sur la seule foi de la documentation.** Le monolithe Django modulaire, les services métier, la base PostgreSQL, les mécanismes de périmètre, la saisie terrain et les composants d'interface constituent un socle à conserver. Le travail prioritaire consiste à lever les risques de sécurité et de fiabilité, stabiliser les règles effectivement applicables à Matoury, recetter les parcours déjà implémentés, puis compléter les chaînes métier interrompues. Le produit est une aide à la gestion avant et après intervention, et non un système de commandement, d'alerte ou de départ opérationnel.

L'audit initial du dépôt ne doit pas se réduire à sa branche par défaut : celle-ci ne contient pas la version la plus avancée. Les conclusions fonctionnelles ci-dessous portent principalement sur `main`, et non sur la branche Claude.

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

## 6. Parcours utilisateurs simulés (par lecture du code et des routes)

Ce sont des scénarios de revue documentaire ; aucun clic réel, chronométrage ou résultat navigateur n'est revendiqué.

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

## 7. État fonctionnel global sur `main`

« Implémenté » signifie code et routes observés ou inventoriés, jamais « terminé et recetté ». Aucun module applicatif n'obtient le statut `[v]` dans ce lot, car aucun test de recette indépendant n'a été exécuté et la CI du SHA est rouge.

| Domaine de spec.md | État observé | Reste / vérification |
|---|---|---|
| §1 comptes, sécurité, organisation | implémenté substantiellement | A02–A06, A09–A10, A21 ; séparation support, démo/2FA, récupération comptes |
| §2 personnel/RH | implémenté, compléments RH développés | A03, A13, A18 ; correction/archivage, accès champs et exports |
| §3 compétences/formation | moteur + sessions/maintien développés | données réglementaires locales, corrections et clôture, test intermodules |
| §4 planning | génération, affectation, publication, échanges, disponibilités et plages | recettes blocages, historique, publication/annulation, dérives de date |
| §5 confirmations | suivi, liens, relances et notifications | D7 à confirmer métier ; rejouabilité/ancienne affectation/canaux |
| §6 POJ | `previsions.py`, `ObjectifPOJ`, carte/frise et alertes | A07–A08, disponibilités techniques datées, non planifiés |
| §7–8 registre/rapports | saisie, main courante, passation, rapports PDF, kiosque | A15/A19, import et correction, protection victime et export |
| §9–10 engins/vérifications | arbres, stocks, anomalies, gabarits, hors-ligne | A05–A06/A11 ; provenance armement et versionnement, CRUD et couverture terrain |
| §11 consignes | briques documents/notes/lecture et main courante | dates, ciblage, expiration et synchronisation kiosque/passation à définir |
| §12 activité SPV | sources et compteurs partiels | état mensuel consolidé, règles locales datées, corrections, export RH/paie |
| §13 pilotage/rapports | cockpit + statistiques + exports partiels | rapport d'activité PDF/XLSX/CSV complet, périodicité et consolidation |
| §14 notifications | préférences, push/SMS/email, suivi et tâches | preuves fournisseur, plafonds, retries, relances, sécurité liens |
| §15 administration multicentre | référentiels et portée organisationnelle existants | distinction CIS/SDIS, deuxième centre de recette, duplication sûre |
| §16 échanges | import/exports Excel partiels | formats réels AGATT/Systel, import des engins et gardes, réversibilité complète |
| §17–22 transverses | fondations, tests et CI existants | A01–A10, A21–A23 ; gates, mesures et validation DSI/DPO |

Le plan P10.2bis contient aussi des pistes entretien bâtiment, demandes groupement, réunions, plan d'actions, avancement, intégration et entretiens. Elles ne sont pas considérées comme des besoins validés de Matoury : les qualifier à partir des responsabilités et documents réels. Certaines peuvent être couvertes par anomalies, documents, formation ou tâches existantes, sans créer un module distinct.

## 8. Registre des risques et validations métier

| Risque | Impact | Probabilité estimée (qualitative) | Mesure / preuve |
|---|---|---|---|
| R01 fuite de données ou droits croisés | critique | plausible sur multicentre ou multi-rôle | A02–A06/A09 ; matrice d'accès et essais appareil partagé |
| R02 POJ faussement couvert | critique | plausible si dérogation/absence/non planifié | A07–A08 ; scénario absence et qualification expirée |
| R03 dotation erronée | élevée | élevée tant que les originaux manquent | A11/A24 ; validation des 5 fiches et huit points |
| R04 régression non détectée | élevée | élevée (CI rouge constatée) | A01/A23 ; SHA et résultats CI/QA |
| R05 indisponibilité, perte de données | élevée | non quantifiée | A06/A22 ; restauration, réseau faible, sauvegarde et file de tâches |
| R06 données personnelles non minimisées | élevée | plausible | A21 ; cartographie, projections, politiques de conservation, DPO |
| R07 doublons/ressaisie entre Systel/AGATT/Kazern | élevée | plausible (formats non accessibles) | A15/A16 ; accords interfaces, imports idempotents |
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

## 9. Qualité : gates plutôt que notes fictives

| Domaine standard.md | Note actuelle | Preuve disponible / seuil de validation |
|---|---|---|
| Sécurité | NE | contrôles présents, risques A02–A10 ouverts ; tests d'accès, threat model, revue et correctifs P0 |
| Performance | NE | chiffres historiques du plan ; p95 < 300 ms, mobile < 200 Ko, charge spec §18.2 à reproduire |
| Maintenabilité / architecture | NE | découpage pertinent ; vérifier frontières, transactions, référentiels et migrations |
| UX/UI et accessibilité | NE | templates/cockpit/composants présents ; pas de test réel ni audit visuel indépendant |
| Infrastructure / exploitation | NE | CI indisponible pour facturation (cause déclarée), logs indisponibles ; restauration, rollback, surveillance à prouver |
| SEO | NE / périmètre limité | middleware `X-Robots-Tag: noindex, nofollow` présent sur main ; contrôler absence d'indexation des pages privées |
| Qualité du code | NE | revue ciblée, lint/contrôles à rejouer |
| Documentation | NE | spec, plan et README existants mais divergent par branche ; validation métier manquante |
| Tests | NE | tests nombreux ; absence d'exécution indépendante ; CI bloquée par facturation selon le porteur |

NE = non évalué numériquement. Le standard exige 95/100 dans les domaines critiques ; il est plus rigoureux de ne pas attribuer une note sans mesure. Les méthodes, jalons et preuves de sortie sont définis dans `requirements.md`, `design.md`, `tasks.md`. Ne pas abaisser la cible pour déclarer le projet terminé.

## 10. Conclusion et priorité d'exécution

Geler la référence `main`, établir la convergence des branches et produire les preuves de recette localement ou via CI rétablie ; corriger les quatre axes les plus sensibles (périmètre par action, hors ligne, contrôle d'éligibilité dans POJ, validation des données locales). Recetter les chaînes existantes avec les acteurs concernés. Compléter consignes, activité SPV, rapports, interopérabilité et industrialisation selon des exigences approuvées. Le dossier de spécifications fourni est exploitable pour organiser ces travaux, mais demeure provisoire jusqu'à l'examen exhaustif et à la validation terrain.

Aucun fichier applicatif ni branche GitHub n'a été modifié. Les spécifications sont des livrables séparés. `plan.md` devra être synchronisé avec les IDs de tâches une fois la baseline et les arbitrages acceptés ; il n'est pas remplacé par une autre mémoire de projet.
