"""Live customer references always use the customer's single canonical name."""
from ..models import CrmOpportunity, CrmVisit


def sync_customer_references(customer):
    """Update live display/search caches, keeping financial and audit snapshots intact."""
    CrmVisit.objects.filter(customer_id=customer.pk).update(customer_name=customer.name)
    CrmOpportunity.objects.filter(customer_id=customer.pk).update(customer_name=customer.name)
    CrmOpportunity.objects.filter(signing_customer_id=customer.pk).update(signing_customer_name=customer.name)
    CrmOpportunity.objects.filter(dealer_customer_id=customer.pk).update(dealer_customer_name=customer.name)
