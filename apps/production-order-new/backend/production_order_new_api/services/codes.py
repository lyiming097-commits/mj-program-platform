from django.utils import timezone


def next_code(prefix, model, field_name):
    base = f"{prefix}-{timezone.localtime().strftime('%Y%m%d%H%M%S')}"
    value = base
    index = 1
    manager = model.objects
    while manager.filter(**{field_name: value}).exists():
        index += 1
        value = f"{base}-{index:02d}"
    return value
