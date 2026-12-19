"""One-time local setup: create the limited DB user + database, and write .env.

Run it YOURSELF in a terminal (it asks for a password, hidden as you type):

    .venv\\Scripts\\python scripts\\setup_local_db.py

What it does
1. Asks for the `postgres` superuser password (used once, never stored or shown).
2. Creates the login role `olist_app` (no superuser / create-db / create-role
   rights) with a strong random password, or resets that password if the role
   already exists.
3. Creates the database `olist` owned by `olist_app` (skipped if it exists).
4. Writes .env with the connection settings. Refuses to overwrite an existing .env.

The olist_app password only ever lives in .env (git-ignored). You don't need to
know it; if you lose .env, delete nothing, just run this script again.
"""

from __future__ import annotations

import getpass
import secrets
import sys
from pathlib import Path

import psycopg2
from psycopg2 import sql

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"
HOST, PORT = "localhost", 5432
APP_USER, APP_DB = "olist_app", "olist"


def main() -> int:
    if ENV_PATH.exists():
        print(".env already exists - not touching it. Delete it first if you "
              "really want to recreate it.")
        return 1

    admin_password = getpass.getpass("Password for the 'postgres' superuser (hidden): ")
    if not admin_password:
        print("No password entered; stopping.")
        return 1

    # 32 random bytes, URL-safe characters: strong and safe inside .env.
    app_password = secrets.token_urlsafe(32)

    try:
        conn = psycopg2.connect(host=HOST, port=PORT, dbname="postgres",
                                user="postgres", password=admin_password,
                                connect_timeout=10)
    except psycopg2.OperationalError:
        # Don't echo the driver message: keep output simple and secret-free.
        print("Could not log in as 'postgres'. Check the password and that "
              "PostgreSQL is running, then try again.")
        return 1

    conn.autocommit = True  # CREATE DATABASE can't run inside a transaction
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (APP_USER,))
            role_exists = cur.fetchone() is not None
            # sql.Identifier quotes the name; the password goes in as a
            # parameter, so it is escaped properly and never string-built.
            verb = "ALTER" if role_exists else "CREATE"
            cur.execute(
                sql.SQL(verb + " ROLE {} WITH LOGIN NOSUPERUSER NOCREATEDB "
                        "NOCREATEROLE PASSWORD %s").format(sql.Identifier(APP_USER)),
                (app_password,),
            )
            print(f"Role '{APP_USER}' {'updated (new password)' if role_exists else 'created'}.")

            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (APP_DB,))
            if cur.fetchone() is None:
                cur.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(
                    sql.Identifier(APP_DB), sql.Identifier(APP_USER)))
                print(f"Database '{APP_DB}' created, owned by '{APP_USER}'.")
            else:
                cur.execute(sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
                    sql.Identifier(APP_DB), sql.Identifier(APP_USER)))
                print(f"Database '{APP_DB}' already existed; owner set to '{APP_USER}'.")
    finally:
        conn.close()

    ENV_PATH.write_text(
        "# Local dev settings - created by scripts/setup_local_db.py. Never commit.\n"
        f"PGHOST={HOST}\nPGPORT={PORT}\nPGDATABASE={APP_DB}\n"
        f"PGUSER={APP_USER}\nPGPASSWORD={app_password}\n",
        encoding="utf-8",
    )
    print(".env written. Done - go back to Claude and say 'continue'.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
