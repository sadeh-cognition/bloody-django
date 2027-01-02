"""Load the upstream GeoDjango cities and Texas polygon into the native fixture."""
import gzip
import json
from pathlib import Path
import re


def populate(source: Path, env: dict, *, check_roundtrip=False):
    import oracledb
    from django.contrib.gis.db.backends.oracle.adapter import OracleSpatialAdapter
    from django.contrib.gis.geos import GEOSGeometry

    dsn = env["BRIAR_ORACLE_DSN"]
    username = env["BRIAR_ORACLE_USER"]
    service = "FREEPDB1" if env.get("BRIAR_ORACLE_PROFILE") == "free" else "XEPDB1"
    if not re.fullmatch(rf"127\.0\.0\.1:\d+/{service}", dsn) or not re.fullmatch("BRIAR[A-Z0-9]+", username):
        raise ValueError("Use the disposable local Oracle database")
    fixture = source / "tests/gis_tests/geoapp/fixtures/initial.json.gz"
    data = json.loads(gzip.decompress(fixture.read_bytes()))
    with oracledb.connect(user=username, password=env["BRIAR_ORACLE_PASSWORD"], dsn=dsn) as conn:
        with conn.cursor() as c:
            for table, field in (("BRIAR_COUNTRY", "MPOLY"), ("BRIAR_CITY", "POINT")):
                c.execute(f"CREATE TABLE {table} (name VARCHAR2(100) PRIMARY KEY, {field} MDSYS.SDO_GEOMETRY)")
                c.execute("""INSERT INTO USER_SDO_GEOM_METADATA VALUES (:1,:2,
                             MDSYS.SDO_DIM_ARRAY(MDSYS.SDO_DIM_ELEMENT('LONG',-180,180,0.05),
                             MDSYS.SDO_DIM_ELEMENT('LAT',-90,90,0.05)),4326)""", [table, field])
                for item in data:
                    record = item["fields"]
                    if item["model"] != "geoapp." + table[6:].lower():
                        continue
                    if field == "MPOLY" and record["name"] != "Texas":
                        continue
                    srid, wkt = record[field.lower()].split(";", 1)
                    if srid != "SRID=4326":
                        raise ValueError("Unexpected coordinate system")
                    # Normalize fixture winding as GeoDjango does before Oracle
                    # ingestion. No query or expected result is taken from Django.
                    wkt = OracleSpatialAdapter(GEOSGeometry(srid + ";" + wkt)).wkt
                    value = conn.createlob(oracledb.DB_TYPE_CLOB, wkt)
                    c.execute(f"INSERT INTO {table} VALUES (:1, MDSYS.SDO_GEOMETRY(:2,4326))",
                              [record["name"], value])
                conn.commit()
                c.execute(f"CREATE INDEX {table}_SP ON {table} ({field}) INDEXTYPE IS MDSYS.SPATIAL_INDEX")
            if check_roundtrip:
                c.execute("SELECT SDO_UTIL.TO_WKTGEOMETRY(mpoly) FROM BRIAR_COUNTRY WHERE name=:1", ["Texas"])
                value = c.fetchone()[0].read()
                if not value.startswith("MULTIPOLYGON") or len(value) <= 32767:
                    raise RuntimeError("Large Oracle Spatial WKT round trip failed")
