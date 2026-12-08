"""PostgreSQL integration checks; only run against an isolated restored copy."""
import copy
import importlib.util
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import uuid

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mj_backend.settings")
import django
django.setup()
from django.db import connection, connections, transaction, OperationalError
from product_archive.models import ProductArchiveBaseBomMaterial as Material, ProductArchiveHistory as History

spec = importlib.util.spec_from_file_location("material_import", Path(__file__).with_name("import_material_archive.py"))
importer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(importer)


class MaterialFileImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get("MATERIAL_IMPORT_ISOLATED_TEST") != "1" or not connection.settings_dict["NAME"].startswith("material_import_test"):
            raise RuntimeError("Tests require the explicitly named isolated PostgreSQL database")

    def setUp(self):
        self.prefix = f"TMI-{uuid.uuid4().hex[:12].upper()}"
        self.keep = Material.objects.create(material_code=self.prefix + "-KEEP", material_name="正式人工维护名称", material_spec="正式规格",
                                            unit="个", material_status="废弃", deleted_at=django.utils.timezone.now())
        self.row = {"物料代码":self.prefix + "-NEW", "物料名称":"机攻螺丝", "物料规格":"GB6561", "物料全称":"原材料_紧固件_机攻螺丝_机攻螺丝",
                    "来源类型":"委外", "一级科目":"原材料", "二级科目":"紧固件", "三级科目":"机攻螺丝", "物料分类":"", "单位":"", "启用状态":"启用", "原表行号":42}
        self.dataset = {"sourceSha256":importer.SOURCE_SHA256, "keepCodes":[self.keep.material_code],
                        "deferred":[{"code":self.prefix + "-DEFER", "sourceRow":43, "reasons":["疑似字符丢失38条"]}],
                        "candidates":[importer.normalize_row(self.row)]}
        self.audit_ids = set(History.objects.values_list("id", flat=True))

    def tearDown(self):
        Material.objects.filter(material_code__startswith=self.prefix).delete()
        History.objects.exclude(id__in=self.audit_ids).filter(target_type="materialImport").delete()

    def test_complete_workbook_and_fixed_deferrals(self):
        dataset = importer.load_workbook(os.environ["MATERIAL_IMPORT_WORKBOOK"])
        self.assertEqual(len(dataset["candidates"]), 28594)
        self.assertEqual(len(dataset["keepCodes"]), 3105)
        self.assertEqual(len(dataset["deferred"]), 64)
        self.assertEqual(importer.digest(sorted(r["code"] for r in dataset["deferred"])), importer.DEFER_SHA256)
        sample = next(r for r in dataset["candidates"] if r["code"] == "1.1.01.0002")
        self.assertEqual([sample["fields"][k] for k in ["subject_level_one","subject_level_two","subject_level_three"]], ["原材料","紧固件","机攻螺丝"])

    def test_file_digest_rejects_changed_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "changed.xls"
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(importer.ImportBlocked, "SHA-256"):
                importer.load_workbook(path)

    def test_payload_validation_and_preserved_values(self):
        fields = importer.normalize_row(self.row)["fields"]
        self.assertEqual(fields["unit"], "")
        self.assertEqual(fields["material_category"], "")
        self.assertEqual(fields["supply_type"], "委外")
        for key,value in [("物料代码",123),("物料名称","x"*256),("来源类型","委外加工"),("单位","个"),("启用状态","废弃"),("物料名称"," 前导空格")]:
            with self.subTest(key=key,value=str(value)[:20]):
                invalid = {**self.row,key:value}
                with self.assertRaises(importer.ImportBlocked):
                    importer.normalize_row(invalid)
        row = {**self.row,"物料代码":"01.01.001.0001"}
        self.assertEqual(importer.normalize_row(row)["code"], row["物料代码"])

    def test_preview_is_read_only(self):
        before = importer.material_snapshot()
        result = importer.preview(self.dataset)
        self.assertEqual(result["counts"]["create"],1)
        self.assertEqual(before, importer.material_snapshot())
        self.assertEqual(self.audit_ids,set(History.objects.values_list("id",flat=True)))

    def test_create_preserve_deferral_audit_and_idempotency(self):
        before = importer.material_snapshot()
        plan = importer.preview(self.dataset)
        result = importer.apply_import(self.dataset,plan["digest"])
        self.assertEqual(result["counts"]["create"],1)
        current = importer.material_snapshot()
        self.assertEqual([r for r in current if r["id"] in {x["id"] for x in before}],before)
        new = Material.objects.get(material_code=self.row["物料代码"])
        self.assertEqual(new.unit, "")
        self.assertEqual(new.material_category, "")
        self.assertEqual(new.created_by,importer.ACTOR_ID)
        self.assertFalse(new.drawing_confirmed)
        self.assertIsNone(new.drawing_number)
        self.assertFalse(Material.objects.filter(material_code=self.dataset["deferred"][0]["code"]).exists())
        self.assertTrue(History.objects.filter(code="MATIMP-"+result["batchId"]).exists())
        again = importer.preview(self.dataset)
        self.assertEqual(again["counts"]["create"],0)
        self.assertEqual(again["counts"]["replayed"],1)
        result2 = importer.apply_import(self.dataset,again["digest"])
        self.assertEqual(result2["status"],"unchanged")
        self.assertEqual(importer.material_snapshot(),current)

    def test_stale_digest_and_missing_digest_rejected(self):
        plan = importer.preview(self.dataset)
        Material.objects.filter(pk=self.keep.pk).update(material_name="后续维护")
        with self.assertRaisesRegex(importer.ImportBlocked,"摘要已失效"):
            importer.apply_import(self.dataset,plan["digest"])
        with self.assertRaisesRegex(importer.ImportBlocked,"expected-digest"):
            importer.apply_import(self.dataset,"")
        self.assertFalse(Material.objects.filter(material_code=self.row["物料代码"]).exists())

    def test_candidate_same_code_conflict_blocks_entire_batch(self):
        Material.objects.create(material_code=self.row["物料代码"],material_name="人工另行创建")
        extra = importer.normalize_row({**self.row,"物料代码":self.prefix+"-OTHER"})
        self.dataset["candidates"].append(extra)
        plan = importer.preview(self.dataset)
        self.assertEqual(plan["counts"]["conflicts"],1)
        with self.assertRaisesRegex(importer.ImportBlocked,"同码冲突"):
            importer.apply_import(self.dataset,plan["digest"])
        self.assertFalse(Material.objects.filter(material_code=extra["code"]).exists())

    def test_duplicate_and_missing_preserved_material_rejected(self):
        self.dataset["candidates"] *= 2
        with self.assertRaisesRegex(importer.ImportBlocked,"重复编码"):
            importer.preview(self.dataset)
        self.dataset["candidates"] = self.dataset["candidates"][:1]
        Material.objects.filter(pk=self.keep.pk).delete()
        with self.assertRaisesRegex(importer.ImportBlocked,"已缺失"):
            importer.preview(self.dataset)

    def test_audit_failure_rolls_back_all_material_creates(self):
        before = importer.material_snapshot()
        plan = importer.preview(self.dataset)
        with patch.object(History.objects,"create",side_effect=RuntimeError("forced audit failure")):
            with self.assertRaisesRegex(RuntimeError,"forced audit failure"):
                importer.apply_import(self.dataset,plan["digest"])
        self.assertEqual(importer.material_snapshot(),before)
        self.assertEqual(set(History.objects.values_list("id",flat=True)),self.audit_ids)

    def test_lock_permits_reads_and_rejects_concurrent_writes(self):
        errors=[]
        def contender():
            try:
                other=connections["default"]
                with transaction.atomic(using="default"):
                    with other.cursor() as c:
                        c.execute("SET LOCAL lock_timeout = '200ms'")
                    self.assertTrue(Material.objects.filter(pk=self.keep.pk).exists())
                    with self.assertRaises(OperationalError):
                        Material.objects.create(material_code=self.prefix+"-CONCURRENT",material_name="并发")
            except BaseException as exc:
                errors.append(exc)
            finally:
                connections["default"].close()
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("LOCK TABLE product_archive_base_bom_material IN SHARE ROW EXCLUSIVE MODE")
            thread=threading.Thread(target=contender)
            thread.start();thread.join(timeout=10)
            self.assertFalse(thread.is_alive())
        self.assertEqual(errors,[])


if __name__ == "__main__":
    unittest.main(verbosity=2)
