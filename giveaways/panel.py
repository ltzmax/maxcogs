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
import time
from functools import partial
from typing import TYPE_CHECKING, Any

import discord
from redbot.core import commands

from .levels import MAX_LEVEL, NOT_LOADED, level_text, levelup_loaded
from .storage import DEFAULT_EMOJI, DEFAULT_TITLE, Giveaway
from .utils import channel_problem, image_problem, image_suffix, valid_emoji
from .views import GiveawayView


if TYPE_CHECKING:
    from .giveaways import Giveaways


class TextModal(discord.ui.Modal):
    def __init__(
        self,
        panel: "SettingsPanel",
        key: str,
        title: str,
        hint: str,
        default: str,
        max_length: int,
    ) -> None:
        super().__init__(title=title, timeout=300)
        self.panel = panel
        self.key = key
        self.default = default
        self.field = discord.ui.TextInput(
            default=panel.cfg[key], max_length=max_length, required=False
        )
        self.add_item(discord.ui.Label(text=title, description=hint, component=self.field))

    async def on_submit(self, interaction: discord.Interaction) -> None:
        value = " ".join(self.field.value.split()) or self.default
        if self.key == "emoji" and not valid_emoji(self.panel.cog.bot, value):
            return await interaction.response.send_message(
                "I can't use that emoji. Use a normal one, or one from a server I'm in.",
                ephemeral=True,
            )
        await self.panel.save(interaction, self.key, value)


class ImageModal(discord.ui.Modal):
    def __init__(self, panel: "SettingsPanel") -> None:
        super().__init__(title="Giveaway image", timeout=600)
        self.panel = panel
        self.upload = discord.ui.FileUpload(required=False, max_values=1)
        self.add_item(
            discord.ui.Label(
                text="Image",
                description="PNG, JPG, GIF or WEBP, up to 8 MB. Leave empty for no image.",
                component=self.upload,
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        storage = self.panel.cog.storage
        guild_id = self.panel.guild.id
        if not self.upload.values:
            async with self.panel.lock:
                await storage.reset_image(guild_id)
                return await self.panel.redraw(interaction)
        attachment = self.upload.values[0]
        problem = image_problem(attachment)
        if problem:
            return await interaction.response.send_message(problem, ephemeral=True)
        await interaction.response.defer()
        try:
            data = await attachment.read()
        except discord.HTTPException:
            return await interaction.followup.send(
                "I couldn't download that image. Try again.", ephemeral=True
            )
        async with self.panel.lock:
            await storage.set_image(guild_id, data, image_suffix(attachment))
            await self.panel.redraw(interaction)


class LevelModal(discord.ui.Modal):
    def __init__(self, panel: "SettingsPanel") -> None:
        super().__init__(title="Level needed to enter", timeout=300)
        self.panel = panel
        self.level = discord.ui.TextInput(
            default=str(panel.cfg["level"] or ""), max_length=10, required=False
        )
        self.add_item(
            discord.ui.Label(
                text="Level",
                description="From the LevelUp cog. Leave empty for no level.",
                component=self.level,
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        text = self.level.value.strip() or "0"
        if not (text.isascii() and text.isdigit() and int(text) <= MAX_LEVEL):
            return await interaction.response.send_message(
                "The level has to be a whole number.", ephemeral=True
            )
        if int(text) and not levelup_loaded(self.panel.cog.bot):
            return await interaction.response.send_message(NOT_LOADED, ephemeral=True)
        await self.panel.save(interaction, "level", int(text))


class SettingsPanel(discord.ui.LayoutView):
    def __init__(self, cog: "Giveaways", ctx: commands.Context) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.ctx = ctx
        self.guild: discord.Guild = ctx.guild
        self.cfg: dict[str, Any] = {}
        self.colour = discord.Colour.blurple()
        self.message: discord.Message | None = None
        self.lock = asyncio.Lock()

    async def start(self) -> None:
        self.colour = await self.ctx.embed_colour()
        await self.build()
        self.message = await self.ctx.send(
            view=self, allowed_mentions=discord.AllowedMentions.none()
        )

    async def build(self) -> None:
        self.cfg = await self.cog.config.guild(self.guild).all()
        self.clear_items()
        box = discord.ui.Container(accent_colour=self.colour)
        box.add_item(discord.ui.TextDisplay("## Giveaway settings"))
        box.add_item(self.row("Title", self.cfg["title"], self.edit_title))
        box.add_item(self.row("Emoji", self.cfg["emoji"], self.edit_emoji))
        image = "Your own image" if self.cfg["image"] else "No image"
        box.add_item(
            self.row("Image", image, self.edit_image, "Change" if self.cfg["image"] else "Add")
        )
        toggle_dms = partial(self.save, key="dm_winners", value=not self.cfg["dm_winners"])
        dms = "Winners get a DM" if self.cfg["dm_winners"] else "Winners don't get a DM"
        box.add_item(
            self.row("DMs", dms, toggle_dms, "Turn off" if self.cfg["dm_winners"] else "Turn on")
        )
        box.add_item(self.row("Level needed", self.level_status(), self.edit_level))
        box.add_item(discord.ui.Separator())
        self.add_channel(box)
        self.add_role(box, "ping_role", "Ping role", "Pinged when a giveaway starts.")
        self.add_roles(
            box,
            "required_roles",
            "Who can enter",
            "Pick one or more roles. Members need at least one of them.",
            "Everyone",
        )
        self.add_roles(
            box,
            "blocked_roles",
            "Who can't enter",
            "Members with one of these roles can't enter or win, also in running giveaways.",
            "Nobody",
        )
        box.add_item(discord.ui.Separator())
        preview = discord.ui.Button(label="Preview", style=discord.ButtonStyle.primary)
        preview.callback = self.preview
        reset = discord.ui.Button(label="Reset all", style=discord.ButtonStyle.danger)
        reset.callback = self.reset
        box.add_item(discord.ui.ActionRow(preview, reset))
        self.add_item(box)

    @staticmethod
    def row(name: str, value: str, callback, label: str = "Change") -> discord.ui.Section:
        button = discord.ui.Button(label=label)
        button.callback = callback
        return discord.ui.Section(discord.ui.TextDisplay(f"**{name}**\n{value}"), accessory=button)

    def add_channel(self, box: discord.ui.Container) -> None:
        channel_id = self.cfg["channel"]
        text = "**Channel**\n-# Where giveaways are posted. Empty means where you use the command."
        if channel_id and self.guild.get_channel(channel_id) is None:
            text += "\n⚠️ The channel you picked is gone, so I use where you type the command."
            channel_id = None
        select = discord.ui.ChannelSelect(
            placeholder="Same channel as the command",
            channel_types=[discord.ChannelType.text, discord.ChannelType.news],
            min_values=0,
            default_values=(
                [discord.Object(channel_id, type=discord.TextChannel)] if channel_id else []
            ),
        )

        async def callback(interaction: discord.Interaction) -> None:
            picked = select.values[0].id if select.values else None
            channel = self.guild.get_channel(picked) if picked else None
            if picked:
                problem = (
                    channel_problem(channel, files=bool(self.cfg["image"]))
                    if channel
                    else "I can't see that channel."
                )
                if problem:
                    async with self.lock:
                        await self.redraw(interaction)
                    return await interaction.followup.send(problem, ephemeral=True)
            await self.save(interaction, "channel", picked)

        select.callback = callback
        box.add_item(discord.ui.TextDisplay(text))
        box.add_item(discord.ui.ActionRow(select))

    def add_role(self, box: discord.ui.Container, key: str, name: str, hint: str) -> None:
        role_id = self.cfg[key]
        if role_id and self.guild.get_role(role_id) is None:
            role_id = None
        select = discord.ui.RoleSelect(
            placeholder="No role",
            min_values=0,
            default_values=[discord.Object(role_id, type=discord.Role)] if role_id else [],
        )

        async def callback(interaction: discord.Interaction) -> None:
            await self.save(interaction, key, select.values[0].id if select.values else None)

        select.callback = callback
        box.add_item(discord.ui.TextDisplay(f"**{name}**\n-# {hint}"))
        box.add_item(discord.ui.ActionRow(select))

    def add_roles(
        self, box: discord.ui.Container, key: str, name: str, hint: str, empty: str
    ) -> None:
        role_ids = [i for i in self.cfg[key] if self.guild.get_role(i)]
        select = discord.ui.RoleSelect(
            placeholder=empty,
            min_values=0,
            max_values=25,
            default_values=[discord.Object(i, type=discord.Role) for i in role_ids],
        )

        async def callback(interaction: discord.Interaction) -> None:
            picked = [role.id for role in select.values if role.id != self.guild.id]
            await self.save(interaction, key, picked)

        select.callback = callback
        box.add_item(discord.ui.TextDisplay(f"**{name}**\n-# {hint}"))
        box.add_item(discord.ui.ActionRow(select))

    def level_status(self) -> str:
        if not self.cfg["level"]:
            return "None"
        text = level_text(self.cfg["level"])
        return text[0].upper() + text[1:]

    async def edit_level(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(LevelModal(self))

    async def save(self, interaction: discord.Interaction, key: str, value: Any) -> None:
        async with self.lock:
            await self.cog.config.guild(self.guild).set_raw(key, value=value)
            await self.redraw(interaction)

    async def redraw(self, interaction: discord.Interaction) -> None:
        await self.build()
        if interaction.response.is_done():
            await interaction.edit_original_response(view=self)
        else:
            await interaction.response.edit_message(view=self)

    async def edit_title(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(
            TextModal(self, "title", "Title", "Shown above the prize.", DEFAULT_TITLE, 80)
        )

    async def edit_emoji(self, interaction: discord.Interaction) -> None:
        hint = "One emoji, for the title and the button."
        await interaction.response.send_modal(
            TextModal(self, "emoji", "Emoji", hint, DEFAULT_EMOJI, 60)
        )

    async def edit_image(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(ImageModal(self))

    async def reset(self, interaction: discord.Interaction) -> None:
        async with self.lock:
            await self.cog.storage.reset_image(self.guild.id)
            await self.cog.config.guild(self.guild).clear()
            await self.redraw(interaction)

    async def preview(self, interaction: discord.Interaction) -> None:
        file = self.cog.storage.image_file(self.cfg["image"])
        gw = Giveaway(
            guild_id=self.guild.id,
            channel_id=0,
            message_id=0,
            host_id=interaction.user.id,
            prize="Your prize",
            title=self.cfg["title"],
            emoji=self.cfg["emoji"],
            winners=1,
            ends_at=int(time.time()) + 3600,
            image=file.filename if file else None,
            required_roles=self.cfg["required_roles"],
            level=self.cfg["level"],
        )
        await interaction.response.send_message(
            view=GiveawayView(gw, self.colour, preview=True),
            file=file or discord.utils.MISSING,
            ephemeral=True,
        )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.ctx.author.id:
            return True
        await interaction.response.send_message(
            "Only the person who opened these settings can use them.", ephemeral=True
        )
        return False

    async def on_timeout(self) -> None:
        for item in self.walk_children():
            if hasattr(item, "disabled"):
                item.disabled = True
        if self.message:
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(view=self)
