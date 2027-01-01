"""SQLite test settings with TIME_ZONE='UTC' for tests comparing DB Now() year to timezone.now().year."""
from test_sqlite import DATABASES, DEFAULT_AUTO_FIELD, PASSWORD_HASHERS, SECRET_KEY, USE_TZ  # noqa: F401

TIME_ZONE = "UTC"
