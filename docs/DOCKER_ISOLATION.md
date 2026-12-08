# Docker Isolation

This project is now a lightweight multi-app Docker layout:

```text
gateway
  |-- /auth/            -> auth-frontend
  |-- /                 -> portal-frontend
  |-- /crm/             -> crm-frontend
  |-- /cable-mall/      -> cable-mall-frontend
  |-- /product-archive/ -> product-archive-frontend
  |-- /api/auth/*       -> auth-backend
  |-- /api/dingtalk/*   -> auth-backend
  |-- /api/org/*        -> auth-backend
  |-- /api/portal/*     -> portal-backend
  |-- /api/crm/*        -> crm-backend
  |-- /api/cable-mall/* -> cable-mall-backend
  |-- /api/product-archive/* -> product-archive-backend
```

## Containers

- `gateway`: the only public HTTP entry.
- `auth-frontend` and `auth-backend`: login, token issuing, token introspection, DingTalk auth, organization and the `FULL_ACCESS_USER_IDS` whitelist.
- `portal-frontend` and `portal-backend`: platform workspace and future shared modules such as approvals, forms and notifications.
- `crm-frontend` and `crm-backend`: CRM subsystem.
- `cable-mall-frontend` and `cable-mall-backend`: cable mall subsystem.
- `product-archive-frontend` and `product-archive-backend`: product archive subsystem.
- `auth-postgres`: Auth's private PostgreSQL server and data volume.
- `portal-postgres`: Portal's private PostgreSQL server and data volume.
- `crm-postgres`: CRM's private PostgreSQL server and data volume.
- `cable-mall-postgres`: Cable mall's private PostgreSQL server and data volume.
- `product-archive-postgres`: Product archive's private PostgreSQL server and data volume.
- `redis`: internal cache service.

## Databases

```text
auth-backend        -> auth-postgres        -> auth_db
portal-backend      -> portal-postgres      -> portal_db
crm-backend         -> crm-postgres         -> crm_db
cable-mall-backend  -> cable-mall-postgres  -> cable_mall_db
product-archive-backend -> product-archive-postgres -> product_archive_db
```

Each app owns a full PostgreSQL container, a database user and a Docker volume. The default development rule is:

- Auth changes only `auth_db`.
- Portal changes only `portal_db`.
- CRM changes only `crm_db`.
- Cable mall changes only `cable_mall_db`.
- Cross-system data should be fetched through APIs, not by connecting to another app's PostgreSQL container.

The database containers are intentionally not published to the host. They are reachable only inside the Docker network by their service names:

```text
auth-postgres
portal-postgres
crm-postgres
cable-mall-postgres
product-archive-postgres
```

They are also placed on separate private Docker networks:

```text
auth_db_net        only auth-backend + auth-postgres
portal_db_net      only portal-backend + portal-postgres
crm_db_net         only crm-backend + crm-postgres
cable_mall_db_net  only cable-mall-backend + cable-mall-postgres
product_archive_db_net only product-archive-backend + product-archive-postgres
```

This means CRM cannot reach `auth-postgres` at the Docker network level. CRM can only ask `auth-backend` for identity and organization data through the internal API.

## Docker Networks

Gateway is the only public HTTP container. It joins one small entry network per system:

```text
auth_edge_net        gateway + auth-frontend + auth-backend
portal_edge_net      gateway + portal-frontend + portal-backend
crm_edge_net         gateway + crm-frontend + crm-backend
cable_mall_edge_net  gateway + cable-mall-frontend + cable-mall-backend
product_archive_edge_net gateway + product-archive-frontend + product-archive-backend
```

Backends also join `mj_services`, which is the internal API network for backend-to-backend calls such as CRM asking Auth to introspect a token. PostgreSQL containers do not join `mj_services`; they only join their own private DB network.

## Runtime Volumes

Backend runtime file storage is also split by app:

```text
auth_media_images / auth_media_files / auth_thumb_cache
portal_media_images / portal_media_files / portal_thumb_cache
crm_media_images / crm_media_files / crm_thumb_cache
cable_mall_media_images / cable_mall_media_files / cable_mall_thumb_cache
```

This keeps generated files, uploads and thumbnails from one system out of another system's volume.

## Identity Flow

1. Browser opens `/auth/` and signs in.
2. Auth stores the login session token in the browser.
3. Browser opens `/`, `/crm/` or `/cable-mall/` with the same token.
4. The target backend sends the token to `auth-backend` at `AUTH_INTROSPECTION_URL`.
5. Auth returns the user identity.
6. The target backend checks its own business permissions.

So auth decides who the user is. Each subsystem decides what that user can do inside that subsystem.

## Start

Windows:

```powershell
.\scripts\docker-up.ps1
```

Linux:

```bash
./scripts/docker-up.sh
```

macOS:

```bash
bash ./scripts/docker-up.sh
```

Generated Compose command:

```powershell
.\scripts\compose.ps1 --env-file .env.docker up -d --build
```

Check status:

```powershell
.\scripts\compose.ps1 --env-file .env.docker ps
```

Stop:

```powershell
.\scripts\docker-down.ps1 .env.docker
```

Do not add `-v` unless you intentionally want to delete all independent database volumes.

## Adding A New Subsystem

For a new subsystem such as `erp`, add one self-contained directory:

```text
apps/erp/frontend
apps/erp/backend
apps/erp/app.manifest.yaml
```

The manifest declares its containers, database volume, public gateway routes, Portal entry, icon and Secret mounts. Portal does not grant App access; the target App authenticates the current user and enforces its own permissions. Do not edit root Compose, gateway, Portal or Auth source files.

Deploy only that app with:

```bash
scripts/app-deploy.sh erp server.env.docker
```

Keep the same rule: ERP asks auth who the user is, then ERP checks its own permissions and changes only its own PostgreSQL container.

## Internal Auth Calls

Subsystem backends call auth directly through the Docker network, not through the public gateway:

```text
http://auth-backend:8000/api/internal/auth/introspect
http://auth-backend:8000/api/internal/org
```

Every internal call must include:

```text
X-Internal-Service: erp-backend
X-Internal-Auth-Secret: <ERP 独立 Docker Secret>
```

Auth validates the service against `internal_service_credentials`. The table stores only a salted digest; the raw Secret stays under `secrets/apps/erp/` and is ignored by Git.

The internal org API is read-only. It provides common organization queries such as employee profiles, employee departments, department employees and department tree data. Subsystems should call these APIs instead of reading `auth_db` directly.
