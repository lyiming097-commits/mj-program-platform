"""Defaults only for new projects; reads and updates preserve explicit choices."""

PROJECT_CYCLES = ("长周期", "短周期")
DEFAULT_PROJECT_CYCLES = {
    "硬件新品开发": "长周期",
    "软件新品开发": "长周期",
    "硬件优化修复": "短周期",
    "软件需求迭代": "短周期",
    "软件缺陷修复": "短周期",
}


def default_project_cycle(project_type):
    return DEFAULT_PROJECT_CYCLES.get(project_type, "")


def project_extension_with_default_cycle(project_type, extension=None):
    if extension is not None and not isinstance(extension, dict):
        return extension
    result = dict(extension or {})
    default = default_project_cycle(project_type)
    if default and "cycle" not in result:
        result["cycle"] = default
    return result
