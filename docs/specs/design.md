# KAZERN PILOT — Conception technique et fonctionnelle cible

Trait d'Union Studio · CIS Matoury · 12 décembre 2026 · v0.2 — conception incrémentale à valider

> **v0.2.** ADR-01 à ADR-09 et les sections 1 à 6 sont conservés. ADR-10 à ADR-13 sont ajoutés au tableau du § 1.1 ; les conceptions qui répondent aux constats exécutés (audit A26–A38) et aux exigences RF-25 à RF-30 / RNF-14 à RNF-17 sont au § 7. Baseline v0.2 : `main` = `0eaac11`.

Référence : [main — 305597bd2930ee0ee3764c4751710d85e3ec5028](https://github.com/beaudelaire1/kazern-Pilot/tree/305597bd2930ee0ee3764c4751710d85e3ec5028). Lire avec [audit.md](audit.md), [requirements.md](requirements.md) et [tasks.md](tasks.md). Les noms de composants existants cités sont ceux observés ; les éléments « cible », les opérations et états proposés ne sont pas déclarés implémentés. Les règles locales non confirmées restent en attente V01–V10. Aucun code applicatif n'est modifié.

## 1. Architecture : conserver le socle et rendre ses frontières vérifiables

### 1.1 Arbitrages

| ADR proposé | Choix | Justification et compromis | Preuve de validation |
|---|---|---|---|
| ADR-01 | Conserver Django 5.2, PostgreSQL, HTMX, Tailwind, JS natif, Celery/Redis, Docker, WeasyPrint et openpyxl | La séparation par applications, les services et contraintes DB sont déjà en place. Ni microservices, ni SPA, ni réécriture du moteur de garde. | Tests de chaque frontière, migrations, budgets RNF-06, charge multicentre. |
| ADR-02 | Une instance = un SDIS, plusieurs CIS dans la même base | Conforme à `spec.md` §21.3 et à `organisation.selectors`. Les mutualisations entre SDIS ne sont pas un besoin validé. | Refus explicite d'une deuxième configuration SDIS incompatible ; test d'isolation CIS A/B. |
| ADR-03 | Une autorisation = acteur + action + objet + périmètre + contexte temporel | Corrige A02–A05/A09 ; rôle global utile pour composer le menu, insuffisant pour les données. | Matrice complète des droits, y compris actions indirectes et rôles cumulés. |
| ADR-04 | Historique et instantanés au niveau des objets qui portent un engagement | Les versions de gabarits et rapports sont déjà présentes ; étendre par nécessité aux règles datées et références effectivement utilisées, pas à tout le système. | Rejouer un historique avec mêmes résultats après changement de paramètre. |
| ADR-05 | Une seule chaîne documentaire pour notes de service et consignes publiées, sous réserve de V06 | `documents` possède déjà diffusion, lecture et relance. La main courante reste une trace chronologique distincte. | Une consigne publiée une fois est visible et acquittable aux endroits requis ; pas de double saisie. |
| ADR-06 | PWA hors ligne restreinte et partitionnée ; serveur autoritatif | L'outil doit fonctionner en réseau faible sans confondre stockage local et preuve serveur. | Test sur appareils partagés, changements de session, coupures, concurrence et quota. |
| ADR-07 | SVG et composants graphiques actuels par défaut | Le plan prévoit ECharts mais D3 justifiait le SVG. Ne changer que si des interactions mesurables justifient coût, poids et maintenance. | Comparatif sur maquette réelle, tableau équivalent accessible et budget de poids. |
| ADR-08 | Réutiliser les imports Excel et les services métier ; adaptateurs Systel uniquement après accord et contrat d'interface | Aucun accès Systel ou format effectif établi. Pas d'intégration temps réel. | Fichiers réels anonymisés, mapping versionné, import à blanc et rejouable. |
| ADR-09 | Recette reproductible hors CI hébergée si nécessaire | Facturation GitHub Actions signalée par le porteur, non défaut logiciel. Pas de dépendance à une seule plateforme pour prouver la qualité. v0.2 : CI rétablie le 12/12 ; la recette locale reste le moyen de rejouer un SHA hors CI. | Rapport de commandes, SHA, environnement, résultats et artefacts ; réplication CI quand disponible. |
| ADR-10 (v0.2, à décider) | Isolement entre CIS : RLS PostgreSQL ou matrice applicative seule | Spec 17.2/21.3 demande la RLS ; le code n'en a pas (A30). Pour un centre seul l'enjeu est nul ; il devient réel au second centre. Option recommandée : garder l'isolement applicatif pour Matoury, écrire et éprouver la matrice d'étanchéité (T20/T72), puis décider avec la DSI avant le second centre. La RLS impose un rôle DB non propriétaire et une variable de session par requête ; à chiffrer avant de l'imposer. | Décision écrite et signée DSI ; si RLS : test qui prouve qu'une requête sans filtre applicatif ne voit que son centre. |
| ADR-11 (v0.2) | Horloge injectable dans les tests, sans nouvelle dépendance par défaut | A26 : deux tests échouent la nuit. Le code appelle `timezone.now()` / `timezone.localdate()` via le module (69 fichiers), une seule lecture directe `datetime.now(tz)` (`planning/selectors.py:239`). Une fixture qui remplace `django.utils.timezone.now` suffit ; `time-machine` seulement si la fixture ne couvre pas un cas. | Suite verte aux heures simulées de RNF-14. |
| ADR-12 (v0.2) | Mémoïsation des habilitations limitée à la requête | T14 a supprimé le cache `_cache_habilitations` (porté par l'objet utilisateur) par prudence vis-à-vis des révocations ; cela coûte +2 à +7 requêtes par page (A37). L'objet `request.user` est rechargé à chaque requête : une mémoïsation sur cet objet ne survit pas à la requête, et `oublier_cache` l'invalide après une écriture d'habilitation dans la même requête. Pas de cache inter-requêtes ni de cache partagé. | Budgets de `test_budget_requetes` et `test_requetes_bornees` respectés sans les relever ; tests T14 toujours verts ; test de révocation au sein d'une requête. |
| ADR-13 (v0.2) | Stockage hors ligne en IndexedDB, partitionné par compte | A06 : `localStorage` (≈ 5 Mo, synchrone, non purgé à la déconnexion) contient brouillons, file d'envoi et photos. La spec 21.1 prévoit IndexedDB. Une base par compte et par centre, purgée à la déconnexion après confirmation qu'aucun envoi n'est en attente (sinon avertir). **Mise en œuvre (T40)** : une base par compte, le centre étant porté par chaque entrée, car un agent affecté à deux centres n'a qu'une file d'envoi ; le serveur contrôle le centre de chaque fiche. Pas de bibliothèque obligatoire ; un petit module natif suffit. | CA-13c et CA-13e ; essai avec le nombre de photos fixé par V10. |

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

Systel ne dépend pas de Kazern Pilot. Le système n'émet aucune instruction de départ ni statut instantané faisant autorité. Les échanges externes passent par le SDIS et sont désactivés tant que leur usage n'est pas convenu. Le serveur authentifié fournit les pages HTML ; HTMX ne devient ni une seconde API métier, ni une exception de sécurité. Redis/Celery transportent les tâches, jamais la seule copie d'une donnée à conserver. PostgreSQL demeure la source de vérité des transactions ; les fichiers protégés doivent être compris dans les sauvegardes et tests de restauration.

### 1.3 Découpage et responsabilités

| Application existante | Responsabilité à préserver | Évolution ciblée |
|---|---|---|
| `organisation`, `comptes`, `audit` | SDIS/groupement/CIS, habilitations, identité, journal | Politique de portée cohérente, temporalité, traces fiables et gouvernance des règles |
| `core` | Navigation, cockpit, thème, utilitaires, kiosque | Compositions métier et composants réutilisables, pas de calcul métier parallèle |
| `personnel`, `competences` | Identité agent, affectations, titres, décisions d'aptitude, compétences, moteur d'éligibilité | Projections minimales, correction historique, règles partagées à date |
| `rh` | Visites, sessions, émargement, habillement, dossier et rapports RH | Appeler les services de compétence/aptitude existants ; corriger sans duplication |
| `planning` | Créneaux, affectations, disponibilités, échanges, confirmations et POJ | Séparer blocages et dérogations ; prévoir et tracer la version de règle |
| `materiel` | Parc, armement type et engin, stock et anomalies | Provenance Matoury, différentiel contrôlé, cohérence type/CIS, échéances datées |
| `verifications` | Gabarits versionnés, fiches, signatures, synchronisation, conflits | Autorisations avant idempotence, preuve locale/serveur, validation des versions |
| `registre` | Interventions terminées, rapports, main courante, passation | Corrections versionnées, réutilisation des consommations, import à terme |
| `documents` | Circuit documentaire, modèles, diffusion, accusés, PDF | Couvrir les consignes via extension raisonnée |
| `echanges` | Import/export Excel, aperçu et confirmation | Adaptateurs supplémentaires, rejouabilité, réversibilité |
| `parametrage` | CRUD des référentiels et paramètres | Portée des écritures, archives, historique et création CIS par modèle |
| `statistiques` | Projections et exports statistiques | Définitions communes, rapport d'activité complet |
| `notifications` | Messages, préférences, canaux et envois | Idempotence, confidentialité, reprise et supervision |
| Module d'activité SPV à concevoir (nom à décider) | Consolidation des faits d'activité, états mensuels | Seul nouveau domaine nécessaire identifié ; pas de moteur de paie autonome |

Direction des dépendances : les vues appellent les services et sélecteurs ; les services portent les invariants et les transactions ; les modèles et contraintes assurent les invariants locaux ; les modules consommateurs lisent via les sélecteurs ou contrats documentés. Les tâches asynchrones appellent les mêmes services. Aucun second ORM, aucune couche repository générique artificielle. Éviter les imports circulaires et les signaux métier cachés. Préférer un appel explicite ; `transaction.on_commit` pour les notifications qui ne doivent être émises qu'après succès. Employer une boîte d'envoi persistée si les tests démontrent qu'une perte entre commit et publication Celery compromet un besoin.

## 2. Modèle de données et multicentre

### 2.1 Autorité et portée des données (RF-01/02/23)

| Entités observées | Portée de référence | Règle cible |
|---|---|---|
| `SDIS`, `Groupement`, `CIS` | Instance / organisation | Un SDIS configuré explicitement ; groupement et CIS rattachés, CIS inactif exclu des actions courantes |
| `Utilisateur`, `Habilitation` | Compte, puis périmètre daté | L'identité ne suffit pas à autoriser une action ; rôle et portée valides au moment de la demande |
| `Agent`, `AffectationCIS`, `Grade`, `Competence`, `TypeTitre` | Agent et référentiels SDIS ; affectation CIS datée | Une fiche agent unique, pas de duplication pour une double affectation ; projections selon finalité et rôle |
| `Planning`, `ModeleCreneau`, `Equipe`, `ObjectifPOJ`, `Creneau`, `AffectationGarde`, `Disponibilite`, `Confirmation` | CIS ; agent partagé | Toutes les relations transverses sont compatibles avec le centre, le type et les périodes ; pas de double garde inter-CIS |
| `TypeEngin`, `PosteArmement`, `Engin`, `Article`, `Emplacement`, `DotationType`, `Compartiment`, `MaterielAttendu` | Référentiels communs / parc et emplacements CIS | Écriture partagée réservée à l'autorité approuvée ; variation locale sans mutation silencieuse des autres centres |
| `Gabarit`, `VersionGabarit`, `Fiche`, `Conflit`, `PhotoFiche` | Gabarit commun ou local, fiche CIS | Version publiée compatible et snapshot des attendus ; pièce protégée dans le même périmètre |
| `Intervention`, `EnginEngage`, `PersonnelEngage`, `Rapport`, `EvenementMainCourante`, `Passation` | Centre participant, numéro source SDIS | Cardinalité multi-CIS à décider V07 ; conservation des liens historiques |
| `DocumentCIS`, `VersionDocument`, `PieceJointe`, `Classeur`, `ModeleDocument` | CIS et destinataires | Portée et audience contrôlées à chaque lecture, export et pièce jointe |
| `ImportExcel`, `Notification`, `Envoi`, `EvenementAudit` | Acteur, destinataire, événement et contexte | Pas d'élargissement via lien, export ou job ; visibilité, rétention, corrélation explicites |

Ne pas ajouter systématiquement `cis_id` partout. Une relation univoque existante est suffisante si son chemin est vérifiable, indexable et testé. Lorsque deux clés de périmètre coexistent (ex. intervention SDIS et CIS), vérifier la cohérence à la création et à la mutation ; une contrainte locale ne protège pas automatiquement une relation croisée. Les contrôles inter-tables passent par services et transactions ; ajouter une contrainte DB quand PostgreSQL peut l'exprimer sans dénormalisation injustifiée. Les tâches, imports et Django admin respectent les mêmes invariants.

### 2.2 Autorisation concrète (RF-02)

- Centraliser les règles dans `comptes/perimetre.py` et les utilitaires de vue, compléter les politiques propres aux domaines plutôt que créer un nouveau moteur RBAC. Distinguer quatre notions : rôle effectif, accès à un CIS, permission sur un objet, visibilité de chaque champ. Le rôle direct détermine l'espace métier, pas le droit d'accéder à une ressource étrangère.
- Résoudre le centre de travail parmi les CIS autorisés pour l'action et actifs à date. Le choix de session est un confort UX, jamais une habilitation. Refuser les identifiants explicitement non autorisés sur les écritures ; ne pas basculer silencieusement vers le premier centre. Conserver un chemin séparé de consultation historique si approuvé.
- Annuaire : construire une liste paginée de projections autorisées, avec droit de voir les coordonnées de chaque agent calculé pour son périmètre. Ne pas appliquer un booléen global à toutes les cartes. Fiche propre : lecture personnelle, écriture personnelle limitée aux actions validées ; gestion RH évaluée indépendamment.
- Tester un chef du CIS A également agent du CIS B ; ancien membre du CIS A ; référent à périmètre groupement ; chef de centre également référent matériel ; utilisateur inactif ; support sans accès nominatif ; superutilisateur technique. Déterminer les permissions exactes avec V02, notamment le chef de garde sur sa garde plutôt que toute la vie du centre.
- Accès au type d'engin partagé : autorité SDIS ou délégation explicite. Pour le chef local, autoriser une variation d'engin ou de CIS conforme à la gouvernance, avec impact visible. Écriture groupée sur plusieurs engins : aperçu des cibles et contrôle individuel du droit.
- Appliquer le contrôle avant lecture de résultat, avant téléchargement ou rendu PDF, avant déchiffrement de données sensibles, avant mutation et de nouveau sur les ressources dépendantes. Une URL connue, un UUID ou la présence dans un menu ne confère aucun droit.

### 2.3 Historisation, corrections et concurrence (RF-04/09/11/23)

Conserver le paramétrage daté existant `Parametre` et le versionnement documentaire. Pour les règles susceptibles de changer un résultat publié (compétence, poste obligatoire, POJ, heures), identifier au minimum la source, la date d'effet et la version appliquée. Décider avec V04 quand un recalcul est nécessaire et quand l'instantané historique doit être préservé. Ne jamais réécrire silencieusement une garde passée.

Réutiliser la contrainte d'exclusion des affectations PostgreSQL. Pour les objectifs POJ à masques, la vérification applicative actuelle doit être sérialisée par périmètre commun (verrou sur parent CIS/type ou autre approche justifiée) afin que deux transactions ne valident pas ensemble des périodes incompatibles ; conserver les règles de priorité validées. Pour le journal, proscrire les mutations par les chemins applicatifs habituels ; préciser le modèle de menace et les limites des accès DBA, la rétention et la suppression réglementaire contrôlée. Tester les opérations bulk et l'administration. Ne pas promettre l'inviolabilité absolue.

Pour tout effet externe ou objet à écriture rejouable, clé d'idempotence bornée au type d'opération et au périmètre avec empreinte du contenu pertinent. Un rejeu identique retourne le résultat autorisé sans nouvel effet ; une même clé avec contenu incompatible déclenche un conflit explicite. Si le droit de lecture a disparu, ne pas retourner l'objet sous prétexte d'idempotence.

## 3. Conception des chaînes métier

### 3.1 Planning et POJ (RF-09 à 11)

Chaîne existante : disponibilité et cycles → génération → contrôles → publication → confirmation/échanges → feuille de garde. La génération reste déterministe, prévisualisable et modifiable avant publication. Aucun agent n'est affecté par suggestion non confirmée. Un contrôle bloquant n'est jamais transformé en simple avertissement par une justification générale.

Le calcul prévisionnel réutilise le moteur `competences.eligibilite` à la date et sur toute la durée du créneau. Supprimer le raccourci de `previsions.prevoir` qui dispense d'évaluation si `justification_derogation` existe ; les dérogations ne concernent que les règles explicitement dérogeables et validées. Relancer le calcul après absence, qualification, modification de garde ou changement de disponibilité technique. Les règles de prévision, les règles de publication et le référentiel d'armement humain sont distincts : l'armement matériel importé n'établit pas le nombre de personnes ou compétences nécessaires.

Le résultat affiche, pour chaque période, objectif applicable, effectif affecté, effectif éligible, postes non tenus, disponibilité technique connue et candidats disponibles (non affectés). Une couverture de personnes ne démontre pas à elle seule qu'un engin est armable. Différencier explicitement : non paramétré, non planifié, sous objectif, couvert, donnée non disponible. Une indisponibilité technique datée prise en compte dans le futur est une information de gestion, pas le statut opérationnel Systel. Si aucune règle locale n'est fournie, ne pas inventer le seuil.

Publication : aperçu des blocages, avertissements, postes manquants, dérogations autorisées, auteur et version. V04 décide si la publication sous POJ est autorisée avec signalement ou interdite ; ne pas bloquer arbitrairement une publication nécessaire. En cas de changement après publication, tracer l'ancien/nouveau titulaire, invalider seulement les confirmations concernées et vérifier les notifications.

### 3.2 Personnel, aptitude et formation (RF-05 à 08)

L'agent reste l'identité maîtresse. La visite est une étape administrative, la décision d'aptitude un fait daté distinct ; l'interface RH reçoit uniquement les données nécessaires autorisées, sans restriction ou détail médical. Référent formation : inscription, présence, résultats, clôture, correction justifiée. Une clôture alimente la compétence et le maintien dans la chaîne existante ; une correction ne crée pas une seconde séance comptabilisée. Les obligations à date sont des projections calculées, non des données à ressaisir. Le dossier numérique et les documents agent partagent une politique d'accès et rétention ; ne pas déplacer ni dupliquer automatiquement les pièces sans inventaire.

CRUD orienté métier : créer, consulter et modifier les brouillons/éléments modifiables ; terminer ou archiver une affectation ; corriger une donnée historisée par nouvel événement ; supprimer uniquement un brouillon non référencé si autorisé. L'absence passée qui affecte des heures validées doit provoquer une correction traçable, pas une suppression d'historique.

### 3.3 Armement, matériel et vérifications (RF-12 à 14)

Le modèle type → compartiments/contenants → matériel attendu/point de contrôle → surcharge engin → gabarit publié → fiche d'exécution est déjà amorcé. Le JSON Matoury transcrit des fiches de matériel, pas des règles de qualification du personnel. Pour chaque ligne source, l'identité documentaire (source, page, date de mise à jour, référence de ligne ou chemin, état de revue) doit pouvoir être conservée par une métadonnée légère, une table de correspondance ou un manifeste versionné. Ne pas imposer de migration lourde si une correspondance vérifiable suffit. Les valeurs non confirmées restent en brouillon ou exclues de la référence validée, sans les corriger par analogie avec un autre CIS.

Le différentiel type/engin existant doit présenter les ajouts, changements et retraits, préserver les exceptions validées, montrer l'impact sur les futures fiches et ne jamais modifier une fiche signée. Les quantités à zéro, contrôles sans quantité et éléments non renseignés ont des états distincts. A1–A8 de la transcription (audit §5) exigent arbitrage avant recette matérielle. L'application aux engins doit respecter la portée locale et la version source. Une dotation attendue ne constitue pas un inventaire constaté ni une déclaration automatique de disponibilité.

Mouvements : conserver le journal de stock et le traitement des écarts. Tester rejouabilité, concurrence, lots, articles sérialisés, péremptions, régularisation. Le comportement actuel de sortie insuffisante avec anomalie est à valider V03 ; ne pas le remplacer systématiquement par un refus qui masquerait la réalité terrain. L'anomalie critique propose une décision technique selon règles validées ; elle ne commande pas Systel. Lier la preuve de résolution à l'anomalie initiale, y compris lorsque le réassort ou une nouvelle vérification clôt la demande.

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

Le service existant `verifications.services.synchroniser` est le point d'évolution. Vérifier la ressource et le droit AVANT le retour `deja/conflit`; pour la création ponctuelle, vérifier le SDIS, le CIS, le type, la partie, l'usage permis et la version publiée du gabarit. Une version différente sur une fiche existante ne doit pas écraser automatiquement les attendus : appliquer la politique approuvée (accepter le snapshot d'origine ou arbitrage). Validation serveur : champs et tailles bornés, coordonnées facultatives et valides selon besoin DPO, image/signature contrôlées, dates et ordre des opérations cohérents, erreurs 4xx structurées. La signature est une trace d'attribution ; ne pas la présenter comme signature électronique qualifiée.

Remplacer le stockage global par une partition minimale par instance/compte/CIS et identifiant de saisie. IndexedDB peut être retenu pour les brouillons et files transactionnelles si la recette confirme son intérêt ; ce n'est pas une garantie de confidentialité contre un script de même origine ou un appareil compromis. En poste partagé, limiter ou désactiver le stockage nominatif durable selon V10. Les caches de réponses privées ne doivent pas se servir d'un `ignoreSearch` qui confond les CIS. Séparer cache statique et cache autorisé personnel, purge déterministe à la déconnexion/expiration, aucun envoi automatique sous une autre identité. Les données non envoyées restent récupérables via procédure contrôlée ou sont supprimées avec consentement explicite et avertissement, selon politique approuvée. Quota saturé : état d'erreur visible, ne pas prétendre avoir sauvegardé. La révocation distante ne peut pas effacer physiquement un appareil déconnecté : limiter durée, contenu et exposition.

La garde et le moment d'autorisation d'une saisie hors ligne nécessitent V02/V10 : au retour réseau, une garde peut être terminée. Ne pas accepter rétroactivement sur la seule foi d'une heure fournie par le client ; ne pas perdre non plus une saisie légitime. Prévoir une preuve minimale du contexte initial délivrée par le serveur et une procédure de validation humaine pour le doute, puis définir la durée autorisée. Tester hors ligne avant/pendant/après changement d'utilisateur et d'affectation.

### 3.5 Registre et rapports (RF-15)

Conserver l'enregistrement a posteriori et le préremplissage par la garde, le numéro source Systel, les rapports par engin et la main courante. L'identification d'une intervention multi-CIS nécessite V07 : si un même numéro correspond réellement à plusieurs CIS participants, séparer l'identité de l'événement source et la participation locale (modèle proposé), plutôt que dupliquer les interventions ou exposer toutes les données d'un autre centre. Si le numéro correspond toujours à un seul CIS dans le périmètre d'échange, conserver le modèle actuel. Le contrat d'import est préalable à tout changement de cardinalité.

États existants à recetter : brouillon → soumis → verrouillé ; retour à rédaction ; correction après verrouillage par nouvelle version, avec motif et conservation de l'ancienne. La consommation ne doit être appliquée qu'une fois ; une correction compare la version précédente et la nouvelle, produit les mouvements compensatoires nécessaires et journalise la décision. Les ressources liées (agents, engins, articles, emplacements) sont validées dans le même périmètre. Aucun contenu médical nominatif ; tester la minimisation du texte libre et des PDF. Les exports affichent la date de production, le centre et la version de référence.

### 3.6 Documents, consignes, garde et kiosque (RF-16/17)

Le module `documents` possède déjà un circuit de rédaction, validation, diffusion, archivage et accusés. Étendre le type `note_service` ou un type de consigne spécifique uniquement si le besoin distingue réellement les cycles de vie. Métadonnées cibles à valider : début et fin d'effet, portée de diffusion, caractère obligatoire, audience effective, état de lecture. Une mise à jour significative après diffusion passe par une nouvelle version ; décider si un nouvel accusé est requis. Les consignes en vigueur alimentent l'espace agent, la passation et le kiosque via une projection unique ; les notes ponctuelles de main courante demeurent des événements horodatés. Les consignes confidentielles n'apparaissent pas sur l'écran partagé.

Le kiosque existant lit les plannings publiés. Afficher l'heure de rafraîchissement et distinguer « aucune confirmation demandée », « demandes partielles », « en attente », « toutes confirmées » en rapportant le nombre des confirmations pertinentes à celui des affectations concernées. L'état sans données n'est jamais un état vert. Le compte dédié reste reporté par décision B9 ; recette en environnement maîtrisé, aucune ouverture permanente sur poste partagé tant que le mode d'accès n'est pas approuvé. La passation fige les faits transmis et identifie réception et rectifications ; ne pas la reconstruire a posteriori à partir de valeurs courantes.

### 3.7 Activité SPV et rapport d'activité (RF-19/20)

L'activité et le rapport d'activité constituent deux vues différentes de faits partagés. Ne pas considérer les compteurs planning comme un état de vacations validé. Construire, après V08, une projection des faits de garde, intervention, formation et autres activités approuvées ; chaque ligne conserve l'origine, la période, le centre, l'agent et la nature. Dédoublonner sur la référence source et appliquer les règles de chevauchement réellement validées par le SDIS. Si les corrections et états verrouillés exigent une persistance, créer les entités minimales proposées « fait d'activité », « état mensuel » et « lignes validées » (noms techniques à choisir au développement). Un état suit brouillon → contrôlé → validé/verrouillé → exporté ; une correction après validation passe par un ajustement tracé, pas par l'écrasement. Aucun taux ou barème non fourni ne doit être inventé. Exporter le format convenu avec RH/paie ; conserver l'empreinte et la version des règles de calcul.

Pour le rapport mensuel/annuel, réutiliser les sélecteurs de `statistiques`, `registre`, `planning`, `rh` et `materiel`. Créer un catalogue de KPI documenté (source, formule, dénominateur, période, filtres, exclusions, définition du statut valide, règle de consolidation). Exemple : taux de vérification = fiches exigibles réalisées / fiches exigibles selon les exclusions validées ; aucune fiche exigible → « non applicable », non 100 %. Éviter les incohérences entre cockpit, rapport et export ; mêmes projections pour un même périmètre et une même date de référence. Rendu PDF via WeasyPrint existant, Excel via `echanges.classeurs`, CSV si requis. L'export est journalisé, filtré avant agrégation et ne contient pas de détail nominatif non autorisé.

### 3.8 Imports, notifications et échanges (RF-21/22)

Réutiliser le flux import actuel : fichier → analyse → aperçu des créations/mises à jour/rejets → confirmation → exécution transactionnelle → bilan. L'aperçu n'autorise pas une exécution ultérieure si les droits, données ou règles ont changé. Vérifier l'empreinte du fichier, la version de mapping, le périmètre et les conflits lors de la confirmation. Ne pas écraser un agent, un rôle ou une donnée métier approuvée par défaut. Les rejets mentionnent ligne et champ sans exposer de secrets. L'envoi de mots de passe provisoires par email existant mérite revue ; privilégier l'invitation à usage unique déjà disponible ou une procédure approuvée. Pour les formats futurs, prévoir un contrat d'adaptateur limité aux interventions terminées, disponibilités prévisionnelles et feuille de garde autorisées. Aucun connecteur réel sans validation d'accès et exemples de fichiers.

Notifications : conserver les préférences et la stratégie push/e-mail/SMS en repli ; appliquer les plages de silence et exceptions critiques validées, plafonds de coûts, limites et retries. Un identifiant de notification peut être partagé entre les canaux, mais chaque tentative doit être suivie sans double envoi incontrôlé. Les notifications sur écran verrouillé ne doivent pas afficher de données sensibles ; le lien nécessite la session/autorisation appropriée ou un jeton à durée et finalité limitées. Les tâches Celery sont relançables, supervisées et testées avec fournisseurs simulés, puis en recette réelle sur comptes autorisés.

## 4. Interfaces par métier — conception sans refaire l'identité visuelle

Réutiliser `base_app`, `partials/entete_page`, `partials/kpi`, les composants de `assets/kazern.css`, les thèmes et la navigation existante. Les écrans ci-dessous sont une conception fonctionnelle, pas des captures ni une refonte graphique imposée. L'objectif est de donner à chaque profil une surface de travail qui organise les décisions et les actions, indépendamment du contrôle d'accès serveur. Les choix précis d'ordre, seuil d'alerte et droits à valider avec les utilisateurs.

| Espace | Premier écran / priorité | Actions de premier niveau | Détail et états |
|---|---|---|---|
| Chef de centre | Cockpit décisionnel existant : garde/POJ, parc, alertes, décisions | Arbitrer, publier, traiter une exception, suivre | Contexte du centre, période, source, statut et retour à la liste de décisions ; aucun travail terrain imposé |
| Chef de garde | Relève en cours et prochaine garde, feuille, confirmations, anomalies, passation | Traiter un refus, ouvrir une anomalie, transmettre/accuser réception | Distinguer planifié/confirmé/réel constaté, responsabilités et signalements à traiter |
| Agent / SPV | Prochaine garde, confirmation attendue, disponibilité, obligations | Confirmer, déclarer, demander un échange, consulter | États vides orientés action, mobile en priorité, données personnelles uniquement |
| Conducteur / équipier / chef d'agrès | Tâches de sa garde, vérifications et rapports autorisés | Saisir, enregistrer, signer, reprendre | Progression, partie, contrôle attendu, erreurs, état de réception ; aucune confusion entre local et serveur |
| RH | File de travail dossiers/échéances/visites/formation/habillement | Ouvrir un dossier, corriger, importer, exporter | Tri/pagination, filtres, statut de suivi et échéances ; vues réduites de l'aptitude |
| Aptitude | Décisions et visites relevant de son périmètre | Saisir/actualiser une décision | Historique, date d'effet ; pas de détails médicaux sur écrans d'autres rôles |
| Formation | Calendrier, obligations, inscriptions, maintien | Préparer une session, émarger, clôturer | Alertes de compétence, absence et report ; preuve de clôture |
| Matériel | Parc, armements, vérifications, écarts et échéances | Éditer une dotation, revoir un différentiel, traiter une anomalie | Vue arbre et accès recherche ; absence de référence validée et divergences explicites |
| Encadrement | Synthèse selon périmètre de délégation | Filtrer, consolider, exporter si autorisé | Pas de fuite d'une donnée locale ; granularité validée |
| Admin fonctionnel | Référentiels, centres, habilitations, contrôles | Ajouter, archiver, réactiver, vérifier impact | Séparer commun SDIS et local CIS ; pas de suppression destructive |
| Support | Santé de l'instance, erreurs, tâches et déploiement | Diagnostiquer avec identifiants de corrélation | Pas de noms, dossiers ni données terrain par défaut |

### 4.1 Cockpit et parcours

Le cockpit `core/tableau_de_bord.py` et `core/cockpit.py` sont le point d'entrée de pilotage existant. Réorganiser uniquement les blocs dont le test utilisateur établit une friction. Afficher les décisions avec action principale explicite, contexte, date et impact ; action HTMX si elle ne masque pas un contrôle, retour à la même période et au même centre. Le chef de centre n'a pas à parcourir une liste de toutes les fiches terrain pour découvrir un retard ; il doit voir les écarts et pouvoir accéder à la synthèse autorisée. Un cumul de rôles ne doit pas juxtaposer un écran interminable : sélectionner un contexte de travail explicite si nécessaire, sans changer l'autorisation serveur. Respecter l'arbitrage D1 (pas de sélecteur pour un seul centre), mais afficher clairement le centre courant dès que deux centres sont accessibles.

### 4.2 HTMX, mobile et accessibilité

- Conserver les formulaires HTML standards et les redirections POST/Redirect/GET comme repli lorsque possible ; HTMX améliore recherche, filtres, pagination, édition en ligne et décisions courtes. Pour les parcours PWA, fournir un état réseau explicite si JS indispensable.
- Utiliser des fragments rendus côté serveur cohérents avec le rendu pleine page. Le fragment et la page partagent la même politique de permissions. Traiter les erreurs de validation au niveau du champ et résumé accessible ; gérer 403, session expirée, conflit, perte réseau et erreurs serveur distinctement. Restaurer le focus après remplacement ; annoncer les changements via une région de statut appropriée ; ne pas réinitialiser les filtres à chaque action.
- Debounce recherche instantanée, annuler/remplacer les requêtes obsolètes, indicateur de chargement discret, empêcher double soumission et conserver un retour fonctionnel en navigation clavier. Tester les retours navigateur et les URLs partageables ; inclure centre/période si nécessaire.
- Animation limitée à transition d'état courte et fonctionnelle ; respecter `prefers-reduced-motion`. Ne pas ajouter de dépendance pour une micro-animation. Réserver les confirmations aux actions irréversibles, sensibles ou à impact collectif ; ne pas confirmer chaque action ordinaire.
- Les grandes listes sont paginées côté serveur ; les tableaux mobiles offrent accès aux colonnes utiles et détail, sans scroll horizontal forcé sur toute la page. Pour le glisser-déposer de l'armement, prévoir les boutons de déplacement clavier/toucher. Les graphiques SVG existants conservent une table équivalente ; vérifier les infobulles avec clavier et lecteur d'écran.
- Utiliser les couleurs de la charte actuelle avec état textuel et pictogramme, et tester les contrastes réels sur fond translucide clair/sombre. Respecter la cible tactile existante et tester au soleil, en 3G simulée, sur matériel représentatif. Ne pas inventer une nouvelle charte ni substituer l'identité du studio à celle du produit.

### 4.3 Critères de recette des interfaces

Chaque rôle doit accomplir son scénario de référence en environnement de recette avec données synthétiques représentatives. Mesurer nombre d'étapes, erreurs, changements de contexte, temps utile, compréhension des états, réussite sur mobile/clavier. Comparer à l'écran actuel avant d'engager une modification graphique. Les parcours fréquents ne doivent pas nécessiter de connaître l'organisation des applications Django. Pour les actions terrain simples, la cible de trois gestes du cahier des charges s'applique lorsque la sécurité et le nombre de données à renseigner le permettent ; une fiche complète de plusieurs dizaines de contrôles n'est pas réductible à trois gestes sans compromettre l'exactitude.

## 5. Sécurité, exploitation et qualité

### 5.1 Modèle de menace initial

| Frontière / actif | Risque | Contrôle cible et preuve |
|---|---|---|
| Navigateur / API HTMX | Accès inter-CIS, CSRF, XSS, export direct | Autorisation par objet, projections, tests HTTP et HTMX, CSP vérifiée |
| Appareil hors ligne / kiosque | Données persistantes, session partagée, attribution erronée | Partition, purge, durée, procédure de reprise et tests compte A/B |
| Import / fichiers / PDF | Fichier malveillant, taille, liens, injection de formule, accès pièce | Validation contenu et quotas, stockage protégé, contrôles de lecture, sorties neutralisées, tests négatifs |
| Identité / liens / MFA | Réutilisation, bruteforce, compte sorti, jetons exposés | TOTP, révocation, expiration, usage unique, stockage d'empreinte, redaction logs, tests de concurrence |
| Base / migrations / audit | Altération, perte, incohérence | Transactions, contraintes, rôles DB, sauvegarde/restauration, tests de reprise |
| Tâches / fournisseurs | Double effet, échec silencieux, divulgation, coût | Idempotence, retry borné, supervision, plafonds et contenu minimal |
| Exploitation TUS | Accès nominatif excessif | Comptes techniques séparés, accès exceptionnel approuvé, temporisé et journalisé |

Ne pas divulguer les détails des agents dans les preuves techniques ou logs. Les fichiers d'armement originaux, données RH et captures réelles ne doivent pas être publiés automatiquement dans le dépôt public ; classification et dépôt privé approuvés. Le dépôt public en soi n'est pas une fuite démontrée ; vérifier l'historique, les secrets et les jeux de données avant toute mise à disposition. Le RGPD, l'ASVS OWASP et WCAG/RGAA sont des références de vérification, pas des certifications obtenues. DSI/DPO doivent approuver les règles de conservation et de traitement, notamment aptitude, photos, signatures, géolocalisation et exports.

### 5.2 Déploiement et exploitation (RNF-06 à 11)

Conserver le Docker Compose existant (`web`, `worker`, `beat`, `db`, `redis`) et Coolify comme cible historique. Déployer l'image du SHA candidat, pas une branche mouvante. Prévoir un environnement de recette isolé avec données synthétiques, des secrets distincts, un compte DB applicatif limité, TLS et une politique de sauvegarde documentée. Vérifier readiness web/DB, état et retard du worker/beat, erreurs, backlog de tâches, envois échoués, stockage, sauvegardes. Une sonde SQL ne suffit pas à démontrer l'exploitabilité du système. Restauration DB + fichiers + clés requises dans environnement isolé, sans exécuter de notifications réelles. Préparer rollback code et stratégie DB par migration ; aucune opération destructive sans sauvegarde vérifiée et procédure validée.

Performance : baselines par rôle et centre, données représentatives, distribution p50/p95/p99, tailles transférées avec et sans cache, budgets SQL sur les écrans critiques. Cibles héritées de `spec.md` §18 (p95 <300 ms, kiosque <1 s, pages mobiles <200 Ko et charge 50 CIS/3 000 agents/100 000 interventions annuelles), à mesurer et confirmer. Les requêtes groupées et budgets existants sont à conserver. Éviter d'optimiser sur la base de démo à 40 agents seulement ; mesurer concurrence et volume. Le cache ne doit jamais traverser une frontière de droits. Cible disponibilité 99,5 %, RPO 1 h, RTO 4 h, alerte <5 min : objectifs, non engagements prouvés.

### 5.3 Exécution des contrôles sur le SHA candidat

Exécuter dans un checkout isolé après accord sur la baseline. Commandes existantes du README et de la CI ; configurer PostgreSQL/Redis de recette et les secrets non réels. Ne pas utiliser la base du centre.

```bash
git rev-parse HEAD
python --version
npm ci --no-audit --no-fund
npm run css
ruff check .
ruff format --check .
python manage.py makemigrations --check --dry-run
pytest -o addopts='' -q --cov=kazern --cov-report=term
# Avec configuration de production simulée et secrets de recette :
python manage.py check --deploy --fail-level WARNING
docker build -t kazern-pilot:recette .
```

La facturation GitHub Actions n'empêche pas l'exécution locale de ces commandes dans un environnement adapté. Les tests de propriétés, concurrence PostgreSQL, matrice permissions, Playwright, axe/RGAA, charge, restauration et recette métier complètent la suite ; leurs scripts ou commandes exacts devront être ajoutés au dépôt s'ils manquent, pas inventés comme déjà existants. Publier un registre de preuves avec SHA, date, commande, versions, données utilisées, résultat, artefact et limites. Les résultats historiques de `plan.md` restent historiques.

## 6. Stratégie de livraison et migration

1. Figer la branche canonique après revue de divergence et compiler le registre des preuves. Ne pas merger ni modifier la branche par défaut pendant cette phase documentaire.
2. Reproduire les constats P0 et valider les règles métiers sensibles. Corriger par lots isolés : autorisations, PWA, éligibilité/POJ, données d'armement et journalisation. Aucun enrichissement graphique ne doit retarder une correction P0.
3. Recetter les domaines existants sur jeux synthétiques mono-CIS puis deux CIS (rôle mixte, agent multi-affecté, type commun, imports et exports, tâches planifiées). Vérifier que les corrections ne cassent pas Matoury.
4. Achever les chaînes manquantes consignes, activité SPV, rapports et échanges validés ; compléter les CRUD selon les cycles de vie. Ne pas créer un module pour chaque écran ni pour chaque demande non approuvée.
5. Industrialiser l'ouverture d'un second CIS par configuration : modèle de centre, paramètres communs/localisés, comptes et référentiels autorisés, aperçu et journal. Ne copier aucune donnée personnelle, garde passée, intervention ou stock réel. Faire une recette d'ouverture chronométrée sur environnement de test, puis un essai d'exploitation si autorisé.
6. Réaliser les contrôles de sécurité, performance, accessibilité et exploitation ; soumettre validation DSI/DPO et métier, bascule contrôlée et procédure de repli. Maintenir AGATT/cahiers ou autre source actuelle selon plan de transition accepté jusqu'à recette ; aucune suppression d'historique.

Les migrations nécessaires seront déterminées à partir des modèles et données réellement constatés dans le checkout. Privilégier ajout de champs facultatifs, backfill validé, contraintes après contrôle et seulement ensuite retrait de l'ancien chemin. Les valeurs inconnues restent inconnues : pas de remplissage automatique de règles locales. Toute décision, écart ou compromis est répercuté dans `plan.md` (SPEC/DECISIONS/RISKS/BACKLOG) à l'étape d'implémentation.

## 7. Compléments v0.2

### 7.1 Remettre `main` au vert (RNF-15 ; A37, ADR-12)

- Formatage : `ruff format` sur les 5 fichiers signalés, commit séparé sans autre changement.
- Requêtes : rétablir dans `comptes/perimetre.py::_habilitations` une mémoïsation sur l'objet utilisateur (ADR-12). Conserver les filtres T14 (dates, CIS et groupement actifs) dans la requête mémoïsée. Remesurer les 12 pages et l'arborescence ; si un budget reste dépassé, en chercher la cause propre, ne pas relever le seuil.
- `qui_est_qui_hors_centre` : deux comportements défendables. (a) Lecture « Qui est qui » d'un autre centre → 403, cohérent avec T14 ; mettre à jour le test. (b) Lecture neutre → retour silencieux à son propre centre. Recommandation : (a), car le repli silencieux est précisément ce que T14 a retiré ; la décision appartient au porteur (pas de règle métier en jeu).

### 7.2 Horloge des tests (RNF-14 ; A26, ADR-11)

Une fixture `horloge` (dans `conftest.py`) fige `django.utils.timezone.now` à un instant aware en `America/Cayenne` ; `localdate()` en découle. `planning/selectors.py:239` passe par `timezone.localdate()` pour être couvert. Les deux tests en échec reçoivent un instant explicite (garde en cours, retour d'intervention dans le passé). Une tâche de vérification exécute la suite à 00 h 30, 07 h 29, 12 h 00, 23 h 59, un 31/12 et un 1er du mois (paramètre de la fixture via variable d'environnement), une fois, puis à chaque modification des règles de date.

### 7.3 Inventaire et écran des paramètres datés (RF-25 ; A27)

- Inventaire : un module unique déclare chaque clé (`planning/regles.py::DEFAUTS`, `registre` `DELAI_RAPPORT_HEURES`, seuils d'échéance, heures FMPA du référentiel) avec libellé, unité, portée (SDIS/CIS), valeur technique par défaut et statut de validation. Ce module ne change pas les valeurs ; il les rend visibles.
- Écran : sous `parametrage`, une page « Règles et paramètres » liste chaque clé, valeur en vigueur, date d'effet, source (« défaut non validé » ou « validé par… le… ») et historique. Ajout d'une nouvelle valeur datée par formulaire, jamais modification d'une ligne passée ; réutilise le modèle `organisation.Parametre` existant, pas de nouveau modèle si ses champs suffisent (à vérifier : auteur et motif).
- Signalement : le cockpit du chef de centre affiche un seul bloc « N règles appliquées sans validation locale », lien vers l'écran. Pas d'alerte par agent.
- Droits : écriture réservée au rôle désigné par V01 et à la portée de la clé ; lecture pour le chef de centre.

### 7.4 Espace du chef de garde (RF-28 ; A32, A33)

Conception fonctionnelle à valider avec un chef de garde de Matoury ; s'appuie sur les blocs existants de `core/tableau_de_bord.py` et `core/cockpit.py`, sans nouvelle application Django.

| Zone | Contenu (existant réutilisé) | Action directe |
|---|---|---|
| En-tête | garde en cours : centre, période, rôle exercé (chef de garde) et, en second, poste tenu | — |
| Équipe | feuille de garde publiée, confirmations en attente / refus de **cette** garde | relancer, traiter un refus |
| Couverture | POJ du jour par type d'engin (prévisions existantes) | ouvrir la prévision du jour |
| Vérifications | fiches attendues / reçues / en anomalie pour la garde | ouvrir une fiche ou une anomalie |
| Main courante | derniers faits, saisie rapide (formulaire existant, HTMX) | ajouter un fait |
| Relève | passation à émettre ou à recevoir (registre existant) | rédiger / accuser réception |

Les entrées personnelles d'agent (« Mes compétences », « Mes données »…) passent dans un menu « Mon espace » replié, commun à tous les rôles. Les compteurs non discriminants (FMPA 0 h partout) ne sont pas affichés au chef de garde ; ils remontent au chef de centre comme constat de configuration (lien 7.3).

### 7.5 HTMX ciblé (A31)

Pas de généralisation. Cibles, par fréquence d'usage mesurée en recette : confirmer / refuser une garde (agent), ajouter un fait en main courante, filtres et pagination de l'annuaire et des listes RH, traitement d'une anomalie. Chaque fragment garde son équivalent pleine page et la même vérification de permission (§ 4.2).

### 7.6 Notifications (RF-27 ; A29)

- `SMSConsole` : masquer liens et numéros dans le journal (le texte complet ne sert pas au développement).
- Fournisseur réel : adaptateur derrière l'interface existante, choisi après V12 (couverture +594, coût, contrat) ; aucun fournisseur nommé ici.
- Push : soit tests d'interopérabilité contre des services push réels, soit remplacement du chiffrement maison par une bibliothèque maintenue ; décision à documenter.

### 7.7 Parc de recette et armement en personnels (RF-30 ; A38)

`donnees_demo` reste synthétique. Un second jeu « recette Matoury » (anonymisé, hors dépôt public si V12 l'exige) reprend le parc réel et les compositions validées. Les postes VSAV HR, VID et les éventuelles compétences propres au FPT SR ne sont ajoutés au référentiel qu'après V11 ; d'ici là, l'écran POJ signale ces types comme « sans composition validée » plutôt que de les assimiler à un type générique.

### 7.8 Démonstration et secrets (RNF-16 ; A34)

`donnees_demo` exige un réglage explicite (`KAZERN_ENV=demo` ou équivalent) et refuse sinon ; mot de passe de démo généré à l'exécution et affiché une fois dans la console, retiré du README.


## 8. Demandes du porteur du 12/12/2026 (RF-31 à RF-36)

### 8.1 Couverture des compétences par leurs prérequis (RF-31, ADR-14)

ADR-14 : la relation existante `Competence.prerequis` porte aussi la couverture. Un agent qui détient une compétence C valide (ou à maintenir) tient, pour l'éligibilité, toutes les compétences de la fermeture transitive des prérequis de C qu'il ne détient pas lui-même. Pas de nouvelle relation : le paramétrage existant (CE_INC → EQ_INC, CA_INC1 → CE_INC…) exprime déjà la hiérarchie ; un « chef d'équipe tout engin » qui doit couvrir l'équipier SAP reçoit EQ_SAP en prérequis. Mise en œuvre dans `competences/eligibilite.py::etat_competence` (fonction pure, contextes déjà préchargés) : un prérequis non détenu d'une compétence détenue n'est plus « non valide » ; une compétence demandée et non détenue est « couverte » si une compétence détenue valide la contient dans sa fermeture. Une compétence détenue explicitement garde son propre état (suspendue, expirée).

### 8.2 Motifs d'aptitude (RF-32)

`evaluer` distingue « aptitude expirée le … » (date passée au début du créneau) et « aptitude valable jusqu'au … (visite à renouveler) » (échéance avant la fin du créneau).

### 8.3 Postes depuis le type d'engin (RF-33)

La fiche d'un type d'engin dans le paramétrage liste ses postes avec un lien de modification ; le référentiel « Postes d'armement » passe des rôles `ADMIN` aux rôles `PARC`, comme les types d'engins. Réserve A09/T15 maintenue : quand un second centre partagera ces types, la modification d'un poste commun sera réservée à l'échelon SDIS.

### 8.4 Armement par défaut (RF-34)

`initialiser_referentiels` appelle l'import des fiches (`armement.importer`) après le chargement des référentiels. Sur l'écran du parc, une action POST « Charger les fiches d'armement », réservée aux rôles de parc, exécute le même import et affiche le bilan. Aucune nouvelle table.

### 8.5 Garde du jour (RF-35)

- Modèle : `IndisponibiliteGarde` (affectation, début, fin facultative, motif `caserne` | `autre`, précision, déclarée par). Une affectation est indisponible à l'instant t si une période la couvre. Migration additive.
- Services (`planning/garde_du_jour.py`) : `ajouter`, `retirer`, `declarer_indisponible`, `lever_indisponibilite`. `ajouter` réutilise `services.affecter` (mêmes contrôles) puis, si la garde est commencée, avance le début de l'affectation à l'instant d'ajout. `retirer` exige un motif si la garde est commencée et délègue à `services.retirer` (suppression journalisée avec l'heure et le motif). Clore l'affectation à l'heure du retrait supposerait de remplacer la contrainte unique (créneau, engin, poste) par une exclusion temporelle, ce qui touche le POJ, les prévisions et l'assignation des fiches : écarté tant que la règle de décompte des heures (V-RF35) n'est pas validée.
- Droits : rôles `CHEF_GARDE`, `CHEF_CENTRE`, `ADMINISTRATEUR` sur le CIS, et seulement pour un créneau publié en cours ou commençant aujourd'hui (`garde_du_jour.peut_modifier`, `peut_declarer`). Les écrans de la planification (créneau, candidats, affecter, retirer) sont réutilisés avec ce contrôle, sans écran parallèle ; un renfort s'ajoute depuis le créneau.
- Écran : la feuille de garde du jour (`planning/feuille_du_jour`) gagne, pour ces rôles, les actions par ligne (indisponible / disponible, retirer) et un ajout par poste libre ou en renfort, en fragments htmx avec repli pleine page.

### 8.6 Documents (RF-36)

Gabarits repris des deux applications de référence et adaptés au vocabulaire et à la charte du centre :
- d'eebc : architecture `pdf/feuille` → `_styles` + `_en_tete` (élément courant `running()` répété sur chaque page) + `_pied` (référence, pagination) + `gabarits/<nature>.html` (lettre, note, compte rendu, rapport, attestation, standard) + `_signature.html` (variantes droite, gauche, centre, attestation avec cachet) ; filet d'accent, surtitre, ornement, grille d'en-tête de la note ;
- d'iteag : charte institutionnelle (bandeau d'identité, typographie, encadrés, tableaux) ;
- polices : celles disponibles localement (pas de requête externe, CSP `self`).
Correspondance : note de service → note (memo) ; compte rendu → compte rendu (minutes) ; rapport → rapport ; attestation → attestation (certificate) ; lettre / courrier → lettre ; autres → standard.
