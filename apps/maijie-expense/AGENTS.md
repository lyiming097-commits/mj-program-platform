# App Development Rules

These rules apply to `apps/maijie-expense/`.

- Keep routine implementation changes inside `apps/maijie-expense/`.
- Integrate with other Apps only through documented APIs. Do not import their internals or connect to their databases.
- Do not modify root `compose.yaml`, `docker/gateway/nginx.conf`, `apps/auth/`, or `apps/portal/` for this App.
- Declare this App's services, routes, networks, volumes, and Secret mounts in `app.manifest.yaml`.
- Keep all private expense APIs behind `ExpenseAccessMiddleware`: ordinary users need at least one effective configured expense role; Auth `canUseSystemAdmin` retains whitelist access. Apply department, subtree and exclusion rules to the effective proxy target, never the actor.
- Keep local demo imports, ranking preview data, OCR sample files, databases and uploads out of the deployed source and production initialization.
- For every production frontend release, advance `portal.path` to a fresh release-specific path under `/maijie-expense/` and publish the generated App registry along with the frontend. Verify the running Portal module path, public entry cache headers and resource hashes against the deployed image; include a retained-old-entry cache regression. A rebuilt frontend image alone is not a completed release. Existing editor windows switch versions after users save and reload; never force reload dirty or in-flight work.
- After changing Django models, run `makemigrations` and commit the generated migration files with the model changes.
- Package handoff with `python3 scripts/package_app.py maijie-expense --base TASK_BASE_TAG_OR_COMMIT` (Windows: `py -3 scripts/package_app.py maijie-expense --base TASK_BASE_TAG_OR_COMMIT`), replacing the placeholder with the exact tag or commit assigned by the platform owner; never send local Secret, database, upload, cache or build directories.
- Changes outside this App require an explicit platform-level reason and user approval.
