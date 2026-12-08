"""Audited mutations shared by the explicit prototype repair commands."""
from types import SimpleNamespace

from ..audit.services import log
from ..shared.services import touch

DATASET = "procurement-development-v1"
ACTOR = SimpleNamespace(user_id=DATASET, actor_user_id=DATASET, is_proxy=False)


def change(row, values):
    before = {key: getattr(row, key) for key in values}
    if all(before[key] == value for key, value in values.items()):
        return False
    for key, value in values.items():
        setattr(row, key, value)
    touch(row, ACTOR)
    log(ACTOR, row, "development_data_repair", {"dataset": DATASET, "before": before, "after": values})
    return True
