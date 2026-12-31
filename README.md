# Heaven

Private file sharing for our family, on our own server. People connect to the home VPN, sign in, and share photos,
videos and documents from a phone or a computer. No cloud, no paid service, no public links.

- **Family Drive** is shared with everyone who has an account. Whoever uploaded a file, or an admin, can rename it or
  move it to Trash and back.
- **My Files** is private to each person. A file can be copied to Family Drive, after a page that says who will see it.
- **For the family:** [docs/FAMILY_GUIDE.md](docs/FAMILY_GUIDE.md), one page. Fill in the two blanks and print it.

Django, SQLite, pages made on the server, one small script for uploads, Caddy for HTTPS.

## Setting up the server

You need a Linux server with systemd and Python 3.12 or newer (Ubuntu 24.04, Debian 13), a disk formatted as ext4,
XFS or Btrfs, and a second disk for backups. Mount both in `/etc/fstab`. Everything below runs on the server.

**1. Programs.** Caddy comes from [its own packages](https://caddyserver.com/docs/install#debian-ubuntu-raspbian).
The one in Ubuntu 24.04 is years old.

```sh
sudo apt install git curl openssl python3-venv nftables
```

**2. Heaven itself.** Change the name, the data folder and the backup folder to yours.

```sh
sudo git clone https://github.com/JosephHeffron/Heaven.git /opt/heaven
sudo /opt/heaven/deploy/install.sh heaven.home.arpa /srv/heaven-data /mnt/backup/heaven
curl -H 'Host: heaven.home.arpa' http://127.0.0.1:8000/health/     # says: ok
```

It runs for this computer only until the next step. Settings are in `/etc/heaven/heaven.env`
([every setting](.env.example)); after changing one: `sudo systemctl restart heaven-web heaven-jobs`.

**3. The VPN, firewall, name and certificate.** Follow [docs/NETWORK.md](docs/NETWORK.md). Do this before anybody signs in.

**4. The first admin.** Prints a link that works for 7 days. Open it on a device that is on the VPN.

```sh
sudo heaven create_admin you@example.com --address https://heaven.home.arpa
```

Admins need a code from an authenticator app when they sign in; Heaven asks to set that up straight away.

**5. The family.** In Heaven open People, enter an email and pass the link on yourself. Heaven sends no email: the
address is only what they sign in with. The same page disables an account, which signs it out everywhere at once,
and makes a link for somebody who forgot their password.

**6. Prove it.** Go through [docs/HOME_CHECKLIST.md](docs/HOME_CHECKLIST.md) before you put real files in.

## Running it

**After a restart** everything starts by itself, once the disk is mounted. To see for yourself:

```sh
systemctl status heaven-web heaven-jobs heaven-firewall caddy heaven-backup.timer
journalctl -u heaven-web -u heaven-jobs --since today
```

**Updating** saves a backup first, and says how to go back if something fails:

```sh
sudo /opt/heaven/deploy/update.sh
```

**An admin lost their phone and recovery codes:** `sudo heaven two_step_off you@example.com`

## Backups

Every night at 3:15 the database and all files are saved together to the backup folder, and checked against the
fingerprint taken after each upload. 30 backups are kept. Heaven keeps running meanwhile. Now and then, copy the
folder to a disk that is not in the house.

```sh
sudo systemctl start heaven-backup && journalctl -u heaven-backup -n 5    # one now
sudo ls /mnt/backup/heaven                                                # which there are
```

Keep a copy of `/etc/heaven/heaven.env` somewhere safe as well. Without it nothing is lost, but everybody has to sign in again.

**Try a restore, without touching what is live.** Do this once now, and once a year:

```sh
sudo install -d -o heaven -g heaven /var/tmp/heaven-try
sudo heaven restore /mnt/backup/heaven/2026-12-31T031500Z --to /var/tmp/heaven-try   # one that `ls` showed
sudo rm -r /var/tmp/heaven-try
```

It checks every byte and says how many files came back. It needs as much free space as all the files together.

**Restore for real.** The old data is set aside, not deleted:

```sh
sudo systemctl stop heaven-web heaven-jobs heaven-backup.timer
sudo mv /srv/heaven-data /srv/heaven-data-old
sudo install -d -m 700 -o heaven -g heaven /srv/heaven-data
sudo heaven restore /mnt/backup/heaven/2026-12-31T031500Z --to /srv/heaven-data
sudo heaven migrate
sudo systemctl start heaven-web heaven-jobs heaven-backup.timer
```

If the data folder is itself where the disk is mounted, it cannot be renamed. Move what is in it to a folder on the
same disk instead, or restore to a new folder there, change `DATA_DIR` in the settings and run
`deploy/install.sh` again with the new folder.

## What "private" means

Inside Heaven nobody but the owner can list, search, open or restore what is in My Files. Admins get the same "not
found" as everybody else. These people can still get to it, and no setting here can change that:

- **Whoever controls the server** can read the disk. Files are not encrypted by Heaven.
- **Whoever holds a backup**, for the same reason. Encrypt the backup disk if it leaves the house.
- **An admin who resets a password.** The link lets its holder sign in as that person. Making one is written in
  History, and the owner notices because their old password stops working.

What needs to stay secret from all of them should be locked before it is uploaded, such as a PDF with its own password.

## Good to know

- Uploads go in pieces of 8 MB. A dropped connection picks up where it was. Only a complete file appears in a folder.
- Trash deletes for good after 30 days (`TRASH_DAYS`). Nothing else ever deletes or replaces a file.
- Uploads stop while 5 GB are still free (`MIN_FREE_MB`), so the disk never fills up completely.
- JPEG, PNG, GIF and WebP get a small picture in the list. HEIC and videos show their kind, and up- and download as they are.
- Files are not checked for viruses.
- Ten wrong passwords in 15 minutes lock that sign-in for the rest of them.

## Working on it

```sh
./setup                                  # needs Python 3.12 or newer
.venv/bin/python manage.py demo          # Alice, Bob, an admin and a few files
.venv/bin/python manage.py runserver     # http://localhost:8000
.venv/bin/python manage.py jobs          # Trash and old uploads, in a second window
```

- `./check`: style, every test, and known holes in the packages.
- `node tools/acceptance.cjs`: Alice and Bob in a real browser, against the live settings behind Caddy. Two large files, a
  cut connection, a full disk, a backup and a restore.
- `sudo tools/network-test.sh`: the firewall and Caddy files in a made-up network. For a test machine.

Made from app-core. [CLAUDE.md](CLAUDE.md) says where things are.
