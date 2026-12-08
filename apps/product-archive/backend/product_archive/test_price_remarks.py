import json
from django.test import TestCase
from . import price_modifications as modifications, price_workflow as workflow, price_submissions as submissions, views
from .models import ProductArchivePriceModification as Draft, ProductArchivePriceSubmission as Submission, ProductArchivePriceRelease as Release, ProductArchiveHistory as History
from .test_price_releases import PriceReleaseFixture
from .price_releases import price_release_detail
from .test_support import set_business_identity


class PriceRemarkTests(PriceReleaseFixture, TestCase):
    def note(self, stage, text, user="ADMIN", **extra):
        self.first.refresh_from_db()
        row = Draft.objects.filter(product=self.first).first() if stage == "modification" else Submission.objects.filter(product=self.first, stage=stage).first()
        data = {"revision": views.item_revision(row) if row else "", "productRevision": views.item_revision(self.first), "remark": text, **extra}
        if stage != "modification":
            data["stage"] = stage
        req = self.factory.patch("/", json.dumps(data), content_type="application/json")
        if user != "ADMIN":
            set_business_identity(req, user)
        req.auth_user_name = "交接人"
        return (modifications.price_modification_detail if stage == "modification" else workflow.price_workflow_queue_detail)(req, self.first.pk)

    def test_three_stage_remarks_follow_product_to_immutable_release(self):
        self.save_and_include(self.first, a1Approved=2600)
        self.assertEqual(self.note("modification", "请核对成本\n材料价格已调整").status_code, 200)
        self.assertFalse(Submission.objects.exists())
        self.submit(advance=False)
        row = workflow.queue_items(self.request(), "validation")[0]
        self.assertEqual(row["remarks"]["modification"]["text"], "请核对成本\n材料价格已调整")
        self.assertEqual(self.note("validation", "已核对，请确认发布").status_code, 200)
        self.assertEqual(self.submission_payload()["items"], [])
        self.advance()
        self.assertEqual(self.note("approval", "同意按本价格发布").status_code, 200)
        self.assertEqual(len(self.pending()[0]["remarks"]), 3)
        self.assertEqual(self.publish().status_code, 200)
        notes = Release.objects.get().products[0]["remarks"]
        self.assertEqual(set(notes), {"modification", "validation", "approval"})
        self.assertEqual(notes["validation"]["authorName"], "交接人")
        response = price_release_detail(self.request(), Release.objects.get().pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["release"]["products"][0]["remarks"], notes)
        self.note("modification", "下一批备注")
        self.assertEqual(Release.objects.get().products[0]["remarks"], notes)
        self.first.refresh_from_db()
        self.assertNotIn("remarks", self.first.payload)

    def test_remark_only_rows_submit_and_no_price_version_or_catalog_change(self):
        original = views.item_revision(self.first)
        self.assertEqual(self.note("modification", "仅交接说明").status_code, 200)
        self.assertEqual(self.submission_payload()["items"], [])
        self.include(self.first)
        self.assertEqual(len(self.submission_payload()["items"]), 1)
        self.submit()
        self.assertEqual(self.publish().status_code, 200)
        self.first.refresh_from_db()
        self.assertEqual(views.item_revision(self.first), original)
        self.assertFalse(Release.objects.exists())
        self.assertFalse(Submission.objects.exists())
        history = History.objects.filter(action="发版核验发布").latest("id")
        self.assertIn("仅交接说明", json.dumps(history.payload, ensure_ascii=False))
        self.assertEqual(self.submission_payload()["items"], [])

    def test_unsubmitted_new_note_survives_publication_and_direct_stages_are_isolated(self):
        self.save_and_include(self.first, a1Approved=2600)
        self.note("modification", "已提交备注")
        self.submit()
        self.note("modification", "未提交的新备注")
        self.assertEqual(self.publish().status_code, 200)
        draft = Draft.objects.get(product=self.first)
        self.assertEqual(draft.remarks["modification"]["text"], "未提交的新备注")
        self.assertEqual(draft.status, "draft")
        self.assertEqual(self.submission_payload()["items"], [])
        self.include(self.first)
        self.assertEqual(len(self.submission_payload()["items"]), 1)
        self.note("validation", "校验独立备注")
        self.note("approval", "审核独立备注")
        self.assertEqual(set(Submission.objects.get(product=self.first, stage="validation").remarks), {"validation"})
        self.assertEqual(set(Submission.objects.get(product=self.first, stage="approval").remarks), {"approval"})

    def test_receiver_note_cannot_be_overwritten_and_old_revisions_conflict(self):
        self.save_and_include(self.first, a1Approved=2600)
        self.note("modification", "版本一")
        self.submit(advance=False)
        self.note("validation", "请保留我的核对说明")
        self.note("modification", "版本二")
        self.include(self.first)
        response = submissions.price_submission_list(self.request("post", self.submission_payload()))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(Submission.objects.get().remarks["validation"]["text"], "请保留我的核对说明")
        self.assertEqual(self.note("validation", "覆盖", revision="old").status_code, 409)
        # Clear the local note and reset prices to release the receiver's work.
        self.note("validation", "", priceInfo={"a1Approved": 2500})
        self.submit(advance=False)
        self.assertEqual(Submission.objects.get().remarks["modification"]["text"], "版本二")

    def test_notes_respect_stage_domain_field_rights_and_reject_forgery(self):
        self.assertEqual(self.note("validation", "越权", user="EDITOR").status_code, 403)
        self.assertEqual(self.note("modification", "越权", user="OUTSIDER").status_code, 403)
        self.editor.field_permissions = {f"priceInfo.{key}": "readonly" for key in modifications.PRICE_KEYS}
        self.editor.save()
        self.assertEqual(self.note("modification", "越权", user="EDITOR").status_code, 403)
        for value in (None, {}, 123, "字" * 2001, "含\x00字符"):
            self.assertEqual(self.note("modification", value).status_code, 400)
        self.assertEqual(self.note("modification", "正文", remarks={"validation": {"text": "伪造"}}).status_code, 400)
        self.assertFalse(Draft.objects.exists())

    def test_note_save_never_rebases_stale_price_draft(self):
        self.save_and_include(self.first, a1Approved=2600)
        self.submit(advance=False)
        old_base = Submission.objects.get().base_revision
        self.first.payload["priceInfo"]["a1Approved"] = 2700
        self.first.save()
        self.assertEqual(self.note("validation", "等待重新核对").status_code, 200)
        self.assertEqual(Submission.objects.get().base_revision, old_base)
        self.assertTrue(workflow.queue_items(self.request(), "validation")[0]["sourceChanged"])
        self.assertEqual(self.note("modification", "待核对").status_code, 200)
        draft = Draft.objects.get()
        self.assertTrue(modifications.price_source_changed(self.first, draft.base_revision))
