"""Use the same method collector with the disposable PostgreSQL backend."""
from pg_reference import DATABASES, DEFAULT_AUTO_FIELD, PASSWORD_HASHERS, SECRET_KEY, USE_TZ  # noqa: F401

TEST_RUNNER = "runtime_sqlite.InventoryRunner"
