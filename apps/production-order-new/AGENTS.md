# App Development Rules

These rules apply to `apps/production-order-new/`.

- Keep routine implementation changes inside `apps/production-order-new/`.
- Treat `program_resource/迈杰生产订单管理系统(1)/迈杰生产订单管理系统.html` only as the visual and interaction reference. Recreate the UI with independent Vue 3 single-file components while matching its layout, control labels, button positions, dialogs, and states.
- Treat this App as desktop-only. Design, implement, and accept the UI for standard desktop browsers, using 1440 x 900 as the default visual baseline. Do not add or maintain phone-specific pages, components, layouts, or test requirements unless the user explicitly changes this scope.
- All new or modified field controls must follow the application template (`apps/starter-app`) and reuse its `packages/platform-ui` implementations. Read [field development rules](docs/development-guidelines.md) first. Do not substitute browser-native `<select>` menus or default radio appearance for template controls, even for two fixed options. Apply this rule to all field types, including text, single/multiple choices, dates, people, organizations and attachments; verify visual, keyboard, disabled, validation and draft behavior together.
- Never copy, import, embed, or load the reference HTML at runtime. Do not use an iframe, `v-html`, or a bundled copy of the reference page; the Vue source and build output must stand on their own.
- This is the platform's only production-order App. Keep its code, database, routes, containers, volumes, and Secrets isolated from other Apps.
- Integrate with platform Auth through `platform_auth` and with other Apps only through documented APIs.
- Do not modify root `compose.yaml`, `docker/gateway/nginx.conf`, `apps/auth/`, or `apps/portal/` for this App.
- Declare services, routes, networks, volumes, and Secret mounts in `app.manifest.yaml`.
- After changing Django models, run `makemigrations --check --dry-run` and commit the generated migration with the model change.
- Before handoff, run the backend tests, frontend build and workspace smoke test, and `python3 scripts/appctl.py check --skip-secrets`.
- Package handoff with `python3 scripts/package_app.py production-order-new --base TASK_BASE_TAG_OR_COMMIT`, replacing the placeholder with the exact assigned tag or commit. Never package Secrets, databases, caches, `node_modules`, or local runtime artifacts.
- Changes outside this App require an explicit platform-level reason and user approval.
