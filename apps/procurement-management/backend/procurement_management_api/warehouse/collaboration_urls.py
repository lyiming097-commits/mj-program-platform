from django.urls import path
from .collaboration_views import LedgerFeed, SourceFeed, FeedbackView
from ..workshops.production_feed import ProductionSources

urlpatterns = [path('ledgers', LedgerFeed.as_view()), path('sources', SourceFeed.as_view()),
               path('production-sources', ProductionSources.as_view()), path('production-sources/<uuid:pk>', ProductionSources.as_view()),
               path('sources/<uuid:pk>', SourceFeed.as_view()), path('feedback', FeedbackView.as_view())]
