from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import Opportunity, Solution, SolutionItem
from .solution_anomalies import invalidate_changed_review


@receiver(post_save, sender=Solution)
def solution_changed(sender, instance, raw=False, **kwargs):
    if not raw:
        invalidate_changed_review(instance.pk)


@receiver(post_save, sender=SolutionItem)
@receiver(post_delete, sender=SolutionItem)
def item_changed(sender, instance, raw=False, **kwargs):
    if not raw:
        invalidate_changed_review(instance.solution_id)


@receiver(post_save, sender=Opportunity)
def opportunity_changed(sender, instance, raw=False, **kwargs):
    if raw:
        return
    for solution_id in instance.solutions.filter(
        anomaly_review__isnull=False, anomaly_review__invalidated_at__isnull=True,
    ).values_list("id", flat=True):
        invalidate_changed_review(solution_id)
