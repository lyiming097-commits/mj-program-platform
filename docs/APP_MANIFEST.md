# App Manifest

`apps/<app-id>/app.manifest.yaml` is the only tracked platform registration file required by an application. The file uses the JSON subset of YAML so the platform can validate it with the Python standard library and Docker does not need an extra YAML package.

For a complete developer-to-operator handoff, follow [App Collaboration](./APP_COLLABORATION.md). A manifest validates platform ownership and wiring; it is not a trust certificate for third-party source code.

## Ownership

The manifest declares:

- App identity: `id`, `name`, `description`, `icon`, `status`, `order`.
- Portal entry metadata: `portal.visible` and `portal.path`.
- Auth caller identity: `auth.internalService`.
- Gateway routes: `routes` and `gatewayNetworks`.
- Runtime secrets: file names, generation size and consumer environment names.
- Containers: `compose.services`, app networks and app volumes.

The generated files are written under `.runtime/` and must not be edited:

- `.runtime/compose.apps.yaml`
- `.runtime/nginx.conf`
- `.runtime/apps-registry.json`

Auth and Portal receive only the single generated `apps-registry.json` file, not the private
`.runtime/` directory that also holds import receipts, source backups and temporary database
restore snapshots. Because the file is atomically replaced, `appctl.py prepare` alone does not
hot-reload an already running single-file bind mount; use the deployment/start scripts, which
recreate Auth and Portal, when the generated registry must become active.

## Required Rules

1. The manifest `id` must equal its directory name.
2. Every Compose service name and gateway route must be globally unique.
3. Real secret values are forbidden in manifests. Only file names and mount declarations are allowed.
4. Every non-exact route except `/` ends with `/`; reserved and overlapping route prefixes are rejected.
5. Gateway routes are public. The target app must authenticate the request and enforce its own access rules.
6. `permissions`, route `access` and `redirectOnDenied` are removed fields and fail validation instead of being silently ignored.
7. Business applications that call Auth must declare one unique `auth.internalService.name`.
8. Platform administrator capability is consumed from Auth as `canUseSystemAdmin`; an app must not maintain another system whitelist.
9. Databases and media volumes belong to the app that declares them.
10. New App networks use unique `/24` subnets from the reserved `198.19.0.0/16` pool. Public, company, VPN and automatically selected Docker subnets are rejected.

## Status Semantics

`status` accepts `active`, `planned` and `disabled`, but is metadata only. It may change the label shown by Portal; it does not stop containers, remove gateway routes or disable internal Auth credentials. Runtime access decisions belong to the target app.

`portal.visible` only controls whether the App has a Portal entry. Portal returns every visible entry to every authenticated user without a user-level allow/deny layer.

## Gateway Route Options

Routes may set `clientMaxBodySize` to add a location-specific Nginx request-body
limit without changing the gateway default. They may also set the boolean
`proxyRequestBuffering` to `false` when the upstream must consume a request as it
arrives, for example to apply application-level streaming upload control. Request
buffering defaults to `true`; omit the field for the standard behavior.

## Secret Lifecycle

Each app receives a private directory:

```text
secrets/apps/<app-id>/
```

Initialize missing files:

```bash
python3 scripts/appctl.py secrets ensure
```

Auth internal service secrets are mounted into the caller and Auth through Docker Secret. Auth startup reads the generated registry and stores only a random salt plus a 64-character digest in `internal_service_credentials`. Removing an app from the registry disables its credential on the next Auth synchronization.

## Add An App

The recommended guided command is:

```bash
python3 scripts/new_app.py erp
```

It asks for optional display metadata and whether to deploy. Pressing Enter accepts the safe default and only creates the App; deployment requires an explicit confirmation or `--deploy`. A later deployment prompt uses `local.env.docker` by default. Production creation must explicitly select `server.env.docker`. For server automation, use:

```bash
python3 scripts/new_app.py erp \
  --name "ERP" \
  --description "Enterprise resource planning" \
  --env-file server.env.docker \
  --deploy \
  --yes
```

The command creates only `apps/erp/`, initializes only ERP-owned secrets, validates the complete runtime model, and delegates deployment to the existing rollback-aware deployment script. It never overwrites an existing App directory. If validation or deployment fails after creation, it keeps the App and prints exact validation and deployment recovery commands.

The scaffold allocates two adjacent `/24` networks per App: one edge network for Gateway/frontend/backend traffic and one internal database network. Allocation starts at `198.19.10.0/24`, skips subnets already declared by another App, reserves `198.19.255.0/24` for shared platform infrastructure, and fails before writing files if the pool is exhausted. Five existing Apps temporarily retain their already-running legacy networks; every newly scaffolded App must declare explicit IPAM.

Start page work in `apps/erp/frontend/src/App.vue` and `apps/erp/frontend/src/styles.css`. Routine App changes stay inside `apps/erp/`.

The lower-level scaffold command remains available for platform maintainers:

```bash
python3 scripts/appctl.py scaffold \
  --app erp \
  --name "ERP" \
  --description "Enterprise resource planning" \
  --icon BriefcaseBusiness \
  --order 100
```

The scaffold command refuses to overwrite an existing directory. It stages the complete Django/Vue App, validates its manifest against every registered App, then atomically creates `apps/erp/`.

Implement business models, APIs, permissions and pages only inside `apps/<app-id>/`.

For collaborative work, the platform owner reserves the App ID and assigns an exact Git commit or tag. The developer creates the scaffold on a task branch; an unfinished empty scaffold is not merged into the production `main` baseline. Developers use `local.env.docker` and change only the assigned App directory. They must not receive production environment files, secrets, volumes or database dumps.

To perform the lower-level validation and deployment steps manually:

```bash
python3 scripts/appctl.py secrets ensure
python3 scripts/appctl.py check
```

Linux:

```bash
scripts/app-deploy.sh <app-id> server.env.docker
```

Windows PowerShell:

```powershell
.\scripts\app-deploy.ps1 -AppId <app-id> -EnvFileName server.env.docker
```

macOS with PowerShell 7:

```bash
pwsh -File ./scripts/app-deploy.ps1 -AppId <app-id> -EnvFileName server.env.docker
```

The deployment command regenerates the runtime registry, synchronizes Auth, builds only the selected app's containers, and recreates `auth-backend`, `gateway` and `portal-backend`. It does not rebuild or restart CRM or other unrelated business apps. A failed staged deployment restores the previous runtime files and the selected App's previous images and containers.

The backend entrypoint may already have run Django migrations before a later health check fails. Container rollback does not reverse database schema or data changes. A combined `import_app.py --install --replace --deploy` automatically backs up the existing App database. When deploying directly or separating source installation from deployment, create the backup first:

```bash
python3 scripts/backup_app_db.py erp --env-file server.env.docker
```

After `pg_dump`, the tool verifies the custom archive with `pg_restore --list` through the same PostgreSQL Compose service. Only a non-empty archive that passes that check is published atomically under `backups/apps/erp/` with mode `0600`; failed validation leaves no final backup. The file remains an operator-owned private artifact and must not be committed or included in an App package.

Validate a restore plan without changing the database, then use the destructive command only after a non-production rehearsal:

```bash
python3 scripts/restore_app_db.py erp backups/apps/erp/erp-db-TIMESTAMP.dump \
  --env-file server.env.docker
python3 scripts/restore_app_db.py erp backups/apps/erp/erp-db-TIMESTAMP.dump \
  --env-file server.env.docker --restore --yes
```

The restore tool takes the global App mutation lock and first copies the selected archive into a private `0600` snapshot under `.runtime/database-restore/`. Validation and the actual restore read that same snapshot, so replacing the operator-supplied dump after validation cannot change the restored bytes. The snapshot is removed when the result is known; a close or cleanup failure is reported as a warning without changing a successful result, and any path named in that warning remains sensitive private data that the operator must remove after inspection. The tool then creates a fresh safety backup of the current database, stops the App backend, restores in one transaction, always attempts to restart the backend and waits for health. It never treats container rollback as database rollback.

## Package And Import

Developers create the standard handoff archive from the repository root:

```bash
git fetch origin
python3 scripts/package_app.py erp --base origin/main
```

`--base` is required and has no implicit CLI default. Use `origin/main` only when the platform owner assigned the current remote main; otherwise replace it with the exact trusted tag or commit from the task. The packager requires Git, resolves that baseline to an ancestor of `HEAD`, and examines committed differences, staged changes, unstaged changes and untracked files. Any change outside `apps/erp/` fails the package by default.

The default output is `export/erp.app.zip`. It contains `app-package.json` plus `apps/erp/`. Protocol v2 records the resolved baseline commit, source Git state, the path, size and SHA-256 of every App file, and a deterministic fingerprint of the shared platform code consumed by standard images. The packager automatically skips dependency trees, build output, caches, local virtual environments, upload directories and runtime artefacts, and reports what it skipped. It fails on sensitive or ambiguous input such as secrets, environment files, private keys, local databases, nested Git metadata, symlinks and special files.

Operators first validate an archive without installing or executing it:

```bash
git fetch origin --tags
APP_ZIP_SHA256='replace-with-the-independently-supplied-64-character-sha256'
python3 scripts/import_app.py /path/to/erp.app.zip \
  --expected-sha256 "$APP_ZIP_SHA256" \
  --expected-base app-sdk-v1
```

`APP_ZIP_SHA256` must be the 64-character lowercase digest supplied independently by the developer. `--expected-base` must be the exact tag or commit independently assigned by the platform owner; the importer resolves it in the server repository and compares it with the package claim. Without the hash, the importer warns that archive integrity was not independently verified. Without the expected base, normal validation fails. Validating an update for an already installed App additionally requires `--replace`.

Windows workstations can scaffold, develop, deploy locally, test, package and run validation-only imports. Central `--install` requires descriptor-relative no-follow filesystem access. Replacing an installed App additionally requires `apps/` and `.runtime/` to reside on the same filesystem, with Linux `renameat2(RENAME_EXCHANGE)` support from both the kernel and that filesystem. The importer probes these primitives before database backup or source replacement and leaves the old App untouched when they are unavailable; it never falls back to a path-following walk or a non-atomic remove/rename sequence. PowerShell local deployment of an already generated App does not replace central package import.

Install a new App without deploying it:

```bash
python3 scripts/import_app.py /path/to/erp.app.zip \
  --install \
  --expected-sha256 "$APP_ZIP_SHA256" \
  --expected-base app-sdk-v1 \
  --yes
```

For a newly imported App, the importer ignores the developer machine's final network allocation and assigns two currently free `/24` subnets from the central `198.19.0.0/16` pool. For an existing App replacement, it preserves the installed manifest's subnet and gateway values.

After source review and isolated build/test, install and deploy a new App. A new App has no existing database to back up:

```bash
python3 scripts/import_app.py /path/to/erp.app.zip \
  --install \
  --deploy \
  --env-file server.env.docker \
  --expected-sha256 "$APP_ZIP_SHA256" \
  --expected-base app-sdk-v1 \
  --yes
```

Replacing an existing App additionally requires `--replace`, including during validation-only mode. Before database backup or directory exchange, the importer hashes and fsyncs every staged source file and directory. A replacement deployment then automatically performs the same App database backup before changing source or containers; backup failure aborts the operation. `--skip-db-backup` is an explicitly dangerous emergency bypass and is forbidden in the normal production workflow. If deployment fails, the importer restores the previous App source and `app-deploy` restores runtime configuration, images and containers where available. Neither command reverses migrations or external side effects.

Successful installations write a private `0600` receipt under `.runtime/import-receipts/`. Successful replacements move the previous source to an unpredictable timestamp-and-random-suffix path under the current-user-owned `0700` `.runtime/import-backups/` directory and record that path in the receipt. It is a local recovery copy, not a release archive: retain it only according to the operator's rollback policy, then remove it through a reviewed cleanup procedure. Neither receipts nor source backups are tracked source, and validation-only mode writes neither one.

The importer accepts protocol v2 packages and compares their shared platform dependency fingerprint with the current server. A mismatch means the App was developed against different platform code and must be rebased, retested and repackaged. Older v1 packages do not contain this evidence and must be regenerated with the current packager.

Package validation proves archive integrity and manifest compatibility only. `Dockerfile RUN`, package-manager lifecycle scripts, Python package builds, migrations, tests and application startup can all execute third-party code. Run them first on an isolated machine with no production secrets, data or sensitive network access. The root `.dockerignore` prevents known private/generated paths from entering the repository-wide build context, but other non-ignored App source remains in that context. It is only a minimum exposure control, not a sandbox. Review `cap_add`, `security_opt`, `user`, `entrypoint`, `command`, image references and network access even when the manifest passes validation.

By default, the importer requires the standard three-service and volume layout, backend/frontend Dockerfiles, image/build definitions and all platform-managed service runtime fields to match the current scaffold exactly. Extra sidecars or changes to images, commands, entrypoints, users, environment, health checks, logging, networks, mounts, read-only/tmpfs settings, ulimits, platforms or pull policies therefore require explicit review. Normal dependency changes belong in `requirements.txt`, `package.json` and `package-lock.json`. `--allow-runtime-changes` is a dangerous, warning-producing exception for separately reviewed runtime files and Compose settings that are otherwise permitted by the manifest schema; it is forbidden as a routine compatibility workaround. Schema-forbidden host access, custom PostgreSQL image/build or external storage, unapproved `${VAR}` interpolation and imported `cap_add`/`security_opt` remain forbidden even with the override. Validation-only mode never writes a receipt; when an explicitly allowed package is installed successfully, the exception is recorded in its private import receipt.

`--allow-outside-changes` is a separate packager escape hatch. It records that the source boundary could not be verified, and the importer rejects that package by default. The importer requires the independently supplied `--expected-base` to match the recorded baseline commit and requires that commit to be an ancestor of server `HEAD`. Fetch the trusted baseline or rebase and repackage first. Only after explicit platform-owner review may validation or installation use `--allow-unverified-source`; normal collaboration must fix the branch and create a clean package instead. Neither switch bypasses the shared dependency fingerprint comparison.

The source fields inside a developer-supplied ZIP are collaboration evidence, not a cryptographic attestation. When the submitter is not trusted, require a pushed task branch or Git bundle and let controlled CI package and sign the exact commit. A ZIP-only workflow still requires human source review and isolated execution testing.

Imported services may never declare `cap_add` or `security_opt`, even with that override. The package importer also refuses the platform core App IDs `auth` and `portal`; core upgrades use the central platform release process, not third-party App packages.

## Common Commands

```bash
# Generate a new standard App.
python3 scripts/new_app.py erp

# Generate and deploy without interactive prompts on a server.
python3 scripts/new_app.py erp --name ERP --env-file server.env.docker --deploy --yes

# Low-level scaffold command for platform maintainers.
python3 scripts/appctl.py scaffold --app erp --name ERP

# Package one App for handoff.
git fetch origin
python3 scripts/package_app.py erp --base origin/main

# Validate a received package without installing it.
APP_ZIP_SHA256='replace-with-the-independently-supplied-64-character-sha256'
python3 scripts/import_app.py /path/to/erp.app.zip \
  --expected-sha256 "$APP_ZIP_SHA256" \
  --expected-base app-sdk-v1

# Back up before a direct deployment or a source-install/deploy split.
python3 scripts/backup_app_db.py erp --env-file server.env.docker

# Validate a database restore plan; add --restore --yes only after rehearsal and approval.
python3 scripts/restore_app_db.py erp backups/apps/erp/erp-db-TIMESTAMP.dump \
  --env-file server.env.docker

# Regenerate runtime files without starting containers.
python3 scripts/appctl.py prepare

# List services owned by one app.
python3 scripts/appctl.py services --app product-archive

# Use the complete generated Compose model.
scripts/compose.sh --env-file server.env.docker ps

# Start the complete platform.
scripts/docker-up.sh server.env.docker
```

Do not run plain `docker compose` against only the root `compose.yaml`; it intentionally contains only the platform base. Use `scripts/compose.sh` or the deployment scripts so the generated application overlay is included.
