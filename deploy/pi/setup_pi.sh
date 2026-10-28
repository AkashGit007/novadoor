#!/usr/bin/env bash
# NovaDoor setup on a Raspberry Pi 5 (Raspberry Pi OS 64-bit).
# Run from the project folder, as your normal user (NOT root):   bash deploy/pi/setup_pi.sh
# Safe to run again.
set -euo pipefail
cd "$(dirname "$0")/../.."
DIR="$(pwd)"

if [ "$(id -u)" -eq 0 ]; then echo "Run this as your normal user, not root (it asks for sudo when needed)."; exit 1; fi
if [ "$(uname -m)" != "aarch64" ]; then echo "WARNING: this is not a 64-bit ARM system (uname -m = $(uname -m)). Use Raspberry Pi OS 64-bit."; fi

FREE_GB=$(df -BG --output=avail "$DIR" | tail -1 | tr -dc '0-9')
if [ "${FREE_GB:-0}" -lt 8 ]; then echo "WARNING: only ${FREE_GB} GB free. The setup (PyTorch, Docker images) needs about 8 GB."; fi

echo "== 1/6 System packages"
sudo apt-get update
sudo apt-get install -y python3-venv python3-pip libgl1 libglib2.0-0 v4l-utils
sudo usermod -aG video "$USER" || true      # needed to open a USB camera (already the case for the default user)

echo "== 2/6 Python environment (vision + backend tools)"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
# create_user.py / seed_employees.py run on the Pi itself and need these too:
.venv/bin/python -m pip install -r requirements-backend.txt
.venv/bin/python -m pip install -e . --no-deps

echo "== 3/6 Models"
mkdir -p models data
[ -f models/yolov8n.pt ] || (cd models && ../.venv/bin/python -c "from ultralytics import YOLO; YOLO('yolov8n.pt')")
.venv/bin/python scripts/download_models.py

echo "== 4/6 Secrets (.env)"
[ -f .env ] || cp .env.example .env
.venv/bin/python scripts/make_secrets.py

echo "== 5/6 Door service (installed, NOT started)"
sed -e "s|__USER__|$USER|g" -e "s|__DIR__|$DIR|g" deploy/pi/novadoor-door.service | sudo tee /etc/systemd/system/novadoor-door.service > /dev/null
sudo systemctl daemon-reload

echo "== 6/6 Docker (database + backend + dashboard) and clock"
if command -v docker > /dev/null 2>&1; then echo "Docker found: $(docker --version)"; else
  echo "Docker is NOT installed yet. Do step 6 of deploy/pi/README.md (curl -fsSL https://get.docker.com | sudo sh), then log out and in."; fi
if [ "$(timedatectl show -p NTPSynchronized --value 2>/dev/null || echo no)" = "yes" ]; then
  echo "Clock: synchronized. Now $(date)  (time zone: $(timedatectl show -p Timezone --value))"
else
  echo "WARNING: the clock is NOT synchronized. Event times come from this clock."
  echo "         Connect the network, wait a minute, and check:  timedatectl"
fi

cat <<MSG

Done. Next (see deploy/pi/README.md, steps 6 to 12):
  6. Docker (if missing)       7. Check the camera       8. Benchmark
  9. Start database/backend    10. Calibrate the door    11. Enrol people    12. Start the door service
MSG
