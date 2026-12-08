"""Pure preparation helpers; only the explicitly selected apps may change runtime."""
import copy
import hashlib
import json
import re
from pathlib import Path

APPS = {'after-sales', 'after-sales-2'}


def location_blocks(text):
    blocks = []
    pattern = re.compile(r'^        location (?:= )?(/(?:api/)?after-sales(?:-2)?/?)[^\n]*\{', re.M)
    for match in pattern.finditer(text):
        depth = 1; end = match.end()
        while depth:
            if text[end] == '{': depth += 1
            if text[end] == '}': depth -= 1
            end += 1
        blocks.append((match.start(),end,text[match.start():end]))
    if len(blocks) != 6:
        raise ValueError('Expected exactly the six app-owned locations, got %d' % len(blocks))
    return blocks


def maintenance(text):
    for start,end,block in reversed(location_blocks(text)):
        header = block.split('{',1)[0] + '{'
        if '/api/' in header:
            body = '\n            default_type application/json;\n            add_header Retry-After 60 always;\n            add_header Cache-Control "no-store" always;\n            return 503 \'{"ok":false,"code":"APPLICATION_MAINTENANCE","error":"迈杰服务正在升级，请稍后重试，未保存内容请保留"}\';\n        }'
        else:
            body = '\n            default_type text/html;\n            add_header Retry-After 60 always;\n            add_header Cache-Control "no-store" always;\n            return 503 \'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>迈杰服务维护中</title><h1>迈杰服务正在升级</h1><p>请稍后刷新。已打开页面中的未保存内容请保留。</p></html>\';\n        }'
        text = text[:start]+header+body+text[end:]
    return text


def scoped_gateway(current, generated):
    new_blocks = {b.split('{',1)[0].strip():b for _,_,b in location_blocks(generated)}
    for start,end,block in reversed(location_blocks(current)):
        header = block.split('{',1)[0].strip()
        current = current[:start]+new_blocks[header]+current[end:]
    # Add only new DNS variables referenced by replacement routes.
    new_sets = [line for line in generated.splitlines() if re.match(r'\s*set \$app_after_sales_legacy_', line)]
    if len(new_sets) != 2:
        raise ValueError('Missing legacy-service DNS variables')
    insertion = current.index('        location ')
    current = current[:insertion]+'\n'.join(new_sets)+'\n'+current[insertion:]
    return current


def scoped_registry(current, generated):
    result = copy.deepcopy(current)
    replacements = {a['id']:a for a in generated['apps'] if a['id'] in APPS}
    result['apps'] = [replacements.get(a['id'],a) for a in result['apps']]
    # Preserve existing service credentials/registration; original is offline.
    result['revision'] = hashlib.sha256(json.dumps(result['apps'],sort_keys=True).encode()).hexdigest()
    return result
