# Telegram Daily Check-in

Python script using Telethon to check in automatically to several Telegram bots/groups.

## Requirements

- Windows 11 (or Linux/macOS with `run_checkin.sh`)
- Python 3.11+
- Telegram account
- Telegram API ID and API Hash from https://my.telegram.org

## Installation

```bash
git clone <your-repository-url>
cd Tele-Daily-Checkin

python -m venv .venv
.venv\Scripts\activate

pip install -r requirements.txt
```

Copy `.env example` to `.env` and fill in `TG_API_ID`, `TG_API_HASH`, `TG_PHONE`.

## How it works

```text
targets.toml          list of bots/groups to check in to
checkin/actions.py    check-in strategies ("button", "command"), pluggable
checkin/runner.py     skips targets still in cooldown, runs the others
state.json            last successful check-in per target (auto-generated)
```

Each run checks every enabled target. A target is skipped while
`cooldown_hours` has not passed since its last success. For rolling "every 24h"
bots, set `max_wait_minutes`: if the cooldown ends within that window the run
waits for it instead of skipping, so a fixed daily schedule never lands a few
seconds too early. When nothing is due the script exits without connecting to
Telegram.

## Adding a new target

1. Find the chat: `python list_chats.py` (or use the bot's `@username`).
2. Add a block to `targets.toml`:

   ```toml
   # Bot with an inline / keyboard button
   [[targets]]
   name = "my-bot"
   chat = "1234567890"
   action = "button"
   keywords = ["check-in", "签到"]
   cooldown_hours = 20

   # Bot with a text command
   [[targets]]
   name = "other-bot"
   chat = "@other_bot"
   action = "command"
   command = "/checkin"
   cooldown_hours = 24
   max_wait_minutes = 30                    # wait if cooldown ends soon
   success_pattern = "success|thành công"   # optional regex on the reply
   ```

3. Test it: `python daily_checkin.py --only my-bot --force`

If a bot needs a different flow, add a class in `checkin/actions.py` decorated
with `@register("<name>")` and use `action = "<name>"` in `targets.toml`.

## Usage

```bash
python daily_checkin.py                  # check in to all due targets
python daily_checkin.py --dry-run        # show which targets are due
python daily_checkin.py --only sabubu-lex --force   # ignore cooldown
```

Exit code is `1` when any target fails, so Task Scheduler retries can kick in.

## Scheduling (Windows)

Run `run_checkin.bat` from Task Scheduler once a day (output goes to
`checkin.log`).

## Running on a Linux VPS (cron)

Requires Python 3.11+ (Ubuntu 24.04 or Debian 12; the default Python 3.10 on
Ubuntu 22.04 is too old). Use a regular user with sudo, not root.

1. Install:

   ```bash
   sudo apt update && sudo apt install -y git python3-venv cron
   cd ~
   git clone https://github.com/hUstbit37/tele-auto-click.git
   cd tele-auto-click
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```

   Chromium is only needed if a `webapp` target is enabled (see below).

2. Copy `.env` and, to keep current cooldowns, `state.json` from the old machine:

   ```bash
   scp .env state.json USER@VPS_IP:~/tele-auto-click/
   ```

   Do not copy `telegram_session.session`: using one session from two IPs can
   make Telegram revoke it. The file grants full access to the account, so never
   share or commit it.

3. Log in once (interactive: login code, plus the 2FA password if set):

   ```bash
   .venv/bin/python list_chats.py
   chmod 600 .env telegram_session.session
   .venv/bin/python daily_checkin.py --dry-run
   ```

4. Set the timezone, then open the crontab as the same user (no `sudo`):

   ```bash
   sudo timedatectl set-timezone Asia/Ho_Chi_Minh
   sudo systemctl restart cron
   crontab -e
   ```

   Add:

   ```cron
   31,41,51 10 * * * /bin/bash $HOME/tele-auto-click/run_checkin.sh
   ```

   The 10:41 and 10:51 runs are retries: targets that already succeeded are
   skipped by their cooldown. Cron does not catch up on runs missed while the VPS
   is off; add later hours (e.g. `31 10,14,20 * * *`) to cover that.

5. Verify:

   ```bash
   bash ~/tele-auto-click/run_checkin.sh
   tail -n 20 ~/tele-auto-click/checkin.log
   ```

Once the VPS works, disable the schedule on the old machine. On Windows:
`Disable-ScheduledTask -TaskName "Telegram Daily Checkin"`.

To update: `git pull && .venv/bin/pip install -r requirements.txt`.

## Headless Mini App check-in (sabubu-lex)

`sabubu-lex` uses `action = "webapp"`. It sends `/checkin`, finds the
Mini App button in the bot reply, requests a signed launch URL through the
existing Telethon session, and opens it in headless Chromium. No separate
Telegram Web login is required. Install the browser using the same Python
environment and OS user that will run the scheduled job:

```bash
python -m pip install -r requirements.txt
python -m playwright install chromium
python daily_checkin.py --only sabubu-lex --force
```

On Linux VPS, use `python -m playwright install --with-deps chromium` to
install the required system libraries as well (may require sudo). Headless
mode does not require a desktop or display server. The existing Telethon
session must already be authorized; first-time Telegram login is interactive.

Options in `targets.toml`: `headless = true`, `browser_timeout = 120`
(seconds after page load), and `keywords = ["điểm danh"]` to select the button.
Set `headless = false` on a machine with a display to inspect the flow.
The signed launch URL is never logged or persisted by this action.

This runs the normal verification page; it does not bypass or solve challenges.
Some Mini Apps require the Telegram client's native bridge and may not work
in a standalone browser. A headless browser may also be challenged or rejected.
Only a new bot message (or an edited reply to this run) matching
`success_pattern` counts as success. Cloudflare's `Success` indicator does not.
If the app only confirms inside its UI, this conservative implementation times
out until a reliable app-specific confirmation is implemented. On failure the
cooldown stays unchanged and the process exits with code 1; avoid rapid retries.
The bot's `Điểm danh sau ...` cooldown button is reported as `skip`, with exit
code 0 if no other targets fail. It does not record a new successful check-in.
`--force` bypasses only the local cooldown, never the bot's own cooldown.

For read-only button diagnostics, run `python inspect_checkin.py`. This prints
recent button types and URL hosts/query key names, without sending messages or
printing signed URLs.

Run offline checks with `python -m unittest discover -s tests`.
