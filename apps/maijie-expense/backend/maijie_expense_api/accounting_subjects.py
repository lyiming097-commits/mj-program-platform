"""Versioned expense accounting directory, bundled with the backend image."""
import json
from pathlib import Path


_directory = json.loads(
    (Path(__file__).parent / "data" / "expenseAccountingSubjects.json").read_text(encoding="utf-8")
)
ACCOUNTING_SUBJECT_VERSION = 2
ACCOUNTING_SUBJECTS = _directory["subjects"]
ACCOUNTING_SUBJECT_DEFAULTS = _directory["defaults"]
ACCOUNTING_SUBJECT_NAMES = frozenset(ACCOUNTING_SUBJECTS)
