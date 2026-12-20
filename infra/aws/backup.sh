#!/usr/bin/env bash
set -euo pipefail
umask 077
if [[ "${QA_BACKUP_LOCK_HELD:-0}" != 1 ]]; then
    exec 9>/run/qa-job-searcher-backup.lock
    flock -n 9
fi
cd /srv/qa-job-searcher
bucket=$(cat .runtime/backup-bucket)
name="daily-$(date -u +%Y%m%dT%H%M%SZ)"
started=$(date -u +%s)
services=(api scheduler search-worker chat-worker document-worker)
compose() {
    docker compose -p job-searcher-aws --env-file .runtime/runtime.env -f compose.runtime.yaml -f compose.aws.json "$@"
}
resume() {
    compose run --rm --no-deps -T maintenance python -m qa_job_bot.maintenance off
    compose up -d --no-build --wait --wait-timeout 180 "${services[@]}"
}
compose run --rm --no-deps -T maintenance python -m qa_job_bot.maintenance on
trap resume EXIT
compose exec -T api python - <<'PY'
import time
from sqlalchemy import func, select
from qa_job_bot import pg_schema as schema
from qa_job_bot.operations import ACTIVE
from qa_job_bot.pg_database import Database

database = Database.from_env()
deadline = time.monotonic() + 180
try:
    while True:
        with database.transaction() as connection:
            active = connection.execute(select(func.count()).select_from(schema.tasks).where(schema.tasks.c.status.in_(ACTIVE), schema.tasks.c.lease_until > time.time())).scalar_one()
        if not active:
            break
        if time.monotonic() >= deadline:
            raise SystemExit('Backup postponed because tasks still have active leases')
        time.sleep(3)
finally:
    database.close()
PY
compose stop "${services[@]}"
install -d -m 0700 .runtime/exports
compose run --rm --no-deps -T maintenance python - < verify_data.py > ".runtime/exports/$name.digest.json"
compose run --rm --no-deps -T maintenance python -m qa_job_bot.runtime_backup backup "/backups/$name" --services-stopped
compose run --rm --no-deps -T maintenance python - < verify_data.py > ".runtime/exports/$name.digest-after.json"
cmp -s ".runtime/exports/$name.digest.json" ".runtime/exports/$name.digest-after.json"
compose run --rm --no-deps -T maintenance tar -C /backups -czf - "$name" > ".runtime/exports/$name.tar.gz"
sha256sum ".runtime/exports/$name.tar.gz" > ".runtime/exports/$name.tar.gz.sha256"
resume
trap - EXIT
for suffix in tar.gz tar.gz.sha256 digest.json; do
    aws s3 cp ".runtime/exports/$name.$suffix" "s3://$bucket/backups/$name.$suffix" \
        --region eu-north-1 --sse AES256 --checksum-algorithm SHA256 --only-show-errors
done
read -r archive_checksum _ < ".runtime/exports/$name.tar.gz.sha256"
backup_root=$(docker volume inspect --format '{{.Mountpoint}}' job-searcher-aws_backups)
manifest_checksum=$(sha256sum < "$backup_root/$name/manifest.json")
python3 /usr/local/lib/qa-job-searcher/backup_cleanup.py record \
    "$name" "$archive_checksum" "${manifest_checksum%% *}" "$((started + 13 * 86400))"
compose run --rm --no-deps -T maintenance find /backups -mindepth 1 -maxdepth 1 -type d -name 'daily-*' -mtime +14 -exec rm -rf -- '{}' +
find .runtime/exports -mindepth 1 -maxdepth 1 -type f -name 'daily-*' -mtime +14 -delete
printf '%s\n' "$name" > /var/lib/qa-job-searcher/last-backup
printf 'Backup uploaded: %s\n' "$name"
