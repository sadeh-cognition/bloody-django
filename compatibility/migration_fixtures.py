"""Shared schema operation encoding for pinned Django migration fixtures."""

import copy
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(sys.argv[1]) / 'tests'))
from django.conf import settings

settings.configure(
    INSTALLED_APPS=["django.contrib.auth", "django.contrib.contenttypes", "migrations"],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
)
import django

django.setup()


from django.db import models
from django.db.migrations.serializer import serializer_factory


def q(value):
    return json.dumps(str(value), ensure_ascii=False)


def serialize(value):
    return serializer_factory(value).serialize()[0]


def seq(items):
    return "[" + ", ".join(items) + "]"


def record(typename, **kwargs):
    parts = [f"{k}: {v}" for k, v in kwargs.items() if v is not None]
    return typename + " { " + ", ".join(parts) + " }" if parts else None


def field(name, f, temporary=False):
    # The noninteractive questioner returns None for a missing one-time
    # value. Its absence is represented by preserve_default=False.
    if temporary and f.default is None:
        f = copy.copy(f)
        f.default = models.NOT_PROVIDED
    kind = ".Text"
    if isinstance(f, models.IntegerField):
        kind = ".Integer"
    if f.remote_field:
        kind = ".Foreign(" + q(f.remote_field.model) + ")"
    column = record("Field", name=q(name), kind=kind, max_length=f.max_length, nullable="true" if f.null else None,
                    default_value=f".Some({q(f.default)})" if f.has_default() else None)
    through = getattr(f.remote_field, "through", None)
    return record("MigrationField", column=column, field_type=q(type(f).__name__),
                  blank="true" if f.blank else None, db_default="true" if f.has_db_default() else None,
                  attributes=q(serialize(f)), through=q(through) if through else None,
                  db_column=q(f.db_column) if f.db_column else None)


def key(k):
    return record("MigrationKeySpec", name=q(k.name), fields=seq(map(q, k.fields)) if getattr(k, "fields", ()) else None,
                  expression=q(serialize(k.expressions)) if getattr(k, "expressions", ()) else None,
                  condition=q(serialize(k.condition)) if k.condition is not None else None,
                  code=q(k.violation_error_code) if getattr(k, "violation_error_code", None) else None,
                  message=q(k.violation_error_message) if hasattr(k, "violation_error_message") else None,
                  unique="true" if isinstance(k, models.UniqueConstraint) else None)


def options(op):
    opts = dict(getattr(op, "options", {}))
    args = {}
    for src, dst in (("table", "table"), ("table_comment", "table_comment"),
                     ("order_with_respect_to", "order_field"), ("unique_together", "together"),
                     ("index_together", "index_together")):
        attr = "db_" + src if src.startswith("table") else src
        value = opts.pop(attr, getattr(op, src, None))
        if value:
            args[dst] = seq(seq(map(q, x)) for x in sorted(value)) if src.endswith("together") else q(value)
    for name, singular in (("indexes", "index"), ("constraints", "constraint")):
        values = [getattr(op, singular)] if hasattr(op, singular) else opts.pop(name, [])
        if values:
            args[name] = seq(map(key, values))
    if opts:
        args["metadata"] = seq(f"({q(k)},{q(v)})" for k, v in sorted(opts.items()))
    if getattr(op, "managers", []):
        args["managers"] = seq(f"({q(k)},{q(serialize(v))})" for k, v in op.managers)
    if getattr(op, "bases", (models.Model,)) != (models.Model,):
        args["bases"] = seq(q(x if isinstance(x, str) else x._meta.label) for x in op.bases)
    return record("MigrationOptions", **args)


def change(op):
    kind = type(op).__name__
    if kind in ("RunPython", "Operation"):
        return record("SchemaChange", kind=".Elidable" if op.elidable else ".Barrier", model='""')
    model = op.model_name if hasattr(op, "model_name") else op.name
    name = None
    if hasattr(op, "model_name"):
        name = getattr(op, "name", None) or getattr(op, "old_name", None)
        if hasattr(op, "constraint"):
            name = op.constraint.name
        if hasattr(op, "index"):
            name = op.index.name
    fields = getattr(op, "fields", [])
    if getattr(op, "field", None) is not None:
        fields = [(op.name, op.field)]
    return record("SchemaChange", kind="." + kind, model=q(model), name=q(name) if name else None,
                  target=q(op.new_name) if hasattr(op, "new_name") else None,
                  fields=seq(field(k, f, not getattr(op, "preserve_default", True)) for k, f in fields) if fields else None, options=options(op),
                  old_fields=seq(map(q, op.old_fields)) if getattr(op, "old_fields", None) else None,
                  preserve_default=None if getattr(op, "preserve_default", True) else "false")


def changes(operations):
    if not operations:
        return "[]"
    return "[\n        " + ",\n        ".join(map(change, operations)) + "\n    ]"
