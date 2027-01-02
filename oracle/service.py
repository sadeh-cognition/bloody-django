"""Start only disposable Oracle databases on loopback for the comparison suite."""
from contextlib import contextmanager
import os
import re
import secrets
import subprocess
import time

IMAGE = "gvenzl/oracle-xe@sha256:7d11bf91cc359b5daa83891f94ea44043787ab589085141cc886cf43274a75d1"

FREE_IMAGE = "gvenzl/oracle-free@sha256:1ce180a64f48e4191393cc8b48a46bd2d78188f58a3eab40d81da879bfad9308"
PROFILES = {"xe": (IMAGE, "XEPDB1", "21.3.0.0.0"),
            "free": (FREE_IMAGE, "FREEPDB1", "23.26.3.0.0")}


def docker(*args, env=None, data=None, timeout=60):
    return subprocess.check_output(["docker", *args], env=env, input=data, text=True,
                                   timeout=timeout).strip()


def admin(container, sql, *, profile="xe"):
    _, database_name, _ = PROFILES[profile]
    commands = "whenever sqlerror exit failure rollback\nset heading off feedback off verify off echo off\n"
    commands += f"alter session set container={database_name};\n" + sql + "\nexit\n"
    return docker("exec", "-i", container, "sqlplus", "-s", "/", "as", "sysdba",
                  data=commands, timeout=90)


def create_user(container, name, *, profile="xe"):
    if not re.fullmatch("BRIAR[A-Z0-9]{1,14}", name):
        raise ValueError("Invalid fixture user")
    password = "B" + secrets.token_hex(14)
    admin(container, f"""
        CREATE USER {name} IDENTIFIED BY "{password}" DEFAULT TABLESPACE USERS
            TEMPORARY TABLESPACE TEMP QUOTA 384M ON USERS;
        GRANT CREATE SESSION, CREATE TABLE, CREATE VIEW, CREATE MATERIALIZED VIEW,
              CREATE PROCEDURE, CREATE TRIGGER, CREATE SEQUENCE, CREATE TYPE TO {name};
    """, profile=profile)
    return {"BRIAR_ORACLE_USER": name, "BRIAR_ORACLE_PASSWORD": password}


@contextmanager
def database(*, profile="xe"):
    image, database_name, expected_version = PROFILES[profile]
    if subprocess.run(["docker", "image", "inspect", image], stdout=subprocess.DEVNULL,
                      stderr=subprocess.DEVNULL, timeout=30).returncode:
        docker("pull", image, timeout=1800)
    container = docker("run", "--rm", "--detach", "--pull=never",
                       "--publish", "127.0.0.1::1521", "--env", "ORACLE_PASSWORD",
                       "--shm-size=1g", image,
                       env={**os.environ, "ORACLE_PASSWORD": "A1" + secrets.token_hex(13)})
    try:
        for _ in range(150):
            if "DATABASE IS READY TO USE!" in docker("logs", "--tail", "100", container):
                break
            time.sleep(2)
        else:
            raise TimeoutError("Disposable Oracle startup timed out")
        address = docker("port", container, "1521/tcp")
        if not re.fullmatch(r"127\.0\.0\.1:\d+", address):
            raise RuntimeError("Unexpected Oracle listener")
        version = admin(container, "select version_full from product_component_version "
                                   "where product like 'Oracle%Database%';", profile=profile)
        if version != expected_version:
            raise RuntimeError(f"Unexpected Oracle version {version}")
        yield container, address + "/" + database_name, version
    finally:
        docker("rm", "-f", container, timeout=90)


def schema_creator(container, user):
    """Grant only the disposable reference owner Django's test creation privileges."""
    if not re.fullmatch("BRIARREF[A-Z0-9]+", user):
        raise ValueError("Invalid reference account")
    admin(container, f"""
        GRANT CREATE USER, DROP USER, ALTER USER, CREATE TABLESPACE, DROP TABLESPACE TO {user};
        GRANT CREATE SESSION, CREATE TABLE, CREATE VIEW, CREATE MATERIALIZED VIEW,
              CREATE PROCEDURE, CREATE TRIGGER, CREATE SEQUENCE TO {user} WITH ADMIN OPTION;
    """)

def enable_extended(container):
    """Enable column collations in the fresh local PDB before any tests connect."""
    if docker("inspect", "-f", "{{.Config.Image}}", container) != IMAGE:
        raise ValueError("Unexpected Oracle image")
    script = """whenever sqlerror exit failure rollback
set echo off heading off feedback off
alter pluggable database XEPDB1 close immediate;
alter pluggable database XEPDB1 open upgrade;
alter session set container=XEPDB1;
alter system set max_string_size=extended;
@?/rdbms/admin/utl32k.sql
whenever sqlerror exit failure rollback
alter session set container=CDB$ROOT;
alter pluggable database XEPDB1 close immediate;
alter pluggable database XEPDB1 open;
alter session set container=XEPDB1;
@?/rdbms/admin/utlrp.sql
exit
"""
    docker("exec", "-i", container, "sqlplus", "-s", "/", "as", "sysdba",
           data=script, timeout=600)
    if admin(container, "select value from v$parameter where name='max_string_size';") != "EXTENDED":
        raise RuntimeError("The Oracle character column collation profile requires MAX_STRING_SIZE=EXTENDED")
