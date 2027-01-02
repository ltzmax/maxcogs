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

from . import themed


def fmt(s: str) -> str:
    """Quick helper for underscore, space + title case"""
    return s.replace("_", " ").title()


def tool_applies(data: dict, heist_type: str) -> bool:
    return data.get("for_heist") in (heist_type, "any")


def item_summary(name: str) -> str:
    _emoji, data = ITEMS.get(name, ("❓", {}))
    kind = data.get("type")
    if kind == "shield":
        return f"Cuts losses by {data['reduction'] * 100:.0f}%"
    if kind == "tool":
        target = "any heist" if data.get("for_heist") == "any" else fmt(data.get("for_heist", ""))
        return f"+{data['boost'] * 100:.0f}% success on {target}"
    if kind == "consumable":
        parts = []
        if "success_boost" in data:
            parts.append(f"+{data['success_boost'] * 100:.0f}% success")
        if "police_cut" in data:
            parts.append(f"-{data['police_cut'] * 100:.0f}% police chance")
        if "jail_cut" in data:
            parts.append(f"-{data['jail_cut'] * 100:.0f}% jail time and bail")
        return ", ".join(parts)
    if kind in ("loot", "material"):
        return f"Sells for {data['min_sell']:,}-{data['max_sell']:,}"
    return ""


def spend(inventory: dict, equipped: dict, slot: str, name: str) -> None:
    inventory[name] = max(0, inventory.get(name, 0) - 1)
    if inventory[name] == 0:
        inventory.pop(name, None)
        equipped[slot] = None


def confiscate_on_arrest(inventory: dict, equipped: dict) -> list[str]:
    seized: list[str] = []
    shield = equipped.get("shield")
    if shield and inventory.get(shield, 0) > 0 and "bm_cost" not in ITEMS[shield][1]:
        spend(inventory, equipped, "shield", shield)
        seized.append(fmt(shield))
    for name in [k for k in inventory if "bm_cost" in ITEMS.get(k, (None, {}))[1]]:
        qty = inventory.pop(name)
        seized.append(f"{qty}× {fmt(name)}" if qty > 1 else fmt(name))
        for slot, worn in equipped.items():
            if worn == name:
                equipped[slot] = None
    return seized


ITEMS: dict[str, tuple] = {
    "wooden_shield": (
        "🛡️",
        {"type": "shield", "cost": 3000, "reduction": 0.03, "duration_hours": 24},
    ),
    "iron_shield": (
        "🛡️",
        {"type": "shield", "cost": 7000, "reduction": 0.05, "duration_hours": 36},
    ),
    "steel_shield": (
        "🛡️",
        {"type": "shield", "cost": 12000, "reduction": 0.07, "duration_hours": 48},
    ),
    "titanium_shield": (
        "🛡️",
        {"type": "shield", "cost": 20000, "reduction": 0.09, "duration_hours": 60},
    ),
    "diamond_shield": (
        "🛡️",
        {"type": "shield", "cost": 35000, "reduction": 0.12, "duration_hours": 72},
    ),
    "full": (
        "🛡️",
        {"type": "shield", "cost": 100000, "reduction": 1.0, "duration_hours": 96},
    ),
    "bike_tool": (
        "🔧",
        {"type": "tool", "cost": 500, "boost": 0.1, "for_heist": "street_bike"},
    ),
    "car_tool": (
        "🔓",
        {"type": "tool", "cost": 1000, "boost": 0.15, "for_heist": "street_car"},
    ),
    "motorcycle_tool": (
        "🛠️",
        {"type": "tool", "cost": 800, "boost": 0.12, "for_heist": "street_motorcycle"},
    ),
    "pickpocket_gloves": (
        "🧤",
        {"type": "tool", "cost": 200, "boost": 0.05, "for_heist": "pocket_steal"},
    ),
    "crowbar": (
        "🪓",
        {"type": "tool", "cost": 300, "boost": 0.07, "for_heist": "atm_smash"},
    ),
    "glass_cutter": (
        "🔪",
        {"type": "tool", "cost": 600, "boost": 0.10, "for_heist": "jewelry_store"},
    ),
    "brass_knuckles": (
        "🥊",
        {"type": "tool", "cost": 800, "boost": 0.12, "for_heist": "fight_club"},
    ),
    "laser_jammer": (
        "📡",
        {"type": "tool", "cost": 1500, "boost": 0.15, "for_heist": "art_gallery"},
    ),
    "hacking_device": (
        "💾",
        {"type": "tool", "cost": 2500, "boost": 0.15, "for_heist": "casino_vault"},
    ),
    "store_key": (
        "🔑",
        {"type": "tool", "cost": 400, "boost": 0.08, "for_heist": "store_robbery"},
    ),
    "lockpick_kit": (
        "🗝️",
        {"type": "tool", "cost": 1800, "boost": 0.14, "for_heist": "museum_relic"},
    ),
    "grappling_hook": (
        "🪝",
        {"type": "tool", "cost": 2000, "boost": 0.15, "for_heist": "luxury_yacht"},
    ),
    "street_bike": ("🚲", {"type": "loot", "min_sell": 1500, "max_sell": 3500}),
    "street_car": ("🚗", {"type": "loot", "min_sell": 20000, "max_sell": 30000}),
    "street_motorcycle": ("🏍️", {"type": "loot", "min_sell": 8000, "max_sell": 12000}),
    "pocket_loot": ("💰", {"type": "loot", "min_sell": 100, "max_sell": 500}),
    "jewelry": ("💍", {"type": "loot", "min_sell": 5000, "max_sell": 15000}),
    "painting": ("🖼️", {"type": "loot", "min_sell": 20000, "max_sell": 80000}),
    "relic": ("🏺", {"type": "loot", "min_sell": 30000, "max_sell": 120000}),
    "yacht_loot": ("🛥️", {"type": "loot", "min_sell": 40000, "max_sell": 150000}),
    "scrap_metal": ("🧱", {"type": "material", "min_sell": 100, "max_sell": 300}),
    "tech_parts": ("🔩", {"type": "material", "min_sell": 200, "max_sell": 500}),
    "rare_alloy": ("🪙", {"type": "material", "min_sell": 500, "max_sell": 1000}),
    "reinforced_wooden_shield": (
        "🛡️",
        {"type": "shield", "reduction": 0.05, "duration_hours": 24},
    ),
    "enhanced_pickpocket_gloves": (
        "🧤",
        {"type": "tool", "boost": 0.08, "for_heist": "pocket_steal"},
    ),
    "reinforced_iron_shield": (
        "🛡️",
        {"type": "shield", "reduction": 0.07, "duration_hours": 36},
    ),
    "reinforced_steel_shield": (
        "🛡️",
        {"type": "shield", "reduction": 0.09, "duration_hours": 48},
    ),
    "reinforced_titanium_shield": (
        "🛡️",
        {"type": "shield", "reduction": 0.11, "duration_hours": 60},
    ),
    "reinforced_diamond_shield": (
        "🛡️",
        {"type": "shield", "reduction": 0.15, "duration_hours": 72},
    ),
    "enhanced_crowbar": (
        "🪓",
        {"type": "tool", "boost": 0.10, "for_heist": "atm_smash"},
    ),
    "enhanced_glass_cutter": (
        "🔪",
        {"type": "tool", "boost": 0.13, "for_heist": "jewelry_store"},
    ),
    "enhanced_brass_knuckles": (
        "🥊",
        {"type": "tool", "boost": 0.15, "for_heist": "fight_club"},
    ),
    "enhanced_laser_jammer": (
        "📡",
        {"type": "tool", "boost": 0.18, "for_heist": "art_gallery"},
    ),
    "enhanced_hacking_device": (
        "💾",
        {"type": "tool", "boost": 0.18, "for_heist": "casino_vault"},
    ),
    "enhanced_store_key": (
        "🔑",
        {"type": "tool", "boost": 0.11, "for_heist": "store_robbery"},
    ),
    "enhanced_lockpick_kit": (
        "🗝️",
        {"type": "tool", "boost": 0.17, "for_heist": "museum_relic"},
    ),
    "enhanced_grappling_hook": (
        "🪝",
        {"type": "tool", "boost": 0.18, "for_heist": "luxury_yacht"},
    ),
    "enhanced_bike_tool": (
        "🔧",
        {"type": "tool", "boost": 0.13, "for_heist": "street_bike"},
    ),
    "enhanced_car_tool": (
        "🔓",
        {"type": "tool", "boost": 0.18, "for_heist": "street_car"},
    ),
    "enhanced_motorcycle_tool": (
        "🛠️",
        {"type": "tool", "boost": 0.15, "for_heist": "street_motorcycle"},
    ),
    "coin_hook": (
        "🪝",
        {"type": "tool", "cost": 150, "boost": 0.08, "for_heist": "vending_machine"},
    ),
    "parking_slim_jim": (
        "🔩",
        {"type": "tool", "cost": 250, "boost": 0.10, "for_heist": "parking_meter"},
    ),
    "distraction_device": (
        "📦",
        {"type": "tool", "cost": 700, "boost": 0.12, "for_heist": "food_truck"},
    ),
    "pharmacy_mask": (
        "😷",
        {"type": "tool", "cost": 2000, "boost": 0.14, "for_heist": "hospital_pharmacy"},
    ),
    "trading_terminal": (
        "💻",
        {"type": "tool", "cost": 4000, "boost": 0.15, "for_heist": "stock_exchange"},
    ),
    "gold_drill": (
        "⛏️",
        {"type": "tool", "cost": 8000, "boost": 0.16, "for_heist": "gold_reserve"},
    ),
    "military_keycard": (
        "🪪",
        {"type": "tool", "cost": 15000, "boost": 0.18, "for_heist": "military_depot"},
    ),
    "space_suit": (
        "👨‍🚀",
        {"type": "tool", "cost": 25000, "boost": 0.20, "for_heist": "space_agency"},
    ),
    "corporate_badge": (
        "🏷️",
        {"type": "tool", "cost": 3500, "boost": 0.14, "for_heist": "corporate"},
    ),
    "bank_drill": (
        "🔨",
        {"type": "tool", "cost": 12000, "boost": 0.16, "for_heist": "bank"},
    ),
    "elite_kit": (
        "🧰",
        {"type": "tool", "cost": 40000, "boost": 0.18, "for_heist": "elite"},
    ),
    "enhanced_coin_hook": (
        "🪝",
        {"type": "tool", "boost": 0.12, "for_heist": "vending_machine"},
    ),
    "enhanced_parking_slim_jim": (
        "🔩",
        {"type": "tool", "boost": 0.14, "for_heist": "parking_meter"},
    ),
    "enhanced_distraction_device": (
        "📦",
        {"type": "tool", "boost": 0.16, "for_heist": "food_truck"},
    ),
    "enhanced_pharmacy_mask": (
        "😷",
        {"type": "tool", "boost": 0.18, "for_heist": "hospital_pharmacy"},
    ),
    "enhanced_trading_terminal": (
        "💻",
        {"type": "tool", "boost": 0.20, "for_heist": "stock_exchange"},
    ),
    "enhanced_gold_drill": (
        "⛏️",
        {"type": "tool", "boost": 0.22, "for_heist": "gold_reserve"},
    ),
    "enhanced_military_keycard": (
        "🪪",
        {"type": "tool", "boost": 0.24, "for_heist": "military_depot"},
    ),
    "enhanced_space_suit": (
        "👨‍🚀",
        {"type": "tool", "boost": 0.26, "for_heist": "space_agency"},
    ),
    "enhanced_corporate_badge": (
        "🏷️",
        {"type": "tool", "boost": 0.18, "for_heist": "corporate"},
    ),
    "enhanced_bank_drill": (
        "🔨",
        {"type": "tool", "boost": 0.22, "for_heist": "bank"},
    ),
    "enhanced_elite_kit": (
        "🧰",
        {"type": "tool", "boost": 0.25, "for_heist": "elite"},
    ),
    "classified_docs": (
        "📄",
        {"type": "material", "min_sell": 1000, "max_sell": 3000},
    ),
    "military_grade_alloy": (
        "🪨",
        {"type": "material", "min_sell": 2000, "max_sell": 5000},
    ),
    "gold_bar": (
        "🏅",
        {"type": "loot", "min_sell": 50000, "max_sell": 200000},
    ),
    "satellite_component": (
        "🛰️",
        {"type": "loot", "min_sell": 100000, "max_sell": 400000},
    ),
    "medical_supplies": (
        "💊",
        {"type": "loot", "min_sell": 3000, "max_sell": 12000},
    ),
    "stock_data": (
        "📊",
        {"type": "loot", "min_sell": 10000, "max_sell": 50000},
    ),
    "burner_phone": (
        "📱",
        {"type": "consumable", "success_boost": 0.10, "bm_cost": 2500, "rarity": "common"},
    ),
    "adrenaline_shot": (
        "💉",
        {"type": "consumable", "success_boost": 0.15, "bm_cost": 4500, "rarity": "common"},
    ),
    "scanner_jammer": (
        "📡",
        {"type": "consumable", "police_cut": 0.5, "bm_cost": 7000, "rarity": "rare"},
    ),
    "forged_papers": (
        "📜",
        {"type": "consumable", "jail_cut": 0.5, "bm_cost": 5500, "rarity": "rare"},
    ),
    "kevlar_vest": (
        "🦺",
        {"type": "shield", "reduction": 0.20, "bm_cost": 16000, "rarity": "common"},
    ),
    "ghost_cloak": (
        "🥷",
        {"type": "shield", "reduction": 0.35, "bm_cost": 38000, "rarity": "rare"},
    ),
    "master_key": (
        "🗝️",
        {"type": "tool", "boost": 0.18, "for_heist": "any", "bm_cost": 7500, "rarity": "common"},
    ),
    "insider_tip": (
        "🕵️",
        {"type": "tool", "boost": 0.25, "for_heist": "any", "bm_cost": 14000, "rarity": "rare"},
    ),
    "ghost_kit": (
        "🧿",
        {
            "type": "tool",
            "boost": 0.32,
            "for_heist": "any",
            "bm_cost": 30000,
            "rarity": "legendary",
        },
    ),
    "vault_phantom": (
        "👻",
        {"type": "shield", "reduction": 0.60, "bm_cost": 85000, "rarity": "legendary"},
    ),
}

RECIPES: dict[str, dict] = {
    "reinforced_wooden_shield": {
        "materials": {"scrap_metal": 5},
        "result": "reinforced_wooden_shield",
        "quantity": 1,
    },
    "enhanced_pickpocket_gloves": {
        "materials": {"tech_parts": 3},
        "result": "enhanced_pickpocket_gloves",
        "quantity": 1,
    },
    "reinforced_iron_shield": {
        "materials": {"scrap_metal": 7, "rare_alloy": 2},
        "result": "reinforced_iron_shield",
        "quantity": 1,
    },
    "reinforced_steel_shield": {
        "materials": {"scrap_metal": 10, "rare_alloy": 3},
        "result": "reinforced_steel_shield",
        "quantity": 1,
    },
    "reinforced_titanium_shield": {
        "materials": {"scrap_metal": 12, "rare_alloy": 4},
        "result": "reinforced_titanium_shield",
        "quantity": 1,
    },
    "reinforced_diamond_shield": {
        "materials": {"scrap_metal": 15, "rare_alloy": 5},
        "result": "reinforced_diamond_shield",
        "quantity": 1,
    },
    "enhanced_crowbar": {
        "materials": {"scrap_metal": 4, "tech_parts": 2},
        "result": "enhanced_crowbar",
        "quantity": 1,
    },
    "enhanced_glass_cutter": {
        "materials": {"tech_parts": 4, "rare_alloy": 1},
        "result": "enhanced_glass_cutter",
        "quantity": 1,
    },
    "enhanced_brass_knuckles": {
        "materials": {"scrap_metal": 5, "tech_parts": 2},
        "result": "enhanced_brass_knuckles",
        "quantity": 1,
    },
    "enhanced_laser_jammer": {
        "materials": {"tech_parts": 5, "rare_alloy": 2},
        "result": "enhanced_laser_jammer",
        "quantity": 1,
    },
    "enhanced_hacking_device": {
        "materials": {"tech_parts": 6, "rare_alloy": 3},
        "result": "enhanced_hacking_device",
        "quantity": 1,
    },
    "enhanced_store_key": {
        "materials": {"scrap_metal": 3, "tech_parts": 2},
        "result": "enhanced_store_key",
        "quantity": 1,
    },
    "enhanced_lockpick_kit": {
        "materials": {"tech_parts": 5, "rare_alloy": 2},
        "result": "enhanced_lockpick_kit",
        "quantity": 1,
    },
    "enhanced_grappling_hook": {
        "materials": {"scrap_metal": 6, "rare_alloy": 3},
        "result": "enhanced_grappling_hook",
        "quantity": 1,
    },
    "enhanced_bike_tool": {
        "materials": {"scrap_metal": 3, "tech_parts": 1},
        "result": "enhanced_bike_tool",
        "quantity": 1,
    },
    "enhanced_car_tool": {
        "materials": {"scrap_metal": 5, "tech_parts": 3},
        "result": "enhanced_car_tool",
        "quantity": 1,
    },
    "enhanced_motorcycle_tool": {
        "materials": {"scrap_metal": 4, "tech_parts": 2},
        "result": "enhanced_motorcycle_tool",
        "quantity": 1,
    },
    "enhanced_coin_hook": {
        "materials": {"scrap_metal": 2, "tech_parts": 1},
        "result": "enhanced_coin_hook",
        "quantity": 1,
    },
    "enhanced_parking_slim_jim": {
        "materials": {"scrap_metal": 3, "tech_parts": 1},
        "result": "enhanced_parking_slim_jim",
        "quantity": 1,
    },
    "enhanced_distraction_device": {
        "materials": {"tech_parts": 3, "scrap_metal": 2},
        "result": "enhanced_distraction_device",
        "quantity": 1,
    },
    "enhanced_pharmacy_mask": {
        "materials": {"tech_parts": 4, "rare_alloy": 1},
        "result": "enhanced_pharmacy_mask",
        "quantity": 1,
    },
    "enhanced_trading_terminal": {
        "materials": {"tech_parts": 5, "rare_alloy": 2},
        "result": "enhanced_trading_terminal",
        "quantity": 1,
    },
    "enhanced_gold_drill": {
        "materials": {"rare_alloy": 4, "military_grade_alloy": 1},
        "result": "enhanced_gold_drill",
        "quantity": 1,
    },
    "enhanced_military_keycard": {
        "materials": {"classified_docs": 2, "military_grade_alloy": 2},
        "result": "enhanced_military_keycard",
        "quantity": 1,
    },
    "enhanced_space_suit": {
        "materials": {"classified_docs": 3, "military_grade_alloy": 3},
        "result": "enhanced_space_suit",
        "quantity": 1,
    },
    "enhanced_corporate_badge": {
        "materials": {"tech_parts": 4, "rare_alloy": 2},
        "result": "enhanced_corporate_badge",
        "quantity": 1,
    },
    "enhanced_bank_drill": {
        "materials": {"rare_alloy": 3, "military_grade_alloy": 2},
        "result": "enhanced_bank_drill",
        "quantity": 1,
    },
    "enhanced_elite_kit": {
        "materials": {"rare_alloy": 5, "military_grade_alloy": 3, "classified_docs": 2},
        "result": "enhanced_elite_kit",
        "quantity": 1,
    },
}

HEISTS: dict[str, dict] = {
    "pocket_steal": {
        "emoji": "🕶️",
        "risk": 0.01,
        "min_reward": 0,
        "max_reward": 300,
        "cooldown": datetime.timedelta(minutes=30),
        "min_success": 70,
        "max_success": 80,
        "duration": datetime.timedelta(minutes=2),
        "min_loss": 100,
        "max_loss": 300,
        "police_chance": 0.05,
        "jail_time": datetime.timedelta(hours=1),
        "material_drop_chance": 0.2,
        "xp_reward": 15,
    },
    "atm_smash": {
        "emoji": "🏧",
        "risk": 0.04,
        "min_reward": 500,
        "max_reward": 3000,
        "cooldown": datetime.timedelta(minutes=45),
        "min_success": 40,
        "max_success": 65,
        "duration": datetime.timedelta(minutes=3),
        "min_loss": 300,
        "max_loss": 1500,
        "police_chance": 0.05,
        "jail_time": datetime.timedelta(hours=2),
        "material_drop_chance": 0.25,
        "xp_reward": 30,
    },
    "store_robbery": {
        "emoji": "🏬",
        "risk": 0.05,
        "min_reward": 1000,
        "max_reward": 5000,
        "cooldown": datetime.timedelta(hours=1),
        "min_success": 50,
        "max_success": 60,
        "duration": datetime.timedelta(minutes=5),
        "min_loss": 500,
        "max_loss": 2000,
        "police_chance": 0.15,
        "jail_time": datetime.timedelta(hours=3),
        "material_drop_chance": 0.3,
        "xp_reward": 40,
    },
    "jewelry_store": {
        "emoji": "💎",
        "risk": 0.07,
        "min_reward": 3000,
        "max_reward": 12000,
        "cooldown": datetime.timedelta(hours=2),
        "min_success": 25,
        "max_success": 55,
        "duration": datetime.timedelta(minutes=6),
        "min_loss": 2000,
        "max_loss": 7000,
        "police_chance": 0.2,
        "jail_time": datetime.timedelta(hours=4),
        "material_drop_chance": 0.35,
        "xp_reward": 60,
    },
    "fight_club": {
        "emoji": "🥊",
        "risk": 0.10,
        "min_reward": 10000,
        "max_reward": 40000,
        "cooldown": datetime.timedelta(hours=3),
        "min_success": 20,
        "max_success": 50,
        "duration": datetime.timedelta(minutes=8),
        "min_loss": 5000,
        "max_loss": 15000,
        "police_chance": 0.25,
        "jail_time": datetime.timedelta(hours=5),
        "material_drop_chance": 0.4,
        "xp_reward": 75,
    },
    "art_gallery": {
        "emoji": "🖼️",
        "risk": 0.15,
        "min_reward": 1000,
        "max_reward": 6000,
        "cooldown": datetime.timedelta(hours=4),
        "min_success": 15,
        "max_success": 45,
        "duration": datetime.timedelta(minutes=12),
        "min_loss": 10000,
        "max_loss": 30000,
        "police_chance": 0.3,
        "jail_time": datetime.timedelta(hours=6),
        "material_drop_chance": 0.45,
        "xp_reward": 90,
    },
    "casino_vault": {
        "emoji": "🎰",
        "risk": 0.20,
        "min_reward": 50000,
        "max_reward": 200000,
        "cooldown": datetime.timedelta(hours=5),
        "min_success": 10,
        "max_success": 40,
        "duration": datetime.timedelta(minutes=15),
        "min_loss": 20000,
        "max_loss": 100000,
        "police_chance": 0.35,
        "jail_time": datetime.timedelta(hours=8),
        "material_drop_chance": 0.5,
        "xp_reward": 120,
    },
    "museum_relic": {
        "emoji": "🏺",
        "risk": 0.18,
        "min_reward": 10000,
        "max_reward": 50000,
        "cooldown": datetime.timedelta(hours=4),
        "min_success": 12,
        "max_success": 42,
        "duration": datetime.timedelta(minutes=14),
        "min_loss": 15000,
        "max_loss": 60000,
        "police_chance": 0.4,
        "jail_time": datetime.timedelta(hours=12),
        "material_drop_chance": 0.55,
        "xp_reward": 120,
    },
    "luxury_yacht": {
        "emoji": "🛥️",
        "risk": 0.17,
        "min_reward": 10000,
        "max_reward": 80000,
        "cooldown": datetime.timedelta(hours=4),
        "min_success": 13,
        "max_success": 43,
        "duration": datetime.timedelta(minutes=13),
        "min_loss": 15000,
        "max_loss": 70000,
        "police_chance": 0.45,
        "jail_time": datetime.timedelta(hours=24),
        "material_drop_chance": 0.6,
        "xp_reward": 120,
    },
    "street_bike": {
        "emoji": "🚲",
        "risk": 0.03,
        "min_reward": 0,
        "max_reward": 0,
        "cooldown": datetime.timedelta(hours=1),
        "min_success": 20,
        "max_success": 60,
        "duration": datetime.timedelta(minutes=3),
        "min_loss": 500,
        "max_loss": 2000,
        "police_chance": 0.1,
        "jail_time": datetime.timedelta(hours=2),
        "material_drop_chance": 0.15,
        "xp_reward": 25,
    },
    "street_motorcycle": {
        "emoji": "🏍️",
        "risk": 0.05,
        "min_reward": 0,
        "max_reward": 0,
        "cooldown": datetime.timedelta(hours=2),
        "min_success": 15,
        "max_success": 50,
        "duration": datetime.timedelta(minutes=5),
        "min_loss": 2000,
        "max_loss": 8000,
        "police_chance": 0.15,
        "jail_time": datetime.timedelta(hours=3),
        "material_drop_chance": 0.2,
        "xp_reward": 35,
    },
    "street_car": {
        "emoji": "🚗",
        "risk": 0.08,
        "min_reward": 100,
        "max_reward": 5000,
        "cooldown": datetime.timedelta(hours=3),
        "min_success": 10,
        "max_success": 40,
        "duration": datetime.timedelta(minutes=8),
        "min_loss": 8000,
        "max_loss": 20000,
        "police_chance": 0.2,
        "jail_time": datetime.timedelta(hours=4),
        "material_drop_chance": 0.25,
        "xp_reward": 50,
    },
    "corporate": {
        "emoji": "🏢",
        "risk": 0.12,
        "min_reward": 25000,
        "max_reward": 100000,
        "cooldown": datetime.timedelta(hours=4),
        "min_success": 10,
        "max_success": 50,
        "duration": datetime.timedelta(minutes=10),
        "min_loss": 10000,
        "max_loss": 50000,
        "police_chance": 0.3,
        "jail_time": datetime.timedelta(hours=8),
        "material_drop_chance": 0.35,
        "xp_reward": 100,
    },
    "bank": {
        "emoji": "🏦",
        "risk": 0.25,
        "min_reward": 100000,
        "max_reward": 500000,
        "cooldown": datetime.timedelta(hours=6),
        "min_success": 5,
        "max_success": 40,
        "duration": datetime.timedelta(minutes=15),
        "min_loss": 50000,
        "max_loss": 250000,
        "police_chance": 0.35,
        "jail_time": datetime.timedelta(hours=12),
        "material_drop_chance": 0.45,
        "xp_reward": 160,
    },
    "elite": {
        "emoji": "💎",
        "risk": 0.35,
        "min_reward": 500000,
        "max_reward": 1000000,
        "cooldown": datetime.timedelta(hours=8),
        "min_success": 5,
        "max_success": 30,
        "duration": datetime.timedelta(minutes=20),
        "min_loss": 250000,
        "max_loss": 500000,
        "police_chance": 0.4,
        "jail_time": datetime.timedelta(hours=12),
        "material_drop_chance": 0.5,
        "xp_reward": 200,
    },
    "crew_robbery": {
        "emoji": "👥",
        "risk": 0.30,
        "min_reward": 1000000,
        "max_reward": 80000000,
        "cooldown": datetime.timedelta(hours=8),
        "min_success": 8,
        "max_success": 35,
        "duration": datetime.timedelta(minutes=20),
        "min_loss": 80000,
        "max_loss": 300000,
        "police_chance": 0.45,
        "jail_time": datetime.timedelta(hours=16),
        "material_drop_chance": 0.6,
        "xp_reward": 300,
        "crew_size": 4,
    },
    "vending_machine": {
        "emoji": "🥤",
        "risk": 0.005,
        "min_reward": 10,
        "max_reward": 80,
        "cooldown": datetime.timedelta(minutes=10),
        "min_success": 80,
        "max_success": 95,
        "duration": datetime.timedelta(seconds=30),
        "min_loss": 5,
        "max_loss": 30,
        "police_chance": 0.01,
        "jail_time": datetime.timedelta(minutes=15),
        "material_drop_chance": 0.05,
        "xp_reward": 9,
    },
    "parking_meter": {
        "emoji": "🅿️",
        "risk": 0.01,
        "min_reward": 50,
        "max_reward": 200,
        "cooldown": datetime.timedelta(minutes=20),
        "min_success": 60,
        "max_success": 85,
        "duration": datetime.timedelta(minutes=1),
        "min_loss": 20,
        "max_loss": 100,
        "police_chance": 0.03,
        "jail_time": datetime.timedelta(minutes=30),
        "material_drop_chance": 0.08,
        "xp_reward": 8,
    },
    "food_truck": {
        "emoji": "🚚",
        "risk": 0.03,
        "min_reward": 300,
        "max_reward": 1200,
        "cooldown": datetime.timedelta(minutes=40),
        "min_success": 45,
        "max_success": 70,
        "duration": datetime.timedelta(minutes=3),
        "min_loss": 150,
        "max_loss": 600,
        "police_chance": 0.06,
        "jail_time": datetime.timedelta(hours=1),
        "material_drop_chance": 0.15,
        "xp_reward": 20,
    },
    "hospital_pharmacy": {
        "emoji": "🏥",
        "risk": 0.08,
        "min_reward": 0,
        "max_reward": 9000,
        "cooldown": datetime.timedelta(hours=2),
        "min_success": 20,
        "max_success": 50,
        "duration": datetime.timedelta(minutes=7),
        "min_loss": 3000,
        "max_loss": 10000,
        "police_chance": 0.18,
        "jail_time": datetime.timedelta(hours=4),
        "material_drop_chance": 0.3,
        "xp_reward": 50,
    },
    "stock_exchange": {
        "emoji": "📈",
        "risk": 0.12,
        "min_reward": 10,
        "max_reward": 4000,
        "cooldown": datetime.timedelta(hours=3),
        "min_success": 12,
        "max_success": 45,
        "duration": datetime.timedelta(minutes=10),
        "min_loss": 8000,
        "max_loss": 30000,
        "police_chance": 0.22,
        "jail_time": datetime.timedelta(hours=6),
        "material_drop_chance": 0.35,
        "xp_reward": 85,
    },
    "tax_office": {
        "emoji": "🏛️",
        "risk": 0.3,
        "treasury": True,
        "min_reward": 20,
        "max_reward": 45,
        "cooldown": datetime.timedelta(hours=5),
        "min_success": 8,
        "max_success": 32,
        "duration": datetime.timedelta(minutes=15),
        "min_loss": 20000,
        "max_loss": 90000,
        "police_chance": 0.4,
        "jail_time": datetime.timedelta(hours=12),
        "material_drop_chance": 0.4,
        "xp_reward": 120,
    },
    "gold_reserve": {
        "emoji": "🪙",
        "risk": 0.22,
        "min_reward": 3000000,
        "max_reward": 4000000,
        "cooldown": datetime.timedelta(hours=6),
        "min_success": 6,
        "max_success": 28,
        "duration": datetime.timedelta(minutes=18),
        "min_loss": 40000,
        "max_loss": 180000,
        "police_chance": 0.38,
        "jail_time": datetime.timedelta(hours=10),
        "material_drop_chance": 0.45,
        "xp_reward": 130,
        "material_tiers": ["scrap_metal", "tech_parts", "rare_alloy", "military_grade_alloy"],
    },
    "military_depot": {
        "emoji": "🪖",
        "risk": 0.28,
        "min_reward": 120000,
        "max_reward": 500000,
        "cooldown": datetime.timedelta(hours=7),
        "min_success": 8,
        "max_success": 30,
        "duration": datetime.timedelta(minutes=18),
        "min_loss": 60000,
        "max_loss": 220000,
        "police_chance": 0.42,
        "jail_time": datetime.timedelta(hours=14),
        "material_drop_chance": 0.5,
        "xp_reward": 150,
        "material_tiers": ["rare_alloy", "classified_docs", "military_grade_alloy"],
    },
    "space_agency": {
        "emoji": "🚀",
        "risk": 0.38,
        "min_reward": 100000,
        "max_reward": 200000,
        "cooldown": datetime.timedelta(hours=10),
        "min_success": 5,
        "max_success": 22,
        "duration": datetime.timedelta(minutes=25),
        "min_loss": 300000,
        "max_loss": 700000,
        "police_chance": 0.5,
        "jail_time": datetime.timedelta(hours=24),
        "material_drop_chance": 0.55,
        "xp_reward": 220,
        "material_tiers": ["rare_alloy", "classified_docs", "military_grade_alloy"],
    },
}


HEIST_CATEGORIES: dict[str, tuple[str, str, list[str]]] = {
    "street": (
        "Street",
        "🌆",
        [
            "pocket_steal",
            "vending_machine",
            "parking_meter",
            "food_truck",
            "street_bike",
            "street_motorcycle",
            "street_car",
        ],
    ),
    "local": (
        "Local",
        "🏪",
        ["atm_smash", "store_robbery", "jewelry_store", "fight_club", "hospital_pharmacy"],
    ),
    "high": (
        "High-End",
        "💎",
        ["art_gallery", "museum_relic", "luxury_yacht", "casino_vault", "stock_exchange"],
    ),
    "money": ("Big Money", "🏦", ["corporate", "bank", "tax_office"]),
    "legend": (
        "Legendary",
        "👑",
        ["elite", "gold_reserve", "military_depot", "space_agency"],
    ),
    "event": ("Event", "🎉", []),
}

HEIST_TIME: dict[str, str] = {
    "pocket_steal": "night",
    "vending_machine": "night",
    "parking_meter": "night",
    "food_truck": "night",
    "street_bike": "night",
    "street_motorcycle": "night",
    "street_car": "night",
    "atm_smash": "night",
    "store_robbery": "night",
    "jewelry_store": "night",
    "fight_club": "night",
    "hospital_pharmacy": "night",
    "art_gallery": "night",
    "museum_relic": "night",
    "luxury_yacht": "night",
    "casino_vault": "night",
    "stock_exchange": "day",
    "corporate": "day",
    "bank": "day",
    "tax_office": "day",
    "gold_reserve": "day",
    "elite": "any",
    "military_depot": "any",
    "space_agency": "any",
    "crew_robbery": "any",
}

themed.register(HEISTS, ITEMS, HEIST_TIME)
HEIST_CATEGORIES["event"] = ("Event", "🎉", themed.heist_keys())

UNLOCK_LEVELS = {"street": 1, "local": 5, "high": 15, "money": 30, "legend": 50, "event": 5}
CREW_UNLOCK_LEVEL = 10


def default_unlock(heist_type: str) -> int:
    if HEISTS.get(heist_type, {}).get("crew_size"):
        return CREW_UNLOCK_LEVEL
    for key, (_, _, names) in HEIST_CATEGORIES.items():
        if heist_type in names:
            return UNLOCK_LEVELS.get(key, 1)
    return 1


# yes this file is long. alot existed from before on the old cog, so just got a bit longer.
