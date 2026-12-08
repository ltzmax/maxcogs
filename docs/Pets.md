# Pets

Adopt a pet, keep it fed, watered and clean, and watch it grow. Every user has one pet at a time. If a pet is neglected for too long, it dies.

Pets use Red's bank for all prices and rewards, and everything is shown with Components V2.

All commands are `[p]pets <command>` and work as slash commands too (`/pets <command>`), except the owner tools. The cog only works in servers.

## Quick start

1. Run `[p]pets`. With no pet, it opens the pet shop.
2. Pick an animal from the menu, press **Adopt**, and name it.
3. Press **Grocery** and buy food, water and soap. Every action uses one item.
4. Use the buttons on the panel to feed, water, wash and play with your pet.
5. Come back every day for the daily reward.

## Commands

| Command | Aliases | What it does |
|---|---|---|
| `pets` | | Opens your pet panel, or the shop if you have no pet |
| `pets shop` | | Browse the animals you can adopt |
| `pets grocery` | `groceries`, `buy` | Buy food, water, soap and treats |
| `pets boutique` | `wardrobe` | Buy and wear accessories |
| `pets pet` | `cuddle` | Give your pet attention |
| `pets walk` | `roam` | Take your pet outside (dogs and cats) |
| `pets vet` | | Pay the vet to treat a sick pet |
| `pets daily` | | Claim your daily reward |
| `pets show [member]` | `profile` | Look at your pet or someone else's |
| `pets top` | `leaderboard`, `lb` | Best pets in this server |
| `pets badges` | `tricks` | Your pet's tricks and badges |
| `pets reminders [on/off]` | `reminder`, `notify` | Turn DM reminders on or off |
| `pets rename <name>` | | Rename your pet |
| `pets release` | | Give your pet up for good (no refund) |
| `pets graveyard` | `memorial` | The pets you have lost |

Owner only (text commands, hidden from help):

| Command | What it does |
|---|---|
| `pets owner stats` | Statistics for every pet |
| `pets owner emoji [key] [emoji]` | Change the emoji for an animal or item |

## The pet panel

`[p]pets` shows everything in one message:

- Name, animal, level, age and the accessory it wears
- Health status: healthy, very sad, or sick with a countdown
- Bars for hunger, thirst, hygiene and happiness, each with a button
- An XP bar
- Your bag (the pet's food, water, soap and treats)
- Tricks and badges learned
- Buttons for Treat, Pet, and Trick, Walk, Vet or Daily when they apply
- Buttons for Boutique, Grocery and Refresh

Only the person who opened a panel can use it. Panels grey out after 5 minutes.

## How a pet works

### Needs

A pet has four needs, each from 0 to 100:

| Need | Effect when it reaches 0 |
|---|---|
| Hunger | The pet gets sick |
| Thirst | The pet gets sick |
| Hygiene | The pet gets sick |
| Happiness | Nothing, it never kills. A sad pet (under 25) earns half XP |

Needs go down over time, at a different speed for each animal. Nothing runs in the background. The numbers are worked out from the time since the last update whenever someone looks at the pet, so they are always correct.

### Getting sick and dying

When hunger, thirst or hygiene reaches 0, the pet is **sick**. The panel shows when it will die. Each animal can survive a set number of hours (its grace time) after the first need ran out. Fixing the need that ran out removes it from the countdown. If the pet reaches its deadline, it dies and goes in the graveyard.

A dead pet stays on your panel until you adopt a new one. The graveyard keeps your last 10 pets.

### Animals

The rates are how many points each need drops per hour.

| Animal | Price | Hunger | Thirst | Hygiene | Survives | Food | Goes out |
|---|---|---|---|---|---|---|---|
| 🐶 Dog | 1,500 | 5.0 | 6.0 | 2.5 | 36h | 25 | Walks |
| 🐱 Cat | 1,200 | 4.0 | 5.0 | 1.0 | 36h | 20 | Roams |
| 🐰 Rabbit | 800 | 4.5 | 5.5 | 2.0 | 36h | 15 | No |
| 🐹 Hamster | 400 | 3.5 | 4.5 | 2.0 | 36h | 10 | No |
| 🦜 Parrot | 2,500 | 3.0 | 3.5 | 1.5 | 48h | 30 | No |
| 🦎 Lizard | 1,000 | 2.5 | 3.0 | 1.0 | 48h | 15 | No |
| 🐦 Bird | 2,000 | 3.5 | 4.0 | 1.5 | 48h | 10 | No |
| 🐟 Fish | 300 | 2.0 | 3.0 | 1.0 | 24h | 10 | No |
| 🐢 Turtle | 1,800 | 1.5 | 2.0 | 1.0 | 60h | 20 | No |
| 🐍 Snake | 3,000 | 1.2 | 1.8 | 0.8 | 72h | 30 | No |
| 🕷️ Spider | 1,000 | 1.0 | 1.5 | 0.5 | 72h | 25 | No |

Every animal only eats its own food.

### Actions

| Action | Effect | Cooldown | XP | Uses |
|---|---|---|---|---|
| Feed | Hunger +40, happiness +3 | 10 min | 12 | The animal's food |
| Water | Thirst +45 | 5 min | 6 | Water |
| Wash | Hygiene +60 | 30 min | 12 | Soap |
| Play | Happiness +25, hunger and thirst −8 | 20 min | 30 | Nothing |
| Treat | Happiness +15 | 10 min | 8 | A treat |
| Pet | Happiness +8 | 30 min | 5 | Nothing |
| Walk or roam | Happiness +20, hunger and thirst −10 | 1 hour | 35 | Nothing |
| Trick | Happiness +10 | 15 min | 15 | Nothing |

Rules:

- An action is refused if that need is already at 98 or higher.
- Play and walk are refused if hunger or thirst is under 15, or happiness is already 98 or higher.
- Trick needs level 3.
- Walking is only for dogs and cats. Indoor animals can't go out.
- A sad pet (happiness under 25) earns half the XP.

### Levels

The XP needed for the next level is `100 + 50 × (level − 1)`. Leftover XP carries over.

### Shop prices

| Item | Price |
|---|---|
| Animal food | 10 to 30 depending on the animal |
| Water | 5 |
| Soap | 15 |
| Treat | 50 |

In the grocery, **Buy items** opens a form where you enter how many of each to buy.

## Walks and roaming

A walk or roam takes 1 hour between uses and costs some hunger and thirst. It also pays out:

- Dogs always find 10 to 40 credits.
- Cats find 10 to 40 credits about 60% of the time and nothing otherwise.

## The vet

When a pet is sick, a **Vet** button appears on the panel (or use `[p]pets vet`). The vet costs the animal's price divided by 8, with a minimum of 100. Every need that ran out goes back up to 35% and the death countdown stops.

## Daily reward

`[p]pets daily` (or the **Daily** button, which only shows when it's ready) pays out once per day. The day changes at midnight UTC.

- Day 1 pays 50 credits. Each day in a row adds 25 more, up to 200 on day 7 and after.
- Missing a day resets the streak to day 1.
- Every 7th day in a row also gives a free treat.
- A 7-day streak earns the Devoted badge.

## Random events

When you open your panel, there is a 40% chance that something happens to your pet, at most once every 2 hours. New pets can't have an event during their first 2 hours.

| Event | Effect |
|---|---|
| 🧸 Found a toy | +20 XP |
| 🎓 Showed off a trick | +15 XP (only if it knows a trick) |
| 🍎 Found a snack | Hunger +10 |
| 😴 Took a nap | Happiness +10 |
| 🐾 Got muddy | Hygiene −20 |
| 🥺 Felt lonely | Happiness −10 |

Bad events never push a need below 5, so they can't make a pet sick on their own.

## Tricks

Tricks unlock by level. Once your pet knows one, the **Trick** button appears and a random known trick is performed.

| Level | Trick |
|---|---|
| 3 | Wave |
| 6 | Spin |
| 10 | Bow |
| 15 | Dance |
| 20 | Backflip |
| 30 | Superstar pose |

## Badges

Badges are unlocked automatically and shown in `[p]pets badges` and `[p]pets show`.

| Badge | How to earn it |
|---|---|
| ⭐ Rising Star | Reach level 5 |
| 🏅 Pro Pet | Reach level 10 |
| 🏆 Legend | Reach level 25 |
| 🛡️ Survivor | Keep a pet alive for 7 days |
| 🎖️ Veteran | Keep a pet alive for 30 days |
| 🧭 Explorer | Go out 25 times |
| 🩺 Frequent Patient | Visit the vet 3 times |
| 🎩 Dapper | Wear an accessory |
| 🎅 Festive | Wear a seasonal accessory |
| 🤗 Cuddly | Pet your pet 50 times |
| 🔥 Devoted | Claim the daily reward 7 days in a row |

Badges belong to the pet. A new pet starts with none.

## Boutique

Accessories show next to your pet's name. A pet wears one at a time. You pay once and keep it, so you can swap or take it off for free. Pick one in the menu to buy it, or wear it if you own it.

| Accessory | Price | Available |
|---|---|---|
| 🎀 Bow | 150 | Always |
| 🧣 Scarf | 200 | Always |
| 🕶️ Sunglasses | 250 | Always |
| 🎩 Top hat | 300 | Always |
| 🧢 Cap | 300 | Always |
| 👑 Crown | 1,000 | Always |
| 🎅 Santa hat | 400 | December and January |
| ❄️ Snowflake | 250 | December and January |
| 🎃 Pumpkin | 300 | October |
| 💝 Heart | 300 | February |

Seasonal items can only be bought in season. If you own one, it stays available all year.

## Leaderboard

`[p]pets top` shows the top 10 living pets among the members of the current server. Use the buttons to switch between highest level and longest living.

## Reminders

Turn them on with `[p]pets reminders`. The bot checks every 5 minutes and sends a DM when:

1. Your pet gets sick.
2. There are 6 hours left before it dies (the last warning).
3. Your pet dies.

If your DMs are closed, reminders turn themselves off.

## Owner tools

### Statistics

`[p]pets owner stats` shows:

- Pets alive, sick and dead, and the highest-level pet
- Average level, and average hunger, thirst, hygiene and happiness of living pets
- Lifetime adopted, died and released
- Walks, vet visits and daily claims
- Items in all bags, graveyard entries and users with reminders on
- A breakdown by animal

Lifetime counts only start counting from the update that added them. The other numbers are always current.

### Custom emojis

`[p]pets owner emoji` lists the emojis in use. Change one with:

```
[p]pets owner emoji dog <:dog:123456789012345678>
[p]pets owner emoji dog 🐕
[p]pets owner emoji dog reset
```

The key is any animal (`dog`, `cat`, `rabbit`, `hamster`, `parrot`, `lizard`, `bird`, `fish`, `turtle`, `snake`, `spider`) or `water`, `soap` or `treat`. An animal's emoji is also used for its food.

Use a unicode emoji or a custom one in the `<:name:id>` format, animated ones included (`<a:name:id>`). To use them in every server, upload them as application emojis in the Discord Developer Portal and copy their IDs. Without an override, the default emojis are used.

## Data

Everything is stored in `pets.db` in the cog's data folder: pets, inventories, graveyards, reminder settings, daily streaks and lifetime counters. Users can have their data deleted through Red's normal data deletion request.
