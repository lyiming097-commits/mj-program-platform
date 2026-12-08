from ..shared.serializers import record


def catalog_detail(obj, ctx):
    # BOM主数据已迁移到产品档案；采购目录只投影本地账套、产品、物料和供应商。
    data = record(obj)
    if obj._meta.model_name == "item":
        from ..product_sync.queries import binding_for, product_metadata
        binding = binding_for(obj)
        if binding:
            data["product"] = product_metadata(binding)
    if obj._meta.model_name == "productseries":
        data.pop("defaultPurchaserUserId", None)
    elif obj._meta.model_name == "supplierledgerprofile":
        from ..settings.resolver import effective_data
        data["cooperationStatus"] = next((row["label"] for row in effective_data(obj.ledger_id)["supplier"]["statuses"]
                                          if row["id"] == obj.cooperation_status_key), obj.cooperation_status)
    return data
