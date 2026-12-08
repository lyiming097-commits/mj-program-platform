"""Archive identity only; manufacturing configuration belongs to procurement."""
from copy import deepcopy

FIELDS = ('materialId', 'materialRevision')


def material_metadata(source):
    return {key: deepcopy(source[key]) for key in FIELDS if key in source}
