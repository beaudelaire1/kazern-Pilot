# Kazern Pilot — Audit du pilote de Matoury

Trait d’Union Studio · 12 décembre 2026 · Révision 0.2 · `main` à `0eae9b8601b6e4835f8cd876446bf71d555dcc38`

[Exigences](requirements.md) · [Conception](design.md) · [Plan de travail](tasks.md)

## 1. Décision de synthèse

**Conserver le monolithe Django et poursuivre la recette avant la bascule.** L’équipe dispose déjà de parcours complets sur plusieurs segments, notamment la proposition de planning, l’émargement, les contrôles par partie, la version des rapports et la diffusion documentaire. Les décisions les plus risquées se situent aux passages entre ces segments.

| Décision à prendre | Observation déterminante | Suite |
|---|---|---|
| Peut-on s’appuyer sur la couverture annoncée pour demain ? | Après une absence, la prévision et la frise du chef donnent deux manques différents. Une justification suffit à réintégrer l’absent dans la prévision. | A07–A08, T31–T33. Distinguer effectifs affectés et admissibles, faire valider les exceptions. |
| Peut-on considérer une signature hors réseau comme sauvegardée ? | En simulant une écriture refusée, la file reste vide. Le code du formulaire poursuit alors la suppression du brouillon. | A06, T40–T41. Exiger une preuve de persistance et traiter les changements de session. |
| Les fiches correspondent-elles aux documents locaux ? | La page 9 est la cellule du véhicule HR. La page 10 porte le titre VSAV conducteur. L’attribution des pages et huit réserves restent à instruire. | A11, T35–T37. Rapprocher les versions avant diffusion. |
| Peut-on ajouter un CIS par configuration ? | Les habilitations ont progressé. Deux codes identiques dans des groupements différents réduisent trois centres à deux entrées d’import. Une édition du type est commune. | A09, A26, T15 et T67. Prouver l’identité et la portée de chaque écriture. |
| La configuration livrée suffit-elle au démarrage métier ? | Le contrôle Django de déploiement passe, mais la première opération de chiffrement échoue en mode production sans clé. Le Compose fourni ne transmet pas cette variable. | A28, T78. Ajouter une vérification fonctionnelle avant mise en service. |

## 2. Périmètre, sources et méthode

La révision reprend les identifiants de `kazern-pilot-specs.zip` (v0.1, référence `305597b`) et tient compte des changements jusqu’à la fusion de la PR 4. Les documents joints `standard.md` et `skills.md` servent de grille de qualité. Les règles à confirmer viennent de [spec.md](spec.md), projet v2.0 du 8 décembre, et des décisions consignées dans [plan.md](plan.md), y compris la reprise G0/G1. La copie locale `KAZERN_PILOT_SPEC.md` est identique à `spec.md` par empreinte. Les exemples de démonstration servent uniquement à la simulation.

**Référence Git.** Au contrôle, `main` et `origin/main` locaux désignent `0eae9b8`. La comparaison avec la référence locale `origin/HEAD` donne 42 commits propres à main et zéro dans l’autre sens. L’ancienne divergence 32/1 a disparu. Le choix de branche par défaut sur le serveur et son dernier état CI restent à vérifier. Les deux JSON ont le même objet Git `5eda5e8` et le même contenu décodé malgré les fins de ligne Windows. La commande charge celui de [kazern/materiel/donnees](kazern/materiel/donnees/armement_type_matoury.json). Les modifications locales préexistantes de `package-lock.json` et du statut de `test_cockpit.py`, le ZIP, la copie du cahier et le scan sont distingués des fichiers suivis. La recette porte sur ce répertoire de travail.

### 2.1 Nature des preuves

**C** désigne le code et la configuration, **D** une décision ou cible documentaire, **X** une exécution locale sur données synthétiques et **I** un risque déduit à reproduire. Les tests qui valident une règle existante ne suffisent pas à établir son acceptation par le centre. La vérification des versions historiques, la revue sur mobile physique, l’accès aux fournisseurs et l’observation des relèves réelles exigent d’autres preuves.

### 2.2 Carte de la revue

Inventaire des 492 fichiers suivis avant rédaction, dont 286 fichiers Python, 148 gabarits HTML, 37 migrations numérotées et 42 fichiers de tests `test_*.py`. Lecture structurelle des sources Python et des ressources texte, puis examen ciblé des chemins de lecture, modification, import, synchronisation et export. Les chiffres ci-dessous comptent les déclarations de routes dans les modules URL de chaque application, hors montage global. Une route peut servir plusieurs actions. Les dépendances installées, binaires de polices, caches, artefacts de compilation et secrets locaux sont hors revue ligne à ligne.

| Applications sous `kazern/` | Routes | Éléments examinés et limite |
|---|---:|---|
| organisation, comptes, audit, core | 13 | Paramètres datés, authentification, habilitations, sessions, journal, cockpit et kiosque. Privilèges PostgreSQL réels à vérifier. |
| personnel, competences, rh | 49 | Dossier, pièces, éligibilité, visites, formation, tenues, projections et rapports. Responsabilités locales à confirmer. |
| planning, notifications | 37 | Contraintes, génération, publication, échanges, confirmations, prévisions, canaux et tâches. Livraison externe à éprouver. |
| materiel, verifications | 29 | Import, arborescence, mouvements, anomalies, gabarits, qualification, version, rejeu, photos et conflits. Recette sur appareil partagé à mener. |
| registre, documents | 39 | Passation, rapports, consommations, validation, fusion, versions, lecture et pièces. Cas multicentre à décider. |
| echanges, parametrage, statistiques | 15 | Imports Excel, exports, portée commune, archivage, indicateurs, graphiques et tables. Reprise réelle à rapprocher. |
| Racine, config, scripts, docker, .github | — | README, dépendances, CI, démarrage, trois Compose, script de recette, réglages et tâches périodiques. Hébergement réel non observé. |
| templates, assets, static, docs, donnees | — | Navigation, thèmes, PWA, cinq scripts internes, fragments, captures, charte, JSON et scan. Contraste au soleil et clavier complet à mesurer. |

### 2.3 Essais reproductibles

Sur Windows, Python 3.14.2 dans `.venv`, Django 5.2.20, PostgreSQL 16.16 en conteneur temporaire, courriel en mémoire et tâches synchrones. Ce profil diffère du Python 3.12 de l’image et de la CI. Les vérifications de déploiement ont utilisé une configuration simulée, des secrets jetables et SQLite pour les contrôles sans données. Les tests métier ont utilisé PostgreSQL.

| Contrôle | Résultat et interprétation |
|---|---|
| `ruff check .` et `ruff format --check .` | Analyse réussie. Formatage en échec sur 8 fichiers, 232 conformes. Détail en T06. |
| `manage.py makemigrations --check --dry-run` et `manage.py check --deploy --fail-level WARNING` | Aucun changement détecté. Contrôle de déploiement réussi avec `security.W021` neutralisé par la configuration. Voir A28. |
| `python -m pytest -o addopts= -q --disable-warnings --tb=short` | 525 tests collectés, **520 réussites, 4 échecs, 1 ignoré**, 1 avertissement en 775 s. Le test ignoré est celui des captures, exécuté séparément. |
| `core/tests/test_captures.py` activé séparément | 1 test réussi, 36 captures pour neuf pages et six comptes de démonstration, à 390 et 1 440 px en clair et sombre. Aucune erreur console signalée. Connexion simulée, sans parcours complet d’authentification ni validation tactile. Un message serveur de connexion interrompue a été observé pendant la campagne. |
| Comparaison historique | Sur `305597b` à proximité de minuit, 488 succès, 2 échecs et 1 test ignoré. Le scénario du registre fixe un retour à 01 h 05 aujourd’hui, encore futur avant cette heure. Le second échec concernait la synchronisation HTTP. La première tentative interrompue par l’arrêt de PostgreSQL est écartée. |

Le script [recette_locale.sh](scripts/recette_locale.sh) impose un arbre propre et ajoute à ces essais la construction de l’image, la compilation CSS, la couverture et les audits de dépendances. Ces opérations restent à établir sur un candidat propre. Les anciens résultats du plan, dont 292 tests et 91 % de couverture, se rapportent à une autre révision.

#### Les quatre échecs du candidat local

| Test | Résultat et contre-épreuve | Décision proposée |
|---|---|---|
| `comptes/tests/test_inactivite.py::test_activite_notee_puis_session_fermee_apres_la_limite` | L’horodatage initial précède de 5 s la lecture qui admet 2 s d’écart. Succès en relance isolée. L’échec intervient avant la simulation d’expiration. | Contrôler l’horloge du test et mesurer séparément le temps de rendu. Distinguer ce cas de X7. |
| `core/tests/test_budget_requetes.py::test_budget_de_requetes_des_pages_courantes` | 11 dépassements sur 14 couples rôle/page, reproduits sur une autre base. Chez le chef, accueil 61/54, planning 34/27, parc 29/22, personnel 23/17, RH 52/46. Pour la garde, vérifications 50/44, confirmations 28/24. Agent, planning 32/27 et compétences 38/36. RH, tableau 57/51 et formations 46/44. | Les nombres indiquent requêtes réalisées / budget. Profiler les lectures communes avant de modifier les plafonds. Le nombre de requêtes ne mesure pas à lui seul la latence. |
| `materiel/tests/test_arborescence.py::test_requetes_bornees` | 23 requêtes pour 20 prévues, reproduit deux fois. La trace détaillée contient six SELECT identiques sur `comptes_habilitation`. | Mutualiser les lectures sur la seule requête HTTP lorsque la portée est identique. Tester à nouveau la révocation. |
| `parametrage/tests/test_planning_centre.py::test_qui_est_qui_hors_centre` | Le test attend 200 et le centre propre. La vue renvoie 403. Le test plus récent `test_centre_explicite_hors_perimetre_refuse` attend justement ce refus. | Conserver le refus explicite et harmoniser le parcours et l’ancien test. Aucun accès étranger démontré par cet échec. |

**Régressions couvertes avec succès.** Les 9 cas de `personnel/tests/test_cloisonnement.py`, 10 de `comptes/tests/test_perimetre_courant.py` et 16 de `echanges/tests/test_echanges.py` réussissent. Dans `verifications/tests/`, les 27 cas de `test_verifications.py`, 10 de `test_droit_saisie.py` et 9 de `test_parties.py` réussissent aussi. Le rejeu concurrent PostgreSQL est inclus. Le PDF de la fiche de personnel utilise un rendu substitué dans le test de cloisonnement. Aucun résultat de livraison externe n’est déduit de ces essais.

### 2.4 Contre-exemples observés sur la révision courante

Les sondes qui écrivent en base ont utilisé une base distincte et des transactions annulées. Les nombres sont ceux des jeux de test.

| Cas | Reproduction | Résultat |
|---|---|---|
| X1 · A07 | Reprendre la fixture `garde` de `planning/tests/test_previsions.py`. Comparer `prevoir` et `cockpit.poj` à J+1, ajouter l’absence de la fixture, puis renseigner la justification de l’affectation. | 2 affectés sur 2 et aucun manque au départ. Après absence, 1 sur 2 dans la prévision et toujours zéro manquant au cockpit. Avec justification, retour à 2 sur 2 dans la prévision. Le test `test_derogation_justifiee_reste_comptee` entérine ce dernier comportement. |
| X2 · A19 | Avec cette garde publiée et zéro demande de confirmation, lire `kiosque.ecran(cis).prochaines[0].etat`. | « Tous confirmés » en vert. Le compteur ne connaît pas le nombre de demandes attendues. |
| X3 · A27 | Charger `MINI` dans le parc de test, personnaliser le premier engin, remplacer uniquement la couleur du sac dans le type, comparer `differentiel` puis `appliquer`. | Zéro changement annoncé et une modification appliquée. |
| X4 · A26 | Dans la fixture `org`, ajouter au second groupement un centre dont le code existe dans le premier. Construire le contexte d’import d’un gestionnaire couvrant le SDIS. | Trois centres actifs et deux clés dans `_contexte().centres`. Aucune écriture d’import nécessaire pour reproduire la collision. |
| X5 · A06 | Exécuter le bloc de file de `static/js/kazern.js` sous Node avec navigateur hors ligne simulé et `setItem` levant une erreur de quota. | `ajouter` rend `undefined` et la file reste vide. La suppression suivante du brouillon provient de la lecture de `verification.js`, à vérifier en navigateur saturé. |
| X6 · A28 | Appeler `core.chiffrement.chiffrer` sur une chaîne fictive en production simulée, liste de clés vide. | `ImproperlyConfigured`. La sonde SQL seule peut être verte avant le premier usage de TOTP ou d’un champ chiffré. |
| X7 · A30 | Piloter `InactiviteMiddleware` avec une horloge simulée et 43 GET HTMX sur `/confirmations/`, espacés de 30 s, de 0 à 1 260 s, limite de 20 min. | La dernière réponse vaut 200. `kp_activite` avance de 1 260 s sans action humaine. Il s’agit d’un test de l’intergiciel avec réponse simulée. La durée sur poste partagé reste à mesurer. |

## 3. Architecture à conserver

- Django 5.2 LTS / Python 3.12, PostgreSQL 16, HTMX, Tailwind compilé, JS natif, Celery/Redis, WeasyPrint, openpyxl, Docker/Coolify (README et plan). Pile adaptée aux transactions, formulaires, exports et usage mobile, aucune raison établie d'adopter SPA, microservices ou event sourcing généralisé.
- Découpage par responsabilités — organisation/comptes/audit, personnel/compétences/RH, planning/notifications, matériel/vérifications, registre, documents, échanges, statistiques, paramétrage. Les dépendances transversales sont réelles et doivent être explicitées plutôt que dupliquées.
- `SDIS → Groupement → CIS`, affectations agent datées, habilitations à portée CIS/groupement/SDIS, paramètres à date d'effet. Bonne préparation structurelle du multicentre, les contrôles d'isolement restent à renforcer.
- Moteur d'éligibilité partagé, règles paramétrées, contraintes DB de non-chevauchement des affectations documentées et testées dans les sources, génération déterministe. Garder les contrôles finaux côté serveur.
- Inventaire par mouvements, mécanisme d'idempotence, anomalies, versionnement des fiches, saisie hors ligne, rapports verrouillés/versionnés, journalisation, réutilisation des consommations — de bons choix qui réduisent la ressaisie.
- `main` a déjà un cockpit et une navigation métier, un CRUD de référentiels, un module RH avec formations et habillement, un circuit documentaire, des imports/exports Excel et un module statistiques. Il ne faut pas les reconstruire comme s'ils n'existaient pas.
- Les ressources locaux, thèmes clair/sombre, état couleur + texte + icône, CSP, TOTP, cookies sécurisés et chiffrement de champs sont des fondations pertinentes. Aucun résultat de conformité sécurité ou accessibilité n'est déduit de leur seule existence.

## 4. Constats priorisés

P0 désigne un risque pour la sécurité, l’intégrité, une décision opérationnelle ou la mise en service. P1 concerne une rupture importante de parcours et P2 une amélioration conditionnelle. La priorité indique l’impact plausible. La colonne des preuves précise ce qui a été reproduit.

| ID | Priorité | Constat et preuve | Risque / action attendue |
|---|---|---|---|
| A01 | P0 | X — La branche locale de travail intègre désormais les apports antérieurs. La CI sur le candidat n’a pas été vérifiée. Le script local exige une copie propre. | Reproduire sur la révision retenue et rapprocher les résultats de la CI. T03–T06. |
| A02 | P0 | C — Le correctif T12 calcule `voir_coordonnees` par agent. La liste et le fragment partagent la projection, l’export personnel reçoit l’utilisateur. | Conserver la distinction entre ses propres coordonnées et celles d’un collègue. Recetter la sortie PDF réelle, les exports et les rôles cumulés. |
| A03 | P0 | C — T13 dissocie `peut_gerer` de la consultation de soi. Services de modification, document et aptitude et tests de cloisonnement ajoutés. | Étendre la preuve aux écritures indirectes, à la rectification et aux situations de double rattachement. Confirmer V02. |
| A04 | P0 | C — T14 écarte les périmètres inactifs, retire le cache prolongé, filtre à date et refuse le centre contradictoire. Les disponibilités croisent affectation et habilitation. | Vérifier les traitements différés et historiques. Les dépassements SQL et le conflit de contrats HTTP du §2.3 restent ouverts. |
| A05 | P0 | C — T39 a modifié `verifications/services.py::synchroniser`. Le service verrouille les deux UUID, réautorise avant restitution, compare auteur, fiche et empreinte, vérifie la compatibilité des gabarits et refuse les anciens rejeux sans preuve. | Conserver les protections. Les droits au retour après relève, les anciennes files et l’arbitrage d’une version dépassée demandent encore V03/V10. |
| A06 | P0 | C/X5 — File `kp-boite-envoi` et rejets globaux, brouillon par fiche. `sw.js` peut ignorer la recherche dans son repli. La déconnexion explicite demande la suppression de deux caches sans attendre. Une erreur de quota est absorbée avant `removeItem`. | Risque de perte et de réattribution sur appareil partagé. Isoler compte et CIS, conserver la saisie jusqu’à écriture confirmée, rendre les rejets récupérables. T40–T41. |
| A07 | P0 | C/X1 — `prevoir` saute l’évaluation si une justification existe. `cockpit.poj` utilise les affectations brutes, sans exclusions. | Montrer les deux valeurs avec la même date et le même périmètre. Faire décider V04 quelles exceptions sont recevables puis aligner tests et affichages. |
| A08 | P0 | C/D — `planning/previsions.py` construit les prévisions à partir des créneaux existants et distingue les jours non planifiés, `plan.md` D12 indique contrôle applicatif des chevauchements de masques jour/mois sans contrainte DB. | Un jour non planifié ne doit pas devenir vert, risque de deux objectifs concurrents. Tester création concurrente, fermeture/réactivation, périodes partielles et disponibilité datée d'engin. |
| A09 | P0 | C — `organisation/selectors.py` prend le premier SDIS. `parametrage/views.py::_contexte` vérifie un rôle global pour le commun. `materiel/views_arborescence.py::_proprietaire` contrôle l’engin par CIS, le type par rôle global. | Une modification du type affecte les engins héritiers, même si l’application explicite aux copies filtre les CIS. Séparer délégation commune et modification locale. T15. |
| A10 | P0 | C — `audit/models.py` interdit `save` sur objet existant et `delete` instance, permissions admin view seulement, les opérations QuerySet/update, SQL et accès DB ne sont pas neutralisées par ces surcharges. | Immutabilité applicative partielle. Vérifier politiques réelles, droits DB/administration, événements sensibles et rétention, ne pas présenter le journal comme inviolable. |
| A11 | P0 | D/C/X — Cinq types, douze pages, huit réserves et pagination discordante. Le test du fichier réel vérifie des bornes de volume et le rejeu. | La conformité ligne par ligne demande une validation de source, de quantité et de rattachement. Voir §5. |
| A12 | P1 | C/D — `core/tableau_de_bord.py::construire` sélectionne et compose plusieurs blocs par rôles directs, garde et profil, ordre fixe des profils, `core/navigation.py` définit un menu de pilotage et des entrées à venir. | Bonne direction métier. Les profils formation, encadrement, admin et support ont besoin de scénarios spécifiques, vérifier cumul de rôles, priorité de travail, signaux et retours au contexte. Éviter la simple multiplication de menus. |
| A13 | P1 | C — `personnel/views.py::annuaire` tronque à 300 lignes, filtres q/statut/compétence/CIS, template cartes filtre `not a.fin` plutôt que période réelle et compte les compétences brutes. `plan.md` P10.5 prévoit tableau/cartes et filtres supplémentaires. | Une liste silencieusement tronquée et des badges datés inexacts nuisent à la gestion. Pagination serveur, filtres grade/équipe et indicateurs calculés à date. Ne pas afficher des restrictions médicales. |
| A14 | P1 | C — `parametrage/referentiels.py` expose de nombreuses catégories de référentiels (engins, types, postes, articles, emplacements, dotations, seuils, gabarits, planifications, créneaux, POJ, classeurs, équipes, chefs, compétences, tenues, grades, titres, motifs, messages, utilisateurs, habilitations, CIS/groupements — inventaire fonctionnel, pas un décompte contractuel). CRUD générique avec archive et vérification des dépendances dans `parametrage/views.py`. | Ne pas construire un deuxième CRUD. Vérifier champ par champ la modification, l'archivage, l'impact historique et la réactivation, distinguer « supprimer » d'« annuler/corriger ». |
| A15 | P1 | C/D — `registre/services.py::enregistrer_intervention` utilise numéro Systel unique par SDIS, crée rapports par engin et trace main courante, `valider` verrouille puis applique matériel, `corriger` conserve l'ancienne version. Aucun adaptateur Systel identifié dans l'arbre. | Ressaisie ou duplication inter-CIS possible selon la cardinalité réelle des interventions, import des données terminées à définir avec SDIS, sans toucher au temps réel. Recetter corrections et consommations. |
| A16 | P1 | C — `echanges/imports.py::IMPORTS` contient `ImportPersonnel`, `ImportCompetences`, `ImportArticles`, exports personnel, compétences, aptitudes, gardes, interventions, stocks et rapports RH. L’import de personnel programme par `transaction.on_commit` l’envoi d’un mot de passe provisoire par courriel. | La reprise AGATT/Excel des engins et historiques de garde et la réversibilité intégrale (§16) ne sont pas démontrées. Valider les formats et comparer ce mode d’activation au circuit d’invitation à usage unique. T17/T67. |
| A17 | P1 | C/D — `documents/types.py` comprend `note_service`, services de diffusion, accusé lecture et relance existent. `plan.md` P9.3 dit consignes à faire, `core/kiosque.py` lit des événements de main courante de catégorie CONSIGNE sur 72 h. | Éviter un deuxième système de diffusion. Compléter dates d'effet/expiration, ciblages et consignes de garde via documents et passation, après arbitrage sur la distinction entre consigne permanente et note de service. |
| A18 | P1 | C/D — `rh/urls.py` expose visites, aptitude, formations, émargement, habillement, dossiers, rapports, `rh/formations.py` organise sessions, inscriptions, clôture, report. les applications personnel et competences portent aussi les compétences et obligations. | Sources de vérité à vérifier — clôture de session versus saisie manuelle de maintien/compétence, aptitude/visite, dossier RH et document agent. Ne pas dupliquer. Tests de propagation et de correction. |
| A19 | P1 | X2 — Zéro demande suffit à obtenir « Tous confirmés ». La liste des prochaines gardes part bien des plannings publiés. | Calculer le dénominateur sur les affectations concernées et repérer les demandes manquantes ou périmées. Conserver le report du compte dédié B9. |
| A20 | P1 | C/D — `statistiques/views.py` fournit sept graphiques, filtres et export XLSX par graphique, `plan.md` P9.4 reste ouvert, P10.6 propose ECharts. | Rapport d'activité mensuel/annuel et état SPV pas couverts de bout en bout, graphes existants à conserver tant qu'un besoin démontré ne justifie pas une bibliothèque. |
| A21 | P0 | D/C — `spec.md` §20 fixe exigences de DPO/DSI, rétention, minimisation et support sans accès nominatif par défaut. Certaines durées explicitement à valider. Le dépôt ne suffit pas à démontrer leur application. | Traiter données d'aptitude, pièces, signatures, géolocalisation et fichiers importés comme sensibles, contrôler par projection et journalisation. Aucun dossier médical ni bilan médical victime. Pas de données réelles sans gate. |
| A22 | P0 | D/C — `/sante/` vérifie PostgreSQL, CI définie, Docker/worker/beat présents. Pas de preuve de restauration, mesure de charge, supervision et déploiement candidat lors de cet audit. | Les engagements de continuité du cahier des charges restent des cibles, recette de restauration et alertes worker/beat avant exploitation. |
| A23 | P1 | X — Les contrôles et les résultats de §2.3 remplacent les anciennes mesures pour cette revue. `test_saisie_en_heures_passe_minuit` dépend de l’heure de lancement. | Figer l’instant des scénarios temporels, inclure l’avant et l’après minuit à Cayenne, puis mesurer couverture, charge et parcours hors ligne. |
| A24 | P1 | C/D — `organisation/referentiels.py` dans le socle contient des valeurs pré-remplies de compétences, FMPA, postes, chargement réexécutable avec `update_or_create` pour plusieurs listes. `plan.md` D10 lie FPT SR→FPT et CCFM→CCF. | Les valeurs de démonstration ne sont pas des prescriptions du SDIS 973. Valider chaque règle (pas seulement la dotation) et empêcher réinitialisation de paramètres métier validés. |
| A25 | P1 | C — Les paramètres possèdent une date d’effet. Les objectifs sont lus par activation, modèle, jours et mois. Le parc courant fournit les véhicules hors réforme. | Reproduire une période publiée après changement de règle, d’affectation ou de disponibilité. Dater l’indisponibilité prévisionnelle et figer les références utiles. |
| A26 | P0 avant extension | X4/C — L’unicité de CIS porte sur groupement et code, le dictionnaire d’import sur le seul code en minuscules. La confirmation réanalyse les données mais la transition du lot et son journal suivent la transaction interne d’application. | Lever l’ambiguïté au rapprochement, verrouiller le lot et tester confirmation simultanée ou concurrente à l’abandon. T67. |
| A27 | P1 | X3/C — Le différentiel compare libellé et partie des emplacements existants. L’application copie aussi la couleur. Parent, ordre et photo d’une copie existante ne suivent pas systématiquement le type. | Définir les champs locaux et hérités, puis utiliser le même ensemble de modifications pour afficher et écrire. T37. |
| A28 | P0 | X6/C — `docker-compose.yml` ne transmet pas `KAZERN_CLES_CHIFFREMENT`, le backend SMS ni les clés VAPID. Avec les valeurs par défaut, le simulateur SMS journalise le texte et peut enregistrer un lien de confirmation comme envoyé. | Contrôler les secrets et canaux à l’exécution sur web et worker. Tester un envoi simulé distinct d’une livraison. T53/T78. |
| A29 | P1 | C/I — `notifications.services.executer_envoi` lit le statut puis appelle le fournisseur. Deux exécutions peuvent lire le même état en attente. | Réserver la tentative de façon atomique et traiter séparément l’accusé incertain. Mesurer les doublons avec deux travailleurs simulés. T53. |
| A30 | P0 sur poste partagé | X7/C — `planning/suivi.html` interroge le serveur toutes les 30 s. `comptes/inactivite.py` rafraîchit l’activité et `static/js/session.js` interprète aussi la fin de requête HTMX comme une activité. | Exclure les actualisations automatiques des deux calculs et tester deux onglets. Distinguer une borne en lecture seule d’une session nominative. T16/T50/T74. |

## 5. Rapprochement des fiches de Matoury

Le terme « armement » désigne à la fois les postes nécessaires à la garde et la dotation embarquée. Le scan porte sur le matériel et ses points de contrôle. Il ne permet de déduire ni effectif, ni qualification du personnel, ni seuil de POJ, ni fréquence des vérifications.

Les douze pages du [scan fourni](fiche_armement_type.pdf) ont été rendues avec Poppler puis relues visuellement. Le tableau compte les nœuds, lignes d’articles et contrôles du JSON par parcours récursif, y compris les reprises et les zéros. Les quantités physiques, les lignes importées après dédoublonnage et les points effectivement publiés ont des unités différentes.

| Type | Pages observées dans le scan | Pages déclarées | Nœuds | Articles | Contrôles | Réserve principale |
|---|---|---|---:|---:|---:|---|
| VSAV | 1 cellule, 2 tiroirs et latéraux, 3 et 10 conducteur | 1, 2, 3, 9 | 26 | 134 | 53 | Pages 3 et 10 de même intitulé et disposition. La page 2 est altérée en haut. |
| VSAV HR | 9, en-tête VASHR 002, cellule | 9, 8 | 19 | 87 | 53 | Les 8 nœuds conducteur, 18 articles et 53 contrôles repris du VSAV sont une hypothèse. La page 8 prolonge la fiche du fourgon. |
| FPT SR | 4 conducteur, 7 et 8 inventaire et suite | 4, 7, 8 | 26 | 138 | 64 | Quatre quantités nulles en cabine. Confirmer le sens et l’alias vers FPT. |
| CCFM | 5 cabine et coffres, 6 suite | 5, 6 | 12 | 79 | 0 | Cabine inventoriée, aucune feuille distincte de contrôles conducteur identifiée. |
| VID | 11 compartiments, 12 cabine et contrôles | 11, 12 | 16 | 47 | 45 | Deux rubriques « Compartiment droit », pli et occultations page 11. |
| **Transcription** | **12 pages** | **5 types** | **99** | **485** | **215** | **700 lignes avant application des conventions** |

Les pages 1, 3, 9 et 10 portent la date du 12/03/2024. Les en-têtes FPT SR, CCFM et VID indiquent respectivement les 23/10, 20/08 et 11/12/2024. Les pages de suite sont rapprochées par continuité visuelle. L’actualité de ces éditions en 2026 reste à confirmer.

| Réserve du JSON | Arbitrage demandé au référent matériel |
|---|---|
| A1 | Fournir ou valider la fiche conducteur HR, sa portée et l’exclusion des tiroirs et latéraux. Corriger la référence erronée à la page 9 comme conducteur. |
| A2 | Statuer sur le double libellé « Adulte » page 9. La transcription a interprété la seconde occurrence comme « Enfant ». |
| A3 | Confirmer les quatre zéros page 4. La décision D11 les affiche comme non dotés et les écarte des vérifications. |
| A4 | Documenter l’absence de partie conducteur CCFM et la conduite à tenir en attendant une source. |
| A5 | Identifier ou écarter explicitement la ligne sans désignation, quantité 1, à l’arrière page 5. |
| A6 | Confirmer la fusion des deux compartiments droits du VID et la position des articles hors caisses. |
| A7 | Obtenir une copie lisible du tiroir 1 page 2 et du VID page 11. Pointer individuellement les six et quatre quantités déduites dans `points_a_confirmer`. |
| A8 | Confirmer la correspondance CCFM/CCF et documenter aussi FPT SR/FPT. Vérifier le traitement si les deux codes coexistent. |

Le chargeur ajoute les manquants par chemin et libellé. Une quantité corrigée localement peut rester différente lors d’un nouvel import. Un renommage peut recréer une ancienne ligne. Les tests de non-écrasement et de rejeu sont utiles, mais la comparaison inter-éditions exige une référence stable. L’option `--generer` produit des brouillons. Une correction de l’arbre demande une revue de la version de fiche à publier et des engins personnalisés. La vérification visuelle couvre la pagination et les réserves identifiables, sans certification des 700 lignes.

## 6. Parcours par responsabilité

Les parcours ci-dessous combinent revue des routes, scénarios automatisés, simulations X1–X7 et captures. Les acteurs et les droits observés viennent du produit. Les modes de travail réels et leur fréquence relèvent des validations V01–V10.

| Profil / situation | Chaîne existante | Rupture à tester ou traiter | Résultat cible |
|---|---|---|---|
| Chef de centre, revue du mois | cockpit → calendrier/prévisions → créneau/candidats → publication → suivi | visibilité des jours non planifiés, dérogations, décisions en attente, retour cockpit, rapport d'activité absent | décision argumentée, plan publié, écarts explicites, historique, pas de gestes terrain imposés |
| Chef de garde, relève | garde du jour, confirmations, main courante, passation, kiosque, anomalies | couverture incomplète/confirmation non émise, passation non reçue, disponibilité technique distinguée du temps réel | feuille publiée fiable, faits horodatés, actions à prendre, réception tracée |
| SPV hors garde | espace agent → disponibilités/plages → mes gardes → confirmer/échange → obligations/documents | session expirée, garde modifiée après réponse, conflit avec absence, même agent dans deux CIS | actions personnelles simples, retour clair, aucun accès RH indu |
| Conducteur/équipier, en garde | engins et matériel → choisir engin → fiche/partie → signer → synchroniser | mauvais gabarit, double compte sur appareil, version modifiée, quota, photo, perte réseau | saisie terrain fiable, différenciation brouillon/signée localement/reçue, anomalies tracées sans fausse conformité |
| Chef d'agrès, après intervention | registre → rapport engin → soumettre → retour/correction | accès selon engagement et garde, validation concurrente, consommation unique | rédiger une fois, correction versionnée, effets stock atomiques |
| Référent matériel | parc → armement type/personnalisé → différentiel → gabarit → anomalies/stock/péremptions | changement partagé, historique d'attendus, cycle de réassort, permissions photos | maîtriser la dotation sans modifier les fiches signées, suivi jusqu'à clôture |
| Gestionnaire RH | tableau → agent/visite → dossier/import → formation/habillement → export | coordonnée inter-CIS, correction d'une absence, traçabilité dossier, nouveaux agents | traitement des échéances et dossiers, aucune donnée médicale hors projection prévue |
| Référent aptitude | tableau SSSM → visite → décision → impact éligibilité | accès aux restrictions, séparation dossier agent et dossier de santé, date d'effet | seuls les destinataires autorisés voient le détail admissible, cadre reçoit une décision utile et non un diagnostic |
| Référent formation | conformité → session/calendrier → inscription → émargement → clôture | session annulée/replanifiée, doublon de maintien, propagation POJ | compétences et obligations à jour à partir d'une validation unique |
| Encadrement / admin / support | statistiques/paramétrage/exploitation selon rôle | cockpit propre, consolidation, modification d'un type commun, accès support nominatif | rôle explicite, périmètre contrôlé, accès support exceptionnel seulement si autorisé |
| RH et chef, fin de mois | compteurs planning + interventions + formation + statistiques | absence de chaîne dédiée état SPV, export paie et rapport complet | état contrôlable et verrouillable selon règles locales, aucune paie calculée sans validation |

### 6.1 Ce que montrent les écrans

Sur les captures de démonstration à 390 px sur `0eae9b8`, la page d’accueil agent mesurait 1 689 px de haut, celle du compte de garde 3 146 px, celle du chef 5 258 px, le tableau RH 6 166 px et le tableau aptitude 9 191 px. L’annuaire du chef atteint 12 029 px. Ces hauteurs dépendent du jeu de données. Le premier écran suffit à l’agent pour trouver ses prochaines gardes et l’action de disponibilité. Sur les autres profils, la distance entre un chiffre et la ligne à traiter mérite une mesure en situation.

- **Chef de centre.** La carte intitulée « POJ aujourd’hui » associe une proportion du jour et un cumul de postes manquants sur huit jours. Donner une période à chaque valeur et faire ouvrir le premier créneau concerné. Dans `cockpit.frise`, le pire manque par type et la somme par jour ont aussi des unités différentes.
- **Chef de garde.** La première campagne affichait « Chef d’agrès » pour le compte de garde. La nouvelle affiche « Chef de garde », 31 confirmations en attente et 6 vérifications à faire. La page suivante précise que ce compte est alors hors garde et en lecture seule. Distinguer les tâches de l’équipe et celles que la personne peut exécuter maintenant. Rendre lisibles ensemble le poste actuel et la responsabilité de supervision, puis permettre d’atteindre la passation et les refus sans parcourir toutes les tuiles.
- **Agent et référent matériel.** La liste des vérifications annonce son usage sans réseau. L’enregistrement du service worker, l’achèvement du préchargement et la persistance de la file doivent conditionner cette promesse. Les tests de droits à la réception ne prouvent aucun de ces trois états.
- **RH et aptitude.** Les tuiles distinguent les échéances et les raccourcis. Les onglets débordent horizontalement dans leur bandeau sur mobile. Rendre visible l’onglet actif au retour, lier chaque compteur à une liste filtrée et maintenir le focus après traitement.
- **Formation, encadrement et support.** `core/tableau_de_bord.construire` choisit un intitulé dans `ORDRE_PROFILS` mais ne construit pas de bloc dédié à ces trois rôles seuls. Vérifier leurs tâches récurrentes avant d’ajouter des panneaux. Le parcours formation dispose déjà du calendrier et des séances.

### 6.2 Cycle de vie des données

| Objet et point d’entrée | Opérations repérées | Limite observée ou preuve manquante |
|---|---|---|
| Agent et éléments liés · `personnel/urls.py` | Création, modification, ajout par nature, invitation, dépôt, rectification | Pas de parcours symétrique évident pour corriger ou terminer chaque rattachement, titre, absence et engagement. L’import refuse le transfert. Montrer le chemin RH autorisé. |
| Compétence, séance et aptitude · `rh/urls.py` | Session, inscription, émargement, clôture, rendez-vous et résultat | Rapprocher les changements après clôture, les échéances et les décisions à date. `rh.visites.suivi` filtre les décisions futures, `personnel.selectors.echeances` classe par date sans la même borne. |
| Planning et créneau · `planning/urls.py` | Créer, générer, affecter, retirer, publier, échanger et verrouiller | Correction et annulation de période publiée avec notification, règle historique et calendrier abonné à recetter. |
| Parc et armement · `parametrage`, `materiel` | Création, réforme, remise en service, archivage, restauration, copie et propagation | Distinguer modification du type et exception locale. L’historique des statuts ne couvre pas à lui seul les indisponibilités futures. |
| Fiche, rapport, document | Gabarits et versions, signature, conflit, renvoi, correction, diffusion, accusé et archivage selon objet | Conserver les états signés et verrouillés. La correction doit créer une trace liée. Recalculer les seuls écarts de mouvement et contrôler les doubles validations. |
| Paramètres et échanges | Édition générique, dépendances protégées, aperçu Excel, confirmation, abandon | Deux accès aux créneaux et groupes, via planning et paramétrage. Vérifier les invariants communs. Traiter les paramètres déjà utilisés par nouvelle date d’effet. |

## 7. État fonctionnel global sur `main`

Les statuts fins et les dépendances figurent dans [tasks.md](tasks.md). Une réussite sur un scénario synthétique a une portée limitée à ses conditions initiales.

| Domaine de spec.md | État observé | Reste / vérification |
|---|---|---|
| §1 comptes, sécurité, organisation | implémenté substantiellement | A02–A06, A09–A10, A21, séparation support, démo/2FA, récupération comptes |
| §2 personnel/RH | implémenté, compléments RH développés | A03, A13, A18, correction/archivage, accès champs et exports |
| §3 compétences/formation | moteur + sessions/maintien développés | données réglementaires locales, corrections et clôture, test intermodules |
| §4 planning | génération, affectation, publication, échanges, disponibilités et plages | recettes blocages, historique, publication/annulation, dérives de date |
| §5 confirmations | suivi, liens, relances et notifications | D7 à confirmer métier, rejouabilité/ancienne affectation/canaux |
| §6 POJ | `previsions.py`, `ObjectifPOJ`, carte/frise et alertes | A07–A08, disponibilités techniques datées, non planifiés |
| §7–8 registre/rapports | saisie, main courante, passation, rapports PDF, kiosque | A15/A19, import et correction, protection victime et export |
| §9–10 engins/vérifications | arbres, stocks, anomalies, gabarits, hors-ligne | A05–A06/A11, provenance armement et versionnement, CRUD et couverture terrain |
| §11 consignes | briques documents/notes/lecture et main courante | dates, ciblage, expiration et synchronisation kiosque/passation à définir |
| §12 activité SPV | sources et compteurs partiels | état mensuel consolidé, règles locales datées, corrections, export RH/paie |
| §13 pilotage/rapports | cockpit + statistiques + exports partiels | rapport d'activité PDF/XLSX/CSV complet, périodicité et consolidation |
| §14 notifications | préférences, push/SMS/email, suivi et tâches | preuves fournisseur, plafonds, nouvelles tentatives, relances, sécurité liens |
| §15 administration multicentre | référentiels et portée organisationnelle existants | distinction CIS/SDIS, deuxième centre de recette, duplication sûre |
| §16 échanges | import/exports Excel partiels | formats réels AGATT/Systel, import des engins et gardes, réversibilité complète |
| §17–22 transverses | fondations, tests et CI existants | A01–A10, A21–A23, jalons, mesures et validation DSI/DPO |

Le plan P10.2bis contient aussi des pistes entretien bâtiment, demandes groupement, réunions, plan d'actions, avancement, intégration et entretiens. Elles ne sont pas considérées comme des besoins validés de Matoury — les qualifier à partir des responsabilités et documents réels. Certaines peuvent être couvertes par anomalies, documents, formation ou tâches existantes, sans créer un module distinct.

## 8. Registre des risques et validations métier

| Risque | Impact | Probabilité estimée (qualitative) | Mesure / preuve |
|---|---|---|---|
| R01 fuite de données ou droits croisés | critique | plausible sur multicentre ou multi-rôle | A02–A06/A09, matrice d'accès et essais appareil partagé |
| R02 POJ faussement couvert | critique | plausible si dérogation/absence/non planifié | A07–A08, scénario absence et qualification expirée |
| R03 dotation erronée | élevée | plausible au vu des réserves | A11/A24/A27, validation du scan et comparaison des versions |
| R04 régression non détectée | élevée | plausible | A01/A23, corriger les échecs et publier la preuve du candidat |
| R05 indisponibilité, perte de données | élevée | non quantifiée | A06/A22, restauration, réseau faible, sauvegarde et file de tâches |
| R06 données personnelles non minimisées | élevée | plausible | A21, cartographie, projections, politiques de conservation, DPO |
| R07 doublons/ressaisie entre Systel/AGATT/Kazern | élevée | plausible (formats non accessibles) | A15/A16, accords interfaces, imports idempotents |
| R08 dérive du produit/complexité | moyenne | élevée si toutes pistes P10 implémentées sans arbitrage | A12/A17/A20, privilégier extension et recette des chaînes |

Les arbitrages suivants conditionnent chacun les tâches concernées. Consigner pour chaque réponse l’autorité, la date d’effet et un exemple de recette anonymisé.

- **V01** — DSI/DPO, propriétaire des référentiels, rôle du centre et autorisation de traitement/hébergement, circuit du support et archivage public.
- **V02** — effectifs, types/identifiants de parc, régimes et heures réels de garde, correspondance des rôles et cumuls, accès lors des affectations multiples et anciennes.
- **V03** — Référent matériel et responsable habilité. Version applicable des fiches, huit réserves, qualification des contrôles critiques, fréquence, signatures et suivi des anomalies.
- **V04** — référentiel officiel des emplois, permis, aptitudes, FMPA, dérogations, POJ par type, créneau/saison, absence et remplacement, qui valide et à quelle date.
- **V05** — délais de confirmation, règles de relance et budget/canaux, limites d'information sur les écrans partagés.
- **V06** — documents/papier réels de passation, registre/rapports, notes/consignes, circuit de validation et correction, participation de plusieurs CIS à une intervention.
- **V07** — formats réels d'exports AGATT, Systel, mySTART+, RH/paie, fréquence et possibilités d'import, droit d'utilisation. Aucun endpoint ni schéma supposé.
- **V08** — décompte SPV — natures, taux/arrondis et dates d'effet, validation et traitement des régularisations, pas de rémunération automatique sans règles approuvées.
- **V09** — priorités des outils P10.2bis, modèle de rapport d'activité, KPI et définitions, destinataires des exports.
- **V10** — poste/mobiles/réseau réels, gestion des appareils partagés, conservation locale des brouillons, procédures dégradées, règles de reprise.

## 9. Qualité et décision de livraison

La cible de 95/100 du standard s’applique aux domaines critiques. Les preuves locales permettent de statuer sur des contrôles précis. Il manque une pondération approuvée et les mesures de terrain pour produire des notes globales comparables. Les notes anciennes restent dans `plan.md`. Une note non mesurée ne vaut pas validation.

| Domaine | Preuve et limite actuelle | Preuve de sortie |
|---|---|---|
| Sécurité et confidentialité | T12–T14 et T39 renforcés. Risques A06, A09, A10, A21, A26, A28 et A30. | Matrice A/B par action et champ, révocation, compte partagé, droits DB et revue DSI/DPO. |
| Performance | Budgets de requêtes testés sur la démo, distincts des délais sous charge. | T77, mesures par profil et volume, p95 et poids hors cache. |
| Architecture et maintenance | 16 applications cohérentes. Projections et décisions de droits à rapprocher. | X1 et X4 corrigés, contrôle des paramètres passés et des dépendances transversales. |
| UX et accessibilité | Premiers écrans et navigation examinés. Contrastes de certaines paires testés à 4,5 dans `core/charte.py` malgré l’ambition renforcée de §19. | Clavier, lecteur d’écran, zoom, contraste rendu, thèmes, geste tactile et atelier Matoury. |
| Exploitation | Sonde SQL, volumes et ordonnanceur présents. Configuration incomplète dans le Compose fourni. | Démarrage avec secrets de recette, panne worker, restauration base, médias et clés, retour arrière chronométré. |
| Indexation interne | En-tête et balise de non-indexation prévus, tests du socle. | Vérifier aussi connexion, invitation, pages d’erreur et téléchargements via le proxy. |
| Code et tests | Analyse statique réussie, formatage et suite à remettre au vert. | T06/T76, rapport par révision, propriétés métier, concurrence et tests navigateur. |
| Documentation | Références rapprochées. Le README présente encore des modules existants comme futurs. Les deux copies de l’armement peuvent diverger. | Source canonique, guide de correction, preuve d’exploitation et compte rendu V01–V10. |

## 10. Ordre de reprise

1. Reproduire les échecs du §2.3 sur un candidat propre et conserver les réussites des nouvelles protections. Distinguer régression de performance, hypothèse de fixture et défaut de comportement.
2. Sécuriser la persistance hors ligne et le démarrage chiffré. Faire arbitrer la couverture, les délégations communes et la transcription. Contrôler le kiosque et le différentiel avant leur usage comme aides à la décision.
3. Rejouer une relève complète sur Matoury avec les personnes habilitées. Rapprocher un mois d’activité de référence et les exports selon V07–V09. Refaire la recette avec un second centre fictif, puis éprouver restauration et charge.

**Avis de livraison** — Les preuves actuelles justifient la poursuite de la recette. Les anomalies reproduites, les validations locales encore ouvertes et l’absence de restauration démontrée empêchent de qualifier une bascule en production.
