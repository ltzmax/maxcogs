# TheMovieDB

Search for movies and TV shows from themoviedb.org.

## [p]movie (Hybrid Command)

Search for a movie.<br/>

**Examples**<br/>
- `[p]movie the dark knight`<br/>
- `[p]movie the lord of the rings`<br/>

 - Usage: `[p]movie <query>`
 - Slash Usage: `/movie <query>`
 - Aliases: `movies`

## [p]tvshow (Hybrid Command)

Search for a TV show.<br/>

**Examples**<br/>
- `[p]tvshow the office`<br/>
- `[p]tv game of thrones`<br/>

 - Usage: `[p]tvshow <query>`
 - Slash Usage: `/tvshow <query>`
 - Aliases: `tv`

## [p]actor (Hybrid Command)

Search for an actor or other film and TV person.<br/>

**Examples**<br/>
- `[p]actor keanu reeves`<br/>
- `[p]actor christopher nolan`<br/>

 - Usage: `[p]actor <query>`
 - Slash Usage: `/actor <query>`
 - Aliases: `actors, person, and people`

## [p]tmdbset

Set up trailer notifications. Without a subcommand, opens the settings panel.<br/>

 - Usage: `[p]tmdbset`
 - Restricted to: `ADMIN`
 - Checks: `guild_only`

### [p]tmdbset webhook

Turn webhooks on or off for trailer notifications.<br/>

 - Usage: `[p]tmdbset webhook <enabled>`

### [p]tmdbset role

Set the role to ping for new trailers. Leave empty to stop pinging.<br/>

 - Usage: `[p]tmdbset role [role=None]`

### [p]tmdbset studios

Open the panel to pick which studios to follow.<br/>

 - Usage: `[p]tmdbset studios`
 - Aliases: `settings and list`

### [p]tmdbset creds

How to set the TMDB API key.<br/>

 - Usage: `[p]tmdbset creds`
 - Restricted to: `BOT_OWNER`

### [p]tmdbset channel

Set the channel for trailer notifications. Leave empty to turn them off.<br/>

 - Usage: `[p]tmdbset channel [channel=None]`

