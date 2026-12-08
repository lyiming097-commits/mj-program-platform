"""App-owned scheduling policy; keep the algorithm available for a later rollout."""
from django.conf import settings
from ...shared.errors import require


AUTOMATIC_DISABLED_REASON = '自动排程暂时停用，请手动安排日期并保存草案。'


def automatic_enabled():
    return settings.APS_AUTO_SCHEDULING_ENABLED


def require_automatic():
    require(automatic_enabled(), AUTOMATIC_DISABLED_REASON,
            code='APS_AUTO_SCHEDULING_DISABLED', status=409)


def capabilities():
    return {'automaticEnabled': automatic_enabled(),
            'automaticDisabledReason': '' if automatic_enabled() else AUTOMATIC_DISABLED_REASON}
