from redbot.core.errors import CogLoadError

from .messageguard import MessageGuard


async def setup(bot):
    if not bot.intents.message_content:
        raise CogLoadError("This cog require the `message_content` intent.")
    await bot.add_cog(MessageGuard(bot))
