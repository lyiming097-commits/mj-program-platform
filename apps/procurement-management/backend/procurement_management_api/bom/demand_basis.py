"""Pure demand ancestry comparison shared by holds and purchase verification."""


def demand_chain(line, by_id):
    result, seen = [], set()
    while line:
        if line.pk in seen:
            return None
        seen.add(line.pk)
        result.append((line.item_id, line.item_code, line.unit, line.model,
            line.source_level_path, line.source_type, line.quantity))
        if line.parent_line_id and line.parent_line_id not in by_id:
            return None
        line = by_id.get(line.parent_line_id)
    return tuple(result)
