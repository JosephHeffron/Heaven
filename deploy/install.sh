#!/bin/sh
# Sets Heaven up on this server, once, from the copy in /opt/heaven:
#   sudo /opt/heaven/deploy/install.sh <name> <data folder> <backup folder>
# It does not touch the network, the firewall or Caddy: README.md has those steps.
# Safe to run again. It keeps the settings and data that are there.
set -eu
[ $# = 3 ] || { echo "Usage: $0 heaven.home.arpa /srv/heaven-data /mnt/backup/heaven" >&2; exit 2; }
[ "$(id -u)" = 0 ] || { echo "Run it with sudo." >&2; exit 1; }
name=$1 data=$2 backups=$3
for path in "$data" "$backups"; do
  case $path in
    *[!A-Za-z0-9/._-]*) echo "Use only letters, digits, dots and dashes in folder names." >&2; exit 2 ;;
    /home/* | /root/*) echo "Not in a home folder: the services cannot see those." >&2; exit 2 ;;
    /*) ;;
    *) echo "Write the whole path, starting with /." >&2; exit 2 ;;
  esac
done
cd /opt/heaven
python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))' || {
  echo "This needs Python 3.12 or newer." >&2
  exit 1
}
id heaven >/dev/null 2>&1 || useradd --system --user-group --no-create-home --shell /usr/sbin/nologin heaven

install -d -m 750 -g heaven /etc/heaven
settings=/etc/heaven/heaven.env
if [ ! -f "$settings" ]; then
  (
    umask 077
    sed -e 's/^DEBUG=.*/DEBUG=/' -e "s/^SECRET_KEY=.*/SECRET_KEY=$(openssl rand -hex 32)/" \
      -e "s/^ALLOWED_HOSTS=.*/ALLOWED_HOSTS=$name/" -e "s#^DATA_DIR=.*#DATA_DIR=$data#" \
      -e 's/^BEHIND_PROXY=.*/BEHIND_PROXY=1/' .env.example >"$settings.new"
  )
  chown root:heaven "$settings.new"
  chmod 640 "$settings.new"
  mv "$settings.new" "$settings"
elif ! grep -qx "DATA_DIR=$data" "$settings"; then
  echo "$settings names another data folder. Change it there first." >&2
  exit 1
fi
install -m 755 deploy/heaven /usr/local/bin/heaven
install -d -m 700 -o heaven -g heaven "$data" "$backups"

[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install --quiet --disable-pip-version-check -r requirements.txt
[ -f "$data/.heaven-data" ] || heaven prepare_data
heaven migrate --noinput
HEAVEN_ENV=$settings .venv/bin/python manage.py collectstatic --noinput >/dev/null
heaven check --deploy --fail-level WARNING

for unit in heaven-web.service heaven-jobs.service heaven-backup.service heaven-backup.timer; do
  sed -e "s#@DATA_DIR@#$data#g" -e "s#@BACKUP_DIR@#$backups#g" "deploy/systemd/$unit" \
    >"/etc/systemd/system/$unit"
done
systemctl daemon-reload
systemctl enable heaven-web.service heaven-jobs.service heaven-backup.timer
systemctl restart heaven-web.service heaven-jobs.service
systemctl start heaven-backup.timer
echo "Heaven runs on 127.0.0.1:8000, for this computer only. Next: the firewall and Caddy."
