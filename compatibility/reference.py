"""Django counterpart to the Blood Polls CLI. Run with an isolated test database."""

import argparse
import secrets
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

import django
from django.conf import settings
from django.core.management import call_command
from django.core.wsgi import get_wsgi_application
from django.db import connection, transaction
from django.db.migrations.executor import MigrationExecutor


class ThreadedServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True
    request_queue_size = 64


class QuietHandler(WSGIRequestHandler):
    def log_message(self, fmt, *args):
        pass


def configure(db: Path):
    settings.configure(
        SECRET_KEY=secrets.token_urlsafe(64),
        ALLOWED_HOSTS=["127.0.0.1", "localhost"],
        INSTALLED_APPS=["polls"],
        MIDDLEWARE=[
            "django.middleware.security.SecurityMiddleware",
            "django.middleware.common.CommonMiddleware",
            "django.middleware.csrf.CsrfViewMiddleware",
            "django.middleware.clickjacking.XFrameOptionsMiddleware",
        ],
        DEFAULT_AUTO_FIELD="django.db.models.AutoField",
        ROOT_URLCONF="polls.urls",
        TEMPLATES=[{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True}],
        DATABASES={
            "default": {
                "ENGINE": "django.db.backends.sqlite3",
                "NAME": db,
                "OPTIONS": {"timeout": 10},
            }
        },
        USE_TZ=True,
    )
    django.setup()


@transaction.atomic
def seed():
    # Use the model definitions from revision 1, before the description field.
    state = MigrationExecutor(connection).loader.project_state([("polls", "0001_initial")])
    question = state.apps.get_model("polls", "Question")
    choice = state.apps.get_model("polls", "Choice")
    for number in range(1, 9):
        title = "Coffee & <Tea>?" if number == 7 else f"Question {number}"
        published = 4_102_444_800 if number == 8 else 1_609_459_200 + number * 86_400
        record = question.objects.create(pk=number, question_text=title, pub_date=published)
        choice.objects.create(pk=number * 2 - 1, question=record, choice_text="Yes")
        choice.objects.create(pk=number * 2, question=record, choice_text="No")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ["migrate", "seed", "upgrade", "rollback", "serve"]:
        child = commands.add_parser(command)
        if command == "serve":
            child.add_argument("port", type=int)
        child.add_argument("database", type=Path)
    args = parser.parse_args()
    configure(args.database)
    if args.command == "serve":
        with make_server(
            "127.0.0.1",
            args.port,
            get_wsgi_application(),
            server_class=ThreadedServer,
            handler_class=QuietHandler,
        ) as server:
            server.serve_forever()
    elif args.command == "seed":
        seed()
    else:
        target = "0002" if args.command == "upgrade" else "0001"
        if args.command == "migrate":
            applied = MigrationExecutor(connection).loader.applied_migrations
            if ("polls", "0002_description") in applied:
                target = "0002"
        call_command(
            "migrate",
            "polls",
            target,
            interactive=False,
            verbosity=0,
        )


if __name__ == "__main__":
    main()
