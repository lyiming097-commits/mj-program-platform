# dev-management paired backups

The production PostgreSQL database and attachment files live in separate Docker volumes. A database dump alone is not a complete restore point. The paired backup command creates `database.dump` and `media.tar.gz` under `backups/apps/dev-management/paired/paired-YYYYMMDDTHHMMSSZ/`, alongside a SHA-256 manifest and a `COMPLETE` marker. Only marked and verified sets are usable. The existing standalone database dumps are not rotated by this command.

## Scheduling (not installed automatically)

After approving a brief daily API interruption, run as the existing platform operator (not root):

```sh
cd /usr/local/mj_program_platform
python3 scripts/backup_dev_management.py --check
```

The check fails until the first paired backup exists. To activate, install these entries in **that user's** crontab while retaining its existing entries. The host timezone is UTC: 18:30 UTC is 02:30 Asia/Shanghai the next day; 21:00 UTC is 05:00 Asia/Shanghai. Protect the log before enabling the entries (mode `0600`), and monitor nonzero cron results.

```cron
30 18 * * * cd /usr/local/mj_program_platform && umask 077 && python3 scripts/backup_dev_management.py --env-file server.env.docker >> logs/dev-management-backup.log 2>&1
0 21 * * * cd /usr/local/mj_program_platform && umask 077 && python3 scripts/backup_dev_management.py --check >> logs/dev-management-backup.log 2>&1
```

The command acquires the platform App mutation lock, checks available disk space, confirms the expected media mount and four running services, then gracefully stops the backend, catalog worker, and catalog scheduler. PostgreSQL stays running. It uses the existing verified PostgreSQL dump helper, streams a read-only copy of the named media volume using the already installed PostgreSQL container image, and starts the three services before compressing and verifying the media. A failed stop or copy still attempts to restart them. Check the services manually if restart or health verification fails. A forced kill or host power loss cannot run cleanup; monitor the scheduled job and service health.

The bundle directory and files use `0700` and `0600` permissions. The private `paired/status.json` records the latest attempt and latest successful backup; the cron log contains the command outcome. The health check recomputes both SHA-256 hashes and fails when the newest valid set is older than 26 hours. Only complete sets older than 30 days are deleted, with at least the latest three preserved; partial sets are left for diagnosis and never counted as recoverable. Review failures and partial directories before removing them. Budget disk capacity for at least two media copies during compression. These backups remain **on the same host** and do not survive loss of that host or its disk.

## Recovery drill

Each month, take the latest `COMPLETE` bundle into a disposable environment with matching dev-management code and PostgreSQL version. Run `python3 scripts/backup_dev_management.py --check` to validate freshness and hashes; for an older bundle validate its manifest and hashes individually. Validate `database.dump` with `pg_restore --list`, restore it into an isolated PostgreSQL instance, and safely extract `media.tar.gz` into an empty isolated media directory (reject absolute paths, `..`, symlinks, and device entries). Confirm that each live `dev_attachments.storage_key` (`deleted_at IS NULL`) points to a regular file under the restored media directory, and open a representative attachment. Record completion time and any discrepancies. The monthly drill never writes to production data.

## Production recovery (explicit confirmation required)

1. Verify the chosen pair's manifest, SHA-256 hashes, archive contents and application version. Announce an outage, and back up the *current* database and media volume before changing either one. Keep these safety copies outside the restore target.
2. Stop the backend, catalog worker and catalog scheduler; keep them stopped while restoring **both** assets. Restore media into a clean volume or staging location. Restore `database.dump` to PostgreSQL using `pg_restore --clean --if-exists --no-owner --no-acl --exit-on-error --single-transaction`. Check the restored attachment references against the staged media before switching the media volume into service.
3. Start the three services only after both assets are verified and check API health and attachment downloads. If any step fails, keep writes disabled and restore both pre-recovery safety copies before allowing traffic.

Do **not** use `scripts/restore_app_db.py --restore` by itself for paired production recovery: it starts the backend after restoring the database, before the corresponding media can be confirmed. Never overwrite a production volume as part of the monthly drill.
