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

import discord
from red_commons.logging import getLogger


log = getLogger("red.maxcogs.enforce.views")


class AcceptView(discord.ui.View):
    """Accept view with timeout"""

    def __init__(self, cog, author: discord.abc.User):
        super().__init__(timeout=120)
        self.cog = cog
        self.author = author
        self.original_message: discord.Message | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author.id:
            await interaction.response.send_message(
                "This prompt isn't for you. Run a command to get your own.", ephemeral=True
            )
            return False
        return True

    async def on_timeout(self) -> None:
        """Disable buttons when view times out"""
        for item in self.children:
            if isinstance(item, discord.ui.Button):
                item.disabled = True
        if self.original_message is None:
            return
        with contextlib.suppress(discord.HTTPException):
            await self.original_message.edit(view=self)

    @discord.ui.button(label="Accept Terms", style=discord.ButtonStyle.green, emoji="✅")
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.cog.mark_accepted(interaction.user, int(interaction.created_at.timestamp()))
        button.disabled = True
        self.stop()
        accepted_embed = discord.Embed(
            title="Thank you!",
            description=(
                "You have accepted the Terms of Service and Privacy Policy.\n"
                "You may now use all commands. Run your command again."
            ),
            color=0xB1FF00,
        )
        try:
            await interaction.response.edit_message(embed=accepted_embed, view=self)
        except discord.HTTPException as e:
            log.info("Could not edit message on accept: %s", e)
            if not interaction.response.is_done():
                await interaction.response.send_message(embed=accepted_embed, ephemeral=True)
