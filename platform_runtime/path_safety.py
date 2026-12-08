from __future__ import annotations


WINDOWS_RESERVED_FILE_STEMS = frozenset(
    {
        "aux",
        "con",
        "nul",
        "prn",
        *(f"com{number}" for number in range(1, 10)),
        *(f"lpt{number}" for number in range(1, 10)),
    }
)


def portable_component_problem(name: str) -> str | None:
    if ":" in name:
        return "must not contain ':'"
    if name.endswith((" ", ".")):
        return "must not end with a space or dot"
    stem = name.split(".", 1)[0].casefold()
    if stem in WINDOWS_RESERVED_FILE_STEMS:
        return "uses a Windows reserved device name"
    return None
