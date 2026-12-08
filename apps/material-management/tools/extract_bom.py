# One-time migration provenance only. Do not rerun: reviewed implementation has diverged.
"""Development-only extraction of the original BOM domain. No cross-App runtime imports."""
from pathlib import Path
import ast
import hashlib

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / 'apps/product-archive/backend/product_archive'
TARGET = ROOT / 'apps/material-management/backend/material_management_api/bom'
OVERRIDES = set('''request_is_product_archive_admin request_can_maintain_bom request_can_view_bom request_user_id request_product_archive_subject permission_scopes_match_subject automatic_bom_administrator_scopes configuration_revision_value lock_configuration_revision advance_configuration_revision require_product_archive_permission_admin record_archive_history archive_item_history_name history_to_dict product_detail_to_dict product_directory_to_dict product_field_permissions_for_item filter_product_queryset_by_managed_domains require_product_managed_domain_access product_kingdee_code'''.split())
ROOTS = '''base_bom_materials base_bom_material_detail base_bom_material_restore base_bom_import_template standard_bom standard_bom_export standard_bom_import_template standard_bom_import product_bom_combinations product_bom_combination_detail bom_permissions bom_groups'''.split()
source = (SOURCE / 'views.py').read_text()
module = ast.parse(source)
def declared(n):
    if isinstance(n, (ast.FunctionDef, ast.ClassDef)): return [n.name]
    if isinstance(n, (ast.Assign, ast.AnnAssign)):
        return [x.id for target in (n.targets if isinstance(n, ast.Assign) else [n.target]) for x in ast.walk(target) if isinstance(x, ast.Name)]
    return []
definitions = {name:n for n in module.body for name in declared(n)}
selected = set()
def add(name):
    if name in selected or name in OVERRIDES or name not in definitions: return
    selected.add(name)
    for x in ast.walk(definitions[name]):
        if isinstance(x,ast.Name) and isinstance(x.ctx,ast.Load):add(x.id)
for name in ROOTS:add(name)
header='''"""BOM business rules extracted from product-archive; all storage and access are local.

Original source is retained verbatim where possible so migration preserves behavior.
Product directory/authorization is the sole remaining product-archive API dependency.
"""
import calendar, csv, hashlib, io, json, re, uuid, zipfile
from collections import Counter
from datetime import date as date_type, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import quote
from xml.etree import ElementTree
from xml.sax.saxutils import escape as xml_escape
from django.core.exceptions import RequestDataTooBig
from django.db import IntegrityError, connection, transaction
from django.db.models import Q
from django.db.models.functions import Upper
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Protection, Side
from openpyxl.comments import Comment
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.utils import get_column_letter
import xlrd
from xlrd.biffh import XLRDError
from ..org_client import AuthOrgClientError, get_auth_organization_snapshot
from .models import *
from .support import *
'''
segments=[]
for n in module.body:
    if set(declared(n))&selected:
        start=min([n.lineno]+[d.lineno for d in getattr(n,'decorator_list',[])])
        segments.append('\n'.join(source.splitlines()[start-1:n.end_lineno]))
TARGET.mkdir(parents=True,exist_ok=True)
(TARGET/'__init__.py').write_text('')
(TARGET/'domain.py').write_text(header+'\n\n'+'\n\n\n'.join(segments)+'\n')
print('Extracted',len(segments),'definitions;',len((TARGET/'domain.py').read_text().splitlines()),'lines')
print('Source sha256', hashlib.sha256(source.encode()).hexdigest())
# Preserve stable integer IDs used by downstream consumers.
model_source=(SOURCE/'models.py').read_text(); model_ast=ast.parse(model_source)
model_names=set('TimeStampedModel ProductArchiveBaseBomMaterial ProductArchiveStandardBom ProductArchiveStandardBomNode ProductArchiveProductBomCombination ProductArchiveProductBomCombinationItem ProductArchiveBomGroup ProductArchiveBomPermission ProductArchiveHistory'.split())
model_chunks=[]
for n in model_ast.body:
    if isinstance(n,ast.ClassDef) and n.name in model_names:
        chunk=ast.get_source_segment(model_source,n).replace('db_table = "product_archive_', 'db_table = "mm_bom_').replace('name="idx_pa_', 'name="idx_mm_').replace('name="uq_pa_', 'name="uq_mm_')
        if n.name=='TimeStampedModel':
            model_chunks.append(chunk)
            model_chunks.append('''class ProductArchiveProduct(TimeStampedModel):
    """Local product reference; master product data remains in product-archive."""
    name = models.CharField(max_length=255, blank=True)
    model = models.CharField(max_length=255, blank=True)
    product_domain = models.CharField(max_length=255, blank=True, db_index=True)
    kingdee_code = models.CharField(max_length=128, blank=True)
    payload = models.JSONField(default=dict)
    source_revision = models.CharField(max_length=128, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "mm_bom_product_reference"
        ordering = ["id"]
''')
        else:model_chunks.append(chunk)
(TARGET/'models.py').write_text('from django.db import models\n\nBASE_BOM_WORKSHOP_PROCESS_OPTIONS = ("钣金下料", "钣金折弯", "钣金五金", "钣金焊接", "钣金喷塑", "木工", "装配")\n\n'+'\n\n'.join(model_chunks)+'\n')
