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

from dataclasses import dataclass

from ..core.utils import ITEMS, tool_applies
from . import treasury
from .city import CityState, Modifiers, phase_modifiers
from .leveling import level_success_bonus
from .travel import city_modifiers, location


@dataclass(frozen=True)
class Approach:
    label: str
    emoji: str
    blurb: str
    mods: Modifiers


@dataclass(frozen=True)
class Getaway:
    label: str
    emoji: str
    blurb: str
    mods: Modifiers
    duration_scale: float = 1.0
    paid: bool = False


APPROACHES: dict[str, Approach] = {
    "stealth": Approach(
        "Stealth",
        "🤫",
        "Quiet and careful. Safer, smaller haul.",
        Modifiers(success_add=5, reward_mult=0.9, police_mult=0.75, tags=("🤫 Stealth",)),
    ),
    "balanced": Approach("Balanced", "⚖️", "No tricks. Standard odds.", Modifiers()),
    "aggressive": Approach(
        "Aggressive",
        "💥",
        "Loud and greedy. Bigger haul, bigger risk.",
        Modifiers(
            success_add=-7,
            reward_mult=1.3,
            police_mult=1.35,
            loss_mult=1.2,
            tags=("💥 Aggressive",),
        ),
    ),
}

GETAWAYS: dict[str, Getaway] = {
    "foot": Getaway(
        "On foot",
        "🏃",
        "Done 20% faster, but easier to catch.",
        Modifiers(police_mult=1.15, tags=("🏃 On foot",)),
        duration_scale=0.8,
    ),
    "car": Getaway("Getaway car", "🚗", "The standard exit.", Modifiers()),
    "driver": Getaway(
        "Hired driver",
        "🚘",
        "Costs a fee. Police rarely catch you.",
        Modifiers(police_mult=0.7, tags=("🚘 Hired driver",)),
        paid=True,
    ),
}


def driver_cost(data: dict, heist_type: str) -> int:
    entry = ITEMS.get(heist_type)
    if entry and entry[1].get("type") == "loot":
        average = (entry[1]["min_sell"] + entry[1]["max_sell"]) / 2
    elif data.get("treasury"):
        average = 20000
    else:
        average = (data["min_reward"] + data["max_reward"]) / 2
    return max(150, int(average * 0.05))


def plan_modifiers(approach: str, getaway: str) -> tuple[Modifiers, float]:
    chosen_approach = APPROACHES.get(approach, APPROACHES["balanced"])
    chosen_getaway = GETAWAYS.get(getaway, GETAWAYS["car"])
    return chosen_approach.mods.combine(chosen_getaway.mods), chosen_getaway.duration_scale


def clamp_chance(value: float) -> float:
    return max(0.02, min(value, 0.97))


async def compute_odds(
    cog,
    member,
    heist_type: str,
    data: dict,
    state: CityState,
    approach: str,
    getaway: str,
) -> dict:
    user_config = cog.config.user(member)
    inventory = await user_config.inventory()
    equipped = await user_config.equipped()
    level = await user_config.level()
    heat = await cog._get_effective_heat(member)

    plan_mods, duration_scale = plan_modifiers(approach, getaway)
    home = await location(cog, member)
    mods = (
        phase_modifiers(heist_type, state)
        .combine(plan_mods)
        .combine(city_modifiers(home, heist_type))
    )

    tool_boost = 0.0
    tool_name = equipped.get("tool")
    if tool_name and inventory.get(tool_name, 0) > 0:
        tool_data = ITEMS.get(tool_name, (None, {}))[1]
        if tool_applies(tool_data, heist_type):
            tool_boost = tool_data.get("boost", 0.0)
        else:
            tool_name = None
    else:
        tool_name = None

    consumable_name = equipped.get("consumable")
    consumable_boost = 0.0
    police_cut = 0.0
    if consumable_name and inventory.get(consumable_name, 0) > 0:
        cdata = ITEMS.get(consumable_name, (None, {}))[1]
        consumable_boost = cdata.get("success_boost", 0.0)
        police_cut = cdata.get("police_cut", 0.0)
    else:
        consumable_name = None

    bonus = level_success_bonus(level)
    flat = int(tool_boost * 100) + int(consumable_boost * 100) + mods.success_add
    low = clamp_chance((data["min_success"] + flat) / 100 + bonus)
    high = clamp_chance((data["max_success"] + flat) / 100 + bonus)
    police = (data["police_chance"] + heat * 0.02) * mods.police_mult * (1 - police_cut)
    police = max(0.0, min(police, 0.9))

    entry = ITEMS.get(heist_type)
    if entry and entry[1].get("type") == "loot":
        reward_low, reward_high = entry[1]["min_sell"], entry[1]["max_sell"]
        is_loot = True
    elif data.get("treasury"):
        pool = await treasury.get(cog, member.guild, home)
        reward_low = int(pool * data["min_reward"] / 100 * mods.reward_mult)
        reward_high = int(pool * data["max_reward"] / 100 * mods.reward_mult)
        is_loot = False
    else:
        reward_low = int(data["min_reward"] * mods.reward_mult)
        reward_high = int(data["max_reward"] * mods.reward_mult)
        is_loot = False

    return {
        "mods": mods,
        "duration_scale": duration_scale,
        "success_low": low,
        "success_high": high,
        "police": police,
        "reward_low": reward_low,
        "reward_high": reward_high,
        "is_loot": is_loot,
        "tool": tool_name,
        "consumable": consumable_name,
        "heat": heat,
    }
