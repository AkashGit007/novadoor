"""The robot's screen: shows what the robot is saying, in big text, in a browser (kiosk mode on the robot).

How it works, deliberately simple:
  * ScreenSpeaker wraps the real speaker. Every sentence the robot says is first published as a small JSON state file,
    then spoken. The greeter code does not change.
  * A tiny local web server (127.0.0.1 only, nothing leaves the machine) serves one page that polls the state.
  * The page shows the sentence for a few seconds after it is spoken, then returns to a calm idle screen with the clock.
Spoken text can include a visitor's name from the microphone, so the page inserts it as plain text (never as HTML).
"""
from __future__ import annotations

import json
import logging
import os
import queue
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .speaker import Speaker, clean_text

logger = logging.getLogger(__name__)


class StatePublisher:
    def __init__(self, path: str | Path, clock=time.time) -> None:
        self._path, self._clock, self._seq = Path(path), clock, 0
        self._text, self._at, self._ask_until = "", 0.0, 0.0
        self._lock = threading.Lock()

    def _write(self) -> None:
        data = {"seq": self._seq, "text": self._text, "at": self._at, "ask_until": self._ask_until}
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            os.replace(tmp, self._path)
        except OSError:
            logger.exception("SCREEN_STATE_WRITE_FAILED (the robot keeps talking)")

    def publish(self, text: str) -> None:
        with self._lock:
            self._seq += 1
            self._text, self._at, self._ask_until = clean_text(text), self._clock(), 0.0
            self._write()

    def set_ask(self, seconds: float) -> None:
        """Keep the last sentence on screen and show a typing box for this many seconds (0 = hide it)."""
        with self._lock:
            self._ask_until = self._clock() + seconds if seconds > 0 else 0.0
            self._write()


class ScreenSpeaker(Speaker):
    def __init__(self, inner: Speaker, publisher: StatePublisher) -> None:
        self._inner, self._pub = inner, publisher

    def say(self, text: str) -> None:
        try:
            self._pub.publish(text)
        except Exception:          # noqa: BLE001 - a screen problem must never silence the robot
            logger.exception("SCREEN_PUBLISH_FAILED")
        self._inner.say(text)


def read_state(path: str | Path, now: float | None = None, show_for_s: float = 12.0) -> dict:
    """What the page should show right now. Time is judged here (server clock) so the browser clock does not matter."""
    now = time.time() if now is None else now
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        text, age = str(d.get("text", "")).strip(), now - float(d["at"])
        if text and age >= 0 and now < float(d.get("ask_until", 0.0)):
            return {"mode": "ask", "seq": int(d["seq"]), "text": text}      # the robot is waiting for an answer
        if text and 0 <= age <= show_for_s:
            return {"mode": "say", "seq": int(d["seq"]), "text": text}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {"mode": "idle", "seq": 0, "text": ""}


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__</title><style>
html,body{margin:0;height:100%;background:#0b1220;color:#f4f7fb;font-family:system-ui,Segoe UI,Roboto,sans-serif;overflow:hidden}
#wrap{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:4vw;box-sizing:border-box}
#say{font-size:6.2vw;line-height:1.25;font-weight:600;max-width:90vw;opacity:0;transition:opacity .5s}
#say.on{opacity:1}
#ask{display:none;margin-top:4vw;gap:1.5vw;align-items:center;justify-content:center}
#ask.on{display:flex}
#ans{font-size:4vw;padding:1vw 2vw;width:50vw;border-radius:1vw;border:2px solid #46d28b;background:#111b30;color:#f4f7fb}
#send{font-size:4vw;padding:1vw 3vw;border-radius:1vw;border:0;background:#46d28b;color:#0b1220;font-weight:600}
#hint{font-size:2.2vw;opacity:.65;margin-top:1.5vw;display:none}
#idle{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;transition:opacity .5s}
#idle.off{opacity:0}
#clock{font-size:9vw;font-weight:300;letter-spacing:.05em}
#title{font-size:3vw;opacity:.7;margin-top:1vw}
.dot{width:1.6vw;height:1.6vw;border-radius:50%;background:#46d28b;margin-bottom:2vw;animation:p 2.4s infinite}
@keyframes p{50%{opacity:.35}}
</style></head><body><div id="wrap"><div id="say"></div><div id="ask"><input id="ans" maxlength="80" autocomplete="off" placeholder="Type here"><button id="send">Send</button></div><div id="hint">You can also just speak.</div></div>
<div id="idle"><div class="dot"></div><div id="clock"></div><div id="title"></div></div>
<script>
var TITLE="__TITLE_JS__",last=-1;
document.getElementById("title").textContent=TITLE;
function tick(){document.getElementById("clock").textContent=new Date().toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"});}
async function poll(){
  try{
    var r=await fetch("/state",{cache:"no-store"}),s=await r.json();
    var say=document.getElementById("say"),idle=document.getElementById("idle"),ask=document.getElementById("ask"),hint=document.getElementById("hint");
    if(s.mode==="say"||s.mode==="ask"){say.textContent=s.text;say.classList.add("on");idle.classList.add("off");last=s.seq;}
    else{say.classList.remove("on");idle.classList.remove("off");}
    if(s.mode==="ask"){ if(!ask.classList.contains("on")){ask.classList.add("on");hint.style.display="block";document.getElementById("ans").value="";document.getElementById("ans").focus();} }
    else{ask.classList.remove("on");hint.style.display="none";}
  }catch(e){}
}
async function sendAnswer(){
  var el=document.getElementById("ans"),t=el.value.trim();
  if(!t)return; el.value="";
  try{await fetch("/answer",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text:t})});}catch(e){}
}
document.getElementById("send").addEventListener("click",sendAnswer);
document.getElementById("ans").addEventListener("keydown",function(e){if(e.key==="Enter")sendAnswer();});
setInterval(tick,1000);setInterval(poll,500);tick();poll();
</script></body></html>"""


def make_handler(state_path: str | Path, title: str, show_for_s: float, answers: "queue.Queue[str] | None" = None):
    page = PAGE.replace("__TITLE__", _esc_html(title)).replace("__TITLE_JS__", json.dumps(title)[1:-1].replace("<", "\\u003c")).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):                       # noqa: N802
            if self.path.split("?")[0] == "/state":
                body, ctype = json.dumps(read_state(state_path, show_for_s=show_for_s)).encode(), "application/json"
            elif self.path.split("?")[0] in ("/", "/index.html"):
                body, ctype = page, "text/html; charset=utf-8"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):                      # noqa: N802
            if self.path.split("?")[0] != "/answer" or answers is None:
                self.send_error(404)
                return
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if not 0 < n <= 2048:
                    raise ValueError("bad size")
                text = clean_text(str(json.loads(self.rfile.read(n)).get("text", "")))[:80]
            except (ValueError, TypeError, AttributeError):
                self.send_error(400)
                return
            if read_state(state_path, show_for_s=show_for_s)["mode"] != "ask" or not text:
                self.send_error(409)             # nobody asked a question: ignore stray posts
                return
            answers.put(text)
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args):           # keep the robot log quiet
            pass

    return Handler


def _esc_html(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def start_screen_server(state_path: str | Path, port: int = 8765, title: str = "Welcome",
                        show_for_s: float = 12.0, answers: "queue.Queue[str] | None" = None) -> ThreadingHTTPServer:
    """Starts the server in a background thread. Bound to 127.0.0.1 only. Returns the server (call .shutdown() to stop)."""
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(state_path, title, show_for_s, answers))
    threading.Thread(target=srv.serve_forever, name="robot-screen", daemon=True).start()
    logger.info("Robot screen: open http://127.0.0.1:%d in a full-screen browser", srv.server_address[1])
    return srv


class ScreenListener:
    """Listens with the microphone AND accepts typing on the robot's screen. The first answer wins.

    If the microphone is missing or broken (no vosk, no device) the robot still works: visitors type on the screen.
    The typing box stays open for `typed_window_s` even after the microphone gave up.
    """

    def __init__(self, inner, publisher: StatePublisher, answers: "queue.Queue[str]", typed_window_s: float = 20.0,
                 clock=time.time) -> None:
        self._inner, self._pub, self._answers, self._window, self._clock = inner, publisher, answers, typed_window_s, clock
        self._pending: threading.Thread | None = None

    def listen(self, timeout_s: float) -> str | None:
        if self._pending is not None:                      # a microphone attempt from the previous question is still running
            self._pending.join(timeout=timeout_s + 2.0)
            self._pending = None
        while not self._answers.empty():                   # discard anything typed before this question
            try:
                self._answers.get_nowait()
            except queue.Empty:
                break
        box: dict = {"done": False, "text": None}

        def mic() -> None:
            try:
                box["text"] = self._inner.listen(timeout_s)
            except Exception:                              # noqa: BLE001 - broken microphone: typing still works
                logger.exception("MICROPHONE_FAILED (visitors can still type on the screen)")
            box["done"] = True

        t = threading.Thread(target=mic, name="robot-mic", daemon=True)
        t.start()
        window = max(self._window, timeout_s)
        self._pub.set_ask(window)
        deadline = self._clock() + window
        result: str | None = None
        try:
            while self._clock() < deadline:
                try:
                    result = self._answers.get(timeout=0.1)
                    break
                except queue.Empty:
                    pass
                if box["done"] and box["text"]:
                    result = box["text"]
                    break
        finally:
            self._pub.set_ask(0)
        if t.is_alive():
            self._pending = t
        return result
