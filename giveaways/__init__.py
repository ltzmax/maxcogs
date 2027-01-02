from redbot.core.bot import Red

from .giveaways import Giveaways


__red_end_user_data_statement__ = (
    "This cog stores your Discord user ID when you host, enter or win a giveaway. "
    "Finished giveaways are deleted after 30 days, and you can request deletion at any time. "
    "If a server asks for an Amari level, your user ID is sent to Amari to check it."
)


async def setup(bot: Red) -> None:
    await bot.add_cog(Giveaways(bot))
