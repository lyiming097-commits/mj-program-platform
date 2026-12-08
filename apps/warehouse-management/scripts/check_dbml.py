"""Check DBML fields, company ownership and company-scoped uniqueness."""
import os
import re
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mj_backend.settings")

import django
django.setup()
from django.apps import apps
from django.db import models as django_models

text = (APP / "warehouse_management.dbml").read_text(encoding="utf-8")
tables = {}
definitions = {}
for match in re.finditer(r"^Table (\w+) \{\n(.*?)(?=^\})", text, re.M | re.S):
    fields = re.findall(r"^  (\w+) [a-z][a-z0-9_]*(?:\([^\n]*?\))? \[", match[2], re.M)
    tables[match[1]] = set(fields)
    definitions[match[1]] = match[2]
warehouse_models = [model for model in apps.get_models()
                    if model._meta.app_config.name.startswith("warehouse_management_api.")]
models = {model._meta.db_table: {field.column for field in model._meta.concrete_fields}
          for model in warehouse_models}
errors = []
for table in models.keys() | tables.keys():
    missing = models.get(table, set()) - tables.get(table, set())
    extra = tables.get(table, set()) - models.get(table, set())
    if missing or extra:
        errors.append(f"{table}: missing={sorted(missing)}, extra={sorted(extra)}")
for model in warehouse_models:
    if "company" not in {field.name for field in model._meta.fields}:
        continue
    table = model._meta.db_table
    body = definitions.get(table, "")
    company_field = model._meta.get_field("company")
    nullability = "null" if company_field.null else "not null"
    if not re.search(rf"^  company_id bigint \[{nullability}(?:,|\])", body, re.M):
        errors.append(f"{table}: company_id nullability does not match the model")
    delete_rule = "set null" if company_field.remote_field.on_delete is django_models.SET_NULL else "restrict"
    if f"Ref: {table}.company_id > warehouse_companies.id [delete: {delete_rule}]" not in text:
        errors.append(f"{table}: company foreign key is missing")
    for constraint in model._meta.constraints:
        fields = getattr(constraint, "fields", ())
        if "company" not in fields:
            continue
        columns = ", ".join(model._meta.get_field(field).column for field in fields)
        if not re.search(r"\(" + re.escape(columns) + r"\) \[unique(?:,|\])", body):
            errors.append(f"{table}: company-scoped unique ({columns}) is missing")
if errors:
    raise SystemExit("\n".join(errors))
print(f"DBML covers {len(models)} warehouse tables, all concrete fields, company foreign keys and scoped uniqueness; Django framework tables are excluded.")
