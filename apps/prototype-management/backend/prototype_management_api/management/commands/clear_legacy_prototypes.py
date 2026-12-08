"""Explicit cutover command; never called by startup or migrations."""
import hashlib
import json
import os
from itertools import chain
from pathlib import Path
from django.conf import settings
from django.core import serializers
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from prototype_management_api.prototypes.models import PrototypeRequirement, PrototypeVersion, PrototypeAttachment, PrototypeActivity

MODELS = (PrototypeRequirement, PrototypeVersion, PrototypeAttachment, PrototypeActivity)


class Command(BaseCommand):
    help = "统计旧原型数据；--apply --backup PATH 在验证备份后清理，仅涉及四个原型模型。"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--backup")

    def handle(self, *args, **options):
        if not options["apply"]:
            self.stdout.write(json.dumps({model._meta.label: model.objects.count() for model in MODELS}, ensure_ascii=False))
            return
        if getattr(settings, "PROTOTYPE_LEGACY_ENABLED", False):
            raise CommandError("请先停用旧原型接口（PROTOTYPE_LEGACY_ENABLED=false）。")
        if not options["backup"]:
            raise CommandError("清理必须指定新的 --backup 文件。")
        path = Path(options["backup"]).expanduser().resolve()
        if not path.parent.is_dir():
            raise CommandError("备份目录不存在。")
        with transaction.atomic():
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    tables = ", ".join(connection.ops.quote_name(model._meta.db_table) for model in MODELS)
                    cursor.execute("LOCK TABLE " + tables + " IN ACCESS EXCLUSIVE MODE")
            counts = {model._meta.label: model.objects.count() for model in MODELS}
            if not sum(counts.values()):
                self.stdout.write("旧原型数据已为空，无需再次清理。")
                return
            raw = serializers.serialize("json", chain.from_iterable(model.objects.order_by("pk") for model in MODELS)).encode()
            try:
                descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(descriptor, "wb") as stream:
                    stream.write(raw); stream.flush(); os.fsync(stream.fileno())
            except OSError as exc:
                raise CommandError("无法创建独立备份文件，未清理数据。") from exc
            verified = path.read_bytes()
            if hashlib.sha256(verified).digest() != hashlib.sha256(raw).digest() or len(list(serializers.deserialize("json", verified))) != sum(counts.values()):
                raise CommandError("备份验证失败，未清理数据。")
            for model in reversed(MODELS):
                # Versions protect attachments and requirements protect versions.
                model.objects.all().delete()
            self.stdout.write(json.dumps({"cleared": counts, "backup": str(path), "sha256": hashlib.sha256(raw).hexdigest()}, ensure_ascii=False))
