from collections import defaultdict
from dataclasses import dataclass
import re
import unicodedata


LEGACY_EXCEL_CRM_SOURCE_PREFIX = "opp-import-final-"


def normalize_crm_match_text(value):
    """Normalize harmless Excel/CRM spacing differences without fuzzy matching."""
    normalized = unicodedata.normalize("NFKC", str(value or ""))
    return re.sub(r"\s+", " ", normalized).strip()


def crm_opportunity_contract_number(opportunity):
    snapshot = getattr(opportunity, "crm_raw_snapshot", None)
    if not isinstance(snapshot, dict):
        return ""
    return normalize_crm_match_text(snapshot.get("contractNo"))


@dataclass(frozen=True)
class CrmOpportunityMatch:
    status: str
    opportunity: object | None
    name_candidates: tuple
    contract_candidates: tuple

    @property
    def matched(self):
        return self.opportunity is not None


def match_crm_opportunity(candidates, *, project_name="", document_number=""):
    """Match Excel project/name fields to their corresponding CRM fields only."""
    normalized_name = normalize_crm_match_text(project_name)
    normalized_document = normalize_crm_match_text(document_number)
    rows = [
        row for row in candidates
        if str(getattr(row, "source_opportunity_id", "") or "").strip()
        and not getattr(row, "is_deleted", False)
    ]
    name_matches = tuple(
        row for row in rows
        if normalized_name
        and normalize_crm_match_text(getattr(row, "name", "")) == normalized_name
    )
    contract_matches = tuple(
        row for row in rows
        if normalized_document
        and crm_opportunity_contract_number(row) == normalized_document
    )

    if name_matches and contract_matches:
        contract_ids = {row.pk for row in contract_matches}
        intersection = tuple(row for row in name_matches if row.pk in contract_ids)
        if len(intersection) == 1:
            return CrmOpportunityMatch(
                "name_and_contract", intersection[0], name_matches, contract_matches,
            )
        status = "conflict" if not intersection else "ambiguous"
        return CrmOpportunityMatch(status, None, name_matches, contract_matches)
    if len(name_matches) == 1:
        return CrmOpportunityMatch("name_only", name_matches[0], name_matches, contract_matches)
    if len(contract_matches) == 1:
        return CrmOpportunityMatch(
            "contract_only", contract_matches[0], name_matches, contract_matches,
        )
    if len(name_matches) > 1 or len(contract_matches) > 1:
        return CrmOpportunityMatch("ambiguous", None, name_matches, contract_matches)
    return CrmOpportunityMatch("unmatched", None, name_matches, contract_matches)


def is_legacy_excel_crm_source(value):
    return str(value or "").strip().startswith(LEGACY_EXCEL_CRM_SOURCE_PREFIX)


def canonical_crm_opportunity(candidates, salesperson=""):
    """Return a single CRM-backed project without guessing ambiguous matches."""
    rows = [row for row in candidates if str(getattr(row, "source_opportunity_id", "") or "").strip()]
    authoritative = [
        row for row in rows
        if not is_legacy_excel_crm_source(row.source_opportunity_id)
    ]
    owner_name = str(salesperson or "").strip()
    if len(authoritative) == 1:
        return authoritative[0]
    if owner_name and authoritative:
        owner_matches = [
            row for row in authoritative
            if getattr(row, "owner", None) is not None
            and str(row.owner.name or "").strip() == owner_name
        ]
        if len(owner_matches) == 1:
            return owner_matches[0]
    if authoritative:
        return None
    imported = [
        row for row in rows
        if is_legacy_excel_crm_source(row.source_opportunity_id)
    ]
    if not authoritative and len(imported) == 1:
        return imported[0]
    return None


def canonical_crm_opportunity_for_legacy_alias(legacy, candidates):
    """Resolve a known Excel-created duplicate only when its original is unique."""
    if legacy is None or not is_legacy_excel_crm_source(
        getattr(legacy, "source_opportunity_id", ""),
    ):
        return None
    legacy_name = str(getattr(legacy, "name", "") or "").strip()
    legacy_customer = str(getattr(legacy, "customer_name", "") or "").strip()
    exact_candidates = [
        row for row in candidates
        if str(getattr(row, "name", "") or "").strip() == legacy_name
        and str(getattr(row, "customer_name", "") or "").strip() == legacy_customer
    ]
    owner = getattr(legacy, "owner", None)
    owner_name = str(
        getattr(owner, "name", "")
        or getattr(legacy, "crm_owner_name", "")
        or ""
    ).strip()
    canonical = canonical_crm_opportunity(exact_candidates, owner_name)
    if canonical is None or is_legacy_excel_crm_source(
        getattr(canonical, "source_opportunity_id", ""),
    ):
        return None
    return canonical


def crm_row_identity(row):
    owner_key = str(row.get("ownerUserId") or "").strip()
    if not owner_key:
        owner_key = str(row.get("owner") or "").strip()
    return (
        str(row.get("name") or "").strip(),
        str(row.get("customerName") or "").strip(),
        owner_key,
    )


def suppressible_legacy_crm_source_ids(rows_by_source):
    """Find the known bad Excel CRM duplicates when one real project is unambiguous."""
    grouped = defaultdict(list)
    for source_id, row in rows_by_source.items():
        grouped[crm_row_identity(row)].append(source_id)
    suppressed = set()
    for source_ids in grouped.values():
        authoritative = [
            source_id for source_id in source_ids
            if not is_legacy_excel_crm_source(source_id)
        ]
        if len(authoritative) != 1:
            continue
        suppressed.update(
            source_id for source_id in source_ids
            if is_legacy_excel_crm_source(source_id)
        )
    return suppressed
