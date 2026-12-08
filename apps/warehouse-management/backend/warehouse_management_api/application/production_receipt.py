from .source_receiving import register_receiving


def receive_production(task_id,payload,*,actor,key):
    documents=register_receiving('production_output',task_id,payload,actor=actor,key=key)
    return documents[0] if len(documents)==1 else documents


def receive_outsourced(order_id,payload,*,actor,key):
    return register_receiving('outsourced',order_id,payload,actor=actor,key=key)
