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

import time
from typing import Final

import discord
from red_commons.logging import getLogger
from redbot.core import Config, commands
from redbot.core.bot import Red
from redbot.core.utils.chat_formatting import header, humanize_number
from redbot.core.utils.views import ConfirmView

from .views import AcceptView


log = getLogger("red.maxcogs.tosenforcer")

PLACEHOLDER_URL = "http://maxapp.tv/privacy.html"
PROMPT_COOLDOWN = 60.0


def fill(template: str, tos_url: str, privacy_url: str) -> str:
    return template.replace("{tos_url}", tos_url).replace("{privacy_url}", privacy_url)


class Enforce(commands.Cog):
    """Requires users to accept ToS and privacy policy before using any bot commands."""

    __version__: Final[str] = "1.2.0"
    __author__: Final[str] = "MAX"
    __docs__: Final[str] = "https://github.com/ltzmax/maxcogs/blob/master/docs/Enforce.md"

    def __init__(self, bot: Red):
        self.bot = bot
        self.config = Config.get_conf(self, identifier=9842069111, force_registration=True)
        self.config.register_global(
            tos_url=PLACEHOLDER_URL,
            privacy_url=PLACEHOLDER_URL,
            tos_enforcement_enabled=False,
            prompt_title="Terms of Service Required",
            prompt_description=(
                "To use this bot you must accept our **Terms of Service** and **Privacy Policy**.\n\n"
                "**ToS:** {tos_url}\n"
                "**Privacy Policy:** {privacy_url}\n\n"
                "Click **Accept** below to continue."
            ),
            prompt_footer="You won't be able to use commands until you accept.",
        )
        self.config.register_user(accepted_tos=False, accepted_at=None)
        self._enabled: bool = False
        self._accepted: set[int] = set()
        self._last_prompt: dict[int, float] = {}
        self.bot.add_check(self.tos_global_check)

    async def cog_load(self) -> None:
        self._enabled = await self.config.tos_enforcement_enabled()
        self._accepted = {
            uid
            for uid, data in (await self.config.all_users()).items()
            if data.get("accepted_tos")
        }

    def format_help_for_context(self, ctx: commands.Context) -> str:
        """Thanks Sinbad!"""
        base = super().format_help_for_context(ctx)
        return f"{base}\n\nAuthor: {self.__author__}\nCog Version: {self.__version__}\nDocs: {self.__docs__}"

    async def red_delete_data_for_user(self, *, requester: str, user_id: int) -> None:
        """Delete stored data for a user."""
        await self.config.user_from_id(user_id).clear()
        self._accepted.discard(user_id)

    async def cog_unload(self) -> None:
        self.bot.remove_check(self.tos_global_check)

    async def mark_accepted(self, user: discord.abc.User, when: int) -> None:
        await self.config.user(user).set({"accepted_tos": True, "accepted_at": when})
        self._accepted.add(user.id)
        self._last_prompt.pop(user.id, None)

    def _may_prompt(self, user_id: int) -> bool:
        now = time.monotonic()
        if len(self._last_prompt) > 1000:
            self._last_prompt = {
                uid: ts for uid, ts in self._last_prompt.items() if now - ts < PROMPT_COOLDOWN
            }
        last = self._last_prompt.get(user_id)
        if last is not None and now - last < PROMPT_COOLDOWN:
            return False
        self._last_prompt[user_id] = now
        return True

    async def tos_global_check(self, ctx: commands.Context) -> bool:
        if not self._enabled or ctx.author.bot or ctx.author.id in self._accepted:
            return True
        if await self.bot.is_owner(ctx.author):
            return True
        if not self._may_prompt(ctx.author.id):
            log.debug("Skipping ToS prompt for %s - already prompted recently", ctx.author.id)
            return False
        try:
            await self.send_tos_prompt(ctx)
        except discord.HTTPException as e:
            log.warning("Failed to send ToS prompt to %s: %s", ctx.author.id, e)
        return False

    async def send_tos_prompt(self, ctx: commands.Context) -> None:
        settings = await self.config.all()
        description = fill(
            settings["prompt_description"], settings["tos_url"], settings["privacy_url"]
        )

        if ctx.guild and ctx.interaction is None:
            perms = ctx.channel.permissions_for(ctx.guild.me)
            if not perms.send_messages or not perms.embed_links:
                log.warning(
                    "Cannot send ToS prompt in %s (%s) - missing permissions",
                    ctx.guild.name,
                    ctx.channel.id,
                )
                return

        view = AcceptView(self, ctx.author)
        embed = discord.Embed(
            title=settings["prompt_title"], description=description, color=0xC30101
        )
        embed.set_footer(text=settings["prompt_footer"])
        view.original_message = await ctx.send(
            embed=embed,
            view=view,
            reference=ctx.message.to_reference(fail_if_not_exists=False),
            mention_author=False,
            ephemeral=True,
        )

    @commands.group(aliases=["enforceset", "enforce"])
    @commands.is_owner()
    async def tosconfig(self, ctx: commands.Context):
        """Manage ToS enforcement settings."""

    @tosconfig.command(name="toggle")
    async def toggle_enforcement(self, ctx: commands.Context):
        """Toggle ToS enforcement on or off."""
        enabled = not await self.config.tos_enforcement_enabled()
        if enabled and PLACEHOLDER_URL in (
            await self.config.tos_url(),
            await self.config.privacy_url(),
        ):
            return await ctx.send(
                "Set your real links first with `"
                f"{ctx.clean_prefix}tosconfig set tos <url>` and `"
                f"{ctx.clean_prefix}tosconfig set privacy <url>`."
            )
        await self.config.tos_enforcement_enabled.set(enabled)
        self._enabled = enabled
        await ctx.send(f"ToS enforcement {'enabled' if enabled else 'disabled'}.")

    @tosconfig.command(name="set")
    async def set_link(self, ctx: commands.Context, tos_or_privacy: str, *, url: str):
        """
        Set ToS or Privacy Policy link.

        **Example**:
        - `[p]tosconfig set tos <url>`
        - `[p]tosconfig set privacy <url>`
        """
        tos_or_privacy = tos_or_privacy.lower().strip()
        url = url.strip().strip("<>")
        if not url.startswith(("http://", "https://")):
            return await ctx.send("❌ Invalid URL! Must start with http:// or https://")

        if tos_or_privacy == "tos":
            await self.config.tos_url.set(url)
            await ctx.send(f"✅ **Terms of Service** link set to:\n<{url}>")
        elif tos_or_privacy == "privacy":
            await self.config.privacy_url.set(url)
            await ctx.send(f"✅ **Privacy Policy** link set to:\n<{url}>")
        else:
            await ctx.send(
                f"❌ Invalid type! Use `tos` or `privacy`.\nExample: `{ctx.clean_prefix}tosconfig set tos https://example.com/tos`"
            )

    @tosconfig.command(name="settitle")
    async def set_title(self, ctx: commands.Context, *, title: str):
        """Set custom prompt title."""
        if len(title) > 256:
            return await ctx.send("Title is too long. Must be under 256 characters.")
        await self.config.prompt_title.set(title)
        await ctx.send(f"Prompt title set to: {title}")

    @tosconfig.command(name="setfooter")
    async def set_footer(self, ctx: commands.Context, *, footer: str):
        """Set custom prompt footer."""
        if len(footer) > 2048:
            return await ctx.send("Footer is too long. Must be under 2048 characters.")
        await self.config.prompt_footer.set(footer)
        await ctx.send(f"Prompt footer set to: {footer}")

    @tosconfig.command(name="setdesc", aliases=["setdescription", "setprompt"])
    async def set_description(self, ctx: commands.Context, *, desc: str):
        """Set custom prompt description.

        Use `{tos_url}` and `{privacy_url}` as placeholders for the privacy policy and terms of service url.
        """
        if len(desc) > 2000:
            return await ctx.send("Description is too long. Must be under 2000 characters.")
        if "{tos_url}" not in desc or "{privacy_url}" not in desc:
            return await ctx.send(
                "Description must include both `{tos_url}` and `{privacy_url}` placeholders.\nExample: `To use this bot, you must accept our ToS ({tos_url}) and Privacy Policy ({privacy_url}).`"
            )
        await self.config.prompt_description.set(desc)
        await ctx.send("Prompt description updated.")

    @tosconfig.command(name="resetsettings")
    async def reset_settings(self, ctx: commands.Context):
        """Reset all ToS settings to default."""
        view = ConfirmView(ctx.author, disable_buttons=True)
        view.message = await ctx.send(
            "Are you sure you want to reset all ToS settings to default?\n"
            "⚠️ This will also reset the ToS and Privacy Policy URLs and **disable enforcement**.",
            view=view,
        )
        await view.wait()
        if view.result:
            await self.config.clear_all_globals()
            self._enabled = False
            await ctx.send("ToS settings reset to default.")
        else:
            await ctx.send("Reset cancelled.")

    @tosconfig.command(name="resetuser")
    async def reset_user(self, ctx: commands.Context, user: discord.User | None = None):
        """
        Reset ToS acceptance for a user.

        If no user is specified, resets for the command invoker.
        """
        target = user or ctx.author
        view = ConfirmView(ctx.author, disable_buttons=True)
        view.message = await ctx.send(
            f"Are you sure you want to reset ToS acceptance for {target} ({target.id})?",
            view=view,
        )
        await view.wait()
        if view.result:
            await self.config.user(target).clear()
            self._accepted.discard(target.id)
            await ctx.send(f"ToS acceptance reset for {target} ({target.id}).")
        else:
            await ctx.send("Reset cancelled.")

    @tosconfig.command(name="resetall")
    async def reset_all(self, ctx: commands.Context):
        """Reset ToS acceptance for all users."""
        view = ConfirmView(ctx.author, disable_buttons=True)
        title = "⚠️DANGER: This will reset ALL users ToS acceptance.⚠️"
        view.message = await ctx.send(
            f"{header(title, 'medium')}\n"
            "Everyone will have to accept again on their next command.\n"
            "**Are you sure you want to do this?**",
            view=view,
        )
        await view.wait()
        if view.result:
            await self.config.clear_all_users()
            self._accepted.clear()
            await ctx.send("ToS acceptance reset for all users.")
        else:
            await ctx.send("Reset cancelled.")

    @tosconfig.command(name="acceptedcount")
    async def accepted_count(self, ctx: commands.Context) -> None:
        """Show how many users have accepted the ToS."""
        humans = sum(1 for u in self.bot.users if not u.bot)
        await ctx.send(
            f"{humanize_number(len(self._accepted))} of {humanize_number(humans)} users "
            "have accepted the ToS."
        )

    @tosconfig.command(name="checkuser")
    async def check_user(self, ctx: commands.Context, user: discord.User | None = None) -> None:
        """Check when a user accepted the ToS, or whether they have at all."""
        target = user or ctx.author
        user_cfg = await self.config.user(target).all()
        if not user_cfg.get("accepted_tos"):
            return await ctx.send(f"{target} ({target.id}) has not accepted the ToS yet.")

        accepted_at = user_cfg.get("accepted_at")
        if accepted_at:
            timestamp = f"<t:{accepted_at}:F> (<t:{accepted_at}:R>)"
        else:
            timestamp = "Unknown (accepted before timestamp tracking was added)"
        await ctx.send(f"{target} ({target.id}) accepted the ToS on {timestamp}.")

    @tosconfig.command(name="showsettings")
    @commands.bot_has_permissions(embed_links=True)
    async def show_settings(self, ctx: commands.Context):
        """Show current ToS enforcement settings."""
        settings = await self.config.all()
        embed = discord.Embed(
            title="Current ToS Enforcement Settings", color=await ctx.embed_color()
        )
        embed.add_field(
            name="Enforcement Enabled",
            value=str(settings["tos_enforcement_enabled"]),
            inline=False,
        )
        embed.add_field(name="ToS URL", value=settings["tos_url"], inline=False)
        embed.add_field(name="Privacy Policy URL", value=settings["privacy_url"], inline=False)
        embed.add_field(name="Prompt Title", value=settings["prompt_title"], inline=False)
        resolved = fill(
            settings["prompt_description"], settings["tos_url"], settings["privacy_url"]
        )
        if len(resolved) > 1024:
            resolved = resolved[:1021] + "..."
        embed.add_field(name="Prompt Description", value=resolved, inline=False)
        embed.add_field(name="Prompt Footer", value=settings["prompt_footer"][:1024], inline=False)
        await ctx.send(embed=embed)
