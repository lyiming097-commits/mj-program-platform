"""Department field values retain an Auth ID and a historical display snapshot."""
from .errors import HTTPException
from .organization import department_id, organization_snapshot
import json


def department_directory():
    departments, _employees, revision = organization_snapshot()
    by_id = {department_id(row): row for row in departments}

    def path(row):
        if row.get('departmentPathText'):
            return row['departmentPathText']
        names, visited = [], set()
        while row and department_id(row) not in visited:
            visited.add(department_id(row))
            names.append(row.get('name') or department_id(row))
            row = by_id.get(str(row.get('parentDeptId', '')))
        return ' / '.join(reversed(names))

    return {'orgRevision': revision, 'items': [{
        'deptId': department_id(row), 'name': row.get('name') or department_id(row),
        'parentDeptId': str(row.get('parentDeptId') or ''),
        'departmentPathText': path(row), 'pinyin': row.get('pinyin') or '',
        'pinyinInitials': row.get('pinyinInitials') or '',
    } for row in departments]}


def normalize_department_value(value, *, previous=None):
    # Previously typed names and the existing phone text entry remain compatible.
    if value is None or isinstance(value, str):
        if isinstance(previous, dict) and value == previous.get('name'):
            return previous
        return value
    if not isinstance(value, dict) or not isinstance(value.get('deptId'), str) or not value['deptId'].strip():
        raise HTTPException(422, '部门格式不正确，请重新选择部门')
    if value == previous:
        return previous
    row = next((row for row in department_directory()['items'] if row['deptId'] == value['deptId']), None)
    if row is None:
        raise HTTPException(422, '所选部门已不可用，请重新选择部门')
    return {key: row[key] for key in ('deptId', 'name', 'departmentPathText')}


def normalize_record_departments(form_id, values, record_id=None):
    from .models import Form, Submission
    form = Form.objects.filter(pk=form_id).first()
    fields = json.loads(form.schema_json).get('fields', []) if form else []
    previous = Submission.objects.filter(pk=record_id, form_id=form_id).first() if record_id else None
    saved = json.loads(previous.values_json) if previous else {}
    for field in fields:
        if field.get('type') == 'department' and field['id'] in values:
            values[field['id']] = normalize_department_value(values[field['id']], previous=saved.get(field['id']))


def is_department_reference(value):
    return isinstance(value, dict) and isinstance(value.get('deptId'), str) and isinstance(value.get('name'), str)


def legacy_department_payload(value):
    """Older browser tabs still receive printable names while new clients opt in."""
    if isinstance(value, list):
        return [legacy_department_payload(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        if key == 'values' and isinstance(item, dict):
            result[key] = {field: selected['name'] if is_department_reference(selected) else selected for field, selected in item.items()}
        elif key in {'defaultValue', 'value'} and is_department_reference(item):
            result[key] = item['name']
        else:
            result[key] = legacy_department_payload(item)
    return result


def preserve_department_references(previous, current):
    """An unchanged legacy label keeps its already-bound ID; no name lookup."""
    if is_department_reference(previous) and current == previous['name']:
        return previous
    if isinstance(previous, dict) and isinstance(current, dict):
        return {key: preserve_department_references(previous.get(key), value) for key, value in current.items()}
    if isinstance(previous, list) and isinstance(current, list):
        by_id = {item['id']: item for item in previous if isinstance(item, dict) and 'id' in item}
        return [preserve_department_references(by_id.get(item.get('id')), item) if isinstance(item, dict) else item for item in current]
    return current
