from django.urls import path
from .views_anomalies import internal_solution_anomaly_reviews

from .views_internal import (
    internal_conversion_requests,
    internal_crm_opportunity_amounts,
    internal_crm_solution_products,
)


urlpatterns = [
    path("v1/solution-anomaly-reviews", internal_solution_anomaly_reviews),
    path("v1/solutions/<int:solution_id>/anomaly-review", internal_solution_anomaly_reviews),
    path("v1/solutions/<int:solution_id>/anomaly-review/confirm", internal_solution_anomaly_reviews, {"action": "confirm"}),
    path("v1/solutions/<int:solution_id>/anomaly-review/edit", internal_solution_anomaly_reviews, {"action": "edit"}),
    path("v1/solutions/<int:solution_id>/anomaly-review/revoke", internal_solution_anomaly_reviews, {"action": "revoke"}),
    path(
        "v1/crm-solution-products",
        internal_crm_solution_products,
        name="internal-crm-solution-products",
    ),
    path(
        "v1/crm-opportunity-amounts",
        internal_crm_opportunity_amounts,
        name="internal-crm-opportunity-amounts",
    ),
    path(
        "v1/product-conversion-requests",
        internal_conversion_requests,
        name="internal-product-conversion-requests",
    ),
    path(
        "v1/product-conversion-requests/<uuid:request_id>",
        internal_conversion_requests,
        name="internal-product-conversion-request-detail",
    ),
    path(
        "v1/product-conversion-requests/<uuid:request_id>/media/<int:media_index>",
        internal_conversion_requests,
        {"action": "media"},
        name="internal-product-conversion-request-media",
    ),
    path(
        "v1/product-conversion-requests/<uuid:request_id>/decision",
        internal_conversion_requests,
        {"action": "decision"},
        name="internal-product-conversion-request-decision",
    ),
]
