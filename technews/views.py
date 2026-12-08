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

import discord

from .feed import Article


class NewsLayout(discord.ui.LayoutView):
    def __init__(self, article: Article, image: str | None = None) -> None:
        super().__init__(timeout=None)
        title = discord.utils.escape_markdown(discord.utils.escape_mentions(article.title))
        container = discord.ui.Container(accent_color=discord.Color.from_rgb(0, 120, 215))
        container.add_item(discord.ui.TextDisplay(f"**{title}**"))
        if article.summary:
            summary = discord.utils.escape_markdown(discord.utils.escape_mentions(article.summary))
            container.add_item(discord.ui.TextDisplay(summary))
        if image:
            gallery = discord.ui.MediaGallery()
            gallery.add_item(media=image, description="Article preview image")
            container.add_item(gallery)
        container.add_item(
            discord.ui.ActionRow(
                discord.ui.Button(
                    style=discord.ButtonStyle.link,
                    label="Read Full Article",
                    url=article.link,
                    emoji="🔗",
                )
            )
        )
        container.add_item(discord.ui.Separator())
        stamp = f" • <t:{int(article.published)}:R>" if article.published else ""
        container.add_item(discord.ui.TextDisplay(f"-# From Wccftech{stamp}"))
        self.add_item(container)
