"""Batch-prefetch source document rows without loading production configuration."""
from django.db.models import prefetch_related_objects

def prepare_production_page(rows,ctx):
    prefetch_related_objects(rows,'lines')
