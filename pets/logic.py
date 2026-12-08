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
from dataclasses import dataclass

from .perks import TRICKS, blank_extra, learned
from .species import EMOJI, SPECIES, Species


HOUR = 3600
NEEDS = ("hunger", "thirst", "hygiene")
HAPPINESS_RATE = 1.5
WARN_FINAL = 6 * HOUR
WALK_COINS = (10, 40)
ROAM_CHANCE = 0.6
VET_RESTORE = 35.0
DAILY_BASE = 50
DAILY_STEP = 25
DAILY_CAP = 7
EVENT_COOLDOWN = 2 * HOUR
EVENT_CHANCE = 0.4


@dataclass(frozen=True)
class Action:
    key: str
    label: str
    emoji: str
    need: str
    gain: float
    cooldown: int
    xp: int
    item: str | None = None
    happiness: float = 0
    drain: float = 0


ACTIONS: dict[str, Action] = {
    a.key: a
    for a in (
        Action("feed", "Feed", "🍖", "hunger", 40, 600, 12, "food", happiness=3),
        Action("water", "Water", "💧", "thirst", 45, 300, 6, "water"),
        Action("wash", "Wash", "🧼", "hygiene", 60, 1800, 12, "soap"),
        Action("play", "Play", "🎾", "happiness", 25, 1200, 30, drain=8),
        Action("treat", "Treat", "🍪", "happiness", 15, 600, 8, "treat"),
        Action("walk", "Walk", "🦮", "happiness", 20, 3600, 35, drain=10),
        Action("trick", "Trick", "🎓", "happiness", 10, 900, 15),
        Action("pet", "Pet", "🤗", "happiness", 8, 1800, 5),
    )
}


@dataclass(frozen=True)
class Item:
    key: str
    label: str
    icon: str
    price: int
    owner: str | None = None

    @property
    def emoji(self) -> str:
        return EMOJI.get(self.owner or self.key, self.icon)


ITEMS: dict[str, Item] = {
    sp.food: Item(sp.food, f"{sp.name} Food", sp.icon, sp.food_price, sp.key)
    for sp in SPECIES.values()
}
ITEMS.update(
    {
        i.key: i
        for i in (
            Item("water", "Water", "💧", 5),
            Item("soap", "Soap", "🧼", 15),
            Item("treat", "Treat", "🍪", 50),
        )
    }
)


def item_for(a: Action, sp: Species) -> str | None:
    return sp.food if a.item == "food" else a.item


def shop_items(sp: Species | None) -> list[str]:
    return ([sp.food] if sp else []) + ["water", "soap", "treat"]


def display(a: Action, sp: Species | None = None) -> tuple[str, str]:
    if a.key == "walk" and sp and sp.home == "roams":
        return "Roam", "🌳"
    return a.label, a.emoji


def new_pet(species: Species, name: str, now: float) -> dict:
    extra = blank_extra()
    extra["next_event"] = now + EVENT_COOLDOWN
    return {
        "species": species.key,
        "name": name,
        "alive": True,
        "born": now,
        "updated": now,
        "hunger": 100.0,
        "thirst": 100.0,
        "hygiene": 100.0,
        "happiness": 60.0,
        "xp": 0,
        "level": 1,
        "zero_since": {},
        "cooldowns": {},
        "warned": 0,
        "extra": extra,
    }


def xp_needed(level: int) -> int:
    return 100 + 50 * (level - 1)


def settle(pet: dict, sp: Species, now: float) -> bool:
    if not pet["alive"]:
        return False
    start = pet["updated"]
    hours = max(0.0, now - start) / HOUR
    zero = pet["zero_since"]
    for need in NEEDS:
        rate = getattr(sp, need)
        value = pet[need]
        if value > 0:
            reach = start + value / rate * HOUR
            if reach <= now:
                zero.setdefault(need, reach)
        else:
            zero.setdefault(need, start)
        pet[need] = max(0.0, value - rate * hours)
    pet["happiness"] = max(0.0, pet["happiness"] - HAPPINESS_RATE * hours)
    pet["updated"] = now

    deadline_at = death_time(pet, sp)
    if deadline_at is not None and deadline_at <= now:
        pet["alive"] = False
        pet["died"] = deadline_at
        return True
    return False


def death_time(pet: dict, sp: Species) -> float | None:
    zero = pet["zero_since"]
    if not zero:
        return None
    return min(zero.values()) + sp.grace * HOUR


def next_sick(pet: dict, sp: Species) -> float:
    zero = pet["zero_since"]
    times = []
    for need in NEEDS:
        if need in zero:
            times.append(zero[need])
        else:
            times.append(pet["updated"] + pet[need] / getattr(sp, need) * HOUR)
    return min(times)


def deadline(pet: dict, sp: Species) -> float:
    return next_sick(pet, sp) + sp.grace * HOUR


def sync_warning(pet: dict, sp: Species, now: float) -> None:
    if not pet["alive"]:
        return
    if not pet["zero_since"]:
        pet["warned"] = 0
    elif pet.get("warned", 0) >= 2 and deadline(pet, sp) - now > WARN_FINAL:
        pet["warned"] = 1


def reminder_stage(pet: dict, sp: Species, now: float) -> int:
    if not pet["alive"]:
        return 3
    if deadline(pet, sp) - now <= WARN_FINAL:
        return 2
    return 1 if pet["zero_since"] else 0


def is_sick(pet: dict) -> bool:
    return pet["alive"] and bool(pet["zero_since"])


def check_action(pet: dict, a: Action, now: float, sp: Species | None = None) -> str | None:
    if not pet["alive"]:
        return "Your pet has passed away."
    label, emoji = display(a, sp)
    ready = pet["cooldowns"].get(a.key, 0)
    if ready > now:
        return f"{emoji} **{label}** is on cooldown, ready <t:{int(ready)}:R>."
    if a.key == "walk" and sp and sp.home == "indoor":
        return f"{pet['name']} lives indoors and can't go out."
    if a.key == "trick" and pet["level"] < TRICKS[0][0]:
        return f"{pet['name']} learns its first trick at level {TRICKS[0][0]}."
    if not a.drain and pet[a.need] >= 98:
        return f"{pet['name']} doesn't need that right now."
    if a.drain:
        if pet["hunger"] < 15 or pet["thirst"] < 15:
            return f"{pet['name']} is too hungry or thirsty to {label.lower()}."
        if pet["happiness"] >= 98:
            return f"{pet['name']} is already as happy as can be."
    return None


def apply_action(pet: dict, a: Action, now: float, sp: Species | None = None) -> str:
    label, emoji = display(a, sp)
    pet[a.need] = min(100.0, pet[a.need] + a.gain)
    if pet[a.need] > 0:
        pet["zero_since"].pop(a.need, None)
    if a.drain:
        for need in ("hunger", "thirst"):
            pet[need] = max(0.0, pet[need] - a.drain)
    if a.happiness:
        pet["happiness"] = min(100.0, pet["happiness"] + a.happiness)
    pet["cooldowns"][a.key] = now + a.cooldown
    if a.key == "walk":
        pet["extra"]["walks"] += 1
    if a.key == "pet":
        pet["extra"]["pets"] += 1

    xp = a.xp if pet["happiness"] >= 25 else a.xp // 2
    return f"{emoji} {label} done, **+{xp} XP**." + grant_xp(pet, xp)


def grant_xp(pet: dict, amount: int) -> str:
    pet["xp"] += amount
    text = ""
    while pet["xp"] >= xp_needed(pet["level"]):
        pet["xp"] -= xp_needed(pet["level"])
        pet["level"] += 1
        text += f"\n🎉 **{pet['name']}** reached level **{pet['level']}**!"
    return text


def daily_reward(streak: int) -> int:
    return DAILY_BASE + DAILY_STEP * (min(streak, DAILY_CAP) - 1)


def _drain(pet: dict, need: str, amount: float) -> None:
    pet[need] = max(min(pet[need], 5.0), pet[need] - amount)


def random_event(pet: dict) -> str:
    name = pet["name"]
    tricks = learned(pet["level"])
    kind = random.choice(["toy", "muddy", "lonely", "snack", "nap", *(["show"] if tricks else [])])
    if kind == "toy":
        return f"🧸 **{name}** found an old toy and had a blast. **+20 XP**" + grant_xp(pet, 20)
    if kind == "show":
        trick = random.choice(tricks)
        text = f"🎓 **{name}** showed off **{trick}** to nobody in particular. **+15 XP**"
        return text + grant_xp(pet, 15)
    if kind == "muddy":
        _drain(pet, "hygiene", 20)
        return f"🐾 **{name}** got into something muddy. Hygiene dropped."
    if kind == "lonely":
        _drain(pet, "happiness", 10)
        return f"🥺 **{name}** was waiting for you and feels a little lonely."
    if kind == "snack":
        pet["hunger"] = min(100.0, pet["hunger"] + 10)
        pet["zero_since"].pop("hunger", None)
        return f"🍎 **{name}** found a snack on its own. Hunger went up a bit."
    pet["happiness"] = min(100.0, pet["happiness"] + 10)
    return f"😴 **{name}** had a nice nap. Happiness went up."


def walk_find(sp: Species) -> int:
    if sp.home == "roams" and random.random() > ROAM_CHANCE:
        return 0
    return random.randint(*WALK_COINS)


def vet_price(sp: Species) -> int:
    return max(100, sp.price // 8)


def apply_vet(pet: dict) -> list[str]:
    fixed = [need for need in NEEDS if need in pet["zero_since"]]
    for need in fixed:
        pet[need] = max(pet[need], VET_RESTORE)
    pet["zero_since"].clear()
    pet["extra"]["vets"] += 1
    return fixed


def bar(value: float, size: int = 10) -> str:
    filled = round(max(0.0, min(100.0, value)) / 100 * size)
    return "▰" * filled + "▱" * (size - filled)


def age_text(seconds: float) -> str:
    seconds = int(max(0, seconds))
    d, rem = divmod(seconds, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    if d:
        return f"{d}d {h}h"
    if h:
        return f"{h}h {m}m"
    return f"{m}m"
