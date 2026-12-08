from redbot.core.bot import Red

from .pets import Pets


__red_end_user_data_statement__ = (
    "This cog stores your Discord user ID per server together with your pet's data "
    "(name, species, stats and a short list of past pets). "
    "You can request deletion of this data at any time."
)


async def setup(bot: Red) -> None:
    await bot.add_cog(Pets(bot))
