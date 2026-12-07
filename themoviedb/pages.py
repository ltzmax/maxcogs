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

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

import discord

from .api import IMAGE, MOVIE, PERSON, TV, date_of, title_of


EMOJI = {MOVIE: "🎥", TV: "📺", PERSON: "👤"}


def image(path: str | None, size: str) -> str | None:
    return f"{IMAGE}/{size}{path}" if path else None


def stamp(date: str | None) -> str | None:
    try:
        moment = datetime.strptime((date or "")[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return f"<t:{int(moment.timestamp())}:D>"


def duration(minutes: int | None) -> str | None:
    if not minutes:
        return None
    hours, rest = divmod(int(minutes), 60)
    return f"{hours}h {rest}m" if hours else f"{rest}m"


def money(amount: int | None) -> str | None:
    return f"${amount:,}" if amount else None


def names(items: list[dict[str, Any]] | None, limit: int | None = None) -> str:
    found = [i["name"] for i in items or [] if i.get("name")]
    return ", ".join(found[:limit])


def shorten(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(" ,.;:") + "…"


def trailer(videos: dict[str, Any] | None) -> str | None:
    clips = [
        v
        for v in (videos or {}).get("results", [])
        if v.get("site") == "YouTube" and v.get("type") in ("Trailer", "Teaser")
    ]
    clips.sort(key=lambda v: (v["type"] != "Trailer", not v.get("official", False)))
    return f"https://www.youtube.com/watch?v={clips[0]['key']}" if clips else None


def facts(kind: str, data: dict[str, Any]) -> str:
    credits = data.get("credits") or {}
    cast = names(credits.get("cast"), 6)
    if kind == MOVIE:
        directors = names([c for c in credits.get("crew", []) if c.get("job") == "Director"], 3)
        rows = [
            ("🎭", "Genres", names(data.get("genres"))),
            ("🎬", "Director", directors),
            ("👥", "Cast", cast),
            ("📅", "Released", stamp(data.get("release_date"))),
            ("🕒", "Runtime", duration(data.get("runtime"))),
            ("📌", "Status", data.get("status")),
            ("💰", "Budget", money(data.get("budget"))),
            ("💵", "Revenue", money(data.get("revenue"))),
            ("🎞️", "Collection", (data.get("belongs_to_collection") or {}).get("name")),
        ]
    else:
        seasons, episodes = data.get("number_of_seasons"), data.get("number_of_episodes")
        size = None
        if seasons:
            size = f"{seasons} season{'s' * (seasons != 1)}"
            size += f" · {episodes} episodes" if episodes else ""
        rows = [
            ("🎭", "Genres", names(data.get("genres"))),
            ("✍️", "Created by", names(data.get("created_by"), 3)),
            ("📡", "Network", names(data.get("networks"), 3)),
            ("👥", "Cast", cast),
            ("🗂️", "Size", size),
            ("📅", "First aired", stamp(data.get("first_air_date"))),
            ("🆕", "Last aired", stamp(data.get("last_air_date"))),
            ("⏭️", "Next episode", stamp((data.get("next_episode_to_air") or {}).get("air_date"))),
            ("📌", "Status", data.get("status")),
        ]
    return "\n".join(f"{emoji} **{label}:** {value}" for emoji, label, value in rows if value)


def label(kind: str, data: dict[str, Any]) -> str:
    year = date_of(data, kind)[:4]
    return f"{title_of(data, kind)} ({year})" if year else title_of(data, kind)


def build_page(kind: str, data: dict[str, Any]) -> list[Any]:
    emoji = EMOJI.get(kind, "🎬")
    votes = data.get("vote_count") or 0
    rating = (
        f"⭐ **{data.get('vote_average', 0):.1f}** / 10 · {votes:,} votes"
        if votes
        else "⭐ Not rated yet"
    )
    header = f"## {emoji} {label(kind, data)}\n"
    if data.get("tagline"):
        header += f"-# {data['tagline']}\n"
    header += rating

    parts: list[Any] = []
    if backdrop := image(data.get("backdrop_path"), "w780"):
        parts.append(discord.ui.MediaGallery(discord.MediaGalleryItem(backdrop)))

    if poster := image(data.get("poster_path"), "w342"):
        parts.append(
            discord.ui.Section(
                discord.ui.TextDisplay(header), accessory=discord.ui.Thumbnail(poster)
            )
        )
    else:
        parts.append(discord.ui.TextDisplay(header))

    overview = shorten(data.get("overview") or "", 650) or "*No description available.*"
    parts.append(discord.ui.TextDisplay(overview))

    if details := facts(kind, data):
        parts.append(discord.ui.Separator())
        parts.append(discord.ui.TextDisplay(details))

    links = [
        discord.ui.Button(
            style=discord.ButtonStyle.link,
            label="TMDB",
            emoji="🎬",
            url=f"https://www.themoviedb.org/{kind}/{data['id']}",
        )
    ]
    if url := trailer(data.get("videos")):
        links.append(
            discord.ui.Button(style=discord.ButtonStyle.link, label="Trailer", emoji="▶️", url=url)
        )
    homepage = data.get("homepage") or ""
    if homepage.startswith(("http://", "https://")):
        links.append(
            discord.ui.Button(
                style=discord.ButtonStyle.link, label="Website", emoji="🌐", url=homepage
            )
        )
    parts.append(discord.ui.ActionRow(*links))
    return parts


def single_view(page: list[Any]) -> discord.ui.LayoutView:
    view = discord.ui.LayoutView()
    view.add_item(discord.ui.Container(*page))
    return view



def person_label(data: dict[str, Any]) -> str:
    department = data.get("known_for_department")
    return f"{data['name']} ({department})" if department else data["name"]


def age(born: str | None, died: str | None) -> int | None:
    try:
        start = date.fromisoformat((born or "")[:10])
        end = date.fromisoformat(died[:10]) if died else datetime.now(timezone.utc).date()
    except ValueError:
        return None
    return end.year - start.year - ((end.month, end.day) < (start.month, start.day))


def known_for(data: dict[str, Any]) -> str:
    credits = data.get("combined_credits") or {}
    acting = data.get("known_for_department") == "Acting"
    pool = credits.get("cast" if acting else "crew") or credits.get("cast") or []
    seen: set[tuple[str, int]] = set()
    rows: list[str] = []
    for credit in sorted(pool, key=lambda c: c.get("popularity", 0), reverse=True):
        media = credit.get("media_type")
        if media not in (MOVIE, TV) or credit.get("adult") or (media, credit["id"]) in seen:
            continue
        seen.add((media, credit["id"]))
        name = credit.get("title") or credit.get("name") or "Unknown"
        year = (credit.get("release_date") or credit.get("first_air_date") or "")[:4]
        title = f"{name} ({year})" if year else name
        rows.append(f"• [{title}](https://www.themoviedb.org/{media}/{credit['id']})")
        if len(rows) == 5:
            break
    return "\n".join(rows)


def build_person_page(data: dict[str, Any]) -> list[Any]:
    header = f"## {EMOJI[PERSON]} {data['name']}"
    if data.get("known_for_department"):
        header += f"\n-# {data['known_for_department']}"

    born, died = data.get("birthday"), data.get("deathday")
    years = age(born, died)
    born_text = stamp(born)
    if born_text and years is not None and not died:
        born_text += f" (age {years})"
    died_text = stamp(died)
    if died_text and years is not None:
        died_text += f" (aged {years})"
    rows = [
        ("🎂", "Born", born_text),
        ("🕯️", "Died", died_text),
        ("📍", "Birthplace", data.get("place_of_birth")),
        ("🏷️", "Also known as", ", ".join((data.get("also_known_as") or [])[:3])),
    ]

    parts: list[Any] = []
    poster = image(data.get("profile_path"), "w342")
    if poster:
        parts.append(
            discord.ui.Section(
                discord.ui.TextDisplay(header), accessory=discord.ui.Thumbnail(poster)
            )
        )
    else:
        parts.append(discord.ui.TextDisplay(header))

    parts.append(
        discord.ui.TextDisplay(
            shorten(data.get("biography") or "", 650) or "*No biography available.*"
        )
    )
    details = "\n".join(f"{e} **{label}:** {value}" for e, label, value in rows if value)
    if details:
        parts.append(discord.ui.Separator())
        parts.append(discord.ui.TextDisplay(details))
    if titles := known_for(data):
        parts.append(discord.ui.Separator())
        parts.append(discord.ui.TextDisplay(f"**🎬 Known for**\n{titles}"))

    links = [
        discord.ui.Button(
            style=discord.ButtonStyle.link,
            label="TMDB",
            emoji="🎬",
            url=f"https://www.themoviedb.org/person/{data['id']}",
        )
    ]
    if imdb := (data.get("external_ids") or {}).get("imdb_id"):
        links.append(
            discord.ui.Button(
                style=discord.ButtonStyle.link,
                label="IMDb",
                emoji="⭐",
                url=f"https://www.imdb.com/name/{imdb}",
            )
        )
    homepage = data.get("homepage") or ""
    if homepage.startswith(("http://", "https://")):
        links.append(
            discord.ui.Button(
                style=discord.ButtonStyle.link, label="Website", emoji="🌐", url=homepage
            )
        )
    parts.append(discord.ui.ActionRow(*links))
    return parts
