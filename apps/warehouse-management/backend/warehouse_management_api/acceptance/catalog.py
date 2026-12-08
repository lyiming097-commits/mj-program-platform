import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

MARKER = "warehouse-acceptance-v1"


def prototype_data():
    return json.loads((Path(__file__).parent / "fixtures" / "prototype.json").read_text(encoding="utf-8"))


def operation_key(name):
    return uuid5(NAMESPACE_URL, f"{MARKER}:{name}")
