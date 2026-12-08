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

from dataclasses import dataclass


EMOJI: dict[str, str] = {}


@dataclass(frozen=True)
class Species:
    key: str
    name: str
    icon: str
    price: int
    hunger: float
    thirst: float
    hygiene: float
    grace: int
    blurb: str
    home: str
    food_price: int = 20

    @property
    def emoji(self) -> str:
        return EMOJI.get(self.key, self.icon)

    @property
    def food(self) -> str:
        return f"{self.key}_food"


SPECIES: dict[str, Species] = {
    s.key: s
    for s in (
        Species("dog", "Dog", "🐶", 1500, 5.0, 6.0, 2.5, 36,
                "Loyal and needy. Loves the park, hates being forgotten.", "park", food_price=25),
        Species("cat", "Cat", "🐱", 1200, 4.0, 5.0, 1.0, 36,
                "Independent. Keeps itself clean and goes out on its own.", "roams", food_price=20),
        Species("rabbit", "Rabbit", "🐰", 800, 4.5, 5.5, 2.0, 36,
                "Gentle and cheap to keep. Drinks a lot.", "indoor", food_price=15),
        Species("hamster", "Hamster", "🐹", 400, 3.5, 4.5, 2.0, 36,
                "A tiny starter pet that runs on its wheel all night.", "indoor", food_price=10),
        Species("parrot", "Parrot", "🦜", 2500, 3.0, 3.5, 1.5, 48,
                "Clever and loud. Gets lonely if you stay away.", "indoor", food_price=30),
        Species("lizard", "Lizard", "🦎", 1000, 2.5, 3.0, 1.0, 48,
                "Quiet and low maintenance. Needs a warm tank.", "indoor", food_price=15),
        Species("bird", "Bird", "🐦", 2000, 3.5, 4.0, 1.5, 48,
                "Colorful and cheerful. Needs a clean cage.", "indoor", food_price=10),
        Species("fish", "Fish", "🐟", 300, 2.0, 3.0, 1.0, 24,
                "Quiet and low maintenance. Needs a clean tank.", "indoor", food_price=10),
        Species("turtle", "Turtle", "🐢", 1800, 1.5, 2.0, 1.0, 60,
                "Slow and steady. Can go long between meals.", "indoor", food_price=20),
        Species("snake", "Snake", "🐍", 3000, 1.2, 1.8, 0.8, 72,
                "Rarely hungry, but the meals cost more.", "indoor", food_price=30),
        Species("spider", "Spider", "🕷️", 1000, 1.0, 1.5, 0.5, 72,
                "Quiet, low maintenance and a little creepy.", "indoor", food_price=25),
    )
}

DEFAULT = next(iter(SPECIES.values()))
