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

import contextlib
import random
from dataclasses import dataclass

import discord
from red_commons.logging import getLogger

from .city import Modifiers


log = getLogger("red.cogs.heist.incidents")

HESITATE = Modifiers(success_add=-3, tags=("😬 Hesitated",))


@dataclass(frozen=True)
class Option:
    label: str
    emoji: str
    mods: Modifiers
    text: str
    chance: float = 1.0
    alt_mods: Modifiers | None = None
    alt_text: str = ""


@dataclass(frozen=True)
class Incident:
    title: str
    emoji: str
    text: str
    options: tuple[Option, ...]


def _m(label: str, emoji: str, **kw) -> Modifiers:
    return Modifiers(tags=(f"{emoji} {label}",), **kw)


INCIDENTS: list[Incident] = [
    Incident(
        "Guard on patrol",
        "💂",
        "A guard is walking straight towards your hiding spot.",
        (
            Option(
                "Hide and wait",
                "🫥",
                _m("Hid from the guard", "🫥", success_add=4),
                "He walked right past you.",
            ),
            Option(
                "Take him out",
                "👊",
                _m("Knocked out a guard", "👊", reward_mult=1.1, police_mult=1.4, success_add=-3),
                "He won't be waking up soon. That will be noticed.",
            ),
            Option(
                "Distract him",
                "🎲",
                _m("Distracted a guard", "🎲", police_mult=0.8),
                "A thrown bottle sent him the other way.",
            ),
        ),
    ),
    Incident(
        "Alarm trips",
        "🚨",
        "A silent alarm just went off. You have seconds.",
        (
            Option(
                "Cut the wires",
                "✂️",
                _m("Cut the alarm", "✂️", success_add=8),
                "Snip. The alarm dies mid-beep.",
                chance=0.6,
                alt_mods=_m("Cut the wrong wire", "✂️", success_add=-6, police_mult=1.3),
                alt_text="Wrong wire. The siren howls.",
            ),
            Option(
                "Run for it",
                "🏃",
                _m("Ran from the alarm", "🏃", police_mult=1.5, success_add=-4),
                "You bolt. Half the block heard you.",
            ),
            Option(
                "Stay calm",
                "😮‍💨",
                _m("Kept calm", "😮‍💨", success_add=2),
                "You wait it out. Nobody comes.",
            ),
        ),
    ),
    Incident(
        "Rival crew",
        "🕶️",
        "Another crew is eyeing the same score.",
        (
            Option(
                "Fight them",
                "🥊",
                _m("Fought a rival crew", "🥊", reward_mult=1.25, success_add=-5),
                "Fists fly. You come out with their share too.",
            ),
            Option(
                "Team up",
                "🤝",
                _m("Teamed up", "🤝", success_add=8, reward_mult=0.85),
                "Four extra hands. A smaller cut for you.",
            ),
            Option(
                "Let them pass",
                "🚶",
                _m("Let them pass", "🚶"),
                "You wait. They leave. Nothing changes.",
            ),
        ),
    ),
    Incident(
        "Locked door",
        "🚪",
        "The way forward is locked tight.",
        (
            Option(
                "Pick it",
                "🔓",
                _m("Picked the lock", "🔓", success_add=4),
                "Click. Clean and quiet.",
            ),
            Option(
                "Smash it",
                "🔨",
                _m("Smashed the door", "🔨", reward_mult=1.1, police_mult=1.3),
                "Loud, but fast.",
            ),
            Option(
                "Find another way",
                "🧭",
                _m("Found another way", "🧭", success_add=2, police_mult=0.9),
                "A vent leads you around. Slow but safe.",
            ),
        ),
    ),
    Incident(
        "Witness",
        "👀",
        "Somebody saw you. They are reaching for their phone.",
        (
            Option(
                "Charm them",
                "😏",
                _m("Charmed a witness", "😏", success_add=3),
                "They smile and forget your face.",
                chance=0.55,
                alt_mods=_m("Witness called it in", "📞", police_mult=1.5, success_add=-3),
                alt_text="They called it in anyway.",
            ),
            Option(
                "Threaten them",
                "😠",
                _m("Threatened a witness", "😠", police_mult=1.3, success_add=3),
                "They freeze. You move on.",
            ),
            Option(
                "Walk away",
                "🚷",
                _m("Walked away", "🚷", police_mult=0.9, reward_mult=0.95),
                "You leave a little lighter than planned.",
            ),
        ),
    ),
    Incident(
        "Unexpected loot",
        "📦",
        "You find a stash nobody told you about.",
        (
            Option(
                "Grab everything",
                "🎒",
                _m("Grabbed everything", "🎒", reward_mult=1.3, police_mult=1.25),
                "Your bag is heavy. So is the attention.",
            ),
            Option(
                "Take the best",
                "💎",
                _m("Took the best", "💎", reward_mult=1.12),
                "You pick carefully and leave the rest.",
            ),
            Option(
                "Leave it",
                "🧘",
                _m("Left the stash", "🧘", police_mult=0.85),
                "Too good to be true. You walk away.",
            ),
        ),
    ),
]


class IncidentView(discord.ui.LayoutView):
    def __init__(
        self, user_id: int, incident: Incident, window: float, colour: discord.Colour | None = None
    ):
        super().__init__(timeout=window)
        self.user_id = user_id
        self.incident = incident
        self.window = window
        self.colour = colour
        self.message: discord.Message | None = None
        self.result: dict | None = None
        self._build()

    def _build(self) -> None:
        self.clear_items()
        buttons = [_OptionButton(self, i, opt) for i, opt in enumerate(self.incident.options)]
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(
                    f"## {self.incident.emoji} {self.incident.title}\n"
                    f"<@{self.user_id}> {self.incident.text}\n"
                    f"-# Decide now. Hesitating costs you."
                ),
                discord.ui.Separator(),
                discord.ui.ActionRow(*buttons),
                accent_colour=self.colour,
            )
        )

    def _finished(self, title: str, text: str) -> discord.ui.LayoutView:
        view = discord.ui.LayoutView(timeout=None)
        view.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(
                    f"## {self.incident.emoji} {self.incident.title}\n<@{self.user_id}> {title}\n-# {text}"
                ),
                accent_colour=self.colour,
            )
        )
        return view

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This isn't your heist.", ephemeral=True)
            return False
        return True

    async def choose(self, interaction: discord.Interaction, option: Option) -> None:
        mods, text = option.mods, option.text
        gamble = option.alt_mods is not None
        won = True
        if gamble and random.random() >= option.chance:
            mods, text = option.alt_mods, option.alt_text
            won = False
        self.result = {
            "label": option.label,
            "mods": mods.to_dict(),
            "text": text,
            "gamble": gamble,
            "won": won,
        }
        await interaction.response.edit_message(
            view=self._finished(f"chose **{option.label}**.", text)
        )
        self.stop()

    async def on_timeout(self) -> None:
        self.result = {
            "label": "Hesitated",
            "mods": HESITATE.to_dict(),
            "text": "You froze and the moment passed.",
        }
        if self.message:
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(
                    view=self._finished("hesitated.", "You froze and the moment passed.")
                )


class _OptionButton(discord.ui.Button):
    def __init__(self, parent: IncidentView, index: int, option: Option):
        super().__init__(
            label=option.label, emoji=option.emoji, style=discord.ButtonStyle.secondary
        )
        self.incident_view = parent
        self.option = option

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.incident_view.choose(interaction, self.option)


async def run_incident(cog, user_id: int, channel, window: float) -> dict | None:
    incident = random.choice(INCIDENTS)
    colour = await cog.bot.get_embed_colour(channel)
    view = IncidentView(user_id, incident, window, colour)
    try:
        view.message = await channel.send(view=view)
    except discord.HTTPException:
        return None
    await view.wait()
    return view.result


def incident_count(seconds: float) -> int:
    if seconds < 120:
        return 0
    if seconds <= 480:
        return 1
    return 2
