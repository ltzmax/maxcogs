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
import io
import re
from collections import OrderedDict
from typing import Final, Literal

import discord
from red_commons.logging import getLogger
from redbot.core import Config, commands
from redbot.core.utils.chat_formatting import humanize_number

from . import render
from .views import FontPicker, WaveButton


log = getLogger("red.maxcogs.imgwelcome")

Kind = Literal["join", "leave"]
HEX = re.compile(r"^#?[0-9a-fA-F]{6}$")
TOKEN = re.compile(r"\{(\w+)\}")
DEFAULTS = {
    "join": {
        "enabled": False,
        "channel": None,
        "message": "Welcome {mention} to **{server}**!",
        "title": "Welcome",
        "name": "{name}",
        "line": "Member #{count}",
        "footer": "-# Account created {created}",
    },
    "leave": {
        "enabled": False,
        "channel": None,
        "message": "**{name}** has left {server}.",
        "title": "Goodbye",
        "name": "{name}",
        "line": "We're now {count} members",
        "footer": "-# Joined {joined}",
    },
}
PLACEHOLDERS = "`{mention}` `{name}` `{username}` `{server}` `{count}` `{created}` `{joined}`"
MAX_WAVES = 10


class ImgWelcome(commands.Cog):
    """Welcome and goodbye cards with the member's banner, avatar and a colour ring."""

    __version__: Final[str] = "1.0.0"
    __author__: Final[str] = "MAX, kimis"
    __docs__: Final[str] = "https://github.com/ltzmax/maxcogs/blob/master/docs/ImgWelcome.md"

    def __init__(self, bot):
        self.bot = bot
        self.config = Config.get_conf(self, identifier=67527854669815, force_registration=True)
        self.config.register_guild(
            join=DEFAULTS["join"],
            leave=DEFAULTS["leave"],
            font="clean",
            ring="rgb",
            background="banner",
            cv2=False,
            wave=False,
            ping=True,
        )
        self.waves: OrderedDict[int, set[int]] = OrderedDict()

    def format_help_for_context(self, ctx: commands.Context) -> str:
        """Thanks Sinbad!"""
        base = super().format_help_for_context(ctx)
        return f"{base}\n\nAuthor: {self.__author__}\nCog Version: {self.__version__}\nDocs: {self.__docs__}"

    async def red_delete_data_for_user(self, *, requester: str, user_id: int) -> None:
        """No user data is stored."""

    async def safe_names(self, member: discord.Member) -> tuple[str, str]:
        filter_cog = self.bot.get_cog("Filter")
        if filter_cog is None or await self.bot.cog_disabled_in_guild(filter_cog, member.guild):
            return member.display_name, member.name
        try:
            data = await filter_cog.config.guild(member.guild).all()
            if data.get("filter_names") and await filter_cog.filter_hits(
                member.guild, member.display_name, member.name
            ):
                replacement = data.get("filter_default_name") or "John Doe"
                return replacement, replacement
        except Exception:
            log.debug("Filter check failed for %s", member.id, exc_info=True)
        return member.display_name, member.name

    def _fill(
        self,
        text: str,
        member: discord.Member,
        mention: str | None = None,
        names: tuple[str, str] | None = None,
    ) -> str:
        display, username = names or (member.display_name, member.name)
        values = {
            "mention": member.mention if mention is None else mention,
            "name": display,
            "username": username,
            "server": member.guild.name,
            "count": humanize_number(member.guild.member_count or 0),
            "created": f"<t:{int(member.created_at.timestamp())}:R>",
            "joined": f"<t:{int(member.joined_at.timestamp())}:R>"
            if member.joined_at
            else "a while ago",
        }
        return TOKEN.sub(lambda m: values.get(m.group(1), m.group(0)), text)

    async def _read(self, asset: discord.Asset | None, size: int) -> bytes | None:
        if asset is None:
            return None
        try:
            return await asset.replace(size=size, format="png").read()
        except (discord.HTTPException, ValueError):
            return None

    async def cog_load(self) -> None:
        self.bot.add_dynamic_items(WaveButton)

    async def cog_unload(self) -> None:
        self.bot.remove_dynamic_items(WaveButton)

    def wave(self, message_id: int, user_id: int) -> str | None:
        seen = self.waves.setdefault(message_id, set())
        self.waves.move_to_end(message_id)
        while len(self.waves) > 500:
            self.waves.popitem(last=False)
        if user_id in seen:
            return "You already said hi."
        if len(seen) >= MAX_WAVES:
            return "Plenty of people said hi already."
        seen.add(user_id)
        return None

    async def build(
        self, member: discord.Member, kind: str, font: str | None = None
    ) -> tuple[str, discord.File]:
        conf = await self.config.guild(member.guild).all()
        part = {**DEFAULTS[kind], **conf[kind]}
        banner = accent = None
        if conf["background"] == "banner":
            try:
                user = await self.bot.fetch_user(member.id)
            except discord.HTTPException:
                user = None
            if user is not None:
                banner = await self._read(user.banner, 1024)
                accent = user.accent_colour.value if user.accent_colour else None
        avatar = await self._read(member.display_avatar, 512)
        names = await self.safe_names(member)
        png = await asyncio.to_thread(
            render.card,
            banner=banner,
            accent=accent,
            avatar=avatar,
            title=self._fill(part["title"], member, names[0], names),
            name=self._fill(part["name"], member, names[0], names),
            line=self._fill(part["line"], member, names[0], names),
            font=font or conf["font"],
            ring=conf["ring"],
            seed=member.id ^ int(discord.utils.utcnow().timestamp()),
        )
        tag = None if conf["ping"] else f"**{discord.utils.escape_markdown(names[0])}**"
        return self._fill(part["message"], member, tag, names), discord.File(
            io.BytesIO(png), "welcome.png"
        )

    async def deliver(
        self, channel: discord.abc.Messageable, member: discord.Member, kind: str
    ) -> None:
        text, file = await self.build(member, kind)
        conf = await self.config.guild(member.guild).all()
        names = await self.safe_names(member)
        tag = None if conf["ping"] else f"**{discord.utils.escape_markdown(names[0])}**"
        footer = self._fill({**DEFAULTS[kind], **conf[kind]}["footer"], member, tag, names)
        button = WaveButton(member.id) if kind == "join" and conf["wave"] else None
        mentions = discord.AllowedMentions(
            everyone=False, roles=False, users=kind == "join" and conf["ping"]
        )
        if conf["cv2"]:
            view = discord.ui.LayoutView(timeout=None)
            if text:
                view.add_item(discord.ui.TextDisplay(text))
            parts: list[discord.ui.Item] = [
                discord.ui.MediaGallery(discord.MediaGalleryItem("attachment://welcome.png"))
            ]
            if footer:
                parts.append(discord.ui.TextDisplay(footer))
            if button:
                parts.append(discord.ui.ActionRow(button))
            view.add_item(
                discord.ui.Container(
                    *parts, accent_colour=await self.bot.get_embed_colour(channel)
                )
            )
            await channel.send(view=view, file=file, allowed_mentions=mentions)
        else:
            view = None
            if button:
                view = discord.ui.View(timeout=None)
                view.add_item(button)
            await channel.send(text or None, file=file, view=view, allowed_mentions=mentions)

    async def _event(self, member: discord.Member, kind: str) -> None:
        guild = member.guild
        if await self.bot.cog_disabled_in_guild(self, guild):
            return
        part = await self.config.guild(guild).get_attr(kind)()
        if not part["enabled"] or not part["channel"]:
            return
        channel = guild.get_channel_or_thread(part["channel"])
        if channel is None:
            return
        perms = channel.permissions_for(guild.me)
        if not (perms.send_messages and perms.attach_files):
            return
        try:
            await self.deliver(channel, member, kind)
        except discord.HTTPException as e:
            log.warning("Could not send %s card in %s: %s", kind, guild.id, e)
        except Exception:
            log.exception("Failed to make %s card in %s", kind, guild.id)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        await self._event(member, "join")

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        await self._event(member, "leave")

    @commands.group(name="imgwelcome", aliases=["imgw"])
    @commands.guild_only()
    @commands.admin_or_permissions(manage_guild=True)
    async def imgwelcome(self, ctx: commands.Context):
        """Welcome and goodbye cards."""

    @imgwelcome.command(name="toggle")
    async def iw_toggle(self, ctx: commands.Context, kind: Kind, enabled: bool = None):
        """Turn join or leave cards on or off.

        **Examples**:
        `[p]imgwelcome toggle join on`
        `[p]imgwelcome toggle leave off`
        `[p]imgwelcome toggle join` - flips it
        """
        part = self.config.guild(ctx.guild).get_attr(kind)
        if enabled is None:
            enabled = not await part.enabled()
        await part.enabled.set(enabled)
        hint = ""
        if enabled and not await part.channel():
            hint = f"\nSet a channel with `{ctx.clean_prefix}imgwelcome channel {kind} #channel`."
        await ctx.send(f"{kind.title()} cards are **{'on' if enabled else 'off'}**.{hint}")

    @imgwelcome.command(name="channel")
    async def iw_channel(
        self, ctx: commands.Context, kind: Kind, channel: discord.TextChannel | discord.Thread
    ):
        """Set where join or leave cards are posted.

        **Examples**:
        `[p]imgwelcome channel join #welcome`
        `[p]imgwelcome channel leave #goodbye`
        """
        await self.config.guild(ctx.guild).get_attr(kind).channel.set(channel.id)
        await ctx.send(f"{kind.title()} cards go to {channel.mention}.")

    @imgwelcome.command(name="message")
    async def iw_message(self, ctx: commands.Context, kind: Kind, *, text: str = None):
        """Set the text above the card. 
        
        Leave empty to reset, or use `none` for no text.
        Placeholders: `{mention}` `{name}` `{username}` `{server}` `{count}` `{created}` `{joined}`

        **Examples**:
        `[p]imgwelcome message join Welcome {mention} to **{server}**!`
        `[p]imgwelcome message join Velkommen {mention}! Du er medlem nr {count}`
        `[p]imgwelcome message leave {name} left us :(`
        `[p]imgwelcome message join none` - no text
        `[p]imgwelcome message join` - back to default
        """
        await self._set_text(ctx, kind, "message", text, 1500)

    @imgwelcome.command(name="text")
    async def iw_text(
        self,
        ctx: commands.Context,
        kind: Kind,
        part: Literal["title", "name", "line"],
        *,
        text: str = None,
    ):
        """Set the text on the card itself
        
        `title`, `name` or `line`. Leave empty to reset.
        Placeholders: `{name}` `{username}` `{server}` `{count}`

        **Examples**:
        `[p]imgwelcome text join title Velkommen`
        `[p]imgwelcome text join line You're member #{count}`
        `[p]imgwelcome text leave title Goodbye`
        `[p]imgwelcome text join line` - back to default
        """
        await self._set_text(ctx, kind, part, text, 60)

    async def _set_text(self, ctx, kind: str, key: str, text: str | None, limit: int):
        if text and len(text) > limit:
            return await ctx.send(f"Keep it under {limit} characters.")
        value = DEFAULTS[kind][key] if text is None else ("" if text.lower() == "none" else text)
        async with self.config.guild(ctx.guild).get_attr(kind)() as part:
            part[key] = value
        await ctx.send(
            f"{kind.title()} {key} set to: {value or '*(empty)*'}\n-# Placeholders: {PLACEHOLDERS}",
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @imgwelcome.command(name="footer")
    async def iw_footer(self, ctx: commands.Context, kind: Kind, *, text: str = None):
        """Set the text under the card (Components V2 only). 
        
        Leave empty to reset, `none` to hide.
        Placeholders: `{mention}` `{name}` `{username}` `{server}` `{count}` `{created}` `{joined}`
        Start with `-# ` for small grey text.

        **Examples**:
        `[p]imgwelcome footer join -# Account created {created}`
        `[p]imgwelcome footer join -# Read the rules and have fun!`
        `[p]imgwelcome footer leave none`
        """
        await self._set_text(ctx, kind, "footer", text, 500)

    @imgwelcome.command(name="ping")
    async def iw_ping(self, ctx: commands.Context, enabled: bool = None):
        """Ping new members, or just show their name.

        When off, `{mention}` shows the member's name in bold instead, and nobody gets pinged.
        If Red's Filter cog has name filtering on (`[p]filter names`), names with
        filtered words are replaced by the Filter's default name on the cards and messages.
        """
        if enabled is None:
            enabled = not await self.config.guild(ctx.guild).ping()
        await self.config.guild(ctx.guild).ping.set(enabled)
        await ctx.send(
            "New members **will be pinged**."
            if enabled
            else "New members **won't be pinged**, their name is shown instead."
        )

    @imgwelcome.command(name="wave")
    async def iw_wave(self, ctx: commands.Context, enabled: bool = None):
        """Show a 👋 Say hi button on join cards.
        """
        if enabled is None:
            enabled = not await self.config.guild(ctx.guild).wave()
        await self.config.guild(ctx.guild).wave.set(enabled)
        await ctx.send(f"The 👋 Say hi button is **{'on' if enabled else 'off'}**.")

    @imgwelcome.command(name="font")
    async def iw_font(self, ctx: commands.Context, font: str = None):
        """Pick the card font. 
        
        Run it without a name to preview and pick from a menu.
        Fonts: `clean` `modern` `tech` `gaming` `rounded` `soft` `pixel` `fantasy`
        `scifi` `comic` `cartoon` `esports` `script`
        The real font names work too, like `bangers` or `inter`.

        **Examples**:
        `[p]imgwelcome font` - open the font picker
        `[p]imgwelcome font comic`
        """
        if font is None:
            current = render.resolve(await self.config.guild(ctx.guild).font())
            return await FontPicker(self, ctx, current, await ctx.embed_colour()).start()
        key = font.lower()
        key = render.ALIASES.get(key, key)
        if key not in render.FONTS:
            names = " ".join(f"`{k}`" for k in render.FONTS)
            return await ctx.send(f"Unknown font. Choose from: {names}")
        await self.config.guild(ctx.guild).font.set(key)
        await ctx.send(f"Font set to **{render.describe(key)}**.")

    @imgwelcome.command(name="ring")
    async def iw_ring(self, ctx: commands.Context, style: str):
        """Set the ring around the avatar
        
        `rgb`, `random` or a colour like `#ff4f9a`.

        **Examples**:
        `[p]imgwelcome ring rgb` - rainbow
        `[p]imgwelcome ring random` - new colour every card
        `[p]imgwelcome ring #5865f2`
        """
        style = style.lower()
        if HEX.match(style):
            style = "#" + style.lstrip("#")
        elif style not in ("rgb", "random"):
            return await ctx.send("Use `rgb`, `random` or a hex colour like `#ff4f9a`.")
        await self.config.guild(ctx.guild).ring.set(style)
        await ctx.send(f"Ring set to **{style}**.")

    @imgwelcome.command(name="background")
    async def iw_background(self, ctx: commands.Context, style: Literal["banner", "random"]):
        """Use the member's banner
        
        falls back to their profile colour or always random colours.

        **Examples**:
        `[p]imgwelcome background banner`
        `[p]imgwelcome background random`
        """
        await self.config.guild(ctx.guild).background.set(style)
        await ctx.send(f"Background set to **{style}**.")

    @imgwelcome.command(name="cv2")
    async def iw_cv2(self, ctx: commands.Context, enabled: bool = None):
        """Send cards in a Components V2 container, or as a plain message with an image.
        """
        if enabled is None:
            enabled = not await self.config.guild(ctx.guild).cv2()
        await self.config.guild(ctx.guild).cv2.set(enabled)
        await ctx.send(f"Components V2 is **{'on' if enabled else 'off'}**.")

    @imgwelcome.command(name="test")
    @commands.bot_has_permissions(attach_files=True)
    async def iw_test(self, ctx: commands.Context, kind: Kind = "join"):
        """Preview the join or leave card here, using you as the member."""
        async with ctx.typing():
            await self.deliver(ctx.channel, ctx.author, kind)

    @imgwelcome.command(name="settings")
    async def iw_settings(self, ctx: commands.Context):
        """Show the current settings."""
        c = await self.config.guild(ctx.guild).all()
        lines = ["## Image welcome settings"]
        for kind in ("join", "leave"):
            p = {**DEFAULTS[kind], **c[kind]}
            channel = f"<#{p['channel']}>" if p["channel"] else "not set"
            lines.append(
                f"**{kind.title()}:** {'on' if p['enabled'] else 'off'} · {channel}\n"
                f"-# Message: {p['message'] or '(none)'}\n"
                f"-# Card: {p['title']} · {p['name']} · {p['line']}\n"
                f"-# Footer: {p['footer'] or '(none)'}"
            )
        lines.append(
            f"**Font:** {render.describe(c['font'])} · **Ring:** {c['ring']} · "
            f"**Background:** {c['background']} · **Components V2:** {'on' if c['cv2'] else 'off'} · "
            f"**Say hi button:** {'on' if c['wave'] else 'off'} · "
            f"**Ping:** {'on' if c['ping'] else 'off'}"
        )
        view = discord.ui.LayoutView()
        view.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay("\n".join(lines)),
                accent_colour=await ctx.embed_colour(),
            )
        )
        await ctx.send(view=view, allowed_mentions=discord.AllowedMentions.none())
