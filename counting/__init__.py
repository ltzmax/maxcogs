from redbot.core.errors import CogLoadError
from redbot.core.bot import Red

from .counting import Counting


__red_end_user_data_statement__ = (
    "This cog stores your Discord user ID, the number of times you have counted and "
    "the time you last counted. You can delete this data with the resetme command or "
    "a data deletion request."
)


async def setup(bot: Red) -> None:
    if not bot.intents.message_content:
        raise CogLoadError("This cog require the `message_content` intent.")
    await bot.add_cog(Counting(bot))
