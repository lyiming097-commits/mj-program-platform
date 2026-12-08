"""Content guards for conversions whose position is separately versioned.

Legacy callers keep the strict workspace revision check. New callers provide
the exact selected content identities and versions; unrelated writes may then
advance the workspace without invalidating these positions. Conversion keeps
existing parent/child relationships, including other occurrences, in place.
"""
from .task_permissions import TaskDomainError


def conversion_versions(payload):
    if "taskVersions" not in payload:
        return None
    values = payload["taskVersions"]
    if not isinstance(values, dict) or len(values) > 100:
        raise TaskDomainError("无效的转换任务版本", code="INVALID_CONVERSION_VERSIONS")
    result = {}
    for key, value in values.items():
        if (not isinstance(key, str) or len(key) > 20 or not key.isascii() or not key.isdigit()
                or str(int(key)) != key or int(key) <= 0
                or isinstance(value, bool) or not isinstance(value, (str, int))
                or len(str(value)) > 20 or not str(value).isascii() or not str(value).isdigit() or int(value) <= 0):
            raise TaskDomainError("无效的转换任务版本", code="INVALID_CONVERSION_VERSIONS")
        result[int(key)] = int(value)
    return result


def check_conversion_versions(expected, tasks):
    if expected is None:
        return
    actual = {task.pk: task.version for task in tasks}
    if set(expected) != set(actual):
        raise TaskDomainError("选中节点关联的内容已变化，请重新核对", code="CONVERSION_TARGET_CONFLICT", status=409)
    if any(expected[pk] != version for pk, version in actual.items()):
        raise TaskDomainError("选中任务内容已变化，请重新核对", code="TASK_VERSION_CONFLICT", status=409)
