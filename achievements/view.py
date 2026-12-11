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
from typing import Any

import discord
from dcv2nav import _NavBtn
from red_commons.logging import getLogger


log = getLogger("red.maxcogs.achievements.view")

MAX_ACHIEVEMENTS = 200
PAGE_SIZE = 10
MAX_LEVEL = 10000
MAX_TEXT = 100
CUSTOM_EMOJI = re.compile(r"<a?:\w{2,32}:(\d{15,25})>")
KEYCAP = re.compile(r"[0-9#*]\ufe0f?\u20e3")


def clean_emoji(bot, raw: str) -> str | None:
    emoji = raw.strip()
    if not emoji:
        return ""
    custom = CUSTOM_EMOJI.fullmatch(emoji)
    if custom:
        return emoji if bot.get_emoji(int(custom.group(1))) else None
    if KEYCAP.fullmatch(emoji):
        return emoji
    if len(emoji) <= 10 and not any(c.isascii() and (c.isalnum() or c.isspace()) for c in emoji):
        return emoji
    return None


def prefix(a: dict[str, Any], default: str = "") -> str:
    return a.get("emoji") or default


def sort_achievements(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(items, key=lambda a: (a["level"], a["text"].lower()))


def draft_key(items: list[dict[str, Any]]) -> list[tuple]:
    return [
        (a.get("id"), a["level"], a["text"], a.get("emoji") or "")
        for a in sort_achievements(items)
    ]


def build_list_pages(
    member: discord.Member,
    achievements: list[dict[str, Any]],
    earned: dict[str, int],
) -> list[list[Any]]:
    ordered = sort_achievements(achievements)
    done = sum(1 for a in ordered if str(a["id"]) in earned)
    lines = [
        f"{prefix(a, '✅') if str(a['id']) in earned else '🔒'} **Level {a['level']}** - {a['text']}"
        for a in ordered
    ]
    name = discord.utils.escape_markdown(member.display_name)
    pages = []
    for start in range(0, len(lines), PAGE_SIZE):
        pages.append(
            [
                discord.ui.Section(
                    discord.ui.TextDisplay(
                        f"## 🏆 {name}'s achievements\n**{done}/{len(ordered)}** earned"
                    ),
                    accessory=discord.ui.Thumbnail(member.display_avatar.url),
                ),
                discord.ui.Separator(),
                discord.ui.TextDisplay("\n".join(lines[start : start + PAGE_SIZE])),
            ]
        )
    return pages


def build_announce_view(
    member: discord.Member, new: list[dict[str, Any]]
) -> discord.ui.LayoutView:
    ordered = sort_achievements(new)
    lines = [f"{prefix(a, '🏆')} **Level {a['level']}** - {a['text']}" for a in ordered[:15]]
    if len(ordered) > 15:
        lines.append(f"...and {len(ordered) - 15} more")
    title = "Achievement unlocked!" if len(new) == 1 else "Achievements unlocked!"
    container = discord.ui.Container(accent_color=discord.Color.gold())
    container.add_item(discord.ui.TextDisplay(f"## 🏆 {title}\n{member.mention}"))
    container.add_item(discord.ui.Separator())
    container.add_item(discord.ui.TextDisplay("\n".join(lines)))
    view = discord.ui.LayoutView(timeout=None)
    view.add_item(container)
    return view


class AddModal(discord.ui.Modal, title="Add achievement"):
    level = discord.ui.TextInput(
        label="Level required",
        placeholder="For example 45",
        min_length=1,
        max_length=len(str(MAX_LEVEL)),
    )
    text = discord.ui.TextInput(
        label="Achievement text",
        style=discord.TextStyle.paragraph,
        placeholder="What the member has achieved",
        min_length=1,
        max_length=MAX_TEXT,
    )

    emoji = discord.ui.TextInput(
        label="Emoji (optional)",
        placeholder="Leave empty for the default",
        required=False,
        max_length=64,
    )

    def __init__(self, panel: "AchievementPanel"):
        super().__init__()
        self.panel = panel

    async def on_submit(self, interaction: discord.Interaction):
        raw_level = self.level.value.strip()
        text = " ".join(self.text.value.split())
        if not raw_level.isdigit() or not 1 <= int(raw_level) <= MAX_LEVEL:
            return await interaction.response.send_message(
                f"The level must be a whole number from 1 to {MAX_LEVEL}.", ephemeral=True
            )
        if not text:
            return await interaction.response.send_message(
                "The achievement text can't be empty.", ephemeral=True
            )
        emoji = clean_emoji(self.panel.cog.bot, self.emoji.value)
        if emoji is None:
            return await interaction.response.send_message(
                "That emoji isn't valid. Use a normal emoji, or a custom emoji from a server "
                "the bot is in.",
                ephemeral=True,
            )
        if len(self.panel.draft) >= MAX_ACHIEVEMENTS:
            return await interaction.response.send_message(
                f"You can have at most {MAX_ACHIEVEMENTS} achievements.", ephemeral=True
            )
        self.panel.draft.append(
            {"id": None, "level": int(raw_level), "text": text, "emoji": emoji}
        )
        self.panel.draft = sort_achievements(self.panel.draft)
        self.panel.build()
        await interaction.response.edit_message(
            view=self.panel, allowed_mentions=discord.AllowedMentions.none()
        )


class RemoveModal(discord.ui.Modal, title="Remove achievements"):
    numbers = discord.ui.TextInput(
        label="Number(s) to remove",
        placeholder="For example 2 or 1, 3, 5",
        min_length=1,
        max_length=80,
    )

    def __init__(self, panel: "AchievementPanel"):
        super().__init__()
        self.panel = panel

    async def on_submit(self, interaction: discord.Interaction):
        raw = self.numbers.value
        if not re.fullmatch(r"[\d,\s]+", raw):
            return await interaction.response.send_message(
                "Use the numbers from the list, like `2` or `1, 3, 5`.", ephemeral=True
            )
        wanted = {int(n) for n in re.findall(r"\d+", raw)}
        total = len(self.panel.draft)
        bad = sorted(n for n in wanted if not 1 <= n <= total)
        if not wanted or bad:
            return await interaction.response.send_message(
                f"There is no number {', '.join(map(str, bad))} in the list."
                if bad
                else "Give at least one number.",
                ephemeral=True,
            )
        self.panel.draft = [a for i, a in enumerate(self.panel.draft, 1) if i not in wanted]
        self.panel.build()
        await interaction.response.edit_message(
            view=self.panel, allowed_mentions=discord.AllowedMentions.none()
        )


class AddButton(discord.ui.Button):
    def __init__(self, disabled: bool):
        super().__init__(label="Add", style=discord.ButtonStyle.primary, disabled=disabled)

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.send_modal(AddModal(self.view))


class RemoveButton(discord.ui.Button):
    def __init__(self, disabled: bool):
        super().__init__(label="Remove", style=discord.ButtonStyle.danger, disabled=disabled)

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.send_modal(RemoveModal(self.view))


class SaveButton(discord.ui.Button):
    def __init__(self, disabled: bool):
        super().__init__(label="Save", style=discord.ButtonStyle.success, disabled=disabled)

    async def callback(self, interaction: discord.Interaction):
        panel: AchievementPanel = self.view
        await interaction.response.defer()
        await panel.save(interaction)


class CloseButton(discord.ui.Button):
    def __init__(self, disabled: bool):
        super().__init__(label="Close", style=discord.ButtonStyle.secondary, disabled=disabled)

    async def callback(self, interaction: discord.Interaction):
        panel: AchievementPanel = self.view
        panel.closed = True
        panel.build()
        panel.stop()
        await interaction.response.edit_message(
            view=panel, allowed_mentions=discord.AllowedMentions.none()
        )


class AchievementPanel(discord.ui.LayoutView):
    def __init__(self, cog, ctx, saved: list[dict[str, Any]], accent: discord.Color):
        super().__init__(timeout=300)
        self.cog = cog
        self.guild = ctx.guild
        self.author = ctx.author
        self.author_id = ctx.author.id
        self.current = 0
        self.accent = accent
        self.saved = [dict(a) for a in saved]
        self.draft = sort_achievements([dict(a) for a in saved])
        self.message: discord.Message | None = None
        self.closed = False
        self.build()

    @property
    def pages(self) -> list[list[dict[str, Any]]]:
        return [self.draft[i : i + PAGE_SIZE] for i in range(0, len(self.draft), PAGE_SIZE)] or [
            []
        ]

    def _build_content(self):
        self.build()

    @property
    def dirty(self) -> bool:
        return draft_key(self.draft) != draft_key(self.saved)

    def build(self):
        self.clear_items()
        pages = self.pages
        self.current = min(self.current, len(pages) - 1)
        start = self.current * PAGE_SIZE
        if self.draft:
            body = "\n".join(
                f"{i}. {prefix(a) + ' ' if prefix(a) else ''}**Level {a['level']}** - {a['text']}"
                for i, a in enumerate(pages[self.current], start + 1)
            )
        else:
            body = "No achievements yet. Press **Add** to create one."
        if self.closed:
            status = "-# Closed. Unsaved changes were discarded." if self.dirty else "-# Closed."
        elif self.dirty:
            status = "**You have unsaved changes.** Press **Save** to apply them."
        else:
            status = (
                "-# Members who are already past a level get the achievement when you save, "
                "without an announcement."
            )
        container = discord.ui.Container(accent_color=self.accent)
        container.add_item(
            discord.ui.TextDisplay(
                "## 🏆 Achievements\n"
                "Members earn these by reaching the level with the LevelUp cog. "
                "Add new ones and remove old ones by their number, then save."
            )
        )
        container.add_item(discord.ui.Separator())
        container.add_item(discord.ui.TextDisplay(body))
        container.add_item(discord.ui.Separator())
        container.add_item(discord.ui.TextDisplay(status))
        if len(pages) > 1:
            container.add_item(
                discord.ui.ActionRow(
                    _NavBtn("prev", self, disabled=self.closed or self.current == 0),
                    discord.ui.Button(
                        label=f"{self.current + 1}/{len(pages)}",
                        style=discord.ButtonStyle.secondary,
                        disabled=True,
                    ),
                    _NavBtn("next", self, disabled=self.closed or self.current == len(pages) - 1),
                )
            )
        container.add_item(
            discord.ui.ActionRow(
                AddButton(self.closed or len(self.draft) >= MAX_ACHIEVEMENTS),
                RemoveButton(self.closed or not self.draft),
                SaveButton(self.closed or not self.dirty),
                CloseButton(self.closed),
            )
        )
        self.add_item(container)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "Only the person who opened this panel can use it.", ephemeral=True
            )
            return False
        return True

    async def save(self, interaction: discord.Interaction):
        none = discord.AllowedMentions.none()
        try:
            saved = await self.cog.apply_draft(self.guild, self.draft)
        except Exception:
            log.exception("Could not save achievements for guild %s.", self.guild.id)
            return await interaction.followup.send(
                "Something went wrong while saving. Nothing was changed.", ephemeral=True
            )
        self.saved = [dict(a) for a in saved]
        self.draft = sort_achievements([dict(a) for a in saved])
        note = "Achievements saved."
        try:
            changed = await self.cog.backfill(self.guild)
        except LookupError:
            note += " LevelUp isn't loaded, so nobody was checked. Use `achievementset sync` once it is."
        except Exception:
            log.exception("Backfill failed for guild %s.", self.guild.id)
            note += " I couldn't check existing members. Try `achievementset sync` later."
        else:
            if changed:
                note += f" {changed} member(s) already had the level and received achievements."
        self.build()
        await interaction.edit_original_response(view=self, allowed_mentions=none)
        await interaction.followup.send(note, ephemeral=True)

    async def on_timeout(self):
        self.closed = True
        self.build()
        if self.message is None:
            return
        try:
            await self.message.edit(view=self, allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException as e:
            log.error("Failed to edit panel on timeout: %s", e)

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item
    ):
        log.error("Achievement panel error: %s", error, exc_info=True)
        try:
            if interaction.response.is_done():
                await interaction.followup.send("An error occurred.", ephemeral=True)
            else:
                await interaction.response.send_message("An error occurred.", ephemeral=True)
        except discord.HTTPException:
            pass
