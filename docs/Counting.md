# Counting

Count from 1 to infinity!

## [p]countingset

Configure the counting game.<br/>

 - Usage: `[p]countingset`
 - Restricted to: `ADMIN`
 - Checks: `guild_only`

### [p]countingset panel

Open the settings panel.<br/>

 - Usage: `[p]countingset panel`
 - Aliases: `settings and toggle`

### [p]countingset channel

Set or clear the counting channel.<br/>

 - Usage: `[p]countingset channel [channel=None]`

### [p]countingset reset

Reset all counting settings back to default.<br/>

 - Usage: `[p]countingset reset`

## [p]counting (Hybrid Command)

Commands for the counting game.<br/>

 - Usage: `[p]counting`
 - Slash Usage: `/counting`
 - Checks: `guild_only`

### [p]counting reset (Hybrid Command)

Reset the count back to 0.<br/>

Only the server owner, administrators and the reset roles can use this.<br/>

 - Usage: `[p]counting reset`
 - Slash Usage: `/counting reset`

### [p]counting leaderboard (Hybrid Command)

Show the counting leaderboard for this server.<br/>

 - Usage: `[p]counting leaderboard`
 - Slash Usage: `/counting leaderboard`
 - Aliases: `lb`
 - Cooldown: `1 per 10.0 seconds`

### [p]counting stats (Hybrid Command)

Show counting stats for a user.<br/>

 - Usage: `[p]counting stats [user=None]`
 - Slash Usage: `/counting stats [user=None]`
 - Cooldown: `1 per 10.0 seconds`

### [p]counting resetme (Hybrid Command)

Reset your own counting stats.<br/>

This cannot be undone.<br/>

 - Usage: `[p]counting resetme`
 - Slash Usage: `/counting resetme`
 - Cooldown: `1 per 460.0 seconds`
