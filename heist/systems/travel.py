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

import math
from dataclasses import dataclass, field

from .city import Modifiers


DEFAULT_CITY = "harmony_falls"
MIN_POP = 721_074
MAX_POP = 8_584_629

SPECIALTY_SUCCESS = 6
SPECIALTY_REWARD = 1.15
STOLEN_CAR = "street_car"

LEGACY: dict[str, str] = {
    "new_york": "port_meridian",
    "los_angeles": "sunset_vale",
    "chicago": "ironlake",
    "houston": "fuelport",
    "phoenix": "dustwell",
    "philadelphia": "founders_landing",
    "san_antonio": "bastion_springs",
    "san_diego": "anchor_bay",
    "dallas": "goldspur",
    "fort_worth": "stockade",
    "jacksonville": "seagate",
    "austin": "echo_hollow",
    "san_jose": "chipvale",
    "charlotte": "coinbridge",
    "columbus": "oakmere",
    "indianapolis": "redline",
    "san_francisco": "foghaven",
    "seattle": "mistral_sound",
    "denver": "summitgate",
    "nashville": "harmony_falls",
}


@dataclass(frozen=True)
class City:
    key: str
    name: str
    state: str
    pop: int
    lat: float
    lon: float
    blurb: str
    focus: tuple[str, ...] = ()
    market: tuple[str, ...] = ()
    emoji: str = "🏙️"


_RAW = [
    (
        "port_meridian",
        "Port Meridian",
        "Eastmarch",
        8_584_629,
        40.71,
        -74.01,
        "The city that never sleeps and never stops moving money.",
        ("stock_exchange", "bank", "jewelry_store", "museum_relic"),
        ("forged_papers", "insider_tip", "vault_phantom"),
        "🗽",
    ),
    (
        "sunset_vale",
        "Sunset Vale",
        "Goldcoast",
        3_869_089,
        34.05,
        -118.24,
        "Cars, cameras and a lot of money parked in driveways.",
        ("art_gallery", "luxury_yacht", "street_car", "casino_vault"),
        ("ghost_cloak", "burner_phone", "ghost_kit"),
        "🌴",
    ),
    (
        "ironlake",
        "Ironlake",
        "Heartland",
        2_731_585,
        41.88,
        -87.63,
        "Old money, deep vaults and a long memory.",
        ("bank", "corporate", "fight_club", "store_robbery"),
        ("kevlar_vest", "master_key", "scanner_jammer"),
        "🌬️",
    ),
    (
        "fuelport",
        "Fuelport",
        "Redplains",
        2_397_315,
        29.76,
        -95.37,
        "Oil, medicine and rockets.",
        ("space_agency", "hospital_pharmacy", "corporate", "gold_reserve"),
        ("adrenaline_shot", "vault_phantom", "master_key"),
        "🚀",
    ),
    (
        "dustwell",
        "Dustwell",
        "Redmesa",
        1_665_481,
        33.45,
        -112.07,
        "Hot, dry and wide open. Easy to disappear into.",
        ("street_motorcycle", "parking_meter", "gold_reserve", "atm_smash"),
        ("ghost_cloak", "scanner_jammer", "burner_phone"),
        "🌵",
    ),
    (
        "founders_landing",
        "Founders Landing",
        "Eastmarch",
        1_574_281,
        39.95,
        -75.17,
        "History on every corner and a mint down the road.",
        ("museum_relic", "bank", "street_bike", "jewelry_store"),
        ("forged_papers", "insider_tip", "kevlar_vest"),
        "🔔",
    ),
    (
        "bastion_springs",
        "Bastion Springs",
        "Redplains",
        1_548_422,
        29.42,
        -98.49,
        "Military towns and busy food trucks.",
        ("military_depot", "food_truck", "atm_smash", "store_robbery"),
        ("kevlar_vest", "adrenaline_shot", "burner_phone"),
        "🤠",
    ),
    (
        "anchor_bay",
        "Anchor Bay",
        "Goldcoast",
        1_406_106,
        32.72,
        -117.16,
        "Navy ships, marinas and sunny getaways.",
        ("military_depot", "luxury_yacht", "street_motorcycle", "art_gallery"),
        ("ghost_kit", "ghost_cloak", "scanner_jammer"),
        "⚓",
    ),
    (
        "goldspur",
        "Goldspur",
        "Redplains",
        1_329_491,
        32.78,
        -96.80,
        "Big business and bigger jewelry.",
        ("corporate", "jewelry_store", "bank", "stock_exchange"),
        ("insider_tip", "forged_papers", "master_key"),
        "🏢",
    ),
    (
        "stockade",
        "Stockade",
        "Redplains",
        1_028_117,
        32.76,
        -97.33,
        "Stockyards, saloons and quiet back roads.",
        ("store_robbery", "street_car", "fight_club", "atm_smash"),
        ("adrenaline_shot", "burner_phone", "kevlar_vest"),
        "🐂",
    ),
    (
        "seagate",
        "Seagate",
        "Sunstate",
        1_017_689,
        30.33,
        -81.66,
        "Naval bases and a lot of harbour.",
        ("luxury_yacht", "military_depot", "parking_meter", "street_motorcycle"),
        ("ghost_kit", "scanner_jammer", "kevlar_vest"),
        "🌊",
    ),
    (
        "echo_hollow",
        "Echo Hollow",
        "Redplains",
        1_002_632,
        30.27,
        -97.74,
        "Tech money, street food and live music.",
        ("corporate", "art_gallery", "food_truck", "vending_machine"),
        ("burner_phone", "insider_tip", "ghost_cloak"),
        "🎸",
    ),
    (
        "chipvale",
        "Chipvale",
        "Goldcoast",
        989_814,
        37.34,
        -121.89,
        "The valley. Chips, servers and quiet money.",
        ("corporate", "space_agency", "stock_exchange", "elite"),
        ("master_key", "vault_phantom", "insider_tip"),
        "💾",
    ),
    (
        "coinbridge",
        "Coinbridge",
        "Southmarch",
        964_784,
        35.23,
        -80.84,
        "A banking town with lots of ATMs.",
        ("bank", "stock_exchange", "atm_smash", "corporate"),
        ("forged_papers", "kevlar_vest", "master_key"),
        "🏦",
    ),
    (
        "oakmere",
        "Oakmere",
        "Heartland",
        938_396,
        39.96,
        -83.00,
        "Students, shops and sleepy streets.",
        ("atm_smash", "store_robbery", "hospital_pharmacy", "pocket_steal"),
        ("burner_phone", "adrenaline_shot", "scanner_jammer"),
        "🎓",
    ),
    (
        "redline",
        "Redline",
        "Heartland",
        901_116,
        39.77,
        -86.16,
        "Racing country. Fast cars and fast exits.",
        ("street_car", "fight_club", "vending_machine", "store_robbery"),
        ("adrenaline_shot", "ghost_cloak", "burner_phone"),
        "🏁",
    ),
    (
        "foghaven",
        "Foghaven",
        "Goldcoast",
        826_079,
        37.77,
        -122.42,
        "Startups, galleries and steep hills.",
        ("corporate", "art_gallery", "elite", "museum_relic"),
        ("insider_tip", "vault_phantom", "ghost_kit"),
        "🌁",
    ),
    (
        "mistral_sound",
        "Mistral Sound",
        "Pinewest",
        784_777,
        47.61,
        -122.33,
        "Aerospace, coffee and rain that hides everything.",
        ("space_agency", "corporate", "food_truck", "hospital_pharmacy"),
        ("ghost_cloak", "scanner_jammer", "forged_papers"),
        "☔",
    ),
    (
        "summitgate",
        "Summitgate",
        "Highlands",
        740_613,
        39.74,
        -104.99,
        "A mint, a mountain base and thin air.",
        ("gold_reserve", "military_depot", "store_robbery", "bank"),
        ("kevlar_vest", "vault_phantom", "master_key"),
        "🏔️",
    ),
    (
        "harmony_falls",
        "Harmony Falls",
        "Southmarch",
        721_074,
        36.16,
        -86.78,
        "A friendly start. Quiet streets and easy money.",
        ("street_bike", "vending_machine", "pocket_steal", "fight_club"),
        ("burner_phone", "adrenaline_shot", "kevlar_vest"),
        "🎵",
    ),
]

CITIES: dict[str, City] = {
    r[0]: City(r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9]) for r in _RAW
}


@dataclass(frozen=True)
class Quote:
    mode: str
    cost: int
    minutes: int
    free: bool = False


@dataclass
class Mode:
    key: str
    label: str
    emoji: str
    notes: str = field(default="")


MODES: dict[str, Mode] = {
    "flight": Mode("flight", "Flight", "✈️"),
    "train": Mode("train", "Train", "🚆"),
    "car": Mode("car", "Drive", "🚗", "Needs a stolen Street Car."),
}


def fix(key: str | None) -> str:
    key = (key or "").lower().replace(" ", "_")
    return LEGACY.get(key, key)


def find(text: str) -> str | None:
    key = fix(text)
    if key in CITIES:
        return key
    wanted = text.lower().replace("_", " ").strip()
    for entry in CITIES.values():
        if entry.name.lower() == wanted:
            return entry.key
    return None


def get(key: str | None) -> City:
    return CITIES.get(fix(key), CITIES[DEFAULT_CITY])


def label(key: str) -> str:
    city = get(key)
    return f"{city.name}, {city.state}"


def share(key: str) -> float:
    pop = get(key).pop
    return math.sqrt(max(0.0, (pop - MIN_POP) / (MAX_POP - MIN_POP)))


def police_mult(key: str) -> float:
    return 1 + 0.45 * share(key)


def reward_mult(key: str) -> float:
    return 1 + 0.40 * share(key)


def price_mult(key: str) -> float:
    return 1 + 0.15 * share(key)


def distance_km(a: str, b: str) -> float:
    x, y = get(a), get(b)
    p1, p2 = math.radians(x.lat), math.radians(y.lat)
    dp = p2 - p1
    dl = math.radians(y.lon - x.lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def quote(origin: str, dest: str, discount: float = 0.0) -> dict[str, Quote]:
    km = distance_km(origin, dest)
    flight_cost = max(400, int((250 + km * 2.2) // 10 * 10))
    flight_cost = int(flight_cost * (1 - discount) // 10 * 10)
    return {
        "flight": Quote("flight", flight_cost, int(max(20, min(90, 20 + km / 45)))),
        "train": Quote(
            "train", int(flight_cost * 0.45 // 10 * 10), int(max(45, min(300, 45 + km / 12)))
        ),
        "car": Quote("car", 0, int(max(55, min(420, 40 + km / 7.5))), True),
    }


def bust_chance(risk: int) -> float:
    return min(0.7, 0.12 + 0.08 * risk)


def city_modifiers(key: str, heist_type: str) -> Modifiers:
    city = get(key)
    mods = Modifiers(
        police_mult=police_mult(key),
        reward_mult=reward_mult(key),
        tags=(f"📍 {city.name}",),
    )
    if heist_type in city.focus:
        mods = mods.combine(
            Modifiers(
                success_add=SPECIALTY_SUCCESS,
                reward_mult=SPECIALTY_REWARD,
                tags=(f"{city.emoji} {city.name} specialty",),
            )
        )
    return mods


async def location(cog, member) -> str:
    key = fix(await cog.config.user(member).city())
    return key if key in CITIES else DEFAULT_CITY


async def migrate_names(cog) -> None:
    for uid, data in (await cog.config.all_users()).items():
        user_config = cog.config.user_from_id(uid)
        city_key = data.get("city")
        if city_key and fix(city_key) != city_key:
            await user_config.city.set(fix(city_key))
        visited = data.get("visited") or []
        if any(fix(k) != k for k in visited):
            await user_config.visited.set(sorted({fix(k) for k in visited}))
        trip = data.get("travel")
        if trip:
            changed = {
                k: fix(trip[k]) for k in ("origin", "dest") if fix(trip.get(k)) != trip.get(k)
            }
            if changed:
                await user_config.travel.set({**trip, **changed})
        active = data.get("active_heist")
        if active and active.get("city") and fix(active["city"]) != active["city"]:
            await user_config.active_heist.set({**active, "city": fix(active["city"])})
    for gid, data in (await cog.config.all_guilds()).items():
        pools = data.get("city_treasury") or {}
        if any(fix(k) != k for k in pools):
            merged: dict[str, int] = {}
            for k, v in pools.items():
                merged[fix(k)] = merged.get(fix(k), 0) + int(v)
            await cog.config.guild_from_id(gid).city_treasury.set(merged)
    cities = await cog.config.bm_cities()
    if any(fix(k) != k for k in cities):
        await cog.config.bm_cities.set({})
