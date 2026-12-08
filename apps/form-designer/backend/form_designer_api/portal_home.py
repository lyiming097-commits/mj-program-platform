"""Read-only homepage contract for the platform Portal; business ACL stays here."""
from .category_supervisors import effective_category, recycled_categories
from .handlers import list_workflows
from .services import list_approval_records


def homepage(current_user):
    records = list_approval_records(current_user, 'personal', personal_candidates=True)
    predicates = {
        'pending': lambda item: item['canHandle'],
        'mine': lambda item: item['mine'],
        'processed': lambda item: item['processed'],
        'copied': lambda item: item['copied'],
    }
    sections = {}
    for scope, predicate in predicates.items():
        # Even application administrators see their own homepage, not all records.
        selected = sorted((item for item in records if predicate(item)),
                          key=lambda item: item.get('taskArrivedAt') or item.get('createdAt') or '', reverse=True)
        sections[scope] = {'total': len(selected), 'items': selected[:6]}

    archived = recycled_categories()
    workflows = []
    for workflow in list_workflows(current_user):
        snapshot = workflow.get('publishedSnapshot')
        if not snapshot or workflow.get('disabledAt') or workflow.get('deletedAt'):
            continue
        category = effective_category(workflow)
        if category in archived:
            continue
        form = snapshot.get('formSchema') or {}
        permissions = form.get('permissions') or {}
        if permissions.get('canSubmit') is False:
            continue
        if permissions.get('accessMode') == 'members' and current_user['username'] not in permissions.get('members', []):
            continue
        workflows.append({'id': workflow['id'], 'name': snapshot.get('name') or workflow['name'],
                          'formName': form.get('name') or snapshot.get('name') or workflow['name'],
                          'category': category})
    return {'sections': sections, 'workflows': workflows}
