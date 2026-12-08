"""
MIT License

Copyright (c) 2021-2024 Obi-Wan3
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
import logging
import re
from calendar import timegm
from datetime import datetime, timezone
from typing import Final, Literal
from urllib.parse import quote, urlparse

import aiohttp
import discord
import feedparser
import html2text
from discord.ext import tasks
from redbot.core import Config, commands
from redbot.core.utils import AsyncIter
from redbot.core.utils.chat_formatting import escape, pagify

from .converters import ExplicitNone


log = logging.getLogger("red.maxcogs.github")

COLOR = 0x7289DA
EMBED_DESC_LIMIT = 4000
DEFAULT_HOST = "github.com"
HOSTS: Final[dict[str, str]] = {
    "github.com": "github",
    "codeberg.org": "forgejo",
    "git.gay": "forgejo",
    "gitlab.com": "gitlab",
}

TOKEN_REGEX: re.Pattern = re.compile(r"token=(.*)")
COMMIT_REGEX: re.Pattern = re.compile(r"https://[^/]+/.+?/commit/([0-9a-fA-F]+)")
SEGMENT_REGEX: re.Pattern = re.compile(r"(?!\.+$)[\w.-]+")
HOST_REGEX: re.Pattern = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+")
LONG_CONTENT_REGEX: re.Pattern = re.compile(r"^<pre.*?>|</pre>$|(?<=\n)\n+")

NO_ROLE = "You do not have the required role!"
NOT_FOUND = "I could not find that feed."


class GitHub(commands.Cog):
    """
    Git RSS Commit Feeds

    Customizable system for commit updates from GitHub, Codeberg, Git.gay, GitLab and
    other Forgejo, Gitea or GitLab sites, similar to the webhook.
    """

    __version__: Final[str] = "1.1.0"
    __author__: Final[list[str]] = ["MAX", "Obi-Wan3"]
    __docs__: Final[str] = "https://github.com/ltzmax/maxcogs/blob/master/docs/GitHub.md"

    def __init__(self, bot):
        self.bot = bot
        self.config = Config.get_conf(self, 14000605, force_registration=True)

        default_global = {"interval": 3, "hosts": {}}
        default_guild = {
            "channel": None,
            "role": None,
            "limit": 5,
            "color": None,
            "notify": True,
            "timestamp": True,
            "short": True,
        }
        default_member = {"feeds": {}}

        self.config.register_global(**default_global)
        self.config.register_guild(**default_guild)
        self.config.register_member(**default_member)

        self._session: aiohttp.ClientSession | None = None

        self._github_rss.start()

    def format_help_for_context(self, ctx: commands.Context) -> str:
        """Thanks Sinbad!"""
        pre_processed = super().format_help_for_context(ctx)
        return f"{pre_processed}\n\nAuthor: {self.__author__}\nCog Version: {self.__version__}\nDocs: {self.__docs__}"

    def cog_unload(self):
        self._github_rss.cancel()
        if self._session and not self._session.closed:
            self.bot.loop.create_task(self._session.close())

    async def initialize(self):
        self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15))

        global_conf = await self.config.all()

        if global_conf["interval"] != 3:
            self._github_rss.change_interval(minutes=global_conf["interval"])

        if global_conf.get("migrated"):
            return

        for guild_id, guild_data in (await self.config.all_guilds()).items():
            if guild_data.get("migrated") or not guild_data.get("feeds"):
                continue

            for member_id, member_data in guild_data["feeds"].items():
                async with self.config.member_from_ids(
                    guild_id=guild_id, member_id=int(member_id)
                ).feeds() as member_feeds:
                    for feed_name, feed_data in member_data.items():
                        parsed = self._parse_url(feed_data["url"], HOSTS)
                        if not parsed:
                            continue
                        member_feeds[feed_name] = {
                            **parsed,
                            "channel": feed_data.get("channel", None),
                            "time": feed_data["time"],
                        }

            async with self.config.guild_from_id(guild_id).all() as guild_config:
                guild_config["migrated"] = True

        async with self.config.all() as global_config:
            global_config["migrated"] = True

    async def _hosts(self) -> dict[str, str]:
        return {**HOSTS, **await self.config.hosts()}

    @staticmethod
    def _escape(text: str):
        return escape(text, formatting=True)

    @staticmethod
    def _repo_url(**feed):
        return f"https://{feed.get('host') or DEFAULT_HOST}/{feed['user']}/{feed['repo']}/"

    @staticmethod
    def _invalid_url(ctx: commands.Context):
        return f"Invalid repository URL. Try doing `{ctx.clean_prefix}github whatlinks` to see the accepted formats."

    @staticmethod
    def _url_from_config(feed: dict, hosts: dict[str, str]) -> str | None:
        host = feed.get("host") or DEFAULT_HOST
        kind = hosts.get(host)
        if not kind:
            return None

        base = f"https://{host}/{feed['user']}/{feed['repo']}"
        branch = feed.get("branch")
        safe = quote(branch, safe="/") if branch else None

        if kind == "forgejo":
            if branch == "releases":
                return f"{base}/releases.atom"
            return f"{base}/atom/branch/{safe}" if branch else f"{base}.atom"

        if kind == "gitlab":
            if branch == "releases":
                return f"{base}/-/releases.atom"
            return f"{base}/-/commits/{safe or 'HEAD'}?format=atom"

        if not branch:
            return f"{base}/commits.atom"
        token = f"?token={feed['token']}" if feed.get("token") else ""
        if branch == "releases":
            return f"{base}/releases.atom{token}"
        return f"{base}/commits/{safe}.atom{token}"

    async def _fetch(self, url: str, valid_statuses: list):
        try:
            async with self._session.get(url) as resp:
                html = await resp.read()
                if resp.status not in valid_statuses:
                    return False
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            log.debug("HTTP error fetching %s: %s", url, exc)
            return False
        return feedparser.parse(html)

    @staticmethod
    def _stamp(entry) -> float:
        parsed = entry.get("updated_parsed") or entry.get("published_parsed")
        return float(timegm(parsed)) if parsed else 0.0

    @staticmethod
    def _author(entry) -> str:
        return getattr(entry, "author", None) or "unknown"

    @staticmethod
    def _body(entry) -> str:
        content = getattr(entry, "content", [])
        return content[0].value if content else entry.get("summary", "")

    @classmethod
    def new_entries(cls, entries, last_time):
        entries_new = []
        for e in entries:
            if cls._stamp(e) > last_time:
                entries_new.insert(0, e)
            else:
                break
        return entries_new, datetime.now(tz=timezone.utc)

    @staticmethod
    def _parse_url(url: str, hosts: dict[str, str]) -> dict | None:
        url = url.strip()
        if url[:1] == "<" and url[-1:] == ">":
            url = url[1:-1]

        parsed = urlparse(url)
        host = parsed.netloc.lower()
        if parsed.scheme != "https" or host not in hosts:
            return None

        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) < 2:
            return None

        user = parts[0]
        repo = parts[1].removesuffix(".atom").removesuffix(".git")
        if not SEGMENT_REGEX.fullmatch(user) or not SEGMENT_REGEX.fullmatch(repo):
            return None

        rest = parts[2:]
        if rest[:1] == ["-"]:
            rest = rest[1:]

        branch = None
        if rest[:1] and rest[0].removesuffix(".atom") == "releases":
            branch = "releases"
        elif len(rest) > 1 and rest[0] in ("commits", "tree"):
            branch = "/".join(rest[1:])
        elif len(rest) > 2 and rest[0] in ("src", "atom", "rss") and rest[1] == "branch":
            branch = "/".join(rest[2:])
        if branch:
            branch = branch.removesuffix(".atom")

        token = None
        if parsed.query and (match := TOKEN_REGEX.fullmatch(parsed.query)):
            token = match.group(1) if hosts[host] == "github" else None
        if token and not branch:
            return None

        return {"host": host, "user": user, "repo": repo, "branch": branch, "token": token}

    def _parse_url_input(self, url: str, branch: str | None, hosts: dict[str, str]) -> dict | None:
        parsed = self._parse_url(url, hosts)
        if not parsed:
            return None
        parsed["branch"] = branch or parsed["branch"]
        return parsed

    async def _get_feed_channel(self, bot: discord.Member, guild_channel: int, feed_channel):
        channel = None
        if feed_channel:
            channel = self.bot.get_channel(feed_channel)
        elif guild_channel:
            channel = self.bot.get_channel(guild_channel)
        if not (
            channel
            and channel.permissions_for(bot).send_messages
            and channel.permissions_for(bot).embed_links
        ):
            channel = None
        return channel

    def _commit_embeds(self, entries: list, feed: dict, color: int, timestamp: bool, short: bool):
        if not entries:
            return None

        user, repo, branch = feed["user"], feed["repo"], feed.get("branch")
        link = self._repo_url(**feed)

        if branch == "releases":
            embed = discord.Embed(
                title=f"[{user}/{repo}] New release published: {entries[0].title}",
                color=color if color is not None else COLOR,
                url=entries[0].link,
            )
            if not short:
                body = self._body(entries[0])
                if body:
                    raw = html2text.html2text(body)
                    embed.description = (
                        raw[:EMBED_DESC_LIMIT] + "…" if len(raw) > EMBED_DESC_LIMIT else raw
                    )

        else:
            num = min(len(entries), 10)
            desc = ""
            for e in entries[:num]:
                commit_match = COMMIT_REGEX.match(e.link)
                sha = commit_match.group(1)[:7] if commit_match else e.link[-7:]
                author = self._escape(self._author(e))

                if short:
                    desc += f"[`{sha}`]({e.link}) {self._escape(e.title)} – {author}\n"
                else:
                    body = LONG_CONTENT_REGEX.sub("", self._body(e))
                    desc += f"[`{sha}`]({e.link}) – {author}\n{body}\n\n"

            if len(desc) > EMBED_DESC_LIMIT:
                desc = desc[:EMBED_DESC_LIMIT] + "…"

            embed = discord.Embed(
                title=f"[{repo}:{branch or 'default'}] {num} new commit{'s' if num > 1 else ''}",
                color=color if color is not None else COLOR,
                description=desc,
                url=link if num > 1 else entries[0].link,
            )

        if timestamp:
            embed.timestamp = datetime.fromtimestamp(self._stamp(entries[0]), tz=timezone.utc)

        thumbnails = getattr(entries[0], "media_thumbnail", [])
        icon_url = thumbnails[0]["url"] if thumbnails else None
        author = self._author(entries[0])
        is_github = (feed.get("host") or DEFAULT_HOST) == DEFAULT_HOST
        embed.set_author(
            name=author,
            url=f"https://github.com/{author}" if is_github else None,
            icon_url=icon_url,
        )
        return embed

    @commands.is_owner()
    @commands.command(name="ghinterval", hidden=True)
    async def _interval(self, ctx: commands.Context, interval_in_minutes: int):
        """
        Set the global fetch interval for the feeds.

        Depending on the size of your bot, you may want to modify the interval for which the bot fetches all feeds for updates (default is 3 minutes).
        """
        await self.config.interval.set(interval_in_minutes)
        self._github_rss.change_interval(minutes=interval_in_minutes)
        return await ctx.send(
            f"I will now check for commit updates every {interval_in_minutes} minutes (change takes effect next loop)."
        )

    @commands.is_owner()
    @commands.group(name="ghhost", hidden=True)
    async def _host(self, ctx: commands.Context):
        """Manage extra self-hosted Git sites."""

    @_host.command(name="add")
    async def _host_add(
        self, ctx: commands.Context, host: str, kind: Literal["github", "forgejo", "gitlab"]
    ):
        """
        Allow feeds from another site.

        Use `forgejo` for Forgejo and Gitea sites, `gitlab` for GitLab sites.
        Give the host only, like `git.example.com`.
        """
        host = host.lower().strip()
        if not HOST_REGEX.fullmatch(host):
            return await ctx.send("Give the host only, like `git.example.com`.")
        if host in HOSTS:
            return await ctx.send("That site is already built in.")
        async with self.config.hosts() as hosts:
            hosts[host] = kind
        return await ctx.send(f"`{host}` can now be used as a `{kind}` site.")

    @_host.command(name="remove")
    async def _host_remove(self, ctx: commands.Context, host: str):
        """Remove an extra site. Feeds using it stop updating until it is added again."""
        async with self.config.hosts() as hosts:
            if hosts.pop(host.lower().strip(), None) is None:
                return await ctx.send("That site is not in the extra list.")
        return await ctx.send("Site removed.")

    @_host.command(name="list")
    async def _host_list(self, ctx: commands.Context):
        """List all allowed sites."""
        hosts = await self._hosts()
        lines = [
            f"`{host}`: {kind}{'' if host in HOSTS else ' (extra)'}"
            for host, kind in hosts.items()
        ]
        return await ctx.send("\n".join(lines))

    @commands.guild_only()
    @commands.bot_has_permissions(embed_links=True)
    @commands.admin_or_permissions(administrator=True)
    @commands.group(name="githubset", aliases=["ghset"])
    async def _github_set(self, ctx: commands.Context):
        """GitHub Settings"""

    @_github_set.command(name="short")
    async def _set_short(self, ctx: commands.Context, short: bool):
        """Set whether the feed message content should just include the title."""
        await self.config.guild(ctx.guild).short.set(short)
        return await ctx.send(
            f"The RSS feed message content length has been set to `{'short' if short else 'full'}`."
        )

    @_github_set.command(name="color")
    async def _set_color(
        self,
        ctx: commands.Context,
        hex_color: discord.Color | ExplicitNone,
    ):
        """Set the RSS feed embed color for the server (enter "None" to reset)."""
        await self.config.guild(ctx.guild).color.set(
            hex_color.value if hex_color is not None else None
        )
        return await ctx.send(
            f"The RSS feed embed color has been set to {hex_color if hex_color else 'the default'}."
        )

    @_github_set.command(name="notify")
    async def _set_notify(self, ctx: commands.Context, true_or_false: bool):
        """Set whether to send repo addition/removal notices to the channel."""
        await self.config.guild(ctx.guild).notify.set(true_or_false)
        return await ctx.send(
            f"Repo addition/removal notifications will {'now' if true_or_false else 'no longer'} be sent."
        )

    @_github_set.command(name="channel")
    async def _set_channel(self, ctx: commands.Context, channel: discord.TextChannel):
        """Set the default RSS feed channel."""

        perms = channel.permissions_for(ctx.guild.me)
        if not (perms.send_messages and perms.embed_links):
            return await ctx.send(
                f"I do not have the necessary permissions (send messages & embed links) in {channel.mention}!"
            )

        await self.config.guild(ctx.guild).channel.set(channel.id)
        return await ctx.send(f"The RSS feed channel has been set to {channel.mention}.")

    @_github_set.command(name="role")
    async def _set_role(self, ctx: commands.Context, role: discord.Role = None):
        """Set the feed role requirement.

        Note: Only those who are a mod or has permissions `manage_channels` can add / remove.
        This is for you to lock to a speficially role to those with the permission to add / remove.
        Only those who have the role can add / remove feeds, if they dont have the role, they will not be able to use this command.
        """
        if not role:
            await self.config.guild(ctx.guild).role.set(None)
            return await ctx.send("The RSS feed role requirement has been removed.")
        else:
            await self.config.guild(ctx.guild).role.set(role.id)
            return await ctx.send(f"The RSS feed role has been set to {role.mention}.")

    @_github_set.command(name="limit")
    async def _set_limit(self, ctx: commands.Context, num: int = 5):
        """Set the RSS feed limit per user."""
        if num < 1:
            return await ctx.send("Please enter a positive integer!")
        await self.config.guild(ctx.guild).limit.set(num)
        return await ctx.send(f"The RSS feed limit per user has been set to {num}.")

    @_github_set.command(name="timestamp")
    async def _set_timestamp(self, ctx: commands.Context, true_or_false: bool):
        """Set whether RSS feed embeds should include a timestamp."""
        await self.config.guild(ctx.guild).timestamp.set(true_or_false)
        return await ctx.send(
            f"Feed embeds will {'now' if true_or_false else 'no longer'} have timestamps."
        )

    @_github_set.command(name="force")
    async def _force(self, ctx: commands.Context, user: discord.Member, name: str):
        """Force a specific feed to post the last commit."""

        async with self.config.member(user).feeds() as feeds:
            if not (feed_config := feeds.get(name)):
                return await ctx.send(NOT_FOUND)

        url = self._url_from_config(feed_config, await self._hosts())
        if not url or not (parsed := await self._fetch(url, [200])):
            return await ctx.send(self._invalid_url(ctx))

        if feed_config["channel"]:
            channel = ctx.guild.get_channel(feed_config["channel"])
        else:
            channel = ctx.guild.get_channel(await self.config.guild(ctx.guild).channel())

        guild_config = await self.config.guild(ctx.guild).all()

        if channel and channel.permissions_for(ctx.guild.me).embed_links:
            return await channel.send(
                embed=self._commit_embeds(
                    entries=[parsed.entries[0]],
                    feed=feed_config,
                    color=guild_config["color"],
                    timestamp=guild_config["timestamp"],
                    short=guild_config["short"],
                )
            )
        else:
            return await ctx.send(
                "Either the set channel has been removed or I do not have permissions to send embeds in the channel."
            )

    @_github_set.command(name="forceall")
    async def _force_all(self, ctx: commands.Context):
        """Force a run of the feed fetching coroutine."""
        async with ctx.typing():
            await self._do_rss_check(guild_to_check=ctx.guild.id)
        return await ctx.tick()

    @_github_set.command(name="rename")
    async def _set_rename(
        self, ctx: commands.Context, user: discord.Member, old_name: str, new_name: str
    ):
        """Rename a user's RSS feed."""

        async with self.config.member(user).feeds() as feeds:
            if new_name in feeds:
                return await ctx.send("The new name is already being used!")

            if old_name not in feeds:
                return await ctx.send(NOT_FOUND)

            feeds[new_name] = feeds.pop(old_name)

        return await ctx.send("Feed successfully renamed.")

    @_github_set.command(name="channeloverride")
    async def _set_channel_override(
        self,
        ctx: commands.Context,
        user: discord.Member,
        feed_name: str,
        channel: discord.TextChannel = None,
    ):
        """Set a channel override for a feed (leave empty to reset)."""

        if channel and not (
            channel.permissions_for(ctx.guild.me).send_messages
            and channel.permissions_for(ctx.guild.me).embed_links
        ):
            return await ctx.send(
                f"I do not have the necessary permissions (send messages & embed links) in {channel.mention}!"
            )

        async with self.config.member(user).feeds() as feeds:
            if feed_name not in feeds:
                return await ctx.send(NOT_FOUND)

            feeds[feed_name]["channel"] = channel.id if channel else None

        return await ctx.send("Feed channel successfully overridden.")

    @_github_set.command(name="listall")
    async def _list_all(self, ctx: commands.Context):
        """List all RSS feeds in the server."""

        feeds_string = ""
        async with ctx.typing():
            for member_id, member_data in (await self.config.all_members(ctx.guild)).items():
                if len(member_data["feeds"]) < 1:
                    continue
                feeds_string += f"{(await self.bot.get_or_fetch_user(member_id)).mention}: `{len(member_data['feeds'])}` feed(s) \n"
                for name, feed in member_data["feeds"].items():
                    feeds_string += f"- `{name}`: <{self._repo_url(**feed)}>\n"
                feeds_string += "\n"

        if not feeds_string:
            return await ctx.send("No RSS feeds have been set up in this server yet.")

        embeds: list[discord.Embed] = []
        for page in pagify(feeds_string, delims=["\n\n"]):
            embeds.append(discord.Embed(description=page, color=await ctx.embed_color()))

        embeds[0].title = "Server RSS Feeds"
        for embed in embeds:
            await ctx.send(embed=embed)

    @_github_set.command(name="view")
    async def _view(self, ctx: commands.Context):
        """View the server settings."""
        settings = await self.config.guild(ctx.guild).all()

        channel_id = settings["channel"]
        channel = ctx.guild.get_channel(channel_id) if channel_id else None

        role_id = settings["role"]
        role = ctx.guild.get_role(role_id) if role_id else None

        return await ctx.send(
            embed=discord.Embed(
                title="Feed Server Settings",
                description=f"**Channel:** {channel.mention if channel else None}\n**Role:** {role.mention if role else None}\n**Limit:** {settings['limit']}\n**Color:** {str(discord.Color(settings['color'])) if settings['color'] else 'Default'}\n**Short:** {settings['short']}\n**Notify:** {settings['notify']}\n**Timestamp:** {settings['timestamp']}",
                color=await ctx.embed_color(),
            )
        )

    @commands.guild_only()
    @commands.mod_or_permissions(manage_channels=True)
    @commands.bot_has_permissions(embed_links=True)
    @commands.group(name="github", aliases=["gh"])
    async def _github(self, ctx: commands.Context):
        """Git RSS Commit Feeds"""

    @_github.command(name="whatlinks")
    async def _what_links(self, ctx: commands.Context):
        """What links can you submit to `[p]github add`?"""
        hosts = await self._hosts()
        e = discord.Embed(
            title=f"What links can you submit to `{ctx.clean_prefix}github add`?",
            color=await ctx.embed_color(),
        )
        e.add_field(
            name="Public Repositories",
            inline=False,
            value=f"Just use your repo url and specify a branch if needed. For example, ```{ctx.clean_prefix}github add TestRepo https://github.com/user/repo/ <optional_branch>```",
        )
        e.add_field(
            name="Supported Sites",
            inline=False,
            value="\n".join(f"- `{host}`" for host in hosts),
        )
        e.add_field(
            name="Private Repositories (This Currently Does Not Work.)",
            inline=False,
            value="Private Repositories cannot be added via rss (or more like this cog at this moment).",
        )
        return await ctx.send(embed=e)

    @_github.command(name="get", aliases=["fetch", "test"])
    async def _get(
        self,
        ctx: commands.Context,
        entries: int | None,
        url: str,
        branch: str | None = None,
    ):
        """Test out fetching a repository url."""

        hosts = await self._hosts()
        if not (feed := self._parse_url_input(url, branch, hosts)):
            return await ctx.send(self._invalid_url(ctx))

        if not (parsed := await self._fetch(self._url_from_config(feed, hosts), [200])):
            return await ctx.send(self._invalid_url(ctx))

        if not parsed.entries:
            return await ctx.send("That feed has no entries yet.")

        guild_config = await self.config.guild(ctx.guild).all()

        return await ctx.send(
            embed=self._commit_embeds(
                entries=parsed.entries[:entries] if entries else [parsed.entries[0]],
                feed=feed,
                color=guild_config["color"],
                timestamp=guild_config["timestamp"],
                short=guild_config["short"],
            )
        )

    @_github.command(name="add")
    async def _add(self, ctx: commands.Context, name: str, url: str, branch: str | None = None):
        """
        Add an RSS feed to the server.

        For the accepted link formats, see `[p]github whatlinks`.
        """
        guild_config = await self.config.guild(ctx.guild).all()

        if (role := guild_config["role"]) and role not in [r.id for r in ctx.author.roles]:
            return await ctx.send(NO_ROLE)

        if len(name) > 20:
            return await ctx.send("That feed name is too long!")
        name = self._escape(name)

        if not (
            (channel := guild_config["channel"]) and (channel := ctx.guild.get_channel(channel))
        ):
            return await ctx.send("The mods have not set up an RSS feed channel yet.")

        hosts = await self._hosts()
        if not (feed := self._parse_url_input(url, branch, hosts)):
            return await ctx.send(self._invalid_url(ctx))

        if not (parsed := await self._fetch(self._url_from_config(feed, hosts), [200, 304])):
            return await ctx.send(self._invalid_url(ctx))

        if not parsed.entries:
            return await ctx.send("That feed has no entries yet.")

        async with self.config.member(ctx.author).feeds() as feeds:
            if name in feeds:
                return await ctx.send("There is already a feed with that name!")
            for n in feeds.values():
                if (
                    feed["host"] == (n.get("host") or DEFAULT_HOST)
                    and feed["user"] == n["user"]
                    and feed["repo"] == n["repo"]
                    and feed["branch"] == n["branch"]
                ):
                    return await ctx.send(
                        "There is already a feed for that repository and branch!"
                    )
            if len(feeds) >= guild_config["limit"]:
                return await ctx.send(
                    f"You already have {guild_config['limit']} feeds in this server!"
                )

            feeds[name] = {
                "host": feed["host"],
                "user": feed["user"],
                "repo": feed["repo"],
                "branch": feed["branch"],
                "token": feed["token"],
                "channel": None,
                "time": datetime.now(tz=timezone.utc).timestamp(),
            }

        if guild_config["notify"]:
            await channel.send(
                embed=discord.Embed(
                    color=discord.Color.green(),
                    description=f"[[{feed['repo']}:{feed['branch'] or 'default'}]]({self._repo_url(**feed)}) has been added by {ctx.author.mention}",
                )
            )

        await channel.send(
            embed=self._commit_embeds(
                entries=[parsed.entries[0]],
                feed=feed,
                color=guild_config["color"],
                timestamp=guild_config["timestamp"],
                short=guild_config["short"],
            )
        )

        return await ctx.send("Feed successfully added.")

    @_github.command(name="remove", aliases=["delete"])
    async def _remove(self, ctx: commands.Context, name: str):
        """Remove an RSS feed from the server."""

        guild_config = await self.config.guild(ctx.guild).all()
        if (role := guild_config["role"]) and role not in [r.id for r in ctx.author.roles]:
            return await ctx.send(NO_ROLE)

        name = self._escape(name)

        async with self.config.member(ctx.author).feeds() as feeds:
            if not (to_remove := feeds.get(name)):
                return await ctx.send(
                    f"There is no feed with that name! Try checking your feeds with `{ctx.clean_prefix}github list`."
                )
            del feeds[name]

        if guild_config["notify"]:
            channel = await self._get_feed_channel(
                ctx.guild.me, guild_config["channel"], to_remove["channel"]
            )
            if channel:
                await channel.send(
                    embed=discord.Embed(
                        color=discord.Color.red(),
                        description=f"[[{to_remove['repo']}:{to_remove['branch'] or 'default'}]]({self._repo_url(**to_remove)}) has been removed by {ctx.author.mention}",
                    )
                )

        return await ctx.send("Feed successfully removed.")

    @_github.command(name="list")
    async def _list(self, ctx: commands.Context):
        """List your RSS feeds in the server."""

        guild_config = await self.config.guild(ctx.guild).all()
        if (role := guild_config["role"]) and role not in [r.id for r in ctx.author.roles]:
            return await ctx.send(NO_ROLE)

        feeds_string = ""
        feeds = await self.config.member(ctx.author).feeds()
        for name, feed in feeds.items():
            feeds_string += f"`{name}`: <{self._repo_url(**feed)}>\n"

        if not feeds_string:
            return await ctx.send(
                f"No feeds found. Try adding one with `{ctx.clean_prefix}github add`!"
            )

        embeds: list[discord.Embed] = []
        for page in pagify(feeds_string):
            embeds.append(discord.Embed(description=page, color=await ctx.embed_color()))

        embeds[0].title = "Your RSS Feeds"
        for embed in embeds:
            await ctx.send(embed=embed)

    async def _do_rss_check(self, guild_to_check: int | None = None) -> None:
        hosts = await self._hosts()
        for guild_id, guild_config in (await self.config.all_guilds()).items():
            if guild_to_check and guild_id != guild_to_check:
                continue

            if (
                not (guild := self.bot.get_guild(guild_id))
                or not (channel := self.bot.get_channel(guild_config["channel"]))
                or not channel.permissions_for(guild.me).send_messages
                or not channel.permissions_for(guild.me).embed_links
            ):
                continue

            async for member_id, member_data in AsyncIter(
                (await self.config.all_members(guild)).items(), steps=100
            ):
                for name, feed in member_data["feeds"].items():
                    try:
                        url = self._url_from_config(feed, hosts)
                        if not url or not (parsed := await self._fetch(url, [200])):
                            continue

                        new_entries, new_time = self.new_entries(parsed.entries, feed["time"])

                        if e := self._commit_embeds(
                            entries=new_entries,
                            feed=feed,
                            color=guild_config["color"],
                            timestamp=guild_config["timestamp"],
                            short=guild_config["short"],
                        ):
                            ch = channel
                            if feed["channel"] and not (
                                (ch := guild.get_channel(feed["channel"]))
                                and ch.permissions_for(guild.me).send_messages
                                and ch.permissions_for(guild.me).embed_links
                            ):
                                ch = None

                            if ch:
                                await ch.send(embed=e)

                            async with self.config.member_from_ids(
                                guild_id, member_id
                            ).feeds() as member_feeds:
                                member_feeds[name]["time"] = new_time.timestamp()

                    except discord.Forbidden:
                        log.warning(
                            "Missing permissions for feed '%s' (guild %s, member %s).",
                            name,
                            guild_id,
                            member_id,
                        )
                    except discord.HTTPException as exc:
                        log.error(
                            "HTTP error posting feed '%s' (guild %s, member %s): %s",
                            name,
                            guild_id,
                            member_id,
                            exc,
                        )
                    except Exception:
                        log.exception(
                            "Unexpected error processing feed '%s' (guild %s, member %s).",
                            name,
                            guild_id,
                            member_id,
                        )

    @tasks.loop(minutes=3)
    async def _github_rss(self):
        await self._do_rss_check()

    @_github_rss.error
    async def _github_rss_error(self, error: Exception):
        log.error("Git RSS task loop encountered an unhandled error.", exc_info=error)
        self._github_rss.restart()

    @_github_rss.before_loop
    async def _before_github_rss(self):
        await self.bot.wait_until_red_ready()
