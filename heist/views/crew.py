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

import asyncio
import contextlib
import datetime

import discord
from redbot.core import commands

from ..core.handlers import schedule_crew_resolve
from ..core.tint import TintedView
from .base import CREW_SIZE, LOBBY_TIMEOUT, _risk_indicator


class _JoinCrewBtn(discord.ui.Button):
    def __init__(self, lobby: "CrewLobbyView", disabled: bool = False):
        super().__init__(
            label="Join Crew",
            style=discord.ButtonStyle.success,
            emoji="🤝",
            disabled=disabled,
        )
        self.lobby = lobby

    async def callback(self, interaction: discord.Interaction):
        user = interaction.user
        cog = self.lobby.cog

        if user.id == self.lobby.organiser.id:
            return await interaction.response.send_message(
                "You're already in the crew as the organiser.", ephemeral=True
            )
        if user in self.lobby.members:
            return await interaction.response.send_message(
                "You've already joined this crew.", ephemeral=True
            )
        if len(self.lobby.members) >= CREW_SIZE:
            return await interaction.response.send_message(
                "The crew is already full.", ephemeral=True
            )

        if await cog._is_in_jail(user):
            return await interaction.response.send_message(
                "You can't join a heist while in jail.", ephemeral=True
            )
        debt = await cog.config.user(user).debt()
        if debt > 0:
            return await interaction.response.send_message(
                f"You have outstanding debt of {debt:,}. Pay it off first.", ephemeral=True
            )
        if await cog._has_active_heist(user, interaction.channel.id):
            return await interaction.response.send_message(
                "You already have an active heist.", ephemeral=True
            )

        member_level = await cog.config.user(user).level()
        need = await cog.unlock_level("crew_robbery")
        if member_level < need:
            return await interaction.response.send_message(
                f"You must be **level {need}** or higher to join a crew robbery.", ephemeral=True
            )

        self.lobby.members.append(user)

        await cog.config.user(user).active_heist.set(
            {
                "type": "crew_robbery",
                "end_time": self.lobby.expires_ts,
                "channel_id": interaction.channel.id,
                "lobby": True,
            }
        )

        self.lobby._build_content()
        await interaction.response.edit_message(view=self.lobby)


class _BeginCrewBtn(discord.ui.Button):
    def __init__(self, lobby: "CrewLobbyView", disabled: bool = False):
        super().__init__(
            label=f"Begin Heist ({0}/{CREW_SIZE})",
            style=discord.ButtonStyle.danger,
            emoji="🚀",
            disabled=disabled,
        )
        self.lobby = lobby

    async def callback(self, interaction: discord.Interaction):
        if interaction.user.id != self.lobby.organiser.id:
            return await interaction.response.send_message(
                "Only the organiser can begin the heist.", ephemeral=True
            )
        if len(self.lobby.members) < CREW_SIZE:
            return await interaction.response.send_message(
                f"Need {CREW_SIZE} crew members. Currently {len(self.lobby.members)}/{CREW_SIZE}.",
                ephemeral=True,
            )

        cog = self.lobby.cog
        for member in self.lobby.members:
            if await cog._is_in_jail(member):
                return await interaction.response.send_message(
                    f"{member.display_name} just got thrown in jail. Crew disbanded.",
                    ephemeral=True,
                )
            active = await cog.config.user(member).active_heist()
            if active and not active.get("lobby"):
                return await interaction.response.send_message(
                    f"{member.display_name} started another heist. Crew disbanded.",
                    ephemeral=True,
                )

        data = self.lobby.data
        now = datetime.datetime.now(datetime.timezone.utc)
        end_time = now + data["duration"]
        end_timestamp = int(end_time.timestamp())

        for member in self.lobby.members:
            await cog.config.user(member).active_heist.set(
                {
                    "type": "crew_robbery",
                    "end_time": end_time.timestamp(),
                    "channel_id": interaction.channel.id,
                    "tax_agreed": False,
                }
            )

        self.lobby._build_content(disabled=True)
        await interaction.response.edit_message(view=self.lobby)

        started_view = _CrewStartedView(
            data, self.lobby.members, end_timestamp, self.lobby.currency_name
        )
        started_view.set_colour(self.lobby.colour)
        await interaction.followup.send(view=started_view)
        self.lobby.stop()

        task = asyncio.create_task(
            schedule_crew_resolve(
                cog, self.lobby.members, data["duration"].total_seconds(), interaction.channel
            )
        )
        for member in self.lobby.members:
            if member.id in cog.pending_tasks:
                cog.pending_tasks[member.id].cancel()
            cog.pending_tasks[member.id] = task


class _CrewStartedView(TintedView):
    def __init__(self, data: dict, members: list, end_timestamp: int, currency_name: str):
        super().__init__(timeout=None)
        names = ", ".join(m.display_name for m in members)
        body = (
            f"## 👥 Crew Robbery - In Progress\n"
            f"The crew is in. No turning back now.\n\n"
            f"**Crew:** {names}\n"
            f"**Results:** <t:{end_timestamp}:R> (<t:{end_timestamp}:f>)\n"
            f"**Potential haul:** {data['min_reward']:,}–{data['max_reward']:,} {currency_name} (split {len(members)} ways)\n"
            f"**Potential loss:** {data['min_loss']:,}–{data['max_loss']:,} {currency_name} (split {len(members)} ways)"
        )
        self.add_item(discord.ui.Container(discord.ui.TextDisplay(body)))


class CrewLobbyView(TintedView):
    """Components v2 lobby for the crew heist."""

    def __init__(self, cog, ctx: commands.Context, data: dict, currency_name: str):
        super().__init__(timeout=LOBBY_TIMEOUT)
        self.cog = cog
        self.ctx = ctx
        self.data = data
        self.currency_name = currency_name
        self.organiser = ctx.author
        self.members: list[discord.Member] = [ctx.author]
        self.message = None
        self.expires_ts = int(
            datetime.datetime.now(datetime.timezone.utc).timestamp() + LOBBY_TIMEOUT
        )
        self._build_content()

    def _build_content(self, disabled: bool = False):
        self.clear_items()
        filled = len(self.members)
        slots = []
        for i in range(CREW_SIZE):
            if i < filled:
                slots.append(f"**{i + 1}.** {self.members[i].display_name} ✅")
            else:
                slots.append(f"**{i + 1}.** *Waiting...*")

        expires_ts = self.expires_ts
        body = (
            f"## 👥 Crew Robbery - Lobby\n"
            f"Need {CREW_SIZE} players to begin. Lobby closes <t:{expires_ts}:R>.\n\n"
            f"**Potential haul:** {self.data['min_reward']:,}–{self.data['max_reward']:,} {self.currency_name}\n"
            f"**Split:** ~{self.data['min_reward'] // CREW_SIZE:,}-{self.data['max_reward'] // CREW_SIZE:,} per person\n"
            f"**Risk:** {_risk_indicator(self.data['police_chance'], self.data['risk'])}\n\n"
            + "\n".join(slots)
        )

        join_btn = _JoinCrewBtn(self, disabled=disabled or filled >= CREW_SIZE)
        begin_btn = _BeginCrewBtn(self, disabled=disabled or filled < CREW_SIZE)
        begin_btn.label = f"Begin Heist ({filled}/{CREW_SIZE})"

        action_row = discord.ui.ActionRow(join_btn, begin_btn)
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(body),
                discord.ui.Separator(),
                action_row,
            )
        )

    async def on_timeout(self):
        self._build_content(disabled=True)
        if self.message:
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(view=self)
        for member in self.members:
            with contextlib.suppress(Exception):
                active = await self.cog.config.user(member).active_heist()
                if active and active.get("lobby"):
                    await self.cog.config.user(member).active_heist.clear()
