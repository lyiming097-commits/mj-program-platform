# Task Visibility API

`GET /api/dev-management/tasks` includes a read-only `isModified` boolean for each task.

- `true` means the task was manually added or a user changed a task field, attachment, or requirement link.
- A pure ordering change or template synchronization does not count as a user edit.
- For legacy tasks with an update audit entry that has no field-level details, `updatedAt > createdAt` is treated conservatively as modified. A task with no update audit is not inferred to be modified from timestamp differences alone. Detailed audit entries that show only ordering changes remain unmodified.
- The task board keeps current and earlier stage tasks visible. In later stages it displays only tasks with `isModified: true`.

The field is computed from existing audit records and timestamps. No database migration is required. The same field is returned by task detail, project detail task summaries, and task reorder responses.
