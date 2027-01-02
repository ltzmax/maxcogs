# Giveaways

Host giveaways with a button to enter and automatic winners.

## [p]gw

Start a giveaway.<br/>

Attach an image to show it on top of this giveaway only.<br/>
Put a number and a `w` before the prize for more winners.<br/>
Put roles before the prize to choose who can enter this giveaway. They replace the roles from the settings. Members need at least one of them.<br/>
Put `lvl` and a number before the prize to need that level, or `lvl0` for none. Levels come from the LevelUp cog.<br/>

**Examples:**
- `[p]gw 1h Nitro`
- `[p]gw 2d12h 3w Steam key` - three winners.
- `[p]gw 1h @Booster @Member Nitro` - only for those roles. Role IDs work too.
- `[p]gw 1h lvl10 Nitro` - only for level 10 and up.

**Arguments:**
- `<duration>` - How long it lasts, from 10 seconds to 90 days.
- `<prize>` - What people can win.<br/>

 - Usage: `[p]gw <duration> <prize>`
 - Restricted to: `MOD`
 - Aliases: `giveaway`
 - Checks: `guild_only`

### [p]gw end

End a giveaway now and pick the winners.<br/>

Reply to the giveaway or add its link or ID. You can leave it out if only one is running.<br/>

 - Usage: `[p]gw end [message=None]`
 - Restricted to: `MOD`

### [p]gw reroll

Pick new winners for a giveaway that has ended.<br/>

Reply to the giveaway or add its link or ID. Without one, the latest giveaway is used.<br/>
Nobody who already won it can be picked again.<br/>

 - Usage: `[p]gw reroll [message=None]`
 - Restricted to: `MOD`

### [p]gw cancel

Stop a giveaway without a winner and delete its message.<br/>

Reply to the giveaway or add its link or ID. You can leave it out if only one is running.<br/>

 - Usage: `[p]gw cancel [message=None]`
 - Restricted to: `MOD`

### [p]gw list

Show the giveaways that are running.<br/>

 - Usage: `[p]gw list`
 - Restricted to: `MOD`

### [p]gw level

Test if levels work, using your own level.<br/>

 - Usage: `[p]gw level`
 - Restricted to: `ADMIN`
 - Cooldown: `1 per 10.0 seconds`

### [p]gw guide

Show how to set up LevelUp levels for giveaways.<br/>

 - Usage: `[p]gw guide`
 - Restricted to: `ADMIN`

### [p]gw settings

Change the title, emoji, image, channel, roles and level.<br/>

There is no image until you add one.<br/>

Pick one or more roles under **Who can enter** to lock giveaways to them. Members need at least one of the roles. With no role picked, everyone can enter. Changes apply to new giveaways.<br/>

Pick one or more roles under **Who can't enter** to keep members out. They can't enter, and can't win if they get the role after entering. This also counts for running giveaways and rerolls.<br/>

Under **Level needed** you can ask for a level from the LevelUp cog by Vertyco. The level is checked when someone enters.<br/>

 - Usage: `[p]gw settings`
 - Restricted to: `ADMIN`
 - Aliases: `set`
 