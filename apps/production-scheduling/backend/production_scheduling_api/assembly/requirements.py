"""Assembly demand is an admitted frozen source quantity, never an inferred purchase."""
from decimal import Decimal


def target_requirement(product, target=None, *, committed_quantity=Decimal(0)):
    quantity = target.required_quantity if target else product.quantity
    quantity = quantity if product.supply == 'make' else Decimal(0)
    quantity = max(quantity, committed_quantity)
    return {'required': quantity > 0, 'requiredQuantity': quantity}
