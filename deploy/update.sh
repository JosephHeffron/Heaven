#!/bin/sh
# Brings the newest version: sudo /opt/heaven/deploy/update.sh
# Saves a backup first. If something fails it stops and says how to go back.
set -eu
[ "$(id -u)" = 0 ] || { echo "Run it with sudo." >&2; exit 1; }
cd /opt/heaven
before=$(git rev-parse HEAD)
systemctl start heaven-backup.service
git pull --ff-only
trap 'echo "It did not finish. To go back: cd /opt/heaven && sudo git checkout $before && sudo .venv/bin/pip install -r requirements.txt && sudo systemctl restart heaven-web heaven-jobs. If the database changed as well, restore the backup that was just made." >&2' EXIT
.venv/bin/pip install --quiet --disable-pip-version-check -r requirements.txt
heaven check --deploy --fail-level WARNING
systemctl stop heaven-web.service heaven-jobs.service
heaven migrate --noinput
HEAVEN_ENV=/etc/heaven/heaven.env .venv/bin/python manage.py collectstatic --noinput >/dev/null
systemctl start heaven-web.service heaven-jobs.service
name=$(sed -n 's/^ALLOWED_HOSTS=\([^,]*\).*/\1/p' /etc/heaven/heaven.env)
for _ in $(seq 1 15); do
  if curl -fsS -H "Host: $name" http://127.0.0.1:8000/health/ >/dev/null 2>&1; then
    trap - EXIT
    echo "Heaven is up to date."
    exit 0
  fi
  sleep 1
done
echo "Heaven does not answer. See: journalctl -u heaven-web" >&2
exit 1
