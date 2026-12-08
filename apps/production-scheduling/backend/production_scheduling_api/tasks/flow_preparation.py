from ..catalogs.models import Item


def execution_item(target):
    return Item.objects.filter(code=target.item_code, unit=target.unit, enabled=True).first()
