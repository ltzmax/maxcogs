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
import re
from typing import TYPE_CHECKING

import discord
from redbot.core import commands

from . import render


if TYPE_CHECKING:
    from .imgwelcome import ImgWelcome

class WaveButton(discord.ui.DynamicItem[discord.ui.Button], template=r"imgw:wave:(?P<uid>[0-9]+)"):
    def __init__(self, user_id: int):
        super().__init__(
            discord.ui.Button(
                label="Say hi",
                emoji="👋",
                style=discord.ButtonStyle.secondary,
                custom_id=f"imgw:wave:{user_id}",
            )
        )
        self.user_id = user_id

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str]
    ) -> "WaveButton":
        return cls(int(match["uid"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("ImgWelcome")
        if cog is None:
            return await interaction.response.send_message(
                "This button isn't active.", ephemeral=True
            )
        if interaction.user.id == self.user_id:
            return await interaction.response.send_message(
                "You can't wave at yourself. 👋", ephemeral=True
            )
        problem = cog.wave(interaction.message.id, interaction.user.id)
        if problem:
            return await interaction.response.send_message(problem, ephemeral=True)
        target = f"<@{self.user_id}>"
        mentions = discord.AllowedMentions(users=[discord.Object(self.user_id)])
        if interaction.guild and not await cog.config.guild(interaction.guild).ping():
            mentions = discord.AllowedMentions.none()
            member = interaction.guild.get_member(self.user_id)
            if member:
                shown, _ = await cog.safe_names(member)
                target = f"**{discord.utils.escape_markdown(shown)}**"
        clicker = interaction.user.display_name
        if isinstance(interaction.user, discord.Member):
            clicker, _ = await cog.safe_names(interaction.user)
        await interaction.response.send_message(
            f"👋 **{discord.utils.escape_markdown(clicker)}** says hi to {target}!",
            allowed_mentions=mentions,
        )


class FontSelect(discord.ui.Select["FontPicker"]):
    def __init__(self, selected: str):
        super().__init__(
            placeholder="Choose a font to preview",
            options=[
                discord.SelectOption(
                    label=key.title(), value=key, description=label, default=key == selected
                )
                for key, (label, _) in render.FONTS.items()
            ],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.view.preview(interaction, self.values[0])


class FontPicker(discord.ui.LayoutView):
    def __init__(self, cog: ImgWelcome, ctx: commands.Context, current: str, colour):
        super().__init__(timeout=180)
        self.cog = cog
        self.ctx = ctx
        self.current = current
        self.selected = current
        self.colour = colour
        self.can_attach = ctx.channel.permissions_for(ctx.me).attach_files
        self.message: discord.Message | None = None
        self.image = "fonts.png"

    def label(self, key: str) -> str:
        return render.describe(key)

    def draw(self, header: str, *, controls: bool = True) -> None:
        self.clear_items()
        box = discord.ui.Container(discord.ui.TextDisplay(header), accent_colour=self.colour)
        if self.can_attach:
            box.add_item(
                discord.ui.MediaGallery(discord.MediaGalleryItem(f"attachment://{self.image}"))
            )
        if controls:
            confirm = discord.ui.Button(
                label="Confirm",
                style=discord.ButtonStyle.success,
                disabled=self.selected == self.current,
            )
            confirm.callback = self.confirm
            cancel = discord.ui.Button(label="Cancel", style=discord.ButtonStyle.secondary)
            cancel.callback = self.cancel
            box.add_item(discord.ui.ActionRow(FontSelect(self.selected)))
            box.add_item(discord.ui.ActionRow(confirm, cancel))
        self.add_item(box)

    def intro(self) -> str:
        return (
            "## Fonts\n"
            f"Current font: **{self.label(self.current)}**\n"
            "-# Pick one from the menu to preview it on your own card, then press Confirm."
        )

    async def start(self) -> None:
        self.draw(self.intro())
        if self.can_attach:
            sheet = await asyncio.to_thread(render.font_sheet)
            file = discord.File(io.BytesIO(sheet), "fonts.png")
            self.message = await self.ctx.send(view=self, file=file)
        else:
            self.message = await self.ctx.send(view=self)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.ctx.author.id:
            await interaction.response.send_message(
                "Only the person who ran the command can use this.", ephemeral=True
            )
            return False
        return True

    async def preview(self, interaction: discord.Interaction, key: str) -> None:
        self.selected = key
        header = (
            f"## {self.label(key)}\n"
            f"Current font: **{self.label(self.current)}**\n"
            f"-# Press Confirm to use **{self.label(key)}**."
        )
        if not self.can_attach:
            self.draw(header)
            return await interaction.response.edit_message(view=self)
        await interaction.response.defer()
        _, file = await self.cog.build(interaction.user, "join", font=key)
        self.image = file.filename
        self.draw(header)
        await interaction.edit_original_response(view=self, attachments=[file])

    async def confirm(self, interaction: discord.Interaction) -> None:
        await self.cog.config.guild(self.ctx.guild).font.set(self.selected)
        self.current = self.selected
        self.draw(f"## Font set to {self.label(self.selected)}", controls=False)
        self.stop()
        await interaction.response.edit_message(view=self)

    async def cancel(self, interaction: discord.Interaction) -> None:
        self.selected = self.current
        self.draw(
            f"## No changes\nThe font is still **{self.label(self.current)}**.", controls=False
        )
        self.stop()
        await interaction.response.edit_message(view=self)

    async def on_timeout(self) -> None:
        if self.message is None:
            return
        self.draw(f"## Fonts\nThe font is still **{self.label(self.current)}**.", controls=False)
        with contextlib.suppress(discord.HTTPException):
            await self.message.edit(view=self)
