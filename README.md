# Kazern Pilot

Plateforme de gestion de centre d'incendie et de secours : planning des gardes, confirmations,
vérifications, registre, RH et formation. Le cahier des charges complet est dans [`spec.md`](spec.md) :
c'est le fil conducteur du projet.

**Pile** (spec 21.1) : Python 3.12, Django 5.2 LTS, PostgreSQL 16, htmx, Tailwind CSS, JavaScript natif
(aucun framework), Celery + Redis, déploiement Docker sur Coolify.

## Essayer l'application sur son PC (le plus simple)

Prérequis : [Docker Desktop](https://www.docker.com/products/docker-desktop/) installé et lancé.
Dans un terminal (PowerShell sous Windows), depuis le dossier du projet :

```powershell
docker compose -f docker-compose.local.yml up --build
```

Au premier lancement, la construction prend quelques minutes. Quand le terminal affiche
`Listening at: http://0.0.0.0:8000`, ouvrir **http://localhost:8000**.

Comptes de démonstration (données fictives). Leur mot de passe est affiché à la fin de `python manage.py donnees_demo`, ou fixé par la variable `KAZERN_DEMO_MOT_DE_PASSE` (aucun secret dans le dépôt). La commande n'est permise que sur une instance de démonstration (`KAZERN_DEMO=1`, activé par défaut avec `DJANGO_DEBUG=1`) :

| Identifiant | Rôle | À tester |
|-------------|------|----------|
| `agent` | Agent SPV, Matoury | mes gardes, disponibilités (mobile), échanges, mes données |
| `garde` | Chef de garde, Matoury | annuaire avec coordonnées, conformité des compétences ; indisponibilité proposée du FPT, conflits de vérification |
| `materiel` | Référent matériel, Matoury | parc engins, anomalies, stocks et péremptions, concepteur de fiches, vérification d'un VSAV sur mobile (même sans réseau) |
| `chef` | Chef de centre, Matoury | planning : calendrier, proposition automatique, armement, publication, paramétrage ; agents, échéances |
| `rh` | Gestionnaire RH, groupement | fiches, aptitude, documents, demandes de rectification |
| `aptitude` | Référent aptitude (SSSM) | décisions d'aptitude |

`chef`, `rh` et `aptitude` exigent la double authentification : à la première connexion, scanner
le QR code avec une application d'authentification (Google Authenticator, Microsoft
Authenticator, FreeOTP…), puis saisir le code à 6 chiffres. Les e-mails (invitations…)
s'affichent dans le terminal au lieu d'être envoyés.

Arrêter : `Ctrl+C`. Repartir d'une base vierge : `docker compose -f docker-compose.local.yml down -v`.

## Développer en local

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements/dev.txt
npm install && npm run css          # compile static/css/kazern.css (npm run css:watch en continu)
docker compose -f docker-compose.dev.yml up -d   # PostgreSQL 16 et Redis
cp .env.example .env                # DEBUG ; base postgres://kazern:kazern@localhost:5432/kazern
python manage.py migrate
python manage.py donnees_demo       # jeu de données fictif et comptes de démonstration
python manage.py runserver
```

Port 5432 déjà occupé par un autre projet (autre PostgreSQL) : dans `.env`, mettez
`KAZERN_DB_PORT=5433` et `DATABASE_URL=postgres://kazern:kazern@localhost:5433/kazern`, puis relancez
`docker compose -f docker-compose.dev.yml up -d`. `KAZERN_REDIS_PORT` fait de même pour Redis (6379).

## Tests et qualité

```bash
pytest                                  # unitaires, propriétés (Hypothesis), sécurité, contrastes
ruff check . && ruff format --check .
python manage.py makemigrations --check --dry-run
```

La CI GitHub (`.github/workflows/ci.yml`) rejoue tout cela sur PostgreSQL 16, lance
`check --deploy` et construit l'image Docker.

## Déployer sur Coolify

1. Dans Coolify : **New Resource → Public/Private Repository**, choisir ce dépôt, build pack
   **Docker Compose**, fichier `docker-compose.yml`.
2. Sur le service `web`, attribuer le domaine (port interne `8000`). `ALLOWED_HOSTS` et
   `CSRF_TRUSTED_ORIGINS` s'en déduisent automatiquement.
3. Les secrets (clé Django, mots de passe PostgreSQL et Redis) sont générés par Coolify
   (variables `SERVICE_*`). Compléter au besoin : `KAZERN_NOM_INSTANCE`, `EMAIL_*`, `DJANGO_ADMIN_URL`.
4. Déployer. Le conteneur `web` applique les migrations au démarrage
   (`DJANGO_MIGRATE_ON_START=0` pour le désactiver), puis sert l'application avec Gunicorn.
5. Créer le premier compte : terminal du conteneur `web` → `python manage.py createsuperuser`.

Services : `web` (Gunicorn + WhiteNoise), `worker` et `beat` (Celery), `db` (PostgreSQL 16),
`redis`. La sonde `/sante/` vérifie la base et sert au healthcheck Docker.

## Organisation du code

```
config/            réglages (100 % variables d'environnement), URL, Celery
kazern/core/       socle : intergiciels (CSP, corrélation, santé), charte, navigation, PWA
kazern/comptes/    utilisateur personnalisé, connexion avec verrouillage progressif
kazern/organisation/  SDIS → groupements → CIS, paramètres datés (aucune constante métier en dur)
kazern/audit/      journal d'audit en ajout seul
kazern/personnel/  fiche agent, aptitude, absences, documents chiffrés, échéances
kazern/competences/ référentiel, états calculés, moteur d'éligibilité (fonction pure)
kazern/materiel/   parc engins, disponibilité technique, dotations, stocks par mouvements, anomalies
kazern/verifications/ gabarits versionnés, planification, saisie hors ligne et synchronisation idempotente
kazern/planning/   créneaux, cycles, disponibilités, génération déterministe, échanges, garde du jour, POJ, PDF, ICS
kazern/registre/   interventions, rapports par engin et corrections versionnées, main courante, passation
kazern/documents/  notes de service, courriers, attestations : gabarits, circuit de signature, PDF
kazern/rh/         visites médicales, aptitude SSSM, formations, habillement, dossiers
kazern/notifications/ courriel, push, SMS (console seulement tant qu'aucun fournisseur n'est retenu)
kazern/statistiques/ indicateurs et exports XLSX
kazern/echanges/   imports et exports Excel
kazern/parametrage/ référentiels du centre (engins, postes, articles, gabarits…)
assets/kazern.css  source Tailwind : jetons de la charte et composants
docs/specs/        audit, exigences, conception et feuille de route (tasks.md) ; valeurs par défaut
templates/         gabarits Django + htmx
static/            JS natif, htmx, polices et icônes auto-hébergées
```

Règles de code (spec 21.2) : logique métier dans `services.py`, lectures filtrées dans
`selectors.py`, vues fines, chaque fonctionnalité livrée avec ses tests.

## État réel et validations

Une fonction présente et testée n'est pas pour autant validée par le centre de Matoury. L'état
vérifié de chaque domaine, les constats d'audit et la feuille de route sont dans
[`docs/specs/`](docs/specs/) (`tasks.md` : `[v]` vérifié techniquement, `[*]` partiel, `[-]` à faire).
Les valeurs appliquées par défaut (repos, plafond, date limite des disponibilités, délais de
confirmation…) ne sont pas validées : leur liste est dans
[`docs/specs/valeurs-par-defaut.md`](docs/specs/valeurs-par-defaut.md) et
`python manage.py valeurs_par_defaut` la régénère.

## Interface

Panneaux translucides (classe `verre`) posés sur un décor fixe, aux couleurs de la charte
(rouge feu, nuit, marine, jaune haute visibilité).
Le style reste au service de la lecture : contrastes testés automatiquement, repli opaque
si le navigateur ne gère pas le flou ou si l'utilisateur réduit la transparence, aucune
animation décorative, cibles tactiles de 48 px, mode clair, sombre ou automatique.

## Recette technique isolée sans GitHub Actions

Depuis un checkout propre sous Linux/WSL, avec Docker opérationnel et accès réseau aux registres de dépendances :

```bash
bash scripts/recette_locale.sh
```

La commande construit l'image du SHA courant (CSS incluse), démarre un PostgreSQL 16 jetable sans port publié, installe les dépendances de développement dans un conteneur de test, lance lint, format, migrations, contrôle de déploiement, tests et couverture, puis les audits Python/npm. Les journaux, versions, rapports XML et SHA sont conservés dans le dossier temporaire annoncé. Un échec entraîne un code de sortie non nul ; aucun échec n'est assimilé à une validation. La base de recette est supprimée en fin de commande, pas les preuves. L'image de recette reste disponible localement. La recette métier et les validations V01–V10 restent distinctes.
