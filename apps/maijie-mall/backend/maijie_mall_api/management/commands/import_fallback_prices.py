import json

from django.core.management.base import BaseCommand, CommandError

from ...fallback_prices import activate_fallback_batch, parse_fallback_workbook


class Command(BaseCommand):
    help = "校验备用库物料并预览；--apply 激活独立兜底价格批次，不改产品或项目"

    def add_arguments(self, parser):
        parser.add_argument("workbook")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        try:
            parsed = parse_fallback_workbook(options["workbook"])
        except (ValueError, OSError) as exc:
            raise CommandError(str(exc)) from exc
        result = {key: value for key, value in parsed.items() if key != "materials"}
        result.update(unique_codes=len(parsed["materials"]),
                      conflicts=[{"kingdee_code": row["kingdee_code"], "fields": list(row["conflicts"]),
                                  "rows": row["source_rows"]} for row in parsed["materials"] if row["conflicts"]],
                      applied=False)
        if options["apply"]:
            batch, created = activate_fallback_batch(parsed)
            result.update(applied=True, batch_id=batch.pk, created=created)
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
