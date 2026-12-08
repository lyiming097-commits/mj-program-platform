from ..integrations import unavailable

prepare = unavailable
dispatch = unavailable


def projection(sheet):
    return {'canDispatch': False, 'reason': '尚未接入真实仓储协作', 'status': 'unlinked'}
