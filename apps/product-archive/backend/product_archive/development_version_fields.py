"""Read-only product fields backed by the Development Management API."""

DEVELOPMENT_VERSION_KINDS = {
    "structure": "结构图纸",
    "circuit": "电路图纸",
    "firmware": "固件程序",
    "schematic": "原理图",
}
DEVELOPMENT_VERSION_FIELD_KEYS = frozenset(
    f"developmentVersions.{kind}" for kind in DEVELOPMENT_VERSION_KINDS
)
DEVELOPMENT_VERSION_FIELD_DEFINITIONS = [
    {"key": f"developmentVersions.{kind}", "label": label, "type": "versionBranch",
     "group": "生产资料", "sortOrder": 401 + index}
    for index, (kind, label) in enumerate(DEVELOPMENT_VERSION_KINDS.items())
]
