#!/usr/bin/env python3
"""Rebuild the offline HTML; --refresh-data takes consistent, read-only full snapshots."""
import argparse, json, subprocess, os
from pathlib import Path
APP=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--refresh-data',action='store_true')
p.add_argument('--container',default='mj_dev_management_backend')
p.add_argument('--feedback-container',default='mj_feedback_backend')
p.add_argument('--output-dir')
a=p.parse_args()
if a.refresh_data:
    def extract(script,container):
        result=subprocess.run(['docker','exec','-i',container,'python','manage.py','shell','-c','exec(__import__("sys").stdin.read())'],input=(APP/'scripts'/script).read_text(),text=True,capture_output=True)
        if result.returncode:
            # Diagnostics contain source lines only; do not print record values.
            error=result.stderr.splitlines()
            print('\n'.join(error[-8:]))
            raise SystemExit('Full read-only extraction failed; existing snapshot unchanged.')
        lines=[x for x in result.stdout.splitlines() if x.startswith('{')]
        if len(lines)!=1: raise SystemExit('Invalid full export response; existing snapshot unchanged.')
        return json.loads(lines[0])
    seed=extract('export_offline_seed.py',a.container)
    seed['feedbackSnapshot']=extract('export_offline_feedback.py',a.feedback_container)
    cover_ids=[p['productArchiveId'] for p in seed['products'] if p.get('hasCoverImage')]
    cover_script=(APP/'scripts/export_offline_covers.py').read_text()
    result=subprocess.run(['docker','exec','-i','mj_product_archive_backend','python','manage.py','shell','-c',cover_script],input=json.dumps(cover_ids),text=True,capture_output=True)
    if result.returncode: raise SystemExit('Read-only cover export failed: '+result.stderr.splitlines()[-1])
    lines=[x for x in result.stdout.splitlines() if x.startswith('{')]
    if len(lines)!=1: raise SystemExit('Incomplete cover response')
    covers=json.loads(lines[0]);seed['coverSnapshot']={k:v for k,v in covers.items() if k!='assets'}
    assets=[asset for asset in seed.pop('binaryAssets')+covers['assets'] if asset['size'] <= 100 * 1024 * 1024]
    asset_file=APP/'frontend/offline/assets.ndjson'
    asset_temporary=asset_file.with_suffix('.ndjson.new')
    with asset_temporary.open('w') as stream:
        for asset in assets: stream.write(json.dumps(asset,separators=(',',':'))+'\n')
    asset_temporary.chmod(0o600)
    seed['assetManifest']=[{k:v for k,v in asset.items() if k!='data'} for asset in assets]
    print('Embedded assets:',len(assets),'bytes:',sum(x['size'] for x in assets))
    if seed.get('snapshot',{}).get('mode')!='full-real': raise SystemExit('Not a full real snapshot')
    target=APP/'frontend/offline/seed.json'
    temporary=target.with_suffix('.json.new')
    temporary.write_text(json.dumps(seed,ensure_ascii=False,separators=(',',':'))+'\n')
    temporary.chmod(0o600);asset_temporary.replace(asset_file);temporary.replace(target)
    print('Full read-only snapshot counts:',json.dumps(seed['snapshot']['counts']))
env=dict(os.environ)
if a.output_dir: env['OFFLINE_OUTPUT_DIR']=str(Path(a.output_dir).resolve())
subprocess.run(['node',str(APP/'frontend/offline/build.mjs')],cwd=APP.parents[1],env=env,check=True)
