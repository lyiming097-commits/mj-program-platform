"""Printable payment tickets; unrelated procurement-order print actions stay removed."""
from html import escape as e
from ..shared.money import text as money_text


def payment_html(ctx,row, *, display_decimals=False):
    ctx.require_settlement()
    def text(value):return e(str(value or ''))
    def quantity(value):
        if not display_decimals or value is None:
            return value
        raw = format(value, 'f')
        return raw.rstrip('0').rstrip('.') if '.' in raw else raw
    def amount(value):
        return money_text(value) if display_decimals and value is not None else value
    rows=[]
    for line in row.lines.select_related('task_product','purchase_order','expense'):
        snapshot = line.source_snapshot or {}
        product = snapshot.get('product', {})
        source = snapshot.get('source', {})
        rows.append('<tr>'+''.join('<td>'+text(x)+'</td>' for x in [line.line_no, row.number, source.get('contractNumber', ''),
            snapshot.get('taskNumber', ''), quantity(line.settlement_quantity), amount(line.amount), amount(line.amount), amount(line.discount), amount(line.discount),
            line.current_account, product.get('itemCode', ''), product.get('itemName') or line.non_order_subject or row.purpose])+'</tr>')
    headers=['行号','付款申请单号','合同号','订单单号','结算数量','结算实付金额','结算实付金额(本位币)','结算折扣金额','结算折扣金额(本位币)','往来科目','产品代码','产品名称']
    history='<br>'.join(text(f'{x.created_at.isoformat()} {x.user_id} {x.action} {x.reason}') for x in row.approvals.all())
    payments='<br>'.join(text(f'{x.number} {x.payment_date} {amount(x.amount)} {x.bank_voucher}'+('（已更正）' if x.is_void else '')) for x in row.transactions.all())
    return '<article class="payment-ticket"><h1>'+('预付单' if row.document_type=='prepay' else '付款单')+'</h1><p>单据编号：'+text(row.number)+'　单据日期：'+text(row.document_date)+'</p><p>核算单位：'+text(row.accounting_unit or row.ledger.name)+'　会计科目：'+text(row.accounting_subject)+'　项目：'+text(row.project)+'</p><p>收款方：'+text(row.payee_name)+'　银行：'+text(row.bank_name)+'　账户：'+text(row.bank_account)+'</p><p>币种：'+text(row.currency)+'　汇率类型：'+text(row.exchange_type)+'　汇率：'+text(quantity(row.exchange_rate))+'</p><table><thead><tr>'+''.join('<th>'+x+'</th>' for x in headers)+'</tr></thead><tbody>'+''.join(rows)+'</tbody></table><p>合计：'+text(amount(row.amount))+'　申请人：'+text(row.requester_user_id)+'　审核主管：'+text(row.supervisor_user_id)+'</p><p>用途：'+text(row.purpose)+'　备注：'+text(row.note)+'</p><h2>办理记录</h2><p>'+history+'</p><h2>付款记录</h2><p>'+payments+'</p></article>'
