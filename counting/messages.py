"""
MIT License

Copyright (c) 2022-present ltzmax

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

import random
import re
from dataclasses import dataclass
from typing import Any


MAX_VARIANTS = 10
MAX_LENGTH = 300
PLACEHOLDER = re.compile(r"\{(\w+)\}")


@dataclass(frozen=True)
class MessageType:
    key: str
    label: str
    when: str
    placeholders: tuple[str, ...]
    defaults: tuple[str, ...]


TYPES: dict[str, MessageType] = {
    t.key: t
    for t in (
        MessageType(
            "wrong",
            "Wrong number",
            "Sent when someone counts the wrong number.",
            ("user", "next_count"),
            (
                "Wrong number, try again! Next up is {next_count}.",
                "Nope, that wasn't it. The next number is {next_count}.",
                "No, that wasn't right bro. We're on {next_count}.",
                "Not quite, {user}. You need {next_count}.",
                "Close, but no. Next number: {next_count}.",
                "Counting is hard, huh? It's {next_count}.",
                "That's not the number I'm looking for. Try {next_count}.",
            ),
        ),
        MessageType(
            "same_user",
            "Same user twice",
            "Sent when someone counts twice in a row.",
            ("user", "next_count"),
            (
                "You can't count twice in a row. Wait for someone else.",
                "Let someone else have a turn, {user}.",
                "Easy there, {user}. Someone else has to count next.",
                "One at a time! Wait for another counter.",
                "You just counted, {user}. Give the others a chance.",
            ),
        ),
        MessageType(
            "edit",
            "Edited message",
            "Sent when someone edits a message in the counting channel.",
            ("user", "next_count"),
            (
                "No editing your numbers! The next number is {next_count}.",
                "Nice try, {user}. Edits aren't allowed. Next up: {next_count}.",
                "I saw that edit. Next number: {next_count}.",
                "Editing is cheating! We're on {next_count}.",
            ),
        ),
        MessageType(
            "account_age",
            "Account too new",
            "Sent when an account is younger than the minimum age.",
            ("user", "days"),
            (
                "Your account must be at least {days} days old to count.",
                "Sorry {user}, accounts need to be {days} days old before counting.",
                "Come back when your account is {days} days old.",
            ),
        ),
        MessageType(
            "ruin",
            "Count ruined",
            "Sent in ruin mode when someone breaks the count.",
            ("user", "count"),
            (
                "{user} ruined the count at {count}! Starting back at 1.",
                "{user} just broke it at {count}. Back to 1!",
                "It was going so well... {user} ruined it at {count}. Start over from 1.",
                "Oops! {user} wrecked the streak at {count}. Back to 1.",
            ),
        ),
        MessageType(
            "goal",
            "Goal reached",
            "Sent when the count reaches a goal.",
            ("user", "goal"),
            (
                "{user} reached the goal of {goal}! Congratulations!",
                "We made it to {goal}! Great job, {user}!",
                "{goal} reached thanks to {user}! Amazing work!",
            ),
        ),
        MessageType(
            "progress",
            "Goal progress",
            "Sent every few counts while a goal is set.",
            ("remaining", "goal"),
            (
                "{remaining} counts left to reach the goal of {goal}!",
                "Only {remaining} more until {goal}. Keep going!",
                "{goal} is {remaining} counts away!",
            ),
        ),
    )
}

SAMPLES: dict[str, Any] = {
    "next_count": 42,
    "count": 41,
    "days": 7,
    "goal": 100,
    "remaining": 8,
}


def variants(cfg: dict[str, Any], key: str) -> list[str]:
    return list(cfg["messages"].get(key) or TYPES[key].defaults)


def is_custom(cfg: dict[str, Any], key: str) -> bool:
    return bool(cfg["messages"].get(key))


def render(template: str, **values: Any) -> str:
    return PLACEHOLDER.sub(lambda m: str(values.get(m[1], m[0])), template)


def pick(options: list[str], last: str | None = None) -> str:
    pool = [option for option in options if option != last] or options
    return random.choice(pool)


def parse_variants(key: str, text: str) -> list[str]:
    lines: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if line and line not in lines:
            lines.append(line)
    if len(lines) > MAX_VARIANTS:
        raise ValueError(f"You can add up to {MAX_VARIANTS} messages.")
    allowed = TYPES[key].placeholders
    for line in lines:
        if len(line) > MAX_LENGTH:
            raise ValueError(f"Each message can be at most {MAX_LENGTH} characters.")
        unknown = sorted({name for name in PLACEHOLDER.findall(line) if name not in allowed})
        if unknown:
            listed = ", ".join(f"`{{{name}}}`" for name in allowed)
            bad = ", ".join(f"`{{{name}}}`" for name in unknown)
            raise ValueError(f"Unknown placeholder {bad}. You can use {listed}.")
    return lines
