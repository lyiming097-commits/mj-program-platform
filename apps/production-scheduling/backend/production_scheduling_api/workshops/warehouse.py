"""Warehouse writes remain closed until a real service adapter is installed."""
from ..integrations import unavailable

prepare_publication = unavailable
request_receipt = unavailable
publish_receipt = unavailable
attach_receipt = unavailable
