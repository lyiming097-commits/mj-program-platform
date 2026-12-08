"""Evidence-based VAT calculations. Policy references: docs/invoice-tax-rules-20261113.md."""
from decimal import Decimal, ROUND_HALF_UP
import re
from .expense_categories import FARE_FORMULA_EXCLUSIONS

ROAD_WATER = "公路、水路实名客票"
BRIDGE_TOLL = "桥、闸通行费发票"
AIR = "航空运输电子客票"
VAT_TYPES = {"增值税专用发票", "增值税电子普通发票", "通行费电子普通发票"}
NEW_TYPES = {ROAD_WATER, BRIDGE_TOLL}
OTHER_AUTO_SOURCES = {"vat_rate_formula", "air_net_formula", "road_water_formula", "bridge_toll_formula"}
RATES = {"0", "1", "1.5", "2", "3", "5", "6", "9", "13"}


def _amount(value):
    if isinstance(value, bool) or value is None:
        return ""
    text = str(value)
    if not re.fullmatch(r"\d{1,10}(?:\.\d{1,2})?", text):
        return ""
    return format(Decimal(text).quantize(Decimal(".01")), "f")


def normalize_other_tax(value):
    value = value if isinstance(value, dict) else {}
    rate = str(value.get("rate", ""))
    return {
        "invoiceType": value.get("invoiceType") if isinstance(value.get("invoiceType"), str) and value.get("invoiceType") in VAT_TYPES | NEW_TYPES | {AIR} else "",
        "rate": rate if rate in RATES | {"mixed", "exempt", "non_taxable"} else "",
        "rateSource": value.get("rateSource") if isinstance(value.get("rateSource"), str) and value.get("rateSource") in {"printed", "manual"} else "",
        **{key: value.get(key) is True for key in ("domesticBusinessConfirmed", "namedPassengerConfirmed", "bridgeTollConfirmed", "airElectronicConfirmed")},
        **{key: _amount(value.get(key)) for key in ("airTaxableNet", "airNonTaxable")},
    }


def other_formula(invoice_type, category, gross, meta, *, description=""):
    """Return (tax, source), or None when evidence is missing or contradictory."""
    other = normalize_other_tax(meta.get("otherTax"))
    if (other["invoiceType"] != invoice_type or gross is None or gross <= 0 or meta.get("formulaBlocked")
            or re.search(r"红字|负数|退票|退款|作废", description)):
        return None
    rate, source = other["rate"], "vat_rate_formula"
    if invoice_type in VAT_TYPES:
        if rate not in RATES | {"exempt", "non_taxable"} or not other["rateSource"]:
            return None
        tax = Decimal(0) if rate in {"exempt", "non_taxable"} else gross * Decimal(rate) / (100 + Decimal(rate))
    else:
        if category in FARE_FORMULA_EXCLUSIONS:
            return None
        if invoice_type == ROAD_WATER:
            if rate not in {"", "3"} or not (other["domesticBusinessConfirmed"] and other["namedPassengerConfirmed"]
                    and meta.get("travelDate", "") >= "2019-04-01"):
                return None
            tax, source = gross * 3 / 103, "road_water_formula"
        elif invoice_type == BRIDGE_TOLL:
            if rate not in {"", "5"} or not other["bridgeTollConfirmed"]:
                return None
            tax, source = gross * 5 / 105, "bridge_toll_formula"
        elif invoice_type == AIR:
            # Digital itineraries list net fare and fuel. The development fund
            # and other non-VAT charges are excluded, never taxed at 9%.
            if not (other["domesticBusinessConfirmed"] and other["airElectronicConfirmed"]
                    and other["airTaxableNet"] and other["airNonTaxable"] and rate in {"", "9"}):
                return None
            base, excluded = Decimal(other["airTaxableNet"]), Decimal(other["airNonTaxable"])
            tax, source = (base * Decimal(".09")).quantize(Decimal(".01"), rounding=ROUND_HALF_UP), "air_net_formula"
            if base <= 0 or abs(base + tax + excluded - gross) > Decimal(".05"):
                return None
        else:
            return None
    return tax.quantize(Decimal(".01"), rounding=ROUND_HALF_UP), source
