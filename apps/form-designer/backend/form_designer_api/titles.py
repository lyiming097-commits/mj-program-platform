"""Application titles come from published settings, never arbitrary field values."""
import re


def application_title(form: dict, applicant: str, workflow_name: str = "") -> str:
    page_name = str(form.get("name") or "").strip() or str(workflow_name or "").strip() or "流程申请"
    applicant = str(applicant or "").strip()
    default = f"{applicant}发起的{page_name}" if applicant else page_name
    settings = form.get("pageSettings") or {}
    template = str(settings.get("customTitle") or "").strip() if settings.get("titleMode") == "custom" else ""
    tokens = {"申请人": applicant, "页面名称": page_name}
    title = re.sub(r"\{\{\s*(申请人|页面名称)\s*\}\}", lambda match: tokens[match[1]], template).strip()
    return (title or default)[:200]


def with_application_title(run: dict) -> dict:
    """Correct legacy display from its own snapshot without updating stored data."""
    if run.get("titleVersion") == 1:
        return run
    form = run.get("formSchema")
    if not isinstance(form, dict) or not form:
        # No historic snapshot: do not apply today's edited form settings.
        return run
    if not run.get("applicant") or not (form.get("name") or run.get("workflowName")):
        return run
    return {**run, "title": application_title(form, run.get("applicant", ""), run.get("workflowName", ""))}
