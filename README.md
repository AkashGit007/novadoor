# Novadoor

Office attendance and door-greeter system built on computer vision. A camera at the door recognises employees, records entries and exits, and a robot greeter welcomes people and handles visitors. A web dashboard shows live attendance and reports.

## Features

- **Person detection and tracking:** YOLOv8 detection with ByteTrack tracking
- **Face recognition:** YuNet face detection and SFace recognition, with face-quality checks
- **Door crossing logic:** turns tracks into entry and exit events
- **Attendance rules and reports:** daily status per employee, exportable reports
- **Encrypted face enrollment:** face embeddings are stored encrypted at rest
- **Visitor handling:** the robot asks visitors their purpose and logs them, with automatic retention and purge
- **Robot greeter:** speech recognition (Vosk), text-to-speech (Piper), small talk, on-screen display
- **Web dashboard:** React and TypeScript, with live events, employee detail, visitors, and reports
- **Reliable delivery:** events queue in a local outbox and are sent to the backend with retries
- **Backups:** scripts and schedulers for database and face-data backups
- **Deployment:** Docker for the backend, systemd services for the Raspberry Pi

## Architecture

```
Camera -> detection -> tracking -> face recognition -> door events
                                                          |
                                         local outbox (SQLite, retried)
                                                          |
                                                          v
Robot greeter (Pi) <---- Backend API + database ----> Dashboard (React)
```

## Project structure

```
backend/      API, database models, migrations (Alembic), services, security
vision/       camera, detection, tracking, face recognition, door logic, transport
robot/        greeter, dialogue, listener, speaker, visitor flow
frontend/     React + Vite dashboard
contracts/    shared event schemas
scripts/      run, enroll, calibrate, backup, and maintenance scripts
config/       camera, door, and robot configuration (YAML)
deploy/       Raspberry Pi services and Windows scheduled tasks
docker/       Dockerfile and docker-compose for the backend
tests/        pytest test suite
```

## Getting started (Windows)

### Prerequisites

- Python 3.10 or newer
- Node.js 18 or newer (for the dashboard)
- Docker Desktop (optional, for the backend and database)
- A camera or a video file for testing

### 1. Install

```powershell
git clone https://github.com/AkashGit007/novadoor.git
cd novadoor

python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -r requirements-backend.txt
```

Or run the helper script: `.\setup.ps1`

### 2. Configure

```powershell
Copy-Item .env.example .env
python scripts/make_secrets.py
```

Edit `.env` and set your own values. Never commit `.env`.

### 3. Download models

```powershell
python scripts/download_models.py
```

For the robot's voice and speech recognition:

```powershell
pip install -r requirements-robot.txt
python scripts/download_piper_voice.py
python scripts/download_vosk_model.py
```

### 4. Start the backend

```powershell
docker compose -f docker/docker-compose.yml up -d
alembic upgrade head
python scripts/create_user.py
python scripts/seed_employees.py
python scripts/run_backend.py
```

### 5. Start the dashboard

```powershell
cd frontend
npm install
npm run dev
```

### 6. Enroll people and run the door system

```powershell
python scripts/enroll_cli.py
python scripts/calibrate_door.py
python scripts/run_door.py
python scripts/run_greeter.py
```

No hardware? Generate fake events:

```powershell
python scripts/simulate_events.py
```

A full demo is available with `.\demo.ps1`.

## Raspberry Pi deployment

See `deploy/pi/PI_ROBOT_QUICKSTART.md` and `deploy/pi/README.md`. The Pi runs the door, greeter, backup, and purge services through systemd.

## Testing

```powershell
pytest
```

## Privacy and data protection

Novadoor handles biometric and personal data, so please treat it carefully:

- **Get consent** from every person whose face is enrolled, and tell visitors they are being logged.
- Face embeddings are **encrypted at rest**. Keep your encryption key out of the repository and back it up separately.
- Visitor records are **purged automatically** after the retention period (`scripts/purge_visitors.py`).
- **Never commit** `data/`, `clips/`, backups, or `.env`. They are excluded by `.gitignore`.
- Follow applicable data-protection law (for India, the DPDP Act) when storing and processing this data.

## License

Private project. All rights reserved.
