"""Prepare supplier material evidence offline. No database access or catalog creation."""
import argparse
import csv
import hashlib
import json
import shutil
import subprocess
import unicodedata
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path


def normalized(value):
    return unicodedata.normalize("NFKC", str(value or "")).strip().casefold()


def text(value):
    return format(Decimal(str(value)).normalize(), "f") if isinstance(value, (float, int)) else str(value).strip()


def prepare(source):
    import xlrd  # Offline preparation only; not a production runtime dependency.
    raw = Path(source).read_bytes()
    book = xlrd.open_workbook(file_contents=raw)
    history = book.sheet_by_name("采购订单序时簿")
    supplies = book.sheet_by_name("供应商物料")
    assert supplies.row_values(0) == ["供应商", "物料名称", "规格型号", "物料长代码", "实际含税单价"]
    headers, carry, history_by_key = history.row_values(0), {}, defaultdict(list)
    for index in range(1, history.nrows):
        row = dict(zip(headers, map(text, history.row_values(index))))
        if not row["物料长代码"]:
            assert index == history.nrows - 1 and row["供应商"] == "合计:"
            continue
        for key in ("供应商", "日期", "单据编号", "币别", "部门", "业务员", "计划类别"):
            if row[key]:
                carry[key] = row[key]
            else:
                row[key] = carry.get(key, "")
        assert row["币别"] == "人民币", "不能将其他币种直接作为人民币参考价"
        row["date"] = datetime.strptime(row["日期"], "%Y/%m/%d").date().isoformat()
        row["sourceLine"] = index + 1
        history_by_key[(normalized(row["供应商"]), row["物料长代码"])].append(row)
    grouped, supplier, source_count = defaultdict(list), "", 0
    for index in range(1, supplies.nrows):
        values = list(map(text, supplies.row_values(index)))
        if not values[3]:
            assert index == supplies.nrows - 1 and values[0] == "合计:"
            continue
        supplier = values[0] or supplier
        assert supplier and values[1]
        key = (normalized(supplier), values[3])
        origins = history_by_key[key]
        matching = [row for row in origins if normalized(row["物料名称"]) == normalized(values[1])
                    and normalized(row["规格型号"]) == normalized(values[2])
                    and Decimal(row["实际含税单价"]) == Decimal(values[4])]
        assert matching, f"供应商物料第 {index + 1} 行缺少采购原始依据"
        grouped[key].append({"sourceLine": index + 1, "supplier": supplier, "name": values[1], "model": values[2], "code": values[3], "price": values[4]})
        source_count += 1
    relations = []
    for key, rows in sorted(grouped.items()):
        origins = history_by_key[key]
        units = {row["单位"] for row in origins}
        assert len(units) == 1 and next(iter(units)), f"物料单位不唯一：{key}"
        latest = max(row["date"] for row in origins)
        prices = {Decimal(row["实际含税单价"]) for row in origins if row["date"] == latest}
        assert all(value >= 0 and value == value.quantize(Decimal("0.0001")) for value in prices)
        relations.append({"supplier": rows[0]["supplier"], "code": key[1], "name": rows[0]["name"], "model": rows[0]["model"],
                          "unit": next(iter(units)), "kind": "purchase", "referencePrice": format(next(iter(prices)), ".4f") if len(prices) == 1 else None,
                          "referencePriceDate": latest if len(prices) == 1 else None, "referencePriceConflict": len(prices) > 1,
                          "sourceRows": rows, "priceEvidence": origins})
    return {"formatVersion": 1, "fileName": Path(source).name, "fileDigest": hashlib.sha256(raw).hexdigest(),
            "sheet": supplies.name, "historySheet": history.name, "batchNote": "系统维护", "currency": "CNY",
            "statistics": {"sourceRows": source_count, "relations": len(relations), "suppliers": len({key[0] for key in grouped}),
                           "referencePriceReady": sum(row["referencePrice"] is not None for row in relations),
                           "referencePriceConflict": sum(row["referencePriceConflict"] for row in relations),
                           "zeroReferencePrice": sum(row["referencePrice"] is not None and Decimal(row["referencePrice"]) == 0 for row in relations)},
            "relations": relations}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[4]
    backup = (root / "backups").resolve()
    mount = subprocess.check_output(["findmnt", "-n", "-o", "FSTYPE,UUID", "-T", str(backup)], text=True).split()
    assert mount == ["xfs", "b6a8a116-d267-4755-b300-758729d7750b"], "指定备份盘未挂载"
    out = args.output_dir.resolve()
    assert out.is_relative_to(backup), "整理文件必须写入新盘 backups/"
    manifest = prepare(args.source)
    out.mkdir(parents=True, exist_ok=True)
    assert not (out / "supplier-materials.json").exists(), "输出已存在，禁止覆盖已审阅整理文件"
    shutil.copyfile(args.source, out / args.source.name)
    (out / "supplier-materials.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    with (out / "供应商物料整理.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        keys = ["supplier", "code", "name", "model", "unit", "kind", "referencePrice", "referencePriceDate", "referencePriceConflict"]
        writer = csv.DictWriter(handle, fieldnames=keys, extrasaction="ignore"); writer.writeheader(); writer.writerows(manifest["relations"])
    with (out / "供应商物料完整来源对照.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        keys = ["sourceLine", "supplier", "code", "name", "model", "price", "unit", "referencePrice", "referencePriceDate"]
        writer = csv.DictWriter(handle, fieldnames=keys); writer.writeheader()
        for relation in manifest["relations"]:
            for origin in relation["sourceRows"]:
                writer.writerow({**origin, **{key: relation[key] for key in ("unit", "referencePrice", "referencePriceDate")}})
    print(json.dumps(manifest["statistics"], ensure_ascii=False))


if __name__ == "__main__":
    main()
