# KAZERN PILOT — Exigences fonctionnelles et non fonctionnelles

Trait d'Union Studio · CIS Matoury · 12 décembre 2026 · v0.1, spécification à valider

## 1. Cadre et conventions

Ce document complète le `spec.md` du dépôt (v2.0, 08/12/2026) et le `plan.md`, sans les abroger. Il répond aux constats A01–A25 de [audit.md](audit.md). Baseline : [main, 305597bd2930ee0ee3764c4751710d85e3ec5028](https://github.com/beaudelaire1/kazern-Pilot/tree/305597bd2930ee0ee3764c4751710d85e3ec5028). La branche par défaut diverge ; aucun code ni test applicatif n'a été exécuté dans cet audit. La CI est bloquée par la facturation selon le porteur du projet ; aucune régression n’est déduite de ce statut. Une campagne locale équivalente peut fournir les preuves en attendant le rétablissement de GitHub Actions. Les besoins issus de `spec.md` constituent des propositions de cadrage ; les règles locales nécessitent validation V01–V10 (audit §8). Le présent document n'est pas une attestation de conformité.

P0 : intégrité, sécurité, fiabilité et mise en service ; P1 : parcours et périmètre initial ; P2 : amélioration conditionnée par usage. Une exigence peut concerner un composant existant à sécuriser ou recetter. Les critères ci-dessous sont des critères cibles, pas des résultats acquis. `Étant donné / lorsque / alors` décrit des scénarios de recette ; les seuils non approuvés ne deviennent pas des règles implicites. Les IDs RF/RNF restent stables.

### 1.1 Périmètre du produit

Kazern Pilot organise et documente les activités de gestion du centre avant et après intervention. Systel demeure le système opérationnel pendant l'intervention. Ne pas introduire d'alerte opérationnelle, de dispatching, de commandement, de dossier médical ou de calcul de rémunération autonome. L'application n'est pas l'autorité réglementaire : elle applique des référentiels datés validés. Cible initiale mono-CIS Matoury, extensibilité à plusieurs CIS d'un même SDIS ; pas de mutualisation automatique entre SDIS.

### 1.2 Acteurs et responsabilités à confirmer (V01–V02)

| Acteur identifié | Besoin principal | Limites |
|---|---|---|
| Chef de centre | Arbitrage, pilotage, validation et suivi | Périmètre habilité ; pas d'accès médical par rôle hiérarchique |
| Chef de garde | Préparer et transmettre la garde, suivre écarts et anomalies | Garde/centre concerné ; pas d'édition des règles communes |
| Agent / SPV | Disponibilités, gardes, confirmations, obligations, documents | Ses données et actions autorisées ; aucun accès RH implicite |
| Conducteur, équipier, chef d'agrès | Vérifications attribuées, rapport de l'agrès | Qualification, garde, affectation et engin selon politique approuvée |
| Référent matériel | Dotation, inventaire, anomalies, contrôles | Périmètre matériel ; publication des règles selon délégation |
| Gestionnaire RH | Dossiers, absences, visites, engagements, états | Projections minimales ; pas de restrictions médicales détaillées |
| Référent aptitude | Décisions et échéances admissibles | Détail admissible selon DPO ; pas de dossier médical |
| Référent formation | Sessions, compétences, maintien et échéances | Périmètre et référentiel approuvés |
| Encadrement, administrateur, support TUS | Consolidation, configuration, exploitation | Séparation fonctionnelle et technique ; accès nominatif support exceptionnel |

Le cumul des rôles n'autorise jamais le produit cartésien de tous les rôles et centres. Les intitulés ne préjugent pas de l'organigramme réel du CIS.

## 2. Socle, comptes et organisation

### RF-01 — Baseline et configuration d'instance (P0 ; A01, A09 ; V01)
Le projet doit désigner une révision canonique, documenter sa divergence et vérifier les apports uniques avant toute fusion. Le système doit distinguer instance SDIS, groupement, CIS et habilitation datée. Une instance ne doit pas choisir silencieusement le premier SDIS lorsque sa configuration est incohérente.
- CA-01a : clone propre sur SHA désigné, CI déclenchée et résultat consultable ; l'écart de branches est inventorié, aucune perte de données armement.
- CA-01b : config SDIS manquante ou multiple non autorisée : refus explicite et journal technique sans données nominatives.
- CA-01c : jeu de recette A/B, un seul SDIS, fonctionne sans changer le code ; le pilote mono-CIS n'affiche aucun sélecteur inutile.

### RF-02 — Habilitations et cloisonnement (P0 ; A02–A04, A09 ; V01–V02)
Pour chaque action, lecture, écriture, téléchargement, export, fragment HTMX, job et synchronisation, le système doit vérifier le rôle requis, sa portée sur la ressource et sa validité temporelle. Consultation de soi et gestion déléguée sont distinctes. Les champs sensibles sont filtrés au serveur ; une interface masquée n'est pas un contrôle d'accès.
- CA-02a : utilisateur cadre A et simple agent B, annuaire B accessible suivant politique : téléphone et opérations RH non autorisés restent absents du HTML, fragments et export.
- CA-02b : droit RH dans A ne permet pas de gérer sa propre fiche B hors délégation ; lecture personnelle autorisée selon politique.
- CA-02c : affectation terminée ou future, CIS inactif, UID manipulé, accès direct au téléchargement et job différé : aucune donnée ni effet hors périmètre.
- CA-02d : une édition de référentiel SDIS exige le droit explicite de portée commune ; un rôle local ne peut modifier le commun par défaut.

### RF-03 — Cycle de vie des comptes (P0 ; A21)
Conserver les comptes/invitations, TOTP, sessions et inactivité existants. L'activation, la désactivation, la réinitialisation et le changement de rôle doivent être tracés et révoquer les accès devenus invalides. Aucun secret ni compte démo utilisable en production.
- CA-03 : essais compte actif/inactif, invitation expirée/rejouée, TOTP, révocation, expiration de session, redirection locale sûre, échec sans fuite de secrets. La désactivation invalide aussi les liens et autorisations hors ligne selon RF-13.

### RF-04 — Journal et historique (P0 ; A10, A25 ; V01)
Tracer les décisions sensibles avec acteur, date, centre, ressource, opération et motif lorsque nécessaire ; éviter d'enregistrer le contenu sensible brut. Les utilisateurs fonctionnels ne peuvent ni réécrire ni effacer le journal. Prévoir une purge autorisée et tracée conformément aux règles de conservation.
- CA-04 : édition/suppression via vues, ORM en masse et rôle DB applicatif testées ; accès de maintenance contrôlé ; historique de décisions conservé et consultation limitée. Les événements requis sont testés, la purge prévue validée par DPO.

## 3. Personnel, aptitude, RH et formation

### RF-05 — Dossier personnel et annuaire (P1 ; A03, A13, A18 ; V02)
L'annuaire doit représenter le personnel à une date et dans un périmètre explicites, permettre recherche et pagination serveur, filtres pertinents (grade, équipe, statut, compétence si disponibles) et fiche agent cohérente. Création, modification, fin d'affectation, réactivation/correction doivent être distinctes de la suppression destructive. L'espace personnel doit présenter données, obligations, demandes et documents autorisés.
- CA-05 : 301+ agents synthétiques, accès à tous par pagination ; filtre combiné et retour au même état ; affectations passées/futures correctement indiquées ; droit par champ respecté ; rectification et archive historisées ; accès propre sans habilitation RH.

### RF-06 — Aptitude et échéances (P0 ; A18, A21 ; V01, V04)
Le référent aptitude doit enregistrer les décisions admissibles et dates applicables ; les RH reçoivent uniquement la décision et les dates requises (D2 du plan, à confirmer). Le moteur doit distinguer absence de décision, expiration, restriction et autorisation sans inventer de règle. Pas de diagnostic ni de dossier médical.
- CA-06 : décision datée et correction historisée ; expiration requalifie une affectation ; RH, chef et agent ne voient que leur projection autorisée, y compris en PDF/XLSX et notifications.

### RF-07 — Compétences, qualifications et formation (P1 ; A18, A24 ; V04)
Maintenir un référentiel validé, daté, comprenant les conditions de poste, permis, aptitudes et maintien applicables. Réutiliser les sessions/inscriptions/émargements/clôtures existants pour produire les validations de compétence et heures, sans double saisie. Les corrections doivent remonter aux obligations, à l'éligibilité et aux prévisions.
- CA-07 : session créée, replanifiée, annulée, clôturée deux fois et corrigée ; aucun double maintien ; compétence valable à date et échéance justifiée ; nouvelle donnée invalide entraîne un recalcul ; référentiel de démo distinct du référentiel officiel.

### RF-08 — Habillement et dossier RH (P1 ; A18, A21 ; V02, V09)
Conserver demandes, stock/dotation tenue, visites, dossiers et rapports RH existants. Permettre les transitions de demande, attribution, retour/remplacement et corrections qui sont effectivement utilisées ; ne pas créer un inventaire EPI parallèle sans besoin établi. Les pièces ne sont accessibles qu'aux personnes autorisées.
- CA-08 : une demande réelle simulée de bout en bout, mouvements et quantités cohérents, annulation/correction sans perte historique, accès direct et export refusés hors périmètre. Si un état n'est pas pertinent localement, le retirer du parcours après validation plutôt que l'imposer.

## 4. Gardes, confirmations et prévisions

### RF-09 — Programmation (P0 ; A07, A24, A25 ; V02, V04)
Créer les créneaux, recueillir disponibilités/plages, générer une proposition reproductible, vérifier candidats, absences, chevauchements, éligibilité et règles locales. Toute dérogation autorisée concerne une règle explicitement dérogeable, non un blocage de qualification/aptitude. Publication et révisions doivent être historisées.
- CA-09a : génération identique sur entrées/règles identiques ; conflits de deux affectations concurrentes refusés en DB ou transaction.
- CA-09b : agent inéligible non affectable ; une alerte dérogeable exige le motif et habilitation définis ; changement de règle n'altère pas rétroactivement une garde publiée sans correction explicite.
- CA-09c : créneau créé, modifié, publié, remplacé et annulé selon workflow validé ; feuille du jour, espace agent, confirmations et exports convergent.

### RF-10 — Disponibilités, échanges et confirmations (P1 ; V02, V05)
L'agent doit saisir ses disponibilités, les modifier selon les délais approuvés, consulter ses gardes et répondre aux demandes. Le système doit différencier demande non émise, en attente, confirmée, refusée, et devenue obsolète. La fenêtre J-5 à J-1 et relance J-1 figurent dans D7 ; validation locale nécessaire. Les échanges suivent l'arbitrage réel du centre.
- CA-10 : changement de garde après confirmation, refus, absence de réponse, lien expiré/rejoué, échange simultané et changement de centre ; aucune confirmation transférée à une affectation différente sans règle explicite ; compteur affiche le bon dénominateur.

### RF-11 — Prévision POJ (P0 ; A07–A08, A25 ; V04)
Calculer la couverture par type d'engin, créneau et saison selon D9/D12, à partir de la planification, de l'éligibilité à la date et de la disponibilité technique admissible. L'application doit distinguer brouillon, publié, non planifié, objectif non défini et données manquantes. La prévision n'est pas un état opérationnel temps réel.
- CA-11a : agent affecté avec dérogation de repos, devenu inéligible avant le créneau : ne compte pas comme éligible.
- CA-11b : absence, expiration, indisponibilité technique datée, créneau partiel, type sans objectif et journée non planifiée donnent des résultats explicables et distincts.
- CA-11c : deux objectifs simultanément saisis, actifs, de même portée et périodes chevauchantes sont refusés ; activation/restauration soumise au même contrôle.
- CA-11d : le chef voit les écarts et leurs causes, peut accéder au créneau et arbitrer ; les historiques conservent les règles de référence.

## 5. Parc, armement et vérifications

### RF-12 — Référentiels de dotation et parc (P0/P1 ; A11, A14, A24 ; V03)
Gérer types, véhicules, compartiments, articles, quantités, points de contrôle et surcharges d'engin via les composants actuels. Conserver source, version et décision de chaque modification ; importer en brouillon les cinq types transcrits. L'armement matériel et l'armement en personnels restent deux concepts indépendants.
- CA-12a : les cinq fiches originales sont confrontées au JSON et les huit réserves arbitrées avec preuve ; aucun ajout générique ; alias FPT SR/FPT et CCFM/CCF approuvés ou corrigés.
- CA-12b : quantité zéro et point qualitatif traités conformément à la décision locale ; hiérarchie et ordre préservés ; aucun attendu incertain affiché comme validé.
- CA-12c : changement du type affiche différentiel, choix de conservation des surcharges, impact sur futurs gabarits ; fiche déjà signée reste identique.

### RF-13 — Vérifications et hors ligne (P0 ; A05–A06, A11 ; V03, V10)
Attribuer les parties et gabarits valides selon engin, centre, date et acteur. Conserver brouillon, signature, envoi et réception comme états distincts ; détecter doublon, conflit et changement de version. Réautoriser côté serveur avant toute lecture de réponse d'idempotence et écriture. L'appareil doit isoler les comptes et les données de travail.
- CA-13a : UUID déjà vu soumis par un autre utilisateur/centre, gabarit d'un autre type ou CIS et gabarit non publié : refus sans révéler l'existence ni le contenu de la fiche.
- CA-13b : même utilisateur rejoue un paquet identique : même résultat sans double effet ; charge différente avec même identifiant : conflit explicite.
- CA-13c : perte réseau avant et après signature, fermeture/réouverture, stockage saturé, session expirée, déconnexion A puis connexion B : pas de perte silencieuse ni fuite ni réattribution à B. Brouillons et pièces soumis à politique V10.
- CA-13d : états visibles et actions de reprise ; aucune fiche non reçue présentée comme reçue ; anomalie créée selon règle locale ; arbitrage tracé et fiche signée non modifiée.

### RF-14 — Inventaire, anomalies et maintenance (P1 ; A11, A14 ; V03, V09)
Conserver stocks par mouvements, seuils, péremptions, consommations et anomalies. Prévenir les doubles mouvements, gérer corrections et rapprochement. Lier indisponibilités techniques datées aux prévisions et suivre les anomalies jusqu'à la clôture selon responsabilités approuvées.
- CA-14 : entrée, consommation, retour, inventaire/correction et clôture simulés ; mouvement unique malgré relance ; état du stock explicable ; modification historique interdite hors procédure de correction ; alerte et résolution liées au bon engin/CIS.

## 6. Registre, rapports, passation et consignes

### RF-15 — Registre et rapports d'intervention (P1 ; A15, A21 ; V06–V07)
Enregistrer les interventions terminées, les engins et le personnel selon données autorisées ; permettre rapport par agrès, soumission, validation, retour et correction versionnée. Réutiliser la main courante et les consommations sans double saisie. Le numéro Systel et sa portée d'unicité sont à valider ; pas de flux temps réel.
- CA-15 : un rapport brouillon puis retourné, validé, corrigé ; deux validations concurrentes ne doublent ni stock ni rapport ; ancienne version consultable par autorité ; PDF correspond à sa version. Cas multi-CIS de V06 testé, aucun contenu médical victime.

### RF-16 — Garde, passation et kiosque (P1 ; A19 ; V05–V06)
Produire la feuille de garde publiée, main courante et passation à recevoir selon circuit local. Kiosque lecture seule, sans brouillon ni information sensible superflue, signalant fraîcheur et état de données. Le compte dédié reste reporté par décision B9, à réarbitrer avec DPO.
- CA-16 : aucune demande émise ne donne « Tous confirmés » ; garde sans affectés et demandes en attente distinctes ; perte réseau/rafraîchissement échoué visible ; passation reçue et horodatée ; poste partagé ne divulgue pas de données interdites.

### RF-17 — Documents et consignes (P1 ; A17 ; V05–V06)
Étendre le circuit documents existant (types, versions, validation, diffusion, accusé lecture, relance) à la consigne de service si applicable ; dates d'effet, d'expiration, audience et état de lecture. Une consigne de garde doit être réutilisée par passation/kiosque sans duplication indépendante.
- CA-17 : note brouillon non diffusée ; publication à l'audience voulue, expiration, correction et nouvelle version ; accusé relié à version ; relance seulement aux destinataires pertinents ; consigne active visible selon politique sur kiosque, aucune note privée.

## 7. Pilotage et échanges

### RF-18 — Cockpits et parcours par métier (P1 ; A12–A13, A20 ; V02, V09)
Conserver le cockpit existant et fournir pour chaque profil des tâches, décisions et informations adaptées à sa responsabilité, état de fraîcheur et accès direct à la résolution. Un profil mixte doit pouvoir choisir le contexte de travail sans obtenir plus de droits. La navigation secondaire ne duplique pas les modules existants.
- CA-18 : tests de parcours §6 de l'audit, sur mobile et desktop ; agent répond à une demande, chef traite un écart, matériel traite une anomalie, RH une échéance, formation une session, aptitude une décision ; aucune action non autorisée ; retour à la liste avec filtres et état.

### RF-19 — Activité SPV (P1 ; A20 ; V08)
Consolider les sources gardes/interventions/formation validées selon règles locales de décompte approuvées et datées. Fournir détail, correction motivée, validation/verrouillage mensuel et export RH/paie au format agréé. Ne pas inventer taux ni règles d'arrondi ; pas de paie calculée par défaut.
- CA-19 : rapprochement avec un mois de référence validé ; chaque ligne justifiable par source et règle ; revalidation n'ajoute pas de doublon ; correction après verrouillage contrôlée ; export validé par destinataire et conformité des droits.

### RF-20 — Statistiques et rapport d'activité (P1 ; A20 ; V09)
Maintenir les graphiques et exports présents, définir KPI avec dénominateur, période et provenance, produire rapport mensuel/annuel PDF/XLSX/CSV selon modèle approuvé. Consolider au niveau habilité sans double compter les agents/interventions multicentres. Aucune obligation d'adopter ECharts sans démonstration de besoin.
- CA-20 : chiffres rapprochés aux données sources ; absence de données distincte de zéro ; filtres et exports identiques ; rapport complet généré en moins de 60 s sur volumétrie approuvée (spec O6) ; aucun détail personnel non autorisé dans les agrégats.

### RF-21 — Imports, exports, interopérabilité (P1 ; A15–A16 ; V07)
Réutiliser les prévisualisations et validations existantes. Ajouter seulement les imports AGATT/Excel nécessaires (engins, gardes/historique) et un adaptateur Systel si formats et droits confirmés ; conserver origine, version, dédoublonnage, erreurs par ligne et réversibilité. Éviter les ressaisies et toute dépendance non contractuelle.
- CA-21 : fichier réel anonymisé conforme ; erreurs avant validation ; répétition identique sans doublon ; modification concurrente après prévisualisation détectée ; import et export hors périmètre refusés ; extraction complète autorisée et réimport testés selon convention.

### RF-22 — Notifications (P1 ; V05)
Réutiliser canaux et préférences existants ; définir événement, destinataire, délai, priorité, retry et repli selon règles locales. Contenu minimal et lien autorisé, pas de secret ni de donnée médicale ; plafonds et coûts documentés.
- CA-22 : double événement, provider indisponible, lien périmé, destinataire devenu inactif, opt-out lorsque applicable ; une notification logique, statut d'envoi fiable, alertes et reprise sans spam.

### RF-23 — Paramétrage et extensibilité (P0/P1 ; A09, A14, A24–A25 ; V01–V04)
Compléter le CRUD existant selon domaine : lecture, création, correction, désactivation/réactivation, suppression uniquement sans dépendance et si autorisée. Préserver les données historiques. Autoriser la duplication contrôlée de référentiels vers un nouveau CIS, sans copier personnes, secrets ou historiques par défaut. Les paramètres locaux sont datés, leur propriétaire et portée explicites.
- CA-23 : CIS B créé par configuration sans patch, données A invisibles par défaut ; mêmes libellés locaux autorisés si modèle le permet ; pas de modification historique ; aucun type partagé modifiable par rôle local non délégué ; une modification de règle identifie les éléments impactés avant publication.

### RF-24 — Extension conditionnelle (P2 ; A12, A20 ; V09)
Les pistes du plan P10.2bis (bâtiment, demandes groupement, réunions, plans d'actions, avancement, intégration, entretiens…) doivent être qualifiées avant d'être implémentées. Étendre un module existant lorsque le besoin est couvert, documenter les tâches réellement manquantes.
- CA-24 : pour chaque piste, acteur, fréquence, document actuel, valeur, source de vérité, risque, règle validée et décision construire/réutiliser/rejeter ; aucun module créé uniquement pour remplir le menu.

## 8. Exigences non fonctionnelles et critères de sortie

| ID | Priorité | Exigence / critère mesurable |
|---|---|---|
| RNF-01 | P0 | Sécurité : modèle de menaces, revue permissions par objet/champ, CSRF, XSS, fichiers, sessions, secrets, dépendances, limites et journal ; tests négatifs sur tous accès sensibles et voies HTMX/PWA/export/job ; aucun risque critique ouvert sans traitement. Utiliser OWASP ASVS comme référentiel de vérification approprié, sans prétendre à une certification. |
| RNF-02 | P0 | Confidentialité : DSI/DPO valident cartographie, finalités, base de traitement, hébergement, durées, droits, sous-traitance, sauvegardes et accès support. Appliquer minimisation et conservation approuvées, y compris fichiers/cache/backups. Démo synthétique, aucune donnée réelle sans autorisation. |
| RNF-03 | P0 | Intégrité : transaction sur changements multi-objets, contraintes d'unicité et non-chevauchement pertinentes, idempotence liée au périmètre et contenu, historique non destructif, invariants testés sous concurrence. Aucune correction silencieuse. |
| RNF-04 | P1 | UX/UI : états vide, chargement, erreur, succès, refus, hors ligne et conflit ; formulaires préremplis uniquement avec données valides, confirmation des effets irréversibles, focus conservé, historique de navigation et feedback HTMX ; responsive et densité selon rôle. |
| RNF-05 | P1 | Accessibilité : revue RGAA applicable / WCAG niveau AA comme cible de conception à confirmer ; tests axe + manuel clavier, focus, contraste, annonces, zoom, tailles tactiles, clair/sombre et reduced-motion. Aucun blocage critique de parcours. |
| RNF-06 | P1 | Performance (spec §18.2) : p95 serveur <300 ms, kiosque <1 s, page mobile <200 Ko sans cache ; charge cible 50 CIS, 3 000 agents, 100 000 interventions/an. Documenter profils de charge, matériel, réseau, budgets et exceptions (PDF/export séparés). Pas de revendication sans mesure. |
| RNF-07 | P0 | Continuité (spec §18) : disponibilité cible 99,5 % mensuelle hors maintenance ; RPO 1 h, RTO 4 h, sauvegarde quotidienne chiffrée hors site et restauration testée trimestriellement. Mesurer récupération et cohérence pièces jointes/DB. |
| RNF-08 | P0 | Exploitation : healthchecks applicatifs et workers/beat, surveillance et alertes <5 min (spec), procédures déploiement/rollback, migrations vérifiées, fenêtre hors relève, annonce 48 h et surveillance 2 h après déploiement. Mesures et responsables enregistrés. |
| RNF-09 | P1 | Maintenabilité : monolithe modulaire conservé, règle métier dans services, lecture complexe dans selectors, vues fines, DRY sans abstraction gratuite, code formaté/linté, dépendances épinglées selon politique ; documentation des frontières et ADR. |
| RNF-10 | P0 | Qualité (spec §22) : suite de tests du SHA vert ; couverture règles métier ≥80 %, éligibilité ≥90 %, propriétés métier (dix prévues par spec, liste à vérifier), matrices rôle/périmètre, concurrence, E2E Playwright dont offline, axe/RGAA, Locust ou équivalent. QA contrôle preuves indépendantes. |
| RNF-11 | P1 | Référencement : application interne non indexable ; contrôler `noindex, nofollow` existant et authentification des URLs, sans compter sur robots pour protéger. Pas de travail SEO public hors besoin. |
| RNF-12 | P0 | Configuration métier : interdiction d'implanter des seuils, périodicités, taux, grades ou règles de métropole par supposition ; référentiels Matoury approuvés avec source et date ; paramètres absents signalés, pas de valeur de démo en production. |
| RNF-13 | P0 | Livraison : evidence register par SHA, tests/mesures et anomalies, résultats séparés des anciens rapports ; cible ≥95/100 pour chaque domaine critique selon `standard.md`, avec méthode et justification ; gate refusée si non mesurable, critique ouvert ou validation métier manquante. |

## 9. Indicateurs de succès et recette métier

Les objectifs suivants sont ceux du `spec.md` (cibles à confirmer, non mesures actuelles) :

| Objectif | Mesure proposée et preuve |
|---|---|
| O1 suppression des Excel/cahiers parallèles | inventaire de processus avant/après et source autoritative ; exceptions réglementaires documentées, sans supprimer d'archives |
| O2 100 % publication ≥ J-7, alertes POJ | horodatages et périodes, dénominateur des gardes attendues ; délai validé V04 |
| O3 ≥95 % confirmations H-24 | réponses valides à H-24 / affectations concernées ; non émises visibles, délai V05 |
| O4 100 % vérifications, anomalies tracées | fiches exigibles selon règles V03, reçues à date et états de traitement ; exclure annulations justifiées |
| O5 zéro inéligibilité affectée | moteur à date de garde, audits de changements et anomalies ; pas de substitution par une dérogation de planning |
| O6 rapport <1 min | temps de génération du modèle validé sur dataset représentatif |
| O7 nouveau CIS en <1 jour par config | répétition chronométrée sur environnement de recette, aucun changement de code, contrôle des données copiées |

Validation conjointe : un représentant du centre confirme chaque scénario de son métier, le responsable produit arbitre V01–V10 avec les autorités concernées, TUS maintient les tests et les preuves. L'acceptation de ces exigences ne prouve pas l'acceptation du logiciel.
