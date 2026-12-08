"""Offline Chinese OCR and reading order for invoice tables."""
from functools import lru_cache
import math
from pathlib import Path
import re
from statistics import median
from threading import RLock

from .air_invoice_amounts import air_amount_labels_from_tokens
from .invoice_travel_dates import travel_date_labels_from_tokens
from .invoice_buyer_extraction import BUYER_LABELS, SELLER_LABELS, buyer_name_from_text, normalized_buyer_text


class InvoiceOcrEngineError(ValueError):
    pass


_engine_lock = RLock()


@lru_cache(maxsize=1)
def _engine():
    import rapidocr
    from rapidocr import RapidOCR

    models = Path(rapidocr.__file__).parent / "models"
    paths = {
        "Det.model_path": models / "PP-OCRv6_det_small.onnx",
        "Rec.model_path": models / "PP-OCRv6_rec_small.onnx",
        "Cls.model_path": models / "ch_ppocr_mobile_v2.0_cls_mobile.onnx",
    }
    if any(not path.is_file() for path in paths.values()):
        raise InvoiceOcrEngineError("本地票据识别模型不完整，请联系管理员")
    return RapidOCR(params={
        **{name: str(path) for name, path in paths.items()},
        "Global.log_level": "error",
        "EngineConfig.onnxruntime.intra_op_num_threads": 2,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
    })


def _positioned_tokens(boxes, texts):
    if not texts:
        return []
    angles = [math.atan2(box[1][1] - box[0][1], box[1][0] - box[0][0])
              for box in boxes if abs(box[1][0] - box[0][0]) > 2 * abs(box[3][1] - box[0][1])]
    angles = [angle for angle in angles if abs(angle) < math.pi / 6]
    angle = median(angles) if angles else 0
    cosine, sine = math.cos(angle), math.sin(angle)
    tokens = []
    for box, text in zip(boxes, texts):
        points = [(x * cosine + y * sine, -x * sine + y * cosine) for x, y in box]
        xs, ys = zip(*points)
        tokens.append({"text": str(text), "x": min(xs), "top": min(ys),
                       "height": max(ys) - min(ys), "width": max(xs) - min(xs),
                       "right": max(xs), "bottom": max(ys),
                       "y": (min(ys) + max(ys)) / 2})
    return tokens


def _ordered_tokens(tokens) -> str:
    if not tokens:
        return ""
    tokens = [dict(token) for token in tokens]
    line_height = median(token["height"] for token in tokens)
    for token in tokens:
        if token["height"] > token["width"] * 2:
            token["y"] = token["top"] + line_height / 2
            token["height"] = line_height
    rows = []
    for token in sorted(tokens, key=lambda item: (item["y"], item["x"])):
        nearby = [row for row in rows if abs(row["y"] - token["y"]) <= min(row["height"], token["height"]) * .6]
        if nearby:
            row = min(nearby, key=lambda item: abs(item["y"] - token["y"]))
            row["tokens"].append(token)
            row["y"] = median(item["y"] for item in row["tokens"])
        else:
            rows.append({"y": token["y"], "height": token["height"], "tokens": [token]})
    lines = []
    for row in sorted(rows, key=lambda item: item["y"]):
        columns = sorted(row["tokens"], key=lambda item: item["x"])
        text = columns[0]["text"]
        for previous, token in zip(columns, columns[1:]):
            label = (previous["text"].rstrip().endswith((":", "："))
                     or (previous["text"] == "名" and token["text"].startswith("称"))
                     or (previous["text"] == "合" and token["text"] == "计"))
            separate = token["x"] - previous["right"] > line_height * 2.5 and not label
            text += (" | " if separate else " ") + token["text"]
        lines.append(text)
    return "\n".join(lines)


def _party_markers(tokens, label):
    """Read horizontal labels and individually positioned vertical glyphs."""
    markers = []
    for token in tokens:
        compact = re.sub(r"\s+", "", token["text"]).strip(":：")
        if compact in {label, label + "信息"}:
            markers.append(token)
        if compact != label[0]:
            continue
        column = [token]
        for character in label[1:] + "信息":
            previous = column[-1]
            nearby = [item for item in tokens
                      if item["text"].strip() == character
                      and abs(item["x"] - token["x"]) <= token["height"] * .5
                      and previous["top"] < item["top"] <= previous["bottom"] + token["height"]]
            if not nearby:
                break
            column.append(min(nearby, key=lambda item: item["top"]))
        if len(column) >= len(label):
            markers.append({"x": min(item["x"] for item in column),
                            "right": max(item["right"] for item in column),
                            "top": column[0]["top"], "bottom": column[-1]["bottom"],
                            "width": max(item["width"] for item in column),
                            "height": column[-1]["bottom"] - column[0]["top"]})
    return markers


def _buyer_name_from_tokens(tokens) -> str:
    """Read the buyer's labelled region in paired columns or stacked parties."""
    buyers = [marker for label in BUYER_LABELS for marker in _party_markers(tokens, label)]
    sellers = [marker for label in SELLER_LABELS for marker in _party_markers(tokens, label)]
    if not buyers:
        return ""
    heights = [token["height"] for token in tokens if token["height"] > 0]
    if not heights:
        return ""
    line_height = median(heights)
    for buyer in buyers:
        peers = [seller for seller in sellers
                 if seller["x"] > buyer["right"]
                 and max(buyer["top"], seller["top"]) <= min(buyer["bottom"], seller["bottom"]) + line_height]
        left = buyer["right"] if buyer["height"] > buyer["width"] * 2 else buyer["x"]
        if peers:
            seller = min(peers, key=lambda item: item["x"])
            top = min(buyer["top"], seller["top"]) - line_height
            bottom = max(buyer["bottom"], seller["bottom"]) + line_height * 2
            right = seller["x"]
        else:
            # Traditional VAT invoices place the seller below the item table.
            # A buyer marker is still mandatory; do not infer one from a company
            # name alone. Tax IDs and item headers bound the region vertically.
            top = buyer["top"] - line_height
            bottom = max(buyer["bottom"], buyer["top"] + line_height * 5)
            right = max(token["right"] for token in tokens)
            password = [token for token in tokens if "密码区" in normalized_buyer_text(token["text"])
                        and token["x"] > left and token["top"] <= bottom and token["bottom"] >= top]
            if password:
                right = min(token["x"] for token in password)
            boundaries = [token["top"] for token in tokens
                          if token["right"] > left and token["x"] < right and token["top"] > buyer["top"]
                          and re.search(r"统一社会信用代码|纳税人识别号|税号|项目名称|货物或应税劳务|销售方|销货单位|销货方|销方",
                                        normalized_buyer_text(token["text"]))]
            if boundaries:
                bottom = min(bottom, min(boundaries))
        column = [token for token in tokens
                  if token["x"] >= left and token["right"] <= right
                  and top <= token["y"] <= bottom]
        text = normalized_buyer_text(_ordered_tokens(column))
        match = re.search(r"名称[：:\s|]*", text)
        if not match:
            continue
        value = buyer_name_from_text("购买方" + text[match.start():])
        if value:
            return value
    return ""


def buyer_name_from_layout(boxes, texts) -> str:
    return _buyer_name_from_tokens(_positioned_tokens(boxes, texts))


def air_amounts_from_layout(boxes, texts) -> str:
    return air_amount_labels_from_tokens(_positioned_tokens(boxes, texts))


def travel_dates_from_layout(boxes, texts) -> str:
    return travel_date_labels_from_tokens(_positioned_tokens(boxes, texts))


def ordered_text(boxes, texts) -> str:
    """Group invoice rows and preserve the meaning of paired party columns."""
    tokens = _positioned_tokens(boxes, texts)
    text = _ordered_tokens(tokens)
    buyer = _buyer_name_from_tokens(tokens)
    supplements = [f"购买方名称：{buyer}" if buyer else "", air_amount_labels_from_tokens(tokens), travel_date_labels_from_tokens(tokens)]
    return "\n".join(part for part in [*supplements, text] if part)


def recognize_image_text(image) -> str:
    try:
        # RapidOCR updates call parameters; serialize access to the cached instance.
        with _engine_lock:
            output = _engine()(image)
        return ordered_text(output.boxes, output.txts) if output.txts else ""
    except InvoiceOcrEngineError:
        raise
    except Exception as exc:
        raise InvoiceOcrEngineError("票据文字识别失败，请重试或手工填写") from exc
