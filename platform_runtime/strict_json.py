from __future__ import annotations

import json
from typing import Any


class DuplicateJsonKeyError(ValueError):
    pass


def loads_without_duplicate_keys(value: str) -> Any:
    def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, item in pairs:
            if key in result:
                raise DuplicateJsonKeyError(f"duplicate object key: {key!r}")
            result[key] = item
        return result

    return json.loads(value, object_pairs_hook=reject_duplicate_keys)
