"""Close RequestFactory responses without closing TestCase's transaction.

Django's test client uses the same signal isolation for response cleanup.
File and streaming resources still close normally.
"""
from django.core.signals import request_finished
from django.db import close_old_connections


def close_test_response(response):
    request_finished.disconnect(close_old_connections)
    try:
        response.close()
    finally:
        request_finished.connect(close_old_connections)
