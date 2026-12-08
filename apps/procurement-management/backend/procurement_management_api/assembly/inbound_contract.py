"""Manual output is successful only with a real warehouse production source."""
from ..shared.errors import require


def validate_production_inbound(result):
    require(result.get('inboundType') == '生产完工入库'
        and str(result.get('productionTaskId', '')).isdigit()
        and bool(result.get('productionTaskNumber'))
        and isinstance(result.get('documents'), list) and bool(result['documents'])
        and all(isinstance(doc, dict) and str(doc.get('productionOutputLineId', '')).isdigit()
                for doc in result['documents']),
        '人工装配完成必须关联生产来源及生产入库明细，请核对仓储原单',
        code='ASSEMBLY_PRODUCTION_SOURCE_REQUIRED', status=409)
