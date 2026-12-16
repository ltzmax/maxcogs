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


def _heist(emoji: str, scale: float = 1.0) -> dict:
    return {
        "emoji": emoji,
        "risk": 0.1,
        "min_reward": int(15000 * scale),
        "max_reward": int(55000 * scale),
        "cooldown": datetime.timedelta(hours=2),
        "min_success": 22,
        "max_success": 52,
        "duration": datetime.timedelta(minutes=10),
        "min_loss": int(8000 * scale),
        "max_loss": int(24000 * scale),
        "police_chance": 0.25,
        "jail_time": datetime.timedelta(hours=4),
        "material_drop_chance": 0.3,
        "xp_reward": 90,
    }


def _shield(emoji: str, reduction: float, cost: int, rarity: str) -> tuple:
    return (emoji, {"type": "shield", "reduction": reduction, "bm_cost": cost, "rarity": rarity})


def _tool(emoji: str, boost: float, cost: int, rarity: str) -> tuple:
    return (
        emoji,
        {"type": "tool", "boost": boost, "for_heist": "any", "bm_cost": cost, "rarity": rarity},
    )


def _drink(emoji: str, cost: int, rarity: str, **effects: float) -> tuple:
    return (emoji, {"type": "consumable", **effects, "bm_cost": cost, "rarity": rarity})


CONTENT: dict[str, dict] = {
    "halloween": {
        "heist": ("haunted_mansion", _heist("🏚️", 1.1)),
        "items": {
            "pumpkin_mask": _drink("🎃", 6500, "rare", success_boost=0.10, police_cut=0.30),
            "grave_dust": _drink("⚰️", 5000, "common", jail_cut=0.5),
        },
    },
    "black_friday": {
        "heist": ("shopping_mall", _heist("🛍️", 1.0)),
        "items": {
            "flash_coupon": _tool("🎟️", 0.15, 6000, "common"),
            "cart_armour": _shield("🛒", 0.25, 21000, "rare"),
        },
    },
    "winter": {
        "heist": ("toy_workshop", _heist("🧸", 1.0)),
        "items": {
            "snow_boots": _drink("🥾", 4500, "common", police_cut=0.25),
            "frost_cloak": _shield("🧣", 0.30, 30000, "rare"),
        },
    },
    "new_year": {
        "heist": ("countdown_vault", _heist("🎇", 1.3)),
        "items": {
            "champagne_shot": _drink("🍾", 5500, "common", success_boost=0.18),
            "confetti_bomb": _drink("🎊", 7500, "rare", police_cut=0.40),
        },
    },
    "valentines": {
        "heist": ("flower_market", _heist("💐", 0.9)),
        "items": {
            "love_letter": _drink("💌", 5000, "common", success_boost=0.13),
            "rose_shield": _shield("🌹", 0.28, 26000, "rare"),
        },
    },
    "lunar_new_year": {
        "heist": ("lantern_parade", _heist("🏮", 1.1)),
        "items": {
            "red_envelope": _drink("🧧", 5500, "common", success_boost=0.15),
            "dragon_mask": _tool("🐉", 0.22, 12000, "rare"),
        },
    },
    "carnival": {
        "heist": ("parade_float", _heist("🎭", 1.0)),
        "items": {
            "feather_mask": _drink("🪶", 6000, "common", police_cut=0.35),
            "carnival_cape": _shield("🦚", 0.30, 32000, "rare"),
        },
    },
    "easter": {
        "heist": ("golden_egg_hunt", _heist("🐣", 0.9)),
        "items": {
            "bunny_ears": _drink("🐰", 4500, "common", success_boost=0.13),
            "basket_stash": _shield("🧺", 0.22, 17000, "common"),
        },
    },
    "midsummer": {
        "heist": ("midnight_sun_vault", _heist("🌻", 1.0)),
        "items": {
            "flower_crown": _shield("🌼", 0.25, 22000, "rare"),
            "sun_charm": _drink("🌞", 5000, "common", success_boost=0.14),
        },
    },
    "summer": {
        "heist": ("resort_safe", _heist("🏖️", 1.0)),
        "items": {
            "sunglasses": _drink("🕶️", 4500, "common", police_cut=0.25),
            "inflatable_raft": _shield("🛟", 0.20, 15000, "common"),
        },
    },
    "oktoberfest": {
        "heist": ("beer_hall", _heist("🍺", 1.0)),
        "items": {
            "stein_shield": _shield("🍻", 0.30, 30000, "rare"),
            "pretzel_snack": _drink("🥨", 4500, "common", success_boost=0.12),
        },
    },
    "diwali": {
        "heist": ("temple_of_lights", _heist("🪔", 1.2)),
        "items": {
            "diya_lamp": _drink("🪔", 6500, "rare", success_boost=0.14, police_cut=0.20),
            "rangoli_ward": _shield("🔶", 0.26, 24000, "rare"),
        },
    },
}


def register(heists: dict, items: dict, heist_time: dict) -> None:
    for theme, content in CONTENT.items():
        key, data = content["heist"]
        heists[key] = {**data, "theme": theme}
        heist_time[key] = "any"
        for name, (emoji, props) in content["items"].items():
            items[name] = (emoji, {**props, "theme": theme})


def heist_keys() -> list[str]:
    return [content["heist"][0] for content in CONTENT.values()]


def heist_for(theme: str) -> str | None:
    content = CONTENT.get(theme)
    return content["heist"][0] if content else None
