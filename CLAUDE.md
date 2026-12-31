# Heaven

Private file sharing for one family, on their own server, reachable over their VPN only. Django 6.1, SQLite,
server-rendered pages, no JavaScript framework.

## Commands

- `./setup` once. `.venv/bin/python manage.py runserver`; `manage.py demo` fills an empty database.
- `./check` before calling anything done. One test: `.venv/bin/python manage.py test drive -k name`
- After touching uploads, downloads or `static/upload.js`: `node tools/acceptance.cjs` (needs Playwright and Caddy).
- After touching `deploy/firewall` or `deploy/caddy`: `tools/network-test.sh` as root, on a test machine.
- After changing a model: `manage.py makemigrations`, and commit the file it makes.

## Where things are

- `drive/`: the files. `actions.py` changes things, `storage.py` is the disk, `views.py` checks who asks, `models.py` says who sees what.
- `static/upload.js`: uploading in pieces. `static/theme.css`: colors, type, spacing. `static/app.css`: shared pieces. `static/project.css`: this app's own.
- `core/templatetags/look.py`: every icon, and the round initials. `{% load look %}{% icon "upload" %}`.
- `core/`: access, limits, history, forms. `accounts/`: people and sign-in. `config/project.py`: name, menu, roles.
- `deploy/`, `README.md`, `docs/NETWORK.md`: the server. The VPN runs on the router. Never deploy, or touch a live server or network, unless asked.

## Promises to the family

- Start queries from `seen_by(user)` or `changeable_by(user)`. An admin never sees somebody's private files, names included,
  and `record(...)` never names them.
- Nothing is overwritten, and nothing is deleted for good except by Trash after its time.
- A file appears only once every byte is there. Files in `files/` are never changed.
- Files are sent as attachments. The only pictures shown are ones `previews.py` drew.
- This repository is public: no addresses, router models, names, keys or files of the real family.

## Rules

- Every view starts with `@access(PUBLIC | MEMBER | ADMIN)` from `core.access`. A test fails without it.
- That is only the role. Also check whose record it is, in the query, so that anybody else's gives a 404.
- Changes happen on POST. Ask first with `confirm_page` when something cannot be undone.
- Forms: a form class plus `form_page`. Lists: `page_of`, so that none is endless.
- Put `limits.allow(...)` on anything a stranger can repeat. Call `record(...)` when somebody changes who
  can do what, or deletes something that is not theirs.
- No inline scripts, styles or `on...=` attributes: the live app blocks them. Never use `safe` on what
  people typed.
- Use only names from `theme.css` for colors, and check the page at 320, 390, 768 and 1440 pixels
  and in the dark. Whatever can be pressed is at least 44 by 44. Upload is the one filled button on a list.
- Say what happened: never tell people something was sent, paid or saved when it was not.
- Each change gets a test, including one that tries it as somebody who may not.
- For a timer: `every_minute(now)` in `drive/jobs.py`.
- Secrets live in `.env` and never in code, logs or commits.
