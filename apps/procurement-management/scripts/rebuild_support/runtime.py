"""Local container execution, private backups, and atomic host-side checkpoints."""

from contextlib import contextmanager
import fcntl
import hashlib
import io
import tarfile
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[4]
APPS = ("procurement-management", "warehouse-management")
WORKERS = (
    "mj_procurement_management_material_worker",
    "mj_procurement_management_warehouse_worker",
    "mj_warehouse_management_procurement_worker",
)
FLAGS = (
    "RUN_MIGRATIONS",
    "RUN_SYNCDB",
    "COLLECT_STATIC",
    "WAIT_FOR_DB",
    "RUN_SYNC_INTERNAL_SERVICES",
    "RUN_SYNC_APP_REGISTRY",
    "PRUNE_AUTH_HISTORY",
)


def run(args, *, data=None, binary=False):
    result = subprocess.run(
        args, cwd=ROOT, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace")[-7000:] or "命令失败")
    return result.stdout if binary else result.stdout.decode()


def container(app):
    return "mj_" + app.replace("-", "_") + "_backend"


def manage(app, args, payload=None, *, parsed=True):
    command = ["docker", "exec", "-i"]
    for flag in FLAGS:
        command += ["-e", flag + "=0"]
    command += [container(app), "/entrypoint.sh", "python", "manage.py", *args]
    output = run(
        command,
        data=(
            json.dumps(payload, ensure_ascii=False).encode()
            if payload is not None
            else None
        ),
    )
    return json.loads(output) if parsed else {"output": output[-3000:]}


def local():
    context = json.loads(run(["docker", "context", "inspect"]))[0]
    endpoint = os.getenv("DOCKER_HOST") or context["Endpoints"]["docker"]["Host"]
    if not endpoint.startswith(
        ("unix://", "npipe://", "tcp://127.0.0.1:", "tcp://localhost:")
    ):
        raise RuntimeError("拒绝远程 Docker 环境")
    for app in APPS:
        config = json.loads(run(["docker", "inspect", container(app)]))[0]
        env = dict(x.split("=", 1) for x in config["Config"]["Env"])
        if env.get("DJANGO_DEBUG", "").lower() not in ("1", "true", "yes"):
            raise RuntimeError("需要显式 DEBUG 容器：" + app)


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n")
    temp.chmod(0o600)
    temp.replace(path)


def backup(directory):
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    result = {}
    for app in APPS:
        postgres = "mj_" + app.replace("-", "_") + "_postgres"
        dump = run(
            [
                "docker",
                "exec",
                postgres,
                "sh",
                "-c",
                'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc',
            ],
            binary=True,
        )
        path = directory / (app + ".dump")
        path.write_bytes(dump)
        path.chmod(0o600)
        run(["docker", "exec", "-i", postgres, "pg_restore", "--list"], data=dump)
        run(
            ["docker", "exec", "-i", postgres, "pg_restore", "--file=/dev/null"],
            data=dump,
        )
        media = run(
            [
                "docker",
                "exec",
                container(app),
                "sh",
                "-c",
                "if [ -d /app/media ]; then tar -C /app/media -cf - .; else tar -cf - --files-from /dev/null; fi",
            ],
            binary=True,
        )
        attachment = directory / (app + "-media.tar")
        attachment.write_bytes(media)
        attachment.chmod(0o600)
        with tarfile.open(fileobj=io.BytesIO(media)) as archive:
            for member in archive.getmembers():
                if member.isfile():
                    handle = archive.extractfile(member)
                    while handle.read(1024 * 1024):
                        pass
        result[app] = {
            "database": str(path),
            "sha256": hashlib.sha256(dump).hexdigest(),
            "media": str(attachment),
            "mediaSha256": hashlib.sha256(media).hexdigest(),
            "verified": True,
        }
    return result


def running_workers():
    return {
        name: json.loads(run(["docker", "inspect", name]))[0]["State"]["Running"]
        for name in WORKERS
    }


def pause():
    states = running_workers()
    for name, active in states.items():
        if active:
            run(["docker", "stop", name])
    return states


def restore(states):
    for name, active in states.items():
        if active:
            run(["docker", "start", name])


@contextmanager
def operation_lock():
    path = ROOT / ".local/procurement-warehouse-rebuild/operation.lock"
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.open("a") as handle:
        path.chmod(0o600)
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("已有采购仓储重建操作正在进行，请等待其结束") from None
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
