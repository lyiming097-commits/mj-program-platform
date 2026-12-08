"""Read the labelled monetary columns of domestic air itineraries."""
from decimal import Decimal
import re
from statistics import median
import unicodedata


LABELS = re.compile(r"不含税金额|价税合计|发票金额|总金额|燃油附加费|民航发展基金|其他税费|增值税税率|增值税税额|增值税额|保险费|票价|税额|合计")
TOTAL_LABELS = {"合计", "价税合计", "发票金额", "总金额"}
TAX_LABELS = {"增值税额", "税额"}
COMPONENTS = ("票价", "燃油附加费", "增值税额", "民航发展基金", "其他税费")
MONEY = re.compile(r"(?:CNY|RMB|人民币|[￥¥])?\s*(-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?)\s*元?", re.IGNORECASE)
FOREIGN_MONEY = re.compile(r"(?:USD|EUR|HKD|JPY|GBP|AUD|CAD|SGD|KRW|TWD|CHF|THB|[＄$€£])\s*-?\d", re.IGNORECASE)


def _compact(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value))


def _money(value):
    match = MONEY.fullmatch(value.strip(" :：|"))
    return Decimal(match.group(1).replace(",", "")) if match else None


def _canonical_label(value):
    return "增值税额" if value == "增值税税额" else value


def air_amount_labels_from_tokens(tokens):
    """Attach explicit labels using column positions, even if a cell is blank.

    Only an air-ticket monetary header band qualifies. Character positions handle
    PDF glyph tokens and OCR boxes containing several headings. Values are never
    shifted left to fill an unreadable neighbouring column.
    """
    if not tokens or not re.search(r"航空运输|客票行程单|航班", _compact("".join(t["text"] for t in tokens))):
        return ""
    height = median(t["height"] for t in tokens if t["height"] > 0)
    result = []
    for anchor in tokens:
        if "票价" not in _compact(anchor["text"]) and _compact(anchor["text"]) != "票":
            continue
        band = [t for t in tokens if abs(t["y"] - anchor["y"]) <= height * 1.6
                and re.search(r"[\u4e00-\u9fff]", t["text"])]
        glyphs = []
        for token in sorted(band, key=lambda t: (t["x"], t["top"])):
            text = unicodedata.normalize("NFKC", token["text"])
            for index, char in enumerate(text):
                if not char.isspace() and char not in "|:：":
                    glyphs.append((char, token["x"] + token["width"] * index / len(text),
                                   token["x"] + token["width"] * (index + 1) / len(text), token["bottom"]))
        headings = []
        claimed = set()
        for match in LABELS.finditer("".join(g[0] for g in glyphs)):
            span = glyphs[match.start():match.end()]
            claimed.update(range(match.start(), match.end()))
            headings.append({"label": _canonical_label(match.group()), "x": min(g[1] for g in span),
                             "right": max(g[2] for g in span), "bottom": max(g[3] for g in span)})
        names = [h["label"] for h in headings]
        if (len(names) != len(set(names)) or not {"票价", "合计"}.issubset(names)
                or not {"增值税额", "税额", "民航发展基金"}.intersection(names)):
            continue
        # Thin coloured labels can OCR poorly (e.g. the fuel heading). Retain
        # their positions as unnamed boundaries instead of dropping the entire
        # band or shifting neighbouring amounts. Never invent their label/value.
        unknown = []
        for index, glyph in enumerate(glyphs):
            if index in claimed or glyph[3] > anchor["bottom"] + height * .6:
                if unknown:
                    headings.append({"label": None, "x": min(g[1] for g in unknown),
                                     "right": max(g[2] for g in unknown), "bottom": max(g[3] for g in unknown)})
                    unknown = []
                continue
            if unknown and glyph[1] - unknown[-1][2] > height * .9:
                headings.append({"label": None, "x": min(g[1] for g in unknown),
                                 "right": max(g[2] for g in unknown), "bottom": max(g[3] for g in unknown)})
                unknown = []
            unknown.append(glyph)
        if unknown:
            headings.append({"label": None, "x": min(g[1] for g in unknown),
                             "right": max(g[2] for g in unknown), "bottom": max(g[3] for g in unknown)})
        headings.sort(key=lambda h: h["x"])
        bottom = max(h["bottom"] for h in headings)
        # Printed headings sit at each cell's left edge while values may be
        # aligned to its right edge. Header midpoints cut those amounts into the
        # following column. Bound cells by heading starts and use only the first
        # numeric row below the header, never the insurance row beneath it.
        below = [t for t in tokens if t["x"] >= headings[0]["x"] - height * .4
                 and bottom < t["y"] <= bottom + height * 3
                 and re.fullmatch(r"(?:CNY|RMB|人民币|[￥¥]|-?[\d,.]+\s*%?|(?:CNY|RMB|[￥¥])\s*-?[\d,.]+)",
                                  t["text"].strip(), re.IGNORECASE)]
        if not below:
            continue
        row_y = min(t["y"] for t in below)
        row = [t for t in below if abs(t["y"] - row_y) <= min(t["height"], height) * .6]
        for index, heading in enumerate(headings):
            if heading["label"] is None:
                continue
            left = heading["x"] - height * .1
            right = headings[index + 1]["x"] - height * .1 if index + 1 < len(headings) else max(t["right"] for t in row) + height
            cell = [t for t in row if left <= (t["x"] + t["right"]) / 2 < right]
            value = " ".join(t["text"] for t in sorted(cell, key=lambda t: (t["y"], t["x"])))
            if _money(value) is not None or FOREIGN_MONEY.search(value) or (heading["label"] == "增值税税率" and re.fullmatch(r"\s*\d+(?:\.\d+)?\s*%", value)):
                result.append(f'{heading["label"]}：{value}')
        break
    return "\n".join(result)


def parse_air_amounts(text, *, evidence=None):
    candidates = {}
    foreign = False

    def collect(label, value):
        nonlocal foreign
        if FOREIGN_MONEY.search(value):
            foreign = True
        amount = _money(value)
        if amount is not None:
            candidates.setdefault(_canonical_label(label), set()).add(amount)

    matches = list(LABELS.finditer(text))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        tail = text[match.end():end].strip(" :：|\n")
        lines = tail.splitlines()
        if lines:
            value = lines[0]
            if re.fullmatch(r"CNY|RMB|人民币|[￥¥]", value.strip(), re.IGNORECASE) and len(lines) > 1:
                value += lines[1]
            collect(match.group(), value)

    # Reading-order fallback for an intact header/value row. Require exactly one
    # value (or rate) per heading; missing cells must use coordinates instead.
    lines = text.splitlines()
    for index, line in enumerate(lines[:-1]):
        headers = list(LABELS.finditer(line))
        names = [h.group() for h in headers]
        remaining = LABELS.sub("", line).strip(" :：|")
        if remaining or not {"票价", "燃油附加费", "合计"}.issubset(names):
            continue
        values = re.findall(r"(?:[A-Z]{3}|人民币|[￥¥$€£])?\s*-?[\d,]+(?:\.\d+)?\s*(?:%|元)?", lines[index + 1], re.IGNORECASE)
        remainder = re.sub(r"(?:[A-Z]{3}|人民币|[￥¥$€£])?\s*-?[\d,]+(?:\.\d+)?\s*(?:%|元)?", "", lines[index + 1], flags=re.IGNORECASE).strip(" |")
        if not remainder and len(values) == len(names):
            for label, value in zip(names, values):
                collect(label, value)

    warnings = []
    if foreign:
        return None, None, None, ["航空行程单包含外币金额，请按实际人民币报销凭证核对，未自动填写金额"]

    def unique(labels):
        values = set().union(*(candidates.get(label, set()) for label in labels))
        if len(values) > 1:
            warnings.append("航空行程单同一金额字段存在冲突，已停止自动填写金额，请对照原票核对")
        return next(iter(values)) if len(values) == 1 else None

    total = unique(TOTAL_LABELS)
    tax = unique(TAX_LABELS)
    net = unique({"不含税金额"})
    # The VAT base excludes the development fund. The App's generic net field
    # stores total minus printed VAT, including that fund; never infer VAT at 9%.
    components = [unique({label} if label != "增值税额" else TAX_LABELS) for label in COMPONENTS]
    parts = dict(zip(COMPONENTS, components))
    # “其他税费” is optional on domestic electronic itineraries. If the line
    # is not printed, treat it as zero; a printed but unreadable line remains
    # incomplete and must not be guessed.
    other_tax_listed = bool(re.search(r"其他\s*税费", text))
    core_component_names = ("票价", "燃油附加费", "增值税额", "民航发展基金")
    if total is not None and all(parts[name] is not None for name in core_component_names) and (not other_tax_listed or parts["其他税费"] is not None):
        component_total = sum(parts[name] for name in core_component_names)
        if parts["其他税费"] is not None:
            component_total += parts["其他税费"]
        if abs(total - component_total) > Decimal("0.05"):
            warnings.append("航空行程单票价、燃油附加费、税额和其他费用之和与合计不一致，已停止自动填写金额，请核对")
    if total is not None and tax is not None:
        if tax > total and total >= 0:
            warnings.append("航空行程单税额超过合计，已停止自动填写金额，请核对")
        elif net is not None and abs(net + tax - total) > Decimal("0.05"):
            warnings.append("航空行程单未税金额与税额之和不等于合计，已停止自动填写金额，请核对")
        else:
            net = total - tax
    if warnings:
        return None, None, None, list(dict.fromkeys(warnings))
    if evidence is not None:
        evidence_names = ("票价", "燃油附加费", "民航发展基金")
        if all(parts[name] is not None and parts[name] >= 0 for name in evidence_names) and (not other_tax_listed or parts["其他税费"] is not None and parts["其他税费"] >= 0):
            other_tax = parts["其他税费"] if parts["其他税费"] is not None else Decimal("0")
            evidence.update(airTaxableNet=str(parts["票价"] + parts["燃油附加费"]), airNonTaxable=str(parts["民航发展基金"] + other_tax))
    return tuple(float(value) if value is not None else None for value in (total, net, tax)) + (warnings,)
