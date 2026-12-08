from django.urls import path, re_path
from .views import (
    TaskArchiveView,
    TaskExecutionDetail,
    TaskExecutionOperation,
    TaskNodeRecordView,
    TaskView,
    TaskAction,
    TaskFlowCommand,
)
from ..warehouse_sync.reservations.views import StockPreview, CancelReservations
from ..warehouse.finished_inbounds.views import FinishedInboundDispatchView, FinishedInboundOptionsView
from ..assembly.completion_views import CompletionInboundOptions, RetryCompletionInbound


from .options import TaskOptionsView

from ..production_bridge.views import ReleaseHistory

from ..production_bridge.views import CancelRelease

urlpatterns = [
    path('<uuid:pk>/production-release-batches', ReleaseHistory.as_view()),
    path('<uuid:pk>/production-release-batches/<uuid:batch_id>/cancel',CancelRelease.as_view()),
    path('<uuid:pk>/production-release-batches/<uuid:batch_id>/resume',CancelRelease.as_view(resume=True)),
    path("options", TaskOptionsView.as_view()),
    path('<uuid:pk>/assembly-completion-options', CompletionInboundOptions.as_view()),
    path('<uuid:pk>/assembly-completions/<uuid:record_id>/retry-inbound', RetryCompletionInbound.as_view()),
    path('<uuid:pk>/finished-inbound-options', FinishedInboundOptionsView.as_view()),
    path('<uuid:pk>/preparations/<uuid:registration_id>/warehouse-dispatch', FinishedInboundDispatchView.as_view()),
    path('<uuid:pk>/stock-reservation-preview', StockPreview.as_view()),
    path('<uuid:pk>/stock-reservations/cancel', CancelReservations.as_view()),
    path("", TaskView.as_view()),
    path("<uuid:pk>/execution-detail", TaskExecutionDetail.as_view()),
    path("<uuid:pk>/execution-operations/<str:operation_id>", TaskExecutionOperation.as_view()),
    path("<uuid:pk>/node-records", TaskNodeRecordView.as_view()),
    path("<uuid:pk>/archive", TaskArchiveView.as_view()),
    path("<uuid:pk>/flow/<str:action>", TaskFlowCommand.as_view()),
    path("<uuid:pk>", TaskView.as_view()),
    re_path(
        r"^(?P<pk>[0-9a-f-]{36})/(?P<operation>review|receive|source-change|assignments)$",
        TaskAction.as_view(),
    ),
]
