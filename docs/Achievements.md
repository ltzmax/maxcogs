# Achievements

Server achievements that members earn by reaching levels in LevelUp.

## [p]achievements (Hybrid Command)

Show the achievements of a member or yourself.<br/>

**Example:**<br/>
- `[p]achievements` - Show your achievements.<br/>
- `[p]achievements @atticus` - Show the achievements of atticus.<br/>

**Arguments:**<br/>
- `[member]` - The member to look at.<br/>

 - Usage: `[p]achievements [member=None]`
 - Slash Usage: `/achievements [member=None]`
 - Aliases: `achievement`
 - Checks: `guild_only`

## [p]achievementset

Manage the achievements of this server.<br/>

Opens a panel where you add achievements with a level and a text,<br/>
remove them by number, and save the changes.<br/>

 - Usage: `[p]achievementset`
 - Slash Usage: `/achievementset`
 - Restricted to: `ADMIN`
 - Aliases: `achset`
 - Checks: `guild_only`

### [p]achievementset announce

Turn the announcement of newly earned achievements on or off.<br/>

Achievements given out by saving or syncing are never announced.<br/>

 - Usage: `[p]achievementset announce [state=None]`

### [p]achievementset channel

Set the channel for announcements.<br/>

Leave it out to announce in the channel of the level up instead.<br/>

 - Usage: `[p]achievementset channel [channel=None]`

### [p]achievementset sync (Hybrid Command)

Check every member's LevelUp level and give out achievements they already qualify for.<br/>

 - Usage: `[p]achievementset sync`

