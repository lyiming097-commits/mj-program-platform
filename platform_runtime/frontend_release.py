"""Build frontends with explicit Compose configuration; verify the emitted Auth app."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from .process_environment import deployment_subprocess_environment


class FrontendReleaseError(RuntimeError):
    pass


def public_build_args(model: dict, app: str) -> dict[str, str]:
    service = model.get('services', {}).get(f'{app}-frontend')
    if not service or not isinstance(service.get('build'), dict):
        raise FrontendReleaseError(f'{app}-frontend has no declared frontend build')
    args = service['build'].get('args') or {}
    return {key: str(value or '') for key, value in args.items() if key.startswith('VITE_')}


def validate_config(model: dict, app: str) -> dict[str, str]:
    args = public_build_args(model, app)
    for key, value in args.items():
        if re.search(r'SECRET|PASSWORD|TOKEN|PRIVATE_KEY|CREDENTIAL', key):
            raise FrontendReleaseError(f'{key}: sensitive configuration must not enter frontend builds')
        if re.search(r'\$\{[^}]+\}|^\$[^$]+\$$', value):
            raise FrontendReleaseError(f'{key}: unresolved configuration placeholder')
    required = {'VITE_DING_CLIENT_ID', 'VITE_DING_CORP_ID'} if app == 'auth' else set(args) & {'VITE_DING_CORP_ID'}
    for key in sorted(required):
        if not args.get(key, '').strip():
            raise FrontendReleaseError(f'{key}: required production frontend configuration is missing')
    if app == 'auth':
        if args.get('VITE_AUTH_DEV_LOGIN', '').strip().lower() not in {'0', 'false', 'no', 'n', 'off'}:
            raise FrontendReleaseError('VITE_AUTH_DEV_LOGIN: production requires an explicit disabled value')
        backend = model.get('services', {}).get('auth-backend', {}).get('environment', {})
        for front, back in [('VITE_DING_CORP_ID', 'DINGTALK_CORP_ID'), ('VITE_DING_CLIENT_ID', 'DINGTALK_CLIENT_ID')]:
            if args[front].strip() != str(backend.get(back) or '').strip():
                raise FrontendReleaseError(f'{front} and {back}: frontend/backend configuration mismatch')
    return args


def compose_model(root: Path, env_file: Path, compose_file: Path, environment: dict) -> dict:
    command = ['docker', 'compose', '-f', str(root / 'compose.yaml'), '-f', str(compose_file),
               '--env-file', str(env_file), 'config', '--format', 'json']
    result = subprocess.run(command, cwd=root, env=environment, capture_output=True, text=True)
    if result.returncode:
        # Compose diagnostics may contain interpolated configuration; do not echo them.
        raise FrontendReleaseError('Cannot resolve Compose configuration; check the explicit environment file and Compose files')
    try:
        return json.loads(result.stdout)
    except (ValueError, TypeError):
        raise FrontendReleaseError('Compose did not return a valid configuration model') from None


def reject_shell_overrides(expected: dict, effective: dict, app: str) -> None:
    expected_args, effective_args = public_build_args(expected, app), public_build_args(effective, app)
    changed = sorted(key for key in expected_args.keys() | effective_args.keys() if expected_args.get(key) != effective_args.get(key))
    # The default image tag must also resolve from the chosen environment file.
    for service in [f'{app}-frontend', f'{app}-backend']:
        a, b = expected['services'].get(service, {}), effective['services'].get(service, {})
        if a.get('image') != b.get('image'):
            changed.append(f'{service}.image')
        if app == 'auth' and service == 'auth-backend':
            for key in ['DINGTALK_CORP_ID', 'DINGTALK_CLIENT_ID']:
                if a.get('environment', {}).get(key) != b.get('environment', {}).get(key):
                    changed.append(key)
    if changed:
        raise FrontendReleaseError('Shell overrides the selected environment file: ' + ', '.join(changed))


def build_environment(public: dict, inherited: dict | None = None) -> dict:
    env = deployment_subprocess_environment(inherited)
    # Docker client settings are unnecessary for npm; VITE values come only from the manifest.
    env = {key: value for key, value in env.items() if not key.upper().startswith('DOCKER_')}
    env.update(public)
    env['NODE_ENV'] = 'production'
    return env


def check_source_environment(frontend: Path) -> None:
    active = [name for name in ['.env', '.env.local', '.env.production', '.env.production.local'] if (frontend / name).exists()]
    if active:
        raise FrontendReleaseError('Production source contains implicit Vite environment files: ' + ', '.join(active))


def verify_auth_dist(root: Path, dist: Path, public: dict) -> None:
    if not (dist / 'index.html').is_file():
        raise FrontendReleaseError('Candidate frontend has no index.html')
    env = build_environment(public)
    env.update({'AUTH_LOGIN_ENTRY_STATIC_DIR': str(dist),
                'AUTH_LOGIN_EXPECTED_CORP_ID': public['VITE_DING_CORP_ID'],
                'AUTH_LOGIN_EXPECTED_CLIENT_ID': public['VITE_DING_CLIENT_ID']})
    result = subprocess.run(['node', '--test', str(root / 'apps/auth/frontend/tests/login-entry.browser.test.mjs')],
                            cwd=root, env=env)
    if result.returncode:
        raise FrontendReleaseError('Candidate Auth login failed; do not publish this frontend')


def verify_image(root: Path, model: dict, public: dict) -> None:
    image = model['services']['auth-frontend'].get('image')
    if not image:
        raise FrontendReleaseError('Auth frontend image is not configured')
    env = deployment_subprocess_environment()
    # Never start the candidate or attach it to production networks.
    result = subprocess.run(['docker', 'create', '--network', 'none', image], env=env, capture_output=True, text=True)
    if result.returncode:
        raise FrontendReleaseError('Cannot inspect candidate Auth frontend image')
    container = result.stdout.strip()
    try:
        artifacts = root / '.codex-artifacts'
        artifacts.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='auth-release-check-', dir=artifacts) as temporary:
            dist = Path(temporary)
            copied = subprocess.run(['docker', 'cp', f'{container}:/usr/share/nginx/html/.', str(dist)], env=env, capture_output=True)
            if copied.returncode:
                raise FrontendReleaseError('Cannot extract candidate Auth frontend assets')
            verify_auth_dist(root, dist, public)
    finally:
        subprocess.run(['docker', 'rm', container], env=env, stdout=subprocess.DEVNULL, check=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check', 'build', 'verify-image', 'verify-dist'])
    parser.add_argument('--app', required=True)
    parser.add_argument('--env-file', type=Path, required=True)
    parser.add_argument('--compose-file', type=Path)
    parser.add_argument('--source-root', type=Path)
    parser.add_argument('--dist', type=Path)
    parser.add_argument('--out-dir', type=Path)
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    try:
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,63}', args.app):
            raise FrontendReleaseError('Invalid app ID')
        env_file = args.env_file.resolve()
        compose_file = (args.compose_file or root / '.runtime/compose.apps.yaml').resolve()
        if not env_file.is_file() or not compose_file.is_file():
            raise FrontendReleaseError('The explicit environment file and generated Compose file must exist')
        model = compose_model(root, env_file, compose_file, deployment_subprocess_environment())
        public = validate_config(model, args.app)
        if args.action == 'check':
            effective = compose_model(root, env_file, compose_file, dict(os.environ))
            reject_shell_overrides(model, effective, args.app)
        elif args.action == 'build':
            source_root = (args.source_root or root).resolve()
            frontend = source_root / 'apps' / args.app / 'frontend'
            if not (frontend / 'package.json').is_file():
                raise FrontendReleaseError('Frontend source directory is missing')
            check_source_environment(frontend)
            npm = shutil.which('npm.cmd' if os.name == 'nt' else 'npm')
            if not npm:
                raise FrontendReleaseError('npm is required for a frontend build')
            command = [npm, 'run', 'build']
            if args.out_dir:
                command += ['--', '--outDir', str(args.out_dir.resolve())]
            subprocess.run(command, cwd=frontend, env=build_environment(public), check=True)
            if args.app == 'auth':
                verify_auth_dist(root, (args.out_dir or frontend / 'dist').resolve(), public)
        elif args.app != 'auth':
            raise FrontendReleaseError('Candidate browser verification is currently defined for Auth only')
        elif args.action == 'verify-image':
            verify_image(root, model, public)
        else:
            if not args.dist:
                raise FrontendReleaseError('--dist is required for verify-dist')
            verify_auth_dist(root, args.dist.resolve(), public)
        print(json.dumps({'ok': True, 'app': args.app, 'action': args.action,
                          'envFile': str(env_file), 'publicConfigKeys': sorted(public)}, ensure_ascii=False))
        return 0
    except (FrontendReleaseError, OSError, subprocess.CalledProcessError) as error:
        print(f'Frontend release blocked: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
