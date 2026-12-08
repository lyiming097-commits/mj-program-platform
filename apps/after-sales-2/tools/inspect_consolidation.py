#!/usr/bin/env python3
"""Generate a private conflict report, seed inventory and ID map without database writes."""
import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from after_sales_2_api.consolidation import Conflict, digest, plan, seed_closure


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',required=True);parser.add_argument('--target',required=True)
    parser.add_argument('--output',required=True);parser.add_argument('--seed-baseline')
    args=parser.parse_args();out=Path(args.output);out.mkdir(parents=True,exist_ok=True,mode=0o700);out.chmod(0o700)
    source=json.loads(Path(args.source).read_text());target=json.loads(Path(args.target).read_text())
    seed=seed_closure(target)
    inventory={n:[r for r in target['tables'][n]['rows'] if r['id'] in ids] for n,ids in seed.items() if ids}
    (out/'seed-inventory.json').write_text(json.dumps(inventory,ensure_ascii=False,indent=2))
    baseline=json.loads(Path(args.seed_baseline).read_text()) if args.seed_baseline else {n:{str(r['id']):digest(r) for r in rows} for n,rows in inventory.items()}
    if not args.seed_baseline:(out/'proposed-seed-baseline.json').write_text(json.dumps(baseline,indent=2))
    try:
        _,_,mappings,report=plan(source,target,baseline)
        report['status']='passed';report['database_verified']=False
        (out/'mapping.json').write_text(json.dumps([{k:v for k,v in r.items() if k!='source_row'} for r in mappings]))
    except Conflict as exc:
        report={'status':'blocked','error':str(exc),'database_verified':False}
    (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(report['status'])
    if report['status']!='passed':raise SystemExit(1)

if __name__=='__main__':main()
