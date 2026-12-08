from django.urls import path
from .views import ReadFeed
from .summary import InventorySummary
from .reservations import ReservationCommands, ReservationFacts
from .production_materials import ProductionMaterials
from ..finished_inbounds.views import FinishedInbounds, AssemblyCompletionInbounds

urlpatterns = [path('inventory-summary', InventorySummary.as_view()),
    path('production-materials/query', ProductionMaterials.as_view()),
    path('finished-inbounds', FinishedInbounds.as_view()),
    path('assembly-completion-inbounds', AssemblyCompletionInbounds.as_view()),
    path('reservations/commands', ReservationCommands.as_view()), path('reservations', ReservationFacts.as_view())] + [path(resource, ReadFeed.as_view(), {'resource': resource})
               for resource in ('bindings', 'inventory', 'receipts', 'issues', 'returns')]
