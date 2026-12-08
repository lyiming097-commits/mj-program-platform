from django.conf import settings
from django.db import DatabaseError

from ..models import AppConfigurationRevision, SalesOrderLine, SalesOrderRecord


CUTOVER_READY_KEY = "sales-record-cutover-ready"


def local_sales_records_ready() -> bool:
    """Return true only after cutover and the canonical order tables exist."""
    if not settings.LOCAL_SALES_RECORDS_ENABLED:
        return False
    try:
        # Evaluating the narrow queries verifies both tables and the columns
        # used to assemble the order document, including on an empty database.
        list(SalesOrderRecord.objects.values_list(
            "id",
            "details",
            "split_product_lines",
            "archived_at",
        )[:1])
        list(SalesOrderLine.objects.values_list(
            "id",
            "order_id",
            "kingdee_code",
        )[:1])
        return AppConfigurationRevision.objects.filter(key=CUTOVER_READY_KEY).exists()
    except DatabaseError:
        return False
