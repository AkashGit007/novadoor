# NovaDoor: Project State (paste or upload this at the start of any new chat)

## START HERE (instructions for a Claude with no memory of earlier chats)
You are continuing a project already built over many sessions. This zip is the complete current code (phases 0-9).
1. Read this whole file, then `pyproject.toml`, `vision/config.py`, `contracts/events.py`, `scripts/` (names only) before changing anything.
2. Build on the real files. Do not rewrite interfaces: event format, vision/face/base.py, Gallery, employee-code convention, API routes.
3. Every change ships with tests; run the full suite (expect ~427 passed, 80 skipped without PostgreSQL; PostgreSQL run not repeated after R6/10b) before delivering.
4. Deliver changes as a zip containing ONLY changed/new files (paths with forward slashes), plus steps the user can paste into PowerShell one block at a time. Always say what is untested.
5. The user types in capitals and is not a programmer: keep instructions exact, short, copy-pasteable. Windows + PowerShell + VS Code. They have NO camera yet: everything is tested from video files/photos. Never ask for .env contents or biometric data (data/ is excluded from shares).
6. Ask for consent confirmation before any enrollment advice; biometric data (DPDP Act 2023).
7. Do NOT use `unzip` on zips the user made with Compress-Archive (backslash paths): extract with Python and replace "\\" with "/".
8. To get the user's current state: ask for a zip made with the PowerShell block that copies the project minus .venv/.git/data/models/.env and writes STATUS_REPORT.txt (file tree + pytest tail).

## Immediate next steps (in this order)
STATE ON 22 OCT 2026: door calibrated on a real clip and WORKS (config/door.yaml; 19 events in data/events.jsonl); backend + dashboard run on the laptop (port 8000); varied greetings + robot screen + on-screen typing all WORK on the laptop (Windows voice, typed answers); the demo the user confirmed covered greetings + screen. The on-screen TYPING BOX (R4b) was added afterwards and is covered by automated tests only: nobody has seen it in a browser yet. Tests: 403 passed/80 skipped (no DB); 481 passed/2 skipped with PostgreSQL 16; migrations 0001+0002 up/down/up clean; `npm run build` OK (all checked in a Linux sandbox).
USER GOAL: a ROBOT FIXED AT THE ENTRANCE (Raspberry Pi 5 brain, camera, mic, speaker, screen) that takes attendance, greets staff in a different meaningful way every time, tells them hours worked, and logs everything. Deadlines are tight: be decisive, short, copy-pasteable.
OWNER DECISIONS (made by Claude to unblock, user may change): visitor records kept 90 days (scripts/purge_visitors.py --days 90, NOT scheduled yet); marking visitors attended stays ADMIN-only.
1. Pi 5 hardware test (BIGGEST RISK, nothing audio/screen has run on real hardware): follow deploy/pi/PI_ROBOT_QUICKSTART.md steps 1-4. Ask for: output of `aplay -l`, `arecord -l`, camera type (USB webcam / RTSP; Pi Camera Module NOT supported), screen (HDMI, touch?), Pi OS version, how the Pi is reached, deadline.
2. Door camera on the Pi: redo scripts/calibrate_door.py with the camera at its real mounting (current door.yaml came from a laptop clip, frame 576x1024).
3. R2b remaining: Piper natural voice is now READY IN CODE (scripts/download_piper_voice.py, espeak fallback, speaker.audio_device; quickstart step 3b) but UNTRIED on a real Pi; the visitor purge has systemd timer files in deploy/pi (not yet enabled on a real Pi). (Host notify = R5, DONE; not tried with a real Slack/Teams/Discord webhook. The dashboard DOES have a new-visitor banner + optional chime: frontend/src/VisitorAlert.tsx.)
4. Phase 10: HTTPS reverse proxy, security review, off-machine backup copies (backups themselves are DONE: 10c). Embedding encryption is DONE (10b): user must run make_secrets.py then encrypt_enrollment.py --yes, and store a copy of FACE_DATA_KEY safely.
5. Employee consent form + entrance privacy notice: DRAFTED as two Claude Docs in chat on 22 Oct 2026 (placeholders in [BRACKETS]; owner must fill them, get a lawyer to read them, and offer a real alternative attendance method). DPDP notice/consent duties start ~13 May 2027. Hindi translation not yet done.
6. Docker build still UNTESTED (user has Docker Desktop; command: docker compose -f docker/docker-compose.yml --profile app build api). .dockerignore contracts/ bug is FIXED.
7. Known gaps: dashboard not yet clicked through by the author; Pi camera module unsupported; robot "hours today" counts time since the robot SAW the arrival (restart-safe via data/greeter_state.json, but a missed IN means no hours are quoted, by design).

## Decisions made
- Face stack: YuNet detector + SFace embedder (OpenCV ONNX models; downloaded by scripts/download_models.py). NOT InsightFace. Behind interfaces (vision/face/base.py).
- Person detector: Ultralytics YOLO (AGPL-3.0: licence decision needed before real company deployment).
- Tracker: own ByteTrack-style (vision/tracking). Track ID is never the identity; identity = k-of-n face votes per track (vision/identity/manager.py), two tracks can't claim one employee.
- Vision worker never touches the DB; it writes events (later: HTTP + disk outbox) to the backend.
- Backend: PostgreSQL 16 + SQLAlchemy 2 (SYNC, not async: simpler, ample for ~50 people) + Alembic. Timezone Asia/Kolkata. No night shifts (ALLOW_OVERNIGHT=false). ~50 employees, 1 door.
- Employee CODE (e.g. EMP0042) is the join key between enrollment (data/enrollment/<CODE>/) and the database. Events carry codes, not DB ids.
- Attendance is DERIVED: after each event the whole employee-day is recomputed from stored events (late/out-of-order events resolve correctly). Per-employee row lock (SELECT FOR UPDATE on employee_presence) serialises concurrent events. event_uid unique = idempotent retries. UNIQUE(employee_id, attendance_date).
- Unclosed past day => NEEDS_REVIEW, counted 0 s, no invented exit. Duplicate IN / OUT-without-IN => stored, flagged anomalous. Running day => IN_PROGRESS counted to now.
- API: sync endpoints; routes under /api (users) and /internal (camera, service key). Sender delivery rules: 2xx delete; 400/413/422 dead-letter; network/5xx/408/429/401/403/404 retry with backoff (401/403/404 are OUR misconfiguration, never dead-lettered). Camera events are idempotent on event_uid.
- DB port on the user's PC is 5433 (5432 was taken by another Postgres).
- Secrets: JWT_SECRET and SERVICE_API_KEY in .env (scripts/make_secrets.py); the API refuses to start without strong ones.
- Biometric data: consent first (DPDP Act 2023); data/enrollment/ never in git; embeddings to be AES-GCM encrypted in DB (Phase 6).

## Phases
| Phase | Status | Contents |
|---|---|---|
| 0 | done | contracts/events.py, config, logging, FileCamera |
| 1 | done | cameras (webcam/rtsp/file), YOLO person detection |
| 2 | done | tracking (vision/tracking), run_tracking.py |
| 3 | done | vision/face, vision/recognition, vision/identity, enroll_cli, run_recognition, calibrate_thresholds |
| 4 | done | vision/door (geometry, crossing, resolver), calibrate_door, record_clip, run_door -> data/events.jsonl |
| 5 | done | backend/app (models, session, services), Alembic, docker compose Postgres, seed_employees, ingest_events, attendance_report |
| 6 | done | FastAPI backend (backend/app/api, main.py): JWT+argon2 login with ADMIN/VIEWER roles, employees, attendance, dashboard summary, presence, events, admin manual corrections (audited), unknown-event review, SSE /api/live, /internal ingest (X-Service-Key). Camera side: vision/transport (SQLite outbox + retrying HTTP sender) wired into run_door.py via --backend-url |
| 6.5 | done | enrollment from video/photo folder + `--append` (vision/recognition/enrollment.py, scripts/enroll_cli.py); fake-event simulator (vision/simulation, scripts/simulate_events.py) |
| 7 | done (lean v1) | frontend/: React 18 + TypeScript + Vite dashboard. Tabs: Today (summary cards + attendance table by date, 30 s refresh), People (search, rename, activate/deactivate, add record: ADMIN), Live (fetch-based SSE), Review (unknown events + audited manual IN/OUT correction: ADMIN). Dev: `cd frontend; npm install; npm run dev` (:5173, proxies /api to :8000). Prod: `npm run build`, then backend serves frontend/dist at / (backend/app/main.py) |
| 7.1 | done (unbuilt) | frontend/src/Detail.tsx, hooks.ts; api.ts CSV helpers; Today + People link to History |
| 7.3 | done (unbuilt) | frontend/src/Report.tsx: all-employee date-range report (Report tab), summary + daily CSV; frontend only, stub type-check only |
| 8 | done (UNBUILT: author had no Docker) | docker/Dockerfile.backend (node build stage + python:3.12-slim, serves dashboard), docker-compose.yml `api` service under `--profile app`, .dockerignore. Camera worker stays on the host (webcam/RTSP), posts to BACKEND_URL=http://127.0.0.1:8000 |
| 7.2 | done (tests unrun by author) | scripts/rename_employee.py, employee_service.rename_employee |
| 10a | done (docker part untested on real DB) | scripts/backup_db.py (pg_dump -Fc via `docker exec novadoor-db`, validation, keep-newest-N pruning, restore with --yes + automatic safety backup); tests/test_backup.py. Still TODO in Phase 10: retention/purge jobs, embedding encryption, HTTPS proxy, security review, scheduled backups |
| 9 | done (UNTESTED ON A PI: author had none) | scripts/benchmark.py + vision/pipeline/benchmarking.py (stdlib helpers, unit-tested), scripts/export_yolo.py (ncnn/onnx), yolo_detector accepts a model FOLDER, deploy/pi/{setup_pi.sh,novadoor-door.service,README.md}. Pi camera module (Picamera2) NOT implemented: use USB webcam/RTSP. Door unit installed but not enabled until door.yaml exists |
| 9b | done (Pi untested) | scripts/pi_capture.py (headless snapshot + clip, light check), vision/pipeline/capture.py, webcam MJPG/V4L2 on Linux, export_yolo uses config image_size, setup_pi.sh installs requirements-backend + v4l-utils + clock check, deploy/pi/README.md rewritten (12 steps) |
| R1 | done (tested with fakes only) | robot/ package + scripts/run_greeter.py: follows data/events.jsonl; greets known people by name (IN/OUT), asks unknown visitors name + purpose (Vosk offline STT, espeak-ng/Piper TTS), writes data/visitors.jsonl; config/robot.yaml; deploy/pi/ROBOT.md; systemd USER unit novadoor-greeter. Robot is FIXED at the entrance, Pi is its brain, it has mic + speaker + screen |
| R2a | done (backend/robot/frontend written, NOT run end to end by the author: no Postgres/pytest/npm in the sandbox) | visitors table (Alembic 0002) + `VisitorIn` contract + POST /internal/visitors (service key, idempotent on visit_uid, SSE type `visitor`) + GET /api/visitors (?date=&attended=), GET /api/visitors/waiting, PATCH /api/visitors/{id} {attended} (ADMIN, audited without visitor text); robot: Greeter `notify` hook, run_greeter `--backend-url`/BACKEND_URL via EventSender.submit_visitor + separate outbox data/robot_outbox.db; scripts/ingest_visitors.py backfill; dashboard Visitors tab (Waiting/Attended/All, date, live refresh) + waiting badge + Live tab shows visitors; tests/test_visitors.py, tests/test_visitor_delivery.py |
| R2c | done (NOT run by the author) | scripts/purge_visitors.py --days N [--yes] (dry run by default; no default for N: owner must choose retention) deletes from the visitors table (audited, count only) and data/visitors.jsonl (VisitorLog.purge_older_than); tests/test_visitor_retention.py. Docker fix: docker/Dockerfile.backend now copies contracts/, .dockerignore no longer excludes it (image still UNBUILT) |
| R2b | todo | notify the host; Piper voice; schedule the purge (N=90 chosen) |
| R3 | done, tested with fakes + laptop demo | robot/smalltalk.py `Composer`: varied greetings from shuffled per-person bags (never the same line twice in a row); contexts: first arrival / early (<8h) / Monday / Friday / back after break; on OUT: hours INSIDE today (breaks outside not counted; duplicate IN ignored; quoted only if the IN was seen), long day (>=9.5h) / short / Friday weekend wish; NEVER mentions lateness (shaming); hours rounded to 5 min; state persisted in data/greeter_state.json (no biometric data). Greeter(composer=...) optional (None = old fixed sentences, old tests unchanged); hours use the EVENT time, so --replay works. config/robot.yaml `greetings:` {varied, mention_hours, early_before_hour, state_path}. tests/test_smalltalk.py |
| R4 | done (screen + greetings laptop-verified by the user; typing box R4b: tests only, not yet seen in a browser) | robot/screen.py: ScreenSpeaker (publishes every sentence to data/robot_screen.json before speaking), stdlib HTTP server on 127.0.0.1:8765 (page + /state + POST /answer), idle clock screen, text inserted with textContent only (no HTML injection), ScreenListener = microphone AND typing box on the screen, first answer wins, typing window 20 s, works if the mic/vosk is broken, POST /answer only accepted while the robot is asking (409 otherwise), 80 chars max. config `screen:` {enabled, port, title, show_for_s, state_path, typed_window_s}. scripts/send_demo_event.py CODE IN|OUT [--ago-hours N] appends a NOW event to data/events.jsonl for camera-less demos. tests/test_screen.py |
| R5 | done, tested (467+ incl. PostgreSQL) | HOST NOTIFY: backend/app/services/notifier.py + HOST_NOTIFY_WEBHOOK_URL (.env, https only, optional; Settings.host_notify_webhook_url; invalid URL stops startup). On a NEW visitor with a host, POST {text, content} (Slack/Teams/Discord keys) in a daemon thread, 5 s timeout, redirects refused, failures logged only, duplicates (robot retries) never re-notify. Robot: config `host_notified: true` (only then phrases.closing says "I am letting <host> know that you are here"; default false = no promise). The host is a spoken NAME, not an account: message goes to a shared channel. Privacy: sends visitor name/purpose to the chat service. tests/test_host_notify.py (14). Doc: deploy/pi/ROBOT.md section D |
| Pi pack | written, UNTESTED on a Pi | config/robot.pi.yaml (espeak + vosk + screen), deploy/pi/kiosk.sh (Chromium kiosk -> robot screen; autostart differs by Pi OS: labwc vs X11), deploy/pi/PI_ROBOT_QUICKSTART.md. Pi 5 has NO headphone jack: recommend a USB speakerphone (mic+speaker, echo cancel) |
| R6 | done (browser + real scheduler NOT yet confirmed by the user) | dashboard VisitorAlert (frontend/src/VisitorAlert.tsx): banner on every tab on a live `visitor` event, optional chime (Sound toggle, localStorage), waiting badge refreshes at once. Visitor purge scheduled: deploy/windows/schedule_purge.ps1 (Task Scheduler, daily 03:00, 90 days) + deploy/pi/novadoor-purge.{service,timer}; ROBOT.md section E. tests/test_deploy_files.py |
| 10b | done (not yet run by the user on real data) | FACE TEMPLATES ENCRYPTED AT REST. FINDING: the DB table face_embeddings is UNUSED; real templates are files data/enrollment/<CODE>/embeddings.npy. vision/recognition/crypto.py (AES-GCM, key FACE_DATA_KEY in .env, employee code bound as AAD), Gallery.save_employee/load use it when the key is set (embeddings.enc; no plaintext copy left; refuses to downgrade; WRONG/MISSING KEY RAISES FaceKeyError instead of an empty gallery), scripts/encrypt_enrollment.py (dry run default, --yes verifies by decrypting before wiping the .npy), make_secrets.py creates FACE_DATA_KEY (never overwrites). cryptography added to requirements.txt/pyproject. The Pi needs the SAME key in its .env. LOSE THE KEY = re-enrol everyone. tests/test_face_crypto.py (12); conftest removes FACE_DATA_KEY from the test environment |
| 10c | done (NOT run by the user) | scripts/backup_faces.py (zip of data/enrollment, REFUSES if any template is plaintext, keep newest 14, --list, --restore --yes with the old folder kept aside, zip-slip check; the key is NOT in the backup), deploy/windows/schedule_backups.ps1 (daily tasks: DB 02:30, faces 02:40), deploy/pi/novadoor-faces-backup.{service,timer}, ROBOT.md section F. tests/test_backup_faces.py |
| 10 | partly | Still TODO: HTTPS reverse proxy, security review, copying backups OFF the machine (manual today) |

## Robot (R1) facts
- Greeter is separate from run_door.py and only READS data/events.jsonl (tail; old lines are not replayed). Door/attendance code is unchanged.
- Names: config/robot.yaml spoken_names > data/enrollment/<CODE>/meta.json spoken_name > name.
- Hardware assumptions: USB/robot mic + speaker on the Pi via ALSA (arecord/aplay/espeak-ng). Untested on hardware. User's Pi is reached by screen+keyboard (no SSH: .local name failed on a phone hotspot, 172.20.10.x).

## Event format (vision -> backend)
vision DoorEvent (data/events.jsonl line): event_uid, direction IN|OUT, occurred_at (epoch s), camera_id, track_id, employee_code|null, confidence, resolved_after_s, reason.
contracts/events.py: MovementEventIn(event_uid, employee_code, event_type, occurred_at tz-aware, camera_id, track_id, confidence 0..1), UnknownEventIn(event_uid, occurred_at, camera_id, direction?, confidence).

## Daily commands
- Postgres up:   docker compose -f docker/docker-compose.yml up -d
- Migrate:       .\.venv\Scripts\python.exe -m alembic upgrade head
- Employees:     scripts\seed_employees.py --from-enrollment   |  --list
- Door events:   scripts\run_door.py   -> data\events.jsonl
- Secrets:       scripts\make_secrets.py   (once)   |   scripts\create_user.py --username admin --role ADMIN
- Backend:       scripts\run_backend.py   -> http://127.0.0.1:8000/docs
- Door -> API:   scripts\run_door.py --backend-url http://127.0.0.1:8000   (events also kept in data\outbox.db until confirmed)
- Load events:   scripts\ingest_events.py   (file-based fallback)
- Report:        scripts\attendance_report.py [--date YYYY-MM-DD] [--events] [--rebuild]
- Tests:         .\.venv\Scripts\python.exe -m pytest -v   (set TEST_DATABASE_URL to also run the PostgreSQL tests; that DB is WIPED)

## Parked (do last)
1. Tracker ID instability tuning (needs the user's symptom + FPS + log lines).
2. `processed` frame-counter fix still missing in scripts/run_tracking.py and run_detection.py (already in run_door/run_recognition).
3. Two cameras: per-camera emit_directions + one door file per camera (today a single config/door.yaml).
4. Final threshold calibration (calibrate_thresholds.py) with the camera mounted at the real door; pilot of 3-5 consenting volunteers incl. one deliberately not enrolled.
5. YOLO / model licence decision before production (Ultralytics is AGPL-3.0).
6. Liveness / anti-spoofing (none in MVP; do not use for security/access control).
7. Pi 5 benchmarks and optimisation (Phase 9).
8. Encryption of embeddings at rest + enrollment through the API/browser (enrollment is still the CLI), retention/purge jobs (Phase 10).
9. User management API (users are created with scripts/create_user.py only); password change; refresh tokens.
10. Backend not yet in Docker (Phase 8); no HTTPS (put a reverse proxy in front before exposing beyond localhost).
11. Per-camera table linkage (movement_events.camera_id is a plain string today; cameras table exists but is unused).
12. Door not yet calibrated: config/door.yaml does not exist on the user's machine; run_door.py cannot run until scripts/calibrate_door.py is done (needs a clip or camera).
13. Enrollment from media is untested with REAL models/footage (tests use fakes). First real run: use --dry-run and read the summary.
14. Test warning: starlette TestClient + httpx is deprecated (pip install httpx2 later, or ignore).

## Done since Phase 6 (was parked)
- 6.6: first real clip had faces flagged as "several" in all 63 frames -> added dominant-face rule (--dominant-ratio, default 2.5; 0 = strict) and scripts/inspect_clip.py (annotated debug frame); missing-file now a one-line error.
- enroll_cli.py --append, --from-video, --from-photos, --dry-run (diverse-sample selection, lookalike check kept).
- simulate_events.py demo generator (camera_id "simulator", codes SIM001..; --purge --yes removes all of it).

## Facts about the user's setup (from novadoor_share.zip, 17 Oct 2026)
- Python 3.13.5 in .venv on Windows (project folder on OneDrive Desktop: watch for sync locks on data/ and .venv).
- Tests: 206 passed, 52 skipped (PostgreSQL ones), 1 warning, without TEST_DATABASE_URL.
- Owner/E001 = Akash Dhamecha. First real-face enrollment from a video clip WORKED: 49 usable faces from the clip, 15 varied samples selected, mean self-similarity 0.58, E001 total 30 samples after --append; run_recognition recognised him. Only E001 enrolled so far. No data/events.jsonl, no config/door.yaml. config/camera_config.yaml holds only camera/detection/tracking; face/quality/recognition/identity/door use defaults from vision/config.py.
- Employee codes in real use: E001 style (not EMP0042). No physical camera available: enrollment and testing come from video files / photos.
- The share zip was made with Compress-Archive (backslash paths); extract with Python, not `unzip`.

## Facts about the user's setup (22 Oct 2026, from NovaDoor_Context_2026-10-22.zip + chat)
- Windows 11 laptop, Python 3.13.5 venv, project on OneDrive Desktop. Owner/E001 = Akash Dhamecha (robot speaks "Akash" via spoken_names). Pytest on their laptop: 382 passed + 1 failure caused by a laptop robot.yaml (fixed in tests/test_robot.py: listener engine may be vosk OR typed).
- config/robot.yaml on the laptop = LAPTOP TEST settings (speaker windows, listener typed, screen on). The Pi uses config/robot.pi.yaml copied over robot.yaml.
- The laptop has no espeak-ng / vosk (expected); Windows voice + typed answers work. Robot survives speech failures by design.
- User wants to install everything in a robot with Raspberry Pi 5, speaker, mic, screen, camera. Hardware details (camera type, audio devices, screen, OS) NOT yet given.
- The user pastes shell output into the chat: read it for the real error. Say plainly when something is untested.

## Latest session notes (22 Oct 2026, afternoon)
- Host notify (R5) setup in progress on the user's side: Slack workspace "Novadoor", app "Novadoor Robo", channel #all-novadoor. The user pasted a webhook URL into the chat by mistake: told to DELETE it and create a new one, saved ONLY in .env as HOST_NOTIFY_WEBHOOK_URL. Never ask for or repeat webhook URLs/secrets; test by reading them from .env in PowerShell.
- The user's backend start failed with WinError 10048 (port 8000 already used by an older backend/Docker api): an old backend does NOT see new .env values, so it must be stopped first (Get-NetTCPConnection -LocalPort 8000; Stop-Process, or `docker compose ... --profile app stop api`).
- Not yet confirmed by the user: Slack test message, robot -> backend -> Slack end to end, the on-screen typing box in a browser, anything on the Raspberry Pi 5.
- Context zips: v3 was the previous one; this one (v4) adds only these notes.

## Session notes (22 Oct 2026, evening)
- User ran the visitor flow in the browser: 3 visitors listed as Waiting, Sound on, /api/live 200. The user CONFIRMED the banner/chime worked. Host column was empty (no host said).
- Done this session: R6 (banner + purge scheduling), 10b (encryption), consent form + entrance notice drafted. Context zip v4 + zip of changed files delivered.
- Still waiting for the user: Pi 5 details (aplay -l, arecord -l, camera type, screen, OS, access, deadline); Slack test; whether the banner/chime worked.
- NEXT: after applying 10b the user must (1) python scripts/make_secrets.py (adds FACE_DATA_KEY only), copy it somewhere safe, (2) copy data/enrollment as a safety copy, (3) scripts/encrypt_enrollment.py (dry run) then --yes, (4) restart run_door/run_recognition and check E001 is still recognised.
