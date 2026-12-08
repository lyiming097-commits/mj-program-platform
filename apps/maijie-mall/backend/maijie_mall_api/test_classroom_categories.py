from copy import deepcopy
from django.test import SimpleTestCase
from .classroom_categories import normalize_classroom_categories, classroom_item_category


class ClassroomCategoryTests(SimpleTestCase):
    def test_old_configuration_and_custom_categories_are_preserved_without_retired_builtins(self):
        raw = [{"key": "equipment", "name": "设备", "children": [
            {"key": "computer", "name": "电脑设备"},
            {"key": "special-equipment", "name": "专用设备（班牌、门禁等）"},
            {"key": "standardized-exam", "name": "标考系统"},
            {"key": "custom", "name": "其他教学设备"},
        ]}, {"key": "custom-group", "name": "项目自定义", "children": []}]
        before = deepcopy(raw)
        groups = normalize_classroom_categories(raw)
        self.assertEqual([g["name"] for g in groups], ["通用设备", "专用设备", "系统集成", "家具", "环境建设", "项目自定义"])
        self.assertEqual([c["name"] for c in groups[0]["children"]], ["显示设备", "集控设备", "扩声设备", "录播设备", "网络设备", "其他教学设备"])
        self.assertEqual([c["name"] for c in groups[1]["children"]], ["班牌设备", "门禁设备", "标考设备"])
        self.assertEqual(normalize_classroom_categories(groups), groups)
        self.assertEqual(raw, before)

    def test_saved_legacy_assignments_are_remapped_without_mutating_snapshots(self):
        for name, child, expected_group, expected_child in [
            ("班牌", "special-equipment", "special-equipment", "class-sign"),
            ("门禁", "special-equipment", "special-equipment", "access-control"),
            ("标考终端", "standardized-exam", "special-equipment", "standardized-exam"),
            ("专用设备", "special-equipment", "special-equipment", ""),
            ("电脑", "computer", "equipment", ""),
        ]:
            with self.subTest(name=name):
                snapshot = {"name": name, "_solution_manual_order": 7, "classroom_category": {
                    "group_key": "equipment", "group_name": "设备", "child_key": child}}
                before = deepcopy(snapshot)
                category = classroom_item_category(snapshot)
                self.assertEqual((category["group_key"], category["child_key"]), (expected_group, expected_child))
                self.assertEqual(snapshot, before)

    def test_new_item_inference_and_explicit_custom_categories(self):
        for name, key in [("交换机", "network"), ("无线AP", "network"), ("班牌显示屏", "class-sign"),
                          ("门禁控制器", "access-control"), ("标考摄像机", "standardized-exam")]:
            self.assertEqual(classroom_item_category({"name": name})["child_key"], key)
        custom = {"group_key": "custom", "group_name": "其他", "child_key": "x", "child_name": "自定义"}
        self.assertEqual(classroom_item_category({"name": "班牌", "classroom_category": custom}), custom)
        self.assertEqual(classroom_item_category({"category_path": ["装修"]})["group_name"], "环境建设")
