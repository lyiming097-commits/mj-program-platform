"""Read labelled invoice buyers without using the selected reimbursement company."""
import re
import unicodedata


BUYER_LABELS = ("购买方", "购货单位", "购货方", "购方")
SELLER_LABELS = ("销售方", "销货单位", "销货方", "销方")
FIELD_END = (
    r"统一社会信用代码(?:/纳税人识别号)?|纳税人识别号|纳税人识别码|税号|"
    r"(?:销售方|销货单位|销货方|销方|购买方|购货单位|购货方|购方)(?=名称|信息|\s*[:：]|\s*\n|\s*$)|"
    r"密码区|地址|电话|开户行|开户银行|银行账号|账号|"
    r"发票号码|发票代码|发票金额|开票日期|填开日期|开具日期|票种|电子发票|"
    r"出行日期|乘车日期|出发日期|出行时间|乘车时间|收款人|复核|"
    r"项目名称|商品名称|货物或应税劳务|价税合计|合计|金额|税率|税额|备注|开票人|"
    r"名称\s*[:：]|\|"
)


def normalized_buyer_text(value):
    text = unicodedata.normalize("NFKC", str(value or ""))
    # Only repair known field labels across line breaks. Preserve boundaries of
    # names/rows until the buyer's own block has been isolated.
    labels = (*BUYER_LABELS, *SELLER_LABELS, "统一社会信用代码", "纳税人识别号", "纳税人识别码",
              "密码区", "名称", "信息", "开户银行", "银行账号", "项目名称", "价税合计")
    for label in sorted(labels, key=len, reverse=True):
        text = re.sub(r"\s*".join(label), label, text)
    return text


def buyer_name_from_text(value):
    text = normalized_buyer_text(value)
    for marker in re.finditer("|".join(BUYER_LABELS), text):
        tail = text[marker.end():].lstrip()
        if tail.startswith("信息"):
            tail = tail[2:].lstrip(" :：|\n\r\t")
        if tail.startswith("名称"):
            tail = tail[2:].lstrip(" :：|\n\r\t")
        elif tail.startswith((":", "：", "|")):
            tail = tail.lstrip(" :：|\n\r\t")
            if tail.startswith("名称"):
                tail = tail[2:].lstrip(" :：|\n\r\t")
        else:
            continue
        # The next field, party or column is never part of a wrapped buyer name.
        candidate = re.split(FIELD_END, tail, maxsplit=1)[0]
        lines = [line.strip() for line in candidate.splitlines() if line.strip()]
        pieces = []
        for line in lines[:3]:
            pieces.append(line)
            # Once an intact name ends, unrelated rows/vertical glyphs must not
            # be appended. Incomplete names can continue on the following line.
            if re.search(r"(?:公司|集团|中心|商行|事务所|合作社|医院|学校|大学|研究院|研究所|分局|委员会|个人|Ltd\.?|Limited|Inc\.?|Corp\.?)$", line, re.I):
                break
        name = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", " ".join(pieces))
        name = re.sub(r"\s+", " ", name).strip(" :：|,，;；")
        if (2 <= len(name) <= 255 and name not in {"名称", "信息"}
                and re.search(r"[\u4e00-\u9fffA-Za-z]", name) and "\ufffd" not in name
                and not (re.fullmatch(r"[0-9A-Z]{15,20}", name) and sum(ch.isdigit() for ch in name) >= 8)):
            return name
    return ""
