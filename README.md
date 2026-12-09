# Kazern Pilot

Plateforme de gestion de centre d'incendie et de secours : planning des gardes, confirmations,
vérifications, registre, RH et formation. Le cahier des charges complet est dans [`spec.md`](spec.md) :
c'est le fil conducteur du projet.

**Pile** (spec 21.1) : Python 3.12, Django 5.2 LTS, PostgreSQL 16, htmx, Tailwind CSS, JavaScript natif
(aucun framework), Celery + Redis, déploiement Docker sur Coolify.

## Démarrer en local

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements/dev.txt
npm install && npm run css          # compile static/css/kazern.css (npm run css:watch en continu)
cp .env.example .env                # DEBUG, SQLite et tâches synchrones par défaut
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Pour travailler sur PostgreSQL et Redis, renseignez `DATABASE_URL` et `REDIS_URL` dans `.env`.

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
assets/kazern.css  source Tailwind : jetons de la charte + composants glassmorphism
templates/         gabarits Django + htmx
static/            JS natif, htmx, polices et icônes auto-hébergées
```

Règles de code (spec 21.2) : logique métier dans `services.py`, lectures filtrées dans
`selectors.py`, vues fines, chaque fonctionnalité livrée avec ses tests. Les applications
suivantes (`personnel`, `competences`, `planning`…) arrivent avec leurs incréments (spec 23).

## Interface

Glassmorphism sur toute l'interface : panneaux translucides floutés posés sur un décor de
lueurs fixes, aux couleurs de la charte (rouge feu, nuit, marine, jaune haute visibilité).
Le style reste au service de la lecture : contrastes testés automatiquement, repli opaque
si le navigateur ne gère pas le flou ou si l'utilisateur réduit la transparence, aucune
animation décorative, cibles tactiles de 48 px, mode clair, sombre ou automatique.
