from redbot.core.errors import CogLoadError

from .heist import Heist


async def setup(bot):
    if not bot.intents.members:
        raise CogLoadError("This cog require the `members` intent.")
    cog = Heist(bot)
    await bot.add_cog(cog)
