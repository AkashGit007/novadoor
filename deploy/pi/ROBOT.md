# NovaDoor robot greeter

The robot stands at the entrance. The door camera and `run_door.py` work exactly as before; the greeter is a SEPARATE program that reads the events `run_door.py` writes (`data/events.jsonl`) and speaks:

- known person IN  -> "Good morning, Akash. Welcome!"   (OUT -> "Goodbye, Akash. Have a great day.")
- unknown person IN -> asks name, then purpose of the visit, thanks them, and writes `data/visitors.jsonl`
- unknown person OUT -> silent

Rules built in: the same person is not greeted again within 2 minutes; old events (e.g. after a restart) are never spoken; the robot never listens while it speaks; a second unknown crossing during a conversation is treated as the same visitor.

STATUS: tested on a laptop with fake speaker/microphone (tests/test_robot.py). NOT yet tried on real speaker, microphone or Pi.
This guide assumes the Pi is the robot's brain and the robot's microphone, speaker and screen are plugged into the Pi.

## A. Try it on your laptop first (no hardware)
(PC, PowerShell, in the novadoor folder)
```powershell
@'
{"event_uid":"t1","direction":"IN","occurred_at":0,"camera_id":"c","employee_code":"E001"}
{"event_uid":"t2","direction":"IN","occurred_at":0,"camera_id":"c","employee_code":null}
'@ | Set-Content -Encoding ascii data\test_events.jsonl
.\.venv\Scripts\python.exe scripts\run_greeter.py --speaker console --listener typed --replay data\test_events.jsonl
```
The robot's lines appear as `ROBOT: ...`, but `--speaker console` only PRINTS them. To also HEAR them on your laptop use Windows' own voice: replace `--speaker console` with `--speaker windows`. For the unknown visitor you type the answers after `YOU >`. Ctrl+C to stop. `data\visitors.jsonl` now holds the visitor.

## B. On the Pi (after the door system works)
1. Packages:
```bash
sudo apt install -y espeak-ng alsa-utils
.venv/bin/python -m pip install -r requirements-robot.txt
.venv/bin/python scripts/download_vosk_model.py
```
2. Speaker and microphone. Plug them in, then:
```bash
aplay -l          # speakers
arecord -l        # microphones
.venv/bin/python scripts/run_greeter.py --test-speaker
.venv/bin/python scripts/run_greeter.py --test-mic
```
`--test-mic` asks you to speak and prints what it understood. If it hears nothing: check `arecord -l`, raise the microphone volume with `alsamixer` (F4), and if needed set `listener.mic_device` in `config/robot.yaml` (see `arecord -L`).
3. How to SAY names: if a name sounds wrong, add it to `config/robot.yaml` under `spoken_names` (e.g. `E001: "Aakash"`).
4. Run it by hand first (the door worker must be running or you can replay events):
```bash
.venv/bin/python scripts/run_greeter.py
```
Walk through the door.
5. Start it automatically (a USER service, because it needs your login's audio):
```bash
mkdir -p ~/.config/systemd/user
sed -e "s|__DIR__|$PWD|g" deploy/pi/novadoor-greeter.service > ~/.config/systemd/user/novadoor-greeter.service
systemctl --user daemon-reload
systemctl --user enable --now novadoor-greeter
sudo loginctl enable-linger $USER
journalctl --user -u novadoor-greeter -f
```

## C. Show visitors on the dashboard
The robot still writes `data/visitors.jsonl` first (that file is the safety net). If a backend address is known it ALSO queues each visitor in its own crash-safe queue (`data/robot_outbox.db`) and sends it to the backend, retrying until the backend confirms. Staff see it in the dashboard's **Visitors** tab and an admin marks it **Attended**.
1. In `.env` (same file the door worker uses): `BACKEND_URL=http://127.0.0.1:8000` and `SERVICE_API_KEY=...` (from `scripts/make_secrets.py`).
2. Once, create the table: `python -m alembic upgrade head`
3. Run the greeter as before: `python scripts/run_greeter.py`  (or `--backend-url http://...`).
4. Visitors recorded earlier, or while the backend was unreachable and the queue was lost: `python scripts/ingest_visitors.py` (safe to repeat).
A `--replay` test run does NOT send anything unless you pass `--backend-url` on the command line.

## Privacy (India, DPDP Act 2023)
- Put up a visible notice at the entrance: the robot recognises faces of enrolled staff, and asks visitors their name and purpose, which are written down.
- Only the TEXT of the answers is stored (`data/visitors.jsonl`, readable by the owner only). No audio and no visitor face images are stored.
- Decide how long visitor records are kept, and delete them after that (use `python scripts/purge_visitors.py --days N`, dry run first, then add `--yes`). Visitors now live in TWO places: `data/visitors.jsonl` and the database table `visitors`.
- Staff must still consent before their faces are enrolled.

## Known limits
- An "UNKNOWN" can also be an enrolled employee the camera failed to recognise: that is why the robot says "I don't think we have met" and never "unknown person".
- Speech recognition makes mistakes with accents and noise. The robot asks once more, then sends the person to reception.
- Visitors show up in the dashboard's Visitors tab with a banner (and an optional chime: press the Sound button once) on every tab. The host is notified in chat only if section D is set up.
- espeak-ng sounds robotic. For a more natural voice follow step 3b of `PI_ROBOT_QUICKSTART.md` (Piper; `scripts/download_piper_voice.py` fetches the voice). If Piper fails the robot falls back to espeak-ng.

## D. Telling the host (optional)
When a visitor says who they came to meet, the backend can post a message to a chat channel (Slack, Microsoft Teams or Discord incoming webhook).
1. Create an incoming webhook in your chat app. It gives an `https://...` address. Treat it like a password.
2. In `.env` (backend machine) add: `HOST_NOTIFY_WEBHOOK_URL=https://...` and restart the backend. The backend refuses to start if the address is not https.
3. In `config/robot.yaml` add `host_notified: true`. Only then does the robot say "I am letting <host> know that you are here". Leave it false if you did not do step 2: the robot never promises what does not happen.
4. Test: `python scripts/send_demo_event.py UNKNOWN IN`, answer "Ravi Kumar", then "I am here to meet Priya Sharma". The message appears in the channel.
Privacy: the visitor's name, purpose and the host's name are sent to that chat service. Use only a service your company already approves and mention it in the entrance notice. The message is sent once per visitor, in the background; if the chat service is down, the visitor is still stored and shown in the dashboard.
The host is a spoken NAME, not a user account: the message goes to the channel, not to one person's phone. Put the receptionist or a shared channel there.

## E. Delete old visitor records automatically (90 days)
Do this on the machine that holds the database and `data/visitors.jsonl`.
- Windows laptop (project folder in PowerShell, once): `powershell -ExecutionPolicy Bypass -File deploy\windows\schedule_purge.ps1`  then test: `Start-ScheduledTask -TaskName 'NovaDoor visitor purge'`. The database (`docker compose -f docker/docker-compose.yml up -d`) must be running at 03:00; if the laptop was off, it runs when it is next on.
- Raspberry Pi (user timer, once; replace the path if the project is not in ~/novadoor):
  `mkdir -p ~/.config/systemd/user && for f in novadoor-purge.service novadoor-purge.timer; do sed "s#__DIR__#$HOME/novadoor#g" deploy/pi/$f > ~/.config/systemd/user/$f; done`
  `systemctl --user daemon-reload && systemctl --user enable --now novadoor-purge.timer && systemctl --user list-timers | grep purge`
- Different retention? Change 90 in the script call (`-Days 60` on Windows, or the `--days` value in the .service file). Always do a dry run first: `python scripts/purge_visitors.py --days 90`.

## F. Backups (database and enrolled faces)
- Windows laptop (project folder, once): `powershell -ExecutionPolicy Bypass -File deploy\windows\schedule_backups.ps1`, then test each task with `Start-ScheduledTask -TaskName 'NovaDoor database backup'` and `'NovaDoor faces backup'` and look in `data\backups`.
- The faces backup needs the templates ENCRYPTED first (`python scripts/encrypt_enrollment.py --yes`); it refuses to copy plain ones. The backup does NOT contain `FACE_DATA_KEY`: keep that key in a password manager, or the backup is useless.
- Raspberry Pi (it holds the faces if the door runs there): same steps as section E with `novadoor-faces-backup.service` and `.timer`. The database backup runs only where Docker/PostgreSQL runs.
- Backups sit on the same disk: copy `data/backups` to another disk or computer regularly (a USB drive is enough).
- Restore: `python scripts/backup_faces.py --list`, then `python scripts/backup_faces.py --restore data/backups/faces_<time>.zip --yes` (the old folder is kept aside). Database: see `scripts/backup_db.py --restore`.
