"""Explicit journey dates from text and labelled date/time table columns."""
from datetime import date
import re
import unicodedata


DATE_PATTERN = r"(2\s*0\s*\d\s*\d)\s*[年./\-]\s*(\d(?:\s*\d)?)\s*[月./\-]\s*(\d(?:\s*\d)?)(?![\d.])\s*日?"
TIME_PATTERN = r"(?:[01]?\d|2[0-3])\s*[:：]\s*[0-5]\d(?:\s*[:：]\s*[0-5]\d)?"
TRAVEL_DATE_LABEL = r"(?:乘\s*[车机船]|[发开]\s*车|出\s*[行发]|起\s*飞|[启起开]\s*航|开\s*船|航\s*班|行\s*程|上\s*车)\s*(?:日\s*期|时\s*间)"
# A bare train-ticket “开” may end the line before “票价”; only exclude
# same-line issue/opening words here, without consuming the next OCR row.
DEPARTURE_SUFFIX = r"(?:[发开]\s*车|出\s*发|起\s*飞|[启起开]\s*航|开\s*船|开(?![ \t]*[票具始]))"
DATE_TIME_PATTERN = rf"{DATE_PATTERN}(?:[ \t|]*{TIME_PATTERN})?"
DATE_RANGE_PATTERN = rf"{DATE_TIME_PATTERN}(?:[ \t]*(?:至|到|[~～—–-])[ \t]*{DATE_TIME_PATTERN})?"


def normalize_travel_text(text):
    text = unicodedata.normalize("NFKC", str(text or "")).replace("丨", "|")
    # Some OCR boxes join ISO dates and times: 2026-10-1210:43. Repair only a
    # complete two-digit day followed by a valid clock time, within travel parsing.
    return re.sub(rf"(?<!\d)(20\d{{2}}[-/.]\d{{1,2}}[-/.]\d{{2}})(?={TIME_PATTERN}(?!\d))", r"\1 ", text)


def parse_travel_date(text):
    text = normalize_travel_text(text)
    values = [match.group("value") for match in re.finditer(
        rf"{TRAVEL_DATE_LABEL}[：:\s|]*(?P<value>{DATE_RANGE_PATTERN})", text
    )]
    values += [match.group("value") for match in re.finditer(
        rf"(?:^|\n)[ \t]*(?P<value>{DATE_PATTERN})(?:[\s|]*{TIME_PATTERN})?[\s|]*{DEPARTURE_SUFFIX}", text
    )]
    dates = set()
    for value in values:
        for match in re.finditer(DATE_PATTERN, value):
            try:
                dates.add(date(*(int(re.sub(r"\s+", "", part)) for part in match.groups())).isoformat())
            except ValueError:
                return ""
    return dates.pop() if len(dates) == 1 else ""


def travel_date_labels_from_tokens(tokens):
    """Read date cells under a journey header, excluding neighbouring columns.

    Keep every row's evidence so different days remain ambiguous to the parser.
    A generic date header must belong to a flight schedule.
    """
    labels = []
    for header in tokens:
        label = header["text"].strip(" :：")
        generic_date = re.fullmatch(r"日\s*期", label) is not None
        if not generic_date and not re.fullmatch(TRAVEL_DATE_LABEL, label):
            continue
        peers = [token for token in tokens if abs(token["y"] - header["y"]) <= min(token["height"], header["height"]) * .6]
        if generic_date:
            has_flight_number = any(
                token["right"] <= header["x"]
                and re.fullmatch(r"航\s*班(?:\s*号(?:\s*码)?)?", token["text"].strip(" :："))
                for token in peers
            )
            has_time = any(
                token["x"] >= header["right"]
                and re.fullmatch(r"时\s*间", token["text"].strip(" :："))
                for token in peers
            )
            if not (has_flight_number and has_time):
                continue
        elif not any(re.fullmatch(r"出\s*发\s*[地港]|到\s*达\s*[地港]|起\s*点|终\s*点|城\s*市|车\s*型|车\s*次|航\s*[班次]|船\s*名", token["text"].strip()) for token in peers):
            continue
        center = (header["x"] + header["right"]) / 2
        centers = [(token["x"] + token["right"]) / 2 for token in peers]
        left = max((value for value in centers if value < center), default=header["x"] - header["width"] * 2)
        right = min((value for value in centers if value > center), default=header["right"] + header["width"] * 2)
        left, right = (left + center) / 2, (right + center) / 2
        stop = min((token["top"] for token in tokens
                    if token["top"] >= header["bottom"] and re.match(
                        r"价税合计|合计|备注|开票日期|填开日期|申请时间|订单日期|开票人|收款人|复核",
                        re.sub(r"\s+", "", token["text"]))), default=float("inf"))
        column = [token for token in tokens if header["y"] + header["height"] * .6 < token["y"] < stop
                  and left < (token["x"] + token["right"]) / 2 < right]
        rows = []
        for token in sorted(column, key=lambda value: (value["y"], value["x"])):
            if rows and abs(rows[-1][0]["y"] - token["y"]) <= min(rows[-1][0]["height"], token["height"]) * .6:
                rows[-1].append(token)
            else:
                rows.append([token])
        for row in rows:
            value = normalize_travel_text(" ".join(token["text"] for token in sorted(row, key=lambda value: value["x"])))
            if re.fullmatch(DATE_RANGE_PATTERN, value.strip()):
                labels.append(f"出行日期：{value.strip()}")
    return "\n".join(labels)
