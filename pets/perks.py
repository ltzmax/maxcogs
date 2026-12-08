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

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone


TRICKS = (
    (3, "Wave"),
    (6, "Spin"),
    (10, "Bow"),
    (15, "Dance"),
    (20, "Backflip"),
    (30, "Superstar pose"),
)


@dataclass(frozen=True)
class Accessory:
    key: str
    label: str
    emoji: str
    price: int
    months: tuple[int, ...] = ()


ACCESSORIES: dict[str, Accessory] = {
    a.key: a
    for a in (
        Accessory("bow", "Bow", "🎀", 150),
        Accessory("scarf", "Scarf", "🧣", 200),
        Accessory("glasses", "Sunglasses", "🕶️", 250),
        Accessory("hat", "Top hat", "🎩", 300),
        Accessory("cap", "Cap", "🧢", 300),
        Accessory("crown", "Crown", "👑", 1000),
        Accessory("santa", "Santa hat", "🎅", 400, (12, 1)),
        Accessory("snowflake", "Snowflake", "❄️", 250, (12, 1)),
        Accessory("pumpkin", "Pumpkin", "🎃", 300, (10,)),
        Accessory("heart", "Heart", "💝", 300, (2,)),
    )
}


@dataclass(frozen=True)
class Badge:
    key: str
    label: str
    emoji: str
    hint: str
    check: Callable[[dict, float], bool]


DAY = 86400


def in_season(item: Accessory, month: int | None = None) -> bool:
    month = month or datetime.now(timezone.utc).month
    return not item.months or month in item.months


def _seasonal(pet: dict, now: float) -> bool:
    item = ACCESSORIES.get(pet["extra"]["accessory"])
    return bool(item and item.months)


BADGES = (
    Badge("rising", "Rising Star", "⭐", "Reach level 5", lambda p, n: p["level"] >= 5),
    Badge("pro", "Pro Pet", "🏅", "Reach level 10", lambda p, n: p["level"] >= 10),
    Badge("legend", "Legend", "🏆", "Reach level 25", lambda p, n: p["level"] >= 25),
    Badge("week", "Survivor", "🛡️", "Live for 7 days", lambda p, n: n - p["born"] >= 7 * DAY),
    Badge("month", "Veteran", "🎖️", "Live for 30 days", lambda p, n: n - p["born"] >= 30 * DAY),
    Badge("explorer", "Explorer", "🧭", "Go out 25 times", lambda p, n: p["extra"]["walks"] >= 25),
    Badge(
        "patient",
        "Frequent Patient",
        "🩺",
        "Visit the vet 3 times",
        lambda p, n: p["extra"]["vets"] >= 3,
    ),
    Badge(
        "dapper", "Dapper", "🎩", "Wear an accessory", lambda p, n: bool(p["extra"]["accessory"])
    ),
    Badge("festive", "Festive", "🎅", "Wear a seasonal accessory", _seasonal),
    Badge(
        "cuddly", "Cuddly", "🤗", "Pet your pet 50 times", lambda p, n: p["extra"]["pets"] >= 50
    ),
    Badge(
        "devoted",
        "Devoted",
        "🔥",
        "Claim the daily reward 7 days in a row",
        lambda p, n: p["extra"]["best_streak"] >= 7,
    ),
)


def blank_extra() -> dict:
    return {
        "accessory": None,
        "badges": [],
        "walks": 0,
        "vets": 0,
        "pets": 0,
        "best_streak": 0,
        "next_event": 0.0,
    }


def learned(level: int) -> list[str]:
    return [name for need, name in TRICKS if level >= need]


def next_trick(level: int) -> tuple[int, str] | None:
    return next(((need, name) for need, name in TRICKS if level < need), None)


def award(pet: dict, now: float) -> list[Badge]:
    owned = pet["extra"]["badges"]
    gained = [b for b in BADGES if b.key not in owned and b.check(pet, now)]
    owned.extend(b.key for b in gained)
    return gained


def award_text(pet: dict, now: float) -> str:
    return "".join(f"\n🏅 **Badge unlocked:** {b.emoji} {b.label}" for b in award(pet, now))


REACTIONS = {
    "dog": ("{name} wags its tail happily.", "{name} rolls over for belly rubs."),
    "cat": ("{name} purrs and rubs against your hand.", "{name} headbutts your palm."),
    "rabbit": ("{name} flops over and closes its eyes.", "{name} wiggles its nose happily."),
    "hamster": ("{name} stuffs its cheeks and squeaks.", "{name} climbs into your hand."),
    "parrot": ("{name} squawks and ruffles its feathers.", "{name} says a very loud hello."),
    "lizard": ("{name} blinks slowly at you.", "{name} basks in your hand."),
    "bird": ("{name} chirps a happy tune.", "{name} hops onto your finger."),
    "fish": ("{name} swims happy circles.", "{name} blows a tiny bubble."),
    "turtle": ("{name} slowly stretches out its neck.", "{name} gives a content little blink."),
    "snake": ("{name} gently coils around your wrist.", "{name} flicks its tongue calmly."),
    "spider": ("{name} waves a leg at you.", "{name} sits very still, clearly happy."),
}
DEFAULT_REACTIONS = ("{name} enjoys the attention.",)


def reaction(species: str, name: str) -> str:
    return random.choice(REACTIONS.get(species, DEFAULT_REACTIONS)).format(name=name)
