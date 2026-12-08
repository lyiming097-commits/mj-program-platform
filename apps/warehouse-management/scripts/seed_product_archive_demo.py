"""One-off local API export + explicit warehouse seed; credentials stay in memory."""
import argparse
from collections import Counter, defaultdict, deque
import http.cookiejar
import json
import subprocess
import urllib.error
import urllib.parse
import urllib.request


def local_base(value):
    url = urllib.parse.urlsplit(value)
    if url.scheme != 'http' or url.hostname not in ('127.0.0.1', 'localhost') or url.username or url.password or url.path not in ('', '/') or url.query or url.fragment:
        raise argparse.ArgumentTypeError('只允许本机 HTTP Gateway 地址，不接受远程或生产环境')
    return value.rstrip('/')


def read_products(base):
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    login = urllib.request.Request(base + '/api/auth/dev/login', data=b'{}',
        headers={'Origin': base, 'Content-Type': 'application/json'})
    with opener.open(login, timeout=15) as response:
        if not json.load(response).get('ok'):
            raise ValueError('本地开发登录失败')
    products = []
    for page in range(1, 101):
        with opener.open(base + f'/api/product-archive/products/?page={page}&pageSize=100', timeout=30) as response:
            payload = json.load(response)
        if payload.get('ok') is not True or not isinstance(payload.get('items'), list):
            raise ValueError('产品档案 API 返回无效数据')
        products.extend(payload['items'])
        if len(products) >= payload.get('total', len(products)):
            return products
        if not payload['items']:
            raise ValueError('产品分页提前结束，请重新读取；未写入仓储')
    raise ValueError('产品目录超过本地展示导出上限，未写入仓储')


def select_products(rows, count):
    codes = Counter(str(row.get('kingdeeCode') or '').strip() for row in rows)
    groups = defaultdict(deque)
    for row in rows:
        code = str(row.get('kingdeeCode') or '').strip()
        if codes[code] != 1 or row.get('deleted') or row.get('lifecycle') == '淘汰产品' or any(not row.get(key) for key in ('id', 'kingdeeCode', 'name', 'unit')):
            continue
        groups[(row.get('productDomain'), row.get('category'))].append({
            key: row.get(key, '') for key in ('id', 'kingdeeCode', 'name', 'model', 'unit', 'category', 'revision')
        })
    chosen = []
    while len(chosen) < count:
        active = [group for group in groups.values() if group]
        if not active:
            raise ValueError(f'有效、编码唯一且含单位的产品不足 {count} 个')
        for group in active:
            chosen.append(group.popleft())
            if len(chosen) == count:
                break
    return chosen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', type=local_base, default='http://127.0.0.1:18081')
    parser.add_argument('--companies', nargs='+', required=True)
    parser.add_argument('--count', type=int, choices=range(6, 31), default=12)
    parser.add_argument('--apply', action='store_true')
    options = parser.parse_args()
    try:
        products = select_products(read_products(options.base_url), options.count)
        command = ['docker', 'exec', '-i', '-e', 'RUN_MIGRATIONS=0', '-e', 'COLLECT_STATIC=0',
            'mj_warehouse_management_backend', '/entrypoint.sh', 'python', 'manage.py',
            'seed_warehouse_product_demo', '--catalog', '-', '--companies', *options.companies]
        if options.apply:
            command.append('--apply')
        subprocess.run(command, input=json.dumps(products, ensure_ascii=False), text=True, check=True)
    except (OSError, ValueError, urllib.error.URLError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'未完成模拟展示数据初始化：{type(exc).__name__}；请检查本地登录、产品接口及上方业务错误。\n')


if __name__ == '__main__':
    main()
