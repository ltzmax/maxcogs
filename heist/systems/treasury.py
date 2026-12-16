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

from redbot.core import bank

from .travel import DEFAULT_CITY


MIN_POOL = 1_000


async def _migrate(cog, guild) -> None:
    legacy = await cog.config.guild(guild).treasury()
    if not legacy:
        return
    async with cog.config.guild(guild).city_treasury() as pools:
        pools[DEFAULT_CITY] = pools.get(DEFAULT_CITY, 0) + int(legacy)
    await cog.config.guild(guild).treasury.set(0)


async def get(cog, guild, city: str = DEFAULT_CITY) -> int:
    await _migrate(cog, guild)
    return int((await cog.config.guild(guild).city_treasury()).get(city, 0))


async def set_pool(cog, guild, amount: int, city: str = DEFAULT_CITY) -> None:
    await _migrate(cog, guild)
    async with cog.config.guild(guild).city_treasury() as pools:
        pools[city] = max(0, int(amount))


async def add(cog, guild, amount: int, city: str = DEFAULT_CITY) -> int:
    if amount <= 0:
        return await get(cog, guild, city)
    await _migrate(cog, guild)
    async with cog.config.guild(guild).city_treasury() as pools:
        pools[city] = int(pools.get(city, 0)) + int(amount)
        return pools[city]


async def take(cog, guild, amount: int, city: str = DEFAULT_CITY) -> int:
    await _migrate(cog, guild)
    async with cog.config.guild(guild).city_treasury() as pools:
        pool = int(pools.get(city, 0))
        taken = max(0, min(int(amount), pool))
        pools[city] = pool - taken
    return taken


async def describe(cog, guild, city: str = DEFAULT_CITY) -> str:
    currency = await bank.get_currency_name(guild)
    return f"{await get(cog, guild, city):,} {currency}"
