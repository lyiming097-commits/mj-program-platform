"""Real multi-purchaser intake setup shared by receipt and concurrency tests."""
from ..catalogs.models import ProductSeries
from .base import configure_category_purchaser
from ..tasks.models import ProcurementTask


def approved_multi(self, purchasers=("buyer", "buyer", "buyer2")):
    line = dict(itemId=str(self.item.pk), itemName=self.item.name, unit="件", quantity="1")
    task = self.task(self.demand(lines=[line, line, line])["taskIds"][0])
    series = ProductSeries.objects.create(code="SECOND", name="第二系列", default_purchaser_user_id="buyer2", created_by_user_id="manager")
    configure_category_purchaser(series, "buyer2")
    ProcurementTask.objects.get(pk=task["id"]).products.filter(pk=task["products"][-1]["id"]).update(series=series)
    task = self.task(task["id"])
    return self.api("post", f"tasks/{task['id']}/review", {
        "expectedVersion": task["version"], "sourceSignature": task["sourceSignature"],
        "decision": "approve", "ownerUserId": "handler",
        "assignments": [{"productId": p["id"], "purchaserUserId": purchasers[i]} for i, p in enumerate(task["products"])],
    })["item"]
