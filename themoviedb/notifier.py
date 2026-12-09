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
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Any

import aiohttp
import discord
from red_commons.logging import getLogger

from .studios import STUDIOS


log = getLogger("red.maxcogs.themoviedb.notifier")

FEED = "https://www.youtube.com/feeds/videos.xml?channel_id={}"
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
WEBHOOK_NAME = "Trailer Notifications"
MENTION_ROLES = discord.AllowedMentions(roles=True)


def latest_video(xml: str) -> dict[str, Any] | None:
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    for entry in root.findall("a:entry", NS)[:5]:
        link = entry.find("a:link", NS)
        video = entry.find("yt:videoId", NS)
        published = entry.find("a:published", NS)
        title = entry.find("a:title", NS)
        if any(node is None for node in (link, video, published, title)):
            continue
        url = link.attrib.get("href", "")
        if "/shorts/" in url:
            continue
        return {
            "id": video.text,
            "title": title.text,
            "url": url,
            "ts": datetime.fromisoformat(published.text.replace("Z", "+00:00")).timestamp(),
        }
    return None


class Notifier:
    def __init__(self, cog) -> None:
        self.cog = cog
        self.bot = cog.bot

    async def _fetch(self, key: str, sem: asyncio.Semaphore) -> tuple[str, dict[str, Any] | None]:
        async with sem:
            try:
                async with self.cog.tmdb.session.get(FEED.format(STUDIOS[key].id)) as resp:
                    if resp.status == 200:
                        return key, latest_video(await resp.text())
                    log.debug("Feed for %s answered %s", key, resp.status)
            except (aiohttp.ClientError, asyncio.TimeoutError) as error:
                log.warning("Feed for %s failed: %s", key, error)
        return key, None

    async def run(self) -> None:
        guilds = await self.cog.config.all_guilds()
        wanted = {
            key
            for data in guilds.values()
            if data.get("notification_channel")
            for key, status in data.get("channels_status", {}).items()
            if status.get("enabled") and key in STUDIOS
        }
        if not wanted:
            return
        sem = asyncio.Semaphore(6)
        latest = dict(await asyncio.gather(*(self._fetch(k, sem) for k in wanted)))
        for guild_id, data in guilds.items():
            guild = self.bot.get_guild(guild_id)
            if guild and data.get("notification_channel"):
                await self._deliver(guild, data, latest)

    async def _deliver(self, guild: discord.Guild, data: dict, latest: dict) -> None:
        channel = guild.get_channel(data["notification_channel"])
        if channel is None or not channel.permissions_for(guild.me).send_messages:
            return

        statuses = data.get("channels_status", {})
        updates: dict[str, dict[str, Any]] = {}
        fresh: list[tuple[str, dict[str, Any]]] = []
        for key, status in statuses.items():
            video = latest.get(key)
            if not status.get("enabled") or not video:
                continue
            if status.get("last_video_id") is None:
                updates[key] = {"last_video_id": video["id"], "last_published_ts": video["ts"]}
            elif video["id"] != status["last_video_id"] and video["ts"] > status.get(
                "last_published_ts", 0
            ):
                updates[key] = {"last_video_id": video["id"], "last_published_ts": video["ts"]}
                fresh.append((key, video))

        if updates:
            async with self.cog.config.guild(guild).channels_status() as stored:
                for key, values in updates.items():
                    stored.setdefault(key, {}).update(values)
        if not fresh:
            return

        role = guild.get_role(data.get("ping_role") or 0)
        mention = f"{role.mention} " if role else ""
        webhook = None
        if data.get("use_webhook", True) and guild.me.guild_permissions.manage_webhooks:
            webhook = await self._webhook(channel, guild)

        for key, video in sorted(fresh, key=lambda item: item[1]["ts"]):
            text = f"{mention}**{STUDIOS[key].name}** just uploaded:\n**{video['title']}**\n{video['url']}"
            webhook = await self._send(channel, webhook, text)

    async def _webhook(self, channel: discord.TextChannel, guild: discord.Guild):
        try:
            for hook in await channel.webhooks():
                if hook.name == WEBHOOK_NAME and hook.user == self.bot.user:
                    return hook
            return await channel.create_webhook(name=WEBHOOK_NAME)
        except discord.Forbidden:
            await self.cog.config.guild(guild).use_webhook.set(False)
            log.warning(
                "Missing webhook access in %s, webhooks turned off for the server.", channel
            )
        except discord.HTTPException as error:
            if error.code == 30007:
                await self.cog.config.guild(guild).use_webhook.set(False)
            log.warning("Could not get a webhook in %s: %s", channel, error)
        return None

    async def _send(self, channel: discord.TextChannel, webhook, text: str):
        if webhook:
            try:
                await webhook.send(
                    content=text,
                    username=self.bot.user.display_name,
                    avatar_url=self.bot.user.display_avatar.url,
                    allowed_mentions=MENTION_ROLES,
                )
                return webhook
            except discord.HTTPException as error:
                log.warning("Webhook send failed in %s: %s", channel, error)
        try:
            await channel.send(text, allowed_mentions=MENTION_ROLES)
        except discord.HTTPException as error:
            log.error("Could not post a trailer in %s: %s", channel, error)
        return None
