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
import random

import discord
from red_commons.logging import getLogger
from redbot.core import bank
from redbot.core.utils.chat_formatting import humanize_number

log = getLogger("red.maxcogs.honeycombs.view")

MAX_PLAYERS = 456
UPDATE_DELAY = 2


class JoinButton(discord.ui.Button):
    def __init__(self, label: str, guild_id: int):
        super().__init__(
            custom_id=f"join_honeycombs:{guild_id}", label=label, style=discord.ButtonStyle.blurple
        )

    async def callback(self, interaction: discord.Interaction):
        view: HoneycombView | None = self.view  # type: ignore
        if view is None or interaction.guild is None:
            return
        await interaction.response.defer(ephemeral=True)
        cog = view.cog
        game_state = cog.get_game_state(view.guild)
        guild_config = await cog.get_guild_config(view.guild)
        currency_name = await bank.get_currency_name(interaction.guild)
        winning_price = view.cog.cache["global"]["winning_price"]
        losing_price = view.cog.cache["global"]["losing_price"]
        user_balance = await bank.get_balance(interaction.user)

        if user_balance < winning_price + losing_price:
            return await interaction.response.send_message(
                f"You do not have enough {currency_name} to enter the game.",
                ephemeral=True,
            )

        player_ids = {data["user_id"] for data in game_state.players.values()}
        if interaction.user.id in player_ids:
            for number, data in game_state.players.items():
                if data["user_id"] == interaction.user.id:
                    return await interaction.response.send_message(
                        f"You are already in the game as `Player {number}` with shape {data['shape']}. You cannot leave.",
                        ephemeral=True,
                    )

        if len(game_state.players) >= 456:
            return await interaction.response.send_message(
                "The game is already full. Please wait for the next game to start.",
                ephemeral=True,
            )
        await interaction.followup.send(text, ephemeral=True)
        if joined:
            view.schedule_update()

    async def enter(self, user, game_state, guild_config, currency_name) -> tuple[str, bool]:
        if not game_state.active or not game_state.joining:
            return "This game is no longer accepting players.", False

        for number, data in game_state.players.items():
            if data["user_id"] == user.id:
                return (
                    f"You are already in the game as `Player {number}` with shape {data['shape']}. You cannot leave.",
                    False,
                )

        if len(game_state.players) >= MAX_PLAYERS:
            return "The game is already full. Please wait for the next game to start.", False

        stake = game_state.losing_price
        if stake > 0:
            if not await bank.can_spend(user, stake):
                return (
                    f"You need at least {humanize_number(stake)} {currency_name} to enter the game.",
                    False,
                )
            try:
                await bank.withdraw_credits(user, stake)
            except Exception:
                log.exception("Could not take the entry stake from %s.", user.id)
                return "I couldn't take your entry stake. Please try again.", False

        available_numbers = [i for i in range(1, MAX_PLAYERS + 1) if i not in game_state.players]
        player_number = random.choice(available_numbers)
        shape = random.choice(guild_config["shapes"])
        game_state.players[player_number] = {
            "user_id": user.id,
            "shape": shape,
            "paid": stake,
            "settled": False,
        }
        stake_note = (
            f"\nYour stake of {humanize_number(stake)} {currency_name} has been taken and is returned if you pass."
            if stake > 0
            else ""
        )
        return (
            f"You have joined the game as `Player {player_number}`.\nYour shape is {shape}{stake_note}\nThis message will disappear, but your number and shape are recorded!",
            True,
        )


class HoneycombView(discord.ui.LayoutView):
    def __init__(self, cog, guild):
        super().__init__(timeout=120)
        self.cog = cog
        self.guild = guild
        self.message: discord.Message | None = None
        self.join_button: JoinButton | None = None
        self.game_details = discord.ui.TextDisplay("")
        self._update_task: asyncio.Task | None = None

    def _label(self) -> str:
        count = len(self.cog.get_game_state(self.guild).players)
        return f"Enter The Game ({count}/{MAX_PLAYERS})"

    async def setup(
        self,
        guild_config: dict,
        winning_price: int,
        losing_price: int,
        currency_name: str,
        end_time: int,
    ):
        self.join_button = JoinButton(label=self._label(), guild_id=self.guild.id)
        entry = (
            "Free"
            if losing_price == 0
            else f"{humanize_number(losing_price)} {currency_name} (taken when you enter, returned if you pass)"
        )
        lines = [f"Entry: {entry}"]
        if winning_price > 0:
            lines.append(f"Reward for passing: {humanize_number(winning_price)} {currency_name}")
        lines.append(f"Minimum Players: {guild_config['minimum_players']}")
        lines.append(f"Game starts <t:{end_time}:R>")
        self.game_details.content = "\n".join(lines)

        container = discord.ui.Container(accent_color=discord.Color.blurple())
        image_url = guild_config.get("default_start_image")
        if image_url:
            container.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem(image_url)))
        container.add_item(discord.ui.Separator())
        container.add_item(discord.ui.TextDisplay("Honeycombs Challenge!"))
        container.add_item(discord.ui.Separator())
        container.add_item(self.game_details)
        container.add_item(discord.ui.Separator())
        container.add_item(discord.ui.ActionRow(self.join_button))
        container.add_item(discord.ui.Separator())
        self.add_item(container)

    def schedule_update(self):
        if self._update_task is None or self._update_task.done():
            self._update_task = asyncio.create_task(self._flush())

    async def _flush(self):
        await asyncio.sleep(UPDATE_DELAY)
        if self.join_button is None or self.message is None:
            return
        self.join_button.label = self._label()
        try:
            await self.message.edit(view=self)
        except discord.HTTPException as e:
            log.error(f"Failed to edit message: {e}")

    async def on_timeout(self):
        if self._update_task is not None and not self._update_task.done():
            self._update_task.cancel()
        if self.join_button is not None:
            self.join_button.label = self._label()
        for child in self.walk_children():
            if isinstance(child, discord.ui.Button):
                child.disabled = True
        if self.message is None:
            return
        try:
            await self.message.edit(view=self)
        except discord.HTTPException as e:
            log.error(f"Failed to edit message on timeout: {e}")

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item
    ):
        log.error(
            f"Interaction error for custom_id={interaction.data.get('custom_id')}: {error}",
            exc_info=True,
        )
        try:
            if interaction.response.is_done():
                await interaction.followup.send(
                    "An error occurred. Please try again.", ephemeral=True
                )
            else:
                await interaction.response.send_message(
                    "An error occurred. Please try again.", ephemeral=True
                )
        except discord.HTTPException:
            pass
