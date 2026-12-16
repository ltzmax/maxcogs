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

import datetime
import random
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import discord
from red_commons.logging import getLogger

from ..core.utils import HEIST_TIME
from . import seasonal


log = getLogger("red.cogs.heist.city")


@dataclass(frozen=True)
class Modifiers:
    success_add: int = 0
    reward_mult: float = 1.0
    police_mult: float = 1.0
    loss_mult: float = 1.0
    tags: tuple[str, ...] = ()

    def combine(self, other: "Modifiers") -> "Modifiers":
        return Modifiers(
            self.success_add + other.success_add,
            self.reward_mult * other.reward_mult,
            self.police_mult * other.police_mult,
            self.loss_mult * other.loss_mult,
            self.tags + other.tags,
        )

    def to_dict(self) -> dict:
        return {
            "success_add": self.success_add,
            "reward_mult": self.reward_mult,
            "police_mult": self.police_mult,
            "loss_mult": self.loss_mult,
            "tags": list(self.tags),
        }

    @classmethod
    def from_dict(cls, data: dict | None) -> "Modifiers":
        if not data:
            return cls()
        return cls(
            int(data.get("success_add", 0)),
            float(data.get("reward_mult", 1.0)),
            float(data.get("police_mult", 1.0)),
            float(data.get("loss_mult", 1.0)),
            tuple(data.get("tags", ())),
        )


CITY_EVENTS: dict[str, dict] = {
    "crackdown": {
        "name": "Police Crackdown",
        "emoji": "🚔",
        "blurb": "Extra patrols on every corner. Getting caught is far more likely.",
        "mods": Modifiers(success_add=-3, police_mult=1.6, tags=("🚔 Police crackdown",)),
    },
    "blackout": {
        "name": "City Blackout",
        "emoji": "🌑",
        "blurb": "The grid is down and the cameras are dead. Easy pickings.",
        "mods": Modifiers(success_add=10, police_mult=0.8, tags=("🌑 City blackout",)),
    },
    "turf_war": {
        "name": "Gang Turf War",
        "emoji": "🔫",
        "blurb": "Police are busy elsewhere, but failing costs more than usual.",
        "mods": Modifiers(police_mult=0.6, loss_mult=1.3, tags=("🔫 Turf war",)),
    },
    "convoy": {
        "name": "Armoured Convoy",
        "emoji": "💰",
        "blurb": "Cash is moving through the city. Bigger hauls, bigger attention.",
        "mods": Modifiers(reward_mult=1.5, police_mult=1.2, tags=("💰 Armoured convoy",)),
    },
    "festival": {
        "name": "City Festival",
        "emoji": "🎉",
        "blurb": "Crowds everywhere. Perfect cover for anyone with quick hands.",
        "mods": Modifiers(success_add=6, reward_mult=1.1, tags=("🎉 City festival",)),
    },
}


@dataclass
class CityState:
    now: datetime.datetime
    is_night: bool
    night_start: int
    night_end: int
    tz_name: str
    event_key: str | None
    event_ends_at: float | None
    themes: tuple[tuple[str, float], ...] = ()

    @property
    def theme_keys(self) -> tuple[str, ...]:
        return tuple(k for k, _ in self.themes)

    @property
    def market_open(self) -> bool:
        return self.is_night or seasonal.market_open(self.theme_keys)

    @property
    def market_discount(self) -> float:
        return seasonal.market_discount(self.theme_keys)

    @property
    def phase_label(self) -> str:
        return "Night" if self.is_night else "Day"

    @property
    def phase_emoji(self) -> str:
        return "🌙" if self.is_night else "☀️"

    @property
    def event(self) -> dict | None:
        return CITY_EVENTS.get(self.event_key) if self.event_key else None

    @property
    def clock(self) -> str:
        return self.now.strftime("%H:%M")

    @property
    def night_id(self) -> str:
        day = self.now.date()
        if self.night_start > self.night_end and self.now.hour < self.night_end:
            day -= datetime.timedelta(days=1)
        return day.isoformat()

    def next_change_ts(self) -> int:
        target = self.night_end if self.is_night else self.night_start
        moment = self.now.replace(hour=target, minute=0, second=0, microsecond=0)
        if moment <= self.now:
            moment += datetime.timedelta(days=1)
        return int(moment.timestamp())

    def next_night_ts(self) -> int:
        moment = self.now.replace(hour=self.night_start, minute=0, second=0, microsecond=0)
        if moment <= self.now:
            moment += datetime.timedelta(days=1)
        return int(moment.timestamp())

    def header_line(self) -> str:
        line = f"{self.phase_emoji} {self.phase_label} · {self.clock}"
        if self.event and self.event_ends_at:
            line += f" · {self.event['emoji']} {self.event['name']} ends <t:{int(self.event_ends_at)}:R>"
        for key, ends in self.themes:
            theme = seasonal.THEMES[key]
            line += f" · {theme['emoji']} {theme['name']} ends <t:{int(ends)}:R>"
        return f"-# {line}"


def is_night_hour(hour: int, start: int, end: int) -> bool:
    if start == end:
        return False
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def valid_timezone(name: str) -> bool:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return True


async def get_state(cog, member=None) -> CityState:
    start = await cog.config.night_start()
    end = await cog.config.night_end()
    tz_name = await cog.config.timezone()
    if member is not None:
        personal = await cog.config.user(member).timezone()
        if personal and valid_timezone(personal):
            tz_name = personal
    now = datetime.datetime.now(_zone(tz_name))
    event = await cog.config.city_event()
    event_key = None
    ends_at = None
    if event:
        if event["ends_at"] > now.timestamp() and event["key"] in CITY_EVENTS:
            event_key = event["key"]
            ends_at = event["ends_at"]
        else:
            await cog.config.city_event.set(None)
    return CityState(
        now,
        is_night_hour(now.hour, start, end),
        start,
        end,
        tz_name,
        event_key,
        ends_at,
        await seasonal.active(cog),
    )


async def start_event(cog, key: str, minutes: int) -> float:
    ends_at = datetime.datetime.now(datetime.timezone.utc).timestamp() + minutes * 60
    await cog.config.city_event.set({"key": key, "ends_at": ends_at})
    return ends_at


async def stop_event(cog) -> None:
    await cog.config.city_event.set(None)


def phase_modifiers(heist_type: str, state: CityState) -> Modifiers:
    mods = Modifiers()
    preference = HEIST_TIME.get(heist_type, "any")
    if state.is_night:
        mods = mods.combine(Modifiers(police_mult=1.2, tags=("🚨 Night patrols",)))
    if preference == "night":
        if state.is_night:
            mods = mods.combine(
                Modifiers(success_add=8, reward_mult=1.15, tags=("🌙 Cover of darkness",))
            )
        else:
            mods = mods.combine(Modifiers(success_add=-6, tags=("☀️ Witnesses everywhere",)))
    elif preference == "day":
        if state.is_night:
            mods = mods.combine(Modifiers(success_add=-8, tags=("🔒 Locked up for the night",)))
        else:
            mods = mods.combine(
                Modifiers(success_add=8, reward_mult=1.15, tags=("🏦 Business hours",))
            )
    if state.event:
        mods = mods.combine(state.event["mods"])
    for key in state.theme_keys:
        mods = mods.combine(Modifiers(**seasonal.THEMES[key]["mods"]))
    return mods


def favourable(heist_type: str, state: CityState) -> bool:
    preference = HEIST_TIME.get(heist_type, "any")
    return (preference == "night" and state.is_night) or (
        preference == "day" and not state.is_night
    )


def time_icon(heist_type: str) -> str:
    return {"night": "🌙", "day": "☀️"}.get(HEIST_TIME.get(heist_type, "any"), "🌗")


def build_event_view(
    key: str, ends_at: float, colour: discord.Colour | None = None
) -> discord.ui.LayoutView:
    event = CITY_EVENTS[key]
    view = discord.ui.LayoutView(timeout=None)
    mods: Modifiers = event["mods"]
    effects = []
    if mods.success_add:
        effects.append(f"Success {mods.success_add:+d}%")
    if mods.reward_mult != 1.0:
        effects.append(f"Rewards x{mods.reward_mult:g}")
    if mods.police_mult != 1.0:
        effects.append(f"Police chance x{mods.police_mult:g}")
    if mods.loss_mult != 1.0:
        effects.append(f"Losses x{mods.loss_mult:g}")
    view.add_item(
        discord.ui.Container(
            discord.ui.TextDisplay(
                f"## {event['emoji']} {event['name']}\n{event['blurb']}\n\n"
                f"**Effects:** {' · '.join(effects)}\n"
                f"-# Ends <t:{int(ends_at)}:R>. Applies to every heist while it lasts."
            ),
            accent_colour=colour,
        )
    )
    return view


def pick_event(rng: random.Random | None = None) -> str:
    return (rng or random).choice(list(CITY_EVENTS))
