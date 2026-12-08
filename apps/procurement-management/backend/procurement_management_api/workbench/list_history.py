"""Project explicit historical display facts in SQL, excluding document/BOM bodies."""
from django.db.models import F, Func, JSONField
from django.db.models.functions import JSONObject


class DisplayProducts(Func):
    output_field = JSONField()

    def as_postgresql(self, compiler, connection, **extra):
        sql, params = compiler.compile(self.source_expressions[0])
        return (f"(SELECT COALESCE(jsonb_agg(value - 'bom' - 'files' - 'attachments'), '[]'::jsonb) "
                f"FROM jsonb_array_elements(COALESCE({sql}, '[]'::jsonb)))", params)

    def as_sqlite(self, compiler, connection, **extra):
        sql, params = compiler.compile(self.source_expressions[0])
        return (f"(SELECT json_group_array(json(json_remove(value,'$.bom','$.files','$.attachments'))) "
                f"FROM json_each(COALESCE({sql}, '[]')))", params)


class ActivityTimes(Func):
    output_field = JSONField()

    def as_postgresql(self, compiler, connection, **extra):
        sql, params = compiler.compile(self.source_expressions[0])
        return (f"(SELECT COALESCE(jsonb_agg(jsonb_build_object('time',value->'time')), '[]'::jsonb) "
                f"FROM jsonb_array_elements(COALESCE({sql}, '[]'::jsonb)))", params)

    def as_sqlite(self, compiler, connection, **extra):
        sql, params = compiler.compile(self.source_expressions[0])
        return (f"(SELECT json_group_array(json_object('time',json_extract(value,'$.time'))) "
                f"FROM json_each(COALESCE({sql}, '[]')))", params)


def history_projection():
    prefix = 'source_snapshot__prototype__'
    keys = ['prototypeStage','sourcingOnly','closeout','procurementCloseout','shipmentRecords',
            'stagePlanDates','stageSchedule','schedule','nodePlanDates','stageActualDates','nodeDates',
            'executionSchedule','buyer','sales','procurementTracking','review']
    return JSONObject(**{key:F(prefix+key) for key in keys},
        contract=JSONObject(**{key:F(prefix+'contract__'+key) for key in ['signedAt','signDate']}),
        activity=ActivityTimes(F(prefix+'activity')),
        source=JSONObject(**{key:F(prefix+'source__'+key) for key in ['date','customer','maker','sales','number']}),
        products=DisplayProducts(F(prefix+'products')))
