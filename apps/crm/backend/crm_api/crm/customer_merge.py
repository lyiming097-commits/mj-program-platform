"""Transactional maintenance of explicitly reviewed customer groups (no fuzzy matching)."""
import json
import os
import uuid
from collections import Counter
from pathlib import Path

from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from django.db.models import F
from django.utils import timezone

from .. import models as m
from .customer_personnel import personnel_snapshot, retain_customer_personnel


def snapshot(item):
    return json.loads(json.dumps({f.attname: getattr(item, f.attname) for f in item._meta.concrete_fields}, cls=DjangoJSONEncoder))


def _replace_exact(value, mapping):
    if isinstance(value, str):
        return mapping.get(value, value)
    if isinstance(value, list):
        return [_replace_exact(v, mapping) for v in value]
    if isinstance(value, dict):
        return {k: _replace_exact(v, mapping) for k, v in value.items()}
    return value


def _live_relations():
    # Historical daily snapshots deliberately retain the identity captured that day.
    relations = [(r.related_model, r.field.attname) for r in m.CrmCustomer._meta.related_objects
                 if r.related_model not in (m.CrmCustomerNameKey, m.CrmCustomerMergeAlias,
                                            m.CrmCustomerRegistryProfile, m.CrmCustomerRegistryRunItem,
                                            m.CrmCustomerPortrait, m.CrmWorkLogCompanyRating)]
    return relations + [(m.CrmOpportunity, "dealer_customer_id"), (m.CrmContract, "customer_id")]


def merge_reviewed_customers(plan, *, apply=False, backup_dir="/app/files/admin-repairs", verified_identity=None):
    from .views import _normalize_customer_name_for_dedupe, _sync_customer_derived_metrics, _bump_crm_default_cache_versions

    groups = plan.get("groups")
    if not isinstance(groups, list) or not groups:
        raise ValueError("缺少明确的客户合并分组")
    if verified_identity is not None:
        from .customer_registry import valid_credit_no
        if (len(groups) != 1 or not valid_credit_no(verified_identity.get("creditNo", ""))
                or not verified_identity.get("evidenceId") or not verified_identity.get("companyName")):
            raise ValueError("工商合并必须具备完整主体代码及持久查询证据")
    all_ids = [uid for g in groups for uid in [g["target"], *g["sources"]]]
    if len(all_ids) != len(set(all_ids)) or any(not g["sources"] or not g.get("reason") for g in groups):
        raise ValueError("客户不可跨组合并、合并自身或缺少核验依据")
    batch = "customer-merge-" + uuid.uuid4().hex
    report = {"batchId": batch, "applied": False, "groups": [], "counts": {}, "jsonChanges": []}
    counts = Counter()
    mapping = {source: g["target"] for g in groups for source in g["sources"]}
    touched_worklogs = set()
    with transaction.atomic():
        if connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL lock_timeout = '10s'")
                cursor.execute("SET LOCAL statement_timeout = '120s'")
                cursor.execute("SELECT pg_advisory_xact_lock(742913068)")
        customers = {c.pk: c for c in m.CrmCustomer.objects.select_for_update().filter(pk__in=all_ids).order_by("pk")}
        if len(customers) != len(all_ids):
            raise ValueError("客户已不存在，请重新核对")
        already = dict(m.CrmCustomerMergeAlias.objects.filter(source_id__in=mapping).values_list("source_id", "target_id"))
        if already == mapping:
            return {"applied": False, "alreadyApplied": True, "groups": len(groups)}
        if already or m.CrmCustomerMergeAlias.objects.filter(source_id__in=[g['target'] for g in groups]).exists():
            raise ValueError("分组已有部分合并或目标已合并，请重新核对")
        for g in groups:
            for uid in [g["target"], *g["sources"]]:
                customer = customers[uid]
                if customer.business_info_locked:
                    raise ValueError(f"客户 {customer.name} 的工商信息已锁定，请先由 CRM 管理员解锁后再合并")
                if customer.deleted_at or snapshot(customer)["updated_at"] != g.get("expected", {}).get(uid):
                    raise ValueError(f"客户 {customer.name} 已变化，请重新核对后再合并")
        employees = {e.pk: e for e in m.Employee.objects.all()}
        active = {uid for uid, e in employees.items() if e.status == m.Employee.STATUS_ACTIVE and e.account_status == m.Employee.ACCOUNT_ENABLED}
        relations = _live_relations()
        now = timezone.now()
        for g in groups:
            target = customers[g["target"]]
            sources = [customers[uid] for uid in g["sources"]]
            members = [target, *sources]
            profiles = list(m.CrmCustomerRegistryProfile.objects.select_for_update().filter(customer_id__in=[c.pk for c in members]))
            if len(profiles) > 1 and verified_identity is None:
                raise ValueError(f"{target.name} 的待合并记录存在多份规范主体信息，请先核验主体后再合并")
            if verified_identity and any(p.credit_no and p.credit_no != verified_identity["creditNo"] for p in profiles):
                raise ValueError("待合并客户的主体代码存在冲突")
            audit = {"reason": g["reason"], "targetBefore": snapshot(target), "sourcesBefore": [snapshot(s) for s in sources], "registryBefore": [snapshot(p) for p in profiles], "moved": {}, "conflicts": {}}
            personnel_before = [personnel_snapshot(c) for c in members]
            archive = {p["key"]: p for c in members for p in (c.historical_personnel or [])}
            target.historical_personnel = list(archive.values())
            # Blank fields can be filled. Nonempty disagreements remain in the
            # source tombstone and audit, and are listed in the retained history.
            ignore = {"customer_id", "name", "owner", "owner_user_id", "participants", "participant_user_ids", "deleted_at", "created_by", "created_at", "updated_at", "historical_revenue", "current_revenue", "this_year_revenue", "opportunity_count", "last_visit_date", "remark"}
            for field in m.CrmCustomer._meta.concrete_fields:
                key = field.attname
                if key in ignore or key == "historical_personnel":
                    continue
                for source in sources:
                    old, new = getattr(target, key), getattr(source, key)
                    if not old and new:
                        setattr(target, key, new)
                    elif old and new and old != new:
                        audit["conflicts"].setdefault(key, []).append({"source": source.pk, "retained": old, "other": new})
            remarks = [target.remark] if target.remark else []
            for source in sources:
                if source.remark and source.remark not in remarks:
                    remarks.append(source.remark)
            target.remark = "\n\n".join(remarks)
            if verified_identity:
                from .customer_registry_batch import append_original_names
                target.name = verified_identity["companyName"]
                target.remark = append_original_names(target.remark, [audit["targetBefore"]["name"], *(s.name for s in sources)], target.name)
                target.tax_number = verified_identity["creditNo"]
                audit["registryEvidence"] = verified_identity
            owners = [c.owner_user_id for c in members if c.owner_user_id in active]
            if not target.owner_user_id and owners:
                target.owner_user_id = owners[0]
                target.owner = employees[owners[0]].name
            participant_ids = list(dict.fromkeys(uid for c in members for uid in [c.owner_user_id, *(c.participant_user_ids or [])] if uid in active))
            # Existing unknown identities are preserved for later review; no new
            # departed identities are exposed by merging a source record.
            for uid in target.participant_user_ids or []:
                if uid not in employees and uid not in participant_ids:
                    participant_ids.append(uid)
            target.participant_user_ids = participant_ids
            target.participants = [employees[uid].name for uid in participant_ids if uid in employees]
            for previous in personnel_before:
                retain_customer_personnel(target, previous=previous, reason="客户合并保留原人员", employees=employees)
            if len(target.participant_user_ids) != len(target.participants):
                raise ValueError(f"{target.name} 存在未解析的客户相关人，请先核实身份")
            target.updated_at = now
            target.full_clean(validate_unique=False, validate_constraints=False)
            source_ids = [s.pk for s in sources]
            portraits = list(m.CrmCustomerPortrait.objects.select_for_update().filter(
                customer_id__in=[target.pk, *source_ids]).order_by("customer_id"))
            portrait_data = [portrait.data for portrait in portraits if portrait.data]
            if any(data != portrait_data[0] for data in portrait_data[1:]):
                raise ValueError(f"{target.name} 的待合并客户画像内容不同，请先人工核对并合并画像")
            merged_portrait_data = portrait_data[0] if portrait_data else {}
            portrait_attachments = list(m.CrmCustomerPortraitAttachment.objects.select_for_update().filter(
                portrait_id__in=[portrait.pk for portrait in portraits]).order_by("pk"))
            product_keys = {
                str(product.get("slotKey") or "") for product in merged_portrait_data.get("cooperationProducts", [])
                if isinstance(product, dict)
            }
            if any(attachment.product_key not in product_keys for attachment in portrait_attachments):
                raise ValueError(f"{target.name} 的客户画像附件未对应合作产品，请先人工核对")
            audit["portraitBefore"] = [snapshot(portrait) for portrait in portraits]
            audit["portraitAttachmentBefore"] = [{
                "attachmentId": str(attachment.pk), "portraitId": attachment.portrait_id,
                "productKey": attachment.product_key, "storedPath": attachment.file.name,
                "name": attachment.name, "size": attachment.size,
            } for attachment in portrait_attachments]
            if portraits:
                counts["CrmCustomerPortrait.customer_id"] += len(portraits) - int(any(
                    portrait.customer_id == target.pk for portrait in portraits))
                counts["CrmCustomerPortraitAttachment.portrait_id"] += sum(
                    attachment.portrait_id != target.pk for attachment in portrait_attachments)
                if apply:
                    target_portrait = next((portrait for portrait in portraits if portrait.customer_id == target.pk), None)
                    if target_portrait is None:
                        target_portrait = m.CrmCustomerPortrait.objects.create(
                            customer=target, data=merged_portrait_data,
                            revision=max(portrait.revision for portrait in portraits) + 1,
                            updated_by="system:customer-merge",
                        )
                    else:
                        target_portrait.data = merged_portrait_data
                        target_portrait.revision = max(portrait.revision for portrait in portraits) + 1
                        target_portrait.updated_by = "system:customer-merge"
                        target_portrait.save(update_fields=["data", "revision", "updated_by", "updated_at"])
                    m.CrmCustomerPortraitAttachment.objects.filter(
                        portrait_id__in=source_ids).update(portrait=target_portrait)
                    m.CrmCustomerPortrait.objects.filter(customer_id__in=source_ids).delete()
            ratings = list(m.CrmWorkLogCompanyRating.objects.select_for_update().filter(
                customer_id__in=[target.pk, *source_ids]).order_by("customer_id"))
            rating_profiles = [rating.profile for rating in ratings if rating.profile]
            if any(profile != rating_profiles[0] for profile in rating_profiles[1:]):
                raise ValueError(f"{target.name} 的待合并公司评级内容不同，请先人工核对并合并评级")
            audit["companyRatingBefore"] = [snapshot(rating) for rating in ratings]
            if ratings:
                counts["CrmWorkLogCompanyRating.customer_id"] += len(ratings) - int(any(
                    rating.customer_id == target.pk for rating in ratings))
                if apply:
                    target_rating = next((rating for rating in ratings if rating.customer_id == target.pk), None)
                    if target_rating is None:
                        m.CrmWorkLogCompanyRating.objects.create(
                            customer=target, profile=rating_profiles[0] if rating_profiles else {},
                            revision=max(rating.revision for rating in ratings) + 1,
                            updated_by="system:customer-merge",
                        )
                    else:
                        target_rating.profile = rating_profiles[0] if rating_profiles else {}
                        target_rating.revision = max(rating.revision for rating in ratings) + 1
                        target_rating.updated_by = "system:customer-merge"
                        target_rating.save(update_fields=["profile", "revision", "updated_by", "updated_at"])
                    m.CrmWorkLogCompanyRating.objects.filter(customer_id__in=source_ids).delete()
            registrations = list(m.CrmWorkLogCustomerRegistration.objects.select_for_update().select_related(
                "detail").filter(detail__customer_id__in=[target.pk, *source_ids]).order_by("pk"))
            registration_counts = Counter(row.work_log_id for row in registrations)
            if any(count > 1 for count in registration_counts.values()):
                raise ValueError(f"{target.name} 在同一天有多份客户登记，请先人工核对登记信息")
            source_registrations = [row for row in registrations if row.detail.customer_id in source_ids]
            target_key = f"id:{target.pk}"
            if source_registrations and m.CrmWorkLogCustomerRegistration.objects.filter(
                work_log_id__in=[row.work_log_id for row in source_registrations], customer_key=target_key,
            ).exclude(pk__in=[row.pk for row in source_registrations]).exists():
                raise ValueError(f"{target.name} 在同一天有重复客户登记，请先人工核对登记信息")
            audit["customerRegistrationsBefore"] = [
                {"id": row.pk, "workLogId": row.work_log_id, "customerKey": row.customer_key,
                 "detailId": row.detail_id} for row in source_registrations
            ]
            counts["CrmWorkLogCustomerRegistration.customer_key"] += len(source_registrations)
            if apply:
                m.CrmWorkLogCustomerRegistration.objects.filter(
                    pk__in=[row.pk for row in source_registrations]).update(customer_key=target_key)
            for model, attname in relations:
                qs = model.objects.select_for_update().filter(**{attname + "__in": source_ids}).order_by("pk")
                rows = list(qs)
                if not rows:
                    continue
                audit["moved"][f"{model.__name__}.{attname}"] = [snapshot(row) for row in rows]
                counts[f"{model.__name__}.{attname}"] += len(rows)
                if model is m.CrmWorkLogVisitDetail:
                    touched_worklogs.update(row.work_log_id for row in rows)
                if apply:
                    updates = {attname: target.pk}
                    name_field = attname[:-3] + "_name"
                    if any(f.name == name_field for f in model._meta.concrete_fields):
                        updates[name_field] = target.name
                    if any(f.name == "updated_at" for f in model._meta.concrete_fields):
                        updates["updated_at"] = now
                    qs.update(**updates)
            history = list(m.CrmHistoryLog.objects.select_for_update().filter(module="customer", target_id__in=source_ids).order_by("pk"))
            audit["historyBefore"] = [snapshot(row) for row in history]
            audit["nameKeysBefore"] = list(m.CrmCustomerNameKey.objects.filter(customer_id__in=[target.pk, *source_ids]).values())
            normalized = _normalize_customer_name_for_dedupe(target.name)
            if not normalized or m.CrmCustomerNameKey.objects.filter(normalized_name=normalized).exclude(customer_id__in=[target.pk, *source_ids]).exists():
                raise ValueError(f"{target.name} 与分组外客户的名称索引冲突，请先核实")
            audit = json.loads(json.dumps(audit, cls=DjangoJSONEncoder))
            report["groups"].append({"target": target.pk, "name": target.name, "sources": source_ids, "audit": audit})
            if apply:
                target.save()
                if verified_identity:
                    # Clear source codes first: the unique constraint also covers tombstones.
                    m.CrmCustomerRegistryProfile.objects.filter(customer_id__in=source_ids).update(
                        credit_no="", verification_status="unverified", revision=F("revision") + 1, updated_at=now)
                    profile = next((p for p in profiles if p.customer_id == target.pk), None)
                    profile = profile or m.CrmCustomerRegistryProfile(customer=target, revision=0)
                    profile.source, profile.credit_no = "registry", verified_identity["creditNo"]
                    profile.verification_status, profile.query_request_id = "verified", verified_identity["evidenceId"]
                    profile.verified_at, profile.updated_by, profile.revision = now, "system:registry-normalization", profile.revision + 1
                    profile.save()
                elif profiles and profiles[0].customer_id != target.pk:
                    m.CrmCustomerRegistryProfile.objects.filter(pk=profiles[0].pk).update(customer_id=target.pk)
                m.CrmCustomerNameKey.objects.filter(customer_id__in=[target.pk, *source_ids]).delete()
                m.CrmCustomerNameKey.objects.create(normalized_name=normalized, customer=target)
                m.CrmHistoryLog.objects.filter(pk__in=[h.pk for h in history]).update(target_id=target.pk)
                m.CrmCustomer.objects.filter(pk__in=source_ids).update(deleted_at=now, updated_at=now)
                # Flatten previous aliases if a former target is merged later.
                m.CrmCustomerMergeAlias.objects.filter(target_id__in=source_ids).update(target=target)
                for source in sources:
                    m.CrmCustomerMergeAlias.objects.create(source=source, target=target, batch_id=batch, audit=audit)
                conflict_note = "；原记录差异保留：" + json.dumps(audit["conflicts"], ensure_ascii=False) if audit["conflicts"] else ""
                m.CrmHistoryLog.objects.create(module="customer", target_id=target.pk, target_name=target.name, action="merge", actor_name="系统（按用户要求合并）", actor_user_id="customer-merge-maintenance", summary=f"合并重复客户：{'、'.join(s.name + '（' + s.pk + '）' for s in sources)} → {target.name}（{target.pk}）。原销售加入客户相关人，原拜访人和商机负责人不变。批次：{batch}" + conflict_note)
        # Scan the live structured records once; IDs embedded in contact IDs,
        # free-form text, historical snapshots and imported source payloads stay intact.
        for model in (m.CrmOpportunity, m.CrmContract, m.CrmInvoiceApplication, m.CrmPaymentRecord, m.CrmWorkLogVisitDetail):
            fields = [f.name for f in model._meta.concrete_fields if f.get_internal_type() == "JSONField"]
            for item in model.objects.only(model._meta.pk.name, *fields).iterator(chunk_size=500):
                changes = {f: _replace_exact(getattr(item, f), mapping) for f in fields if _replace_exact(getattr(item, f), mapping) != getattr(item, f)}
                if not changes:
                    continue
                report["jsonChanges"].append({"model": model.__name__, "pk": item.pk, "before": {f: getattr(item, f) for f in changes}, "after": changes})
                if apply:
                    # Optimistic check protects a concurrently edited JSON payload.
                    qs = model.objects.filter(pk=item.pk, **{f: getattr(item, f) for f in changes})
                    if qs.update(**changes, updated_at=now) != 1:
                        raise ValueError("关联明细正在被编辑，合并已回滚，请重新执行")
        report["counts"] = dict(counts)
        if apply:
            for model, attname in relations:
                if model.objects.filter(**{attname + "__in": list(mapping)}).exists():
                    raise ValueError(f"{model.__name__} 仍有旧客户关联，合并已回滚")
            m.CrmWorkLog.objects.filter(pk__in=touched_worklogs).update(revision=F("revision") + 1, content_hash="", updated_at=now)
            _sync_customer_derived_metrics(all_ids)
            if verified_identity:
                from .customer_names import sync_customer_references
                sync_customer_references(customers[groups[0]["target"]])
            report["applied"] = True
            backup = Path(backup_dir)
            backup.mkdir(parents=True, exist_ok=True)
            path = backup / f"{batch}.json"
            report["auditPath"] = str(path)
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as handle:
                json.dump(report, handle, cls=DjangoJSONEncoder, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            transaction.on_commit(_bump_crm_default_cache_versions)
        else:
            transaction.set_rollback(True)
    return report
