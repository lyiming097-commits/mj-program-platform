"""Rail receipt calculation; preserve printed/manual amounts and provenance."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import re
from .expense_categories import FARE_FORMULA_EXCLUSIONS
from .other_invoice_tax import AIR, OTHER_AUTO_SOURCES, normalize_other_tax, other_formula

INVOICE_TAX_RULES_VERSION = 4

RAIL_PAPER = "铁路纸质客票"
RAIL_ELECTRONIC = "铁路电子客票"
SOURCES = {"", "printed", "manual", "rail_formula", "rail_electronic_formula", "derived"}
SOURCES |= OTHER_AUTO_SOURCES
AUTO_SOURCES = {"rail_formula", "rail_electronic_formula", "derived"} | OTHER_AUTO_SOURCES


def normalize_tax_meta(value):
    if not isinstance(value, dict):
        value = {}
    travel_date = str(value.get("travelDate") or "")
    try:
        if date.fromisoformat(travel_date).isoformat() != travel_date:
            travel_date = ""
    except ValueError:
        travel_date = ""
    return {
        **({"otherTax": normalize_other_tax(value["otherTax"])} if isinstance(value.get("otherTax"), dict) else {}),
        "travelDate": travel_date,
        "railPaperConfirmed": value.get("railPaperConfirmed") is True,
        "formulaBlocked": value.get("formulaBlocked") is True,
        **{key: value.get(key) if isinstance(value.get(key), str) and value.get(key) in SOURCES else "" for key in ("taxSource", "netSource")},
    }


def paper_formula_eligible(invoice_type, category, gross, meta, *, requires_invoice=True, description=""):
    return (requires_invoice and invoice_type == RAIL_PAPER
            and category not in FARE_FORMULA_EXCLUSIONS
            and not re.search(r"退票|退款|红字|负数", description)
            and gross is not None and gross > 0
            and meta["railPaperConfirmed"] and not meta["formulaBlocked"]
            and "2019-04-01" <= meta["travelDate"] <= "2025-09-30")


def electronic_formula_eligible(invoice_type, category, gross, meta, *, requires_invoice=True, description=""):
    return (requires_invoice and invoice_type == RAIL_ELECTRONIC
            and category not in FARE_FORMULA_EXCLUSIONS
            and not re.search(r"退票|退款|红字|负数|免税|不征税", description)
            and gross is not None and gross > 0 and not meta["formulaBlocked"])


def reconcile_invoice_tax(*, invoice_type, category, gross, tax, net, meta, requires_invoice=True, description=""):
    """Recompute only owned values. Explicit values, zero and manual clears win."""
    meta = normalize_tax_meta(meta)
    rail = (
        paper_formula_eligible(invoice_type, category, gross, meta, requires_invoice=requires_invoice, description=description)
        or electronic_formula_eligible(invoice_type, category, gross, meta, requires_invoice=requires_invoice, description=description)
    )
    formula = None
    if rail:
        source = "rail_electronic_formula" if invoice_type == RAIL_ELECTRONIC else "rail_formula"
        formula = ((gross * Decimal(9) / Decimal(109)).quantize(Decimal(".01"), rounding=ROUND_HALF_UP), source)
    elif requires_invoice:
        formula = other_formula(invoice_type, category, gross, meta, description=description)

    use_formula = formula and (
        formula[1] == "vat_rate_formula"
        or rail and category in {"火车", "高铁票"}
        or invoice_type == AIR and category == "飞机"
    )
    # Keep an existing calculated value only when the receipt still supports it.
    # The discontinued formulas cannot fill a missing amount.
    historical = formula if formula and not use_formula else None
    if meta["taxSource"] in AUTO_SOURCES and not (historical and meta["taxSource"] == historical[1] and tax == historical[0]):
        tax, meta["taxSource"] = None, ""
    if meta["netSource"] in AUTO_SOURCES and not (historical and meta["netSource"] == historical[1] and net == gross - historical[0]):
        net, meta["netSource"] = None, ""
    if requires_invoice and gross is not None and gross > 0:
        if tax is not None and 0 <= tax <= gross and net is None and meta["netSource"] != "manual":
            net, meta["netSource"] = gross - tax, "derived"
        elif net is not None and 0 <= net <= gross and tax is None and meta["taxSource"] != "manual" and invoice_type != "航空运输电子客票":
            tax, meta["taxSource"] = gross - net, "derived"
        elif tax is None and net is None and meta["taxSource"] != "manual" and meta["netSource"] != "manual" and use_formula:
            tax, source = formula
            net = gross - tax
            meta.update(taxSource=source, netSource=source)
    return tax, net, meta
