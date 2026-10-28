"""Everything the robot says. Change the wording here only."""
from __future__ import annotations


def part_of_day(hour: int) -> str:
    return "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"


def welcome(name: str | None, hour: int) -> str:
    who = f", {name}" if name else ""
    return f"Good {part_of_day(hour)}{who}. Welcome!"


def goodbye(name: str | None, hour: int) -> str:
    who = f", {name}" if name else ""
    return f"Goodbye{who}. Have a good evening." if hour >= 17 else f"Goodbye{who}. Have a great day."


ASK_NAME = "Hello, welcome! I don't think we have met. May I know your name?"
ASK_NAME_AGAIN = "Sorry, I did not catch that. Could you tell me your name?"
NO_ANSWER = "That's alright. Please ask at the reception, someone will help you shortly."


def ask_purpose(name: str) -> str:
    return f"Nice to meet you, {name}. And what is the purpose of your visit?"


ASK_PURPOSE_AGAIN = "Sorry, I did not catch that. What is the purpose of your visit?"


DEFAULT_HANDOFF = "Please wait here, someone will be with you shortly."


def closing(name: str, kind: str, host: str | None = None, handoff: str = DEFAULT_HANDOFF, notify_host: bool = False) -> str:
    """The last thing the robot says, depending on why the visitor came."""
    if kind == "none":
        return (f"No problem, {name}. This area is for staff and registered visitors, "
                "so please speak to the reception if you need any help.")
    if kind == "interview":
        return f"Welcome, {name}, and good luck with your interview! {handoff}"
    if kind == "delivery":
        return f"Thank you, {name}. Please hand over the delivery at the reception."
    if kind == "meeting" and host and notify_host:      # only when the backend really sends a notification (config host_notified)
        return f"Thank you, {name}. I am letting {host} know that you are here. Please wait, they will be with you shortly."
    if kind == "meeting" and host:
        return f"Thank you, {name}. You are here to meet {host}. {handoff}"
    if kind == "service":
        return f"Thank you, {name}. Please check in at the reception first. {handoff}"
    return f"Thank you, {name}. I have noted your visit. {handoff}"
