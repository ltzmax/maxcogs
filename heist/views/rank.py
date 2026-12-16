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
from redbot.core import commands

from ..systems import ranked
from .base import OwnedView


class _BoardBtn(discord.ui.Button):
    def __init__(self, view: "RankView"):
        super().__init__(
            label="My card" if view.mode == "board" else "Leaderboard",
            emoji="🪪" if view.mode == "board" else "🏆",
            style=discord.ButtonStyle.secondary,
        )
        self.rank_view = view

    async def callback(self, interaction: discord.Interaction) -> None:
        self.rank_view.mode = "card" if self.rank_view.mode == "board" else "board"
        self.rank_view._build()
        await interaction.response.edit_message(view=self.rank_view)


class _ClaimBtn(discord.ui.Button):
    def __init__(self, view: "RankView"):
        super().__init__(
            label=f"Claim {view.pending:,}" if view.pending else "Nothing to claim",
            emoji="🎁",
            style=discord.ButtonStyle.success,
            disabled=view.pending <= 0,
        )
        self.rank_view = view

    async def callback(self, interaction: discord.Interaction) -> None:
        _, message = await ranked.claim_rewards(self.rank_view.cog, interaction.user)
        self.rank_view.pending = await self.rank_view.cog.config.user(
            interaction.user
        ).pending_rewards()
        self.rank_view.notice = message
        self.rank_view._build()
        await interaction.response.edit_message(view=self.rank_view)


class RankView(OwnedView):
    def __init__(self, cog, ctx, data: dict):
        super().__init__(cog, ctx, timeout=180)
        self.data = data
        self.pending = data["pending"]
        self.mode = "card"
        self.notice: str | None = None
        self.reward = data["reward"]
        self._build()

    @classmethod
    async def create(cls, cog, ctx: commands.Context) -> "RankView":
        user_config = cog.config.user(ctx.author)
        season, ends_at = await ranked.season_state(cog)
        rows = await ranked.leaderboard(cog, ctx.guild, limit=10)
        data = {
            "rating": await user_config.rating(),
            "best": await user_config.best_rating(),
            "streak": await user_config.streak(),
            "pending": await user_config.pending_rewards(),
            "reward": (await ranked.tier_rewards(cog))[
                ranked.rank_info(await user_config.rating())["tier"]
            ],
            "season": season,
            "season_name": await ranked.season_name(cog, season),
            "ends_at": ends_at,
            "position": await ranked.position_of(cog, ctx.guild, ctx.author.id),
            "board": [
                (
                    ctx.guild.get_member(uid).display_name
                    if ctx.guild.get_member(uid)
                    else str(uid),
                    rating,
                )
                for uid, rating in rows
            ],
        }
        view = cls(cog, ctx, data)
        view.set_colour(await ctx.embed_colour())
        return view

    def _build(self) -> None:
        self.clear_items()
        data = self.data
        header_lines = f"## 🏆 Heist {ranked.season_title(data['season'], data['season_name'])}\n-# Ends <t:{int(data['ends_at'])}:R>"
        if self.notice:
            header_lines += f"\n{self.notice}"
        parts: list = [discord.ui.TextDisplay(header_lines), discord.ui.Separator()]
        if self.mode == "card":
            info = ranked.rank_info(data["rating"])
            if info["next_floor"]:
                progress = (
                    f"{ranked.rating_bar(info['pct'])} {data['rating']:,}/{info['next_floor']:,}\n"
                    f"-# {info['next_floor'] - data['rating']:,} rating to {info['next_name']}"
                )
            else:
                progress = "Top rank reached."
            position = f"#{data['position']}" if data["position"] else "unranked"
            card = discord.ui.Section(
                discord.ui.TextDisplay(
                    f"### {info['emoji']} {info['name']}\n"
                    f"**{self.ctx.author.display_name}** · {position} in this server\n{progress}"
                ),
                accessory=discord.ui.Thumbnail(self.ctx.author.display_avatar.url),
            )
            parts.append(card)
            parts.append(
                discord.ui.TextDisplay(
                    f"🔥 **Streak** {data['streak']}  ·  🏅 **Best** {data['best']:,}\n"
                    f"🎁 **Season reward** for {info['tier_name']}: {self.reward:,}"
                )
            )
            ladder = " → ".join(e for _, _, e in ranked.TIERS)
            parts.append(discord.ui.TextDisplay(f"-# {ladder}"))
        else:
            medals = ["🥇", "🥈", "🥉"]
            lines = []
            for i, (name, rating) in enumerate(data["board"]):
                marker = medals[i] if i < 3 else f"`{i + 1:>2}.`"
                lines.append(f"{marker} **{name}** · {ranked.rank_label(rating)} · {rating:,}")
            parts.append(
                discord.ui.TextDisplay("\n".join(lines) if lines else "Nobody has a rating yet.")
            )
        parts.append(discord.ui.Separator())
        parts.append(discord.ui.ActionRow(_BoardBtn(self), _ClaimBtn(self)))
        parts.append(
            discord.ui.TextDisplay(
                "-# Win heists to climb. Failing loses rating, getting caught loses more. "
                "Ratings are partly reset when a season ends."
            )
        )
        self.add_item(discord.ui.Container(*parts))
