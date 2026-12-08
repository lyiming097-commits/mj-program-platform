import json
from pathlib import Path

from django.db import transaction

from warehouse_management_api.configuration.models import DashboardWidget, MovementListField, WarehouseParameter

DEFAULTS=json.loads((Path(__file__).parent / "defaults.json").read_text(encoding="utf-8"))
FINANCE_FIELDS=json.loads((Path(__file__).parent / "finance_fields.json").read_text(encoding="utf-8"))
DEFAULTS['movementListFields'] += FINANCE_FIELDS
MOVEMENT_SOURCES={"party","warehouse","quantity","status","source","owner","itemCount","date","priority","note"}
MOVEMENT_SOURCES.update(row['sourceKey'] for row in FINANCE_FIELDS)
AGING_RULE_NAMES = frozenset(row['name'] for row in DEFAULTS['parameters']['agingRules'])


def supported_parameter(module, name):
    return module == 'agingRules' and name in AGING_RULE_NAMES


@transaction.atomic
def seed_configuration(*, company):
    for index,row in enumerate(DEFAULTS["movementListFields"],1):
        MovementListField.objects.get_or_create(company=company,field_key=row["key"],defaults={"label":row["label"],"source_key":row["sourceKey"],"description":row["description"],"enabled":row["enabled"],"sort_order":index})
    for index,row in enumerate(DEFAULTS["dashboardMetrics"],1):
        DashboardWidget.objects.get_or_create(company=company,role_key="manager",widget_key=row["id"],defaults={"label":row["label"],"note":row["note"],"icon":row["icon"],"tone":row["tone"],"enabled":row["enabled"],"sort_order":index})
    for tab,rows in DEFAULTS["parameters"].items():
        for index,row in enumerate(rows,1):
            WarehouseParameter.objects.get_or_create(company=company,module_key=tab,name=row["name"],defaults={"scope":row["scope"],"value":row["value"],"status":row["status"],"icon":row["icon"],"is_builtin":True,"sort_order":index})
