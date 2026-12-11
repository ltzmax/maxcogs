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
import contextlib
import copy
import random
from datetime import datetime, timedelta, timezone
from io import BytesIO
from typing import Any, Final, cast

import aiohttp
import discord
from red_commons.logging import getLogger
from redbot.core import Config, bank, commands
from redbot.core.bot import Red
from redbot.core.utils.chat_formatting import humanize_list, humanize_number
from redbot.core.utils.views import ConfirmView, SimpleMenu

from .view import HoneycombView

log = getLogger("red.maxcogs.honeycombs")

IMAGE_FORMATS: Final[list[str]] = ["JPEG/JPG", "PNG", "GIF", "WEBP"]
IMAGE_SIGNATURES: Final[tuple[bytes, ...]] = (b"\xff\xd8\xff", b"\x89PNG", b"GIF8")
MAX_BALANCE: Final[int] = 2**63 - 1
JOIN_WINDOW: Final[int] = 120
DM_DELAY: Final[int] = 1

DEFAULT_SHAPE_ODDS: dict[str, int] = {
    "circle": 20,
    "triangle": 20,
    "star": 20,
    "umbrella": 8,
}

DEFAULT_GUILD: Final[dict[str, Any]] = {
    "default_start_image": None,
    "shapes": ["circle⭕️", "triangle△", "star⭐️", "umbrella☂️"],
    "shape_odds": DEFAULT_SHAPE_ODDS,
    "mod_only_command": False,
    "minimum_players": 2,
    "default_minutes": 10,
    "dm_results": True,
}


def is_supported_image(data: bytes) -> bool:
    if data.startswith(b"RIFF"):
        return data[8:12] == b"WEBP"
    return data.startswith(IMAGE_SIGNATURES)


class GameState:
    def __init__(self, guild: discord.Guild):
        self.guild = guild
        self.active = False
        self.joining = False
        self.players: dict[int, dict[str, Any]] = {}
        self.start_time: datetime | None = None
        self.end_time: datetime | None = None
        self.winning_price = 0
        self.losing_price = 0


class HoneyCombs(commands.Cog):
    """Play Honeycombs."""

    __version__: Final[str] = "2.3.0"
    __author__: Final[str] = "MAX"
    __docs__: Final[str] = "https://github.com/ltzmax/maxcogs/blob/master/docs/HoneyCombs.md"

    def __init__(self, bot: Red):
        self.bot = bot
        self.config = Config.get_conf(self, identifier=34562809777, force_registration=True)
        self.cache: dict[str, Any] = {"global": {}, "guilds": {}}
        self.game_states: dict[int, GameState] = {}
        self.locks: dict[int, asyncio.Lock] = {}
        self._game_tasks: dict[int, asyncio.Task] = {}
        self._dm_tasks: set[asyncio.Task] = set()
        self.session = aiohttp.ClientSession()
        default_global = {
            "winning_price": 100,
            "losing_price": 100,
        }
        self.config.register_global(**default_global)
        self.config.register_guild(**DEFAULT_GUILD)

    def format_help_for_context(self, ctx: commands.Context) -> str:
        """Thanks Sinbad!"""
        pre_processed = super().format_help_for_context(ctx)
        return f"{pre_processed}\n\nAuthor: {self.__author__}\nCog Version: {self.__version__}\nDocs: {self.__docs__}"

    async def red_delete_data_for_user(self, **kwargs: Any) -> None:
        """Nothing to delete."""
        return

    async def cog_load(self) -> None:
        self.cache["global"] = await self.config.all()
        for guild in self.bot.guilds:
            self.cache["guilds"][guild.id] = await self.config.guild(guild).all()

    async def get_guild_config(self, guild: discord.Guild) -> dict[str, Any]:
        if guild.id not in self.cache["guilds"]:
            self.cache["guilds"][guild.id] = await self.config.guild(guild).all()
        return self.cache["guilds"][guild.id]

    async def update_guild_config(self, guild: discord.Guild, key: str, value: Any):
        guild_config = await self.get_guild_config(guild)
        guild_config[key] = value
        await self.config.guild(guild).set_raw(key, value=value)

    async def update_global_config(self, key: str, value: Any):
        self.cache["global"][key] = value
        await self.config.set_raw(key, value=value)

    def get_game_state(self, guild: discord.Guild) -> GameState:
        if guild.id not in self.game_states:
            self.game_states[guild.id] = GameState(guild)
        return self.game_states[guild.id]

    def get_lock(self, guild: discord.Guild) -> asyncio.Lock:
        if guild.id not in self.locks:
            self.locks[guild.id] = asyncio.Lock()
        return self.locks[guild.id]

    async def cog_unload(self):
        tasks = list(self._game_tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        for guild_id, game_state in self.game_states.items():
            if game_state.players:
                await self.refund_players(game_state.guild)
                game_state.players.clear()
            game_state.active = False
            game_state.joining = False
        for task in list(self._dm_tasks):
            task.cancel()
        await self.session.close()

    async def _get_member(self, guild: discord.Guild, user_id: int) -> discord.Member | None:
        member = guild.get_member(user_id)
        if member is None:
            try:
                member = await guild.fetch_member(user_id)
            except discord.HTTPException:
                return None
        return member

    async def refund_players(self, guild: discord.Guild) -> None:
        game_state = self.get_game_state(guild)
        for data in game_state.players.values():
            if data.get("settled"):
                continue
            data["settled"] = True
            paid = data.get("paid", 0)
            if paid <= 0:
                continue
            member = await self._get_member(guild, data["user_id"])
            if member is None:
                log.warning(
                    "Could not refund the stake of %s: not in the server.", data["user_id"]
                )
                continue
            try:
                await bank.deposit_credits(member, paid)
            except Exception:
                log.exception("Could not refund the stake of %s.", data["user_id"])

    async def _settle_player(
        self,
        guild: discord.Guild,
        number: int,
        data: dict[str, Any],
        shape_odds: dict[str, int],
        winning_price: int,
        currency_name: str,
    ) -> dict[str, Any]:
        data["settled"] = True
        paid = data.get("paid", 0)
        shape = data["shape"]
        member = await self._get_member(guild, data["user_id"])
        if member is None:
            return {
                "passed": False,
                "label": f"Player {number} - Unknown (ID: {data['user_id']}) | Shape: {shape} - Left the server",
                "error": None,
                "amount": 0,
                "user_id": None,
                "paid": paid,
            }

        label = f"Player {number} - {member.display_name} (ID: {member.id}) | Shape: {shape}"
        shape_key = next((k for k in shape_odds if k in shape.lower()), None)
        chance = shape_odds.get(shape_key, 20) / 100 if shape_key else 0.20
        result = {
            "passed": False,
            "label": label,
            "error": None,
            "amount": 0,
            "user_id": member.id,
            "paid": paid,
        }
        if random.random() >= chance:
            return result

        result["passed"] = True
        total = paid + winning_price
        if total <= 0:
            return result
        try:
            await bank.deposit_credits(member, total)
        except Exception as e:
            result["label"] = f"{label} - Deposit Failed"
            result["error"] = (
                f"Failed to deposit {humanize_number(total)} {currency_name} to {member.mention}: {e!s}"
            )
            return result
        result["amount"] = total
        return result

    async def _send_dms(
        self, guild: discord.Guild, notices: list[dict[str, Any]], currency_name: str
    ) -> None:
        for notice in notices:
            member = guild.get_member(notice["user_id"])
            if member is None:
                continue
            if notice["passed"]:
                embed = discord.Embed(
                    title="🎉 You Passed!",
                    description=(
                        "You successfully carved your shape!"
                        + (
                            f"\n\nYou received **{humanize_number(notice['amount'])} {currency_name}**."
                            if notice["amount"] > 0
                            else ""
                        )
                    ),
                    color=discord.Color.green(),
                )
            else:
                embed = discord.Embed(
                    title="💀 You were Eliminated.",
                    description=(
                        "Your shape broke during the challenge."
                        + (
                            f"\n\nYou lost your stake of **{humanize_number(notice['paid'])} {currency_name}**."
                            if notice["paid"] > 0
                            else ""
                        )
                    ),
                    color=discord.Color.red(),
                )
            embed.set_footer(text=f"Game was held in {guild.name}")
            try:
                await member.send(embed=embed)
            except discord.HTTPException:
                log.debug(f"Could not send DM to {member} about game results.")
            await asyncio.sleep(DM_DELAY)

    async def run_game(self, ctx: commands.Context):
        game_state = self.get_game_state(ctx.guild)
        guild_config = await self.get_guild_config(ctx.guild)
        channel = ctx.channel

        if not game_state.players:
            await channel.send("No players joined the game.")
            return

        default_minutes = guild_config["default_minutes"]
        game_state.end_time = datetime.now(timezone.utc) + timedelta(minutes=default_minutes)
        end_timestamp = int(game_state.end_time.timestamp())

        embed = discord.Embed(
            title="Honeycombs Challenge",
            color=await ctx.embed_color(),
            description=(
                f"Let the game begin!\n"
                f"The bot will finish <t:{end_timestamp}:R> to decide whether you Pass or are Eliminated.\n"
                f"Good luck!"
            ),
        )
        embed.add_field(name="Players:", value=len(game_state.players))
        await channel.send(embed=embed)

        await asyncio.sleep(default_minutes * 60)

        winning_price = game_state.winning_price
        losing_price = game_state.losing_price
        currency_name = await bank.get_currency_name(ctx.guild)
        guild_config = await self.get_guild_config(ctx.guild)
        shape_odds = guild_config.get("shape_odds", dict(DEFAULT_SHAPE_ODDS))

        passed_players, failed_players = [], []
        error_messages = []
        notices = []

        for num, data in list(game_state.players.items()):
            outcome = await asyncio.shield(
                self._settle_player(ctx.guild, num, data, shape_odds, winning_price, currency_name)
            )
            (passed_players if outcome["passed"] else failed_players).append(outcome["label"])
            if outcome["error"]:
                error_messages.append(outcome["error"])
            if outcome["user_id"] is not None:
                notices.append(outcome)

        passed_content = (
            "Passed Players:\n" + "\n".join(passed_players)
            if passed_players
            else "No players passed."
        )
        failed_content = (
            "\n\nEliminated Players:\n" + "\n".join(failed_players)
            if failed_players
            else "\nNo players were eliminated."
        )
        error_content = "\n\nErrors:\n" + "\n".join(error_messages) if error_messages else ""
        full_content = passed_content + failed_content + error_content

        embed = discord.Embed(
            title="Here is your Results",
            color=await ctx.embed_color(),
            description="Check the attached file for the full results.",
        )
        if winning_price == 0 and losing_price == 0:
            embed.add_field(
                name="Game Entry:",
                value="This game was free to enter; no rewards were given, and no currency was lost.",
            )
        else:
            embed.add_field(
                name="Winning Price:",
                value=f"{humanize_number(winning_price)} {currency_name}",
            )
            embed.add_field(
                name="Losing Price:",
                value=f"{humanize_number(losing_price)} {currency_name}",
            )
        embed.set_footer(text="Thank you for playing!")
        file = discord.File(BytesIO(full_content.encode()), filename="honeycombs_results.txt")
        await channel.send(embed=embed, file=file)

        if guild_config.get("dm_results", True) and notices:
            task = asyncio.create_task(self._send_dms(ctx.guild, notices, currency_name))
            self._dm_tasks.add(task)
            task.add_done_callback(self._dm_tasks.discard)

    @commands.guild_only()
    @commands.hybrid_command()
    @commands.cooldown(1, 60, commands.BucketType.guild)
    @commands.bot_has_permissions(embed_links=True, attach_files=True)
    async def honeycombs(self, ctx: commands.Context):
        """
        Start a game of Honeycombs.

        You need at least 2 players to start the game.
        The maximum number of players is 456.
        """
        guild_config = await self.get_guild_config(ctx.guild)
        game_state = self.get_game_state(ctx.guild)
        async with self.get_lock(ctx.guild):
            if game_state.active:
                return await ctx.send(
                    "A game is already in progress in this server.",
                    reference=ctx.message.to_reference(fail_if_not_exists=False),
                )

            if (
                guild_config["mod_only_command"]
                and not cast(discord.Member, ctx.author).guild_permissions.manage_messages
            ):
                return await ctx.send(
                    "This command is only available to moderators.",
                    reference=ctx.message.to_reference(fail_if_not_exists=False),
                )

            game_state.active = True
            game_state.joining = True
            game_state.players.clear()
            game_state.winning_price = self.cache["global"]["winning_price"]
            game_state.losing_price = self.cache["global"]["losing_price"]

        game_state.start_time = datetime.now(timezone.utc) + timedelta(seconds=JOIN_WINDOW)
        end_time = int(game_state.start_time.timestamp())
        view = HoneycombView(self, ctx.guild)

        try:
            currency_name = await bank.get_currency_name(ctx.guild)
            await view.setup(
                guild_config,
                game_state.winning_price,
                game_state.losing_price,
                currency_name,
                end_time,
            )
            message = await ctx.send(view=view)
        except Exception:
            game_state.active = False
            game_state.joining = False
            raise
        view.message = message
        task = asyncio.create_task(self.wait_for_players(ctx, view))
        self._game_tasks[ctx.guild.id] = task

    async def wait_for_players(self, ctx: commands.Context, view: HoneycombView):
        game_state = self.get_game_state(ctx.guild)
        try:
            await asyncio.sleep(JOIN_WINDOW)
            async with self.get_lock(ctx.guild):
                game_state.joining = False
            view.stop()
            await view.on_timeout()

            guild_config = await self.get_guild_config(ctx.guild)
            minimum_players = guild_config["minimum_players"]
            if len(game_state.players) < minimum_players:
                await self.refund_players(ctx.guild)
                refunded = (
                    " Entry stakes have been refunded." if game_state.losing_price > 0 else ""
                )
                await ctx.channel.send(
                    f"Not enough players entered the game ({len(game_state.players)}/{minimum_players}). Game has been canceled.{refunded}"
                )
                return

            await self.run_game(ctx)
        except asyncio.CancelledError:
            view.stop()
            await self.refund_players(ctx.guild)
            raise
        except Exception:
            log.exception("Honeycombs game failed in guild %s.", ctx.guild.id)
            view.stop()
            await self.refund_players(ctx.guild)
            with contextlib.suppress(discord.HTTPException):
                await ctx.channel.send(
                    "Something went wrong and the game was canceled. Any entry stakes that were not paid out have been refunded."
                )
        finally:
            game_state.players.clear()
            game_state.active = False
            game_state.joining = False
            self._game_tasks.pop(ctx.guild.id, None)

    @commands.group()
    @commands.guild_only()
    async def honeycombset(self, ctx: commands.Context):
        """Settings for the HoneyCombs cog."""

    @honeycombset.command(name="checklist")
    @commands.cooldown(1, 60, commands.BucketType.guild)
    async def checklist(self, ctx: commands.Context):
        """
        Check the list of players in the current game.

        Shows all players who have joined along with their player numbers.
        """
        game_state = self.get_game_state(ctx.guild)
        if not game_state.players:
            return await ctx.send("No ongoing game found.")

        player_list = [f"Player {number}" for number in game_state.players]
        pages = ["\n".join(player_list[i : i + 10]) for i in range(0, len(player_list), 10)]
        await SimpleMenu(
            pages,
            disable_after_timeout=True,
            timeout=120,
        ).start(ctx)

    @commands.admin()
    @honeycombset.command(name="reset", aliases=["clear"])
    async def reset(self, ctx: commands.Context):
        """
        Reset the game settings.

        Allow administrators to reset the game settings for the server in case of any issues or to start fresh again.
        Entry stakes of a running game are refunded.
        """
        game_state = self.get_game_state(ctx.guild)
        if not game_state.players and not game_state.active:
            return await ctx.send("Game settings are already reset.")

        view = ConfirmView(ctx.author, disable_buttons=True)
        await ctx.send("Are you sure you want to reset the game settings?", view=view)
        await view.wait()
        if view.result:
            task = self._game_tasks.get(ctx.guild.id)
            if task:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            await self.refund_players(ctx.guild)
            game_state.players.clear()
            game_state.active = False
            game_state.joining = False
            self.cache["guilds"][ctx.guild.id] = copy.deepcopy(DEFAULT_GUILD)
            await self.config.guild(ctx.guild).clear()
            await ctx.send("Game settings have been reset.")
        else:
            await ctx.send("Game settings were not reset.")

    @honeycombset.group(name="setimage", aliases=["setimg"], invoke_without_command=True)
    @commands.admin()
    async def setimage(self, ctx: commands.Context, *, image_url: str | None = None):
        """
        Set the start image for the game.

        The start image is the image that will be shown when the game starts.
        You can set the image by providing a URL or by attaching an image/gif to the command.
        Only JPG / JPEG / PNG / GIF / WEBP format is supported.
        Discord attachment links expire after a while, so use a permanent URL for a lasting image.
        """
        await ctx.typing()
        if len(ctx.message.attachments) > 0:
            image_url = ctx.message.attachments[0].url
        elif image_url is None:
            return await ctx.send("You must provide a URL or attach an image.")

        try:
            async with self.session.get(image_url, timeout=aiohttp.ClientTimeout(total=10)) as r:
                if r.status != 200:
                    return await ctx.send("Failed to set the start image. URL is invalid.")
                data = await r.content.read(64)
        except aiohttp.ClientError:
            return await ctx.send("Failed to set the start image. Client error.")
        except asyncio.TimeoutError:
            return await ctx.send("Failed to set the start image. Timeout error.")

        if not data or not is_supported_image(data):
            return await ctx.send(
                f"Failed to set the start image. Only {humanize_list(IMAGE_FORMATS)} format is supported."
            )

        await self.update_guild_config(ctx.guild, "default_start_image", image_url)
        await ctx.send("The start image has been set.")

    @setimage.command(name="clear", aliases=["reset"])
    @commands.admin()
    async def setimage_clear(self, ctx: commands.Context):
        """Clear the start image (disables it)."""
        await self.update_guild_config(ctx.guild, "default_start_image", None)
        await ctx.send("The start image has been cleared.")

    @commands.admin()
    @honeycombset.command(name="modonly")
    async def mod_only(self, ctx: commands.Context, state: bool | None = None):
        """
        Set whether only moderators can start the game.

        If set to True, only moderators can start the game.
        If set to False, anyone can start the game.
        """
        if state is None:
            guild_config = await self.get_guild_config(ctx.guild)
            state = not guild_config["mod_only_command"]
        await self.update_guild_config(ctx.guild, "mod_only_command", state)
        await ctx.send(f"Mod only command has been set to {state}.")

    @commands.admin()
    @honeycombset.command(name="dmresults")
    async def dm_results(self, ctx: commands.Context, state: bool | None = None):
        """
        Set whether players get a DM with their result when a game ends.

        The DMs are sent after the results are posted, one at a time.
        """
        if state is None:
            guild_config = await self.get_guild_config(ctx.guild)
            state = not guild_config["dm_results"]
        await self.update_guild_config(ctx.guild, "dm_results", state)
        await ctx.send(f"DM results has been set to {state}.")

    @commands.admin()
    @honeycombset.command(name="endtime")
    async def endtime(self, ctx: commands.Context, default_minutes: commands.Range[int, 10, 720]):
        """
        Change the default minutes for when the game should end.

        The default is 10 minutes.
        The maximum is 720 minutes (12 hours).
        """
        await self.update_guild_config(ctx.guild, "default_minutes", default_minutes)
        await ctx.send(f"The default minutes has been set to {default_minutes} minutes.")

    @commands.admin()
    @honeycombset.command(name="minimumplayers")
    async def minimum_players(
        self, ctx: commands.Context, minimum_players: commands.Range[int, 2, 15]
    ):
        """
        Set the minimum number of players needed to start a game.

        The default minimum is 2 players.
        """
        await self.update_guild_config(ctx.guild, "minimum_players", minimum_players)
        await ctx.send(f"The minimum number of players has been set to {minimum_players}.")

    @commands.admin()
    @honeycombset.command(name="shapeodds")
    async def shape_odds_cmd(
        self,
        ctx: commands.Context,
        shape: str,
        percentage: commands.Range[int, 1, 99],
    ):
        """
        Set the pass-chance percentage for a specific shape.

        Shape must be one of: circle, triangle, star, umbrella.
        Percentage is 1–99 (e.g. 20 means a 20% chance of passing).

        Default values:
        - circle: 20%
        - triangle: 20%
        - star: 20%
        - umbrella: 8%
        """
        shape = shape.lower()
        valid_shapes = list(DEFAULT_SHAPE_ODDS.keys())
        if shape not in valid_shapes:
            return await ctx.send(f"Invalid shape. Must be one of: {humanize_list(valid_shapes)}.")
        guild_config = await self.get_guild_config(ctx.guild)
        odds = dict(guild_config.get("shape_odds", DEFAULT_SHAPE_ODDS))
        odds[shape] = percentage
        await self.update_guild_config(ctx.guild, "shape_odds", odds)
        await ctx.send(f"Pass chance for **{shape}** has been set to **{percentage}%**.")

    @commands.is_owner()
    @honeycombset.command(name="winningprice")
    async def winning_price(
        self, ctx: commands.Context, amount: commands.Range[int, 0, MAX_BALANCE]
    ):
        """
        Set the winning price for the game.

        This is paid on top of the returned entry stake. Set the price to 0 to disable it.
        The default winning price is 100 credits.
        """
        currency_name = await bank.get_currency_name(ctx.guild)
        await self.update_global_config("winning_price", amount)
        await ctx.send(
            f"The winning price has been set to {humanize_number(amount)} {currency_name}."
        )

    @commands.is_owner()
    @honeycombset.command(name="losingprice")
    async def losing_price(
        self, ctx: commands.Context, amount: commands.Range[int, 0, MAX_BALANCE]
    ):
        """
        Set the losing price for the game.

        This is the entry stake. It is taken when a player enters and returned if they pass.
        Set the price to 0 to make the game free to enter.
        The default losing price is 100 credits.
        """
        currency_name = await bank.get_currency_name(ctx.guild)
        await self.update_global_config("losing_price", amount)
        await ctx.send(
            f"The losing price has been set to {humanize_number(amount)} {currency_name}."
        )

    @commands.mod()
    @honeycombset.command(name="settings")
    @commands.cooldown(1, 5, commands.BucketType.guild)
    @commands.bot_has_permissions(embed_links=True)
    async def settings(self, ctx: commands.Context):
        """View the current game settings."""
        guild_config = await self.get_guild_config(ctx.guild)
        global_config = self.cache["global"]
        currency_name = await bank.get_currency_name(ctx.guild)

        embed = discord.Embed(
            title="Current Game Settings",
            description="View the current game settings.",
            color=await ctx.embed_color(),
        )
        if await self.bot.is_owner(ctx.author):
            embed.add_field(
                name="Winning Price",
                value=f"{humanize_number(global_config.get('winning_price', 0))} {currency_name}",
            )
            embed.add_field(
                name="Losing Price",
                value=f"{humanize_number(global_config.get('losing_price', 0))} {currency_name}",
            )
        embed.add_field(
            name="Mod Only Command",
            value=guild_config.get("mod_only_command", False),
            inline=False,
        )
        embed.add_field(
            name="DM Results",
            value=guild_config.get("dm_results", True),
            inline=False,
        )
        embed.add_field(
            name="Minimum Players",
            value=guild_config.get("minimum_players", 2),
            inline=False,
        )
        embed.add_field(
            name="Default Game Duration",
            value=f"{guild_config.get('default_minutes', 10)} minutes",
            inline=False,
        )
        shape_odds = guild_config.get("shape_odds", DEFAULT_SHAPE_ODDS)
        odds_display = "\n".join(f"{shape}: {pct}%" for shape, pct in shape_odds.items())
        embed.add_field(
            name="Shape Pass Odds",
            value=odds_display,
            inline=False,
        )
        start_image_url = guild_config.get("default_start_image", None)
        start_image_value = (
            f"[View Start Image]({start_image_url})" if start_image_url else "Not set"
        )
        embed.add_field(name="Start Image", value=start_image_value, inline=False)
        await ctx.send(embed=embed)
