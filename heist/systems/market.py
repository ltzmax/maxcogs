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

import datetime
import random

from red_commons.logging import getLogger
from redbot.core import bank

from ..core.utils import ITEMS
from .city import CityState, get_state
from .travel import DEFAULT_CITY, get, location, price_mult


log = getLogger("red.cogs.heist.market")

SLOTS = 5
SCAM_CHANCE = 0.08
STING_CHANCE = 0.06
STING_JAIL = datetime.timedelta(minutes=30)
RARITY = {
    "common": {"weight": 60, "qty": (2, 4), "emoji": "⚪"},
    "rare": {"weight": 30, "qty": (1, 2), "emoji": "🔵"},
    "legendary": {"weight": 10, "qty": (1, 1), "emoji": "🟠"},
}


def pool() -> list[str]:
    return [name for name, (_, data) in ITEMS.items() if "bm_cost" in data and "theme" not in data]


def sync_themed(stock: dict, theme_keys, city: str) -> None:
    for name, (_, data) in ITEMS.items():
        if data.get("theme") in theme_keys and name not in stock:
            stock[name] = {
                "qty": random.randint(3, 5),
                "price": max(50, int(data["bm_cost"] * price_mult(city) // 50 * 50)),
            }


def visible(stock: dict, theme_keys) -> dict:
    return {
        name: entry
        for name, entry in stock.items()
        if not ITEMS.get(name, (None, {}))[1].get("theme") or ITEMS[name][1]["theme"] in theme_keys
    }


def generate_stock(night_id: str, city: str = DEFAULT_CITY) -> dict[str, dict]:
    rng = random.Random(f"heist-bm-{night_id}-{city}")
    home = get(city)
    candidates = pool()
    weights = [
        RARITY[ITEMS[n][1]["rarity"]]["weight"] * (3 if n in home.market else 1)
        for n in candidates
    ]
    chosen: list[str] = []
    while candidates and len(chosen) < SLOTS:
        pick = rng.choices(range(len(candidates)), weights=weights)[0]
        chosen.append(candidates.pop(pick))
        weights.pop(pick)
    stock = {}
    for name in chosen:
        data = ITEMS[name][1]
        low, high = RARITY[data["rarity"]]["qty"]
        factor = price_mult(city) * (0.92 if name in home.market else 1.0)
        price = int(data["bm_cost"] * factor * rng.uniform(0.9, 1.15) // 50 * 50)
        stock[name] = {"qty": rng.randint(low, high), "price": max(50, price)}
    return stock


async def get_stock(cog, state: CityState, city: str = DEFAULT_CITY) -> dict[str, dict]:
    night_id = (await get_state(cog)).night_id
    async with cog._bm_lock, cog.config.bm_cities() as cities:
        entry = cities.get(city)
        if not entry or entry.get("night") != night_id:
            entry = {"night": night_id, "stock": generate_stock(night_id, city)}
            cities[city] = entry
        sync_themed(entry["stock"], state.theme_keys, city)
        return visible(entry["stock"], state.theme_keys)


async def restock(cog, state: CityState, city: str = DEFAULT_CITY) -> dict[str, dict]:
    night_id = (await get_state(cog)).night_id
    async with cog._bm_lock, cog.config.bm_cities() as cities:
        stock = generate_stock(f"{night_id}-{random.random()}", city)
        sync_themed(stock, state.theme_keys, city)
        cities[city] = {"night": night_id, "stock": stock}
        return visible(stock, state.theme_keys)


async def buy(cog, member, state: CityState, name: str) -> tuple[str, str]:
    if not state.market_open:
        return "closed", "The dealer is gone. Come back after dark."
    currency = await bank.get_currency_name(member.guild)
    night_id = (await get_state(cog)).night_id
    city = await location(cog, member)
    async with cog._bm_lock, cog.config.bm_cities() as cities:
        entry = cities.get(city)
        if not entry or entry.get("night") != night_id:
            entry = {"night": night_id, "stock": generate_stock(night_id, city)}
            cities[city] = entry
        stock = entry["stock"]
        sync_themed(stock, state.theme_keys, city)
        item = visible(stock, state.theme_keys).get(name)
        if not item or item["qty"] <= 0:
            return "soldout", "Sold out. Somebody got there first."
        price = int(item["price"] * state.market_discount)
        balance = await bank.get_balance(member)
        if balance < price:
            return "broke", f"You need **{price:,} {currency}** and only have **{balance:,}**."
        await bank.withdraw_credits(member, price)
        item["qty"] -= 1

    emoji = ITEMS[name][0]
    label = name.replace("_", " ").title()
    roll = random.random()
    if roll < SCAM_CHANCE:
        return "scam", f"The dealer took **{price:,} {currency}** and vanished. No {label}."
    if roll < SCAM_CHANCE + STING_CHANCE:
        end = datetime.datetime.now(datetime.timezone.utc) + STING_JAIL
        bail = max(500, int(price * 0.08))
        await cog.config.user(member).jail.set({"end_time": end.timestamp(), "bail_amount": bail})
        return (
            "sting",
            f"It was a sting. The cops took your **{price:,} {currency}** and the {label}, "
            f"and you are in jail until <t:{int(end.timestamp())}:R>.",
        )
    inventory = await cog.config.user(member).inventory()
    inventory[name] = inventory.get(name, 0) + 1
    await cog.config.user(member).inventory.set(inventory)
    return "ok", f"{emoji} **{label}** is yours for **{price:,} {currency}**."
