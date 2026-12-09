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

import discord
from red_commons.logging import getLogger

from .container import CODE_REGEX, RP_URL_REGEX, SPOILER_REGEX


log = getLogger("red.maxcogs.messageguard.utils")

GuildChannel = discord.TextChannel | discord.Thread | discord.ForumChannel
MODERATED_TYPES = frozenset({discord.MessageType.default, discord.MessageType.reply})
WARN_INTERVAL = 3600
_warned: dict[tuple[int, int, str], float] = {}


def has_manage_messages(channel: GuildChannel, me: discord.Member) -> bool:
    return channel.permissions_for(me).manage_messages


def has_send_messages(channel: GuildChannel, me: discord.Member) -> bool:
    return channel.permissions_for(me).send_messages


def can_moderate(channel: GuildChannel, me: discord.Member) -> bool:
    return has_manage_messages(channel, me)


def log_missing_permissions(
    channel: discord.TextChannel | discord.Thread,
    guild: discord.Guild,
    feature: str,
) -> None:
    key = (guild.id, channel.id, feature)
    now = time.monotonic()
    if key in _warned and now - _warned[key] < WARN_INTERVAL:
        return
    _warned[key] = now
    log.warning(
        "[%s] Missing manage_messages in %s (%s / %s)",
        feature,
        channel,
        guild.name,
        guild.id,
    )


def is_forwarded_message(message: discord.Message) -> bool:
    reference = message.reference
    return reference is not None and reference.type == discord.MessageReferenceType.forward


def has_allowed_role(member: discord.Member, allowed_roles: set[int]) -> bool:
    return any(role.id in allowed_roles for role in member.roles)


def message_text(message: discord.Message) -> str:
    snapshots = getattr(message, "message_snapshots", None) or []
    parts = [message.content, *(snapshot.content for snapshot in snapshots)]
    return "\n".join(part for part in parts if part)


def message_attachments(message: discord.Message) -> list[discord.Attachment]:
    snapshots = getattr(message, "message_snapshots", None) or []
    return [*message.attachments, *(a for snapshot in snapshots for a in snapshot.attachments)]


def has_spoiler(message: discord.Message) -> bool:
    text = CODE_REGEX.sub("", message_text(message))
    return bool(SPOILER_REGEX.search(text)) or any(
        attachment.is_spoiler() for attachment in message_attachments(message)
    )


def has_attachment_or_link(message: discord.Message) -> bool:
    return bool(message_attachments(message)) or bool(RP_URL_REGEX.search(message_text(message)))


async def safe_send(channel: discord.abc.Messageable, *args, **kwargs) -> None:
    try:
        await channel.send(*args, **kwargs)
    except discord.HTTPException as e:
        log.warning("Failed to send message in %s: %s", channel, e)


def _only(user: discord.abc.Snowflake | None) -> discord.AllowedMentions:
    return discord.AllowedMentions(users=[user] if user else False, roles=False, everyone=False)


async def send_forward_warning(message: discord.Message, warn_message: str) -> None:
    if not has_send_messages(message.channel, message.guild.me):
        return
    await safe_send(
        message.channel,
        f"{message.author.mention} {warn_message}"[:2000],
        delete_after=15,
        allowed_mentions=_only(message.author),
    )


async def send_spoiler_warning(
    message: discord.Message,
    warn_message: str,
    delete_after: int,
    use_embed: bool,
    embed_color: discord.Color,
) -> None:
    perms = message.channel.permissions_for(message.guild.me)
    if not perms.send_messages:
        return
    if use_embed and perms.embed_links:
        embed = discord.Embed(title="Spoiler Warning", description=warn_message, color=embed_color)
        await safe_send(
            message.channel,
            message.author.mention,
            embed=embed,
            delete_after=delete_after,
            allowed_mentions=_only(message.author),
        )
    else:
        await safe_send(
            message.channel,
            f"{message.author.mention}, {warn_message}"[:2000],
            delete_after=delete_after,
            allowed_mentions=_only(message.author),
        )


async def send_restrict_warning(
    message: discord.Message,
    warning_message: str,
    title: str,
    delete_after: int,
    use_embed: bool,
    mentionable: bool,
) -> None:
    perms = message.channel.permissions_for(message.guild.me)
    if not perms.send_messages:
        return
    name = (
        message.author.mention
        if mentionable
        else discord.utils.escape_mentions(message.author.display_name)
    )
    mentions = _only(message.author if mentionable else None)
    if use_embed and not perms.embed_links:
        log.warning(
            "[RestrictPosts] Missing embed_links in %s (%s). Falling back to text.",
            message.channel,
            message.guild.id,
        )
    if use_embed and perms.embed_links:
        embed = discord.Embed(
            title=title, description=f"{name}: {warning_message}"[:4096], color=0xFF0000
        )
        await safe_send(
            message.channel,
            message.author.mention if mentionable else None,
            embed=embed,
            delete_after=delete_after,
            allowed_mentions=mentions,
        )
    else:
        await safe_send(
            message.channel,
            f"{name} {warning_message}"[:2000],
            delete_after=delete_after,
            allowed_mentions=mentions,
        )


async def send_log(
    message: discord.Message,
    feature: str,
    color: discord.Color,
    log_channel_id: int,
) -> None:
    guild = message.guild
    if not guild:
        return
    log_channel = guild.get_channel_or_thread(log_channel_id)
    if not isinstance(log_channel, (discord.TextChannel, discord.Thread)):
        return
    perms = log_channel.permissions_for(guild.me)
    if not perms.send_messages or not perms.embed_links:
        log.warning(
            "[%s] Missing send_messages or embed_links in log channel %s (%s)",
            feature,
            log_channel,
            guild.id,
        )
        return
    content = message_text(message) or "*No text content*"
    if len(content) > 3500:
        content = content[:3497] + "..."
    is_forward = is_forwarded_message(message)
    embed = discord.Embed(
        title=f"[{feature}] {'Forwarded ' if is_forward else ''}Message Deleted",
        description=content,
        color=color,
        timestamp=message.created_at,
    )
    embed.set_author(
        name=f"{message.author} ({message.author.id})",
        icon_url=message.author.display_avatar.url,
    )
    embed.add_field(name="Channel", value=message.channel.mention, inline=True)
    embed.add_field(name="Author", value=message.author.mention, inline=True)
    embed.add_field(name="Jump URL", value=f"[Jump to message]({message.jump_url})", inline=True)
    chunks: list[list[str]] = [[]]
    for attachment in message_attachments(message):
        if chunks[-1] and len("\n".join([*chunks[-1], attachment.url])) > 1024:
            chunks.append([])
        chunks[-1].append(attachment.url)
    for index, chunk in enumerate(chunks, 1):
        if chunk:
            name = "Attachments" if len(chunks) == 1 else f"Attachments (Part {index})"
            embed.add_field(name=name, value="\n".join(chunk), inline=False)
    try:
        await log_channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException as e:
        log.error("[%s] Failed to send log to %s (%s): %s", feature, log_channel, guild.id, e)
