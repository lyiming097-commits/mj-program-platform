from datetime import date, timedelta
from decimal import Decimal
from functools import cached_property
import re

from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from ..models import CrmExpenseRecord, Employee
from ..workbench_borrowing_models import CrmBorrowingApplication, CrmBorrowingOrder
from . import views
from .opportunity_board import _approvers
from .permissions import get_crm_permission_user_ids, get_user_crm_scope


APPLICATION_TYPES = {"extension", "writeOff"}
ACTIONS = {"create", "setPayment", "return", "submit", "review", "withdraw"}
AMOUNT = re.compile(r"\d{1,10}(?:\.\d{1,2})?")


class BorrowingError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _amount(value, label):
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str) or not AMOUNT.fullmatch(value.strip()):
        raise BorrowingError(f"{label}请输入有效金额，最多两位小数")
    return Decimal(value).quantize(Decimal("0.01"))


def _text(value, label, limit, *, required=True):
    if value is None and not required:
        return ""
    if not isinstance(value, str) or len(value.strip()) > limit or (required and not value.strip()):
        raise BorrowingError(f"请检查{label}")
    return value.strip()


def _due(value):
    try:
        result = date.fromisoformat(value)
    except (TypeError, ValueError):
        raise BorrowingError("请填写有效到期日期") from None
    if result.isoformat() != value:
        raise BorrowingError("请填写有效到期日期")
    return result


def _balance(order):
    return max(Decimal("0.00"), order.a1_amount - order.paid_amount)


def _date(value):
    return value.isoformat() if value else ""


def _audit(request, order, action):
    actor = views.get_request_permission_user_id(request)
    order.events = [*order.events, {
        "action": action,
        "userId": actor,
        "actorUserId": getattr(request, "auth_actor_user_id", "") or actor,
        "at": timezone.now().isoformat(),
        "revision": str(order.revision),
        "paidAmount": str(order.paid_amount),
        "dueDate": order.due_date.isoformat(),
        "status": order.status,
    }]


class BorrowingScope:
    def __init__(self, request):
        self.request = request
        self.actor = views.get_request_permission_user_id(request)
        self.today = timezone.localdate()
        self.approvers_by_owner = {}
        if not self.actor:
            raise BorrowingError("请先登录", 401)
        self.context = context = views._crm_request_context(request)
        if not context["can_access_crm"] or views._context_is_solution_only(context) or (
            context["permission"] == views.CRM_PERMISSION_ATTENDANCE
        ):
            raise BorrowingError("当前账号没有借用管理访问权限", 403)
        self.can_create = not views._context_is_opportunity_readonly_only(context)
        self.leader_contexts = {self.actor: context}

    @cached_property
    def admin_reviewers(self):
        return get_crm_permission_user_ids(views.CRM_PERMISSION_ADMIN)

    def _leader_can_review(self, user_id, owner_id):
        if user_id not in self.leader_contexts:
            self.leader_contexts[user_id] = get_user_crm_scope(user_id)
        context = self.leader_contexts[user_id]
        return (
            context["can_access_crm"]
            and context["permission"] != views.CRM_PERMISSION_ATTENDANCE
            and not views._context_is_opportunity_readonly_only(context)
            and not views._context_is_solution_only(context)
            and (context["is_admin"] or owner_id in context["accessible_user_ids"])
        )

    def approvers(self, owner_id):
        if owner_id not in self.approvers_by_owner:
            leaders = _approvers(owner_id, owner_id, self.request)
            self.approvers_by_owner[owner_id] = [
                user_id for user_id in leaders if self._leader_can_review(user_id, owner_id)
            ] or sorted(self.admin_reviewers - {owner_id})
        return self.approvers_by_owner[owner_id]

    def owns(self, order):
        return self.can_create and self.actor == order.owner_user_id

    def reviews(self, owner_id):
        return self.can_create and self.actor in self.approvers(owner_id)

    def sees(self, order):
        return self.context["is_admin"] or order.owner_user_id in self.visible_owners

    @cached_property
    def visible_owners(self):
        return self.context["accessible_user_ids"] | {self.actor}

    def view(self, *, order_id="", request_id="", summary=False):
        source = CrmBorrowingOrder.objects.all()
        if not self.context["is_admin"]:
            source = source.filter(owner_user_id__in=self.visible_owners)
        if order_id:
            source = source.filter(pk=order_id)
        if summary:
            pending_owners = source.filter(
                applications__status="pending",
            ).values_list("owner_user_id", flat=True)
            return {
                "actorId": self.actor,
                "pendingCount": sum(self.reviews(owner) for owner in pending_owners),
                "reminderCount": source.filter(
                    owner_user_id=self.actor, status="open", due_date__lte=self.today + timedelta(days=14),
                ).count(),
            }

        orders = list(source.prefetch_related("applications"))
        if order_id and (not orders or (request_id and not any(row.pk == request_id for row in orders[0].applications.all()))):
            raise BorrowingError("借用记录不存在", 404)
        pending_ids = {
            order.pk for order in orders if any(item.status == "pending" for item in order.applications.all())
            and self.reviews(order.owner_user_id)
        }
        stats = {
            "actorId": self.actor,
            "pendingCount": len(pending_ids),
            "reminderCount": sum(
                order.owner_user_id == self.actor and order.status == "open" and (order.due_date - self.today).days <= 14
                for order in orders
            ),
        }
        employee_ids = {order.owner_user_id for order in orders}
        for order in orders:
            for item in order.applications.all():
                if item.status == "pending":
                    employee_ids.update(self.approvers(order.owner_user_id))
                elif item.reviewer_user_id:
                    employee_ids.add(item.reviewer_user_id)
        names = dict(Employee.objects.filter(pk__in=employee_ids).values_list("pk", "name"))
        return {
            **stats, "today": _date(self.today), "canCreate": self.can_create,
            "orders": [self.order_view(order, names) for order in orders],
        }

    def order_view(self, order, names):
        history = []
        for application in order.applications.all():
            pending = application.status == "pending"
            reviewer_ids = self.approvers(order.owner_user_id) if pending else [application.reviewer_user_id]
            history.append({
                "id": application.pk, "type": application.type, "status": application.status,
                "applicantId": order.owner_user_id, "reviewerId": application.reviewer_user_id,
                "reason": application.reason, "note": application.note, "previousDueDate": _date(application.previous_due_date),
                "requestedDate": _date(application.requested_date),
                "amount": float(application.amount) if application.amount is not None else None,
                "reviewer": "、".join(names.get(user_id, "") for user_id in reviewer_ids if names.get(user_id)),
                "canReview": pending and self.reviews(order.owner_user_id),
                "canWithdraw": pending and self.owns(order),
                "decidedAt": _date(application.decided_at), "createdAt": _date(application.created_at),
                "expenseId": application.expense_id or "",
            })
        pending = next((row for row in history if row["status"] == "pending"), None)
        editable = self.owns(order) and order.status == "open"
        return {
            "id": order.pk, "no": order.no, "title": order.title, "customer": order.customer, "ownerId": order.owner_user_id,
            "ownerName": names.get(order.owner_user_id, ""), "status": order.status, "revision": str(order.revision),
            "orderAmount": float(order.order_amount), "a1Amount": float(order.a1_amount), "paidAmount": float(order.paid_amount),
            "initialDueDate": _date(order.initial_due_date), "dueDate": _date(order.due_date),
            "createdAt": _date(order.created_at), "updatedAt": _date(order.updated_at), "closedAt": _date(order.closed_at),
            "daysRemaining": (order.due_date - self.today).days, "balance": float(_balance(order)),
            "history": history, "pending": pending, "canEdit": editable, "canApply": editable and not pending,
            "canReturn": editable, "canSetPayment": editable and not pending,
        }


def _create(scope, data):
    if not scope.can_create:
        raise BorrowingError("当前账号不能登记借用", 403)
    token = _text(data.get("token"), "登记标识", 160)
    values = {
        "no": _text(data.get("no"), "订单编号", 120),
        "title": _text(data.get("title"), "项目名称", 240),
        "customer": _text(data.get("customer"), "客户名称", 240),
        "order_amount": _amount(data.get("orderAmount"), "订单金额"),
        "a1_amount": _amount(data.get("a1Amount"), "实际 A1 合计"),
        "paid_amount": _amount(data.get("paidAmount"), "客户已付款"),
        "due_date": _due(data.get("dueDate")),
    }
    order = CrmBorrowingOrder(
        id=views._id("borrow"), owner_user_id=scope.actor, token=token, initial_due_date=values["due_date"], **values,
    )
    _audit(scope.request, order, "create")
    try:
        with transaction.atomic():
            order.save(force_insert=True)
    except IntegrityError:
        existing = CrmBorrowingOrder.objects.filter(owner_user_id=scope.actor, token=token).first()
        if existing and existing.no == values["no"]:
            return existing
        if existing:
            raise BorrowingError("该登记标识已使用，请重新打开登记", 409) from None
        if CrmBorrowingOrder.objects.filter(owner_user_id=scope.actor, no__iexact=values["no"]).exists():
            raise BorrowingError("本人台账已有相同订单编号", 409) from None
        raise
    return order


def _submit(scope, order, pending, data):
    if pending:
        raise BorrowingError("该订单已有待审批申请", 409)
    if not scope.approvers(order.owner_user_id):
        raise BorrowingError("当前没有可用审批账号，请联系管理员", 409)
    purpose = data.get("type")
    if not isinstance(purpose, str) or purpose not in APPLICATION_TYPES:
        raise BorrowingError("请选择有效的申请类别")
    reason = _text(data.get("reason"), "申请原因", 1500)
    requested_date = _due(data.get("requestedDate")) if purpose == "extension" else None
    if requested_date and requested_date <= max(scope.today, order.due_date):
        raise BorrowingError("新到期时间须晚于原到期时间和今天")
    amount = _balance(order) if purpose == "writeOff" else None
    if amount is not None and amount <= 0:
        raise BorrowingError("本单没有欠款金额，不能申请个人承担冲销")
    CrmBorrowingApplication.objects.create(
        id=views._id("borrow-application"), order=order, type=purpose, amount=amount, reason=reason,
        previous_due_date=order.due_date, requested_date=requested_date,
    )


def _post_expense(scope, order, application):
    try:
        allocations, amount, _ = views._expense_normalize_allocations(scope.request, [{
            "targetLevel": "salesperson", "targetId": order.owner_user_id, "amount": str(application.amount),
        }])
    except PermissionError as error:
        raise BorrowingError(str(error), 403) from error
    except LookupError as error:
        raise BorrowingError(str(error), 409) from error

    # The borrowed order has no company, customer, or contract allocation. Its full
    # balance is posted to the salesperson, and the originating application stays linked.
    expense = CrmExpenseRecord.objects.create(
        expense_id=f"{CrmExpenseRecord.BORROWING_WRITEOFF_PREFIX}{order.pk}",
        name=f"借用冲销 · {order.no} · {order.title}"[:255],
        expense_type="借用冲销", expense_date=scope.today.isoformat(), total_amount=amount,
        note=f"借用登记 {order.pk}，审批单 {application.pk}", status=CrmExpenseRecord.STATUS_ARCHIVED,
        created_by=scope.actor, updated_by=scope.actor,
    )
    views._expense_replace_allocations(expense, allocations)
    return expense


def _decide(scope, order, pending, data):
    decision = data.get("decision")
    if decision not in ("approved", "rejected"):
        raise BorrowingError("无效审批操作")
    note = _text(data.get("note"), "审批意见", 1500, required=decision == "rejected")
    if decision == "approved":
        if pending.type == "extension":
            if pending.requested_date <= max(scope.today, order.due_date):
                raise BorrowingError("申请的新到期日已到，请退回并重新申请", 409)
            order.due_date = pending.requested_date
        else:
            if pending.amount != _balance(order) or not pending.amount:
                raise BorrowingError("欠款金额已变更，请退回并重新申请", 409)
            pending.expense = _post_expense(scope, order, pending)
            order.status = "writtenOff"
            order.closed_at = timezone.now()
    _finish(scope, pending, decision, note)


def _finish(scope, pending, status, note):
    pending.status = status
    pending.note = note
    pending.decided_at = timezone.now()
    pending.reviewer_user_id = scope.actor
    pending.save(update_fields=["status", "note", "decided_at", "reviewer_user_id", "expense"])


def _mutate(scope, data):
    action = data.get("action")
    if not isinstance(action, str) or action not in ACTIONS:
        raise BorrowingError("无效借用操作")
    if action == "create":
        return _create(scope, data)
    order_id = _text(data.get("id"), "借用订单", 64)
    order = CrmBorrowingOrder.objects.select_for_update().filter(pk=order_id).first()
    if order is None or not scope.sees(order):
        raise BorrowingError("借用订单不存在", 404)
    if action == "review":
        if not scope.reviews(order.owner_user_id):
            raise BorrowingError("当前账号无该申请审批权限", 403)
    elif not scope.owns(order):
        raise BorrowingError("仅负责该订单的人员可以提交或更新", 403)
    if order.status != "open" or str(data.get("revision") or "") != str(order.revision):
        raise BorrowingError("订单已更新，请刷新后重试", 409)

    pending = order.applications.filter(status="pending").first()
    if action == "submit":
        _submit(scope, order, pending, data)
    elif action == "return":
        order.status = "returned"
        order.closed_at = timezone.now()
        if pending:
            _finish(scope, pending, "withdrawn", "已确认归还，申请关闭")
    elif action == "setPayment":
        if pending:
            raise BorrowingError("请先撤回申请，再修改付款金额", 409)
        amount = _amount(data.get("paidAmount"), "客户已付款")
        if amount == order.paid_amount:
            return order
        order.paid_amount = amount
    else:
        if not pending or data.get("requestId") != pending.pk:
            raise BorrowingError("申请已处理，请刷新后查看", 409)
        if action == "withdraw":
            _finish(scope, pending, "withdrawn", "申请人撤回")
        else:
            _decide(scope, order, pending, data)

    order.revision += 1
    _audit(scope.request, order, action)
    order.save()
    return order


@csrf_exempt
@require_http_methods(["GET", "PUT"])
def workbench_borrowing(request, *, summary=False):
    try:
        scope = BorrowingScope(request)
        if request.method == "GET":
            if set(request.GET) - {"orderId", "requestId"}:
                raise BorrowingError("借用查询参数无效")
            order_id = _text(request.GET.get("orderId"), "借用订单", 64, required=False)
            request_id = _text(request.GET.get("requestId"), "借用申请", 64, required=False)
            if (request_id and not order_id) or (summary and (order_id or request_id)):
                raise BorrowingError("借用查询参数无效")
            return JsonResponse(scope.view(order_id=order_id, request_id=request_id, summary=summary))
        if summary or request.GET:
            return JsonResponse({"error": "无效借用管理操作"}, status=405)
        with transaction.atomic():
            order = _mutate(scope, views._body(request))
            return JsonResponse({**scope.view(), "orderId": order.pk})
    except BorrowingError as error:
        return JsonResponse({"error": str(error)}, status=error.status)
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)
