from datetime import datetime
from decimal import Decimal
import sys

from django.db import migrations
from django.utils import timezone


ORDER_SPECS = [
    ("MJ-2026-0601", "育才实验学校科学实验室补充订单", "杭州市育才实验学校", "张敏", "李强", "pool", "pending", "2026-07-05", "30%预付款，70%到货验收后", [("P-0601-01", "科学实验套装", 720, "套", "standard", 0), ("P-0601-02", "教师演示包", 36, "套", "custom", 0)]),
    ("MJ-2026-P001", "萧山区第一实验小学科学教具订单", "杭州市萧山区第一实验小学", "赵倩", "沈洁", "pool", "pending", "2026-07-18", "发货前付清全款", [("P-P001-01", "小学科学实验箱", 48, "套", "standard", 0), ("P-P001-02", "教师演示台附件包", 6, "套", "custom", 0)]),
    ("MJ-2026-P002", "鄞州区青少年活动中心创客套件订单", "宁波市鄞州区青少年活动中心", "张敏", "李强", "pool", "pending", "2026-07-24", "30%预付款，70%到货验收后", [("P-P002-01", "创客课程材料包", 120, "套", "custom", 0)]),
    ("MJ-2026-P003", "湖州南太湖学校实验室补充订单", "湖州南太湖学校", "刘洋", "陈楠", "pool", "pending", "2026-07-20", "款到发货", [("P-P003-01", "实验室安全防护套装", 80, "套", "standard", 0), ("P-P003-02", "化学实验耗材补充包", 40, "箱", "standard", 0)]),
    ("MJ-2026-P004", "绍兴越城中学探究实验室订单", "绍兴越城中学", "赵倩", "沈洁", "pool", "pending", "2026-07-26", "按合同节点付款", [("P-P004-01", "探究实验室综合套装", 18, "套", "custom", 0)]),
    ("MJ-2026-0612", "海曙区创客教室分校区建设订单", "宁波市海曙区教育局", "张敏", "李强", "running", "purchase", "2026-06-29", "按合同节点付款", [("P-0612-01", "创客教室工具包", 42, "间", "custom", 2), ("P-0612-02", "教师培训资料包", 42, "套", "standard", 6), ("P-0612-03", "学生创客基础耗材包", 1260, "套", "standard", 1), ("P-0612-04", "传感器实验模块", 420, "套", "custom", 1), ("P-0612-05", "桌面工具收纳架", 84, "组", "custom", 2), ("P-0612-06", "教学演示电子屏支架", 42, "套", "standard", 3), ("P-0612-07", "校区安装辅材包", 42, "套", "standard", 3), ("P-0612-08", "创客课程操作手册", 1260, "本", "custom", 4), ("P-0612-09", "首批安装样板包", 6, "套", "standard", 4), ("P-0612-10", "项目验收资料包", 42, "套", "standard", 6)]),
    ("MJ-2026-0618", "绍兴未来学校 AI 课程教具订单", "绍兴未来学校", "刘洋", "李强", "running", "quality", "2026-06-24", "款到发货", [("P-0618-01", "AI 课程教具箱", 300, "套", "custom", 4), ("P-0618-02", "教师端课程授权卡", 30, "张", "standard", 1)]),
    ("MJ-2026-0620", "南湖小学劳动教育分批交付订单", "嘉兴南湖小学", "张敏", "沈洁", "running", "warehouse", "2026-06-22", "月结30天", [("P-0620-01", "劳动教育材料包", 720, "套", "standard", 5), ("P-0620-02", "劳动成果展示柜", 12, "组", "custom", 3)]),
    ("MJ-2026-0608", "鹿城实验中学物理器材安装收尾订单", "温州鹿城实验中学", "赵倩", "陈楠", "closing", "invoice", "2026-06-18", "30%预付款，70%安装验收后", [("P-0608-01", "物理实验器材柜", 18, "组", "custom", 6), ("P-0608-02", "器材柜安装辅材", 18, "套", "standard", 6)]),
    ("MJ-2026-0526", "吴兴教师发展中心综合实践完成订单", "湖州吴兴区教师发展中心", "张敏", "李强", "done", "archive", "2026-06-10", "款到发货", [("P-0526-01", "综合实践活动套装", 520, "套", "standard", 6), ("P-0526-02", "售后资料包", 520, "份", "standard", 6)]),
    ("MJ-2026-0623", "路桥第二小学劳动实验室订单", "台州路桥第二小学", "刘洋", "沈洁", "running", "warehouse", "2026-07-02", "30%预付款，70%到货验收后", [("P-0623-01", "劳动工具柜", 8, "组", "custom", 5), ("P-0623-02", "劳动课程耗材包", 240, "套", "standard", 3)]),
    ("MJ-2026-0624", "义乌实验小学 STEM 课程补充订单", "义乌市实验小学", "张敏", "李强", "running", "purchase", "2026-07-06", "款到发货", [("P-0624-01", "STEM 课程耗材包", 240, "套", "standard", 5), ("P-0624-02", "STEM 设备包", 24, "套", "custom", 2)]),
    ("MJ-2026-0625", "滨江外国语学校科学社团新订单", "杭州滨江外国语学校", "张敏", "李强", "pool", "pending", "2026-07-12", "按合同节点付款", [("P-0625-01", "科学社团实验箱", 60, "套", "custom", 0), ("P-0625-02", "教师指导手册", 12, "套", "standard", 0)]),
    ("MJ-2026-0627", "衢州柯城小学美术材料展示订单", "衢州柯城小学", "赵倩", "陈楠", "running", "purchase", "2026-07-03", "月结30天", [("P-0627-01", "美术材料展示架", 16, "组", "custom", 2), ("P-0627-02", "美术材料包", 320, "套", "standard", 3)]),
]


EXTRA_ORDER_SPECS = [
    ("MJ-2026-D100", "杭州钱江小学科学教室演示订单", "杭州钱江小学", "刘洋", "沈洁", "pool", "pending", "2026-08-10", 0),
    ("MJ-2026-D101", "宁波江北实验学校劳动课程订单", "宁波江北实验学校", "赵倩", "陈楠", "pool", "pending", "2026-08-12", 0),
    ("MJ-2026-D102", "嘉兴秀洲小学创客空间订单", "嘉兴秀洲小学", "张敏", "李强", "running", "purchase", "2026-08-15", 1),
    ("MJ-2026-D103", "金华开发区小学 STEM 设备订单", "金华开发区小学", "刘洋", "沈洁", "running", "assembly", "2026-08-18", 2),
    ("MJ-2026-D104", "台州椒江实验学校生物观察订单", "台州椒江实验学校", "赵倩", "陈楠", "running", "quality", "2026-08-20", 3),
    ("MJ-2026-D105", "温州瓯海中学实验器材收尾订单", "温州瓯海中学", "张敏", "李强", "closing", "invoice", "2026-07-12", 6),
    ("MJ-2026-D106", "舟山定海学校课程材料收尾订单", "舟山定海学校", "刘洋", "沈洁", "closing", "payment", "2026-07-16", 6),
    ("MJ-2026-D107", "湖州南浔学校科学套装完成订单", "湖州南浔学校", "赵倩", "陈楠", "done", "archive", "2026-06-15", 6),
    ("MJ-2026-D108", "衢州实验小学创客工具完成订单", "衢州实验小学", "张敏", "李强", "done", "archive", "2026-06-20", 6),
    ("MJ-2026-D109", "绍兴未来学校美术展示完成订单", "绍兴未来学校", "刘洋", "沈洁", "done", "archive", "2026-06-25", 6),
]


STEP_BY_INDEX = ["pending", "purchase", "assembly", "quality", "warehouse", "shipped", "delivered"]
ORDER_STEPS = ["contract", "pending", "purchase", "assembly", "quality", "warehouse", "shipping", "invoice", "payment", "expense", "archive"]
PRODUCT_STAGE_STEPS = ["pending", "purchase", "assembly", "quality", "warehouse", "shipping"]


def aware(value):
    return timezone.make_aware(datetime.fromisoformat(value))


def seed_domain(apps, _schema_editor):
    # Keep production databases empty. The historical fixture is only loaded
    # while Django creates a test database so the copied workflow contract
    # tests have realistic records to exercise.
    if "test" not in sys.argv:
        return
    ProductionOrder = apps.get_model("production_order_new_api", "ProductionOrder")
    OrderProduct = apps.get_model("production_order_new_api", "OrderProduct")
    ProductSplitItem = apps.get_model("production_order_new_api", "ProductSplitItem")
    WorkflowStage = apps.get_model("production_order_new_api", "WorkflowStage")
    WorkflowRecord = apps.get_model("production_order_new_api", "WorkflowRecord")
    Contract = apps.get_model("production_order_new_api", "Contract")
    ContractLine = apps.get_model("production_order_new_api", "ContractLine")
    Shipment = apps.get_model("production_order_new_api", "Shipment")
    ShipmentItem = apps.get_model("production_order_new_api", "ShipmentItem")
    FinanceTask = apps.get_model("production_order_new_api", "FinanceTask")
    FinanceTaskItem = apps.get_model("production_order_new_api", "FinanceTaskItem")
    PaymentReceipt = apps.get_model("production_order_new_api", "PaymentReceipt")
    PaymentAllocation = apps.get_model("production_order_new_api", "PaymentAllocation")
    Expense = apps.get_model("production_order_new_api", "Expense")
    ExpenseAllocation = apps.get_model("production_order_new_api", "ExpenseAllocation")
    UrgeTask = apps.get_model("production_order_new_api", "UrgeTask")
    WorkshopTask = apps.get_model("production_order_new_api", "WorkshopTask")
    BonusSettlement = apps.get_model("production_order_new_api", "BonusSettlement")
    BonusSettlementItem = apps.get_model("production_order_new_api", "BonusSettlementItem")
    BusinessSetting = apps.get_model("production_order_new_api", "BusinessSetting")

    all_specs = list(ORDER_SPECS)
    for no, title, customer, sales, owner, stage, current_step, ship_date, product_index in EXTRA_ORDER_SPECS:
        products = [
            (f"P-{no.removeprefix('MJ-2026-')}-01", "科学实验套装" if int(no[-1]) % 2 == 0 else "创客工具包", 24 + int(no[-1]) * 3, "套", "custom" if int(no[-1]) % 2 else "standard", product_index),
            (f"P-{no.removeprefix('MJ-2026-')}-02", "教师演示材料包", 8 + int(no[-1]), "套", "standard", product_index),
        ]
        all_specs.append((no, title, customer, sales, owner, stage, current_step, ship_date, "按合同节点付款", products))

    for order_index, spec in enumerate(all_specs):
        no, title, customer, sales, owner, stage, current_step, ship_date, payment_terms, products = spec
        amount = Decimal("68000") + Decimal(order_index * 12500)
        cost = (amount * Decimal("0.64")).quantize(Decimal("0.01"))
        order = ProductionOrder.objects.create(
            order_no=no,
            title=title,
            customer=customer,
            stage=stage,
            current_step=current_step,
            sales=sales,
            owner=owner,
            urgency="紧急" if order_index in {5, 7, 14} else "正常",
            payment_terms=payment_terms,
            ship_date=ship_date,
            total_amount=amount,
            cost_amount=cost,
            logistics_status="全部产品已签收" if stage in {"closing", "done"} else "执行中" if stage == "running" else "未出库",
            invoice_status="已开票" if stage == "done" else "待开票" if stage == "closing" else "未开票",
            payment_status="全款已收" if stage == "done" else "尾款待收" if stage == "closing" else "预付款已收",
            attachments=[f"{no}-合同或订单附件.pdf"],
            accepted_at=aware("2026-06-20 09:00") if stage not in {"pool", "contract"} else None,
            completed_at=aware("2026-07-06 17:20") if stage == "done" else None,
            created_by="system-seed",
            updated_by="system-seed",
        )
        for sequence, step in enumerate(ORDER_STEPS):
            current_sequence = ORDER_STEPS.index(current_step)
            WorkflowStage.objects.create(
                order=order,
                step_id=step,
                sequence=sequence,
                status="completed" if sequence < current_sequence or stage == "done" else "in_progress" if sequence == current_sequence else "pending",
                owner=owner,
                planned_date=ship_date if step == "archive" else None,
                completed_at=aware("2026-07-06 16:00") if stage == "done" or sequence < current_sequence else None,
            )
        WorkflowRecord.objects.create(
            order=order,
            step_id=current_step,
            action="seed",
            actor_name="系统",
            note="从生产订单原型迁移的业务示例数据。",
            after_state={"stage": stage, "currentStep": current_step},
        )

        product_objects = []
        unit_amount = (amount / max(1, len(products))).quantize(Decimal("0.01"))
        for product_index, product_spec in enumerate(products):
            product_no, name, quantity, unit, product_type, step_index = product_spec
            step = STEP_BY_INDEX[step_index]
            unit_price = (unit_amount / Decimal(str(quantity))).quantize(Decimal("0.01"))
            product = OrderProduct.objects.create(
                product_no=product_no,
                order=order,
                sequence=product_index,
                name=name,
                product_type=product_type,
                quantity=quantity,
                unit=unit,
                unit_price=unit_price,
                cost_price=(unit_price * Decimal("0.64")).quantize(Decimal("0.01")),
                due_date=ship_date,
                current_step=step,
                step_index=step_index,
                completed_quantity=quantity if step_index >= 4 else 0,
                shipped_quantity=quantity if step_index >= 5 else 0,
                delivered_quantity=quantity if step_index >= 6 else 0,
                logistics_status="已签收交付" if step_index == 6 else "已出库，运输中" if step_index == 5 else "已入库待发货" if step_index == 4 else f"{step}处理中",
                requirement="按客户校区和班级编号分箱，随货附装箱及验收清单。",
                custom_requirements={"logo": "客户项目标识", "packaging": "按校区和班级分箱"} if product_type == "custom" else {},
                process_hours={"sheet": 0.06, "wood": 0.08, "assembly": 0.1},
            )
            product_objects.append(product)
            current_product_sequence = min(step_index, 5)
            for sequence, product_stage in enumerate(PRODUCT_STAGE_STEPS):
                WorkflowStage.objects.create(
                    order=order,
                    product=product,
                    step_id=product_stage,
                    sequence=sequence,
                    status="completed" if sequence < current_product_sequence or step_index == 6 else "in_progress" if sequence == current_product_sequence else "pending",
                    owner=owner,
                    completed_quantity=quantity if sequence < current_product_sequence or step_index == 6 else 0,
                    completed_at=aware("2026-07-05 15:00") if sequence < current_product_sequence or step_index == 6 else None,
                )

        if no in {"MJ-2026-0612", "MJ-2026-0618", "MJ-2026-0620", "MJ-2026-0624", "MJ-2026-0627"}:
            target = product_objects[0]
            for split_index, (category, code, name) in enumerate([
                ("part", "BJ-104", "折弯钣金支架"),
                ("module", "MD-102", "结构件组件"),
                ("external", "PO-301", "临时外采辅材"),
            ]):
                ProductSplitItem.objects.create(
                    split_no=f"{target.product_no}-S{split_index + 1:02d}",
                    product=target,
                    sequence=split_index,
                    category=category,
                    code=code,
                    name=name,
                    source="临时外采" if category == "external" else "内部产品库",
                    owner="商务" if category == "external" else "生产",
                    quantity=target.quantity,
                    unit=target.unit,
                    current_step=target.current_step,
                    step_index=target.step_index,
                    process_hours={"sheet": 0.06, "wood": 0.08},
                    drawings=[f"{code}-图纸.pdf"] if category != "external" else [],
                )

        if no != "MJ-2026-0601":
            contract = Contract.objects.create(
                order=order,
                contract_no=f"HT-2026-{order_index + 1:04d}",
                contract_type="nonstandard" if order_index in {3, 7, 12} else "standard",
                status="signed",
                signing_unit="迈杰教育",
                customer_name=customer,
                delivery_date=ship_date,
                sign_date="2026-06-18",
                total_amount=amount,
                payment_terms=payment_terms,
                clauses={"quality": "产品符合合同附件约定规格和验收要求。", "dispute": "争议由双方协商解决。"},
                signed_files=[f"{no}-签订合同.pdf"],
                approved_at=aware("2026-06-18 14:00"),
                signed_at=aware("2026-06-18 15:00"),
                created_by="system-seed",
                updated_by="system-seed",
            )
            for product in product_objects:
                ContractLine.objects.create(
                    contract=contract,
                    product=product,
                    sequence=product.sequence,
                    product_name=product.name,
                    product_type=product.product_type,
                    quantity=product.quantity,
                    unit=product.unit,
                    unit_price=product.unit_price,
                    amount=product.quantity * product.unit_price,
                )

        for product in [item for item in product_objects if item.step_index >= 5]:
            shipment_no = f"SHIP-{no}-{product.sequence + 1:02d}"
            closed = product.step_index == 6
            shipment = Shipment.objects.create(
                shipment_no=shipment_no,
                kind="order",
                order=order,
                customer=customer,
                contact="项目收货人",
                phone="13800000000",
                shipping_address=f"{customer}项目接收点",
                logistics_mode="物流发货",
                carrier="顺丰速运" if order_index % 2 else "德邦物流",
                tracking_no=f"MJ{order_index + 1:04d}{product.sequence + 1:02d}",
                status="closed" if closed else "in_transit",
                freight_amount=Decimal("680.00") + order_index * 20,
                shipped_at=aware("2026-06-28 10:30"),
                received_at=aware("2026-07-01 15:30") if closed else None,
                closed_at=aware("2026-07-01 16:00") if closed else None,
                arrival_package_status="包装完整" if closed else "",
                attachments=[f"{shipment_no}-电子面单.pdf"],
                receipt_files=[f"{shipment_no}-签收单.jpg"] if closed else [],
                created_by=owner,
            )
            ShipmentItem.objects.create(
                shipment=shipment,
                product=product,
                product_name=product.name,
                quantity=product.quantity,
                delivered_quantity=product.quantity if closed else 0,
                unit=product.unit,
            )

        if stage in {"closing", "done"}:
            for kind, prefix in [("invoice", "INV"), ("payment", "PAY")]:
                task = FinanceTask.objects.create(
                    task_no=f"{prefix}-{no}",
                    kind=kind,
                    phase="handoff",
                    status="completed" if stage == "done" else "pending",
                    customer=customer,
                    amount=amount,
                    invoice_type="电子发票" if kind == "invoice" else "",
                    payment_method="银行转账" if kind == "payment" else "",
                    requested_at=aware("2026-07-01 09:00"),
                    executed_at=aware("2026-07-02 10:00"),
                    handed_off_at=aware("2026-07-02 15:00") if stage == "done" else None,
                    requested_by=sales,
                    handled_by="王会计",
                    attachments=[f"{prefix}-{no}-凭证.pdf"],
                )
                FinanceTaskItem.objects.create(task=task, order=order, amount=amount)

        if stage == "done":
            receipt = PaymentReceipt.objects.create(
                receipt_no=f"RCPT-{no}",
                customer=customer,
                amount=amount,
                allocated_amount=amount,
                received_at=aware("2026-07-01 11:00"),
                payment_method="银行转账",
                bank_reference=f"BANK-{order_index + 1:04d}",
                status="claimed",
                created_by="王会计",
            )
            PaymentAllocation.objects.create(receipt=receipt, order=order, amount=amount, allocated_by="王会计")

        expense_amount = Decimal("1200.00") + order_index * 50
        expense = Expense.objects.create(
            expense_no=f"EXP-{no}",
            category="运输费用",
            subject="物流运费",
            customer=customer,
            sales=sales,
            amount=expense_amount,
            allocated_amount=expense_amount,
            incurred_at=aware("2026-07-01 10:00"),
            status="allocated",
            created_by=owner,
        )
        ExpenseAllocation.objects.create(expense=expense, order=order, amount=expense_amount, allocated_by=owner)

        for product in [item for item in product_objects if 1 <= item.step_index <= 3][:2]:
            workshop = "assembly" if product.step_index >= 2 else "sheet"
            WorkshopTask.objects.create(
                task_no=f"WS-{product.product_no}",
                order=order,
                product=product,
                workshop=workshop,
                process_name="装配" if workshop == "assembly" else "板材下料与折弯",
                status="in_progress",
                priority=50 if order.urgency == "紧急" else 100,
                queue_position=order_index + 1,
                quantity=product.quantity,
                unit=product.unit,
                standard_hours=Decimal("8.00"),
                started_at=aware("2026-07-01 08:30"),
                owner="周工",
                device="激光切割机 1" if workshop == "sheet" else "装配1组",
            )

    for ticket_no, order_no, step_id, sender, recipient, content, due_date, status in [
        ("URGE-20260620001", "MJ-2026-0612", "assembly", "李强", "周工", "请确认创客工具包装配异常是否影响交付。", "2026-06-20", "open"),
        ("URGE-20260619001", "MJ-2026-0620", "quality", "沈洁", "周工", "展示柜贴标后请补充检验结论和入库照片。", "2026-06-21", "open"),
        ("URGE-20260618001", "MJ-2026-0608", "invoice", "陈楠", "王会计", "验收资料已提交，请确认专票开具时间。", "2026-06-19", "done"),
    ]:
        UrgeTask.objects.create(
            ticket_no=ticket_no,
            order_id=order_no,
            step_id=step_id,
            sender=sender,
            recipient=recipient,
            content=content,
            due_date=due_date,
            status=status,
            completion_note="已完成处理" if status == "done" else "",
            completed_by=recipient if status == "done" else "",
            completed_at=aware("2026-06-19 15:35") if status == "done" else None,
        )

    for number, sales, period_start, period_end, total_bonus in [
        ("BONUS-2026-05-LY", "刘洋", "2026-05-01", "2026-05-31", Decimal("36504.40")),
        ("BONUS-2026-05-ZM", "张敏", "2026-05-01", "2026-05-31", Decimal("44960.00")),
        ("BONUS-2026-05-ZQ", "赵倩", "2026-05-01", "2026-05-31", Decimal("29661.60")),
    ]:
        settlement = BonusSettlement.objects.create(
            settlement_no=number,
            sales=sales,
            period_start=period_start,
            period_end=period_end,
            status="paid",
            sales_amount=Decimal("1386200.00"),
            cost_amount=Decimal("886400.00"),
            own_factory_amount=Decimal("512000.00"),
            expense_amount=Decimal("18400.00"),
            sales_bonus=(total_bonus * Decimal("0.45")).quantize(Decimal("0.01")),
            own_product_bonus=(total_bonus * Decimal("0.28")).quantize(Decimal("0.01")),
            net_profit_bonus=(total_bonus * Decimal("0.27")).quantize(Decimal("0.01")),
            total_bonus=total_bonus,
            reviewer="陈总",
            settled_at=aware("2026-06-03 10:00"),
            paid_at=aware("2026-06-05 10:00"),
            note="订单验收、开票和费用归集完成，已发放。",
        )
        order = ProductionOrder.objects.filter(sales=sales, stage="done").first()
        BonusSettlementItem.objects.create(
            settlement=settlement,
            order=order,
            order_label=order.title if order else "历史订单",
            amount=order.total_amount if order else Decimal("0"),
            sales_bonus=settlement.sales_bonus,
            own_product_bonus=settlement.own_product_bonus,
            net_profit_bonus=settlement.net_profit_bonus,
        )

    settings = [
        ("expense_subjects", "finance", "费用科目", "list", ["搬运费", "安装费", "差旅费", "包装费", "临时采购费", "现场服务费", "其他费用"]),
        ("expense_categories", "finance", "订单费用类别", "list", ["运输费用", "搬运费用", "卸货费用", "安装费用", "调试费用", "维修费用", "设计费", "利息费", "其他订单费用"]),
        ("invoice_attributes", "finance", "开票属性", "list", ["房屋租赁", "废品交易", "水电费", "服务费", "材料费", "其他"]),
        ("payment_methods", "finance", "收款方式", "list", ["银行转账", "承兑汇票", "现金", "其他"]),
        ("logistics_modes", "shipping", "物流方式", "list", ["物流发货", "专车送达", "快递寄送", "业务员带货", "客户自提"]),
        ("product_brands", "product", "产品品牌", "list", ["迈杰", "优学", "智学", "希沃"]),
        ("reward_rates", "bonus", "提成比例", "object", {"sales": 1.2, "ownProduct": 2, "netProfit": 5}),
        ("workshop_capacity", "workshop", "车间产能", "object", {"sheet": {"totalStaff": 8, "dailyHours": 8}, "wood": {"totalStaff": 6, "dailyHours": 8}, "assembly": {"totalStaff": 10, "dailyHours": 8}}),
    ]
    for sort_order, (key, group, label, value_type, value) in enumerate(settings):
        BusinessSetting.objects.create(key=key, group=group, label=label, value_type=value_type, value=value, sort_order=sort_order, updated_by="system-seed")


def remove_seed_domain(apps, _schema_editor):
    ProductionOrder = apps.get_model("production_order_new_api", "ProductionOrder")
    BusinessSetting = apps.get_model("production_order_new_api", "BusinessSetting")
    BonusSettlement = apps.get_model("production_order_new_api", "BonusSettlement")
    order_numbers = [spec[0] for spec in ORDER_SPECS] + [spec[0] for spec in EXTRA_ORDER_SPECS]
    ProductionOrder.objects.filter(order_no__in=order_numbers, created_by="system-seed").delete()
    BusinessSetting.objects.filter(updated_by="system-seed").delete()
    BonusSettlement.objects.filter(settlement_no__startswith="BONUS-2026-05-").delete()


class Migration(migrations.Migration):
    dependencies = [("production_order_new_api", "0006_bonussettlement_bonussettlementitem_businesssetting_and_more")]
    # The legacy migration contained a large demo dataset.  The standalone
    # app must start from an empty production database; records are created
    # only through authenticated API actions.
    operations = [
        # The fixture is deliberately guarded by ``test`` inside seed_domain:
        # production migrations create the schema only, while the workflow
        # contract tests receive a realistic isolated dataset.
        migrations.RunPython(seed_domain, remove_seed_domain),
    ]
