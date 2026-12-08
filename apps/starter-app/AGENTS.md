# App Development Rules

These rules apply to `apps/starter-app/`.

- First read `../../skills/mj-platform-standards/SKILL.md` and the references relevant to the task. This App is the canonical scaffold blueprint; changes to `frontend/src/` propagate to newly generated Apps.

- Keep routine implementation changes inside `apps/starter-app/`.
- Integrate with other Apps only through documented APIs. Do not import their internals or connect to their databases.
- Do not modify root `compose.yaml`, `docker/gateway/nginx.conf`, `apps/auth/`, or `apps/portal/` for this App.
- Declare this App's services, routes, networks, volumes, and Secret mounts in `app.manifest.yaml`.
- After changing Django models, run `makemigrations` and commit the generated migration files with the model changes.
- Package handoff with `python3 scripts/package_app.py starter-app --base TASK_BASE_TAG_OR_COMMIT` (Windows: `py -3 scripts/package_app.py starter-app --base TASK_BASE_TAG_OR_COMMIT`), replacing the placeholder with the exact tag or commit assigned by the platform owner; never send local Secret, database, upload, cache or build directories.
- Changes outside this App require an explicit platform-level reason and user approval.
