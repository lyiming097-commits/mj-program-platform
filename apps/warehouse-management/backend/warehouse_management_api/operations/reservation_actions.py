"""Explicit commands for procurement-linked unposted documents, not generic edits."""
from rest_framework import serializers
from rest_framework.decorators import action

from ..platform_api.actor import actor_from_request
from ..platform_api.serializers import CommandSerializer, StrictSerializer, StringIdField, DecimalStringField
from ..inventory.reservations.document_commands import split_issue, cancel_document


class SplitLine(StrictSerializer):
    id = StringIdField()
    quantity = DecimalStringField()


class SplitInput(CommandSerializer):
    lines = SplitLine(many=True, allow_empty=False)


class CancelInput(CommandSerializer):
    reason = serializers.CharField(max_length=2000, allow_blank=True, required=False)


class ReservationCancelActions:
    @action(detail=True, methods=['post'], url_path='cancel-reservation')
    def cancel_reservation(self, request, pk=None):
        row = cancel_document(self.queryset.model, pk, self.command_data(CancelInput), actor=actor_from_request(request))
        return self.command_response(row)


class ReservationIssueActions(ReservationCancelActions):
    @action(detail=True, methods=['post'], url_path='split-reservation')
    def split_reservation(self, request, pk=None):
        rows = split_issue(pk, self.command_data(SplitInput), actor=actor_from_request(request))
        return self.command_response(rows)
