"""Only used in the disposable PostgreSQL test run from postgres/test_pg.py."""
import os

from test_sqlite import DEFAULT_AUTO_FIELD, PASSWORD_HASHERS, SECRET_KEY, USE_TZ  # noqa: F401

DATABASES = {
    alias: {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": "127.0.0.1",
        "PORT": int(os.environ["BRIAR_REFERENCE_PORT"]),
        "USER": "postgres",
        "PASSWORD": os.environ["BRIAR_REFERENCE_PASSWORD"],
        "NAME": "postgres",
        "TEST": {"NAME": f"test_briar_{alias}"},
    }
    for alias in ("default", "other")
}
