from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier
from uuid import uuid4
from django.db import close_old_connections, connection
from django.test import TransactionTestCase
from .test_task_handoff import ReceivedSheetFixture
from ..task_handoff.ingress import dispatch
from ..task_handoff.models import ReceivedProductionSheet, ReceivedProductionLine
from ..shared.errors import DomainError


class ReceivedHandoffConcurrencyTests(ReceivedSheetFixture,TransactionTestCase):
    def race(self,rows):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL concurrency')
        barrier=Barrier(2)
        def submit(data):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return dispatch(data)
            except DomainError as e:return e.code
            finally:close_old_connections()
        with ThreadPoolExecutor(2) as pool:return list(pool.map(submit,rows))

    def test_same_delivery_inbox_dedup(self):
        results=self.race([deepcopy(self.data),deepcopy(self.data)])
        self.assertEqual(results[0],results[1]);self.assertEqual(ReceivedProductionLine.objects.count(),1)

    def test_cross_document_source_claim_is_atomic(self):
        other=deepcopy(self.data);other.update(operationId=str(uuid4()),dispatchId=str(uuid4()),sheetId=str(uuid4()))
        results=self.race([deepcopy(self.data),other])
        self.assertEqual(sum(isinstance(r,dict) for r in results),1,results)
        self.assertEqual(ReceivedProductionSheet.objects.count(),1)
        self.assertEqual(ReceivedProductionLine.objects.count(),1)
