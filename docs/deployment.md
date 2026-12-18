# Running Tutor as a service

Choose one deployment per bot token. Keep credentials and profiles out of the checkout. The examples below use a fresh database and the built-in starter words.

## Docker Compose

Copy `.env.example` to `.env`, restrict its permissions to the operator and fill in the Telegram variables. The container runs as UID 10001. Its data lives in the named volume `profiles`. The image supports API-based AI generation. It does not include Codex CLI.

```sh
docker compose config --quiet
docker compose up -d --build
docker compose ps
```

Send **/start** in a private chat, start a review and verify the next prompt. Use `docker compose down` to stop. Retain the volume to keep progress.

## Linux with systemd

The [sample unit](../deploy/tutor.service) expects a Python 3.12 or 3.13 virtual environment in `/opt/tutor/venv` readable by the service. Run these setup commands from a checkout on a new host.

```sh
sudo python3 -m venv /opt/tutor/venv
sudo /opt/tutor/venv/bin/python -m pip install '.[telegram]'
sudo install -d -m 0700 /etc/tutor
sudo install -m 0600 .env.example /etc/tutor/telegram.env
sudoedit /etc/tutor/telegram.env
sudo install -m 0644 deploy/tutor.service /etc/systemd/system/tutor.service
sudo systemctl daemon-reload
sudo systemctl enable --now tutor.service
sudo systemctl is-active tutor.service
```

The service stores profiles in `/var/lib/tutor`. For an existing installation, retain its service user, paths, owner ID and environment files. The compatibility entry points accept the previous module commands.

## Upgrade and rollback

1. Record the current Git commit and configuration. Stop the polling process and any background writers.
2. Back up the entire state directory, including guest profiles, management, usage and any SQLite sidecar files. Use the SQLite backup API for live databases.
3. Start the new version on a copy first. Check that the selected course, pending question, history and guest access are intact. Keep the bot token offline during this check.
4. Upgrade the original installation, then check one private session. The first open upgrades each database transactionally.
5. If the upgrade fails, stop all writers, preserve the failed state separately, restore the previous code and matching backup, then restart a single polling process. Restoring a backup loses changes after that snapshot.

## Optional external notifications

The default process delivers guest and owner notifications itself. Sites with a separate trusted administrator bot can set `TUTOR_NOTICE_MODE=external` for both the bot and the scheduled workers. Use a single private `TUTOR_STATE_DIR` containing `pilot.sqlite3`, `users/` and `management.sqlite3`. A single systemd StateDirectory also works.

- Run `python -m vocab_tutor.guest_notices drain` periodically with the Telegram token and `TUTOR_NOTICE_SOCKET`. Approval messages go to guests via Telegram. The local Unix relay receives owner cards as newline-delimited JSON and replies with `OK` followed by a newline after delivery.
- Run `python -m vocab_tutor.guest_notices weekly` on Mondays after 09:00 Europe/Amsterdam.
- The optional `python -m vocab_tutor.guest_access` command reads one administrator request from stdin. Only expose it to an authenticated, trusted administrator via a restricted local socket. Anyone with access can change guest approvals and read activity reports.
- When publishing a custom catalog, pass `--source` to `python -m vocab_tutor.starter_decks` for both publish and install. The default source is Shared.
