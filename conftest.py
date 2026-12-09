import pytest

from kazern.core import chiffrement

CLE_TEST = "q3Y6YbUlF0Hq0Jm3cT5mY2rXz9Xh8tJ0q8nX7vYc2kE="


@pytest.fixture(autouse=True)
def _reglages_de_test(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
    settings.SECURE_SSL_REDIRECT = False
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    settings.KAZERN_CLES_CHIFFREMENT = [CLE_TEST]
    chiffrement._fernet.cache_clear()
