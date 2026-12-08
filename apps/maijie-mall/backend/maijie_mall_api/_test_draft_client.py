"""Normal-client revisions for older workflow fixtures (conflict tests opt out)."""
import re
from .models import Solution, SolutionTemplate, SolutionWorkingDraft, SolutionTemplateWorkingDraft
from .working_drafts import draft_revision


def with_current_draft_revision(payload, path, user_id, solution=None):
    data = dict(payload or {})
    if '_draft_revision' in data:
        return data
    template_match = re.search(r'/solution-templates/(\d+)', path)
    if template_match:
        template = SolutionTemplate.objects.filter(pk=template_match[1]).first()
        if template:
            draft = SolutionTemplateWorkingDraft.objects.filter(template=template, user__auth_user_id=user_id).first()
            data['_draft_revision'] = draft_revision(draft, template)
    else:
        solution_match = re.search(r'/solutions/(\d+)', path)
        if solution_match:
            if not any(part in path for part in ("working-draft", "/versions", "/import", "/exports/")):
                return data
            solution = Solution.objects.filter(pk=solution_match[1]).first()
        if solution:
            draft = SolutionWorkingDraft.objects.filter(solution=solution, user__auth_user_id=user_id).first()
            data['_draft_revision'] = draft_revision(draft)
    return data
