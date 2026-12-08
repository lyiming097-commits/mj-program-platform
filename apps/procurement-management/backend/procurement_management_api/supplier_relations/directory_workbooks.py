"""Read the approved Kingdee directories without opening embedded content."""
from collections import Counter, defaultdict
from hashlib import sha256
from io import StringIO
import re
from unicodedata import normalize

SOURCES = (
    ("maijie", "迈杰供应商名录.xls", "1", "杭州迈杰教育科技有限公司"),
    ("baonuo", "宝诺供应商.xls", "3", "杭州宝诺智能科技有限公司"),
    ("youxue", "优学供应商名录.xls", "5", "浙江优学时代教育装备有限公司"),
)
CODE = re.compile(r"[0-9]+(?:\.[0-9]+){0,2}\Z")
ENTITY = re.compile(r"公司|商行|经营部|厂|事务所|中心|学校|协会|工作室|服务部|商店|经营店|研究院|分局|店|委员会|银行|大学|研究所")
PROVINCES = set("安徽 福建 甘肃 广东 广西 贵州 河北 河南 黑龙江 湖北 湖南 吉林 江苏 江西 辽宁 内蒙古 宁夏 青海 山东 山西 陕西 四川 西藏 新疆 云南 浙江 海南 北京 上海 天津 重庆 香港 澳门 台湾".split())
MUNICIPALITIES = {"北京", "上海", "天津", "重庆"}
DISABLED = re.compile(r"^[（(]停用[）)]")


def identity(value):
    return re.sub(r"\s+", "", normalize("NFKC", DISABLED.sub("", str(value)))).casefold()


def place(value):
    return re.sub(r"(壮族自治区|回族自治区|维吾尔自治区|自治区|特别行政区|自治州|地区|省|市)$", "", str(value).strip())


def read_workbooks(directory):
    import xlrd

    files, rows = {}, []
    for namespace, filename, company, company_name in SOURCES:
        raw = (directory / filename).read_bytes()
        digest = sha256(raw).hexdigest()
        files[filename] = digest
        book = xlrd.open_workbook(file_contents=raw, logfile=StringIO(), on_demand=True)
        sheet = book.sheet_by_index(0)
        headers = {str(value).strip(): col for col, value in enumerate(sheet.row_values(0))}
        if book.nsheets != 1 or not {"代码", "名称", "全名"} <= headers.keys():
            raise ValueError(f"{filename} 工作表或表头发生变化")
        seen = set()
        for index in range(1, sheet.nrows):
            cells = sheet.row_values(index)

            def cell(name):
                col = headers.get(name)
                return str(cells[col]).strip() if col is not None else ""

            code, name = cell("代码"), cell("名称")
            if not CODE.fullmatch(code) or code in seen or not name or len(name) > 255:
                raise ValueError(f"{filename} 第 {index + 1} 行编码或名称异常")
            seen.add(code)
            status = cell("状态")
            rows.append({
                "namespace": namespace, "company": company, "companyName": company_name,
                "file": filename, "line": index + 1, "code": code, "name": name,
                "path": cell("全名"), "status": status, "tax": cell("税务登记号"),
                "address": cell("地址"), "contact": cell("联系人"),
                "phone": cell("电话") or cell("移动电话"),
                "disabled": bool(DISABLED.match(name) or status == "未使用" or cell("禁用(反禁用)时间") and not status),
            })
    return files, rows


def prepare_regions(rows):
    provinces, cities, directory_nodes, corrections, source_regions = {}, {}, set(), [], {}
    used = {}
    for namespace, _, _, _ in SOURCES[:2]:
        source = {row["code"]: row for row in rows if row["namespace"] == namespace}
        local = {}
        for code, row in source.items():
            name = place(row["name"])
            if "." not in code and name in PROVINCES and not row["status"]:
                provinces.setdefault(name, code)
                local[code] = name
                directory_nodes.add((namespace, code))
            elif "." not in code and name == "个人" and not row["status"]:
                directory_nodes.add((namespace, code))
                local[code] = "个人"
        source_regions.update({(namespace, code): (province, "") for code, province in local.items()})
        for code, row in source.items():
            segments = code.split(".")
            if len(segments) != 2 or segments[0] not in local or row["status"]:
                continue
            province, separator, city = row["path"].partition("_")
            name = place(row["name"])
            if (not separator or place(province) != local[segments[0]] or place(city) != name
                    or not re.fullmatch(r"[\u3400-\u9fff]{2,10}", name) or ENTITY.search(name)):
                continue
            if not any(candidate.startswith(code + ".") for candidate in source):
                continue
            region = (place(province), name)
            source_regions[namespace, code] = region
            directory_nodes.add((namespace, code))
            prefix = f"{provinces[region[0]]}.{segments[1]}"
            if region not in cities and prefix not in used:
                cities[region] = prefix
                used[prefix] = region
            if cities.get(region) != code:
                corrections.append({"source": namespace, "oldPrefix": code, "province": region[0],
                                    "city": name, "prefix": cities.get(region)})
    labels = {code: " / ".join(key) for key, code in cities.items()}
    labels.update({f"{code}.00": name for name, code in provinces.items()})
    labels.update({"00.00": "地域待核对", "26.00": "个人"})
    return provinces, cities, directory_nodes, labels, corrections, source_regions


def classify(rows):
    provinces, cities, nodes, labels, corrections, source_regions = prepare_regions(rows)
    corroborated = defaultdict(set)
    address_prefixes = defaultdict(set)
    for (province, city), prefix in cities.items():
        for province_text in (province, province + "省", province + "自治区", province + "壮族自治区",
                              province + "回族自治区", province + "维吾尔自治区"):
            address_prefixes[province_text + city].add(prefix)
        address_prefixes[city + "市"].add(prefix)
    for city in MUNICIPALITIES & provinces.keys():
        address_prefixes[city + "市"].add(f"{provinces[city]}.00")
    for row in rows:
        if (row["namespace"], row["code"]) in nodes:
            row["decision"] = "directory"
            continue
        if len(row["code"].split(".")) < 3 and not (row["status"] or ENTITY.search(row["name"])
              or row["path"].endswith("_" + row["name"]) and
              ("_" in row["path"] and place(row["path"].split("_", 1)[0]) == "个人")):
            row["decision"] = "review-type"
            continue
        row["decision"] = "candidate"
        parts = row["path"].split("_")
        province = place(parts[0]) if parts else ""
        city = place(parts[1]) if len(parts) > 2 else ""
        if not province:
            code_parts = row["code"].split(".")
            province, city = source_regions.get((row["namespace"], ".".join(code_parts[:2])),
                source_regions.get((row["namespace"], code_parts[0]), ("", "")))
        if row["namespace"] == "youxue":
            prefix = "00.00"
        elif province == "个人":
            prefix = "26.00"
        elif province in MUNICIPALITIES:
            prefix = f"{provinces[province]}.00"
        else:
            prefix = cities.get((province, city), f"{provinces[province]}.00" if province in provinces else "00.00")
        address_matches = {candidate for name, codes in address_prefixes.items()
                           if row["address"].startswith(name) for candidate in codes}
        if len(address_matches) == 1:
            address_prefix = next(iter(address_matches))
            if prefix == "00.00" or prefix == address_prefix.rsplit(".", 1)[0] + ".00":
                prefix = address_prefix
            elif prefix != address_prefix:
                row["regionConflict"] = True
                prefix = "00.00"
        row["prefix"] = prefix
        if prefix != "00.00" and ENTITY.search(row["name"]):
            corroborated[identity(row["name"])].add(prefix)
    for row in rows:
        if row.get("prefix") == "00.00" and not row.get("regionConflict"):
            evidence = corroborated[identity(row["name"])]
            if len(evidence) == 1:
                row["prefix"] = next(iter(evidence))
    return labels, corrections


def source_summary(rows):
    return {filename: dict(Counter(row["decision"] for row in rows if row["file"] == filename))
            for _, filename, _, _ in SOURCES}
