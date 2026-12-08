import hashlib
import json
import os

from django.core.management.base import BaseCommand, CommandError

from crm_api.models import LegacyCompanyEntity


class Command(BaseCommand):
    help = "Export the retired company source for import into platform management; does not modify CRM."

    def add_arguments(self, parser):
        parser.add_argument("output")

    def handle(self, *args, **options):
        records = []
        for item in LegacyCompanyEntity.objects.order_by("id"):
            records.append({
                **{field: getattr(item, field) for field in (
                    "id", "category", "company_name", "tax_number", "bank_name", "bank_account",
                    "address", "phone", "created_by", "updated_by",
                )},
                "created_at": item.created_at.isoformat(), "updated_at": item.updated_at.isoformat(),
            })
        canonical = json.dumps(records, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        fingerprint = hashlib.sha256(canonical.encode()).hexdigest()
        payload = {"format": "platform-company-entities/v1", "source": "crm-legacy", "count": len(records),
                   "fingerprint": fingerprint, "records": records}
        try:
            fd = os.open(options["output"], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(payload, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
        except OSError as exc:
            raise CommandError(f"Cannot create export: {exc}") from exc
        self.stdout.write(f"Exported {len(records)} records; fingerprint={fingerprint}")
