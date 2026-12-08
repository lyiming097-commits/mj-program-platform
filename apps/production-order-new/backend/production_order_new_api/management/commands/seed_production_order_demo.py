from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from production_order_new_api.models import (
    Contract,
    ContractLine,
    CrmOpportunityControl,
    CrmOpportunityOrderAllocation,
    OrderProduct,
    ProductionOrder,
)


DEMO_OPPORTUNITIES = [
    {
        "id": "DEMO-OPP-001",
        "name": "2026年校园科学实验室升级项目",
        "customer": "杭州市育才实验学校",
        "owner": "张敏",
        "stage": "成交",
        "status": "进行中",
        "amount": 386000,
        "products": [("LAB-KIT", "科学实验套装", "套"), ("LAB-DEMO", "教师演示包", "套")],
    },
    {
        "id": "DEMO-OPP-002",
        "name": "萧山创客教室一期建设",
        "customer": "杭州市萧山区第一实验小学",
        "owner": "赵倩",
        "stage": "方案确认",
        "status": "进行中",
        "amount": 218000,
        "products": [("MAKER-KIT", "创客课程材料包", "套"), ("MAKER-BOX", "创客工具附件包", "套")],
    },
    {
        "id": "DEMO-OPP-003",
        "name": "宁波青少年活动中心设备采购",
        "customer": "宁波市鄞州区青少年活动中心",
        "owner": "刘洋",
        "stage": "合同谈判",
        "status": "跟进中",
        "amount": 168000,
        "products": [("DEMO-DESK", "教师演示台附件包", "套"), ("DEMO-SAFE", "实验室安全包", "套")],
    },
]
DEMO_SALES_NAME = "江颂扬"


def aware(day, hour=10):
    return timezone.make_aware(datetime.combine(day, time(hour, 0)))


class Command(BaseCommand):
    help = "创建生产订单演示数据：合同、CRM商机分组和产品下单分配（可重复执行）"

    @transaction.atomic
    def handle(self, *args, **options):
        orders = list(ProductionOrder.objects.order_by("order_no"))
        if not orders:
            self.stdout.write(self.style.WARNING("当前没有订单，跳过演示数据绑定。"))
            return

        self._ensure_contracts(orders)
        self._ensure_crm_allocations(orders)
        self.stdout.write(self.style.SUCCESS(
            f"演示数据已就绪：订单 {ProductionOrder.objects.count()} 条，"
            f"合同 {Contract.objects.count()} 条，商机 {CrmOpportunityControl.objects.count()} 条，"
            f"产品分配 {CrmOpportunityOrderAllocation.objects.count()} 条。"
        ))

    def _ensure_contracts(self, orders):
        """Every demo order should have a contract so the detail drawer is usable."""
        today = timezone.localdate()
        for index, order in enumerate(orders):
            contract = Contract.objects.filter(order=order).first()
            if contract:
                continue
            amount = order.total_amount or Decimal("10000")
            contract = Contract.objects.create(
                order=order,
                contract_no=f"HT-DEMO-{today.strftime('%Y%m%d')}-{index + 1:03d}",
                contract_type="standard" if index % 3 else "nonstandard",
                status="signed",
                signing_unit="迈杰教育",
                customer_name=order.customer,
                project_name=order.title,
                proposed_sign_date=today - timedelta(days=14),
                sign_date=today - timedelta(days=10),
                delivery_date=order.ship_date or today + timedelta(days=30),
                total_amount=amount,
                payment_percent=100,
                payment_terms=order.payment_terms or "按合同节点付款",
                payment_plan={"deposit": 30, "delivery": 70},
                delivery_info={"mode": "物流发货", "note": "演示合同数据"},
                clauses={"quality": "按合同约定验收", "warranty": "质保一年"},
                attachments=[f"{order.order_no}-合同附件.pdf"],
                signed_files=[f"{order.order_no}-签订合同.pdf"],
                approved_at=aware(today - timedelta(days=11), 14),
                signed_at=aware(today - timedelta(days=10), 15),
                created_by="demo-seed",
                updated_by="demo-seed",
            )
            for sequence, product in enumerate(order.products.all()):
                ContractLine.objects.create(
                    contract=contract,
                    product=product,
                    sequence=sequence,
                    product_name=product.name,
                    product_code=product.product_no,
                    specification=product.specification,
                    product_type=product.product_type,
                    quantity=product.quantity,
                    unit=product.unit,
                    unit_price=product.unit_price,
                    cost_price=product.cost_price,
                    amount=product.amount,
                )

    def _ensure_crm_allocations(self, orders):
        # Use a deterministic rotation so rerunning the command never creates
        # duplicate allocations while still showing several orders per CRM deal.
        for order in orders:
            if order.sales != DEMO_SALES_NAME or order.sales_id:
                order.sales = DEMO_SALES_NAME
                order.sales_id = ""
                order.save(update_fields=["sales", "sales_id", "updated_at"])
        for opportunity_index, opportunity in enumerate(DEMO_OPPORTUNITIES):
            assigned = orders[opportunity_index * 2: opportunity_index * 2 + 4]
            if not assigned:
                assigned = orders[:2]
            snapshot = {
                "source": "crm",
                "opportunityId": opportunity["id"],
                "opportunityName": opportunity["name"],
                "customerId": f"DEMO-CUSTOMER-{opportunity_index + 1:03d}",
                "customerName": opportunity["customer"],
                "stage": opportunity["stage"],
                "status": opportunity["status"],
                "owner": opportunity["owner"],
                "amount": opportunity["amount"],
                "totalAmount": opportunity["amount"],
                "expectedCloseDate": (date.today() + timedelta(days=30 + opportunity_index * 15)).isoformat(),
                "snapshotAt": timezone.now().isoformat(),
            }
            control, _ = CrmOpportunityControl.objects.update_or_create(
                opportunity_id=opportunity["id"],
                defaults={
                    "opportunity_name": opportunity["name"],
                    "customer_name": opportunity["customer"],
                    "snapshot": snapshot,
                },
            )
            for order in assigned:
                # The current account is the sales operator in the demo
                # environment, so role=sales can see the complete sample set.
                order.sales = DEMO_SALES_NAME
                order.sales_id = ""
                order.extra = {**(order.extra if isinstance(order.extra, dict) else {}), "crmProject": snapshot}
                order.save(update_fields=["sales", "sales_id", "extra", "updated_at"])
                for product in order.products.all()[:2]:
                    product_index = product.sequence % max(1, len(opportunity["products"]))
                    item_code, label, unit = opportunity["products"][product_index]
                    item_id = f"{opportunity['id']}-{item_code}"
                    reference_quantity = max(
                        Decimal(str(product.quantity or 1)) * Decimal("2.5"),
                        Decimal("10"),
                    )
                    product_snapshot = {
                        "source": "crm",
                        "itemId": item_id,
                        "opportunityId": opportunity["id"],
                        "label": label,
                        "unit": unit or product.unit,
                        "quantity": float(reference_quantity),
                        "orderedQuantity": float(product.quantity),
                        "unitPrice": float(product.unit_price or 0),
                        "snapshotAt": timezone.now().isoformat(),
                    }
                    product.custom_requirements = {
                        **(product.custom_requirements if isinstance(product.custom_requirements, dict) else {}),
                        "crmSolutionProduct": product_snapshot,
                    }
                    product.save(update_fields=["custom_requirements", "updated_at"])
                    allocation, _ = CrmOpportunityOrderAllocation.objects.update_or_create(
                        product=product,
                        defaults={
                            "control": control,
                            "opportunity_id": opportunity["id"],
                            "crm_product_item_id": item_id,
                            "order": order,
                            "quantity": product.quantity,
                            "product_snapshot": product_snapshot,
                            "created_by": "demo-seed",
                        },
                    )
                    allocation.save(update_fields=[
                        "control", "opportunity_id", "crm_product_item_id", "order", "quantity",
                        "product_snapshot", "created_by",
                    ])
