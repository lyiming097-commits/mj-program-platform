"""Derived display names let a document page stand alone from large directories."""
def display_fields(instance):
    name=instance._meta.model_name
    result={}
    if name in ('purchaseorderline','productionoutputline','productionfeedingline','salesrequestline','outsourcedorderline'):
        material=instance.material
        from ..companies.scope import company_of
        from ..master_data.models import MaterialCompanyProfile
        company=company_of(instance)
        if hasattr(material, '_read_company_profiles'):
            profile=next((row for row in material._read_company_profiles if company and row.company_id == company.pk), None)
        else:
            profile=MaterialCompanyProfile.objects.select_related('default_warehouse').filter(
                company=company, material=material).first() if company else None
        warehouse=profile.default_warehouse if profile else None
        result.update(defaultWarehouseId=str(warehouse.pk) if warehouse else None,
            warehouseName=warehouse.name if warehouse else '')
    if name in ('inboundorderline','outboundorderline'):
        location=instance.location
        result.update(locationCode=location.code if location else '',warehouseName=location.warehouse.name if location else '')
    if name=='transferorderline':
        result.update(fromLocationCode=instance.from_location.code,toLocationCode=instance.to_location.code)
    if name=='inventorycountline':
        result.update(materialCode=instance.material.code,materialName=instance.material.name,
            specification=instance.material.specification,unit=instance.material.unit,
            batchNo=instance.lot.batch_no,locationCode=instance.location.code)
    if name in ('inboundorderline', 'outboundorderline', 'transferorderline'):
        from ..operations.finance_reads import line_finance
        result.update(line_finance(instance))
    return result
