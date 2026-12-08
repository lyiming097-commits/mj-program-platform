"""Deterministic, fail-closed consolidation planner. No database or network IO."""
import copy
import hashlib
import json
import re
from collections import Counter

TABLE_ORDER = '''app_configuration_revisions app_permission_rules service_capability_tags provider_tags reward_prizes service_providers service_projects project_nodes presales_approval_steps presales_approval_revisions midsales_proofs project_assignments service_ratings field_feedback service_rewards service_settlements service_settlement_events service_tickets ticket_messages service_resources workflow_cases project_events project_messages project_message_reads presales_tasks presales_task_reviews presales_work_logs presales_task_schedules private_attachments'''.split()
EXTRA_TABLES = {'presales_accounting', 'presales_value_confirmations', 'presales_task_comments', 'presales_task_drafts', 'presales_area_performance',
                'presales_deliverables', 'presales_deliverable_versions', 'presales_deliverable_files'}
KEYS = {
    'app_configuration_revisions': ['key'],
    'app_permission_rules': ['permission', 'scope_type', 'target_id'],
    'service_capability_tags': ['service_type', 'node_key', 'name'],
    'provider_tags': ['name'], 'reward_prizes': ['name'],
    'service_providers': ['auth_user_id'],
    'project_nodes': ['project_id', 'node_key'],
    'presales_approval_steps': ['node_id', 'sequence'],
    'presales_approval_revisions': ['step_id', 'revision'],
    'midsales_proofs': ['node_id', 'proof_type'],
    'project_assignments': ['project_id', 'node_id', 'provider_id'],
    'service_ratings': ['assignment_id'],
    'presales_task_schedules': ['node_id', 'round_number'],
}
TARGETS = {'project_node': 'project_nodes', 'presales_project': 'service_projects',
           'midsales_proof': 'midsales_proofs', 'feedback': 'field_feedback',
           'ticket': 'service_tickets', 'resource': 'service_resources',
           'provider_application': 'service_providers', 'presales_task': 'presales_tasks',
           'presales_review': 'presales_task_reviews'}
REFS = {'attachmentId': 'private_attachments', 'attachmentIds': 'private_attachments',
        'reasonAttachmentIds': 'private_attachments', 'archiveIds': 'private_attachments',
        'projectId': 'service_projects', 'presalesProjectId': 'service_projects',
        'midsalesProjectId': 'service_projects', 'relatedProjectId': 'service_projects',
        'nodeId': 'project_nodes', 'sourceNodeId': 'project_nodes',
        'providerId': 'service_providers', 'assignmentId': 'project_assignments',
        'sourceAssignmentId': 'project_assignments', 'taskId': 'presales_tasks',
        'parentId': 'presales_tasks', 'reviewId': 'presales_task_reviews',
        'currentReviewId': 'presales_task_reviews', 'workLogIds': 'presales_work_logs',
        'workLogId': 'presales_work_logs', 'feedbackId': 'field_feedback',
        'ticketId': 'service_tickets', 'resourceId': 'service_resources'}
EXTERNAL_IDS = {'userId', 'userIds', 'authUserId', 'actorUserId', 'updatedActorId',
                'productId', 'productIds', 'sourceCrmId', 'crmId', 'roundId',
                'newRoundId', 'ownerUserId', 'approverUserId', 'requestId'}
IMMUTABLE = {('project_events', 'before_values'), ('project_events', 'after_values'),
             ('presales_task_reviews', 'snapshot'), ('presales_tasks', 'completion_snapshot'),
             ('service_settlement_events', 'before'), ('service_settlement_events', 'after')}


class Conflict(ValueError):
    pass


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def mapped(mapping, table, value):
    if value in (None, ''):
        return value
    try:
        result = mapping[table][int(value)]
    except (KeyError, ValueError, TypeError):
        raise Conflict('Unresolved reference: %s/%s' % (table, value))
    return str(result) if isinstance(value, str) else result


def rewrite_live(value, mapping, path=()):
    if isinstance(value, list):
        return [rewrite_live(v, mapping, path + ('[]',)) for v in value]
    if not isinstance(value, dict):
        if isinstance(value, str) and '/api/after-sales/' in value:
            raise Conflict('Unrecognized legacy URL at ' + '.'.join(path))
        return value
    out = {}
    for key, v in value.items():
        if key in {'fieldSubmissions', 'fieldDrafts'}:
            if not isinstance(v, dict):
                raise Conflict('Invalid assignment-indexed JSON')
            out[key] = {str(mapped(mapping, 'project_assignments', k)): rewrite_live(x, mapping, path+(key, k)) for k, x in v.items()}
        elif key in REFS:
            out[key] = [mapped(mapping, REFS[key], x) for x in v] if isinstance(v, list) else mapped(mapping, REFS[key], v)
        elif key == 'id' and 'approvalSteps' in path:
            out[key] = mapped(mapping, 'presales_approval_steps', v)
        elif key == 'id' and 'files' in path:
            out[key] = mapped(mapping, 'private_attachments', v)
        elif key in {'productThumb', 'downloadUrl', 'url', 'previewUrl'} and isinstance(v, str) and v.startswith('/api/after-sales/'):
            match = re.fullmatch(r'/api/after-sales/attachments/(\d+)/download', v)
            if match:
                out[key] = '/api/after-sales-2/attachments/%s/download' % mapped(mapping, 'private_attachments', int(match[1]))
            elif re.fullmatch(r'/api/after-sales/product-catalog/\d+/(image(?:\?variant=[\w-]+)?|manual/[\w-]+)', v):
                out[key] = v.replace('/api/after-sales/', '/api/after-sales-2/', 1)
            else:
                raise Conflict('Unrecognized live URL: ' + v)
        elif v not in (None, '', [], {}) and (key == 'id' or re.search(r'(?:Id|Ids|_id|_ids)$', key)) and key not in EXTERNAL_IDS:
            raise Conflict('Unrecognized live reference at ' + '.'.join(path + (key,)))
        else:
            out[key] = rewrite_live(v, mapping, path + (key,))
    return out


def seed_closure(snapshot):
    """Only known initialization roots; fail if adopted by real business."""
    tables = snapshot['tables']
    excluded = {name: set() for name in tables}
    for row in tables['service_projects']['rows']:
        if row['code'] in {'PS-2026-001', 'MS-2026-001', 'AS-2026-001'}:
            if row.get('source_crm_id') or row.get('created_by') != 'system-seed' or row['business_data'].get('source') != '迈杰售后技术服务软件原型':
                raise Conflict('Known seed project was adopted or changed')
            excluded['service_projects'].add(row['id'])
    for row in tables['service_providers']['rows']:
        if row['auth_user_id'] in {'demo-zhang', 'demo-li', 'demo-wang', 'demo-chen', 'demo-xu'}:
            if row.get('created_by') != 'system-seed':
                raise Conflict('Known demo provider was adopted')
            excluded['service_providers'].add(row['id'])
    for name, signatures in [('workflow_cases', {'CP-2026-001', 'HP-2026-001', 'RA-2026-001'}), ('service_resources', set())]:
        for row in tables[name]['rows']:
            if (row.get('code') in signatures or (name == 'service_resources' and row['id'] in {1, 2, 3})) and row.get('created_by') == 'system-seed':
                excluded[name].add(row['id'])
    changed = True
    while changed:
        changed = False
        for name, table in tables.items():
            for row in table['rows']:
                linked = any(desc['relation'] and row[k] in excluded[desc['relation']] for k, desc in table['fields'].items())
                if name == 'private_attachments':
                    target = TARGETS.get(row['target_type'])
                    if target is None:
                        raise Conflict('Unknown attachment target')
                    linked = linked or row['target_id'] in excluded[target]
                if linked and row['id'] not in excluded[name]:
                    excluded[name].add(row['id']); changed = True
    for name, ids in excluded.items():
        for row in tables[name]['rows']:
            if row['id'] not in ids:
                continue
            if row.get('updated_by', '') not in {'', 'system-seed', 'system-migration'}:
                raise Conflict('Seed-related record edited by a real user: %s/%s' % (name, row['id']))
            if row.get('created_by', '') not in {'', 'system-seed', 'system-migration'}:
                raise Conflict('Real record references demo data: %s/%s' % (name, row['id']))
    return excluded


def plan(source, target, seed_baseline, ledger=()):
    if source.get('format') != 1 or source.get('source') != 'after_sales_api':
        raise Conflict('Wrong source snapshot format/application')
    if set(source['tables']) != set(TABLE_ORDER):
        raise Conflict('Unrecognized or missing source business tables')
    if set(target['tables']) != set(TABLE_ORDER) | EXTRA_TABLES:
        raise Conflict('Unrecognized or missing target business tables')
    for name in TABLE_ORDER:
        if source['tables'][name]['fields'] != target['tables'][name]['fields']:
            raise Conflict('Schema drift: ' + name)
    excluded = seed_closure(target)
    archive = []
    for name, ids in excluded.items():
        for r in target['tables'][name]['rows']:
            if r['id'] in ids:
                if seed_baseline.get(name, {}).get(str(r['id'])) != digest(r):
                    raise Conflict('Seed fingerprint changed; review adoption: %s/%s' % (name, r['id']))
                archive.append((name, r))
    existing = {name: {r['id']: r for r in table['rows'] if r['id'] not in excluded[name]} for name, table in target['tables'].items()}
    previous = {(r['source_table'], r['source_id']): r for r in ledger}
    mapping = {name: {} for name in TABLE_ORDER}
    for name in TABLE_ORDER:
        fields = source['tables'][name]['fields']
        key_fields = KEYS.get(name)
        def key(row):
            if name == 'service_projects':
                return (row['service_type'], row['source_crm_id']) if row['source_crm_id'] else None
            return tuple(row[k] for k in key_fields) if key_fields else None
        by_key = {}
        for r in existing[name].values():
            k = key(r)
            if k is not None:
                if k in by_key:
                    raise Conflict('Ambiguous natural key in ' + name)
                by_key[k] = r['id']
        next_id = max([target['tables'][name].get('high_water_id', 0)] + list(existing[name]) + list(excluded[name])) + 1
        source_keys = set()
        for row in source['tables'][name]['rows']:
            old = previous.get((name, row['id']))
            candidate = dict(row)
            for k in key_fields or []:
                if fields[k]['relation']:
                    candidate[k] = mapped(mapping, fields[k]['relation'], row[k])
            k = key(candidate)
            if k is not None:
                if k in source_keys:
                    raise Conflict('Ambiguous source natural key in ' + name)
                source_keys.add(k)
            new_id = old['target_id'] if old else by_key.get(k) if k is not None else None
            if old and new_id not in existing[name]:
                raise Conflict('Previously migrated target disappeared')
            if new_id is None:
                new_id = next_id; next_id += 1
            mapping[name][row['id']] = new_id
    writes = {}; mappings = []; unchanged = Counter(); overwritten = Counter()
    for name in TABLE_ORDER:
        writes[name] = []
        fields = source['tables'][name]['fields']
        for raw in source['tables'][name]['rows']:
            row = copy.deepcopy(raw)
            row['id'] = mapping[name][raw['id']]
            for k, desc in fields.items():
                if desc['relation']:
                    row[k] = mapped(mapping, desc['relation'], raw[k])
                elif desc['type'] == 'JSONField' and k == 'business_data':
                    row[k] = rewrite_live(raw[k], mapping)
            if name == 'private_attachments':
                target_table = TARGETS.get(row['target_type'])
                if target_table is None:
                    raise Conflict('Unknown attachment target: ' + row['target_type'])
                row['target_id'] = mapped(mapping, target_table, raw['target_id'])
                row['file'] = 'legacy-after-sales/' + raw['file']
            old = previous.get((name, raw['id']))
            current = existing[name].get(row['id'])
            source_hash, target_hash = digest(raw), digest(row)
            if old and current and digest(current) != old['target_hash']:
                raise Conflict('Target changed since import: %s/%s' % (name, row['id']))
            if current == row:
                unchanged[name] += 1
            else:
                if current:
                    overwritten[name] += 1
                writes[name].append(row)
            mappings.append(dict(source_table=name, source_id=raw['id'], target_id=row['id'],
                                 source_hash=source_hash, target_hash=target_hash, source_row=raw))
            existing[name][row['id']] = row
    # Check *all* retained target references too, including service2-only accounting/drafts.
    for name, rows in existing.items():
        for row in rows.values():
            for k, desc in target['tables'][name]['fields'].items():
                if desc['relation'] and row[k] is not None and row[k] not in existing[desc['relation']]:
                    raise Conflict('Orphan retained foreign key: %s/%s/%s' % (name, row['id'], k))
            if name == 'private_attachments':
                target_table = TARGETS.get(row['target_type'])
                if not target_table or row['target_id'] not in existing[target_table]:
                    raise Conflict('Orphan attachment target')
    # Existence alone does not prove ownership. Reject references into a
    # different project/task, including IDs embedded in runtime node JSON.
    nodes, assignments = existing['project_nodes'], existing['project_assignments']
    tasks, reviews = existing['presales_tasks'], existing['presales_task_reviews']
    for name, rows in existing.items():
        for row in rows.values():
            if row.get('node_id') is not None and row.get('project_id') is not None:
                if nodes[row['node_id']]['project_id'] != row['project_id']:
                    raise Conflict('Cross-project node: %s/%s' % (name,row['id']))
    for node in nodes.values():
        data=node['business_data']
        for key in ['fieldSubmissions','fieldDrafts']:
            for assignment_id, value in data.get(key,{}).items():
                assignment=assignments.get(int(assignment_id))
                if not assignment or assignment['node_id']!=node['id']:
                    raise Conflict('Cross-node field assignment')
                if value.get('providerId') and int(value['providerId'])!=assignment['provider_id']:
                    raise Conflict('Field submission provider mismatch')
        for step in data.get('approvalSteps',[]):
            if step.get('id') and existing['presales_approval_steps'].get(int(step['id']),{}).get('node_id')!=node['id']:
                raise Conflict('Cross-node approval JSON')
    for task in tasks.values():
        seen={task['id']};parent=task.get('parent_id')
        while parent is not None:
            if parent in seen or tasks[parent]['project_id']!=task['project_id']:
                raise Conflict('Task parent cycle or cross-project parent')
            seen.add(parent);parent=tasks[parent]['parent_id']
        if task['current_review_id'] and reviews[task['current_review_id']]['task_id']!=task['id']:
            raise Conflict('Task current-review ownership mismatch')
    for settlement in existing['service_settlements'].values():
        for field, linked in [('source_node_id',nodes),('source_assignment_id',assignments)]:
            if settlement[field] is not None and linked[settlement[field]]['project_id']!=settlement['project_id']:
                raise Conflict('Settlement source belongs to another project')
    stats = {name: len(rows) for name, rows in existing.items()}
    stats['soft_deleted_projects'] = sum(bool(r['deleted_at']) for r in existing['service_projects'].values())
    stats['soft_deleted_tasks'] = sum(bool(r['deleted_at']) for r in existing['presales_tasks'].values())
    from decimal import Decimal
    stats['effective_work_hours'] = str(sum((Decimal(r['hours']) for r in existing['presales_work_logs'].values() if not r['voided_at']), Decimal(0)))
    report = {'source_digest': digest(source), 'source_counts': {n: len(t['rows']) for n, t in source['tables'].items()},
              'target_before': {n: len(t['rows']) for n, t in target['tables'].items()}, 'target_after': stats,
              'archived': {n: len(ids) for n, ids in excluded.items() if ids},
              'writes': {n: len(rs) for n, rs in writes.items()}, 'source_overwrites': dict(overwritten), 'unchanged': dict(unchanged)}
    return writes, archive, mappings, report
