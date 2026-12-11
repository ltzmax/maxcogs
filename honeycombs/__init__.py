from redbot.core.errors import CogLoadError
from redbot.core.bot import Red
from redbot.core.utils import get_end_user_data_statement

from .honeycombs import HoneyCombs


__red_end_user_data_statement__ = get_end_user_data_statement(__file__)


async def setup(bot: Red) -> None:
    if not bot.intents.members:
        raise CogLoadError("This cog require the `members` intent.")
    cog = HoneyCombs(bot)
    await bot.add_cog(cog)
