"""Existing business tests explicitly refresh their source before reading it.

Production GET is read-only. New read-contract coverage lives in test_stock_snapshots.
"""
from ..inventory.stock_refresh import publish
from ..warehouse_sync.summary_reader import read_summary
from ..shared.errors import DomainError


class RefreshedStockFixture:
    def refreshed_summary(self, path='inventory/warehouse-summary', *, status=200, **kwargs):
        if kwargs.get('user','manager') != 'outsider':
            if status >= 500:
                with self.assertRaises(DomainError) as error:
                    publish(read_summary())
                self.assertEqual(error.exception.status,status)
                return {'code':error.exception.code}
            publish(read_summary())
        return self.api('get',path,status=status,**kwargs)
