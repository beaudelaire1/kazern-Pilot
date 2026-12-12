"""Réglages Django de Kazern Pilot.

Un seul fichier, piloté par les variables d'environnement (voir `.env.example`).
`DJANGO_DEBUG=1` en développement ; en production (Coolify) tout est sécurisé par défaut.
"""

from pathlib import Path

from kazern.core import env

BASE_DIR = Path(__file__).resolve().parent.parent
env.charger_fichier_env(BASE_DIR / ".env")

DEBUG = env.booleen("DJANGO_DEBUG", False)
SECRET_KEY = env.chaine("DJANGO_SECRET_KEY", "dev-uniquement-a-remplacer" if DEBUG else None)
# Coolify fournit SERVICE_FQDN_WEB (domaine) et SERVICE_URL_WEB (URL) : repli automatique.
ALLOWED_HOSTS = env.liste("DJANGO_ALLOWED_HOSTS") or [
    hote.split(":")[0] for hote in env.liste("SERVICE_FQDN_WEB", "localhost,127.0.0.1" if DEBUG else "")
]
CSRF_TRUSTED_ORIGINS = env.liste("DJANGO_CSRF_TRUSTED_ORIGINS") or env.liste("SERVICE_URL_WEB")

# Nom affiché de l'instance (spec 15.2 : personnalisation de l'instance).
# Jeu de démonstration (T98) : la commande `donnees_demo` n'est permise que sur une instance de
# démonstration ou de développement ; elle écrase des comptes et des mots de passe.
KAZERN_DEMO = env.booleen("KAZERN_DEMO", DEBUG)
KAZERN_NOM_INSTANCE = env.chaine("KAZERN_NOM_INSTANCE", "Kazern Pilot")
KAZERN_VERSION = env.chaine("KAZERN_VERSION", "dev")
# Chemin de l'administration Django, à changer en production pour limiter le bruit.
ADMIN_URL = env.chaine("DJANGO_ADMIN_URL", "admin/")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    # Applications Kazern Pilot (découpage spec 21.4)
    "kazern.core",
    "kazern.comptes",
    "kazern.organisation",
    "kazern.audit",
    "kazern.notifications",
    "kazern.personnel",
    "kazern.competences",
    "kazern.materiel",
    "kazern.planning",
    "kazern.verifications",
    "kazern.registre",
    "kazern.parametrage",
    "kazern.echanges",
    "kazern.documents",
    "kazern.rh",
    "kazern.statistiques",
]

MIDDLEWARE = [
    # Sonde de santé avant tout contrôle d'hôte : utilisée par Docker / Coolify.
    "kazern.core.middleware.SondeSanteMiddleware",
    "kazern.core.middleware.IdentifiantRequeteMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "kazern.comptes.hors_ligne.PartitionHorsLigneMiddleware",
    "kazern.comptes.middleware.ChangementMotDePasseMiddleware",
    "kazern.comptes.middleware.DoubleAuthentificationMiddleware",
    "kazern.comptes.middleware.SuiviSessionMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "kazern.comptes.inactivite.InactiviteMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "kazern.core.middleware.PolitiqueSecuriteContenuMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "kazern.core.context_processors.interface",
                "kazern.planning.context_processors.onglets",
            ],
        },
    },
]

# --- Base de données -------------------------------------------------------------
# PostgreSQL 16+ partout, développement compris (spec 21.1) : contraintes d'exclusion et RLS en dépendent.
DATABASES = {
    "default": env.base_de_donnees(
        env.chaine("DATABASE_URL", "postgres://kazern:kazern@localhost:5432/kazern" if DEBUG else None)
    )
}
DATABASES["default"]["CONN_MAX_AGE"] = env.entier("DATABASE_CONN_MAX_AGE", 60)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Comptes -----------------------------------------------------------------------
AUTH_USER_MODEL = "comptes.Utilisateur"
LOGIN_URL = "comptes:connexion"
LOGIN_REDIRECT_URL = "core:accueil"
LOGOUT_REDIRECT_URL = "comptes:connexion"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.ScryptPasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

# Chiffrement par champ (spec 17.2). Générer : python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
KAZERN_CLES_CHIFFREMENT = env.liste("KAZERN_CLES_CHIFFREMENT")
# URL publique de l'instance, pour les liens envoyés par e-mail et SMS.
KAZERN_URL_PUBLIQUE = (
    env.chaine("KAZERN_URL_PUBLIQUE", "") or (env.liste("SERVICE_URL_WEB") or ["http://localhost:8000"])[0]
)
KAZERN_INVITATION_JOURS = env.entier("KAZERN_INVITATION_JOURS", 7)

# Notifications (spec 14) : SMS derrière un adaptateur, Web Push avec clés VAPID
# (python manage.py generer_cles_vapid).
KAZERN_SMS_BACKEND = env.chaine("KAZERN_SMS_BACKEND", "kazern.notifications.canaux.SMSConsole")
KAZERN_SMS_INDICATIF = env.chaine("KAZERN_SMS_INDICATIF", "+594")
KAZERN_VAPID_PRIVEE = env.chaine("KAZERN_VAPID_PRIVEE", "")
KAZERN_VAPID_CONTACT = env.chaine("KAZERN_VAPID_CONTACT", "mailto:ne-pas-repondre@localhost")
# Secret des liens de confirmation (spec 21.5) : par défaut dérivé de SECRET_KEY.
KAZERN_SECRET_LIENS = env.chaine("KAZERN_SECRET_LIENS", "")

# Verrouillage progressif après tentatives répétées (spec 1.2).
KAZERN_CONNEXION_ESSAIS_MAX = env.entier("KAZERN_CONNEXION_ESSAIS_MAX", 5)
KAZERN_CONNEXION_VERROU_SECONDES = env.entier("KAZERN_CONNEXION_VERROU_SECONDES", 300)
# Déconnexion automatique après inactivité (P10.4), avertissement 60 s avant.
KAZERN_INACTIVITE_MINUTES = env.entier("KAZERN_INACTIVITE_MINUTES", 20)

# --- Sessions (spec 1.2 : expiration paramétrable) --------------------------------
SESSION_COOKIE_AGE = env.entier("DJANGO_SESSION_DUREE_SECONDES", 60 * 60 * 12)
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

# --- Internationalisation et fuseau (spec 1.4) ------------------------------------
LANGUAGE_CODE = "fr"
LANGUAGES = [("fr", "Français")]
USE_I18N = True
USE_TZ = True  # stockage en UTC
TIME_ZONE = env.chaine("KAZERN_FUSEAU_HORAIRE", "America/Cayenne")  # affichage
LOCALE_PATHS = [BASE_DIR / "locale"]

# --- Fichiers statiques et médias -------------------------------------------------
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
# Saisie de vérification avec photos (spec 10.3) : jusqu'à ~10 photos réduites par fiche.
DATA_UPLOAD_MAX_MEMORY_SIZE = 15 * 1024 * 1024
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(env.chaine("DJANGO_MEDIA_ROOT", str(BASE_DIR / "media")))
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
        if not DEBUG
        else "django.contrib.staticfiles.storage.StaticFilesStorage"
    },
}

# --- Cache, file de tâches ---------------------------------------------------------
REDIS_URL = env.chaine("REDIS_URL", "")
if REDIS_URL:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL}}
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

CELERY_BROKER_URL = REDIS_URL or "memory://"
CELERY_RESULT_BACKEND = None
CELERY_TIMEZONE = "UTC"
CELERY_TASK_ALWAYS_EAGER = env.booleen("CELERY_TASK_ALWAYS_EAGER", not REDIS_URL)
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_BEAT_SCHEDULE = {
    "personnel-desactiver-sortants": {"task": "kazern.personnel.tasks.desactiver_sortants", "schedule": 6 * 3600},
    "personnel-alerter-echeances": {"task": "kazern.personnel.tasks.alerter_echeances", "schedule": 24 * 3600},
    "planning-verrouiller": {"task": "kazern.planning.tasks.verrouiller_plannings_termines", "schedule": 6 * 3600},
    "planning-relancer-disponibilites": {
        "task": "kazern.planning.tasks.relancer_disponibilites",
        "schedule": 24 * 3600,
    },
    "planning-confirmations": {"task": "kazern.planning.tasks.traiter_confirmations", "schedule": 10 * 60},
    "planning-alerter-poj": {"task": "kazern.planning.tasks.alerter_poj", "schedule": 6 * 3600},
    "materiel-peremptions": {"task": "kazern.materiel.tasks.alerter_peremptions", "schedule": 24 * 3600},
    "materiel-echeances": {"task": "kazern.materiel.tasks.alerter_echeances", "schedule": 24 * 3600},
    "verifications-planifier": {"task": "kazern.verifications.tasks.planifier", "schedule": 3600},
    "verifications-relancer": {"task": "kazern.verifications.tasks.relancer", "schedule": 15 * 60},
    "registre-relancer-rapports": {"task": "kazern.registre.tasks.relancer_rapports", "schedule": 3600},
    "notifications-envois-differes": {"task": "kazern.notifications.tasks.traiter_envois_differes", "schedule": 60},
}

# --- E-mail transactionnel (spec 14.1) ---------------------------------------------
EMAIL_BACKEND = env.chaine(
    "DJANGO_EMAIL_BACKEND",
    "django.core.mail.backends.console.EmailBackend" if DEBUG else "django.core.mail.backends.smtp.EmailBackend",
)
EMAIL_HOST = env.chaine("EMAIL_HOST", "localhost")
EMAIL_PORT = env.entier("EMAIL_PORT", 587)
EMAIL_HOST_USER = env.chaine("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env.chaine("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env.booleen("EMAIL_USE_TLS", True)
DEFAULT_FROM_EMAIL = env.chaine("DEFAULT_FROM_EMAIL", "Kazern Pilot <ne-pas-repondre@localhost>")
SERVER_EMAIL = DEFAULT_FROM_EMAIL

# --- Sécurité (spec 17.2) ----------------------------------------------------------
# Coolify (Traefik) termine TLS et transmet X-Forwarded-Proto.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env.booleen("DJANGO_SECURE_SSL_REDIRECT", not DEBUG)
SECURE_HSTS_SECONDS = env.entier("DJANGO_HSTS_SECONDS", 0 if DEBUG else 31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
X_FRAME_OPTIONS = "DENY"

# --- Journalisation : sortie standard, sans donnée personnelle (spec 18.3) --------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"requete": {"()": "kazern.core.middleware.FiltreIdentifiantRequete"}},
    "formatters": {
        "simple": {"format": "%(asctime)s %(levelname)s %(name)s [%(id_requete)s] %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "simple", "filters": ["requete"]},
    },
    "root": {"handlers": ["console"], "level": env.chaine("DJANGO_LOG_LEVEL", "INFO")},
}

# HSTS preload : inscription irréversible sur la liste des navigateurs, à décider
# avec la DSI du SDIS une fois le domaine définitif connu.
SILENCED_SYSTEM_CHECKS = ["security.W021"]
