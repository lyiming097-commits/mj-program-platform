"""Create pre-cutover BOM executions for historical-data regression tests only.

New HTTP clients cannot use the former direct purchase confirmation route. These
fixtures exercise the retained historical execution logic below that admission
guard; new registrations and client rejection are tested in test_prepurchase.
"""
from django.test import override_settings


def confirm_historical_bom(test, run, items, *, status=200):
    with override_settings(PRE_PURCHASE_REQUIRE_REGISTRATION=False):
        return test.api('post', f"bom-runs/{run['id']}/confirm", {
            'expectedVersion': run['version'], 'items': items,
        }, user='buyer', status=status)
