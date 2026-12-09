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

import asyncio
import contextlib
import io
from datetime import datetime

import discord
from red_commons.logging import getLogger
from redbot.core import commands

from . import stats as st


log = getLogger("red.maxcogs.autopublisher.views")

ACCENT = discord.Colour(0x7C5CFF)
CHART_NAME = "chart.png"
RANGES = (7, 30, 90)
NEEDED = {
    "view_channel": "View Channel",
    "send_messages": "Send Messages",
    "read_message_history": "Read Message History",
    "manage_messages": "Manage Messages",
}


def missing_permissions(channel: discord.TextChannel) -> list[str]:
    perms = channel.permissions_for(channel.guild.me)
    return [label for attr, label in NEEDED.items() if not getattr(perms, attr)]


class _OwnedView(discord.ui.LayoutView):
    """A view only its author (or a bot owner) can use. Greys out on timeout."""

    def __init__(self, ctx: commands.Context, *, timeout: float = 180) -> None:
        super().__init__(timeout=timeout)
        self.ctx = ctx
        self.message: discord.Message | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if (
            interaction.user.id == self.ctx.author.id
            or interaction.user.id in self.ctx.bot.owner_ids
        ):
            return True
        await interaction.response.send_message("This menu isn't yours.", ephemeral=True)
        return False

    async def on_timeout(self) -> None:
        for item in self.walk_children():
            if hasattr(item, "disabled"):
                item.disabled = True
        if self.message:
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(view=self)


class SettingsView(_OwnedView):
    """Settings panel: on/off switch and the ignored news channels."""

    def __init__(self, cog: commands.Cog, ctx: commands.Context) -> None:
        super().__init__(ctx)
        self.cog = cog
        self.mode = "main"
        self.enabled = False
        self.ignored: set[int] = set()

    async def load(self) -> None:
        data = await self.cog.config.guild(self.ctx.guild).all()
        self.enabled = data["toggle"]
        self.ignored = set(data["ignored_channels"])
        self.render()

    def _news_channels(self) -> list[discord.TextChannel]:
        return [c for c in self.ctx.guild.text_channels if c.is_news()]

    def render(self) -> None:
        self.clear_items()
        container = discord.ui.Container(accent_colour=ACCENT)
        (self._render_main if self.mode == "main" else self._render_ignore)(container)
        self.add_item(container)

    def _render_main(self, c: discord.ui.Container) -> None:
        guild = self.ctx.guild
        community = "NEWS" in guild.features
        news = self._news_channels()
        ignored = [ch for ch in news if ch.id in self.ignored]
        active = [ch for ch in news if ch.id not in self.ignored]

        lines = [
            f"**Status** {'✅ Enabled' if self.enabled else '❌ Disabled'}",
            f"**Announcement channels** {len(news)}"
            + (f" · {len(ignored)} ignored" if ignored else ""),
        ]
        if not community:
            lines.append("⚠️ This server has no Announcement channels. Enable Community first.")
        c.add_item(discord.ui.TextDisplay("## 📰 AutoPublisher\n" + "\n".join(lines)))

        if ignored:
            c.add_item(discord.ui.Separator())
            c.add_item(
                discord.ui.TextDisplay(
                    "### Ignored\n" + " ".join(ch.mention for ch in ignored[:25])
                )
            )

        problems = [
            f"{ch.mention} needs {', '.join(m)}" for ch in active if (m := missing_permissions(ch))
        ]
        if problems and self.enabled:
            c.add_item(discord.ui.Separator())
            c.add_item(
                discord.ui.TextDisplay("### ⚠️ Missing permissions\n" + "\n".join(problems[:6]))
            )

        toggle = discord.ui.Button(
            label="Turn off" if self.enabled else "Turn on",
            style=discord.ButtonStyle.danger if self.enabled else discord.ButtonStyle.success,
            disabled=not community,
        )
        toggle.callback = self._toggle
        pick = discord.ui.Button(
            label="Ignored channels", style=discord.ButtonStyle.secondary, disabled=not news
        )
        pick.callback = self._open_ignore
        c.add_item(discord.ui.Separator(visible=False))
        c.add_item(discord.ui.ActionRow(toggle, pick))

    def _render_ignore(self, c: discord.ui.Container) -> None:
        c.add_item(
            discord.ui.TextDisplay(
                "## 📰 Ignored channels\n"
                "Messages in the channels you pick here are **not** published.\n"
                "-# Changes are saved as soon as you pick."
            )
        )
        select = discord.ui.ChannelSelect(
            channel_types=[discord.ChannelType.news],
            placeholder="Choose channels to ignore…",
            min_values=0,
            max_values=25,
            default_values=[
                discord.SelectDefaultValue(id=i, type=discord.SelectDefaultValueType.channel)
                for i in self.ignored
                if self.ctx.guild.get_channel(i)
            ],
        )
        select.callback = self._picked(select)
        c.add_item(discord.ui.ActionRow(select))
        back = discord.ui.Button(label="Back", style=discord.ButtonStyle.secondary)
        back.callback = self._back
        clear = discord.ui.Button(label="Clear all", style=discord.ButtonStyle.danger)
        clear.callback = self._clear
        c.add_item(discord.ui.ActionRow(back, clear))

    async def _redraw(self, interaction: discord.Interaction) -> None:
        self.render()
        await interaction.response.edit_message(view=self)

    async def _toggle(self, interaction: discord.Interaction) -> None:
        self.enabled = not self.enabled
        await self.cog.config.guild(self.ctx.guild).toggle.set(self.enabled)
        await self._redraw(interaction)

    async def _open_ignore(self, interaction: discord.Interaction) -> None:
        self.mode = "ignore"
        await self._redraw(interaction)

    async def _back(self, interaction: discord.Interaction) -> None:
        self.mode = "main"
        await self._redraw(interaction)

    def _picked(self, select: discord.ui.ChannelSelect):
        async def callback(interaction: discord.Interaction) -> None:
            self.ignored = {ch.id for ch in select.values}
            await self.cog.config.guild(self.ctx.guild).ignored_channels.set(sorted(self.ignored))
            await self._redraw(interaction)

        return callback

    async def _clear(self, interaction: discord.Interaction) -> None:
        self.ignored = set()
        await self.cog.config.guild(self.ctx.guild).ignored_channels.set([])
        await self._redraw(interaction)


class StatsView(_OwnedView):
    def __init__(self, cog: commands.Cog, ctx: commands.Context) -> None:
        super().__init__(ctx)
        self.cog = cog
        self.page = "numbers"
        self.days = 30
        self.snap: dict = {}

    async def load(self) -> None:
        self.snap = await st.get_snapshot(self.cog.config)
        self.render()

    def _tabs(self) -> discord.ui.ActionRow:
        row = discord.ui.ActionRow()
        for key, label in (("numbers", "Numbers"), ("chart", "Chart")):
            b = discord.ui.Button(
                label=label,
                style=discord.ButtonStyle.primary
                if self.page == key
                else discord.ButtonStyle.secondary,
                disabled=self.page == key,
            )
            b.callback = self._tab(key)
            row.add_item(b)
        return row

    def render(self) -> None:
        self.clear_items()
        c = discord.ui.Container(accent_colour=ACCENT)
        (self._numbers if self.page == "numbers" else self._chart)(c)
        self.add_item(c)

    def _numbers(self, c: discord.ui.Container) -> None:
        s = self.snap
        rows = (
            ("Today", s["day"]),
            ("This week", s["week"]),
            ("This month", s["month"]),
            ("This year", s["year"]),
            ("All time", s["total"]),
        )
        numbers = "\n".join(f"`{label:<10}` **{n:,}**" for label, n in rows)
        c.add_item(discord.ui.TextDisplay(f"## 📰 Published messages\n{numbers}"))

        recent = st.series(s["history"], 30, s["now"].date())
        counts = [n for _, n in recent]
        extra = []
        if any(counts):
            best_day, best = max(recent, key=lambda p: p[1])
            extra.append(f"**Daily average** {sum(counts) / len(counts):.1f} · last 30 days")
            extra.append(f"**Busiest day** {best:,} · {best_day.strftime('%b')} {best_day.day}")
        if s["last"]:
            ts = int(datetime.fromisoformat(s["last"]).timestamp())
            extra.append(f"**Last published** <t:{ts}:R>")
        if extra:
            c.add_item(discord.ui.Separator())
            c.add_item(discord.ui.TextDisplay("\n".join(extra)))
        r = s["resets"]
        c.add_item(discord.ui.Separator())
        c.add_item(
            discord.ui.TextDisplay(
                "**Resets**\n"
                f"Daily Reset: <t:{r['day']}:R>\n"
                f"Weekly Reset: <t:{r['week']}:R>\n"
                f"Monthly Reset: <t:{r['month']}:R>\n"
                f"Yearly Reset: <t:{r['year']}:R>\n"
            )
        )

        c.add_item(discord.ui.Separator())
        c.add_item(discord.ui.TextDisplay(f"-# Timezone: {s['tz']}"))
        c.add_item(discord.ui.Separator(visible=False))
        c.add_item(self._tabs())

    def _chart(self, c: discord.ui.Container) -> None:
        points = st.series(self.snap["history"], self.days, self.snap["now"].date())
        total = sum(n for _, n in points)
        c.add_item(
            discord.ui.TextDisplay(
                f"## 📈 Published per day\n**{total:,}** in the last {self.days} days"
            )
        )
        c.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem(f"attachment://{CHART_NAME}")))
        c.add_item(discord.ui.Separator(visible=False))
        c.add_item(self._tabs())
        ranges = discord.ui.ActionRow()
        for n in RANGES:
            b = discord.ui.Button(
                label=f"{n}d",
                style=discord.ButtonStyle.primary
                if n == self.days
                else discord.ButtonStyle.secondary,
                disabled=n == self.days,
            )
            b.callback = self._range(n)
            ranges.add_item(b)
        c.add_item(ranges)

    async def _chart_file(self) -> discord.File:
        points = st.series(self.snap["history"], self.days, self.snap["now"].date())
        png = await asyncio.to_thread(st.render_chart, points)
        return discord.File(io.BytesIO(png), filename=CHART_NAME)

    async def first_message(self) -> None:
        self.message = await self.ctx.send(view=self)

    async def _show(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        self.snap = await st.get_snapshot(self.cog.config)
        self.render()
        files = [await self._chart_file()] if self.page == "chart" else []
        await interaction.edit_original_response(view=self, attachments=files)

    def _tab(self, key: str):
        async def callback(interaction: discord.Interaction) -> None:
            self.page = key
            await self._show(interaction)

        return callback

    def _range(self, days: int):
        async def callback(interaction: discord.Interaction) -> None:
            self.days = days
            await self._show(interaction)

        return callback
