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

from typing import NamedTuple


class Studio(NamedTuple):
    id: str
    name: str


STUDIOS: dict[str, Studio] = {
    "marvel": Studio("UCvC4D8onUfXzvjTOM-dBfEA", "Marvel Entertainment"),
    "dc": Studio("UCiifkYAs_bq1pt_zbNAzYGg", "DC"),
    "pixar": Studio("UC_IRYSp4auq7hKLvziWVH6w", "Pixar"),
    "disney": Studio("UC_5niPa-d35gg88HaS7RrIw", "Disney"),
    "disneyplus": Studio("UCIrgJInjLS2BhlHOMDW7v0g", "Disney+"),
    "illumination": Studio("UCq7OHvWO6Z3u-LztFdrcU-g", "Illumination"),
    "warnerbros": Studio("UCjmJDM5pRKbUlVIzDYYWb6g", "Warner Bros. Pictures"),
    "sony": Studio("UCz97F7dMxBNOfGYu3rx8aCw", "Sony Pictures Entertainment"),
    "sonyanimation": Studio("UCnLuLSV-Oi0ctqjxGgxFlmg", "Sony Pictures Animation"),
    "universal": Studio("UCq0OueAsdxH6b8nyAspwViw", "Universal Pictures"),
    "paramount": Studio("UCF9imwPMSGz4Vq1NiTWCC7g", "Paramount Pictures"),
    "paramountmovies": Studio("UC9YHyj7QSkkSg2pjQ7M8Khg", "Paramount Movies"),
    "20thcentury": Studio("UC2-BeLxzUBSs0uSrmzWhJuQ", "20th Century Studios"),
    "lionsgate": Studio("UCJ6nMHaJPZvsJ-HmUmj1SeA", "Lionsgate Movies"),
    "a24": Studio("UCuPivVjnfNo4mb3Oog_frZg", "A24"),
    "hbomax": Studio("UCx-KWLTKlB83hDI6UKECtJQ", "HBO Max"),
    "netflix": Studio("UCWOA1ZGywLbqmigxE4Qlvuw", "Netflix"),
    "appletv": Studio("UC1Myj674wRVXB9I4c6Hm5zA", "Apple TV"),
    "amazon": Studio("UCQJWtTnAHhEG5w4uN0udnUQ", "Amazon Prime Video"),
    "mgm": Studio("UCf5CjDJvsFvtVIhkfmKAwAA", "Metro-Goldwyn-Mayer"),
    "crunchyroll": Studio("UC6pGDc4bFGD1_36IKv3FnYg", "Crunchyroll"),
    "voltage": Studio("UC9S7BBUoWErI-50YI2ASoiw", "Voltage Pictures"),
    "kinocheck": Studio("UCLRlryMfL8ffxzrtqv0_k_w", "KinoCheck"),
    "vertical": Studio("UCpR3kmSyTYszJHWEcmpcnFQ", "Vertical Entertainment"),
    "igntrailer": Studio("UCWJ5MfdQZ6jXbF5gYuSAf5Q", "IGN Movie Trailers"),
}
