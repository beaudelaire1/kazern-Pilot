# KAZERN PILOT — Cahier des charges

**Plateforme de gestion de centre d'incendie et de secours**
Maître d'œuvre : Trait d'Union Studio — traitdunion.studio
Version 2.0 — 08/12/2026 — Projet pour validation client

> **Note d'alignement (12/12/2026, T105).** Ce cahier des charges reste la référence d'intention. Les
> règles chiffrées qu'il propose (repos, plafonds, délais, seuils, POJ) ne sont pas validées pour le CIS de
> Matoury : les valeurs réellement appliquées et leur statut sont dans `docs/specs/valeurs-par-defaut.md`,
> l'état vérifié de chaque fonction dans `docs/specs/tasks.md` (PARTIE 0). Les exigences liées au changement
> d'heure sont sans objet à Cayenne (pas d'heure d'été) et ne servent qu'à un déploiement en métropole.

**Légende**
[▪︎] indispensable — livré dans le lot initial  
[-] complémentaire — livré si la charge le permet  
[-] … *(option)* — développé seulement après validation sur le terrain  

---

## 0 - CADRE DU PROJET

### 0.1 - Contexte
- AGATT est obsolète et instable ; le reste repose sur des fichiers Excel et des cahiers papier (main courante, vérifications, passation, matériel).
- Conséquence : planning, vérifications et suivi des compétences dépendent de la mémoire des cadres ; double saisie ; aucune alerte ; aucune traçabilité.
- Kazern Pilot remplace **AGATT, les Excel et les cahiers**. Il ne remplace **pas Systel** (START, mySTART+).
- Cible : un CIS pilote du SDIS 973, puis les autres CIS, puis d'autres SDIS (Antilles, Réunion, métropole).

### 0.2 - Positionnement : avant, pendant, après l'intervention

| Moment | Outil | Exemples |
|--------|-------|----------|
| **Avant** (prévisionnel, préparation) | **Kazern Pilot** | Planning, confirmation de présence, prévisions d'effectifs, vérifications, formation, RH, inventaire |
| **Pendant** (temps réel) | **Systel — inchangé** | Appel, alerte, départ, suivi en direct, statut opérationnel, disponibilité instantanée |
| **Après** (administratif, analyse) | **Kazern Pilot** | Registre des interventions, rapports, consommation de matériel, activité des agents, statistiques |

### 0.3 - Hors périmètre
- Réception des appels, alerte, engagement des moyens (Systel).
- Suivi des interventions en direct ; statut opérationnel des engins et des personnels (Systel).
- Disponibilité instantanée des SPV (mySTART+).
- Dossier médical des agents et bilan médical des victimes (régime des données de santé).
- Paie (export uniquement), prévention ERP, DECI, messagerie instantanée.

### 0.4 - Objectifs mesurables (6 mois après bascule)

| # | Objectif | Indicateur |
|---|----------|-----------|
| O1 | Source de vérité unique | 0 Excel de pilotage ; 0 cahier de main courante ou de vérification |
| O2 | Feuille de garde fiable | 100 % des gardes publiées ≥ J-7 ; écarts POJ signalés automatiquement |
| O3 | Présence confirmée | ≥ 95 % de confirmations à H-24 |
| O4 | Engins vérifiés | 100 % des vérifications de prise de garde saisies ; anomalies suivies jusqu'à clôture |
| O5 | Compétences à jour | 0 agent affecté à un poste pour lequel il n'est pas éligible |
| O6 | Rapports sans ressaisie | Rapport d'activité mensuel généré en < 1 minute |
| O7 | Réutilisable | Nouveau CIS par paramétrage seul, en moins d'une journée |

### 0.5 - Rôles

| Rôle | Périmètre | Droits principaux |
|------|-----------|-------------------|
| Agent (SPP, SPV, PATS) | Soi-même | Sa fiche, ses gardes, ses compétences ; disponibilités prévisionnelles ; confirmer/décliner ; échanges ; vérifications assignées ; consignes |
| Chef d'agrès | Engins de sa garde | + Rapport d'intervention de son engin ; signature des vérifications |
| Chef de garde | CIS, garde en cours | + Garde du jour ; remplacements ; main courante ; validation des rapports ; indisponibilité technique |
| Chef de centre / adjoint | CIS | + Planning ; échanges et absences ; paramétrage du CIS ; tableaux de bord ; états d'activité |
| Référent formation | CIS / groupement | Sessions, inscriptions, validations, FMPA |
| Référent matériel | CIS / groupement | Parc, dotations, stocks, gabarits de vérification, tickets |
| Gestionnaire RH | CIS / groupement / SDIS | Fiches agents, documents, engagements, absences, exports |
| Référent aptitude (SSSM) | SDIS | Décision d'aptitude uniquement |
| Encadrement | Groupement / SDIS | Lecture consolidée, rapports |
| Administrateur fonctionnel | SDIS | Référentiels, rôles, paramètres |
| Support TUS | Instance | Exploitation ; aucun accès nominatif par défaut |

### 0.6 - Principes directeurs
- Zéro double saisie : une donnée saisie une fois est réutilisée partout.
- Règles métier paramétrables, jamais codées en dur (elles varient selon le règlement opérationnel de chaque SDIS).
- Terrain d'abord : mobile, gants, soleil, nuit, réseau faible ; trois gestes maximum ; hors ligne sur les parcours terrain.
- Hors chaîne opérationnelle : une panne de Kazern Pilot n'a aucun effet sur un départ.
- Pas de doublon avec Systel : ce qui y est tenu est importé, jamais ressaisi.
- Traçabilité totale ; minimisation des données ; pas de surcharge ; propriété du code et réversibilité.

---

## 1 - SOCLE : ORGANISATION, COMPTES ET SÉCURITÉ DES ACCÈS

### 1.1 - Organisation
[▪︎] Arborescence SDIS → groupements → CIS  
[▪︎] Affectation principale et affectations secondaires d'un agent (double appartenance fréquente chez les SPV)  

### 1.2 - Comptes et authentification
[▪︎] Identifiant et mot de passe robuste  
[▪︎] Double authentification (TOTP) obligatoire pour chef de centre, RH, administrateur, référent aptitude  
[▪︎] Activation de compte par invitation à usage unique  
[▪︎] Désactivation automatique du compte en fin d'engagement ou d'emploi  
[▪︎] Sessions : expiration paramétrable, déconnexion à distance, liste des appareils connectés  
[▪︎] Limitation de débit et verrouillage progressif en cas de tentatives répétées  
[-] Connexion unique avec l'annuaire du SDIS (OIDC, SAML, LDAP/AD)  

### 1.3 - Droits et traçabilité
[▪︎] Contrôle rôle + périmètre côté serveur sur chaque requête  
[▪︎] Journal d'audit en ajout seul : consultations sensibles, créations, modifications, suppressions, exports (auteur, horodatage, avant/après)  

### 1.4 - Dates et fuseaux horaires
[▪︎] Horodatages stockés en UTC, affichés dans le fuseau de l'instance (America/Cayenne pour le pilote)  
[▪︎] Durée juste des gardes qui traversent un changement d'heure (23 h ou 25 h en métropole) — *sans objet à Cayenne, voir la note d'alignement*  

---

## 2 - PERSONNEL ET RH

### 2.1 - Fiche agent et carrière
[▪︎] Identité, matricule, statut (SPP, SPV, PATS, JSP, service civique), grade, affectations  
[▪︎] Coordonnées, contact d'urgence, photo facultative  
[▪︎] Date d'engagement ou de recrutement, renouvellements d'engagement SPV avec échéance  
[▪︎] Historique des grades et des affectations  

### 2.2 - Aptitude, permis et habilitations
[▪︎] Décision d'aptitude uniquement : apte, apte avec restrictions, inapte temporaire, inapte définitif  
[▪︎] Restrictions exprimées en fonctions interdites (jamais en diagnostic), date de validité, prochaine visite  
[▪︎] Saisie de l'aptitude réservée au référent aptitude, champ chiffré, accès journalisé  
[▪︎] Permis et habilitations avec dates de validité  

### 2.3 - Absences et documents
[▪︎] Absences à motif générique (personnel, professionnel, formation, arrêt) sans détail médical  
[▪︎] Répercussion automatique des absences sur le planning et les prévisions  
[▪︎] Documents chiffrés (arrêtés, contrats, attestations, conventions employeur) avec type, date, échéance  

### 2.4 - Échéances
[▪︎] Tableau des échéances : aptitudes, permis, engagements, visites, recyclages  
[▪︎] Notifications à l'agent et au gestionnaire à 90, 60 et 30 jours  

### 2.5 - Annuaire et données de l'agent
[▪︎] Annuaire du centre filtrable par compétence, statut et présence du jour  
[▪︎] Coordonnées personnelles masquées hors rôles autorisés  
[▪︎] Espace « mes données » : consultation et demande de rectification  

### 2.6 - Compléments
[-] Dotation en équipements de protection individuelle (tailles, remises, retours)  
[-] Employeur du SPV et convention de disponibilité, utilisée comme contrainte de planning  
[-] Ancienneté et éligibilité indicative aux distinctions et à la fidélisation *(option)*  

---

## 3 - COMPÉTENCES ET FORMATION

### 3.1 - Référentiel de compétences
[▪︎] Référentiel d'emplois et compétences paramétrable par SDIS, livré pré-rempli (équipier, chef d'équipe, chef d'agrès par domaine ; conducteurs par type d'engin ; spécialités)  
[▪︎] État calculé de chaque compétence : valide, à maintenir, expirée, suspendue  
[▪︎] Date d'obtention et mode (formation initiale, équivalence, validation des acquis)  
[▪︎] Règles de maintien : volume FMPA par période, recyclage, dépendances entre compétences  

### 3.2 - Moteur d'éligibilité
[▪︎] Réponse unique à « cet agent peut-il tenir ce poste à cette date ? » : compétence valide sur tout le créneau + aptitude + permis + absence d'indisponibilité  
[▪︎] Motifs de refus lisibles (ex. « conducteur VSAV expirée le 12/03 »)  
[▪︎] Utilisé par le planning, les confirmations, les prévisions et le registre  

### 3.3 - Sessions de formation
[▪︎] Catalogue et sessions : dates, lieu, formateurs, places, prérequis, compétences visées  
[▪︎] Inscriptions, liste d'attente, convocations  
[▪︎] Émargement numérique et résultat (validé, non validé, absent)  
[▪︎] Session → indisponibilité au planning et décompte d'activité automatiques  

### 3.4 - Maintien des acquis
[▪︎] Saisie des heures FMPA et manœuvres, imputées aux compétences concernées  
[▪︎] Échéancier individuel et collectif  
[▪︎] Taux de conformité du centre par compétence  

### 3.5 - Compléments
[-] Justificatifs (attestations, diplômes) joints aux compétences  
[-] Import d'un historique de formation (gabarit CSV/XLSX)  

---

## 4 - PROGRAMMATION DES GARDES

### 4.1 - Paramétrage
[▪︎] Modèles de créneaux par CIS : 24 h, 12 h jour/nuit, demi-journées, créneaux libres ; heure de relève  
[▪︎] Régimes : garde postée, astreinte, disponibilité ponctuelle  
[▪︎] Cycles SPP paramétrables (24/48, 12/36…) et génération sur période  
[▪︎] Postes d'armement par engin et par créneau (chef d'agrès, conducteur, équipiers)  

### 4.2 - Disponibilités prévisionnelles des SPV
[▪︎] Saisie mobile pour le mois suivant : calendrier, sélection multiple, récurrence, copie de semaine  
[▪︎] Date limite de saisie paramétrable (ex. le 15 du mois précédent) et relances  
[▪︎] Distinction nette avec la disponibilité instantanée, qui reste dans mySTART+  
[-] Import des disponibilités prévisionnelles depuis mySTART+ si un export existe (au lieu de la saisie)  

### 4.3 - Construction du planning
[▪︎] Proposition automatique d'affectations : éligibilité, disponibilités, absences, repos, plafonds horaires, équité (nuits, week-ends, fériés)  
[▪︎] Chaque proposition reste modifiable par le chef de centre  
[▪︎] Liste des postes non pourvus et des alertes  
[▪︎] Génération déterministe : mêmes données, même proposition  

### 4.4 - Contrôles
[▪︎] Blocage : agent non éligible, inapte, absent ou déjà affecté sur un créneau qui chevauche  
[▪︎] Alerte avec justification obligatoire : repos insuffisant, plafond dépassé, déséquilibre d'équité  
[▪︎] Interdiction des doubles affectations garantie par la base de données  

### 4.5 - Cycle de vie et échanges
[▪︎] Brouillon → publié → verrouillé  
[▪︎] Toute modification après publication notifiée aux agents concernés et journalisée  
[▪︎] Échanges et remplacements : demande, accord du remplaçant, contrôle d'éligibilité, validation  
[-] Bourse aux gardes : créneaux non pourvus proposés aux agents éligibles  

### 4.6 - Consultation, exports et mode dégradé
[▪︎] Calendrier mensuel du centre, feuille de garde du jour par engin et poste, planning individuel  
[▪︎] Export PDF imprimable  
[▪︎] Flux agenda personnel (ICS) par URL secrète révocable  
[▪︎] Feuille de garde du jour consultable et imprimable hors ligne  
[-] Export de la feuille de garde vers START si Systel l'accepte, sinon fiche de saisie dans l'ordre des écrans START  

### 4.7 - Compteurs
[▪︎] Par agent : heures de garde postée, d'astreinte, nuits, week-ends, fériés, sur période glissante  
[▪︎] Suivi des temps d'activité des SPV avec seuils paramétrables  

---

## 5 - CONFIRMATION DE PRÉSENCE AVANT LA GARDE

### 5.1 - Demandes et relances
[▪︎] Demande automatique à J-X (X paramétrable par CIS et par régime, ex. J-3)  
[▪︎] Relance à J-1, puis à H-Y sans réponse (ex. H-6)  
[▪︎] Canaux : notification push, SMS, e-mail selon les préférences de l'agent  
[▪︎] Repli automatique sur SMS si la notification push n'est pas lue  

### 5.2 - Réponse en un geste
[▪︎] « Je confirme » / « Je ne pourrai pas » (+ motif court facultatif)  
[▪︎] Lien signé dans le SMS ou l'e-mail : usage unique, expire au début de la garde, n'expose aucune donnée, n'autorise que cette action  

### 5.3 - Refus et absence de réponse
[▪︎] Refus → poste libéré, chef de garde et chef de centre notifiés  
[▪︎] Liste immédiate des remplaçants éligibles et disponibles, classés  
[▪︎] Sans réponse à H-Y → statut « non confirmé » en alerte, chef de garde notifié  

### 5.4 - Suivi
[▪︎] Tableau des gardes à venir : confirmés, en attente, refusés, mis à jour à chaque réponse  
[-] Statistiques de fiabilité visibles du seul chef de centre, sans sanction automatique  
[-] Pointage de l'arrivée par QR code affiché au centre  

---

## 6 - PRÉVISIONS D'EFFECTIFS (POJ PRÉVISIONNEL)

*Prévoir les manques des prochains jours. Le potentiel instantané reste suivi dans START.*

### 6.1 - Seuils
[▪︎] POJ par CIS, tranche horaire et saison (ex. saison sèche) : effectif minimal et engins devant être armables  

### 6.2 - Calcul
[▪︎] Potentiel prévisionnel de J+1 à J+30 (horizon paramétrable)  
[▪︎] Prise en compte des gardes, astreintes, disponibilités, absences, formations et éligibilités, y compris les expirations à venir  
[▪︎] Par créneau : effectif prévu vs POJ, engins armables vs requis, postes critiques manquants (ex. « aucun conducteur poids lourd samedi nuit »)  

### 6.3 - Visualisation et alertes
[▪︎] Carte de chaleur semaine × heure des écarts au POJ (couleur + libellé + icône)  
[▪︎] Alerte au chef de centre quand un créneau passe sous le POJ (délai d'anticipation paramétrable)  

### 6.4 - Aide à la décision
[-] Simulation « et si » : retirer un agent ou un engin sans modifier le planning  
[-] Vue consolidée par groupement et pour le SDIS  
[-] Prévision d'activité descriptive (moyenne d'interventions par jour × heure) *(option)*  

---

## 7 - REGISTRE DES INTERVENTIONS ET MAIN COURANTE

*Une intervention entre dans Kazern Pilot une fois terminée. Aucun appel, aucune alerte, aucun suivi en direct.*

### 7.1 - Enregistrement a posteriori
[▪︎] Saisie rapide (< 30 s) : numéro d'intervention Systel, nature, commune/adresse, date  
[▪︎] Engins et personnel pré-remplis depuis la feuille de garde du créneau, modifiables  
[▪︎] Horaires (alerte, départ, arrivée, fin, retour) repris du compte rendu Systel ; durées calculées  
[▪︎] Aucun statut « en cours », aucune vue de suivi en direct  
[-] Renforts, colonnes et détachements enregistrés a posteriori  

### 7.2 - Import depuis Systel
[-] Import par lot des interventions terminées depuis l'export Systel (quotidien ou à la demande)  
[-] Rapprochement par numéro Systel, sans doublon ; bilan créées / mises à jour / rejetées  

### 7.3 - Disponibilité technique des engins
[▪︎] En service, en maintenance, indisponible technique (motif, retour prévu), réformé  
[▪︎] Rappel de déclarer l'indisponibilité dans Systel selon la procédure du SDIS  

### 7.4 - Main courante et passation
[▪︎] Main courante numérique : événements horodatés (passation, visite, incident au centre, livraison, consigne)  
[▪︎] Passation de garde structurée : points à transmettre, engins en maintenance, matériel manquant  

### 7.5 - Écran de remise (mode kiosque)
[▪︎] Garde du jour par engin, engins en maintenance, vérifications faites ou à faire, consignes, confirmations des prochaines gardes  
[▪︎] Lecture seule, rafraîchissement périodique, typographie XXL  
[▪︎] Aucune information d'intervention en cours  

---

## 8 - RAPPORTS D'INTERVENTION

### 8.1 - Rédaction
[▪︎] Formulaire par nature (secours à personne, incendie, accident de la route, divers), pré-rempli depuis le registre  
[▪︎] Situation à l'arrivée, actions menées, moyens et matériels, partenaires présents, observations  
[-] Photos compressées, métadonnées supprimées sauf horodatage, accès restreint  
[-] Rédaction hors ligne, synchronisée à la reconnexion  

### 8.2 - Victimes
[▪︎] Données minimales uniquement : nombre, tranche d'âge, sexe, gravité générique, devenir  
[▪︎] Aucun bilan médical  

### 8.3 - Matériel
[▪︎] Matériel consommé → décrément du stock  
[▪︎] Matériel endommagé → ticket de maintenance  

### 8.4 - Validation
[▪︎] Circuit : rédaction (chef d'agrès) → validation (chef de garde ou de centre) → verrouillage  
[▪︎] Correction après verrouillage = nouvelle version annotée  
[▪︎] Relance des rapports en retard (délai paramétrable)  

### 8.5 - Exploitation
[▪︎] Export PDF au gabarit du SDIS  
[▪︎] Rapport validé → activité des agents et statistiques alimentées automatiquement  

---

## 9 - PARC ENGINS ET INVENTAIRE

### 9.1 - Engins
[▪︎] Type, numéro de parc, immatriculation, CIS, kilométrage / heures moteur  
[▪︎] Échéances réglementaires (contrôle technique, révision, contrôles des équipements embarqués)  
[▪︎] Disponibilité technique et historique  
[▪︎] Indisponibilité technique → impact sur les prévisions et l'écran de remise, rappel Systel  

### 9.2 - Dotations et matériel sérialisé
[▪︎] Dotation théorique par type d'engin (articles, quantités, emplacements), surchargeable par engin  
[▪︎] Matériel sérialisé (ARI, bouteilles, défibrillateurs, radios…) : numéro, affectation, échéances de contrôle, historique  

### 9.3 - Stocks et péremptions
[▪︎] Consommables par emplacement, seuil de réapprovisionnement  
[▪︎] Dates de péremption, alertes à 60, 30 et 7 jours  
[▪︎] Mouvements tracés : entrée, sortie, transfert, consommation, perte, réforme  
[-] Inventaire périodique guidé sur mobile avec calcul des écarts  

### 9.4 - Anomalies et maintenance
[▪︎] Anomalies et tickets : origine, priorité, statut, destinataire (atelier), notification, clôture commentée  
[▪︎] Cycle : ouverte → transmise → en cours → résolue → clôturée (ou réouverte)  

### 9.5 - Compléments
[-] Étiquettes QR (engins, coffres, matériel sérialisé)  
[-] Prêts de matériel entre CIS *(option)*  

---

## 10 - FICHES DE VÉRIFICATION

### 10.1 - Conception des formulaires
[▪︎] Concepteur sans code : sections, OK / NOK / NA, quantité attendue vs constatée (liée à la dotation), valeur avec seuils, texte, photo, signature  
[▪︎] Éléments marqués « critiques »  
[▪︎] Versionnage : modifier un gabarit n'altère jamais les fiches déjà remplies  
[-] Concepteur réutilisable pour d'autres contrôles (locaux, EPI, états des lieux)  

### 10.2 - Planification
[▪︎] Périodicités : prise de garde, quotidienne, hebdomadaire, mensuelle, après intervention, ponctuelle  
[▪︎] Assignation automatique au chef d'agrès (ou au poste défini) de la garde en cours  

### 10.3 - Saisie terrain
[▪︎] Une section par écran, gros boutons, « tout conforme » par section avec confirmation  
[▪︎] Accès direct par QR code  
[▪︎] Saisie complète hors ligne, synchronisation à la reconnexion, conflits conservés pour arbitrage  
[▪︎] Auteur, horodatage, durée, géolocalisation facultative ; fiche signée non modifiable  

### 10.4 - Suites des non-conformités
[▪︎] Chaque NOK crée une anomalie  
[▪︎] Élément critique NOK → proposition d'indisponibilité technique + alerte au chef de garde (qui la répercute dans Systel)  

### 10.5 - Suivi
[▪︎] Vérifications attendues / réalisées / en retard par engin et par période  
[▪︎] Relances automatiques  

---

## 11 - CONSIGNES ET COMMUNICATION INTERNE

### 11.1 - Notes et consignes
[▪︎] Notes de service ciblées (CIS, équipe, rôle, compétence) avec date d'effet et d'expiration  
[▪︎] Accusé de lecture exigible, suivi des non-lus, relances  
[▪︎] Consignes de garde sur l'écran de remise et dans la passation  

### 11.2 - Vie du centre
[-] Agenda du centre (manœuvres, cérémonies, réunions, sport) avec inscription et présence  
[-] Bibliothèque documentaire versionnée  

---

## 12 - ACTIVITÉ ET INDEMNISATION SPV (PRÉPARATION)

### 12.1 - Décompte
[▪︎] Compteur par agent et par nature : intervention, garde postée, astreinte, formation, FMPA, manœuvre, autres missions  
[▪︎] Alimentation automatique depuis le planning, la formation et les rapports  
[▪︎] Règles de décompte (taux, pourcentages, arrondis) paramétrées par SDIS avec date d'effet  

### 12.2 - Validation et export
[▪︎] État mensuel par agent : contrôle, correction justifiée, validation, verrouillage  
[▪︎] Export au format du service RH/paie (CSV ou XLSX paramétrable)  
[-] Relevé individuel consultable par l'agent  

---

## 13 - RAPPORTS ET TABLEAUX DE BORD

### 13.1 - Tableau de bord du chef de centre
[▪︎] Interventions enregistrées, rapports à rédiger, POJ à venir, confirmations en attente, vérifications en retard, anomalies ouvertes, échéances RH et formation  

### 13.2 - Rapport d'activité
[▪︎] Mensuel et annuel, généré automatiquement  
[▪︎] Interventions par nature, commune, tranche horaire, jour ; délais ; sollicitation par engin  
[▪︎] Heures par statut ; couverture POJ ; formation ; vérifications ; disponibilité technique des engins  
[▪︎] Filtres : période, CIS, nature, engin, statut ; comparaison N-1  
[▪︎] Exports PDF (charte Kazern Pilot), XLSX, CSV  

### 13.3 - Consolidation
[-] Correspondance avec les catégories des statistiques nationales  
[-] Vues consolidées et comparatives groupement / SDIS  
[-] Rapports enregistrés et envoi planifié par e-mail *(option)*  

---

## 14 - NOTIFICATIONS

### 14.1 - Canaux
[▪︎] Moteur unique : push web, SMS, e-mail, in-app ; modèles de messages éditables  
[▪︎] Préférences par agent et plages de silence (sauf notifications critiques)  
[▪︎] Journal d'envoi et de lecture ; repli automatique sur SMS  

### 14.2 - Maîtrise des coûts
[▪︎] Plafond SMS par CIS : suspension des SMS non critiques et alerte au chef de centre  

---

## 15 - ADMINISTRATION MULTI-CENTRES

### 15.1 - Référentiels et paramètres
[▪︎] Référentiels SDIS : types d'engins, postes d'armement, compétences, natures d'intervention, motifs d'absence, natures d'activité  
[▪︎] Paramètres CIS : créneaux, POJ, délais de confirmation, gabarits, engins, dotations  
[▪︎] Historisation de chaque paramètre avec date d'effet (les calculs passés restent justes)  

### 15.2 - Déploiement d'un nouveau centre
[▪︎] Personnalisation de l'instance : nom, logo, en-têtes de documents (palette bornée par la charte)  
[▪︎] Assistant de création d'un CIS par duplication d'un CIS modèle, sans développement  

---

## 16 - IMPORT, EXPORT ET INTEROPÉRABILITÉ

### 16.1 - Reprise de l'existant
[▪︎] Import agents, compétences, engins, historique de gardes (AGATT, Excel) via gabarits CSV/XLSX  
[▪︎] Rapport d'anomalies avant validation ; import rejouable sans doublon  

### 16.2 - Réversibilité
[▪︎] Export intégral des données de l'instance (CSV/JSON + documents PDF), garanti contractuellement  

### 16.3 - Connecteurs
[▪︎] Échanges avec Systel isolés derrière des adaptateurs remplaçables (interventions terminées, disponibilités prévisionnelles, feuille de garde) — prêts pour NexSIS 18-112 le jour venu  
[-] API REST documentée, authentifiée par jeton, limitée à un périmètre, journalisée  
[-] Synchronisation de l'annuaire LDAP/AD *(option)*  

---

## 17 - SÉCURITÉ

### 17.1 - Référentiel et contrôles
[▪︎] OWASP ASVS niveau 2  
[▪︎] Revue de sécurité avant chaque mise en production majeure ; test d'intrusion externe avant bascule  

### 17.2 - Protection technique
[▪︎] TLS 1.2+, HSTS, CSP stricte, cookies Secure / HttpOnly / SameSite, protection CSRF  
[▪︎] Chiffrement au repos + chiffrement par champ (aptitude, coordonnées, documents)  
[▪︎] Isolation des CIS : filtrage applicatif + Row-Level Security PostgreSQL + tests automatisés d'étanchéité  
[▪︎] Secrets hors du dépôt, rotation, moindre privilège des comptes techniques  
[▪︎] Dépendances minimales, versions figées, veille de vulnérabilités en intégration continue  

---

## 18 - PERFORMANCE, DISPONIBILITÉ ET EXPLOITATION

### 18.1 - Disponibilité et sauvegardes
[▪︎] Disponibilité visée 99,5 % / mois hors maintenance annoncée (jamais pendant les relèves)  
[▪︎] Sauvegardes chiffrées quotidiennes + journaux de transactions : perte max 1 h, reprise max 4 h  
[▪︎] Copie hors site, test de restauration trimestriel  

### 18.2 - Performance
[▪︎] Temps de réponse serveur < 300 ms (p95) ; écran de remise < 1 s  
[▪︎] Pages mobiles < 200 Ko hors cache (réseau faible en Guyane)  
[▪︎] Par instance : 50 CIS, 3 000 agents, 100 000 interventions/an sans changer d'architecture  

### 18.3 - Exploitation
[▪︎] Environnements développement / recette (données anonymisées) / production  
[▪︎] Supervision (disponibilité, erreurs, files de tâches, SMS), alerte TUS en < 5 min  
[▪︎] Journaux centralisés sans donnée personnelle en clair  
[▪︎] Migrations réversibles, déploiement sans interruption hors relèves  

---

## 19 - ERGONOMIE ET CHARTE GRAPHIQUE

### 19.1 - Accessibilité et compatibilité
[▪︎] RGAA 4.1 niveau AA visé, déclaration d'accessibilité publiée  
[▪︎] Contrastes AA partout, AAA pour les états ; jamais d'information portée par la seule couleur  
[▪︎] Cibles tactiles ≥ 48 × 48 px ; mode sombre natif  
[▪︎] Chrome, Edge, Firefox, Safari (2 dernières versions) ; Android 10+, iOS 16.4+  
[▪︎] Application installable (PWA), sans passer par les stores  

### 19.2 - Principes d'interface
[▪︎] Mobile d'abord pour l'agent, desktop dense pour le chef de centre  
[▪︎] Trois gestes maximum pour les actions récurrentes  
[▪︎] Bandeau hors ligne explicite + nombre de saisies en attente  
[▪︎] États vides qui disent quoi faire ; erreurs qui disent quoi corriger  
[▪︎] Transitions ≤ 150 ms, aucune animation décorative, respect de la réduction des animations  

### 19.3 - Charte : intentions
- Sobre, dense, lisible dans l'urgence. Le rouge est une **marque**, jamais un signal d'alerte.
- Aucun logo officiel sans autorisation du SDIS ; logo d'instance fourni par le client.

### 19.4 - Charte : couleurs

| Jeton | Valeur | Usage |
|-------|--------|-------|
| Rouge feu `brand-600` | `#B3121F` | Navigation, action principale (une par écran au plus) |
| Rouge profond `brand-700` | `#8E0E18` | Survol, texte rouge sur fond clair |
| Nuit `night-900` | `#0F1623` | Fond du mode sombre, en-têtes |
| Marine `navy-800` | `#1C2A44` | Surfaces secondaires, navigation latérale |
| Jaune haute visibilité `hiviz-400` | `#FFC400` | Focus clavier, « à faire » ; jamais en texte sur blanc |
| Gris acier `steel-50 → 900` | Gris bleutés | Fonds, bordures, textes |

**États** (toujours couleur + icône + libellé)

| État | Couleur | Icône |
|------|---------|-------|
| Conforme / en service / confirmé | `#15803D` | coche |
| En maintenance / en cours de traitement | `#B45309` | clé |
| À surveiller / en attente | `#A16207` | horloge |
| Non conforme / indisponible / sous POJ / refusé | `#C81E1E` | triangle |
| Inactif / réformé | `#6B7280` | barré |

### 19.5 - Charte : typographie et iconographie
[▪︎] Barlow Condensed pour titres, grandes valeurs et kiosque ; Inter pour le texte (chiffres tabulaires pour horaires et compteurs)  
[▪︎] Polices et icônes auto-hébergées (aucun appel à un service tiers)  
[▪︎] Pictogrammes d'engins dessinés par TUS (VSAV, FPT, CCF, VTU, VL, EPA…)  
[▪︎] Test automatisé des contrastes de tous les couples de couleurs, en clair et en sombre  

### 19.6 - Écrans à maquetter en priorité
[▪︎] Feuille de garde du jour (desktop + kiosque)  
[▪︎] Planning mensuel avec alertes POJ  
[▪︎] Disponibilités prévisionnelles (mobile)  
[▪︎] Confirmation de garde (notification → écran unique)  
[▪︎] Vérification d'engin (mobile, hors ligne)  
[▪︎] Rapport d'intervention  
[▪︎] Tableau de bord du chef de centre  

---

## 20 - DONNÉES PERSONNELLES ET RGPD

### 20.1 - Rôles et obligations
[▪︎] Responsable de traitement : le SDIS (pas le CIS) ; validation DSI et DPO avant mise en service  
[▪︎] TUS sous-traitant (contrat article 28 RGPD) ; sous-traitants ultérieurs listés et localisés  
[▪︎] Analyse d'impact avant mise en production ; inscription au registre du SDIS  
[▪︎] Hébergement France/UE, prestataire ISO 27001 au minimum ; SecNumCloud si le SDIS l'exige  
[▪︎] Éléments du registre et de l'analyse d'impact produits par la plateforme (données, finalités, durées, destinataires)  

### 20.2 - Données de santé
[▪︎] Aucune donnée médicale : seule la décision d'aptitude (2.2) et des données minimales sur les victimes (8.2)  
[-] Hébergement certifié données de santé, si le SDIS veut un jour y intégrer des données médicales *(option, chiffrage séparé)*  

### 20.3 - Conservation et accès
[▪︎] Durées de conservation appliquées automatiquement (suppression ou archivage)  
[▪︎] Support TUS sans accès nominatif par défaut ; accès exceptionnel demandé par écrit, limité dans le temps, journalisé  

| Donnée | Durée active (à valider DPO / archives) | Ensuite |
|--------|------------------------------------------|---------|
| Fiche agent | Durée de l'engagement / emploi | Archivage |
| Disponibilités prévisionnelles | 3 ans | Suppression |
| Plannings et feuilles de garde | 5 ans | Archivage |
| Interventions et rapports | Règles d'archivage public | Archivage |
| Fiches de vérification | 5 ans | Suppression ou archivage |
| Journaux d'audit et de notifications | 1 an | Suppression |

---

## 21 - ARCHITECTURE TECHNIQUE

### 21.1 - Pile
[▪︎] Python 3.12+, Django 5.2 LTS  
[▪︎] PostgreSQL 16+ (contraintes d'exclusion, Row-Level Security, restauration à la minute)  
[▪︎] Gabarits Django + HTMX + Tailwind CSS + JavaScript natif minimal (aucun framework JS)  
[▪︎] PWA : service worker écrit en interne, IndexedDB, file de synchronisation  
[▪︎] File de tâches + planificateur (Celery + Redis par défaut, à confirmer au cadrage)  
[▪︎] WeasyPrint (PDF), openpyxl (XLSX)  
[▪︎] Web Push (VAPID), fournisseur SMS français couvrant l'outre-mer, SMTP transactionnel  
[▪︎] Conteneurs Docker, Coolify, hébergement France (OVHcloud) ou infrastructure du SDIS  

### 21.2 - Règles de code (philosophie TUS)
[▪︎] Toute dépendance justifiée, maintenue, sous licence compatible, remplaçable ; aucun plugin « boîte noire » pour le métier  
[▪︎] Logique métier dans `services.py`, lectures filtrées par périmètre dans `selectors.py`, vues fines  
[▪︎] Aucune constante métier dans le code : modèle `Parametre` avec date d'effet  
[▪︎] Connecteurs externes = adaptateurs derrière une interface  
[▪︎] Chaque fonctionnalité livrée avec ses tests  

### 21.3 - Déploiement multi-centres
[▪︎] Une instance (base + application) par SDIS : responsables de traitement distincts, isolation physique  
[▪︎] Plusieurs CIS par instance : schéma partagé, clé de périmètre sur chaque table, RLS  
[▪︎] Code unique pour toutes les instances ; différences portées par le paramétrage ; mises à jour instance par instance  

### 21.4 - Découpage applicatif

| Application | Modules |
|-------------|---------|
| `organisation` | 1, 15 |
| `audit` | 1.3 |
| `personnel` | 2, 20 |
| `competences` | 3 |
| `planning` | 4, 5 |
| `potentiel` | 6 |
| `registre` | 7, 8 |
| `materiel` | 9 |
| `verifications` | 10 |
| `communication` | 11 |
| `activite` | 12 |
| `rapports` | 13 |
| `notifications` | 14 |
| `echanges` | 16 |

### 21.5 - Interfaces clés
[▪︎] Moteur d'éligibilité : `evaluer(agent, poste, debut, fin) → Verdict(eligible, motifs)` et `evaluer_lot(...)` ; fonction pure, données préchargées  
[▪︎] Génération de planning : postes les plus contraints d'abord, score d'équité, amélioration locale par échanges ; aucune écriture avant validation  
[▪︎] Adaptateurs Systel : `SourceInterventions.lire_terminees()`, `SourceDisponibilites.lire_previsionnelles()`, `CibleFeuilleGarde.exporter()`  
[▪︎] Liens de confirmation : jeton HMAC (affectation, action, nonce), expiration au début de la garde, nonce consommé en base  
[▪︎] Synchronisation hors ligne : UUID client par saisie, application idempotente, conflits conservés « à arbitrer »  

### 21.6 - Propriétés garanties (testées sur données générées)
[▪︎] Aucune affectation inéligible dans un planning publié (sauf dérogation justifiée sur règle non bloquante)  
[▪︎] Jamais deux affectations qui se chevauchent pour un même agent, y compris en écriture concurrente  
[▪︎] Génération de planning déterministe  
[▪︎] Durée des gardes juste lors des changements d'heure  
[▪︎] Lien de confirmation inutilisable deux fois, après expiration ou s'il est altéré  
[▪︎] Aucune lecture ni écriture hors périmètre  
[▪︎] Stock = somme des mouvements ; aucun stock négatif sans anomalie  
[▪︎] Fiche signée et rapport verrouillé jamais altérés  
[▪︎] Import et synchronisation rejouables sans doublon  
[▪︎] Tout calcul passé utilise les paramètres en vigueur à sa date  

### 21.7 - Diagramme de contexte

```mermaid
flowchart LR
    subgraph Systel["Systel — temps réel (inchangé)"]
        START["START<br/>alerte, engagement,<br/>suivi en direct"]
        MYSTART["mySTART+<br/>disponibilité instantanée"]
    end

    AGENTS(["Agents SPP / SPV / PATS<br/>mobile PWA"])
    CADRES(["Chefs de garde / de centre,<br/>référents, RH"])
    KIOSQUE(["Écran de remise<br/>mode kiosque"])

    KP["Kazern Pilot<br/>avant et après l'intervention"]

    PAIE["Logiciel RH / paie du SDIS"]
    IDP["Annuaire / SSO du SDIS"]
    NOTIF["Fournisseurs push, SMS, e-mail"]

    AGENTS <--> KP
    CADRES <--> KP
    KP --> KIOSQUE
    START -. "export interventions terminées (lot)" .-> KP
    MYSTART -. "export disponibilités prévisionnelles (si disponible)" .-> KP
    KP -. "export feuille de garde (si START l'accepte)" .-> START
    KP -- "export éléments variables" --> PAIE
    IDP -. "authentification (option)" .-> KP
    KP --> NOTIF
```

### 21.8 - Architecture technique

```mermaid
flowchart TB
    subgraph Client["Navigateur / PWA"]
        UI["Gabarits Django + HTMX + Tailwind"]
        SW["Service worker<br/>cache garde du jour, file de synchro"]
        IDB[("IndexedDB<br/>fiches et rapports hors ligne")]
    end

    subgraph Serveur["Instance SDIS (conteneurs)"]
        WEB["Django (Gunicorn)"]
        WORKER["Worker de tâches<br/>relances, alertes POJ, imports, PDF"]
        BEAT["Planificateur"]
        REDIS[("Redis<br/>file de tâches")]
        PG[("PostgreSQL 16<br/>RLS, contraintes d'exclusion, PITR")]
        FILES[("Stockage objet chiffré<br/>documents, photos")]
    end

    UI <--> WEB
    SW <--> WEB
    SW <--> IDB
    WEB <--> PG
    WEB --> REDIS
    BEAT --> REDIS
    REDIS --> WORKER
    WORKER <--> PG
    WEB <--> FILES
    WORKER <--> FILES
```

### 21.9 - Modèle de données

```mermaid
erDiagram
    SDIS ||--o{ GROUPEMENT : contient
    GROUPEMENT ||--o{ CIS : contient
    CIS ||--o{ ENGIN : possede
    ENGIN ||--o{ POSTE_ARMEMENT : definit
    CIS ||--o{ AFFECTATION_CIS : rattache
    AGENT ||--o{ AFFECTATION_CIS : a
    AGENT ||--o{ COMPETENCE_AGENT : detient
    COMPETENCE ||--o{ COMPETENCE_AGENT : qualifie
    POSTE_ARMEMENT }o--o{ COMPETENCE : exige
    AGENT ||--o{ APTITUDE : a
    AGENT ||--o{ PERMIS : detient
    AGENT ||--o{ ABSENCE : declare
    AGENT ||--o{ DISPONIBILITE : declare
    CIS ||--o{ CRENEAU : planifie
    CRENEAU ||--o{ AFFECTATION_GARDE : comporte
    POSTE_ARMEMENT ||--o{ AFFECTATION_GARDE : pourvu_par
    AGENT ||--o{ AFFECTATION_GARDE : tient
    AFFECTATION_GARDE ||--o{ CONFIRMATION : suit
    CIS ||--o{ SEUIL_POJ : fixe
    CIS ||--o{ INTERVENTION : enregistre
    INTERVENTION ||--o{ ENGIN_ENGAGE : mobilise
    ENGIN_ENGAGE ||--o{ PERSONNEL_ENGAGE : compte
    INTERVENTION ||--o| RAPPORT : documente
    RAPPORT ||--o{ VICTIME_MIN : mentionne
    RAPPORT ||--o{ CONSOMMATION : declare
    ENGIN ||--o{ DOTATION : prevoit
    ARTICLE ||--o{ DOTATION : compose
    ARTICLE ||--o{ STOCK : stocke
    STOCK ||--o{ MOUVEMENT : trace
    GABARIT_VERIF ||--o{ VERSION_GABARIT : versionne
    VERSION_GABARIT ||--o{ FICHE_VERIF : instancie
    ENGIN ||--o{ FICHE_VERIF : verifie
    FICHE_VERIF ||--o{ ANOMALIE : genere
    ENGIN ||--o{ ANOMALIE : concerne
    AGENT ||--o{ ETAT_ACTIVITE : produit

    AFFECTATION_GARDE {
        bigint id PK
        bigint creneau_id FK
        bigint poste_id FK
        bigint agent_id FK
        tstzrange periode "EXCLUDE agent_id avec chevauchement"
        string regime "garde_postee|astreinte|dispo"
        string justification_derogation
    }
    APTITUDE {
        bigint id PK
        bigint agent_id FK
        string statut "apte|apte_restrictions|inapte_temp|inapte_def"
        jsonb fonctions_interdites
        date valide_jusqu_au
        date prochaine_visite
    }
    INTERVENTION {
        bigint id PK
        bigint cis_id FK
        string numero_systel UK "clé de rapprochement"
        string nature
        timestamptz alerte
        timestamptz retour
        string source "import|saisie"
    }
```

### 21.10 - Cycles de vie

**Planning**

```mermaid
stateDiagram-v2
    state "Brouillon" as brouillon
    state "Publié" as publie
    state "Verrouillé" as verrouille
    [*] --> brouillon
    brouillon --> publie : publication par le chef de centre
    publie --> publie : modification notifiée et journalisée
    publie --> verrouille : fin du créneau
    verrouille --> [*]
```

**Confirmation de présence**

```mermaid
stateDiagram-v2
    state "En attente" as attente
    state "Confirmée" as confirmee
    state "Refusée" as refusee
    state "Non confirmée (alerte)" as non_confirmee
    state "Remplacée" as remplacee
    [*] --> attente : J-X
    attente --> confirmee : réponse oui
    attente --> refusee : réponse non
    attente --> non_confirmee : H-Y sans réponse
    non_confirmee --> confirmee : réponse tardive oui
    non_confirmee --> remplacee : remplaçant validé
    refusee --> remplacee : remplaçant validé
    confirmee --> [*]
    remplacee --> [*]
```

**Rapport d'intervention**

```mermaid
stateDiagram-v2
    state "À rédiger" as a_rediger
    state "En rédaction" as redaction
    state "À valider" as a_valider
    state "Verrouillé" as verrouille
    state "Version corrigée" as corrigee
    [*] --> a_rediger : intervention enregistrée
    a_rediger --> redaction
    redaction --> a_valider : soumis par le chef d'agrès
    a_valider --> redaction : renvoyé avec commentaire
    a_valider --> verrouille : validé
    verrouille --> corrigee : correction annotée
    corrigee --> verrouille : validée
```

**Anomalie matériel**

```mermaid
stateDiagram-v2
    state "Ouverte" as ouverte
    state "Transmise" as transmise
    state "En cours" as en_cours
    state "Résolue" as resolue
    state "Clôturée" as cloturee
    [*] --> ouverte : NOK en vérification, rapport ou saisie
    ouverte --> transmise : envoyée à l'atelier
    transmise --> en_cours
    en_cours --> resolue
    resolue --> cloturee : contrôle par le référent
    resolue --> ouverte : contrôle négatif
```

### 21.11 - Séquences

**Confirmation J-X et remplacement**

```mermaid
sequenceDiagram
    autonumber
    participant P as Planificateur
    participant KP as Kazern Pilot
    participant A as Agent
    participant CG as Chef de garde
    participant R as Remplaçant
    P->>KP: tâche quotidienne (gardes à J-X)
    KP->>A: push / SMS / e-mail + lien signé
    alt Agent confirme
        A->>KP: « Je confirme »
        KP-->>A: accusé
    else Agent décline
        A->>KP: « Je ne pourrai pas » (+ motif)
        KP->>KP: libère le poste, calcule les remplaçants éligibles
        KP->>CG: alerte + liste classée
        CG->>KP: sollicite un remplaçant
        KP->>R: proposition
        R->>KP: accepte
        KP->>KP: contrôle d'éligibilité, mise à jour du planning
        KP->>CG: remplacement effectif
    else Pas de réponse à H-Y
        KP->>CG: alerte « non confirmé »
    end
```

**Import des interventions terminées depuis Systel**

```mermaid
sequenceDiagram
    autonumber
    participant U as Chef de garde / tâche planifiée
    participant KP as Kazern Pilot
    participant AD as Adaptateur Systel
    participant FG as Feuille de garde
    U->>KP: lancer l'import (lot)
    KP->>AD: lire_terminees(cis, depuis)
    AD-->>KP: interventions externes
    loop pour chaque intervention
        KP->>KP: rapprochement par numéro Systel
        alt nouvelle
            KP->>FG: personnel du créneau concerné
            FG-->>KP: engins et postes tenus
            KP->>KP: crée intervention + rapport « à rédiger »
        else déjà connue
            KP->>KP: met à jour les horaires, ignore le reste
        end
    end
    KP-->>U: bilan (créées, mises à jour, rejetées + motifs)
```

### 21.12 - Gestion des erreurs
[▪︎] Contrôle bloquant → refus avec motif lisible, aucune écriture  
[▪︎] Contrôle non bloquant → alerte, justification obligatoire et journalisée  
[▪︎] Import partiellement invalide → lignes valides importées, rejets listés avec motif, import rejouable  
[▪︎] Échec push → SMS ; échec SMS → e-mail ; tout est journalisé  
[▪︎] Lien expiré ou rejoué → page neutre sans donnée  
[▪︎] Erreur serveur → page sobre avec identifiant de corrélation, alerte supervision, aucune trace technique exposée  

---

## 22 - QUALITÉ ET RECETTE

### 22.1 - Tests
[▪︎] Unitaires (pytest) : règles métier ≥ 80 % de couverture, moteur d'éligibilité ≥ 90 %  
[▪︎] Propriétés (Hypothesis) : les 10 propriétés du 21.6  
[▪︎] Étanchéité : matrice rôles × périmètres sur chaque vue  
[▪︎] Intégration : imports, notifications (fournisseurs simulés), PDF  
[▪︎] Bout en bout (Playwright) : parcours critiques, y compris hors ligne  
[▪︎] Accessibilité (axe-core + contrôle manuel RGAA)  
[▪︎] Charge (Locust) : volumétrie du 18.2  

### 22.2 - Scénarios de recette de référence

| Scénario | Résultat attendu |
|----------|------------------|
| SPV dont la compétence « conducteur VSAV » expire dans 10 jours, proposé conducteur dans 15 jours | Refus, motif affiché, alerte d'échéance déjà émise |
| Agent qui décline une garde à J-2 | Poste libéré, chef de garde notifié, remplaçants proposés en < 5 s |
| Seul conducteur poids lourd de nuit qui pose une absence | Créneau signalé sous POJ, alerte au chef de centre |
| Vérification VSAV sans réseau, élément critique NOK | Fiche stockée ; à la reconnexion : anomalie, indisponibilité proposée, chef de garde prévenu |
| Rapport déclarant 2 attelles consommées | Stock décrémenté ; seuil franchi → alerte |
| Import du lot d'interventions terminées de la veille | Aucun doublon, horaires repris, personnel pré-rempli, rapports « à rédiger » listés |
| Utilisateur du CIS A appelant l'URL d'un agent du CIS B | Refus 403, tentative journalisée |
| Garde de 24 h traversant un changement d'heure (métropole ; sans objet à Cayenne) | 23 h ou 25 h, compteurs justes |
| Rapport d'activité annuel | PDF à la charte en < 60 s |

### 22.3 - Définition de « terminé » (chaque incrément)
[▪︎] Fonctionnalités indispensables de l'incrément livrées et recettées par le CIS pilote  
[▪︎] Tests verts (couverture, propriétés, étanchéité, bout en bout)  
[▪︎] Contrastes et navigation clavier vérifiés en clair et en sombre  
[▪︎] Écrans mobiles testés sur un Android d'entrée de gamme en 3G simulée  
[▪︎] Migrations réversibles testées ; sauvegarde vérifiée avant déploiement  
[▪︎] Documentation utilisateur du rôle concerné à jour ; procès-verbal de recette signé  

### 22.4 - Porte de vérification avant chaque mise en production
*Responsable : architecte TUS, indépendant du développeur. Un point manquant bloque la publication.*
[▪︎] Scénarios de recette rejoués sur la version candidate  
[▪︎] Droits vérifiés sur chaque nouvelle vue ; entrées contrôlées ; en-têtes de sécurité ; dépendances saines  
[▪︎] Migration exécutée sur une copie anonymisée de la production, durée mesurée, retour arrière écrit  
[▪︎] p95 < 300 ms et pages mobiles < 200 Ko sur les écrans modifiés  
[▪︎] Garde du jour et vérifications toujours disponibles hors ligne  
[▪︎] Déploiement hors relève, annoncé 48 h avant  
[▪︎] Contrôle après déploiement (connexion, feuille de garde, notification test) et supervision 2 h  

---

## 23 - PLAN D'IMPLÉMENTATION

*Chaque incrément est livré au CIS pilote et utilisable. Les numéros entre parenthèses renvoient aux parties du présent document.*

### 23.1 - Phase 0 : Cadrage (2–3 sem., 8–10 j/h)
[▪︎] Ateliers : chef de centre, chef de garde, SPV, référent matériel, référent formation  
[▪︎] Collecte : règlement opérationnel et intérieur, gabarits, fichiers Excel, photos des cahiers papier  
[▪︎] Validation DSI et DPO du SDIS, lancement de l'analyse d'impact, contrat de sous-traitance (20.1) — aucune donnée réelle avant  
[▪︎] Frontière Systel validée par écrit : exports disponibles, import possible de la feuille de garde dans START (0.2, 16.3)  
[▪︎] Export test AGATT et analyse de qualité (16.1)  
[▪︎] Choix d'hébergement et de la file de tâches (21.1)  
[▪︎] Maquettes haute fidélité des 7 écrans clés en clair, sombre et kiosque (19.6)  
[▪︎] Modèle contractuel et propriété du code (24.2)  

### 23.2 - Incrément 1 : Socle, sécurité, design system (4 sem., 20–25 j/h)
[▪︎] Projet, CI, environnements, supervision, sauvegardes (18.1, 18.3, 17.2)  
[▪︎] Organisation, paramètres datés, référentiels (1.1, 15.1)  
[▪︎] Authentification, double authentification, sessions (1.2)  
[▪︎] Rôles, périmètres, RLS, tests d'étanchéité, accès support verrouillé (1.3, 17.2, 20.3)  
[▪︎] Journal d'audit (1.3)  
[▪︎] Fuseaux horaires et durées (1.4)  
[▪︎] Design system : jetons, composants, mode sombre, pictogrammes, PWA installable (19.1, 19.2, 19.4, 19.5)  
[▪︎] E-mails transactionnels (14.1)  
[▪︎] Personnalisation de l'instance et import des agents et engins (15.2, 16.1)  
[-] Connexion unique SSO si l'annuaire du SDIS est disponible dès le départ (1.2)  

### 23.3 - Incrément 2 : Personnel et éligibilité (3 sem., 15–20 j/h)
[▪︎] Fiche agent et carrière (2.1)  
[▪︎] Aptitude, permis, habilitations — aucun champ médical (2.2, 20.2)  
[▪︎] Absences et documents (2.3)  
[▪︎] Échéances et notifications (2.4)  
[▪︎] Annuaire et espace « mes données » (2.5)  
[▪︎] Référentiel de compétences et états calculés (3.1)  
[▪︎] Moteur d'éligibilité et ses tests (3.2)  
[-] Dotation EPI (2.6)  
[-] Justificatifs et import d'historique de formation (3.5)  

### 23.4 - Incrément 3 : Programmation des gardes (5–6 sem., 30–38 j/h)
[▪︎] Créneaux, régimes, cycles, postes d'armement (4.1)  
[▪︎] Disponibilités prévisionnelles mobiles (4.2)  
[▪︎] Contrôles et contrainte anti-double affectation (4.4)  
[▪︎] Génération assistée du planning (4.3)  
[▪︎] Cycle de vie et échanges (4.5)  
[▪︎] Vues, PDF, ICS, garde du jour hors ligne (4.6)  
[▪︎] Compteurs (4.7)  
[▪︎] Recette : un mois réel construit en parallèle d'AGATT, zéro affectation inéligible  
[-] Bourse aux gardes (4.5)  
[-] Convention employeur SPV dans la génération (2.6)  
[-] Import mySTART+ et export vers START selon le cadrage (4.2, 4.6, 16.3)  

### 23.5 - Incrément 4 : Confirmation et notifications (2 sem., 10–14 j/h)
[▪︎] Moteur de notifications complet et plafond SMS (14.1, 14.2)  
[▪︎] Demandes et relances J-X, J-1, H-Y (5.1)  
[▪︎] Réponse en un geste et liens signés (5.2)  
[▪︎] Refus, remplaçants proposés, escalade (5.3)  
[▪︎] Tableau de suivi des confirmations (5.4)  
[▪︎] Recette : deux semaines de gardes réelles, taux de confirmation mesuré  
[-] Statistiques de fiabilité et pointage QR (5.4)  

### 23.6 - Incrément 5 : Parc, inventaire, vérifications (4–5 sem., 25–32 j/h)
[▪︎] Engins, dotations, matériel sérialisé (9.1, 9.2)  
[▪︎] Stocks, péremptions, mouvements (9.3)  
[▪︎] Anomalies, tickets, disponibilité technique (9.4, 7.3)  
[▪︎] Concepteur de formulaires versionné (10.1)  
[▪︎] Planification et assignation (10.2)  
[▪︎] Saisie mobile hors ligne et synchronisation (10.3)  
[▪︎] Suites des non-conformités (10.4)  
[▪︎] Suivi et relances (10.5)  
[▪︎] Recette : vérification complète d'un VSAV en mode avion — **fin des cahiers de vérification**  
[-] Inventaire guidé, étiquettes QR (9.3, 9.5)  
[-] Concepteur ouvert aux autres contrôles (10.1)  

### 23.7 - Incrément 6 : Registre et rapports d'intervention (4–5 sem., 25–32 j/h)
[▪︎] Enregistrement a posteriori des interventions (7.1)  
[▪︎] Main courante et passation (7.4)  
[▪︎] Rapport d'intervention, victimes en données minimales sans champ médical (8.1, 8.2, 20.2)  
[▪︎] Lien avec le matériel (8.3)  
[▪︎] Validation, versions, relances (8.4)  
[▪︎] PDF et alimentation de l'activité et des statistiques (8.5)  
[▪︎] Recette : un mois rapproché des données Systel, 0 manquante, 0 doublon — **fin du cahier de main courante**  
[-] Import par lot depuis Systel (7.2)  
[-] Photos, rédaction hors ligne, renforts (8.1, 7.1)  

### 23.8 - Incrément 7 : Prévisions et écran de remise (3 sem., 14–17 j/h)
[▪︎] Seuils POJ et calcul prévisionnel (6.1, 6.2)  
[▪︎] Carte de chaleur et alertes (6.3)  
[▪︎] Écran de remise en mode kiosque (7.5)  
[▪︎] Tableau de bord du chef de centre (13.1)  
[-] Simulation « et si » (6.4)  

### 23.9 - Incrément 8 : Formation et consignes (3–4 sem., 18–22 j/h)
[▪︎] Catalogue, sessions, inscriptions, émargement (3.3)  
[▪︎] FMPA, échéancier, conformité (3.4)  
[▪︎] Notes de service, accusés de lecture, consignes de garde (11.1)  
[-] Agenda du centre et bibliothèque documentaire (11.2)  

### 23.10 - Incrément 9 : Activité SPV et rapports d'activité (3–4 sem., 18–22 j/h)
[▪︎] Compteurs d'activité et règles de décompte datées (12.1)  
[▪︎] État mensuel et export paie (12.2)  
[▪︎] Rapport d'activité mensuel et annuel (13.2)  
[▪︎] Recette : état mensuel rapproché ligne à ligne de l'existant ; rapport annuel en < 60 s  
[-] Relevé individuel, correspondance avec les statistiques nationales (12.2, 13.3)  

### 23.11 - Incrément 10 : Industrialisation multi-centres (3–4 sem., 18–24 j/h)
[▪︎] Assistant de création de CIS par duplication (15.2)  
[▪︎] Export intégral (16.2)  
[▪︎] Durées de conservation automatiques et éléments RGPD (20.1, 20.3)  
[▪︎] Tests de charge et objectifs de performance (18.2)  
[▪︎] Revue de sécurité et test d'intrusion externe (17.1)  
[▪︎] Recette : second CIS créé en moins d'une journée, sans développement  
[-] SSO, API REST, vues consolidées (1.2, 16.3, 6.4, 13.3)  

### 23.12 - Options après deux mois d'usage réel
[-] Ancienneté et distinctions (2.6) *(option)*  
[-] Prévision d'activité descriptive (6.4) *(option)*  
[-] Prêts de matériel entre CIS (9.5) *(option)*  
[-] Rapports planifiés, synchronisation annuaire (13.3, 16.3) *(option)*  

### 23.13 - Charges et calendrier

| Incrément | Charge (j/h) | Durée |
|-----------|--------------|-------|
| 0 Cadrage | 8–10 | 2–3 sem. |
| 1 Socle | 20–25 | 4 sem. |
| 2 Personnel | 15–20 | 3 sem. |
| 3 Gardes | 30–38 | 5–6 sem. |
| 4 Confirmation | 10–14 | 2 sem. |
| 5 Matériel et vérifications | 25–32 | 4–5 sem. |
| 6 Registre et rapports | 25–32 | 4–5 sem. |
| 7 Prévisions et écran de remise | 14–17 | 3 sem. |
| 8 Formation et consignes | 18–22 | 3–4 sem. |
| 9 Activité et rapports d'activité | 18–22 | 3–4 sem. |
| 10 Industrialisation | 18–24 | 3–4 sem. |
| **Total** | **≈ 200–255** | **≈ 8,5–10 mois** |

*Hypothèse : ~1,5 ETP de développement TUS + design ponctuel. Charges recalées en fin de cadrage. Si les vérifications sont la priorité du CIS, l'incrément 5 peut passer avant le 3.*

```mermaid
flowchart LR
    I0["0 Cadrage"] --> I1["1 Socle"] --> I2["2 Personnel"] --> I3["3 Gardes"] --> I4["4 Confirmation"]
    I3 --> I6["6 Registre"] --> I9["9 Activité"]
    I3 --> I7["7 Prévisions"]
    I2 --> I5["5 Matériel"] --> I6
    I2 --> I8["8 Formation"]
    I4 --> I10["10 Industrialisation"]
    I7 --> I10
    I8 --> I10
    I9 --> I10
```

### 23.14 - Bascule et arrêt d'AGATT
[▪︎] Critères : deux mois de plannings sans anomalie bloquante ; ≥ 90 % de confirmations ; reprise validée ; agents formés et ≥ 90 % des comptes activés ; accord écrit du chef de centre et du SDIS  
[▪︎] Séquence : gel AGATT → dernier export → reprise finale → contrôle → bascule → AGATT en lecture seule 3 mois → archivage  
[▪︎] Cahiers papier retirés au fil des incréments (vérifications : incrément 5 ; main courante : incrément 6)  

### 23.15 - Extension à d'autres CIS / SDIS
[▪︎] Par CIS : paramétrage 1–2 j, reprise 1–3 j, formation 1–2 j, accompagnement 2 j  
[▪︎] Nouveau SDIS : nouvelle instance + cadrage réduit (référentiels, décomptes, hébergement, analyse d'impact, exports du système opérationnel)  

---

## 24 - HYPOTHÈSES, RISQUES ET QUESTIONS OUVERTES

### 24.1 - Hypothèses
- Projet porté avec l'accord de la direction, de la DSI et du DPO du SDIS.
- Un référent métier du CIS pilote disponible ~½ journée par semaine.
- Règles (créneaux, POJ, décomptes) fournies par écrit.
- Agents équipés d'un smartphone ; centre équipé d'un poste et d'un écran pour le kiosque.

### 24.2 - Risques

| Risque | Impact | Parade |
|--------|--------|--------|
| Projet lancé au niveau du CIS sans validation SDIS | Arrêt, non-conformité RGPD | Validation DSI/DPO au cadrage, avant toute donnée réelle |
| Commande publique | Contrat contestable | Vérifier avec le SDIS la procédure applicable au montant |
| Propriété du code vs réutilisation par d'autres SDIS | Conflit contractuel | Socle TUS sous licence perpétuelle + réversibilité + dépôt du code source chez un tiers ; développements spécifiques cédés au client |
| Doublon perçu avec Systel | Rejet, incohérences | Frontière validée par écrit ; aucune donnée temps réel ; import plutôt que ressaisie |
| Aucun export Systel obtenu | Ressaisie des interventions | Saisie < 30 s pré-remplie ; demande portée par le SDIS dès le cadrage |
| Données AGATT non exportables | Reprise incomplète | Export test au cadrage ; saisie assistée |
| Adoption par les SPV | Disponibilités non saisies | Application simple, relances, ambassadeurs, formation courte |
| Couverture réseau | Saisies perdues | Hors ligne sur les parcours terrain |
| Coût SMS | Dérive budgétaire | Push d'abord, SMS en repli, plafonds |
| Disponibilité du référent (gardes, carnaval, saison sèche) | Recettes décalées | Créneaux planifiés, suppléant désigné |
| Dérive de périmètre | Retard | Toute nouvelle demande devient [-] ou décale une autre |

### 24.3 - Questions ouvertes (à traiter au cadrage)
1. Quel CIS pilote ? Effectifs SPP / SPV / PATS ? Nombre et types d'engins ?
2. Régimes de garde pratiqués et heures de relève ?
3. Délai de confirmation souhaité (J-X) et canaux acceptés (budget SMS) ?
4. Systel : quels exports (interventions terminées, comptes rendus, disponibilités), quel format, quelle fréquence, auprès de qui ? START accepte-t-il un import de la feuille de garde ?
5. mySTART+ sert-il seulement à la disponibilité instantanée, ou aussi aux disponibilités prévisionnelles du mois suivant ?
6. AGATT : quelles fonctions couvre-t-il au CIS, quelles données, quel export, quelle échéance de contrat ?
7. Quels cahiers papier sont tenus aujourd'hui ? Exemplaires à fournir.
8. Logiciel RH/paie et format d'import des éléments variables SPV ?
9. Annuaire / SSO existant ?
10. Hébergement imposé (infrastructure du SDIS, hébergeur qualifié, SecNumCloud) ?
11. Gabarits existants : rapport d'intervention, fiches de vérification, rapport d'activité ?
12. Modèle contractuel et propriété du code ?
13. Nombre de CIS visés à 12 et 24 mois ?
