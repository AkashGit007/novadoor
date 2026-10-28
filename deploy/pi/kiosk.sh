#!/usr/bin/env bash
# Opens the robot screen full-screen in Chromium (kiosk mode).
# The greeter must be running with `screen.enabled: true` (config/robot.yaml). Safe to run again.
#   bash deploy/pi/kiosk.sh
PORT="${ROBOT_SCREEN_PORT:-8765}"
URL="http://127.0.0.1:${PORT}"
BROWSER="$(command -v chromium-browser || command -v chromium || true)"
if [ -z "$BROWSER" ]; then echo "Chromium not found. Install it:  sudo apt install -y chromium-browser   (or: chromium)"; exit 1; fi
# wait up to 60 s for the greeter's screen server to answer
for i in $(seq 1 60); do
  if curl -fs "$URL/state" > /dev/null 2>&1; then break; fi
  sleep 1
done
exec "$BROWSER" --kiosk --noerrdialogs --disable-infobars --no-first-run --disable-session-crashed-bubble \
     --check-for-update-interval=31536000 "$URL"
