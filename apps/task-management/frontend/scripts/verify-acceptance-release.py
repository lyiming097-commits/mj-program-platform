"""Verify acceptance assets with mocked APIs, keeping source fixtures separate.

Run from any directory; all test files and shared modules come from the explicit
frozen source root. This runner does not deploy or call a real business API.
"""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlparse


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True,
        help="Frozen repository root containing apps/task-management/frontend")
    parser.add_argument("--evidence-dir", type=Path, required=True,
        help="Release evidence root; this runner creates a candidate/production child")
    parser.add_argument("--phase", choices=("candidate", "production"), required=True)
    parser.add_argument("--base", required=True, help="Compiled assets URL ending /task-management/")
    parser.add_argument("--source-fixtures", action="store_true",
        help="Also run 14 source-fixture checks, separately counted (candidate only)")
    args = parser.parse_args()
    url = urlparse(args.base)
    if (url.path.rstrip("/") != "/task-management" or url.username or url.password
            or url.query or url.fragment or url.scheme not in ("http", "https")):
        parser.error("--base must be a plain /task-management/ URL without credentials or query")
    if args.phase == "candidate" and url.hostname not in ("127.0.0.1", "localhost"):
        parser.error("candidate assets must be served on loopback")
    if args.phase == "production" and (url.scheme != "https" or url.hostname != "oa.hzmaijie.com"):
        parser.error("production assets must use https://oa.hzmaijie.com")
    if args.source_fixtures and args.phase != "candidate":
        parser.error("source fixtures are candidate checks and cannot verify published assets")
    args.source_root = args.source_root.resolve()
    args.evidence_dir = args.evidence_dir.resolve()
    args.frontend = args.source_root / "apps/task-management/frontend"
    if not (args.frontend / "package.json").is_file():
        parser.error("--source-root does not contain the task-management frontend")
    return args


def tap_count(log, field):
    values = re.findall(r"^# " + re.escape(field) + r" (\d+)$", log, re.M)
    return int(values[-1]) if values else -1


def main():
    args = arguments()
    destination = args.evidence_dir / args.phase
    if (destination / "results.json").exists():
        raise SystemExit("Results already exist; use a new evidence directory to preserve prior evidence")
    temporary = destination / "temporary"
    temporary.mkdir(parents=True, exist_ok=True)
    environment = {**os.environ, "TASK_BROWSER_BASE": args.base, "TMPDIR": str(temporary)}
    groups = []

    def test_file(name):
        filename = args.frontend / "tests" / (name + ".browser.test.mjs")
        if not filename.is_file():
            raise RuntimeError(f"Frozen test is missing: {filename}")
        return str(filename)

    def report():
        return {"ok": bool(groups) and all(group["ok"] for group in groups),
            "phase": args.phase, "base": args.base, "sourceRoot": str(args.source_root),
            "businessApisMocked": True, "groups": groups,
            "staticPassed": sum(max(0, group["passed"]) for group in groups if group["compiledAssets"]),
            "sourceFixturePassed": sum(max(0, group["passed"]) for group in groups if not group["compiledAssets"]),
            "artifactRoot": str(temporary),
            "limitations": ["No real user session or business API write is exercised.",
                "Source fixtures are not compiled-asset acceptance."]}

    def run_group(name, tests, expected, skipped, *, compiled_assets, pattern=None):
        # Source fixtures spin up Vite; serialize those suites to avoid cold
        # optimizer startup races. Compiled-asset suites need no dev server.
        command = ["node", "--test", f"--test-concurrency={2 if compiled_assets else 1}"]
        if pattern:
            command.append("--test-name-pattern=" + pattern)
        command.extend(test_file(name) for name in tests)
        log_path = destination / (name + ".tap")
        timed_out = False
        with log_path.open("w") as output:
            try:
                result = subprocess.run(command, cwd=args.frontend, env=environment,
                    stdout=output, stderr=subprocess.STDOUT, timeout=600)
                returncode = result.returncode
            except subprocess.TimeoutExpired:
                returncode, timed_out = -1, True
        log = log_path.read_text()
        group = {"name": name, "compiledAssets": compiled_assets, "expectedPassed": expected,
            "passed": tap_count(log, "pass"), "failed": tap_count(log, "fail"),
            "skipped": tap_count(log, "skipped"), "cancelled": tap_count(log, "cancelled"),
            "returnCode": returncode, "timedOut": timed_out, "log": str(log_path)}
        group["ok"] = (returncode == 0 and group["passed"] == expected
            and group["failed"] == 0 and group["skipped"] == skipped and group["cancelled"] == 0)
        groups.append(group)
        print(json.dumps(group), flush=True)

    run_group("published-pool-and-workspace",
        ["task-acceptance-pool-sync", "task-acceptance-workspace"], 12, 0, compiled_assets=True)
    run_group("published-shared-detail", ["task-deadline-workflow"], 1, 7,
        compiled_assets=True, pattern="^shared workbench details")
    if args.source_fixtures:
        run_group("source-dialog-and-card", ["task-acceptance-dialog", "task-card-acceptance"],
            7, 0, compiled_assets=False)
        run_group("source-workflow", ["task-deadline-workflow"], 7, 1,
            compiled_assets=False,
            pattern="^(unchanged task refreshes|acceptance and deadline requests|deadline action responses"
                "|conflicted workflow drafts|late review reads|reviewing acceptance|task changes during)")
    result = report()
    (destination / "results.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result), flush=True)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
