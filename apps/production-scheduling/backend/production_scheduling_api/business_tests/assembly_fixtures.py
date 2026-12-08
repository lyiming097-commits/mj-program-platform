from uuid import uuid4
from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from ..assembly.models import AssemblySheet
from ..workshops.models import WorkshopTask, Workshop


class AssemblyFixtures(WorkshopFixtures):
    def setUp(self):
        super().setUp()
        self.setup_workshops()

    def draft(self, product, quantity="10", user="manager"):
        from .process_fixtures import sample_assembly_route
        sample_assembly_route(product.item)
        task = product.task
        task.refresh_from_db()
        group = Workshop.objects.get(ledger=self.ledger, code="assembly").resources.first()
        return self.api("post", "assembly/sheets", {**self.cmd(task), "taskId": str(task.pk), "documentDate": self.due, "taskType": "standard", "purposes": ["订单生产"], "contractName": task.title, "orderNumber": task.number, "groupId": str(group.pk), "leaderUserId": "production", "compilerUserId": user, "lines": [{"taskProductId": str(product.pk), "quantity": quantity, "dueDate": self.due}]}, user=user)["item"]

    def dispatch(self, sheet, status=200, user="manager"):
        return self.api("post", f"assembly/sheets/{sheet['id']}/dispatch", {"operationId": str(uuid4()), "expectedVersion": sheet["version"], 'routeSignature':sheet['routeSignature']}, user=user, status=status)



