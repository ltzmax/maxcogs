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

from ..core.tint import TintedView


class _ConfirmYesBtn(discord.ui.Button):
    def __init__(self, cv: "ConfirmLayoutView"):
        super().__init__(label="Yes", style=discord.ButtonStyle.success)
        self.cv = cv

    async def callback(self, interaction: discord.Interaction):
        self.cv.confirmed = True
        self.cv._disable()
        await interaction.response.edit_message(view=self.cv)
        self.cv.stop()


class _ConfirmNoBtn(discord.ui.Button):
    def __init__(self, cv: "ConfirmLayoutView"):
        super().__init__(label="No", style=discord.ButtonStyle.danger)
        self.cv = cv

    async def callback(self, interaction: discord.Interaction):
        self.cv.confirmed = False
        self.cv._disable()
        await interaction.response.edit_message(view=self.cv)
        self.cv.stop()


class ConfirmLayoutView(TintedView):
    """Components v2 confirm view."""

    def __init__(self, user: discord.User, body_text: str, timeout: int = 60):
        super().__init__(timeout=timeout)
        self.user = user
        self.confirmed: bool | None = None
        self.message = None
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(body_text),
                discord.ui.Separator(),
                discord.ui.ActionRow(_ConfirmYesBtn(self), _ConfirmNoBtn(self)),
            )
        )

    def _disable(self):
        for item in self.children:
            item.disabled = True

    async def on_timeout(self):
        self.confirmed = None
        self._disable()
        if self.message:
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(view=self)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message(
                "You are not the author of this.", ephemeral=True
            )
            return False
        return True


class _ConfirmDebtView(discord.ui.View):
    """Lightweight confirm used inside ephemeral followup for debt warning."""

    def __init__(self, user: discord.User, timeout: int = 60):
        super().__init__(timeout=timeout)
        self.user = user
        self.confirmed: bool | None = None
        self.message = None

    @discord.ui.button(label="Proceed anyway", style=discord.ButtonStyle.danger)
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.confirmed = True
        for item in self.children:
            item.disabled = True
        await interaction.response.edit_message(view=self)
        self.stop()

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def no(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.confirmed = False
        for item in self.children:
            item.disabled = True
        await interaction.response.edit_message(view=self)
        self.stop()

    async def on_timeout(self):
        self.confirmed = None
        for item in self.children:
            item.disabled = True
        if self.message:
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(view=self)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user.id:
            await interaction.response.send_message(
                "You are not the author of this.", ephemeral=True
            )
            return False
        return True
