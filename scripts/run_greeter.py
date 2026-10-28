"""The robot at the entrance: greets people by name and talks to unknown visitors.

    python scripts/run_greeter.py                       # follows data/events.jsonl (written by run_door.py)
    python scripts/run_greeter.py --backend-url http://127.0.0.1:8000    # also send visitors to the dashboard (BACKEND_URL in .env works too)
    python scripts/run_greeter.py --test-speaker        # say a sample sentence (checks speaker + voice)
    python scripts/run_greeter.py --test-mic            # listen once and print what it understood
    python scripts/run_greeter.py --speaker windows --listener typed --replay data/events.jsonl    # laptop test: Windows voice + keyboard

Settings: config/robot.yaml (optional). See deploy/pi/ROBOT.md.
"""
from __future__ import annotations

import argparse
import logging
import os
import queue
import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

from robot import phrases  # noqa: E402
from robot.config import load_robot_config  # noqa: E402
from robot.dialogue import VisitorDialogue  # noqa: E402
from robot.greeter import Greeter  # noqa: E402
from robot.listener import create_listener  # noqa: E402
from robot.names import NameBook  # noqa: E402
from robot.screen import ScreenListener, ScreenSpeaker, StatePublisher, start_screen_server  # noqa: E402
from robot.smalltalk import Composer  # noqa: E402
from robot.speaker import create_speaker  # noqa: E402
from robot.tail import follow  # noqa: E402
from robot.visitors import VisitorLog  # noqa: E402

logger = logging.getLogger("run_greeter")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=None)
    ap.add_argument("--speaker", choices=["espeak", "piper", "windows", "console"], default=None)
    ap.add_argument("--listener", choices=["vosk", "typed"], default=None)
    ap.add_argument("--events", default=None, help="event file to follow (default: events_path in the config)")
    ap.add_argument("--replay", metavar="FILE", help="read this event file from the start, instead of waiting for new events")
    ap.add_argument("--backend-url", default=None, help="send visitors to the backend, e.g. http://127.0.0.1:8000 (default: BACKEND_URL in .env; omit to keep them in the local file only)")
    ap.add_argument("--outbox", default="data/robot_outbox.db", help="queue of visitors waiting for the backend (separate from the door's outbox)")
    ap.add_argument("--test-speaker", action="store_true")
    ap.add_argument("--test-mic", action="store_true")
    args = ap.parse_args()

    load_dotenv()
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_robot_config(args.config)
    if args.speaker:
        cfg.speaker.engine = args.speaker
    if args.listener:
        cfg.listener.engine = args.listener
    speaker = create_speaker(cfg.speaker)
    screen_pub = screen_answers = None
    if cfg.screen.enabled:                  # everything the robot says also appears on its screen
        try:
            answers: queue.Queue = queue.Queue()
            pub = StatePublisher(cfg.screen.state_path)
            start_screen_server(cfg.screen.state_path, cfg.screen.port, cfg.screen.title, cfg.screen.show_for_s, answers)
            screen_pub, screen_answers = pub, answers        # only set once the server really started
            speaker = ScreenSpeaker(speaker, pub)
        except OSError as e:                # port busy etc.: the robot must still greet people
            logger.error("SCREEN_NOT_STARTED %s (the robot keeps greeting, without the screen)", e)

    if args.test_speaker:
        speaker.say(phrases.welcome("Test", 9) + " If you can hear this, the speaker works.")
        return 0
    listener = create_listener(cfg.listener)
    if args.test_mic:
        speaker.say("Please say something after the beep.")
        print("Listening for", cfg.listener.answer_timeout_s, "seconds ...")
        heard = listener.listen(cfg.listener.answer_timeout_s)
        print(f"Heard: {heard!r}" if heard else "Heard nothing. Check the microphone (arecord -l) and the volume.")
        return 0 if heard else 1

    if screen_pub is not None and cfg.listener.engine != "typed":   # microphone + typing on the screen, first answer wins
        listener = ScreenListener(listener, screen_pub, screen_answers, cfg.screen.typed_window_s)
    sender = None
    # --replay only sends when --backend-url is given explicitly: a test replay must never post to the real dashboard by accident
    backend_url = args.backend_url or (None if args.replay else os.getenv("BACKEND_URL"))
    if backend_url:
        service_key = os.getenv("SERVICE_API_KEY", "")
        if service_key:
            from vision.transport import EventSender, Outbox   # imported here so the robot runs without the vision stack when not needed
            sender = EventSender(Outbox(args.outbox), backend_url, service_key)
            sender.start()
        else:       # the robot must keep greeting people; visitors still land in the local file
            logger.warning("BACKEND_URL is set but SERVICE_API_KEY is not: visitors are NOT sent to the dashboard. Run scripts/make_secrets.py.")
    else:
        logger.info("No backend URL: visitors are only written to %s (scripts/ingest_visitors.py loads them later)", cfg.visitors_path)

    greeter = Greeter(cfg.policy, speaker, VisitorDialogue(speaker, listener, cfg.listener, cfg.timezone, handoff=cfg.handoff, notify_host=cfg.host_notified),
                      NameBook(cfg.enrollment_dir, cfg.spoken_names), VisitorLog(cfg.visitors_path), cfg.timezone,
                      notify=(lambda rec: sender.submit_visitor(asdict(rec))) if sender else None,
                      composer=(Composer(cfg.timezone, early_before_hour=cfg.greetings.early_before_hour,
                                         mention_hours=cfg.greetings.mention_hours,
                                         state_path=None if args.replay else cfg.greetings.state_path)
                                if cfg.greetings.varied else None))
    source = args.replay or args.events or cfg.events_path
    if args.replay:
        greeter._p.max_event_age_s = float("inf")     # replaying old events: never treat them as stale
    logger.info("Greeter ready. Following %s (speaker=%s, listener=%s)", source, cfg.speaker.engine, cfg.listener.engine)
    try:
        for ev in follow(source, from_start=bool(args.replay), stop=(lambda: False)):
            try:
                logger.info("EVENT %s %s -> %s", ev.get("direction"), ev.get("employee_code") or "UNKNOWN", greeter.handle(ev))
            except Exception:                       # one bad event must never stop the robot
                logger.exception("GREETER_ERROR event=%s", ev.get("event_uid"))
    except KeyboardInterrupt:
        pass
    finally:
        if sender is not None:
            sender.stop(flush_timeout_s=10.0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
