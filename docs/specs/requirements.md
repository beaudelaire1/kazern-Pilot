# KAZERN PILOT — Exigences fonctionnelles et non fonctionnelles

Trait d'Union Studio · CIS Matoury · 12 décembre 2026 · v0.2, spécification à valider

> **v0.2.** RF-01 à RF-24 et RNF-01 à RNF-13 sont conservés sans changement d'identifiant. Les précisions tirées de l'exécution (audit § 2.3, § 4.1–4.2, § 6.1) sont marquées « v0.2 » dans le texte ; les exigences nouvelles RF-25 à RF-30 et RNF-14 à RNF-17 sont au § 10. Baseline v0.2 : `main` = `0eaac11` (PR #3 fusionnée, branche par défaut = `main`, CI rétablie, suite exécutée : 507 verts, 4 rouges).

## 1. Cadre et conventions

Ce document complète le `spec.md` du dépôt (v2.0, 08/12/2026) et le `plan.md`, sans les abroger. Il répond aux constats A01–A25 de [audit.md](audit.md). Baseline : [main, 305597bd2930ee0ee3764c4751710d85e3ec5028](https://github.com/beaudelaire1/kazern-Pilot/tree/305597bd2930ee0ee3764c4751710d85e3ec5028). La branche par défaut diverge ; aucun code ni test applicatif n'a été exécuté dans cet audit (v0.1 ; v0.2 : divergence résolue, suite exécutée, voir encadré). La CI est bloquée par la facturation selon le porteur du projet ; aucune régression n’est déduite de ce statut. Une campagne locale équivalente peut fournir les preuves en attendant le rétablissement de GitHub Actions. Les besoins issus de `spec.md` constituent des propositions de cadrage ; les règles locales nécessitent validation V01–V10 (audit §8). Le présent document n'est pas une attestation de conformité.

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
- CA-12a bis (v0.2) : la carte des pages du PDF (audit § 5.1) est validée, les métadonnées de provenance VSAV (1, 2, 3) et VSAV HR (9) sont corrigées dans le JSON, la page 10 est consignée comme doublon ; le PDF original est conservé avec le référentiel (emplacement à décider, hors dépôt public si V12 l'exige).
- CA-12c : changement du type affiche différentiel, choix de conservation des surcharges, impact sur futurs gabarits ; fiche déjà signée reste identique.

### RF-13 — Vérifications et hors ligne (P0 ; A05–A06, A11 ; V03, V10)
Attribuer les parties et gabarits valides selon engin, centre, date et acteur. Conserver brouillon, signature, envoi et réception comme états distincts ; détecter doublon, conflit et changement de version. Réautoriser côté serveur avant toute lecture de réponse d'idempotence et écriture. L'appareil doit isoler les comptes et les données de travail.
- CA-13a : UUID déjà vu soumis par un autre utilisateur/centre, gabarit d'un autre type ou CIS et gabarit non publié : refus sans révéler l'existence ni le contenu de la fiche.
- CA-13b : même utilisateur rejoue un paquet identique : même résultat sans double effet ; charge différente avec même identifiant : conflit explicite.
- CA-13c : perte réseau avant et après signature, fermeture/réouverture, stockage saturé, session expirée, déconnexion A puis connexion B : pas de perte silencieuse ni fuite ni réattribution à B. Brouillons et pièces soumis à politique V10.
- CA-13d : états visibles et actions de reprise ; aucune fiche non reçue présentée comme reçue ; anomalie créée selon règle locale ; arbitrage tracé et fiche signée non modifiée.
- CA-13e (v0.2) : une fiche avec le nombre de photos autorisé par V10 est enregistrée hors ligne sans erreur de quota ; la déconnexion efface ou rend illisibles pour le compte suivant les brouillons, la file d'envoi et les rejets du compte sortant (aujourd'hui en `localStorage` non purgé, audit A06).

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

### RF-18 — Cockpits et parcours par métier (P1 ; A12–A13, A20, v0.2 : A32–A33 ; V02, V09)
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

### RF-22 — Notifications (P1 ; V05 ; v0.2 : A29, voir RF-27)
Réutiliser canaux et préférences existants ; définir événement, destinataire, délai, priorité, retry et repli selon règles locales. Contenu minimal et lien autorisé, pas de secret ni de donnée médicale ; plafonds et coûts documentés.
- CA-22 : double événement, provider indisponible, lien périmé, destinataire devenu inactif, opt-out lorsque applicable ; une notification logique, statut d'envoi fiable, alertes et reprise sans spam.

### RF-23 — Paramétrage et extensibilité (P0/P1 ; A09, A14, A24–A25 ; v0.2 : A27, voir RF-25 ; V01–V04)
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

## 10. Compléments v0.2

Ces exigences découlent de constats exécutés ou lus dans le code (audit A26–A38). Elles n'introduisent aucune règle métier : là où une valeur est en jeu, elle est renvoyée à une validation (V01–V12).

### RF-25 — Valeurs par défaut visibles et paramètres datés (P0 ; A24, A27 ; V04, V05)
Toute valeur qui influence une décision (repos minimal, plafond glissant, écart d'équité, jours fériés locaux, date limite de saisie des disponibilités, délai de confirmation, relance, horizon et anticipation POJ, délai de rapport, seuils d'échéance, heures FMPA) est inventoriée avec sa source : « valeur technique par défaut, non validée » ou « validée par <autorité> le <date> ». L'autorité désignée par V01 peut consulter et dater une nouvelle valeur depuis l'application, sans administration Django. Le calcul utilise la valeur en vigueur à la date concernée.
- CA-25a : l'inventaire liste chaque clé de `planning/regles.py::DEFAUTS` et les constantes équivalentes des autres modules ; aucune valeur n'est appliquée sans y figurer.
- CA-25b : tant qu'une valeur n'est pas validée, les écrans qui en dépendent le signalent au chef de centre (une seule mention, pas une alerte par agent).
- CA-25c : une nouvelle valeur datée ne modifie ni les plannings publiés ni les historiques antérieurs à sa date d'effet ; le changement est journalisé avec auteur et motif.
- CA-25d : un rôle local sans délégation ne peut pas modifier une valeur de portée SDIS (lien RF-23, A09).

### RF-26 — Natures d'intervention validées (P1 ; A28 ; V06, V07)
La liste des natures (et sous-natures éventuelles) utilisée dans le registre et les rapports est celle validée pour le SDIS 973, avec la correspondance Systel si V07 la fournit. Les champs demandés par nature découlent de cette validation.
- CA-26 : la liste en vigueur est documentée avec sa source ; une intervention ancienne garde sa nature d'origine si la liste change ; aucun champ obligatoire n'est imposé par une nature sans validation.
- Décision d'implémentation (référentiel modifiable ou énumération figée) prise après V06, pas avant.

### RF-27 — SMS opérationnel et liens protégés (P1 ; A29 ; V05, V12)
Le repli SMS prévu par la spec n'est considéré disponible qu'avec un fournisseur réel, autorisé et budgété, couvrant les numéros de Guyane. Aucun lien signé, code ou numéro complet n'apparaît dans les journaux applicatifs, quel que soit le fournisseur (console comprise).
- CA-27a : envoi réel vers un numéro de test guyanais, statut d'envoi remonté, échec du fournisseur tracé sans renvoi en boucle.
- CA-27b : en environnement de développement, le fournisseur console masque les liens et les numéros.
- CA-27c : la notification push est éprouvée contre au moins deux services push de navigateurs réels (spec 14.1) ; le code cryptographique interne est relu ou remplacé par une bibliothèque maintenue (décision ADR).

### RF-28 — Espace du chef de garde et alertes utiles (P1 ; A32, A33 ; V02, V05, V06)
Le chef de garde dispose d'un point d'entrée centré sur la garde en cours et la relève : équipe de garde et confirmations, couverture POJ du jour, vérifications attendues et reçues, anomalies ouvertes, main courante, passation à émettre ou recevoir. Ses informations personnelles d'agent restent accessibles sans occuper son écran de travail. Les alertes de chaque cockpit ne signalent que ce qui appelle une action d'un responsable identifié.
- CA-28a : depuis l'accueil, un chef de garde atteint la passation, la main courante et les vérifications du jour en un geste, sans connaître l'organisation des modules.
- CA-28b : le titre de l'espace reflète le rôle exercé dans la garde, et non le seul poste d'armement tenu.
- CA-28c : une alerte qui concerne tous les agents (ex. FMPA « 0 h sur 12 h » partout) est agrégée en un constat de configuration ou de données pour le chef de centre, pas répétée par agent.
- CA-28d : contenu et ordre validés avec au moins un chef de garde de Matoury (V02) ; aucune information non autorisée par son rôle.

### RF-29 — Correction des absences, titres et engagements (P1 ; A35 ; V02)
Une absence, un titre ou un engagement saisi par erreur peut être corrigé, annulé ou terminé par anticipation par un rôle autorisé, avec motif et historique ; les effets sur le planning et les prévisions sont recalculés.
- CA-29 : absence annulée → l'agent redevient proposable sur la période ; titre corrigé → éligibilité recalculée à la date ; l'état antérieur reste consultable dans l'historique ; un agent ne peut pas annuler une absence posée par un autre rôle sauf règle V02.

### RF-30 — Parc réel et armement en personnels par type (P1 ; A38 ; V02, V04, V11)
Le parc de recette reflète le parc réel du CIS (types, identifiants, disponibilité), et chaque type engagé au POJ a une composition d'équipage validée (postes, compétences, nombre). Les fiches de dotation matérielle ne servent jamais de source pour l'armement en personnels.
- CA-30a : VSAV HR, FPT SR, CCFM et VID ont soit des postes validés, soit une décision explicite « hors POJ » ; l'alias FPT SR → FPT et CCFM → CCF (D10) est confirmé ou remplacé.
- CA-30b : un jeu de recette anonymisé reprenant ce parc permet de rejouer les parcours de l'audit § 6.

| ID | Priorité | Exigence / critère mesurable |
|---|---|---|
| RNF-14 | P0 | Déterminisme des tests (A26) : aucun test ne dépend de l'heure ou de la date réelles. La suite passe à l'identique avec une horloge simulée à 00 h 30, 07 h 29, 12 h 00 et 23 h 59 heure de Cayenne, ainsi qu'un 31 décembre et un 1er du mois. |
| RNF-15 | P0 | Branche principale verte (A37) : `ruff check`, `ruff format --check`, `makemigrations --check`, `pytest` et build Docker passent sur chaque commit de `main` ; une PR qui casse l'un d'eux n'est pas fusionnée. Les budgets de requêtes existants restent des seuils : on corrige la cause, on ne relève pas le budget sans justification écrite. |
| RNF-16 | P0 | Secrets et démonstration (A34 ; V12) : aucun mot de passe, même de démonstration, dans le dépôt ou le README ; `donnees_demo` refuse de s'exécuter hors environnement explicitement marqué « démonstration » ; visibilité du dépôt décidée par le porteur. |
| RNF-17 | P1 | Isolement en base (A30) : avant l'ouverture d'un second centre, une décision écrite (ADR-10) retient la Row-Level Security PostgreSQL prévue par la spec 17.2, ou justifie son remplacement par la matrice d'étanchéité applicative, avec accord DSI. |
| RNF-09 bis | P2 | Documentation (A36) : README aligné sur l'état réel (interface sobre, modules livrés, comptes de démo sans secret) ; `spec.md` distingue les exigences multi-SDIS génériques de celles validées pour Matoury (ex. changement d'heure sans objet à Cayenne). |


## 11. Demandes du porteur du 12/12/2026

Exigences exprimées par le porteur du projet (chef de centre) le 12/12/2026 à 08:56, heure de Cayenne. Ce sont des règles **validées par le métier** au sens de RNF-12 : elles ne sont pas des suppositions.

### RF-31 — Une compétence supérieure vaut ses prérequis (P0 ; V04 partiel)
Règle du porteur : « quelqu'un qui est capitaine, chef de groupe, chef d'équipe ou autre peut être affecté comme équipier ». Un agent qui détient une compétence valide est réputé tenir les compétences qu'elle a pour prérequis, de proche en proche (ex. chef d'équipe incendie → équipier incendie), sans qu'il faille les lui saisir une à une. Une compétence inférieure détenue et explicitement suspendue ou expirée garde son effet bloquant.
- CA-31a : un agent qui ne détient que « Chef d'équipe incendie » est éligible aux postes d'équipier et de chef d'équipe incendie.
- CA-31b : le motif affiché indique la compétence qui couvre (« couverte par Chef d'équipe incendie »).
- CA-31c : la couverture suit les prérequis paramétrés : une compétence sans lien avec le domaine SAP ne rend pas éligible à un poste SAP. Le porteur règle cette couverture en paramétrant les prérequis.
- CA-31d : une compétence inférieure suspendue ou expirée continue de bloquer, et de suspendre la compétence supérieure.

### RF-32 — Motifs d'inéligibilité compréhensibles (P1)
Un motif doit dire ce qui bloque, et à quelle date. Une aptitude qui arrive à échéance pendant ou avant la garde s'affiche « aptitude valable jusqu'au JJ/MM/AAAA (visite à renouveler) », jamais « expirée » pour une date future.
- CA-32 : sur la liste des candidats, chaque agent bloqué montre son motif sans ouvrir de détail supplémentaire.

### RF-33 — Postes d'armement en personnel modifiables depuis le type d'engin (P1 ; A09)
Depuis la fiche d'un type d'engin, les rôles qui gèrent le parc (référent matériel, chef de centre, administrateur) voient et modifient ses postes : libellé, fonction, compétences et titres requis, ordre, caractère obligatoire ; ajout et suppression (suppression refusée si le poste a déjà été tenu). Chaque modification est journalisée.
- CA-33 : renommer un poste depuis la fiche du type ; le nouveau nom apparaît sur le planning et la feuille de garde ; un agent sans rôle de parc reçoit un refus.

### RF-34 — Armement matériel par défaut issu des fiches d'armement (P1 ; A11)
Les fiches d'armement transcrites (`armement_type_matoury.json`) alimentent l'armement type des engins sans ligne de commande : à l'initialisation des référentiels, et à la demande depuis l'écran du parc (action « Charger les fiches d'armement »), avec un bilan. L'import reste idempotent et ne modifie jamais une ligne saisie ou corrigée localement. Les huit réserves (A1–A8) restent signalées.
- CA-34a : sur une instance neuve, après initialisation, les types VSAV, VSAV HR, FPT (fiche FPT SR), CCF (fiche CCFM) et VID ont leur arborescence de matériel.
- CA-34b : relancer l'action n'ajoute rien et le dit.

### RF-35 — Le chef de garde ajuste la garde du jour (P1 ; V02 partiel)
Règle du porteur : le chef de garde peut modifier la garde du jour : ajouter quelqu'un, le mettre « présent mais indisponible » (occupé à la caserne, ou autre motif), l'enlever. Le chef de centre et l'administrateur gardent ces droits.
- CA-35a : sur la feuille de garde d'une garde en cours ou du jour, le chef de garde du centre ajoute un agent sur un poste libre ou en renfort ; les contrôles d'éligibilité et de chevauchement s'appliquent ; une alerte de planification demande une justification.
- CA-35b : ajouté pendant la garde, l'agent est compté à partir de l'heure d'ajout ; un motif est demandé pour tout retrait pendant la garde ; le retrait supprime l'affectation et le journal conserve l'heure, le motif et l'auteur. **Réserve V-RF35 (à valider par le centre) :** le décompte des heures faites par un agent retiré en cours de garde (activité SPV, P9.4) n'est pas tranché ; la contrainte « un agent par poste et par créneau » n'est pas modifiée pour garder la succession de titulaires.
- CA-35c : « présent mais indisponible » se pose et se lève avec un motif (occupé à la caserne, autre + précision) ; la feuille de garde et le kiosque l'affichent ; la couverture du jour le distingue des disponibles.
- CA-35d : hors de la garde du jour (garde passée, autre jour), ou hors de son centre, le chef de garde reçoit un refus. Chaque action est journalisée et l'agent concerné est notifié comme pour une affectation.

### RF-37 — Disponibilité déclarée après la date limite, même le jour même (P1)
Demande du porteur (12/12, 10:26) : « même à la date du jour il faut que le sapeur arrive à mettre sa disponibilité pour la journée ». Après la date limite de saisie du mois, l'agent peut encore se déclarer disponible (créneau type ou plage) pour une garde qui n'est pas terminée, y compris la garde en cours. Il apparaît aussitôt « disponible » dans les candidats du chef.
- CA-37a : après la date limite, se déclarer disponible sur une garde à venir ou en cours est accepté ; sur une garde terminée, refus « cette garde est terminée ».
- CA-37b : après la date limite, retirer une disponibilité reste refusé avec « contactez votre chef de centre » (lecture retenue, à confirmer : la date limite protège le planning déjà construit).
- CA-37c : l'écran des disponibilités l'indique et garde actifs les boutons utiles.

### RF-38 — Disponibilités déclarées, vues par le chef (P1)
Question du porteur (12/12, 13:49) : sur `/planning/disponibilites/`, on ne voit pas si un agent est disponible. Cette page sert à la saisie personnelle. Le chef de centre, le chef de garde et l'administrateur ont besoin d'une vue du centre : pour chaque jour et chaque créneau type du mois, les agents qui se sont déclarés disponibles (créneau coché ou plages couvrant toute la garde, même règle que les candidats).
- CA-38a : la vue liste, par jour et par créneau, le nombre et les noms des agents disponibles, pour la nature choisie (garde, astreinte…).
- CA-38b : un filtre par agent n'affiche que les créneaux où il s'est déclaré, ou un message s'il n'en a aucun.
- CA-38c : un agent sans rôle de cadre n'y a pas accès (403) ; la page de saisie renvoie le cadre vers cette vue.

### RF-36 — Documents mis en page selon les modèles iteag et eebc (P1)
Exigence du porteur, sans dérogation : les documents produits par l'application reprennent les modèles de mise en page des applications `iteag` (`src/apps/documents`) et `eebc_project` (`apps/documents`) : en-tête répété sur chaque page, gabarit par nature de document (note de service, lettre, compte rendu, rapport, attestation…), bloc de signature selon la nature, pied de page avec référence et pagination, même feuille de style à l'écran et en PDF. La charte du centre (intitulé, logos, couleur, adresse) alimente ces gabarits.
- CA-36a : chaque type de document de Kazern est rattaché à un gabarit ; l'aperçu écran et le PDF sont identiques.
- CA-36b : l'en-tête et le pied se répètent sur chaque page d'un document long ; la pagination « Page n / N » est juste.
- CA-36c : les contenus existants (références, champs propres, visa, signature électronique, pièces jointes, diffusion, filigrane « PROJET ») restent présents.
