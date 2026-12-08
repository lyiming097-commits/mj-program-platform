"""Compact startup: one live identity/context; no business entity directories."""
from django.conf import settings
from rest_framework.response import Response
from rest_framework.views import APIView
from .access.queries import context
from .catalogs.models import Ledger
from .catalogs.queries import catalog_detail
from .shared.serializers import record
from .shared.authentication import raw_request
from .workbench.models import UserWorkspacePreference


def access_payload(ctx):
    from .supplier_relations.company_scope import enabled as supplier_company_directory
    return {'ok': True, 'userId': ctx.user_id, 'isSystemAdmin': ctx.is_system_admin,
            'roles': sorted(ctx.roles), 'orgRevision': str(ctx.org_revision), 'permissionsVersion': 3,
            'features': {'manualCommerceRefresh': True, 'supplierCompanyDirectory': supplier_company_directory(),
                         'reserveReadScope': True, 'floatingPendingInbox': True, 'taskNodeSettlementDialogs': True, 'expensePrototypeWorkspace': True, 'moneyPrecision6': True, 'taskFlowMoneyPrecision6': True, 'paymentFormPrototype': True, 'productionSheetBatchHandling': True, 'settlementV3': True, 'employeeAdvanceUpload': True, 'supplierReturnControls': True, 'taskSheetSchedulingHandoff': True,'purchaseApprovalInbox': True, 'productionIssueContractCoverage': True, 'productionDirectIssueAutomaticArrival': True, 'separatePurchaseDocumentEditing': True, 'separateOutsourceDocumentEditing': True, 'contractLineRemarksEditing': True, 'manualProductionIssueOnly': True, 'prePurchaseBomReconciliation': True,
                         'materialSupplierMaintenance': True, 'supplierDirectoryActions': True, 'supplierDeletion': True, 'partsCalculationProjection': True, 'prePurchaseRegistrationRefresh': True, 'fixedMaterialPurchasers': True, 'supplierRelationHeaderFilters': True, 'columnFilterCandidates': True, 'materialSupplierDirectory': True, 'productAssignmentsOnly': True, 'receiptPendingReassignment': True, 'receiptOwnProductsOnly': True, 'prePurchaseMaking': True, 'preOutsourceMaking': True, 'prePurchaseDocumentFilters': True, 'purchaseFollowupKinds': True, 'prePurchaseRegistrationSimplified': True},
            'employeeAdvanceLimits': {'maxFiles': 10, 'maxTotalBytes': 48 * 1024**2, 'maxFileBytes': min(settings.PROCUREMENT_ATTACHMENT_MAX_BYTES, 48 * 1024**2)},
            'capabilities': {'viewTasks': ctx.can_use_business, 'createDemand': ctx.can_use_business,
                             'reviewIntake': ctx.can_approve, 'managePurchases': ctx.can_use_business,
                             'canUseBusiness': ctx.can_use_business, 'canApprove': ctx.can_approve,
                             'canViewAllReserves': ctx.can_view_all_reserves,
                             'canUseFinance': ctx.can_use_finance, 'canReadSettlement': ctx.can_read_settlement, 'canManageSettings': ctx.can_manage_settings}}


class BootstrapView(APIView):
    def get(self, request):
        ctx = context(request)
        source = raw_request(request)
        session = {'ok': True, 'userId': ctx.user_id, 'name': getattr(source, 'auth_user_name', ''),
                   'actorUserId': ctx.actor_user_id, 'actorName': getattr(source, 'auth_actor_name', ''),
                   'isProxying': ctx.is_proxy, 'canUseSystemAdmin': ctx.is_system_admin,
                   'appPermission': 'admin' if ctx.can_manage_settings else '', 'canManageApp': ctx.can_manage_settings}
        # People without a business role still need the shell/permission page.
        # No business rows are exposed to that identity.
        ledgers = [catalog_detail(row, ctx) for row in Ledger.objects.filter(enabled=True).order_by('created_at', 'id')] if ctx.can_read_settlement else []
        preferences = [record(row) for row in UserWorkspacePreference.objects.filter(user_id=ctx.user_id)] if ctx.can_read_settlement else []
        response = Response({'ok': True, 'session': session, 'access': access_payload(ctx),
                             'ledgers': ledgers, 'preferences': preferences})
        response['Cache-Control'] = 'no-store'
        return response
