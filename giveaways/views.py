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

import re
from typing import TYPE_CHECKING

import discord
from redbot.core.utils.chat_formatting import humanize_number

from .levels import level_text
from .storage import Giveaway
from .utils import mentions, role_mentions


if TYPE_CHECKING:
    from .giveaways import Giveaways


class EnterButton(discord.ui.DynamicItem[discord.ui.Button], template=r"giveaways:enter"):
    def __init__(self, emoji: str | None = None, *, disabled: bool = False) -> None:
        super().__init__(
            discord.ui.Button(
                label="Enter",
                emoji=emoji,
                style=discord.ButtonStyle.primary,
                custom_id="giveaways:enter",
                disabled=disabled,
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
        /,
    ) -> "EnterButton":
        return cls()

    async def callback(self, interaction: discord.Interaction) -> None:
        cog: Giveaways | None = interaction.client.get_cog("Giveaways")
        if cog is None:
            return await interaction.response.send_message(
                "Giveaways are turned off right now.", ephemeral=True
            )
        await cog.enter(interaction)


class LeaveView(discord.ui.View):
    def __init__(self, cog: "Giveaways", gw: Giveaway) -> None:
        super().__init__(timeout=60)
        self.cog = cog
        self.gw = gw

    @discord.ui.button(label="Leave giveaway", style=discord.ButtonStyle.danger)
    async def leave(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        text = self.cog.leave(self.gw, interaction.user.id)
        await interaction.response.edit_message(content=text, view=None)
        self.stop()


class GiveawayView(discord.ui.LayoutView):
    def __init__(
        self,
        gw: Giveaway,
        colour: discord.Colour,
        *,
        image_url: str | None = None,
        preview: bool = False,
    ) -> None:
        super().__init__(timeout=None)
        if gw.ping_role and not gw.ended and not preview:
            self.add_item(discord.ui.TextDisplay(f"<@&{gw.ping_role}>"))
        container = discord.ui.Container(
            accent_colour=discord.Colour.dark_grey() if gw.ended else colour
        )
        if gw.image:
            media = discord.MediaGalleryItem(image_url or f"attachment://{gw.image}")
            container.add_item(discord.ui.MediaGallery(media))
        container.add_item(discord.ui.TextDisplay(f"## {gw.emoji} {gw.title}\n### {gw.prize}"))
        container.add_item(discord.ui.Separator())
        container.add_item(discord.ui.TextDisplay("\n".join(self.details(gw))))
        container.add_item(discord.ui.Separator())
        count = len(gw.entries)
        entries = f"{humanize_number(count)} {'entry' if count == 1 else 'entries'}"
        container.add_item(discord.ui.TextDisplay(f"-# {entries}"))
        if not gw.ended:
            container.add_item(discord.ui.ActionRow(EnterButton(gw.emoji, disabled=preview)))
        self.add_item(container)

    @staticmethod
    def details(gw: Giveaway) -> list[str]:
        if gw.ended:
            lines = [f"**Ended:** <t:{gw.ends_at}:R>"]
            name = "Winner" if len(gw.won) < 2 else "Winners"
            lines.append(f"**{name}:** {mentions(gw.won) or 'Nobody could win'}")
        else:
            lines = [f"**Ends:** <t:{gw.ends_at}:R> (<t:{gw.ends_at}:f>)"]
            lines.append(f"**Winners:** {gw.winners}")
        if gw.host_id:
            lines.append(f"**Hosted by:** <@{gw.host_id}>")
        if gw.required_roles and not gw.ended:
            lines.append(f"**Who can enter:** {role_mentions(gw.required_roles)}")
        if gw.level and not gw.ended:
            lines.append(f"**You need:** {level_text(gw.level)}")
        return lines


class ResultView(discord.ui.LayoutView):
    def __init__(self, gw: Giveaway, title: str, text: str, colour: discord.Colour) -> None:
        super().__init__(timeout=None)
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(f"## {gw.emoji} {title}\n{text}"),
                discord.ui.Separator(),
                discord.ui.ActionRow(discord.ui.Button(label="Go to giveaway", url=gw.url)),
                accent_colour=colour,
            )
        )
