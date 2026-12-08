"""Build the temporary compatible backend source, without changing final App code.

The verified final source closes local execution. Until the frontend review is
complete, restore only retired endpoint implementations from the task-start
baseline into a separate candidate tree. New handoff claims always win. Never
deploy this tree as the final cutover artifact.
"""
import argparse
import ast
import json
import shutil
from pathlib import Path


def merge_missing(old, new):
    before, current = ast.parse(old), ast.parse(new)
    names = {node.name: node for node in current.body if isinstance(node, (ast.FunctionDef, ast.ClassDef))}
    pieces = []
    for node in before.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            statement = ast.get_source_segment(old, node)
            if statement not in new:
                pieces.append(statement)
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name not in names:
            pieces.append(ast.get_source_segment(old, node))
        elif isinstance(node, ast.ClassDef) and node.name in names:
            target = names[node.name]
            methods = {item.name for item in target.body if isinstance(item, ast.FunctionDef)}
            additions = [ast.get_source_segment(old, item) for item in node.body
                         if isinstance(item, ast.FunctionDef) and item.name not in methods]
            if additions:
                # Class methods are restored via assignment to avoid changing
                # the current class body or source locations of final code.
                for index, method in enumerate(additions):
                    parsed = ast.parse(method).body[0]
                    method_name = parsed.name
                    method = method.replace('def '+method_name+'(', 'def _compat_'+node.name+'_'+method_name+'(', 1)
                    pieces += [method, f'{node.name}.{method_name} = _compat_{node.name}_{method_name}']
    return new + '\n\n# Temporary frontend-review compatibility, excluded from final cutover.\n' + '\n\n'.join(pieces) + '\n'


def build(baseline, final, target):
    shutil.copytree(final, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.sqlite3'))
    old = baseline / 'procurement_management_api'
    new = target / 'procurement_management_api'
    restored = []
    for rel in ('workshops/group_issue/__init__.py', 'workshops/group_issue/views.py',
                'workshops/group_issue/services.py', 'workshops/group_issue/serializers.py',
                'workshops/route_execution.py', 'workshops/configuration.py',
                'workshops/urls.py', 'workshops/views.py', 'workshops/task_services.py',
                'assembly/urls.py', 'production/urls.py', 'production/queries.py'):
        dest = new / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(old / rel, dest)
        restored.append(rel)
    for rel in ('workshops/serializers.py', 'workshops/feeding_services.py',
                'assembly/serializers.py', 'assembly/services.py', 'assembly/views.py',
                'production/completion.py', 'production/views.py'):
        dest = new / rel
        dest.write_text(merge_missing((old / rel).read_text(), dest.read_text()))
        restored.append(rel)
    guards = '''from ..shared.errors import require
from .models import ProductionSheetClaim

def production(order):
    keys = ['production:'+str(pk) for pk in order.lines.values_list('pk', flat=True)]
    require(not ProductionSheetClaim.objects.filter(source_key__in=keys, active=True).exists(),
        '来源已通过任务单下发生产排程，不能再次本地下达或登记', code='SOURCE_ALREADY_DISPATCHED', status=409)

def assembly(sheet):
    from .services import require_editable
    require_editable('assembly', sheet)
'''
    (new / 'task_handoff/legacy_cutover_guards.py').write_text(guards)
    path = new / 'workshops/task_services.py'
    src = path.read_text().replace('    check_version(order, data["expectedVersion"])',
        '    from ..task_handoff.legacy_cutover_guards import production\n    production(order)\n    check_version(order, data["expectedVersion"])')
    path.write_text(src)
    path = new / 'assembly/services.py'
    src = path.read_text().replace('def dispatch(ctx, sheet, data):',
        'def dispatch(ctx, sheet, data):\n    from ..task_handoff.legacy_cutover_guards import assembly\n    assembly(sheet)')
    # Old official clients still supply a local team; new clients deliberately
    # omit it. Keep each contract intact during review, without changing final
    # code. The same freeze guard protects both save paths.
    old_src = (old / 'assembly/services.py').read_text()
    functions = {node.name: ast.get_source_segment(old_src, node) for node in ast.parse(old_src).body
                 if isinstance(node, ast.FunctionDef)}
    src += '\n_final_save = save\n_final_detail = detail\n'
    src += functions['save'].replace('def save(', 'def _compat_save(', 1) + '\n'
    src += functions['detail'].replace('def detail(', 'def _compat_detail(', 1) + '\n'
    src += '''
def save(ctx, task, data, sheet=None):
    if sheet:
        from ..task_handoff.services import require_editable
        require_editable('assembly', sheet)
    return (_compat_save if data.get('groupId') else _final_save)(ctx, task, data, sheet)

def detail(sheet):
    from ..task_handoff.services import projection
    return {**(_compat_detail(sheet) if sheet.group_id else _final_detail(sheet)), **projection('assembly', sheet)}
'''
    path.write_text(src)
    path = new / 'production/completion.py'
    src = path.read_text()
    tree = ast.parse(src)
    # Both old manual completion functions operate on a production order.
    for node in reversed(tree.body):
        if isinstance(node, ast.FunctionDef) and node.name != 'detail':
            args = [arg.arg for arg in node.args.args]
            if 'order' in args:
                lines = src.splitlines(keepends=True)
                lines.insert(node.body[0].lineno - 1, '    from ..task_handoff.legacy_cutover_guards import production\n    production(order)\n')
                src = ''.join(lines)
    path.write_text(src)
    for path in new.rglob('*.py'):
        ast.parse(path.read_text(), str(path))
    (target / 'transition-source.json').write_text(json.dumps({'purpose': 'frontend review only',
        'baseline': str(baseline), 'final': str(final), 'restored': restored,
        'guards': 'Active task-sheet claims reject all local issue/manual completion. Final candidate removes restored code.'}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline-backend', type=Path, required=True)
    parser.add_argument('--final-backend', type=Path, required=True)
    parser.add_argument('--target-backend', type=Path, required=True)
    args = parser.parse_args()
    if args.target_backend.exists():
        parser.error('target must be a new isolated directory')
    build(args.baseline_backend, args.final_backend, args.target_backend)
