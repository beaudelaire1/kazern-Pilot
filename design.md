# Kazern Pilot — Conception technique et fonctionnelle cible

Trait d’Union Studio · CIS Matoury · 12 décembre 2026 · Révision 0.2 · `main` à `0eae9b8`

[Audit](audit.md) · [Exigences](requirements.md) · [Plan de travail](tasks.md)

Les éléments introduits ici sont des propositions. Les structures et comportements observés sont indiqués comme tels. Une évolution de règle engageant le centre dépend de la validation V correspondante.

## 1. Architecture — conserver le socle et rendre ses frontières vérifiables

### 1.1 Arbitrages

| ADR proposé | Choix | Justification et compromis | Preuve de validation |
|---|---|---|---|
| ADR-01 | Conserver Django 5.2, PostgreSQL, HTMX, Tailwind, JS natif, Celery/Redis, Docker, WeasyPrint et openpyxl | La séparation par applications, les services et contraintes DB sont déjà en place. Ni microservices, ni SPA, ni réécriture du moteur de garde. | Tests de chaque frontière, migrations, budgets RNF-06, charge multicentre. |
| ADR-02 | Une instance = un SDIS, plusieurs CIS dans la même base | Conforme à `spec.md` §21.3 et à `organisation.selectors`. Les mutualisations entre SDIS ne sont pas un besoin validé. | Refus explicite d'une deuxième configuration SDIS incompatible, test d'isolation CIS A/B. |
| ADR-03 | Une autorisation = acteur + action + objet + périmètre + contexte temporel | Corrige A02–A05/A09, rôle global utile pour composer le menu, insuffisant pour les données. | Matrice complète des droits, y compris actions indirectes et rôles cumulés. |
| ADR-04 | Historique et instantanés au niveau des objets qui portent un engagement | Les versions de gabarits et rapports sont déjà présentes, étendre par nécessité aux règles datées et références effectivement utilisées, pas à tout le système. | Rejouer un historique avec mêmes résultats après changement de paramètre. |
| ADR-05 | Une seule chaîne documentaire pour notes de service et consignes publiées, sous réserve de V06 | `documents` possède déjà diffusion, lecture et relance. La main courante reste une trace chronologique distincte. | Une consigne publiée une fois est visible et acquittable aux endroits requis, pas de double saisie. |
| ADR-06 | PWA hors ligne restreinte et partitionnée, serveur autoritatif | L'outil doit fonctionner en réseau faible sans confondre stockage local et preuve serveur. | Test sur appareils partagés, changements de session, coupures, concurrence et quota. |
| ADR-07 | SVG et composants graphiques actuels par défaut | Le plan prévoit ECharts mais D3 justifiait le SVG. Ne changer que si des interactions mesurables justifient coût, poids et maintenance. | Comparatif sur maquette réelle, tableau équivalent accessible et budget de poids. |
| ADR-08 | Réutiliser les imports Excel et les services métier, adaptateurs Systel uniquement après accord et contrat d'interface | Aucun accès Systel ou format effectif établi. Pas d'intégration temps réel. | Fichiers réels anonymisés, mapping versionné, import à blanc et rejouable. |
| ADR-09 | Recette reproductible sur le même commit en local et en CI | Le script de recette existe. Les écarts Windows, image applicative et heure d’exécution doivent être visibles. | Résultats par commande avec SHA, version, fuseau, données, limites et décision. |

Ces ADR sont des propositions de conception, non des décisions client approuvées. Les décisions D1–D13 de `plan.md` restent la référence historique, sous réserve des validations et des arbitrages explicitement consignés. En cas de conflit, instruire le changement, documenter son impact, ne pas effacer l'ancien arbitrage.

### 1.2 Contexte et frontières

```mermaid
flowchart LR
    A[Agent / encadrement / RH / référents] --> W[Django SSR + HTMX]
    A --> P[PWA terrain limitée]
    P --> W
    W --> IAM[Contrôle action / ressource / CIS]
    IAM --> M[Applications métier modulaires]
    M --> DB[(PostgreSQL)]
    M --> F[Documents et fichiers protégés]
    M --> Q[Celery / Redis]
    Q --> N[Courriel / push / SMS]
    S[Systel / AGATT / fichiers autorisés] -. échange différé validé .-> X[Adaptateurs et imports]
    X --> M
    M --> J[Journal d'audit]
```

Systel ne dépend pas de Kazern Pilot. Le système n'émet aucune instruction de départ ni statut instantané faisant autorité. Les échanges externes passent par le SDIS et sont désactivés tant que leur usage n'est pas convenu. Le serveur authentifié fournit les pages HTML, HTMX ne devient ni une seconde API métier, ni une exception de sécurité. Redis/Celery transportent les tâches, jamais la seule copie d'une donnée à conserver. PostgreSQL demeure la source de vérité des transactions, les fichiers protégés doivent être compris dans les sauvegardes et tests de restauration.

### 1.3 Découpage et responsabilités

| Application existante | Responsabilité à préserver | Évolution ciblée |
|---|---|---|
| `organisation`, `comptes`, `audit` | SDIS/groupement/CIS, habilitations, identité, journal | Politique de portée cohérente, temporalité, traces fiables et gouvernance des règles |
| `core` | Navigation, cockpit, thème, utilitaires, kiosque | Compositions métier et composants réutilisables, pas de calcul métier parallèle |
| `personnel`, `competences` | Identité agent, affectations, titres, décisions d'aptitude, compétences, moteur d'éligibilité | Projections minimales, correction historique, règles partagées à date |
| `rh` | Visites, sessions, émargement, habillement, dossier et rapports RH | Appeler les services de compétence/aptitude existants, corriger sans duplication |
| `planning` | Créneaux, affectations, disponibilités, échanges, confirmations et POJ | Séparer blocages et dérogations, prévoir et tracer la version de règle |
| `materiel` | Parc, armement type et engin, stock et anomalies | Provenance Matoury, différentiel contrôlé, cohérence type/CIS, échéances datées |
| `verifications` | Gabarits versionnés, fiches, signatures, synchronisation, conflits | Autorisations avant idempotence, preuve locale/serveur, validation des versions |
| `registre` | Interventions terminées, rapports, main courante, passation | Corrections versionnées, réutilisation des consommations, import à terme |
| `documents` | Circuit documentaire, modèles, diffusion, accusés, PDF | Couvrir les consignes via extension raisonnée |
| `echanges` | Import/export Excel, aperçu et confirmation | Adaptateurs supplémentaires, rejouabilité, réversibilité |
| `parametrage` | CRUD des référentiels et paramètres | Portée des écritures, archives, historique et création CIS par modèle |
| `statistiques` | Projections et exports statistiques | Définitions communes, rapport d'activité complet |
| `notifications` | Messages, préférences, canaux et envois | Idempotence, confidentialité, reprise et supervision |
| Activité SPV, si V08 le confirme | Consolidation des faits et états mensuels | Commencer par une projection interdomaines. Isoler la validation et la correction si elles portent un cycle de vie spécifique. Le calcul de paie reste hors périmètre. |

Direction des dépendances — les vues appellent les services et sélecteurs, les services portent les invariants et les transactions, les modèles et contraintes assurent les invariants locaux, les modules consommateurs lisent via les sélecteurs ou contrats documentés. Les tâches asynchrones appellent les mêmes services. Aucun second ORM, aucune couche repository générique artificielle. Éviter les imports circulaires et les signaux métier cachés. Préférer un appel explicite, `transaction.on_commit` pour les notifications qui ne doivent être émises qu'après succès. Employer une boîte d'envoi persistée si les tests démontrent qu'une perte entre commit et publication Celery compromet un besoin.

## 2. Modèle de données et multicentre

### 2.1 Autorité et portée des données (RF-01/02/23)

| Entités observées | Portée de référence | Règle cible |
|---|---|---|
| `SDIS`, `Groupement`, `CIS` | Instance / organisation | Un SDIS configuré explicitement, groupement et CIS rattachés, CIS inactif exclu des actions courantes |
| `Utilisateur`, `Habilitation` | Compte, puis périmètre daté | L'identité ne suffit pas à autoriser une action, rôle et portée valides au moment de la demande |
| `Agent`, `AffectationCIS`, `Grade`, `Competence`, `TypeTitre` | Agent et référentiels SDIS, affectation CIS datée | Une fiche agent unique, pas de duplication pour une double affectation, projections selon finalité et rôle |
| `Planning`, `ModeleCreneau`, `Equipe`, `ObjectifPOJ`, `Creneau`, `AffectationGarde`, `Disponibilite`, `Confirmation` | CIS, agent partagé | Toutes les relations transverses sont compatibles avec le centre, le type et les périodes, pas de double garde inter-CIS |
| `TypeEngin`, `PosteArmement`, `Engin`, `Article`, `Emplacement`, `DotationType`, `Compartiment`, `MaterielAttendu` | Référentiels communs / parc et emplacements CIS | Écriture partagée réservée à l'autorité approuvée, variation locale sans mutation silencieuse des autres centres |
| `Gabarit`, `VersionGabarit`, `Fiche`, `Conflit`, `PhotoFiche` | Gabarit commun ou local, fiche CIS | Version publiée compatible et instantané des attendus, pièce protégée dans le même périmètre |
| `Intervention`, `EnginEngage`, `PersonnelEngage`, `Rapport`, `EvenementMainCourante`, `Passation` | Centre participant, numéro source SDIS | Cardinalité multi-CIS à décider V07, conservation des liens historiques |
| `DocumentCIS`, `VersionDocument`, `PieceJointe`, `Classeur`, `ModeleDocument` | CIS et destinataires | Portée et audience contrôlées à chaque lecture, export et pièce jointe |
| `ImportExcel`, `Notification`, `Envoi`, `EvenementAudit` | Acteur, destinataire, événement et contexte | Pas d'élargissement via lien, export ou job, visibilité, rétention, corrélation explicites |

Ne pas ajouter systématiquement `cis_id` partout. Une relation univoque existante est suffisante si son chemin est vérifiable, indexable et testé. Lorsque deux clés de périmètre coexistent (ex. intervention SDIS et CIS), vérifier la cohérence à la création et à la mutation, une contrainte locale ne protège pas automatiquement une relation croisée. Les contrôles inter-tables passent par services et transactions, ajouter une contrainte DB quand PostgreSQL peut l'exprimer sans dénormalisation injustifiée. Les tâches, imports et Django admin respectent les mêmes invariants.

### 2.2 Autorisation concrète (RF-02)

- Conserver `comptes/perimetre.py`, les utilitaires de vue et les services de chaque domaine. T14 a retiré le cache prolongé et borne les habilitations à date. Pour une requête, construire le périmètre utile une fois. Le recalculer au moment d’une mutation ou de l’exécution différée. Un centre demandé mais refusé produit une erreur contrôlée.
- Résoudre le centre de travail parmi les CIS autorisés pour l'action et actifs à date. Le choix de session est un confort UX, jamais une habilitation. Refuser les identifiants explicitement non autorisés sur les écritures, ne pas basculer silencieusement vers le premier centre. Conserver un chemin séparé de consultation historique si approuvé.
- T12 calcule les coordonnées par agent dans l’annuaire et son fragment. Réutiliser la même projection dans les PDF et les exports. Paginer avant rendu, avec tri stable et total des seuls résultats autorisés. Appliquer la même date aux rattachements, aux compétences affichées et aux filtres. T13 sépare lecture de soi et gestion administrative. Prolonger ce contrôle aux pièces et aux corrections indirectes.
- Tester un chef du CIS A également agent du CIS B, ancien membre du CIS A, référent à périmètre groupement, chef de centre également référent matériel, utilisateur inactif, support sans accès nominatif, superutilisateur technique. Déterminer les permissions exactes avec V02, notamment le chef de garde sur sa garde plutôt que toute la vie du centre.
- Pour un type commun, déterminer l’autorité d’écriture après V01/V03. Avant validation, exposer les centres touchés dans la limite des droits. Prévoir une exception sur l’engin via les copies existantes. Créer une variante au niveau CIS seulement si une même exception locale doit être réutilisée sur plusieurs engins. Vérifier chaque cible avant toute propagation.
- Appliquer le contrôle avant lecture de résultat, avant téléchargement ou rendu PDF, avant déchiffrement de données sensibles, avant mutation et de nouveau sur les ressources dépendantes. Une URL connue, un UUID ou la présence dans un menu ne confère aucun droit.

### 2.3 Historisation, corrections et concurrence (RF-04/09/11/23)

Conserver le paramétrage daté existant `Parametre` et le versionnement documentaire. Pour les règles susceptibles de changer un résultat publié (compétence, poste obligatoire, POJ, heures), identifier au minimum la source, la date d'effet et la version appliquée. Décider avec V04 quand un recalcul est nécessaire et quand l'instantané historique doit être préservé. Ne jamais réécrire silencieusement une garde passée.

Réutiliser la contrainte d'exclusion des affectations PostgreSQL. Pour les objectifs POJ à masques, la vérification applicative actuelle doit être sérialisée par périmètre commun (verrou sur parent CIS/type ou autre approche justifiée) afin que deux transactions ne valident pas ensemble des périodes incompatibles, conserver les règles de priorité validées. Pour le journal, proscrire les mutations par les chemins applicatifs habituels, préciser le modèle de menace et les limites des accès DBA, la rétention et la suppression réglementaire contrôlée. Tester les opérations bulk et l'administration. Ne pas promettre l'inviolabilité absolue.

Pour tout effet externe ou objet à écriture rejouable, clé d'idempotence bornée au type d'opération et au périmètre avec empreinte du contenu pertinent. Un rejeu identique retourne le résultat autorisé sans nouvel effet, une même clé avec contenu incompatible déclenche un conflit explicite. Si le droit de lecture a disparu, ne pas retourner l'objet sous prétexte d'idempotence.

## 3. Conception des chaînes métier

### 3.1 Planning et POJ (RF-09 à 11)

Chaîne existante — disponibilité et cycles → génération → contrôles → publication → confirmation/échanges → feuille de garde. La génération reste déterministe, prévisualisable et modifiable avant publication. Aucun agent n'est affecté par suggestion non confirmée. Un contrôle bloquant n'est jamais transformé en simple avertissement par une justification générale.

Faire du résultat par créneau la source commune de `planning.previsions.prevoir`, de la frise de `core.cockpit` et des alertes. Charger en lot les affectations, absences et titres puis invoquer `competences.eligibilite` pour la période évaluée. La seule présence de `justification_derogation` ne doit plus court-circuiter ce calcul. Conserver les motifs, l’exception applicable et la décision, avec sa durée. Les catégories qui peuvent faire l’objet d’une dérogation dépendent de V04.

| Valeur présentée | Origine et règle de lecture |
|---|---|
| Affectés | Affectations du créneau dans le périmètre choisi. Indiquer séparément confirmation et présence constatée, si connue. |
| Admissibles prévus | Postes couverts après évaluation et exceptions approuvées. Les candidats disponibles restent à part. Dédupliquer les personnes quand l’unité demandée est l’agent. |
| Manque prévisionnel | Pour la même unité et le même intervalle, maximum entre zéro et objectif applicable moins couverture admissible. Distinguer « objectif absent », « données incomplètes » et zéro. |
| Aptitude à couvrir un type | Présenter séparément les postes requis et la disponibilité technique connue. Une donnée courante ne permet pas de reconstituer le parc à une date passée. |

Sur X1, proposer « 2 affectés · 1 admissible · 1 manque » en l’absence d’exception applicable. Conserver la période dans le lien vers le détail. Pour les agrégats, nommer explicitement le maximum simultané, le cumul par créneau ou le nombre de types couverts. Ne jamais additionner des pics de périodes disjointes pour annoncer un besoin simultané.

Publication — aperçu des blocages, avertissements, postes manquants, dérogations autorisées, auteur et version. V04 décide si la publication sous POJ est autorisée avec signalement ou interdite, ne pas bloquer arbitrairement une publication nécessaire. En cas de changement après publication, tracer l'ancien/nouveau titulaire, invalider seulement les confirmations concernées et vérifier les notifications.

### 3.2 Personnel, aptitude et formation (RF-05 à 08)

L'agent reste l'identité maîtresse. La visite est une étape administrative, la décision d'aptitude un fait daté distinct, l'interface RH reçoit uniquement les données nécessaires autorisées, sans restriction ou détail médical. Référent formation — inscription, présence, résultats, clôture, correction justifiée. Une clôture alimente la compétence et le maintien dans la chaîne existante, une correction ne crée pas une seconde séance comptabilisée. Les obligations à date sont des projections calculées, non des données à ressaisir. Le dossier numérique et les documents agent partagent une politique d'accès et rétention, ne pas déplacer ni dupliquer automatiquement les pièces sans inventaire.

CRUD orienté métier — créer, consulter et modifier les brouillons/éléments modifiables, terminer ou archiver une affectation, corriger une donnée historisée par nouvel événement, supprimer uniquement un brouillon non référencé si autorisé. L'absence passée qui affecte des heures validées doit provoquer une correction traçable, pas une suppression d'historique.

### 3.3 Armement, matériel et vérifications (RF-12 à 14)

Le modèle type → compartiments/contenants → matériel attendu/point de contrôle → surcharge engin → gabarit publié → fiche d'exécution est déjà amorcé. Le JSON Matoury transcrit des fiches de matériel, pas des règles de qualification du personnel. Pour chaque ligne source, l'identité documentaire (source, page, date de mise à jour, référence de ligne ou chemin, état de revue) doit pouvoir être conservée par une métadonnée légère, une table de correspondance ou un manifeste versionné. Ne pas imposer de migration lourde si une correspondance vérifiable suffit. Les valeurs non confirmées restent en brouillon ou exclues de la référence validée, sans les corriger par analogie avec un autre CIS.

Pour X3, extraire une fonction de comparaison commune à `differentiel` et `appliquer`. Elle décrit, par identité stable, opération, champ, valeur locale, valeur source, valeur proposée et arbitrage. Comparer parent, ordre, libellé, partie, couleur, photo, unité, quantité et nature du contrôle selon le modèle concerné. Exclure les champs locaux de l’écriture. Une différence ambiguë impose un choix explicite. Recalculer sous verrou à la confirmation et invalider l’aperçu si les versions ont changé. Vérifier que le bilan des écritures égale les changements annoncés, puis que le nouvel aperçu est vide pour les champs repris.

Relier chaque livraison du JSON à son empreinte et à une table de correspondance page, type, partie et ligne. Distinguer zéro explicite, quantité illisible et point de contrôle. Conserver les réserves A1–A8 de l’audit jusqu’à décision. Séparer la page 9 de la page 10 et attendre une pièce justificative pour le conducteur HR. Tester l’effet sur le prochain gabarit et l’invariance des fiches signées.

Mouvements — conserver le journal de stock et le traitement des écarts. Tester rejouabilité, concurrence, lots, articles sérialisés, péremptions, régularisation. Le comportement actuel de sortie insuffisante avec anomalie est à valider V03, ne pas le remplacer systématiquement par un refus qui masquerait la réalité terrain. L'anomalie critique propose une décision technique selon règles validées, elle ne commande pas Systel. Lier la preuve de résolution à l'anomalie initiale, y compris lorsque le réassort ou une nouvelle vérification clôt la demande.

### 3.4 Protocole hors ligne et synchronisation (RF-13, RNF-01/03)

```mermaid
sequenceDiagram
    participant U as Agent authentifié
    participant B as Navigateur/PWA
    participant S as Django / service vérification
    participant D as PostgreSQL
    U->>B: Ouvrir la fiche autorisée
    B->>S: Charger version et attendus
    S->>D: Contrôler CIS / fiche / droits
    S-->>B: Données et contexte de saisie
    U->>B: Saisir et signer (hors réseau possible)
    B->>B: Enregistrer de façon durable et partitionnée
    B-->>U: Signée localement, non reçue
    B->>S: Réseau revenu + session du même acteur
    S->>D: Autoriser ressource, vérifier version et rejeu
    alt Saisie nouvelle valide
        S->>D: Enregistrer fiche + anomalies atomiquement
        S-->>B: Reçue / identifiant autorisé
    else Rejeu autorisé identique
        S-->>B: Déjà reçue
    else Conflit, droit expiré ou données invalides
        S-->>B: État explicite, pas de fausse réussite
    end
    B-->>U: Retour et résolution selon état
```

**Réception déjà renforcée par T39.** Conserver la transaction de `verifications.services.synchroniser`, les verrous consultatifs PostgreSQL pris dans un ordre stable sur les identifiants de fiche et de saisie, le contrôle du périmètre et de l’auteur, et l’empreinte SHA-256 du JSON aux clés triées. La migration 0003 ajoute `empreinte_saisie`. Une demande sur une ancienne fiche sans empreinte passe par une revue, sans fabriquer une preuve rétroactive.

Le même identifiant et le même contenu reviennent à l’état déjà connu après nouvelle autorisation. Un contenu différent sous la même clé doit être refusé. Une autre saisie recevable sur une fiche signée relève de l’arbitrage. Pour une fiche ponctuelle, garder les contrôles de version publiée, périmètre, type et partie. Côté client, séparer échec réseau à réessayer, session à renouveler, réponse 422 à revoir et conflit à arbitrer. Une erreur générique protège les informations de tiers.

Remplacer le stockage global par une partition minimale par instance/compte/CIS et identifiant de saisie. IndexedDB peut être retenu pour les brouillons et files transactionnelles si la recette confirme son intérêt, ce n'est pas une garantie de confidentialité contre un script de même origine ou un appareil compromis. En poste partagé, limiter ou désactiver le stockage nominatif durable selon V10. Les caches de réponses privées ne doivent pas se servir d'un `ignoreSearch` qui confond les CIS. Séparer cache statique et cache autorisé personnel, purge déterministe à la déconnexion/expiration, aucun envoi automatique sous une autre identité. Les données non envoyées restent récupérables via procédure contrôlée ou sont supprimées avec consentement explicite et avertissement, selon politique approuvée. Quota saturé — état d'erreur visible, ne pas prétendre avoir sauvegardé. La révocation distante ne peut pas effacer physiquement un appareil déconnecté — limiter durée, contenu et exposition.

**Écriture locale X5.** L’opération de mise en file renvoie un succès durable ou une erreur exploitable. Écrire la charge et son identifiant avant de retirer le brouillon, de préférence dans la même transaction locale. En cas d’échec, garder la saisie à l’écran, le dernier brouillon et le même identifiant pour réessayer. Réserver « reçue » à l’accusé du serveur. À la première ouverture après migration, isoler les anciennes entrées sans propriétaire attesté et prévoir une récupération supervisée selon V10.

La garde et le moment d'autorisation d'une saisie hors ligne nécessitent V02/V10 — au retour réseau, une garde peut être terminée. Ne pas accepter rétroactivement sur la seule foi d'une heure fournie par le client, ne pas perdre non plus une saisie légitime. Prévoir une preuve minimale du contexte initial délivrée par le serveur et une procédure de validation humaine pour le doute, puis définir la durée autorisée. Tester hors ligne avant/pendant/après changement d'utilisateur et d'affectation.

### 3.5 Registre et rapports (RF-15)

Conserver l'enregistrement a posteriori et le préremplissage par la garde, le numéro source Systel, les rapports par engin et la main courante. L'identification d'une intervention multi-CIS nécessite V07 — si un même numéro correspond réellement à plusieurs CIS participants, séparer l'identité de l'événement source et la participation locale (modèle proposé), plutôt que dupliquer les interventions ou exposer toutes les données d'un autre centre. Si le numéro correspond toujours à un seul CIS dans le périmètre d'échange, conserver le modèle actuel. Le contrat d'import est préalable à tout changement de cardinalité.

États existants à recetter — brouillon → soumis → verrouillé, retour à rédaction, correction après verrouillage par nouvelle version, avec motif et conservation de l'ancienne. La consommation ne doit être appliquée qu'une fois, une correction compare la version précédente et la nouvelle, produit les mouvements compensatoires nécessaires et journalise la décision. Les ressources liées (agents, engins, articles, emplacements) sont validées dans le même périmètre. Aucun contenu médical nominatif, tester la minimisation du texte libre et des PDF. Les exports affichent la date de production, le centre et la version de référence.

### 3.6 Documents, consignes, garde et kiosque (RF-16/17)

Le module `documents` possède déjà un circuit de rédaction, validation, diffusion, archivage et accusés. Étendre le type `note_service` ou un type de consigne spécifique uniquement si le besoin distingue réellement les cycles de vie. Métadonnées cibles à valider — début et fin d'effet, portée de diffusion, caractère obligatoire, audience effective, état de lecture. Une mise à jour significative après diffusion passe par une nouvelle version, décider si un nouvel accusé est requis. Les consignes en vigueur alimentent l'espace agent, la passation et le kiosque via une projection unique, les notes ponctuelles de main courante demeurent des événements horodatés. Les consignes confidentielles n'apparaissent pas sur l'écran partagé.

Le kiosque lit les plannings publiés. Construire l’ensemble des affectations concernées selon V05 et y rattacher les dernières demandes valides par identité. Afficher l’heure de collecte et la couverture des demandes. Un ensemble vide donne « Garde sans affectation ». Sans demande sur une garde pourvue, afficher « Aucune demande émise ». En cas de couverture partielle, afficher « 1 demande sur 2 », y compris si l’unique réponse est positive. Signaler refus et attentes séparément. Réserver « Tous confirmés » à une couverture positive, complète et non vide. En cas de perte réseau, horodater la dernière lecture et signaler son ancienneté. Limiter les détails nominatifs et le mode de session selon V10.

### 3.7 Activité SPV et rapport d'activité (RF-19/20)

L'activité et le rapport d'activité constituent deux vues différentes de faits partagés. Ne pas considérer les compteurs planning comme un état de vacations validé. Construire, après V08, une projection des faits de garde, intervention, formation et autres activités approuvées, chaque ligne conserve l'origine, la période, le centre, l'agent et la nature. Dédoublonner sur la référence source et appliquer les règles de chevauchement réellement validées par le SDIS. Si les corrections et états verrouillés exigent une persistance, créer les entités minimales proposées « fait d'activité », « état mensuel » et « lignes validées » (noms techniques à choisir au développement). Un état suit brouillon → contrôlé → validé/verrouillé → exporté, une correction après validation passe par un ajustement tracé, pas par l'écrasement. Aucun taux ou barème non fourni ne doit être inventé. Exporter le format convenu avec RH/paie, conserver l'empreinte et la version des règles de calcul.

Pour le rapport mensuel/annuel, réutiliser les sélecteurs de `statistiques`, `registre`, `planning`, `rh` et `materiel`. Créer un catalogue de KPI documenté (source, formule, dénominateur, période, filtres, exclusions, définition du statut valide, règle de consolidation). Exemple — taux de vérification = fiches exigibles réalisées / fiches exigibles selon les exclusions validées, aucune fiche exigible → « non applicable », non 100 %. Éviter les incohérences entre cockpit, rapport et export, mêmes projections pour un même périmètre et une même date de référence. Rendu PDF via WeasyPrint existant, Excel via `echanges.classeurs`, CSV si requis. L'export est journalisé, filtré avant agrégation et ne contient pas de détail nominatif non autorisé.

### 3.8 Imports, notifications et échanges (RF-21/22)

Préserver l’analyse et la nouvelle vérification des lignes à la confirmation Excel. Pour X4, indexer les centres habilités par clé normalisée vers une liste de correspondances. À zéro ou plusieurs résultats, signaler la ligne sans divulguer d’autres centres. Proposer un identifiant stable ou le couple groupement et code dans le format approuvé. Les exports énumèrent les objets autorisés indépendamment du dictionnaire de rapprochement.

Dans un service commun à la confirmation et à l’abandon, verrouiller le lot, relire son état, l’acteur, ses droits, le fichier et l’empreinte de l’aperçu. Si l’effet change, refaire valider. Inclure application, bilan, état terminal et journal dans la même transaction. Conserver les points de sauvegarde par ligne si les rejets partiels sont validés. Déclencher les invitations après validation de la transaction avec une clé stable. Un nouvel appel sur un lot terminé ne recrée aucune invitation.

Préserver les préférences et la stratégie de repli entre canaux sous réserve de V05. Dans `notifications.services.executer_envoi`, réserver une tentative par mise à jour conditionnelle d’une ligne en attente. Seul le travailleur ayant obtenu la réservation poursuit. Vérifier destinataire, délai, consentement et coût avant l’appel externe hors transaction longue. Rapprocher les accusés via une référence stable si le fournisseur le permet. Sans réponse certaine, suspendre toute nouvelle tentative aveugle. Distinguer simulation, acceptation fournisseur et livraison attestée. Ne journaliser ni texte, ni lien utilisable, ni secret.

## 4. Interfaces par métier — conception sans refaire l'identité visuelle

Réutiliser `base_app`, `partials/entete_page`, `partials/kpi`, les composants de `assets/kazern.css`, les thèmes et la navigation existante. Les écrans ci-dessous sont une conception fonctionnelle, pas des captures ni une refonte graphique imposée. L'objectif est de donner à chaque profil une surface de travail qui organise les décisions et les actions, indépendamment du contrôle d'accès serveur. Les choix précis d'ordre, seuil d'alerte et droits à valider avec les utilisateurs.

| Espace | Premier écran / priorité | Actions de premier niveau | Détail et états |
|---|---|---|---|
| Chef de centre | Cockpit décisionnel existant — garde/POJ, parc, alertes, décisions | Arbitrer, publier, traiter une exception, suivre | Contexte du centre, période, source, statut et retour à la liste de décisions, aucun travail terrain imposé |
| Chef de garde | Relève en cours et prochaine garde, feuille, confirmations, anomalies, passation | Traiter un refus, ouvrir une anomalie, transmettre/accuser réception | Distinguer planifié/confirmé/réel constaté, responsabilités et signalements à traiter |
| Agent / SPV | Prochaine garde, confirmation attendue, disponibilité, obligations | Confirmer, déclarer, demander un échange, consulter | États vides orientés action, mobile en priorité, données personnelles uniquement |
| Conducteur / équipier / chef d'agrès | Tâches de sa garde, vérifications et rapports autorisés | Saisir, enregistrer, signer, reprendre | Progression, partie, contrôle attendu, erreurs, état de réception, aucune confusion entre local et serveur |
| RH | File de travail dossiers/échéances/visites/formation/habillement | Ouvrir un dossier, corriger, importer, exporter | Tri/pagination, filtres, statut de suivi et échéances, vues réduites de l'aptitude |
| Aptitude | Décisions et visites relevant de son périmètre | Saisir/actualiser une décision | Historique, date d'effet, pas de détails médicaux sur écrans d'autres rôles |
| Formation | Calendrier, obligations, inscriptions, maintien | Préparer une session, émarger, clôturer | Alertes de compétence, absence et report, preuve de clôture |
| Matériel | Parc, armements, vérifications, écarts et échéances | Éditer une dotation, revoir un différentiel, traiter une anomalie | Vue arbre et accès recherche, absence de référence validée et divergences explicites |
| Encadrement | Synthèse selon périmètre de délégation | Filtrer, consolider, exporter si autorisé | Pas de fuite d'une donnée locale, granularité validée |
| Admin fonctionnel | Référentiels, centres, habilitations, contrôles | Ajouter, archiver, réactiver, vérifier impact | Séparer commun SDIS et local CIS, pas de suppression destructive |
| Support | Santé de l'instance, erreurs, tâches et déploiement | Diagnostiquer avec identifiants de corrélation | Pas de noms, dossiers ni données terrain par défaut |

### 4.1 Cockpit et parcours

Le cockpit `core/tableau_de_bord.py` et `core/cockpit.py` sont le point d'entrée de pilotage existant. Réorganiser uniquement les blocs dont le test utilisateur établit une friction. Afficher les décisions avec action principale explicite, contexte, date et impact, action HTMX si elle ne masque pas un contrôle, retour à la même période et au même centre. Le chef de centre n'a pas à parcourir une liste de toutes les fiches terrain pour découvrir un retard, il doit voir les écarts et pouvoir accéder à la synthèse autorisée. Un cumul de rôles ne doit pas juxtaposer un écran interminable — sélectionner un contexte de travail explicite si nécessaire, sans changer l'autorisation serveur. Respecter l'arbitrage D1 (pas de sélecteur pour un seul centre), mais afficher clairement le centre courant dès que deux centres sont accessibles.

Sur mobile, rapprocher la mesure de l’action. Le chef ouvre depuis le manque à huit jours la première garde touchée, revient à la période filtrée et voit le résultat recalculé. Le chef de garde distingue « à superviser » et « mes saisies » quand il consulte hors de sa garde. L’agent retrouve en premier les confirmations sans réponse. Regrouper les dates répétées dans les prochaines gardes si le test de compréhension le justifie. Pour les RH, ouvrir la liste filtrée depuis le compteur puis retrouver la même position après correction.

### 4.2 HTMX, mobile et accessibilité

- Conserver les formulaires HTML standards et les redirections POST/Redirect/GET comme repli lorsque possible, HTMX améliore recherche, filtres, pagination, édition en ligne et décisions courtes. Pour les parcours PWA, fournir un état réseau explicite si JS indispensable.
- Utiliser des fragments rendus côté serveur cohérents avec le rendu pleine page. Le fragment et la page partagent la même politique de permissions. Traiter les erreurs de validation au niveau du champ et résumé accessible, gérer 403, session expirée, conflit, perte réseau et erreurs serveur distinctement. Restaurer le focus après remplacement, annoncer les changements via une région de statut appropriée, ne pas réinitialiser les filtres à chaque action.
- Debounce recherche instantanée, annuler/remplacer les requêtes obsolètes, indicateur de chargement discret, empêcher double soumission et conserver un retour fonctionnel en navigation clavier. Tester les retours navigateur et les URLs partageables, inclure centre/période si nécessaire.
- Animation limitée à transition d'état courte et fonctionnelle, respecter `prefers-reduced-motion`. Ne pas ajouter de dépendance pour une micro-animation. Réserver les confirmations aux actions irréversibles, sensibles ou à impact collectif, ne pas confirmer chaque action ordinaire.
- Les grandes listes sont paginées côté serveur, les tableaux mobiles offrent accès aux colonnes utiles et détail, sans scroll horizontal forcé sur toute la page. Pour le glisser-déposer de l'armement, prévoir les boutons de déplacement clavier/toucher. Les graphiques SVG existants conservent une table équivalente, vérifier les infobulles avec clavier et lecteur d'écran.
- Utiliser les couleurs de la charte actuelle avec état textuel et pictogramme, et tester les contrastes réels sur fond translucide clair/sombre. Respecter la cible tactile existante et tester au soleil, en 3G simulée, sur matériel représentatif. Ne pas inventer une nouvelle charte ni substituer l'identité du studio à celle du produit.

#### Contrats des fragments à éprouver

| Point de départ dans `templates/` | Comportement actuel à préserver | Évolution et essai de réception |
|---|---|---|
| `personnel/annuaire.html` | GET temporisé à 250 ms, mise à jour de `#lignes-annuaire`, URL synchronisée | Remplacer la recherche précédente, paginer au-delà du plafond actuel de 300 et conserver les filtres au retour. Vérifier la dernière page, le résultat vide, les champs autorisés et le focus. |
| `planning/creneau.html` | Chargement des candidats en fragment | Afficher les causes d’inéligibilité autorisées. À l’affectation, réévaluer les droits et la garde. Si un collègue a pris le poste, actualiser la ligne et expliquer le conflit. |
| `planning/_dispo_bouton.html` | POST et remplacement du bouton | Rétablir le focus sur le jour, annoncer l’état, désactiver la seconde action pendant l’écriture et garantir le résultat après rechargement. |
| `materiel/_quantite.html` | Modification en ligne | Sérialiser changement et validation par Entrée. Une intention donne un mouvement ou une modification, avec l’ancienne valeur disponible sur refus. |
| `registre/saisie.html` | Changement temporisé à 300 ms sur `#engagement` | Si une équipe est déjà corrigée manuellement, indiquer ce que le nouveau préremplissage remplacerait. Un retour tardif ne peut écraser la saisie. |
| `planning/suivi.html` | Rafraîchissement toutes les 30 s | Actualiser les compteurs sans déplacer le focus. Suspendre dans un onglet masqué, signaler la dernière réponse et ignorer la relève automatique pour la durée de session. |

**Session nominative X7.** Identifier le rafraîchissement passif par un chemin de lecture dédié ou un marqueur qui permet seulement d’ignorer l’activité. Vérifier l’expiration côté serveur avant de rendre chaque fragment. Dans `session.js`, ne plus prolonger sur toute fin de requête HTMX. Utiliser les gestes réels et le POST de prolongation existant. Tester expiration avec redirection HTMX, activité dans un second onglet et absence de boucle de reconnexion. Isoler la politique de borne approuvée par V10.

### 4.3 Critères de recette des interfaces

Chaque rôle doit accomplir son scénario de référence en environnement de recette avec données synthétiques représentatives. Mesurer nombre d'étapes, erreurs, changements de contexte, temps utile, compréhension des états, réussite sur mobile/clavier. Comparer à l'écran actuel avant d'engager une modification graphique. Les parcours fréquents ne doivent pas nécessiter de connaître l'organisation des applications Django. Pour les actions terrain simples, la cible de trois gestes du cahier des charges s'applique lorsque la sécurité et le nombre de données à renseigner le permettent, une fiche complète de plusieurs dizaines de contrôles n'est pas réductible à trois gestes sans compromettre l'exactitude.

## 5. Sécurité, exploitation et qualité

### 5.1 Modèle de menace initial

| Frontière / actif | Risque | Contrôle cible et preuve |
|---|---|---|
| Navigateur / API HTMX | Accès inter-CIS, CSRF, XSS, export direct | Autorisation par objet, projections, tests HTTP et HTMX, CSP vérifiée |
| Appareil hors ligne / kiosque | Données persistantes, session partagée, attribution erronée | Partition, purge, durée, procédure de reprise et tests compte A/B |
| Import / fichiers / PDF | Fichier malveillant, taille, liens, injection de formule, accès pièce | Validation contenu et quotas, stockage protégé, contrôles de lecture, sorties neutralisées, tests négatifs |
| Identité / liens / MFA | Réutilisation, bruteforce, compte sorti, jetons exposés | TOTP, révocation, expiration, usage unique, stockage d'empreinte, redaction logs, tests de concurrence |
| Base / migrations / audit | Altération, perte, incohérence | Transactions, contraintes, rôles DB, sauvegarde/restauration, tests de reprise |
| Tâches / fournisseurs | Double effet, échec silencieux, divulgation, coût | Idempotence, reprise borné, supervision, plafonds et contenu minimal |
| Exploitation TUS | Accès nominatif excessif | Comptes techniques séparés, accès exceptionnel approuvé, temporisé et journalisé |

Ne pas divulguer les détails des agents dans les preuves techniques ou logs. Les fichiers d'armement originaux, données RH et captures réelles ne doivent pas être publiés automatiquement dans le dépôt public, classification et dépôt privé approuvés. Le dépôt public en soi n'est pas une fuite démontrée, vérifier l'historique, les secrets et les jeux de données avant toute mise à disposition. Le RGPD, l'ASVS OWASP et WCAG/RGAA sont des références de vérification, pas des certifications obtenues. DSI/DPO doivent approuver les règles de conservation et de traitement, notamment aptitude, photos, signatures, géolocalisation et exports.

### 5.2 Déploiement et exploitation (RNF-06 à 11)

Conserver le Docker Compose existant (`web`, `worker`, `beat`, `db`, `redis`) et Coolify comme cible historique. Déployer l'image du SHA candidat, pas une branche mouvante. Prévoir un environnement de recette isolé avec données synthétiques, des secrets distincts, un compte DB applicatif limité, TLS et une politique de sauvegarde documentée. Vérifier readiness web/DB, état et retard du worker/beat, erreurs, backlog de tâches, envois échoués, stockage, sauvegardes. Une sonde SQL ne suffit pas à démontrer l'exploitabilité du système. Restauration DB + fichiers + clés requises dans environnement isolé, sans exécuter de notifications réelles. Préparer rollback code et stratégie DB par migration, aucune opération destructive sans sauvegarde vérifiée et procédure validée.

**Configuration X6.** Raccorder le gestionnaire de secrets aux processus qui consomment `KAZERN_CLES_CHIFFREMENT` et aux canaux activés. Contrôler au démarrage hors développement la présence et la validité des clés, puis lire dans le worker un témoin chiffré par le web et réciproquement. Tester le changement de clé avec lecture de l’ancienne avant son retrait. Si un canal est désactivé, le déclarer indisponible. Interdire le simulateur comme preuve d’envoi. Vérifier le comportement HTTPS réel au proxy et l’exception `security.W021`.

Performance — mesures de référence par rôle et centre, données représentatives, distribution p50/p95/p99, tailles transférées avec et sans cache, budgets SQL sur les écrans critiques. Cibles héritées de `spec.md` §18 (p95 <300 ms, kiosque <1 s, pages mobiles <200 Ko et charge 50 CIS/3 000 agents/100 000 interventions annuelles), à mesurer et confirmer. Les requêtes groupées et budgets existants sont à conserver. Éviter d'optimiser sur la base de démo à 40 agents seulement, mesurer concurrence et volume. Le cache ne doit jamais traverser une frontière de droits. Cible disponibilité 99,5 %, RPO 1 h, RTO 4 h, alerte <5 min — objectifs, non engagements prouvés.

Isoler le coût des autorisations avec `CaptureQueriesContext` avant tout changement. Comparer les requêtes répétées pour une page, puis la pente à 1, 40 et 300 lignes. Réutiliser les objets chargés pour la requête et grouper les lectures de périmètre à date. Rejouer immédiatement un retrait d’habilitation, un changement de centre et le cas agent A / chef B. Conserver les budgets actuels tant qu’une mesure ne justifie pas leur révision.

### 5.3 Exécution des contrôles sur le SHA candidat

Sur une copie propre du candidat avec Docker et Bash, utiliser le script déjà versionné. Ses conteneurs et journaux doivent rester isolés des services réels. La campagne Windows décrite dans l’audit couvre une partie de ces vérifications.

```bash
git rev-parse HEAD
git status --porcelain --untracked-files=normal
bash scripts/recette_locale.sh
```

Conserver le statut de chaque phase, l’image et le SHA, les résultats JUnit et la couverture. Compléter le contrôle automatisé par R1–R9, les tests de concurrence PostgreSQL, les autorisations croisées, la coupure réseau sur appareil réel, les vérifications clavier et lecteur d’écran, la charge et la restauration. Rejouer les tests autour de minuit et de la relève à Cayenne avec une horloge contrôlée. Un résultat sur un seul créneau horaire ne tranche pas un échec intermittent.

## 6. Stratégie de livraison et migration

1. Confirmer la révision de référence et distinguer l’état de travail, le candidat propre et la version réellement déployée. Le rapprochement local des branches est déjà réalisé.
2. Reproduire les constats P0 et valider les règles métiers sensibles. Corriger par lots isolés — autorisations, PWA, éligibilité/POJ, données d'armement et journalisation. Aucun enrichissement graphique ne doit retarder une correction P0.
3. Recetter les domaines existants sur jeux synthétiques mono-CIS puis deux CIS (rôle mixte, agent multi-affecté, type commun, imports et exports, tâches planifiées). Vérifier que les corrections ne cassent pas Matoury.
4. Achever les chaînes manquantes consignes, activité SPV, rapports et échanges validés, compléter les CRUD selon les cycles de vie. Ne pas créer un module pour chaque écran ni pour chaque demande non approuvée.
5. Industrialiser l'ouverture d'un second CIS par configuration — modèle de centre, paramètres communs/localisés, comptes et référentiels autorisés, aperçu et journal. Ne copier aucune donnée personnelle, garde passée, intervention ou stock réel. Faire une recette d'ouverture chronométrée sur environnement de test, puis un essai d'exploitation si autorisé.
6. Réaliser les contrôles de sécurité, performance, accessibilité et exploitation, soumettre validation DSI/DPO et métier, bascule contrôlée et procédure de repli. Maintenir AGATT/cahiers ou autre source actuelle selon plan de transition accepté jusqu'à recette, aucune suppression d'historique.

Privilégier des ajouts compatibles avant la reprise des données. Relever les valeurs inconnues, corriger sur décision documentée puis activer les contraintes. Reporter les décisions dans `plan.md` pendant l’implémentation.

| Lot | Vérification avant activation | Repli sans perte |
|---|---|---|
| Portée et imports | Répéter X4 et R7, rapprocher les comptes, objets et journaux avant et après. | Suspendre les confirmations de lots et conserver les bilans. Maintenir les refus de droits. |
| Calcul POJ | Comparer ancien et nouveau résultat sur périodes identiques. Instruire chaque divergence en V04. | Suspendre l’indicateur litigieux et garder les affectations consultables avec la date de calcul. |
| Matériel et synchronisation | Tester dossier historique sans empreinte, double envoi, file d’une version précédente, quota plein et gabarit remplacé. | Suspendre la propagation, conserver fiches et files isolées. Interdire une version serveur qui réautoriserait des rejeux incompatibles. |
| Exploitation et canaux | Vérifier les clés, la restauration et l’état des tâches en attente sur une copie de recette. | Revenir à l’image compatible avec la base, suspendre les envois incertains et rapprocher les accusés avant reprise. |

Un échec de réconciliation impose d’arrêter le lot. La restauration d’une sauvegarde se décide après identification des écritures intervenues depuis sa création. Vérifier les totaux, les pièces et les journaux avant réouverture.
