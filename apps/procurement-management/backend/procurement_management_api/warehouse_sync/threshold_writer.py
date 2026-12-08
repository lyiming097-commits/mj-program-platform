"""PostgreSQL set-based threshold application; no persistent staging schema."""
from uuid import uuid4
from django.db import connection
from django.utils import timezone
from ..inventory.models import WarehouseMaterialThreshold
from ..shared.errors import require


def apply_thresholds_postgres(read, items, observed, *, locked=None):
    from psycopg import sql
    name = 'threshold_read_' + uuid4().hex
    table = sql.Identifier(WarehouseMaterialThreshold._meta.db_table)
    stage = sql.Identifier(name)
    now = timezone.now()
    matched_ids = {r['materialId'] for r in read['rows'] if r.get('matched')}
    known_ids = {r['material_external_id'] for r in locked or []}
    if locked is not None:
        require(all(r['as_of'] <= observed for r in locked), '仓储物料参数已有更新读取，请刷新', code='WAREHOUSE_STOCK_CHANGED', status=409)
    with connection.cursor() as cursor:
        # Temporary data belongs to this transaction and cannot outlive rollback.
        cursor.execute(sql.SQL('CREATE TEMP TABLE {} (id uuid, material_external_id varchar(128) PRIMARY KEY, '
            'item_id uuid, item_code varchar(128), unit varchar(32), safety_quantity numeric(22,6)) ON COMMIT DROP').format(stage))
        with cursor.cursor.copy(sql.SQL('COPY {} FROM STDIN').format(stage)) as writer:
            for row in read['rows']:
                if row.get('matched'):
                    item = items.get((row['code'], row['unit']))
                    writer.write_row((uuid4(), row['materialId'], item.pk if item else None,
                                      row['code'], row['unit'], row['safetyQuantity']))
        # Rows in scope were locked after Item locks by the caller. The unique
        # constraint arbitrates a concurrent first observation of an unbound row.
        if locked is None or matched_ids - known_ids:
            cursor.execute(sql.SQL('INSERT INTO {} (id,material_external_id,item_id,item_code,unit,safety_quantity,'
                'is_current,as_of,created_at,updated_at,created_by_user_id,updated_by_user_id,row_version) '
                'SELECT id,material_external_id,item_id,item_code,unit,safety_quantity,TRUE,%s,%s,%s,%s,\'\',1 '
                'FROM {} ORDER BY material_external_id ON CONFLICT (material_external_id) DO NOTHING').format(table, stage),
                [observed, now, now, 'service:procurement-warehouse-summary'])
        if locked is None or matched_ids - known_ids:
            cursor.execute(sql.SQL('SELECT 1 FROM {} t JOIN {} s USING(material_external_id) WHERE t.as_of>%s LIMIT 1').format(table, stage), [observed])
            require(cursor.fetchone() is None, '仓储物料参数已有更新读取，请刷新', code='WAREHOUSE_STOCK_CHANGED', status=409)
        cursor.execute(sql.SQL('UPDATE {} t SET item_id=s.item_id,item_code=s.item_code,unit=s.unit,'
            'safety_quantity=s.safety_quantity,is_current=TRUE,as_of=%s,updated_at=%s,'
            'row_version=t.row_version + CASE WHEN (t.item_id,t.item_code,t.unit,t.safety_quantity,t.is_current) '
            'IS DISTINCT FROM (s.item_id,s.item_code,s.unit,s.safety_quantity,TRUE) THEN 1 ELSE 0 END '
            'FROM {} s WHERE t.material_external_id=s.material_external_id').format(table, stage), [observed, now])
        # A full read can invalidate absent rows; a targeted read touches only
        # its requested codes. Do not build a 32k UUID NOT IN list.
        condition = sql.SQL('TRUE') if read['full'] else sql.SQL('t.item_code = ANY(%s)')
        params = [] if read['full'] else [[row['code'] for row in read['rows']]]
        absent = sql.SQL('NOT EXISTS (SELECT 1 FROM {} s WHERE s.material_external_id=t.material_external_id)').format(stage)
        cursor.execute(sql.SQL('SELECT 1 FROM {} t WHERE {} AND {} AND t.as_of>%s LIMIT 1').format(table, condition, absent), [*params, observed])
        require(cursor.fetchone() is None, '仓储物料参数已有更新读取，请刷新', code='WAREHOUSE_STOCK_CHANGED', status=409)
        cursor.execute(sql.SQL('UPDATE {} t SET is_current=FALSE WHERE {} AND {} AND t.is_current').format(table, condition, absent), params)
        # ON COMMIT DROP also releases temporary data after errors/rollback.
