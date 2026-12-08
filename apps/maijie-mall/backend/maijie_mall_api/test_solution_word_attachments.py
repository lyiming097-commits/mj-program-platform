import fcntl
from copy import deepcopy
from functools import lru_cache
from io import BytesIO
import json
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings

from .api_utils import ApiError
from .models import AppUser, Opportunity, Permission, Role, Solution, SolutionItem, SolutionTemplate, SolutionTemplateWorkingDraft, SolutionWorkingDraft
from .solution_word_attachments import MAX_BYTES, PRIVATE_DIRECTORY, _convert_word, _metadata, _preview, _root, normalize_attachment_map, solution_word_attachments
from .views import media_file
from .views_sales import _solution_import_base_payload, solution_working_draft, solutions
from .views_templates import _normalize_template_payload, _template_payload_from_solution, import_solution_template_draft, solution_template_working_draft, solution_templates
from .working_drafts import draft_revision


@lru_cache(maxsize=1)
def word_document():
    """A real OpenXML document with Chinese text, a table, image and three pages."""
    from PIL import Image, ImageDraw
    picture = Image.new("RGB", (320, 140), "#eff6ff")
    drawing = ImageDraw.Draw(picture)
    drawing.rectangle((20, 20, 300, 120), outline="#2563eb", width=5)
    drawing.text((120, 60), "MALL", fill="#2563eb")
    picture_data = BytesIO()
    picture.save(picture_data, format="PNG")
    stream = BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", '''<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="png" ContentType="image/png"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>''')
        archive.writestr("_rels/.rels", '''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>''')
        archive.writestr("word/_rels/document.xml.rels", '''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="image1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/image1.png"/></Relationships>''')
        archive.writestr("word/media/image1.png", picture_data.getvalue())
        archive.writestr("word/document.xml", '''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"><w:body>
<w:p><w:r><w:rPr><w:b/><w:sz w:val="36"/></w:rPr><w:t>方案附件回归文档</w:t></w:r></w:p><w:p><w:r><w:t>第一节：智慧教室方案说明。中文、英文 Word preview 2026。</w:t></w:r></w:p>
<w:tbl><w:tblPr><w:tblBorders><w:top w:val="single" w:sz="6"/><w:bottom w:val="single" w:sz="6"/><w:insideH w:val="single" w:sz="6"/><w:insideV w:val="single" w:sz="6"/></w:tblBorders></w:tblPr><w:tblGrid><w:gridCol w:w="4000"/><w:gridCol w:w="3000"/></w:tblGrid><w:tr><w:tc><w:p><w:r><w:t>设备名称</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>数量</w:t></w:r></w:p></w:tc></w:tr><w:tr><w:tc><w:p><w:r><w:t>教学讲台</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>2</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
<w:p><w:r><w:drawing><wp:inline><wp:extent cx="914400" cy="914400"/><wp:docPr id="1" name="示意图片"/><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr><pic:cNvPr id="1" name="image1.png"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="image1"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="914400" cy="914400"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>
<w:p><w:r><w:br w:type="page"/></w:r></w:p><w:p><w:r><w:t>第二节：安装与交付说明</w:t></w:r></w:p><w:p><w:r><w:t>附件按教室保存，价格和数量保持原值。</w:t></w:r></w:p>
<w:p><w:r><w:br w:type="page"/></w:r></w:p><w:p><w:r><w:t>第三节：验收记录</w:t></w:r></w:p><w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"/></w:sectPr></w:body></w:document>''')
    return stream.getvalue()


class SolutionWordAttachmentTests(TestCase):
    def setUp(self):
        self.media = tempfile.TemporaryDirectory(prefix="mall-word-tests-")
        self.addCleanup(self.media.cleanup)
        self.settings = override_settings(MEDIA_ROOT=self.media.name)
        self.settings.enable()
        self.addCleanup(self.settings.disable)
        self.factory = RequestFactory()
        self.user = AppUser.objects.create(auth_user_id="word-owner", name="附件作者", can_use_system_admin=True)
        self.other = AppUser.objects.create(auth_user_id="word-other", name="其他人员")
        self.opportunity = Opportunity.objects.create(name="附件回归", owner=self.user, created_by=self.user, order_type="项目销售")
        self.solution = Solution.objects.create(opportunity=self.opportunity, name="教室方案", created_by=self.user, version_no=1,
                                                review_status="approved", is_current=True, classroom_configs={"教室一": {"count": 1}, "教室二": {"count": 1}})
        SolutionItem.objects.create(solution=self.solution, classroom_type="教室一", quantity=2, unit_price=100, snapshot_json={"name": "讲台"})
        self.visibility = patch("maijie_mall_api.views_sales._crm_visible_opportunity_ids", return_value=[self.opportunity.pk])
        self.visibility.start()
        self.addCleanup(self.visibility.stop)

    def request(self, method="get", payload=None, *, user=None, admin=True, multipart=False):
        user = user or self.user
        if multipart:
            request = self.factory.post("/word-attachments", data=payload or {})
        else:
            request = getattr(self.factory, method)("/word-attachments", data=json.dumps(payload or {}), content_type="application/json") if method != "get" else self.factory.get("/word-attachments")
        request.auth_user_id = user.auth_user_id
        request.auth_user_name = user.name
        request.auth_actor_user_id = ""
        request.auth_actor_name = ""
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = admin
        return request

    def response_data(self, response, status=200):
        self.assertEqual(response.status_code, status, getattr(response, "content", b""))
        return json.loads(response.content).get("data")

    def upload(self, *, obj=None, kind="solution", name="方案说明.docx", content=None, user=None, admin=True, revision=None, document_type=None):
        obj = obj or self.solution
        model = SolutionTemplateWorkingDraft if kind == "template" else SolutionWorkingDraft
        filters = {kind: obj, "user": user or self.user}
        draft = model.objects.filter(**filters).first()
        data = {"file": SimpleUploadedFile(name, word_document() if content is None else content, "application/octet-stream"),
                "_draft_revision": revision if revision is not None else draft_revision(draft, obj if kind == "template" else None)}
        if document_type is not None:
            data["document_type"] = document_type
        return solution_word_attachments(self.request("post", data, user=user, admin=admin, multipart=True), obj.pk, kind)

    def test_document_types_are_stored_authoritatively_and_legacy_files_remain_accessible(self):
        capabilities = self.response_data(solution_word_attachments(self.request(), self.solution.pk))
        self.assertEqual(capabilities["document_types"], ["application", "construction"])
        application = self.response_data(self.upload(), 201)
        construction = self.response_data(self.upload(document_type="construction"), 201)
        self.assertEqual(application["document_type"], "application")
        self.assertEqual(construction["document_type"], "construction")
        self.assertEqual(self.upload(document_type="other").status_code, 422)
        self.assertEqual(len(list(_root().glob("*/metadata.json"))), 2)
        # Old clients can omit the type; client tampering cannot reclassify a file.
        normalized = normalize_attachment_map({"教室一": [
            {"id": application["id"], "document_type": "construction"}, {"id": construction["id"]},
        ]})
        self.assertEqual(normalized, {"教室一": [application, construction]})
        path = _root() / application["id"] / "metadata.json"
        legacy = json.loads(path.read_text())
        legacy.pop("document_type")
        path.write_text(json.dumps(legacy))
        self.assertEqual(normalize_attachment_map({"教室一": [{"id": application["id"]}]}), {"教室一": [application]})

    def consume(self, response):
        content = b"".join(response.streaming_content)
        # RequestFactory runs inside TestCase's transaction. Closing a response
        # must release its file without the HTTP lifecycle closing that connection.
        with patch("django.http.response.signals.request_finished.send"):
            response.close()
        return content

    def test_upload_validation_including_forged_files_and_case_insensitive_extensions(self):
        file = self.response_data(self.upload(name="说明.DOCX"), 201)
        self.assertEqual(file["name"], "说明.DOCX")
        self.assertNotIn("url", file)
        self.assertNotIn("uploaded_by", file)
        for name, content in [("a.pdf", b"%PDF-1.4"), ("a.docx", b"%PDF-1.4"), ("a.doc", word_document()), ("a.docx", b""), ("a.doc", b"broken OLE")]:
            with self.subTest(name=name, content=content[:10]):
                response = self.upload(name=name, content=content)
                self.assertEqual(response.status_code, 422, response.content)
        with patch("maijie_mall_api.solution_word_attachments.MAX_BYTES", 50):
            self.assertEqual(self.upload().status_code, 422)
        self.assertEqual(len(list(_root().glob("*/metadata.json"))), 1)

    def test_pending_upload_is_owner_scoped_and_private_media_route_cannot_bypass(self):
        file = self.response_data(self.upload(), 201)
        response = solution_word_attachments(self.request(), self.solution.pk, file_id=file["id"])
        self.assertEqual(self.consume(response), word_document())
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertEqual(solution_word_attachments(self.request(user=self.other), self.solution.pk, file_id=file["id"]).status_code, 404)
        for path in [f"{PRIVATE_DIRECTORY}/{file['id']}/original.docx", f"x/../{PRIVATE_DIRECTORY}/{file['id']}/metadata.json"]:
            self.assertEqual(media_file(self.request(), path).status_code, 404)

    def test_readonly_pending_review_and_revision_conflict(self):
        permission, _ = Permission.objects.get_or_create(code="opportunity.menu", defaults={"name": "商机"})
        role = Role.objects.create(code="word_reader", name="只读附件")
        role.permissions.add(permission)
        self.other.roles.add(role)
        self.assertEqual(self.upload(user=self.other, admin=False).status_code, 403)
        self.assertEqual(self.upload(revision="stale").status_code, 409)
        self.solution.review_status = "pending"
        self.solution.save()
        self.assertEqual(self.upload().status_code, 409)
        self.assertFalse(_root().exists())

    def test_draft_version_and_template_round_trip_removal_preserves_old_file(self):
        file = self.response_data(self.upload(), 201)
        construction = self.response_data(self.upload(document_type="construction"), 201)
        files = [file, construction]
        payload = _solution_import_base_payload(self.solution, self.user)
        payload["roomWordAttachments"] = {"教室一": files}
        payload["_draft_revision"] = "0"
        draft_data = self.response_data(solution_working_draft(self.request("put", payload), self.solution.pk))
        self.assertEqual(SolutionWorkingDraft.objects.get(solution=self.solution).payload["roomWordAttachments"], {"教室一": files})
        # Copy/rename can refer to the same immutable file without sharing mutable lists.
        configs = {"教室一": {"count": 1, "word_attachments": files}, "教室副本": {"count": 1, "word_attachments": deepcopy(files)}}
        version = self.response_data(solutions(self.request("post", {"name": "含附件版本", "change_description": "附件回归", "items": payload["items"],
            "classroom_configs": configs, "_draft_revision": draft_data["revision"]}), self.solution.pk, action="versions"), 201)
        saved = Solution.objects.get(pk=version["id"])
        self.assertEqual(saved.classroom_configs["教室副本"]["word_attachments"], files)
        template_payload = _template_payload_from_solution(saved)
        self.assertEqual(template_payload["roomWordAttachments"]["教室一"], files)
        self.assertEqual(_normalize_template_payload(template_payload, name="模板", business_type="project")["roomWordAttachments"], template_payload["roomWordAttachments"])
        # Remove in another draft; a previous version remains readable by a read-only viewer.
        SolutionWorkingDraft.objects.create(solution=saved, user=self.user, payload={"items": [], "roomWordAttachments": {}})
        response = solution_word_attachments(self.request(user=self.other), saved.pk, file_id=file["id"])
        self.assertEqual(self.consume(response), word_document())
        self.assertTrue((_root() / file["id"] / "original.docx").exists())
        self.assertEqual(float(saved.items.first().quantity), 2)
        self.assertEqual(float(saved.items.first().unit_price), 100)

    def test_template_combinations_save_and_instantiate_keep_attachments(self):
        for scope in ("company", "personal"):
            for business in ("project", "product"):
                with self.subTest(scope=scope, business=business):
                    room = "未分组" if business == "product" else "教室一"
                    template = SolutionTemplate.objects.create(name="附件模板", scope=scope, business_type=business,
                        owner=self.user if scope == "personal" else None, created_by=self.user, payload={"items": [], "extraClassrooms": [{"name": room}]})
                    file = self.response_data(self.upload(obj=template, kind="template"), 201)
                    construction = self.response_data(self.upload(obj=template, kind="template", document_type="construction"), 201)
                    files = [file, construction]
                    draft = self.response_data(solution_template_working_draft(self.request("put", {
                        "name": template.name, "items": [], "extraClassrooms": [{"name": room}], "roomWordAttachments": {room: files},
                        "_draft_revision": draft_revision(None, template),
                    }), template.pk))
                    saved = self.response_data(solution_templates(self.request("put", {"payload": {"items": [], "extraClassrooms": [{"name": room}],
                        "roomWordAttachments": {room: files}}, "_draft_revision": draft["revision"]}), template.pk))
                    if scope == "company":
                        self.assertEqual(saved["payload"]["templateWordAttachments"], files)
                        self.assertNotIn("roomWordAttachments", saved["payload"])
                    else:
                        self.assertEqual(saved["payload"]["roomWordAttachments"][room], files)
                    target = Opportunity.objects.create(name="附件套用", owner=self.user, created_by=self.user, order_type="产品销售" if business == "product" else "项目销售")
                    instantiated = self.response_data(solution_templates(self.request("post", {"opportunity_id": target.pk}), template.pk, action="instantiate"), 201)
                    solution = Solution.objects.get(pk=instantiated["id"])
                    self.assertEqual(solution.classroom_configs[room]["word_attachments"], files)
                    response = solution_word_attachments(self.request(), solution.pk, file_id=file["id"])
                    self.assertEqual(self.consume(response), word_document())

    def company_template(self, payload=None, business="project"):
        return SolutionTemplate.objects.create(name="公司共享附件", scope="company", business_type=business,
            created_by=self.user, payload=payload or {"items": [], "extraClassrooms": [{"name": "教室一"}, {"name": "教室二"}]})

    def test_company_legacy_attachments_merge_without_writing_on_read(self):
        first = self.response_data(self.upload(name="同名.docx"), 201)
        second = self.response_data(self.upload(name="同名.docx", document_type="construction"), 201)
        drawing = {"name": "同名.png", "url": "/drawing/one.png", "size": 10}
        other = {**drawing, "url": "/drawing/two.png"}
        template = self.company_template({"items": [], "extraClassrooms": [{"name": "教室一"}, {"name": "教室二"}],
            "roomWordAttachments": {"教室一": [first], "教室二": [first, second]},
            "roomDesignDocuments": {"教室一": {key: [drawing] for key in ("rendering", "topology", "strong_current", "weak_current")},
                                    "教室二": {"rendering": [drawing, other]}}})
        original = deepcopy(template.payload)
        detail = self.response_data(solution_templates(self.request(), template.pk))
        self.assertEqual(detail["attachment_scope"], "template")
        self.assertEqual(detail["payload"]["templateWordAttachments"], [first, second])
        self.assertEqual(detail["payload"]["templateDesignDocuments"]["rendering"], [drawing, other])
        for key in ("topology", "strong_current", "weak_current"):
            self.assertEqual(detail["payload"]["templateDesignDocuments"][key], [drawing])
        self.assertNotIn("roomWordAttachments", detail["payload"])
        template.refresh_from_db()
        self.assertEqual(template.payload, original)
        # Legacy draft data is also projected on read without rewriting its revision.
        draft = SolutionTemplateWorkingDraft.objects.create(template=template, user=self.user, payload=deepcopy(original))
        result = self.response_data(solution_template_working_draft(self.request(), template.pk))
        self.assertEqual(result["payload"]["templateWordAttachments"], [first, second])
        self.assertEqual(result["revision"], draft_revision(draft, template))
        draft.refresh_from_db()
        self.assertEqual(draft.payload, original)
        # A different save may already have adopted the new format while this
        # user's private legacy draft still contains its own pending changes.
        template.payload = {"items": [], "templateWordAttachments": [], "templateDesignDocuments": {}}
        template.save()
        result = self.response_data(solution_template_working_draft(self.request(), template.pk))
        self.assertEqual(result["payload"]["templateWordAttachments"], [first, second])
        self.assertEqual(result["payload"]["templateDesignDocuments"]["rendering"], [drawing, other])

    def test_company_shared_empty_is_authoritative_and_omitted_fields_are_preserved(self):
        file = self.response_data(self.upload(), 201)
        drawing = {"name": "效果.png", "url": "/drawing.png"}
        template = self.company_template({"items": [], "templateWordAttachments": [file],
            "templateDesignDocuments": {"rendering": [drawing]},
            "roomWordAttachments": {"旧教室": [file]}, "roomDesignDocuments": {"旧教室": {"rendering": [drawing]}}})
        revision = draft_revision(None, template)
        omitted = self.response_data(solution_template_working_draft(self.request("put", {
            "items": [], "_draft_revision": revision,
        }), template.pk))
        draft = SolutionTemplateWorkingDraft.objects.get(template=template, user=self.user)
        self.assertEqual(draft.payload["templateWordAttachments"], [file])
        self.assertEqual(draft.payload["templateDesignDocuments"]["rendering"], [drawing])
        cleared = self.response_data(solution_template_working_draft(self.request("put", {
            "items": [], "templateWordAttachments": [], "templateDesignDocuments": {},
            "roomWordAttachments": {"旧教室": [file]}, "roomDesignDocuments": {"旧教室": {"rendering": [drawing]}},
            "_draft_revision": omitted["revision"],
        }), template.pk))
        # An older client submitting stale classroom maps cannot bring files back.
        stale = self.response_data(solution_template_working_draft(self.request("put", {
            "items": [], "roomWordAttachments": {"旧教室": [file]}, "_draft_revision": cleared["revision"],
        }), template.pk))
        saved = self.response_data(solution_templates(self.request("put", {
            "_draft_revision": stale["revision"],
        }), template.pk))
        self.assertEqual(saved["payload"]["templateWordAttachments"], [])
        self.assertTrue(all(not files for files in saved["payload"]["templateDesignDocuments"].values()))
        self.assertNotIn("roomWordAttachments", saved["payload"])
        self.assertNotIn("roomDesignDocuments", saved["payload"])
        self.assertTrue((_root() / file["id"] / "original.docx").exists())
        self.assertFalse(SolutionTemplateWorkingDraft.objects.filter(template=template).exists())

    def test_company_excel_room_replacement_keeps_legacy_shared_attachments(self):
        file = self.response_data(self.upload(), 201)
        drawing = {"name": "效果.png", "url": "/drawing.png"}
        template = self.company_template({"items": [], "roomWordAttachments": {"旧教室": [file]},
            "roomDesignDocuments": {"旧教室": {"rendering": [drawing]}}})

        def replace_rooms(uploaded, user, product, base, tracker, **kwargs):
            # The real Excel parser retains non-room JSON but filters old room
            # maps when the imported workbook replaces the classroom names.
            return {**base, "items": [], "extraClassrooms": [{"name": "新教室"}],
                    "roomWordAttachments": {}, "roomDesignDocuments": {}}, {"temp_created_ids": []}

        with patch("maijie_mall_api.views_templates._parse_solution_excel", side_effect=replace_rooms):
            result = self.response_data(import_solution_template_draft(self.request("post", {
                "file": SimpleUploadedFile("教室替换.xlsx", b"isolated-parser-fixture"),
                "_draft_revision": draft_revision(None, template),
            }, multipart=True), template.pk))
        self.assertEqual(result["payload"]["templateWordAttachments"], [file])
        self.assertEqual(result["payload"]["templateDesignDocuments"]["rendering"], [drawing])
        self.assertNotIn("roomWordAttachments", result["payload"])

    def test_company_copy_conversion_and_instantiation_keep_independent_room_references(self):
        for business in ("project", "product"):
            with self.subTest(business=business):
                files = [self.response_data(self.upload(), 201), self.response_data(self.upload(document_type="construction"), 201)]
                drawing = {"name": "效果.png", "url": "/drawing.png"}
                personal = SolutionTemplate.objects.create(name="个人来源", scope="personal", business_type=business,
                    owner=self.user, payload={"items": [], "extraClassrooms": [{"name": "教室一"}, {"name": "教室二"}],
                        "roomWordAttachments": {"教室一": [files[0]], "教室二": [files[1]]},
                        "roomDesignDocuments": {"教室一": {"rendering": [drawing]}}})
                company = self.response_data(solution_templates(self.request("post", {"scope": "company", "source_template_id": personal.pk})), 201)
                self.assertEqual(company["payload"]["templateWordAttachments"], files)
                copy = self.response_data(solution_templates(self.request("post", {"scope": "personal", "source_template_id": company["id"]})), 201)
                names = ["教室一", "教室二"] if business == "project" else ["未分组"]
                self.assertNotIn("templateWordAttachments", copy["payload"])
                for name in names:
                    self.assertEqual(copy["payload"]["roomWordAttachments"][name], files)
                    if business == "project":
                        self.assertEqual(copy["payload"]["roomDesignDocuments"][name]["rendering"], [drawing])
                target = Opportunity.objects.create(name="共享附件套用", owner=self.user, created_by=self.user,
                    order_type="项目销售" if business == "project" else "产品销售")
                instantiated = self.response_data(solution_templates(self.request("post", {
                    "opportunity_id": target.pk,
                }), company["id"], action="instantiate"), 201)
                solution = Solution.objects.get(pk=instantiated["id"])
                for name in names:
                    self.assertEqual(solution.classroom_configs[name]["word_attachments"], files)
                # Removing a target-room reference has no effect on any source.
                solution.classroom_configs[names[0]]["word_attachments"] = []
                solution.save()
                source = self.response_data(solution_templates(self.request(), company["id"]))
                self.assertEqual(source["payload"]["templateWordAttachments"], files)
                self.assertEqual(self.consume(solution_word_attachments(self.request(), company["id"], kind="template", file_id=files[0]["id"])), word_document())
                if business == "project":
                    self.assertEqual(solution.classroom_configs[names[1]]["word_attachments"], files)

    def test_company_shared_access_permissions_and_conflict_preserve_draft(self):
        template = self.company_template()
        file = self.response_data(self.upload(obj=template, kind="template"), 201)
        first = self.response_data(solution_template_working_draft(self.request("put", {
            "items": [], "templateWordAttachments": [file], "_draft_revision": draft_revision(None, template),
        }), template.pk))
        # A different user cannot access another user's private working draft.
        self.assertEqual(solution_word_attachments(self.request(user=self.other, admin=False), template.pk,
            kind="template", file_id=file["id"]).status_code, 403)
        stale = solution_template_working_draft(self.request("put", {
            "items": [], "templateWordAttachments": [], "_draft_revision": "stale",
        }), template.pk)
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(SolutionTemplateWorkingDraft.objects.get(template=template).payload["templateWordAttachments"], [file])
        saved = self.response_data(solution_templates(self.request("put", {
            "payload": {"items": []}, "_draft_revision": first["revision"],
        }), template.pk))
        permission, _ = Permission.objects.get_or_create(code="opportunity.menu", defaults={"name": "商机"})
        role = Role.objects.create(code="company_attachment_reader", name="模板附件查看")
        role.permissions.add(permission)
        self.other.roles.add(role)
        response = solution_word_attachments(self.request(user=self.other, admin=False), template.pk, kind="template", file_id=file["id"])
        self.assertEqual(self.consume(response), word_document())
        self.assertEqual(self.upload(obj=template, kind="template", user=self.other, admin=False).status_code, 403)
        self.assertEqual(saved["payload"]["templateWordAttachments"], [file])

    def test_company_guessed_private_file_and_invalid_shared_shape_are_rejected(self):
        private = SolutionTemplate.objects.create(name="私人附件", scope="personal", business_type="project", owner=self.other, payload={"items": []})
        file = self.response_data(self.upload(obj=private, kind="template", user=self.other), 201)
        company = self.company_template()
        for files, expected in (([file], 404), ({"not": "a list"}, 422), ([{"id": "missing"}], 404)):
            response = solution_template_working_draft(self.request("put", {
                "items": [], "templateWordAttachments": files, "_draft_revision": draft_revision(None, company),
            }), company.pk)
            self.assertEqual(response.status_code, expected, response.content)
        self.assertFalse(SolutionTemplateWorkingDraft.objects.filter(template=company).exists())

    def test_guessed_foreign_file_cannot_be_injected_through_draft_or_version(self):
        template = SolutionTemplate.objects.create(name="私人附件模板", scope="personal", business_type="project", owner=self.other, payload={"items": []})
        file = self.response_data(self.upload(obj=template, kind="template", user=self.other), 201)
        payload = _solution_import_base_payload(self.solution, self.user)
        payload.update(roomWordAttachments={"教室一": [file]}, _draft_revision="0")
        self.assertEqual(solution_working_draft(self.request("put", payload), self.solution.pk).status_code, 404)
        response = solutions(self.request("post", {"name": "越权", "change_description": "猜测文件 ID", "items": payload["items"],
            "classroom_configs": {"教室一": {"word_attachments": [file]}}, "_draft_revision": "0"}), self.solution.pk, action="versions")
        self.assertEqual(response.status_code, 404)
        self.assertFalse(SolutionWorkingDraft.objects.filter(solution=self.solution).exists())

    def test_v0_privacy_and_personal_template_upload_permission(self):
        self.solution.version_no = 0
        self.solution.save()
        self.assertEqual(self.upload(user=self.other).status_code, 404)
        template = SolutionTemplate.objects.create(name="私人", scope="personal", business_type="project", owner=self.user, payload={"items": []})
        self.assertEqual(self.upload(obj=template, kind="template", user=self.other).status_code, 404)

    def test_preview_cache_failures_and_concurrency(self):
        file = self.response_data(self.upload(), 201)
        def convert(source, target):
            target.write_bytes(b"%PDF-1.4\npreview")
        with patch("maijie_mall_api.solution_word_attachments._convert_word", side_effect=convert) as converter:
            for _ in range(2):
                response = solution_word_attachments(self.request(), self.solution.pk, file_id=file["id"], preview=True)
                self.assertEqual(self.consume(response), b"%PDF-1.4\npreview")
                self.assertEqual(response["Content-Type"], "application/pdf")
            self.assertEqual(converter.call_count, 1)
        second = self.response_data(self.upload(content=word_document() + b"new bytes"), 201)
        with patch("maijie_mall_api.solution_word_attachments._convert_word", side_effect=ApiError("转换超时", 504, "WORD_PREVIEW_TIMEOUT")):
            response = solution_word_attachments(self.request(), self.solution.pk, file_id=second["id"], preview=True)
            self.assertEqual(response.status_code, 504)
        self.assertFalse(list((_root() / "previews").glob("*.tmp")))
        cache = _root() / "previews"
        with (cache / "slot-0.lock").open("a") as first, (cache / "slot-1.lock").open("a") as second_lock:
            fcntl.flock(first, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(second_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(ApiError) as raised:
                _preview(_metadata(second["id"]))
            self.assertEqual(raised.exception.code, "WORD_PREVIEW_BUSY")

    def test_conversion_timeout_kills_process_and_missing_service_has_actionable_error(self):
        source = Path(self.media.name) / "source.docx"
        source.write_bytes(word_document())
        with patch("maijie_mall_api.solution_word_attachments.shutil.which", return_value=None):
            with self.assertRaises(ApiError) as missing:
                _convert_word(source, source.with_suffix(".pdf"))
            self.assertEqual(missing.exception.code, "WORD_PREVIEW_UNAVAILABLE")
        with patch("maijie_mall_api.solution_word_attachments.shutil.which", return_value="/usr/bin/libreoffice"), \
             patch("maijie_mall_api.solution_word_attachments.subprocess.Popen") as popen, \
             patch("maijie_mall_api.solution_word_attachments.os.killpg") as kill:
            popen.return_value.pid = 999999
            popen.return_value.communicate.side_effect = [subprocess.TimeoutExpired("libreoffice", 60), (b"", b"")]
            with self.assertRaises(ApiError) as timed_out:
                _convert_word(source, source.with_suffix(".pdf"))
            self.assertEqual(timed_out.exception.code, "WORD_PREVIEW_TIMEOUT")
            kill.assert_called_once()

    def test_real_legacy_word_fixture_is_accepted(self):
        fixture = Path(__file__).parent / "testdata" / "solution-word.doc"
        response = self.upload(name="旧版方案.doc", content=fixture.read_bytes())
        self.response_data(response, 201)

    def test_real_encrypted_and_damaged_documents_are_rejected(self):
        fixture = Path(__file__).parent / "testdata" / "solution-word-encrypted.docx"
        response = self.upload(content=fixture.read_bytes())
        self.assertEqual(response.status_code, 422)
        self.assertEqual(json.loads(response.content)["code"], "ENCRYPTED_WORD")
        # A valid ZIP container with corrupt Word XML must not pass validation.
        broken = BytesIO()
        with ZipFile(BytesIO(word_document())) as original, ZipFile(broken, "w", ZIP_DEFLATED) as output:
            for name in original.namelist():
                output.writestr(name, b"<w:document>broken" if name == "word/document.xml" else original.read(name))
        response = self.upload(content=broken.getvalue())
        self.assertEqual(response.status_code, 422)
        self.assertEqual(json.loads(response.content)["code"], "INVALID_WORD")
        self.assertFalse(list(_root().glob("*/metadata.json")))
