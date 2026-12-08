"""Company-title checks independent of invoice deduction eligibility."""
import re
import unicodedata

COMPANY_INVOICE_TYPES = {"增值税电子普通发票", "增值税专用发票", "通行费电子普通发票"}


def company_key(value):
    return re.sub(r"\s", "", unicodedata.normalize("NFKC", str(value or ""))).upper()


def invoice_buyer_error(invoice_type, buyer_name, company, *, requires_invoice=True, from_company=False):
    if not requires_invoice:
        return ""
    buyer = "" if from_company else str(buyer_name or "").strip()
    if buyer and company_key(buyer) != company_key(company):
        return "购买方名称与报销公司抬头不一致，请更换为所选公司抬头的票据"
    if not buyer and invoice_type in COMPANY_INVOICE_TYPES:
        return "未取得票面购买方名称，请核对原始票据并重新识别"
    return ""
