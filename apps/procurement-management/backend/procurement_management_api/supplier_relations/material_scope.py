"""Supplier maintenance uses identities synchronized from the material archive."""

from ..catalogs.models import Item


def archive_items():
    # A product and a material may share an identity. Check the binding, not kind,
    # origin, a nonempty code, or the current outcome of the latest sync attempt.
    return Item.objects.filter(material_binding__isnull=False)
