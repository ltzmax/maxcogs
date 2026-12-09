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
from collections.abc import Awaitable, Callable
from typing import Any

import discord
import emoji
from redbot.core import commands
from redbot.core.utils.chat_formatting import humanize_number, humanize_timedelta

from ..messages import (
    MAX_LENGTH,
    MAX_VARIANTS,
    SAMPLES,
    TYPES,
    is_custom,
    parse_variants,
    pick,
    render,
    variants,
)
from ..utils import (
    channel_problem,
    check_reaction,
    compact_duration,
    parse_duration,
    parse_ints,
    shorten,
)


PAGES: dict[str, str] = {
    "overview": "Overview",
    "toggles": "Toggles",
    "general": "General",
    "messages": "Messages",
    "goals": "Goals",
    "roles": "Roles",
}

TOGGLES: tuple[tuple[str, str], ...] = (
    ("enabled", "Counting"),
    ("reactions", "Reactions"),
    ("silent", "Silent"),
    ("block_consecutive", "Block same user"),
    ("ruin_mode", "Ruin mode"),
    ("notify_wrong", "Wrong replies"),
    ("notify_edit", "Edit replies"),
    ("delete_replies", "Delete replies"),
    ("progress", "Progress"),
    ("delete_progress_message", "Delete progress"),
    ("delete_goal_message", "Delete goals"),
)

MAX_GOALS = 50
Handler = Callable[[discord.Interaction, str], Awaitable[str | None]]


class ValueModal(discord.ui.Modal):
    def __init__(
        self,
        panel: "SettingsPanel",
        title: str,
        label: str,
        handler: Handler,
        *,
        default: str = "",
        placeholder: str | None = None,
        paragraph: bool = False,
        max_length: int = 100,
        required: bool = True,
    ) -> None:
        super().__init__(title=title, timeout=300)
        self.panel = panel
        self.handler = handler
        self.field = discord.ui.TextInput(
            label=label,
            default=default,
            placeholder=placeholder,
            style=discord.TextStyle.paragraph if paragraph else discord.TextStyle.short,
            max_length=max_length,
            required=required,
        )
        self.add_item(self.field)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        error = await self.handler(interaction, self.field.value.strip())
        if error:
            return await interaction.response.send_message(error, ephemeral=True)
        await self.panel.redraw(interaction)


class SettingsPanel(discord.ui.LayoutView):
    def __init__(self, cog, ctx: commands.Context) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.ctx = ctx
        self.guild = ctx.guild
        self.settings = cog.settings
        self.page = "overview"
        self.kind = "wrong"
        self.cfg: dict[str, Any] = {}
        self.colour = discord.Colour.blurple()
        self.message: discord.Message | None = None

    async def start(self) -> None:
        self.colour = await self.ctx.embed_color()
        await self.build()
        self.message = await self.ctx.send(view=self)

    async def build(self) -> None:
        self.cfg = await self.settings.get(self.guild)
        self.clear_items()
        container = discord.ui.Container(accent_colour=self.colour)
        for item in getattr(self, f"_page_{self.page}")():
            container.add_item(item)
        container.add_item(discord.ui.Separator())
        container.add_item(self._nav())
        self.add_item(container)

    async def redraw(self, interaction: discord.Interaction) -> None:
        await self.build()
        if interaction.response.is_done():
            await interaction.edit_original_response(view=self)
        else:
            await interaction.response.edit_message(view=self)

    async def fail(self, interaction: discord.Interaction, text: str) -> None:
        await self.redraw(interaction)
        await interaction.followup.send(text, ephemeral=True)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.ctx.author.id or await self.ctx.bot.is_owner(
            interaction.user
        ):
            return True
        await interaction.response.send_message(
            f"This panel isn't yours. Use `{self.ctx.clean_prefix}countingset panel` to open your own.",
            ephemeral=True,
        )
        return False

    async def on_timeout(self) -> None:
        for child in self.walk_children():
            if isinstance(child, (discord.ui.Button, discord.ui.Select)):
                child.disabled = True
        if self.message:
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(view=self)

    def _nav(self) -> discord.ui.ActionRow:
        select = discord.ui.Select(
            placeholder="Choose a page",
            options=[
                discord.SelectOption(label=label, value=key, default=key == self.page)
                for key, label in PAGES.items()
            ],
        )

        async def callback(interaction: discord.Interaction) -> None:
            self.page = select.values[0]
            await self.redraw(interaction)

        select.callback = callback
        return discord.ui.ActionRow(select)

    def _button(
        self,
        label: str,
        callback: Callable[[discord.Interaction], Awaitable[None]],
        style: discord.ButtonStyle = discord.ButtonStyle.secondary,
    ) -> discord.ui.Button:
        button = discord.ui.Button(label=label, style=style)
        button.callback = callback
        return button

    def _modal_button(
        self,
        label: str,
        title: str,
        field: str,
        handler: Handler,
        default: str = "",
        **options: Any,
    ) -> discord.ui.Button:
        async def callback(interaction: discord.Interaction) -> None:
            await interaction.response.send_modal(
                ValueModal(self, title, field, handler, default=default, **options)
            )

        return self._button(label, callback)

    def _channel(self) -> discord.abc.GuildChannel | None:
        channel_id = self.cfg["channel"]
        return self.guild.get_channel(channel_id) if channel_id else None

    def _roles(self, ids: list[int]) -> list[discord.Role]:
        return [role for role in map(self.guild.get_role, ids) if role is not None]

    def _page_overview(self) -> list[discord.ui.Item]:
        cfg = self.cfg
        channel = self._channel()
        role = self.guild.get_role(cfg["ruin_role_id"]) if cfg["ruin_role_id"] else None
        duration = cfg["ruin_role_duration"]
        custom = [TYPES[key].label for key in TYPES if is_custom(cfg, key)]
        goals = ", ".join(humanize_number(g) for g in cfg["goals"][:10]) or "None"
        lines = [
            f"**Status:** {'✅ On' if cfg['enabled'] else '❌ Off'}",
            f"**Channel:** {channel.mention if channel else 'Not set'}",
            f"**Count:** {humanize_number(cfg['count'])} (next {humanize_number(cfg['count'] + 1)})",
            f"**Reaction:** {cfg['reaction_emoji'] if cfg['reactions'] else 'Off'}",
            f"**Reply lifetime:** {cfg['reply_lifetime']}s"
            f"{'' if cfg['delete_replies'] else ' (replies stay)'}",
            f"**Minimum account age:** {cfg['min_account_age'] or 'Off'}"
            f"{' days' if cfg['min_account_age'] else ''}",
            f"**Goals:** {goals}",
            f"**Ruin mode:** {'On' if cfg['ruin_mode'] else 'Off'}"
            + (
                f" · {role.name}"
                + (f" for {humanize_timedelta(seconds=duration)}" if duration else "")
                if role
                else ""
            ),
            f"**Custom messages:** {', '.join(custom) or 'None, using the defaults'}",
        ]
        return [
            discord.ui.TextDisplay("## 🔢 Counting"),
            discord.ui.TextDisplay("\n".join(lines)),
        ]

    def _page_toggles(self) -> list[discord.ui.Item]:
        rows = [discord.ui.ActionRow() for _ in range(3)]
        for index, (key, label) in enumerate(TOGGLES):
            rows[index // 4].add_item(self._toggle(key, label))
        return [
            discord.ui.TextDisplay(
                "## ⚙️ Toggles\nGreen is on, red is off. Changes save instantly."
            ),
            *rows,
        ]

    def _toggle(self, key: str, label: str) -> discord.ui.Button:
        async def callback(interaction: discord.Interaction) -> None:
            await self.settings.set(self.guild, **{key: not self.cfg[key]})
            await self.redraw(interaction)

        on = self.cfg[key]
        return self._button(
            label, callback, discord.ButtonStyle.success if on else discord.ButtonStyle.danger
        )

    def _page_general(self) -> list[discord.ui.Item]:
        cfg = self.cfg
        channel = self._channel()
        select = discord.ui.ChannelSelect(
            channel_types=[discord.ChannelType.text],
            placeholder="Counting channel",
            min_values=0,
            max_values=1,
            default_values=[channel] if channel else [],
        )

        async def on_channel(interaction: discord.Interaction) -> None:
            if not select.values:
                await self.settings.set(self.guild, channel=None)
                return await self.redraw(interaction)
            chosen = self.guild.get_channel(select.values[0].id)
            problem = channel_problem(chosen, self.guild.me) if chosen else "Channel not found."
            if problem:
                return await self.fail(interaction, problem)
            await self.settings.set(self.guild, channel=chosen.id)
            await self.redraw(interaction)

        select.callback = on_channel
        buttons = discord.ui.ActionRow(
            self._modal_button(
                "Reaction emoji",
                "Reaction emoji",
                "Emoji or :shortcode:",
                self._set_emoji,
                cfg["reaction_emoji"],
            ),
            self._modal_button(
                "Reply lifetime",
                "Reply lifetime",
                "Seconds before replies are deleted (3-300)",
                self._set_lifetime,
                str(cfg["reply_lifetime"]),
                max_length=3,
            ),
            self._modal_button(
                "Minimum account age",
                "Minimum account age",
                "Days (0 turns it off, max 365)",
                self._set_min_age,
                str(cfg["min_account_age"]),
                max_length=3,
            ),
        )
        return [
            discord.ui.TextDisplay(
                "## 🛠️ General\n"
                f"**Reaction emoji:** {cfg['reaction_emoji']}\n"
                f"**Reply lifetime:** {cfg['reply_lifetime']}s\n"
                f"**Minimum account age:** {cfg['min_account_age']} days"
            ),
            discord.ui.ActionRow(select),
            buttons,
        ]

    async def _set_emoji(self, interaction: discord.Interaction, value: str) -> str | None:
        await interaction.response.defer()
        text = emoji.emojize(value, language="alias") if value.startswith(":") else value
        if not await check_reaction(interaction.message, text):
            await interaction.followup.send(
                f"I can't use `{shorten(value, 40)}` as a reaction.", ephemeral=True
            )
            return None
        await self.settings.set(self.guild, reaction_emoji=text)
        return None

    async def _set_lifetime(self, interaction: discord.Interaction, value: str) -> str | None:
        if not value.isdigit() or not 3 <= int(value) <= 300:
            return "Enter a number of seconds between 3 and 300."
        await self.settings.set(self.guild, reply_lifetime=int(value))
        return None

    async def _set_min_age(self, interaction: discord.Interaction, value: str) -> str | None:
        if not value.isdigit() or int(value) > 365:
            return "Enter a number of days between 0 and 365."
        await self.settings.set(self.guild, min_account_age=int(value))
        return None

    def _page_messages(self) -> list[discord.ui.Item]:
        cfg = self.cfg
        spec = TYPES[self.kind]
        select = discord.ui.Select(
            placeholder="Choose a message",
            options=[
                discord.SelectOption(
                    label=t.label + (" ✏️" if is_custom(cfg, t.key) else ""),
                    value=t.key,
                    description=shorten(t.when, 100),
                    default=t.key == self.kind,
                )
                for t in TYPES.values()
            ],
        )

        async def on_kind(interaction: discord.Interaction) -> None:
            self.kind = select.values[0]
            await self.redraw(interaction)

        select.callback = on_kind
        options = variants(cfg, self.kind)
        listed = "\n".join(f"- {shorten(option, 90)}" for option in options)
        placeholders = " ".join(f"`{{{name}}}`" for name in spec.placeholders)
        source = "Custom" if is_custom(cfg, self.kind) else "Default"
        buttons = discord.ui.ActionRow(
            self._modal_button(
                "Edit",
                f"Edit: {spec.label}",
                "One message per line",
                self._set_messages,
                "\n".join(options),
                placeholder="A random line is used each time. Leave empty for the defaults.",
                paragraph=True,
                max_length=MAX_VARIANTS * (MAX_LENGTH + 1),
                required=False,
            ),
            self._button("Preview", self._preview),
            self._button("Reset to default", self._reset_messages, discord.ButtonStyle.danger),
        )
        return [
            discord.ui.TextDisplay(
                f"## 💬 {spec.label}\n{spec.when}\n"
                f"**Placeholders:** {placeholders}\n"
                f"**{source} messages** (one is picked at random):\n{listed}"
            ),
            discord.ui.ActionRow(select),
            buttons,
        ]

    async def _set_messages(self, interaction: discord.Interaction, value: str) -> str | None:
        try:
            lines = parse_variants(self.kind, value)
        except ValueError as e:
            return str(e)
        messages = dict(self.cfg["messages"])
        if lines and lines != list(TYPES[self.kind].defaults):
            messages[self.kind] = lines
        else:
            messages.pop(self.kind, None)
        await self.settings.set(self.guild, messages=messages)
        return None

    async def _reset_messages(self, interaction: discord.Interaction) -> None:
        messages = dict(self.cfg["messages"])
        messages.pop(self.kind, None)
        await self.settings.set(self.guild, messages=messages)
        await self.redraw(interaction)

    async def _preview(self, interaction: discord.Interaction) -> None:
        text = render(
            pick(variants(self.cfg, self.kind)), user=interaction.user.mention, **SAMPLES
        )
        await interaction.response.send_message(
            text, ephemeral=True, allowed_mentions=discord.AllowedMentions.none()
        )

    def _page_goals(self) -> list[discord.ui.Item]:
        cfg = self.cfg
        goals = cfg["goals"]
        shown = ", ".join(humanize_number(g) for g in goals[:25]) or "None"
        if len(goals) > 25:
            shown += f" and {len(goals) - 25} more"

        async def clear(interaction: discord.Interaction) -> None:
            await self.settings.set(self.guild, goals=[])
            await self.redraw(interaction)

        return [
            discord.ui.TextDisplay(
                "## 🎯 Goals\n"
                f"**Goals:** {shown}\n"
                f"**Progress interval:** every {cfg['progress_interval']} counts\n"
                "-# A goal is removed once it has been reached."
            ),
            discord.ui.ActionRow(
                self._modal_button(
                    "Add goals",
                    "Add goals",
                    "Numbers separated by spaces",
                    self._add_goals,
                    placeholder="100 500 1000",
                ),
                self._modal_button(
                    "Remove goals",
                    "Remove goals",
                    "Numbers separated by spaces",
                    self._remove_goals,
                ),
                self._button("Clear goals", clear, discord.ButtonStyle.danger),
                self._modal_button(
                    "Progress interval",
                    "Progress interval",
                    "Send progress every N counts (1-100)",
                    self._set_interval,
                    str(cfg["progress_interval"]),
                    max_length=3,
                ),
            ),
        ]

    async def _add_goals(self, interaction: discord.Interaction, value: str) -> str | None:
        try:
            numbers = parse_ints(value)
        except ValueError as e:
            return str(e)
        if any(not 1 <= n <= 10**15 for n in numbers):
            return "Goals must be between 1 and 1,000,000,000,000,000."
        goals = sorted(set(self.cfg["goals"]) | set(numbers))
        if len(goals) > MAX_GOALS:
            return f"You can have up to {MAX_GOALS} goals."
        await self.settings.set(self.guild, goals=goals)
        return None

    async def _remove_goals(self, interaction: discord.Interaction, value: str) -> str | None:
        try:
            numbers = set(parse_ints(value))
        except ValueError as e:
            return str(e)
        await self.settings.set(
            self.guild, goals=[g for g in self.cfg["goals"] if g not in numbers]
        )
        return None

    async def _set_interval(self, interaction: discord.Interaction, value: str) -> str | None:
        if not value.isdigit() or not 1 <= int(value) <= 100:
            return "Enter a number between 1 and 100."
        await self.settings.set(self.guild, progress_interval=int(value))
        return None

    def _page_roles(self) -> list[discord.ui.Item]:
        cfg = self.cfg
        ruin = self._roles([cfg["ruin_role_id"]] if cfg["ruin_role_id"] else [])
        duration = cfg["ruin_role_duration"]
        ruin_select = discord.ui.RoleSelect(
            placeholder="Ruin role",
            min_values=0,
            max_values=1,
            default_values=ruin,
        )
        exempt_select = discord.ui.RoleSelect(
            placeholder="Roles that never get the ruin role",
            min_values=0,
            max_values=25,
            default_values=self._roles(cfg["ruin_exempt_roles"]),
        )
        reset_select = discord.ui.RoleSelect(
            placeholder="Roles allowed to reset the count",
            min_values=0,
            max_values=25,
            default_values=self._roles(cfg["reset_roles"]),
        )

        async def on_ruin(interaction: discord.Interaction) -> None:
            if not ruin_select.values:
                await self.settings.set(
                    self.guild, ruin_role_id=None, ruin_role_duration=None, temp_roles={}
                )
                return await self.redraw(interaction)
            role = ruin_select.values[0]
            me, user = self.guild.me, interaction.user
            if role >= me.top_role:
                return await self.fail(
                    interaction, f"**{role.name}** must be below my highest role."
                )
            if user != self.guild.owner and role >= user.top_role:
                return await self.fail(
                    interaction, f"**{role.name}** must be below your highest role."
                )
            await self.settings.set(self.guild, ruin_role_id=role.id)
            await self.redraw(interaction)

        async def on_exempt(interaction: discord.Interaction) -> None:
            await self.settings.set(
                self.guild, ruin_exempt_roles=[role.id for role in exempt_select.values]
            )
            await self.redraw(interaction)

        async def on_reset(interaction: discord.Interaction) -> None:
            if interaction.user != self.guild.owner and not await self.ctx.bot.is_owner(
                interaction.user
            ):
                return await self.fail(
                    interaction, "Only the server owner can change the reset roles."
                )
            await self.settings.set(
                self.guild, reset_roles=[role.id for role in reset_select.values]
            )
            await self.redraw(interaction)

        ruin_select.callback = on_ruin
        exempt_select.callback = on_exempt
        reset_select.callback = on_reset

        def names(roles: list[discord.Role]) -> str:
            return ", ".join(role.name for role in roles) or "None"

        return [
            discord.ui.TextDisplay(
                "## 🎭 Roles\n"
                f"**Ruin role:** {names(ruin)} "
                f"({humanize_timedelta(seconds=duration) if duration else 'permanent'})\n"
                f"**Exempt roles:** {names(self._roles(cfg['ruin_exempt_roles']))}\n"
                f"**Reset roles:** {names(self._roles(cfg['reset_roles']))}\n"
                "-# Reset roles can only be changed by the server owner."
            ),
            discord.ui.ActionRow(ruin_select),
            discord.ui.ActionRow(exempt_select),
            discord.ui.ActionRow(reset_select),
            discord.ui.ActionRow(
                self._modal_button(
                    "Ruin role duration",
                    "Ruin role duration",
                    "Like 30m, 2h or 1d (off for permanent)",
                    self._set_duration,
                    compact_duration(duration) if duration else "",
                    required=False,
                )
            ),
        ]

    async def _set_duration(self, interaction: discord.Interaction, value: str) -> str | None:
        if value.lower() in {"", "off", "none", "0"}:
            seconds = None
        else:
            try:
                seconds = parse_duration(value)
            except ValueError as e:
                return str(e)
        await self.settings.set(self.guild, ruin_role_duration=seconds)
        return None
