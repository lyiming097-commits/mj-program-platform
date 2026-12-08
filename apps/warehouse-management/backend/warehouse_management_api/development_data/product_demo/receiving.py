"""Build clearly labelled simulated sources and receipts through domain commands."""
from ...application.inbound_posting import create_inbound, verify_arrival, assign_putaway, complete_inbound
from ...application.inbound_quality import inspect_receipt
from ...application.source_receiving import register_receiving
from ...source_documents.services.snapshots import load_source_snapshot
from .catalog import NOTE, operation_key
from .inventory import simulated_cost


def finish_putaway(doc, location, actor, key):
    assign_putaway(doc.pk, {'assigneeName': '模拟展示上架员', 'lines': [
        {'id': str(line.pk), 'locationId': str(location.pk)}
        for line in doc.lines.all() if (line.accepted_quantity if doc.purchase_order_id else line.actual_quantity) > 0
    ]}, actor=actor, version=doc.updated_at)
    doc.refresh_from_db()
    return complete_inbound(doc.pk, actor=actor, key=operation_key(key), version=doc.updated_at)


def seed_receiving(materials, company, warehouse, locations, day, actor):
    scope = {'companyId': str(company.pk), 'note': NOTE}
    stamp = day.isoformat()
    for kind in ('purchase', 'production', 'outsourced'):
        for stage in range(3):
            number = f'DEMO-PA-{company.code}-{kind.upper()}-{stage + 1:02}'
            selected = [((stage + offset) % len(materials), materials[(stage + offset) % len(materials)]) for offset in range(2)]
            lines = [{'sourceLineId': str(index + 1), 'materialId': str(material.pk),
                'plannedQuantity' if kind == 'production' else 'orderedQuantity': '20',
                **({} if kind == 'production' else {'unitPrice': simulated_cost(index)})} for index, material in selected]
            header = {**scope, 'sourceDocumentId': number, 'sourceValid': True, 'lines': lines}
            if kind == 'production':
                header.update(taskNo=number, taskDate=stamp, dueDate=stamp, sourceDocumentStatus='已下达',
                    workshopName='模拟展示车间', feedingLines=[{'sourceLineId': 'feed-1',
                    'materialId': str(materials[0].pk), 'plannedQuantity': '30'}])
            else:
                header.update(documentNo=number, orderDate=stamp, dueDate=stamp,
                    supplierName='模拟展示供应商（非真实往来方）', sourceApprovalFlag=True)
                if kind == 'purchase':
                    header['warehouseIds'] = [str(warehouse.pk)]
            source = load_source_snapshot(kind, header, actor=actor)
            if stage == 0:
                continue
            related = source.output_lines if kind == 'production' else source.lines
            indices = {material.pk: index for index, material in selected}
            docs = register_receiving('production_output' if kind == 'production' else kind, source.pk, {
                **scope, 'date': stamp, 'revision': source.revision,
                'lines': [{'lineId': str(line.pk), 'quantity': '6', 'warehouseId': str(warehouse.pk),
                    'locationId': str(locations[stage % 3].pk), 'unitCost': simulated_cost(indices[line.material_id]),
                    'batchNo': number + '-RECEIPT'} for line in related.all()],
            }, actor=actor, key=operation_key(number + ':receive'))
            if stage == 1:
                continue
            for doc in docs:
                if kind == 'purchase':
                    doc = inspect_receipt(doc.pk, {**scope, 'version': doc.updated_at.isoformat(),
                        'lines': [{'id': str(line.pk), 'actualQuantity': '6', 'acceptedQuantity': '5',
                            'rejectedQuantity': '1', 'note': '模拟质检异常，不代表实际质量'} for line in doc.lines.all()],
                    }, actor=actor)
                finish_putaway(doc, locations[stage % 3], actor, number + ':post')

    for stage in range(4):
        number = f'DEMO-PA-{company.code}-OTHER-{stage}'
        doc = create_inbound({**scope, 'warehouseId': str(warehouse.pk), 'date': stamp,
            'partyName': '模拟展示补充入库', 'sourceDisplay': number,
            'lines': [{'materialId': str(materials[stage].pk), 'quantity': '3',
                'batchNo': number, 'unitCost': simulated_cost(stage)}]}, actor=actor)
        if stage:
            verify_arrival(doc.pk, {'companyId': str(company.pk), 'lines': [
                {'id': str(line.pk), 'actualQuantity': '3'} for line in doc.lines.all()
            ]}, actor=actor, version=doc.updated_at)
            doc.refresh_from_db()
        if stage == 2:
            assign_putaway(doc.pk, {'assigneeName': '模拟展示上架员', 'lines': [
                {'id': str(line.pk), 'locationId': str(locations[stage % 3].pk)} for line in doc.lines.all()
            ]}, actor=actor, version=doc.updated_at)
        elif stage == 3:
            finish_putaway(doc, locations[stage % 3], actor, number + ':post')
