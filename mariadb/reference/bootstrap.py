"""Initialize the default catalog on the temporary server and verify isolation."""
import sys
import time
import MySQLdb


def main(user, socket):
    for attempt in range(100):
        try:
            conn = MySQLdb.connect(user=user, unix_socket=socket, connect_timeout=3)
        except MySQLdb.OperationalError as exc:
            if exc.args[0] != 2002 or attempt == 99:
                raise
            time.sleep(0.1)
        else:
            break
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT VERSION(),@@skip_networking,@@local_infile,@@socket")
            version, offline, uploads, actual = cursor.fetchone()
            if offline != 1 or uploads != 0 or actual != socket:
                raise RuntimeError("Unexpected server configuration")
            print(version, offline, uploads, sep="\t")
            cursor.execute("CREATE DATABASE briar_tz CHARACTER SET utf8mb4")
    finally:
        conn.close()


if __name__ == "__main__":
    main(*sys.argv[1:])
