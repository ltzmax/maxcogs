# ImgWelcome

Welcome and goodbye cards with the member's banner, avatar and a colour ring.

## [p]imgwelcome

Welcome and goodbye cards.<br/>

 - Usage: `[p]imgwelcome`
 - Restricted to: `ADMIN`
 - Aliases: `imgw`
 - Checks: `guild_only`

### [p]imgwelcome ping

Ping new members, or just show their name.<br/>

When off, `{mention}` shows the member's name in bold instead, and nobody gets pinged.<br/>
If Red's Filter cog has name filtering on (`[p]filter names`), names with<br/>
filtered words are replaced by the Filter's default name on the cards and messages.<br/>

 - Usage: `[p]imgwelcome ping [enabled=None]`

### [p]imgwelcome test

Preview the join or leave card here, using you as the member.<br/>

 - Usage: `[p]imgwelcome test [kind=join]`

### [p]imgwelcome wave

Show a 👋 Say hi button on join cards.<br/>
        <br/>

 - Usage: `[p]imgwelcome wave [enabled=None]`

### [p]imgwelcome footer

Set the text under the card (Components V2 only). <br/>

Leave empty to reset, `none` to hide.<br/>
Placeholders: `{mention}` `{name}` `{username}` `{server}` `{count}` `{created}` `{joined}`<br/>
Start with `-# ` for small grey text.<br/>

**Examples**:<br/>
`[p]imgwelcome footer join -# Account created {created}`<br/>
`[p]imgwelcome footer join -# Read the rules and have fun!`<br/>
`[p]imgwelcome footer leave none`<br/>

 - Usage: `[p]imgwelcome footer <kind> [text]`

### [p]imgwelcome font

Pick the card font. <br/>

Run it without a name to preview and pick from a menu.<br/>
Fonts: `clean` `modern` `tech` `gaming` `rounded` `soft` `pixel` `fantasy`<br/>
`scifi` `comic` `cartoon` `esports` `script`<br/>
The real font names work too, like `bangers` or `inter`.<br/>

**Examples**:<br/>
`[p]imgwelcome font` - open the font picker<br/>
`[p]imgwelcome font comic`<br/>

 - Usage: `[p]imgwelcome font [font=None]`

### [p]imgwelcome settings

Show the current settings.<br/>

 - Usage: `[p]imgwelcome settings`

### [p]imgwelcome ring

Set the ring around the avatar<br/>

`rgb`, `random` or a colour like `#ff4f9a`.<br/>

**Examples**:<br/>
`[p]imgwelcome ring rgb` - rainbow<br/>
`[p]imgwelcome ring random` - new colour every card<br/>
`[p]imgwelcome ring #5865f2`<br/>

 - Usage: `[p]imgwelcome ring <style>`

### [p]imgwelcome cv2

Send cards in a Components V2 container, or as a plain message with an image.<br/>
        <br/>

 - Usage: `[p]imgwelcome cv2 [enabled=None]`

### [p]imgwelcome background

Use the member's banner<br/>

falls back to their profile colour or always random colours.<br/>

**Examples**:<br/>
`[p]imgwelcome background banner`<br/>
`[p]imgwelcome background random`<br/>

 - Usage: `[p]imgwelcome background <style>`

### [p]imgwelcome channel

Set where join or leave cards are posted.<br/>

**Examples**:<br/>
`[p]imgwelcome channel join #welcome`<br/>
`[p]imgwelcome channel leave #goodbye`<br/>

 - Usage: `[p]imgwelcome channel <kind> <channel>`

### [p]imgwelcome text

Set the text on the card itself<br/>

`title`, `name` or `line`. Leave empty to reset.<br/>
Placeholders: `{name}` `{username}` `{server}` `{count}`<br/>

**Examples**:<br/>
`[p]imgwelcome text join title Velkommen`<br/>
`[p]imgwelcome text join line You're member #{count}`<br/>
`[p]imgwelcome text leave title Goodbye`<br/>
`[p]imgwelcome text join line` - back to default<br/>

 - Usage: `[p]imgwelcome text <kind> <part> [text]`

### [p]imgwelcome toggle

Turn join or leave cards on or off.<br/>

**Examples**:<br/>
`[p]imgwelcome toggle join on`<br/>
`[p]imgwelcome toggle leave off`<br/>
`[p]imgwelcome toggle join` - flips it<br/>

 - Usage: `[p]imgwelcome toggle <kind> [enabled=None]`

### [p]imgwelcome message

Set the text above the card. <br/>

Leave empty to reset, or use `none` for no text.<br/>
Placeholders: `{mention}` `{name}` `{username}` `{server}` `{count}` `{created}` `{joined}`<br/>

**Examples**:<br/>
`[p]imgwelcome message join Welcome {mention} to **{server}**!`<br/>
`[p]imgwelcome message join Velkommen {mention}! Du er medlem nr {count}`<br/>
`[p]imgwelcome message leave {name} left us :(`<br/>
`[p]imgwelcome message join none` - no text<br/>
`[p]imgwelcome message join` - back to default<br/>

 - Usage: `[p]imgwelcome message <kind> [text]`

