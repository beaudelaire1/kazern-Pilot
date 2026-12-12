---
titre: Valeurs appliquées par défaut (T92, RF-25)
---

# Valeurs appliquées par défaut

Inventaire produit par `python manage.py valeurs_par_defaut` (source unique : `kazern/organisation/valeurs_par_defaut.py`). **Sauf décision citée dans la colonne Source, aucune de ces valeurs n'est validée pour le CIS de Matoury.** Elles s'appliquent tant qu'aucun paramètre daté n'existe. À valider par les référents (colonne Validation, voir audit § 8), puis à dater par l'autorité désignée (V01, écran prévu en T93).

| Domaine | Valeur | Clé | Défaut | Unité | Source | Validation | Paramétrable |
|---|---|---|---|---|---|---|---|
| Confirmations | Demande de confirmation avant la garde | `confirmation.delai_jours` | 5 | j | Valeur technique par défaut, non validée | V05 | oui |
| Confirmations | Délai de confirmation propre à un régime (sinon le délai général) | `confirmation.delai_jours.<régime>` | délai général | j | Valeur technique par défaut, non validée | V05 | oui |
| Confirmations | Relance avant la garde sans réponse | `confirmation.relance_heures` | 6 | h | Valeur technique par défaut, non validée | V05 | oui |
| Matériel | Paliers d'alerte des contrôles périodiques | `materiel.paliers_echeance` | (7, 30) | j | Valeur technique par défaut, non validée | V03 | non (constante du code) |
| Matériel | Paliers d'alerte de péremption | `materiel.paliers_peremption` | (7, 30, 60) | j | Valeur technique par défaut, non validée | V03 | non (constante du code) |
| Notifications | Plafond mensuel de SMS par centre | `sms.plafond_mensuel` | 300 | SMS | Valeur technique par défaut, non validée | V05 | oui |
| POJ | Anticipation des alertes POJ au chef | `poj.anticipation_jours` | 7 | j | Valeur technique par défaut, non validée | V04 | oui |
| POJ | Horizon des prévisions POJ | `poj.horizon_jours` | 30 | j | Valeur technique par défaut, non validée | V04 | oui |
| Personnel | Paliers d'alerte des échéances (aptitude, compétences, titres) | `echeances.paliers_jours` | [90, 60, 30] | j | Valeur technique par défaut, non validée | V04 | oui |
| Planning | Date limite de saisie des disponibilités du mois suivant | `disponibilites.jour_limite` | 15 | jour du mois | Valeur technique par défaut, non validée | V04 | oui |
| Planning | Écart d'équité toléré (gardes au-dessus de la moyenne) | `planning.ecart_equite` | 3 |  | Valeur technique par défaut, non validée | V04 | oui |
| Planning | Jours fériés locaux (MM-JJ) | `planning.feries_locaux` | ['06-10'] |  | Valeur technique par défaut, non validée | V04 | oui |
| Planning | Heure de relève sans créneau type actif | `planning.heure_releve` | 07:30 |  | Valeur technique par défaut, non validée | V04 | non (constante du code) |
| Planning | Plafond d'heures de garde sur 7 jours glissants | `planning.plafond_heures_7j` | 72 | h | Valeur technique par défaut, non validée | V04 | oui |
| Planning | Repos minimal entre deux gardes | `planning.repos_min_heures` | 11 | h | Valeur technique par défaut, non validée | V04 | oui |
| Registre | Délai de rédaction d'un rapport avant relance | `rapport.delai_heures` | 24 | h | Valeur technique par défaut, non validée | V06 | oui |
| Vérifications | Délai après la fin de la garde au-delà duquel une fiche reçue est refusée d'office | `verifications.delai_reception_heures` | 12 | h | Décision du porteur, 12/12/2026 | V10 | non (constante du code) |
| Vérifications | Durée de consultation hors ligne d'une page gardée sur l'appareil | `hors_ligne.duree_heures` | 24 | h | Valeur technique par défaut, non validée | V10 | non (constante du code) |
