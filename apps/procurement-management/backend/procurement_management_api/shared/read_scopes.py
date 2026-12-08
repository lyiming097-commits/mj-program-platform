"""Validate optional foreign IDs before composing an authorized list query."""
from rest_framework import serializers


def related_filters(params, fields):
    identifier = serializers.UUIDField()
    return {lookup:identifier.run_validation(params[key]) for key,lookup in fields.items() if params.get(key)}
