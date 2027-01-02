"""Replay the two unmodified Django GDAL methods in the offline child."""
import os
from pathlib import Path
import sys
import unittest


def run(root, labels):
    sys.path[:0] = [str(root), str(root / "tests"), str(Path(__file__).resolve().parents[1] / "compatibility")]
    import django
    from django.conf import settings

    if django.get_version() != "5.2.20" or not Path(django.__file__).resolve().is_relative_to(root):
        raise RuntimeError("Django did not load from the verified source archive")
    settings.configure(
        SECRET_KEY="offline-gdal-tests",
        INSTALLED_APPS=["django.contrib.gis"],
        DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
        STATIC_URL="/static/",
        GDAL_LIBRARY_PATH=os.environ["GDAL_LIBRARY_PATH"],
        GEOS_LIBRARY_PATH=os.environ.get("GEOS_LIBRARY_PATH"),
    )
    django.setup()
    from django.contrib.gis.gdal import GDAL_VERSION
    from runtime_sqlite import InventoryResult

    if GDAL_VERSION != (3, 10, 3):
        raise RuntimeError("Expected GDAL 3.10.3, got " + str(GDAL_VERSION))
    suite = unittest.defaultTestLoader.loadTestsFromNames(labels)
    result = unittest.TextTestRunner(resultclass=InventoryResult, verbosity=2).run(suite)
    if not result.wasSuccessful() or result.skipped or result.expectedFailures or result.testsRun != len(labels):
        raise RuntimeError("Every requested Django test must pass")


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), sys.argv[2:])
