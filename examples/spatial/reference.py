"""Independent GeoDjango run for one command and a private SpatiaLite file."""
import json
import os
from pathlib import Path
import sqlite3
import sys

import django
from django.conf import settings


def main():
    command, path, source = sys.argv[1:]
    if django.get_version() != "5.2.20":
        raise RuntimeError("Use the locked Django version")
    libraries = {key: os.environ[key] for key in
                 ("GDAL_LIBRARY_PATH", "GEOS_LIBRARY_PATH", "SPATIALITE_LIBRARY_PATH") if key in os.environ}
    settings.configure(
        INSTALLED_APPS=["django.contrib.gis"],
        SECRET_KEY="spatial-comparison-only",
        DATABASES={"default": {"ENGINE": "django.contrib.gis.db.backends.spatialite", "NAME": path}},
        **libraries,
    )
    django.setup()
    from django.contrib.gis.db import models
    from django.contrib.gis.gdal import GDALRaster
    from django.contrib.gis.geos import GEOSGeometry
    from django.db import IntegrityError, connection, transaction

    class Site(models.Model):
        id = models.IntegerField(primary_key=True)
        name = models.CharField(max_length=32, unique=True)
        shape = models.PointField(srid=4326)

        class Meta:
            app_label = "places"
            db_table = "sites"

    if command == "raster":
        image = GDALRaster(path)
        result = [[image.driver.name, str(image.width), str(image.height), str(image.srid), str(len(image.bands))]]
        for band in image.bands:
            pixels = bytes(band.data(as_memoryview=True))
            result.append(["band", str(len(pixels)), str(sum(pixels))])
        return result

    data = json.loads(Path(source).read_bytes())
    if command == "seed":
        connection.prepare_database()
        with connection.schema_editor() as editor:
            editor.create_model(Site)
        with transaction.atomic():
            for record in data["sites"]:
                Site.objects.create(id=record["id"], name=record["name"], shape=GEOSGeometry(record["shape"]))
    elif command == "wrong":
        try:
            Site.objects.get(name=data["target"]).shape = GEOSGeometry(data["wrong_type"])
        except TypeError as exc:
            if "LineString" not in str(exc) or "SpatialProxy (POINT)" not in str(exc):
                raise
            return [["rejected", "LineString in Point field"]]
        raise AssertionError("Wrong geometry accepted")
    elif command in ("move", "conflict"):
        value = GEOSGeometry(data["move_to"])
        try:
            with transaction.atomic():
                if Site.objects.filter(name=data["target"]).update(shape=value) != 1:
                    raise AssertionError("Unexpected update count")
                if command == "conflict":
                    Site.objects.create(id=data["sites"][0]["id"], name="Collision", shape=value)
        except IntegrityError as exc:
            if command != "conflict" or exc.__cause__.sqlite_errorcode != sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY:
                raise
            return [["rejected", "duplicate primary key"]]
        if command == "conflict":
            raise AssertionError("Duplicate key accepted")
    elif command != "read":
        raise ValueError(command)
    region = GEOSGeometry(data["area"])
    rows = [["site", str(site.id), site.name, site.shape.hexewkb.decode().upper()]
            for site in Site.objects.order_by("id")]
    for op in ("within", "intersects", "touches", "disjoint"):
        names = Site.objects.filter(**{"shape__" + op: region}).order_by("name").values_list("name", flat=True)
        rows.append([op, *names])
    return rows


if __name__ == "__main__":
    print(json.dumps(main()))
