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

import discord
from redbot.core import bank, commands

from ..systems import achievements
from .base import OwnedView


class _AchTabBtn(discord.ui.Button):
    def __init__(self, view: "AchievementsView", key: str, label: str):
        emoji, _, text = label.partition(" ")
        super().__init__(
            label=text,
            emoji=emoji,
            style=discord.ButtonStyle.primary
            if key == view.category
            else discord.ButtonStyle.secondary,
        )
        self.ach_view = view
        self.key = key

    async def callback(self, interaction: discord.Interaction) -> None:
        self.ach_view.category = self.key
        self.ach_view._build()
        await interaction.response.edit_message(view=self.ach_view)


class AchievementsView(OwnedView):
    def __init__(self, cog, ctx, member, snap: dict, owned: dict, currency: str):
        super().__init__(cog, ctx, timeout=180)
        self.member = member
        self.snap = snap
        self.owned = owned
        self.currency = currency
        self.category = achievements.CATEGORIES[0][0]
        self._build()

    @classmethod
    async def create(cls, cog, ctx: commands.Context, member=None) -> "AchievementsView":
        member = member or ctx.author
        snap, owned = await achievements.progress(cog, member)
        currency = await bank.get_currency_name(ctx.guild)
        view = cls(cog, ctx, member, snap, owned, currency)
        view.set_colour(await ctx.embed_colour())
        return view

    def _build(self) -> None:
        self.clear_items()
        count, total, earned = achievements.totals(self.owned)
        title = dict(achievements.CATEGORIES)[self.category]
        lines = achievements.category_lines(self.category, self.snap, self.owned, self.currency)
        header = (
            f"## 🏅 Achievements - {self.member.display_name}\n"
            f"**{count}/{total}** unlocked · {earned:,} {self.currency} earned "
            f"{achievements.bar(count, total, 10)}\n\n### {title}"
        )
        tabs_a = [_AchTabBtn(self, k, label) for k, label in achievements.CATEGORIES[:4]]
        tabs_b = [_AchTabBtn(self, k, label) for k, label in achievements.CATEGORIES[4:]]
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(header),
                discord.ui.Separator(),
                discord.ui.TextDisplay("\n\n".join(lines)),
                discord.ui.Separator(),
                discord.ui.ActionRow(*tabs_a),
                discord.ui.ActionRow(*tabs_b),
            )
        )
