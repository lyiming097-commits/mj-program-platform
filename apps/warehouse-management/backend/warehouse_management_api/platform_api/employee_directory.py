"""Administrator-only, minimal personnel candidates for warehouse forms."""
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ..application.errors import DomainError
from . import org_client
from .permissions import AppAdminPermission
from .serializers import StrictSerializer


class EmployeeQuerySerializer(StrictSerializer):
    q = serializers.CharField(required=False, allow_blank=True, max_length=255, default='')
    userId = serializers.CharField(required=False, allow_blank=True, max_length=64, default='')
    page = serializers.IntegerField(min_value=1, default=1)
    pageSize = serializers.IntegerField(min_value=1, max_value=100, default=20)
    orgRevision = serializers.IntegerField(min_value=0, required=False)


def employee_summary(row):
    if not isinstance(row, dict) or not isinstance(row.get('userId'), str) or not row['userId'] or not str(row.get('name') or '').strip():
        raise org_client.AuthOrgClientError('Auth 人员目录返回格式错误')
    departments = []
    for department in row.get('departments') or []:
        if isinstance(department, dict):
            departments.append({'deptId': str(department.get('deptId') or ''), 'name': str(department.get('name') or '')})
    return {key: str(row.get(key) or '') for key in ('userId', 'name', 'pinyin', 'pinyinInitials')} | {'departments': departments}


class EmployeeDirectoryView(APIView):
    permission_classes = [IsAuthenticated, AppAdminPermission]

    def get(self, request):
        schema = EmployeeQuerySerializer(data=dict(request.query_params.items()))
        schema.is_valid(raise_exception=True)
        query = schema.validated_data
        page, size = query['page'], query['pageSize']
        try:
            if query['userId']:
                row, revision = org_client.get_auth_employee(query['userId'], expected_revision=query.get('orgRevision'))
                rows, total = ([row] if row else []), int(row is not None)
                if page > 1:
                    rows = []
            else:
                rows, total, revision = org_client.search_auth_employees(
                    keyword=query['q'], limit=size, offset=(page - 1) * size,
                    expected_revision=query.get('orgRevision'))
        except org_client.AuthOrgRevisionChanged:
            raise DomainError('人员名单已更新，请重新加载候选', code='ORG_REVISION_CONFLICT', status_code=409) from None
        response = Response({'ok': True, 'items': [employee_summary(row) for row in rows],
                             'pagination': {'page': page, 'pageSize': size, 'total': total},
                             'orgRevision': str(revision)})
        response['Cache-Control'] = 'no-store'
        return response
