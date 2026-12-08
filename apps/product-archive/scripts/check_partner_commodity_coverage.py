#!/usr/bin/env python3
"""Read-only acceptance check for an explicit set of partner storefront products."""
import argparse
import json
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--product-ids', nargs='+', type=int, required=True)
    args = parser.parse_args()
    if any(pk <= 0 for pk in args.product_ids) or len(set(args.product_ids)) != len(args.product_ids):
        parser.error('产品ID须为不重复的正整数')
    root = Path(__file__).resolve().parents[3]
    source = root / 'apps/product-archive/backend/product_archive/management/commands/configure_partner_commodities.py'
    payload = json.dumps({'source': source.read_text(), 'ids': args.product_ids})
    code = '''import os,sys,json
os.environ.setdefault('DJANGO_SETTINGS_MODULE','mj_backend.settings')
import django
django.setup()
from django.db import connection,transaction
from django.core.management import call_command
from django.core.management.base import CommandError
from product_archive.management.commands import configure_partner_commodities as command
payload=json.load(sys.stdin)
exec(compile(payload['source'],'<reviewed-commodity-coverage-command>','exec'),command.__dict__)
try:
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute('SET TRANSACTION READ ONLY')
        call_command('configure_partner_commodities', product_ids=payload['ids'], check=True)
except CommandError as error:
    print(str(error),file=sys.stderr)
    raise SystemExit(1)
'''
    # Credentials remain in the application; no env file or secret is exported.
    # The command overlay lives only in this short, read-only Python process.
    result = subprocess.run(['docker', 'exec', '-i', 'mj_product_archive_backend',
                             'python', '-c', code], input=payload, text=True)
    return result.returncode


if __name__ == '__main__':
    sys.exit(main())
