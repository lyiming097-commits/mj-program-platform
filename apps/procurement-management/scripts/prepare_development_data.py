#!/usr/bin/env python3
"""Coordinate local App-owned data commands; never connect across databases."""
import argparse
import datetime
import json
import hashlib
import os
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = ROOT / "apps/procurement-management/backend/procurement_management_api/development_data/data/v1.json"
APPS = ("auth", "product-archive", "procurement-management", "warehouse-management")
NO_STARTUP = ("RUN_MIGRATIONS", "RUN_SYNCDB", "COLLECT_STATIC", "WAIT_FOR_DB", "RUN_SYNC_INTERNAL_SERVICES",
              "RUN_SYNC_APP_REGISTRY", "PRUNE_AUTH_HISTORY")


def container(app):
    return "mj_" + app.replace("-", "_") + "_backend"


def require_local_development():
    context = json.loads(run(["docker", "context", "inspect"]))[0]
    endpoint = os.getenv("DOCKER_HOST") or context["Endpoints"]["docker"]["Host"]
    if not endpoint.startswith(("unix://", "npipe://", "tcp://127.0.0.1:", "tcp://localhost:")):
        raise RuntimeError("拒绝对远程 Docker 上下文执行开发数据写入")
    for app in APPS:
        config = json.loads(run(["docker", "inspect", container(app)]))[0]
        environment = dict(value.split("=", 1) for value in config["Config"]["Env"])
        if environment.get("DJANGO_DEBUG", "0").lower() not in ("1", "true", "yes"):
            raise RuntimeError(f"{app} 并非显式 DEBUG 开发容器，拒绝执行")


def run(command, *, payload=None, output=None):
    result = subprocess.run(command, cwd=ROOT, input=payload, stdout=output or subprocess.PIPE,
                            stderr=subprocess.PIPE, check=False)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace")[-5000:] or "命令执行失败")
    return result.stdout.decode() if result.stdout is not None else ""


def manage(app, args, data=None):
    command = ["docker", "exec", "-i"]
    for flag in NO_STARTUP:
        command += ["-e", flag + "=0"]
    if app == "auth":
        command += ["-e", "AUTH_DEVELOPMENT_IDENTITIES_ENABLED=1"]
    command += [container(app), "/entrypoint.sh", "python", "manage.py", *args]
    return run(command, payload=json.dumps(data, ensure_ascii=False).encode() if data is not None else None)


def backup(target):
    target.mkdir(parents=True, exist_ok=True)
    target.chmod(0o700)
    for app in APPS:
        path = target / (app + ".dump")
        with path.open("xb") as output:
            run(["docker", "exec", "mj_" + app.replace("-", "_") + "_postgres", "sh", "-c",
                 'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc'], output=output)
        path.chmod(0o600)


def compose_command():
    config = json.loads(run(["docker", "inspect", container("auth")]))[0]
    labels = config["Config"]["Labels"]
    command = ["docker", "compose", "--project-name", labels["com.docker.compose.project"]]
    env = ROOT / "local.env.docker"
    if env.exists():
        command += ["--env-file", str(env)]
    paths = labels["com.docker.compose.project.config_files"].split(",")
    auth_override = str(ROOT / "apps/auth/compose.dev.yaml")
    if auth_override not in paths:
        paths.append(auth_override)
    for path in paths:
        command += ["-f", path]
    return command


def start_runtime(*, workers=False):
    services = (["procurement-management-material-worker", "warehouse-management-procurement-worker",
                 "procurement-management-warehouse-worker"] if workers else ["auth-backend",
                 "procurement-management-backend", "warehouse-management-backend"])
    run([*compose_command(), "up", "-d", "--no-deps", *(["--force-recreate"] if workers else []), *services])
    if not workers:
        for _ in range(60):
            states = [json.loads(run(["docker", "inspect", container(app)]))[0]["State"]
                      for app in ("auth", "procurement-management", "warehouse-management")]
            if all(state.get("Health", {}).get("Status") == "healthy" for state in states):
                return
            if any(not state["Running"] for state in states):
                raise RuntimeError("开发后端容器启动失败，请查看本地容器日志")
            time.sleep(1)
        raise RuntimeError("等待开发后端健康检查超时")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true", help="默认：仅预览各 App 的缺失数据")
    modes.add_argument("--apply", action="store_true", help="备份开发库并执行可重跑的定向补齐")
    modes.add_argument("--verify", action="store_true", help="仅验收现有开发数据")
    options = parser.parse_args()
    data = json.loads(MANIFEST.read_text())
    source = MANIFEST.parents[2] / "prototype_seed/data/v2_3.json"
    if hashlib.sha256(source.read_bytes()).hexdigest() != data["sourceSha256"]:
        raise RuntimeError("原型来源已变化，请先核对并重新生成版本化联调清单")
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    directory = ROOT / ".local/procurement-development-data" / stamp
    directory.mkdir(parents=True)
    directory.chmod(0o700)
    report = {"dataset": data["dataset"], "mode": "apply" if options.apply else "verify" if options.verify else "check", "stages": {}}

    def save():
        path = directory / "report.json"
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        path.chmod(0o600)

    def stage(name, app, args):
        print(name, flush=True)
        raw = manage(app, args, data)
        result = json.loads(raw)
        report["stages"][name] = result
        save()
        return result

    try:
        if options.verify:
            data["warehouse"] = stage("warehouse-preview", "warehouse-management", ["prepare_procurement_dev_data"])
            stage("verify", "procurement-management", ["prepare_procurement_dev_data", "--stage", "verify"])
            stage("cases-verify", "procurement-management", ["prepare_procurement_dev_data", "--stage", "cases-verify"])
            data["caseResults"] = stage("case-records", "procurement-management", ["prepare_procurement_dev_data", "--stage", "cases"])
            stage("warehouse-receipts", "warehouse-management", ["prepare_procurement_dev_data", "--stage", "receipts"])
            report["completed"] = True
        else:
            if options.apply:
                require_local_development()
                report["backup"] = str(directory / "backup")
                backup(directory / "backup")
                save()
                start_runtime()
            suffix = ["--apply"] if options.apply else []
            for app in APPS:
                report["stages"][app + "-preview"] = json.loads(manage(app, ["prepare_procurement_dev_data"], data))
                save()
            if options.apply:
                data["auth"] = stage("auth", "auth", ["prepare_procurement_dev_data", *suffix])
                stage("product-archive", "product-archive", ["prepare_procurement_dev_data", *suffix])
                stage("procurement-repair", "procurement-management", ["prepare_procurement_dev_data", *suffix])
                print("material-sync", flush=True)
                report["stages"]["material-sync"] = manage("procurement-management", ["sync_product_archive_materials", "--full"])
                data["procurement"] = stage("procurement-catalog", "procurement-management", ["prepare_procurement_dev_data", *suffix])
                data["warehouse"] = stage("warehouse", "warehouse-management", ["prepare_procurement_dev_data", *suffix])
                stage("warehouse-bindings", "procurement-management", ["prepare_procurement_dev_data", "--stage", "warehouse-bindings", *suffix])
                print("warehouse-sync", flush=True)
                report["stages"]["warehouse-sync"] = manage("procurement-management", ["sync_warehouse"])
                data["caseResults"] = stage("cases", "procurement-management", ["prepare_procurement_dev_data", "--stage", "cases", *suffix])
                print("source-sync", flush=True)
                report["stages"]["source-sync"] = manage("warehouse-management", ["sync_procurement"])
                stage("case-source", "warehouse-management", ["prepare_procurement_dev_data", "--stage", "source", *suffix])
                stage("warehouse-receipts", "warehouse-management", ["prepare_procurement_dev_data", "--stage", "receipts", *suffix])
                print("receipt-feedback", flush=True)
                report["stages"]["receipt-feedback"] = manage("warehouse-management", ["sync_procurement"])
                report["stages"]["receipt-pull"] = manage("procurement-management", ["sync_warehouse"])
                stage("cases-verify", "procurement-management", ["prepare_procurement_dev_data", "--stage", "cases-verify"])
                stage("verify", "procurement-management", ["prepare_procurement_dev_data", "--stage", "verify"])
                start_runtime(workers=True)
            report["completed"] = True
        save()
    except Exception as error:
        report["error"] = str(error)
        save()
        print("阶段失败，之前阶段保留，可核对后重跑：", error, flush=True)
        return 1
    finally:
        print("报告：", directory / "report.json", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
