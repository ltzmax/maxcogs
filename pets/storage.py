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

import asyncio
import json
import sqlite3
import threading
from pathlib import Path

from .perks import blank_extra


TABLES = """
CREATE TABLE IF NOT EXISTS pets (
    user_id    INTEGER PRIMARY KEY,
    species    TEXT    NOT NULL,
    name       TEXT    NOT NULL,
    alive      INTEGER NOT NULL DEFAULT 1,
    born       REAL    NOT NULL,
    updated    REAL    NOT NULL,
    hunger     REAL    NOT NULL,
    thirst     REAL    NOT NULL,
    hygiene    REAL    NOT NULL,
    happiness  REAL    NOT NULL,
    xp         INTEGER NOT NULL DEFAULT 0,
    level      INTEGER NOT NULL DEFAULT 1,
    died       REAL,
    zero_since TEXT    NOT NULL DEFAULT '{}',
    cooldowns  TEXT    NOT NULL DEFAULT '{}',
    deadline   REAL,
    sick_at    REAL,
    warned     INTEGER NOT NULL DEFAULT 0,
    extra      TEXT    NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS inventory (
    user_id INTEGER NOT NULL,
    item    TEXT    NOT NULL,
    qty     INTEGER NOT NULL DEFAULT 0 CHECK (qty >= 0),
    PRIMARY KEY (user_id, item)
);

CREATE TABLE IF NOT EXISTS graveyard (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    name    TEXT    NOT NULL,
    species TEXT    NOT NULL,
    level   INTEGER NOT NULL,
    born    REAL    NOT NULL,
    died    REAL    NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    user_id   INTEGER PRIMARY KEY,
    reminders INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS counters (
    key TEXT PRIMARY KEY,
    n   INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS daily (
    user_id INTEGER PRIMARY KEY,
    day     INTEGER NOT NULL,
    streak  INTEGER NOT NULL
);
"""

NEW_COLUMNS = (
    ("sick_at", "REAL"),
    ("warned", "INTEGER NOT NULL DEFAULT 0"),
    ("extra", "TEXT NOT NULL DEFAULT '{}'"),
)

INDEXES = """
CREATE INDEX IF NOT EXISTS pets_deadline ON pets (deadline) WHERE alive = 1;
CREATE INDEX IF NOT EXISTS pets_sick_at ON pets (sick_at) WHERE alive = 1;
CREATE INDEX IF NOT EXISTS graveyard_user ON graveyard (user_id);
"""

PET_FIELDS = (
    "species",
    "name",
    "alive",
    "born",
    "updated",
    "hunger",
    "thirst",
    "hygiene",
    "happiness",
    "xp",
    "level",
    "died",
    "warned",
)

ORDERS = {"level": "level DESC, xp DESC", "age": "born ASC"}


class Storage:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._db: sqlite3.Connection | None = None
        self._lock = threading.Lock()

    async def start(self) -> None:
        await asyncio.to_thread(self._open)

    def _open(self) -> None:
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA synchronous = NORMAL")
        self._db.executescript(TABLES)
        have = {row[1] for row in self._db.execute("PRAGMA table_info(pets)")}
        for name, definition in NEW_COLUMNS:
            if name not in have:
                self._db.execute(f"ALTER TABLE pets ADD COLUMN {name} {definition}")
        self._db.executescript(INDEXES)
        self._db.commit()

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    async def _run(self, fn, *args):
        def call():
            with self._lock:
                return fn(*args)

        return await asyncio.to_thread(call)

    async def get_pet(self, user_id: int) -> dict | None:
        return await self._run(self._get_pet, user_id)

    def _get_pet(self, user_id: int) -> dict | None:
        row = self._db.execute("SELECT * FROM pets WHERE user_id = ?", (user_id,)).fetchone()
        if row is None:
            return None
        pet = {k: row[k] for k in PET_FIELDS}
        pet["alive"] = bool(pet["alive"])
        pet["warned"] = pet["warned"] or 0
        pet["zero_since"] = json.loads(row["zero_since"])
        pet["cooldowns"] = json.loads(row["cooldowns"])
        pet["extra"] = {**blank_extra(), **json.loads(row["extra"] or "{}")}
        if pet["died"] is None:
            del pet["died"]
        return pet

    async def save_pet(
        self, user_id: int, pet: dict, sick_at: float | None = None, deadline: float | None = None
    ) -> None:
        await self._run(self._save_pet, user_id, pet, sick_at, deadline)

    def _save_pet(
        self, user_id: int, pet: dict, sick_at: float | None, deadline: float | None
    ) -> None:
        pet.setdefault("warned", 0)
        values = [pet.get(k) for k in PET_FIELDS]
        values[PET_FIELDS.index("alive")] = int(bool(pet["alive"]))
        cols = ", ".join(PET_FIELDS)
        marks = ", ".join("?" * (len(PET_FIELDS) + 6))
        with self._db:
            self._db.execute(
                f"INSERT OR REPLACE INTO pets "
                f"(user_id, {cols}, zero_since, cooldowns, extra, deadline, sick_at) "
                f"VALUES ({marks})",
                (
                    user_id,
                    *values,
                    json.dumps(pet["zero_since"]),
                    json.dumps(pet["cooldowns"]),
                    json.dumps(pet.get("extra") or blank_extra()),
                    deadline if pet["alive"] else None,
                    sick_at if pet["alive"] else None,
                ),
            )

    async def delete_pet(self, user_id: int) -> None:
        await self._run(self._exec, "DELETE FROM pets WHERE user_id = ?", (user_id,))

    async def unscheduled(self) -> list[tuple[int, dict]]:
        ids = await self._run(
            self._all, "SELECT user_id FROM pets WHERE alive = 1 AND sick_at IS NULL"
        )
        return [(r["user_id"], await self.get_pet(r["user_id"])) for r in ids]

    async def set_schedule(self, user_id: int, sick_at: float, deadline: float) -> None:
        await self._run(
            self._exec,
            "UPDATE pets SET sick_at = ?, deadline = ? WHERE user_id = ? AND alive = 1",
            (sick_at, deadline, user_id),
        )

    async def due_reminders(self, now: float, final: float) -> list[int]:
        rows = await self._run(
            self._all,
            "SELECT p.user_id FROM pets p JOIN settings s ON s.user_id = p.user_id "
            "WHERE s.reminders = 1 AND p.alive = 1 AND "
            "((p.warned < 1 AND p.sick_at <= ?) OR (p.warned < 2 AND p.deadline - ? <= ?))",
            (now, final, now),
        )
        return [r["user_id"] for r in rows]

    async def get_reminders(self, user_id: int) -> bool:
        rows = await self._run(
            self._all, "SELECT reminders FROM settings WHERE user_id = ?", (user_id,)
        )
        return bool(rows and rows[0]["reminders"])

    async def set_reminders(self, user_id: int, on: bool) -> None:
        await self._run(
            self._exec,
            "INSERT INTO settings (user_id, reminders) VALUES (?, ?) "
            "ON CONFLICT (user_id) DO UPDATE SET reminders = excluded.reminders",
            (user_id, int(on)),
        )

    async def inventory(self, user_id: int) -> dict[str, int]:
        rows = await self._run(
            self._all, "SELECT item, qty FROM inventory WHERE user_id = ?", (user_id,)
        )
        return {r["item"]: r["qty"] for r in rows}

    async def take_item(self, user_id: int, item: str) -> bool:
        return await self._run(self._take_item, user_id, item)

    def _take_item(self, user_id: int, item: str) -> bool:
        with self._db:
            cur = self._db.execute(
                "UPDATE inventory SET qty = qty - 1 WHERE user_id = ? AND item = ? AND qty >= 1",
                (user_id, item),
            )
        return cur.rowcount == 1

    async def convert_item(self, user_id: int, old: str, new: str) -> None:
        await self._run(self._convert_item, user_id, old, new)

    def _convert_item(self, user_id: int, old: str, new: str) -> None:
        with self._db:
            self._db.execute(
                "INSERT INTO inventory (user_id, item, qty) "
                "SELECT user_id, ?, qty FROM inventory WHERE user_id = ? AND item = ? AND qty > 0 "
                "ON CONFLICT (user_id, item) DO UPDATE SET qty = qty + excluded.qty",
                (new, user_id, old),
            )
            self._db.execute(
                "DELETE FROM inventory WHERE user_id = ? AND item = ?", (user_id, old)
            )

    async def add_items(self, user_id: int, amounts: dict[str, int]) -> None:
        await self._run(self._add_items, user_id, amounts)

    def _add_items(self, user_id: int, amounts: dict[str, int]) -> None:
        with self._db:
            for item, n in amounts.items():
                self._db.execute(
                    "INSERT INTO inventory (user_id, item, qty) VALUES (?, ?, ?) "
                    "ON CONFLICT (user_id, item) DO UPDATE SET qty = qty + excluded.qty",
                    (user_id, item, n),
                )

    async def add_grave(self, user_id: int, entry: dict, keep: int) -> None:
        await self._run(self._add_grave, user_id, entry, keep)

    def _add_grave(self, user_id: int, e: dict, keep: int) -> None:
        with self._db:
            self._db.execute(
                "INSERT INTO graveyard (user_id, name, species, level, born, died) VALUES (?, ?, ?, ?, ?, ?)",
                (user_id, e["name"], e["species"], e["level"], e["born"], e["died"]),
            )
            self._db.execute(
                "DELETE FROM graveyard WHERE user_id = ? AND id NOT IN "
                "(SELECT id FROM graveyard WHERE user_id = ? ORDER BY id DESC LIMIT ?)",
                (user_id, user_id, keep),
            )

    async def graveyard(self, user_id: int) -> list[dict]:
        rows = await self._run(
            self._all,
            "SELECT name, species, level, born, died FROM graveyard WHERE user_id = ? ORDER BY id",
            (user_id,),
        )
        return [dict(r) for r in rows]

    async def bump(self, key: str, n: int = 1) -> None:
        await self._run(
            self._exec,
            "INSERT INTO counters (key, n) VALUES (?, ?) "
            "ON CONFLICT (key) DO UPDATE SET n = n + excluded.n",
            (key, n),
        )

    async def get_daily(self, user_id: int) -> tuple[int, int]:
        rows = await self._run(
            self._all, "SELECT day, streak FROM daily WHERE user_id = ?", (user_id,)
        )
        return (rows[0]["day"], rows[0]["streak"]) if rows else (0, 0)

    async def set_daily(self, user_id: int, day: int, streak: int) -> None:
        await self._run(
            self._exec,
            "INSERT INTO daily (user_id, day, streak) VALUES (?, ?, ?) "
            "ON CONFLICT (user_id) DO UPDATE SET day = excluded.day, streak = excluded.streak",
            (user_id, day, streak),
        )

    async def top(self, order: str, limit: int) -> list[dict]:
        rows = await self._run(
            self._all,
            "SELECT user_id, name, species, level, xp, born FROM pets "
            f"WHERE alive = 1 ORDER BY {ORDERS[order]} LIMIT ?",
            (limit,),
        )
        return [dict(r) for r in rows]

    async def stats(self) -> dict:
        return await self._run(self._stats)

    def _stats(self) -> dict:
        db = self._db
        totals = db.execute(
            "SELECT COUNT(*) AS total, "
            "COALESCE(SUM(alive = 1), 0) AS alive, "
            "COALESCE(SUM(alive = 0), 0) AS dead, "
            "COALESCE(SUM(alive = 1 AND zero_since != '{}'), 0) AS sick, "
            "AVG(CASE WHEN alive = 1 THEN level END) AS level, "
            "AVG(CASE WHEN alive = 1 THEN hunger END) AS hunger, "
            "AVG(CASE WHEN alive = 1 THEN thirst END) AS thirst, "
            "AVG(CASE WHEN alive = 1 THEN hygiene END) AS hygiene, "
            "AVG(CASE WHEN alive = 1 THEN happiness END) AS happiness "
            "FROM pets"
        ).fetchone()
        species = db.execute(
            "SELECT species, COALESCE(SUM(alive = 1), 0) AS alive, "
            "COALESCE(SUM(alive = 0), 0) AS dead FROM pets "
            "GROUP BY species ORDER BY alive DESC, species"
        ).fetchall()
        best = db.execute(
            "SELECT name, species, level FROM pets WHERE alive = 1 "
            "ORDER BY level DESC, xp DESC LIMIT 1"
        ).fetchone()
        items = db.execute(
            "SELECT COALESCE(SUM(qty), 0) FROM inventory WHERE substr(item, 1, 4) != 'acc_'"
        ).fetchone()[0]
        graves = db.execute("SELECT COUNT(*) FROM graveyard").fetchone()[0]
        reminders = db.execute("SELECT COUNT(*) FROM settings WHERE reminders = 1").fetchone()[0]
        counters = {r["key"]: r["n"] for r in db.execute("SELECT key, n FROM counters")}
        return {
            "totals": dict(totals),
            "species": [dict(r) for r in species],
            "best": dict(best) if best else None,
            "items": items,
            "graves": graves,
            "reminders": reminders,
            "counters": counters,
        }

    async def import_user(
        self, user_id: int, pet: dict | None, inventory: dict, graveyard: list
    ) -> None:
        await self._run(self._import_user, user_id, pet, inventory, graveyard)

    def _import_user(self, user_id, pet, inventory, graveyard) -> None:
        if pet and self._get_pet(user_id) is None:
            self._save_pet(user_id, pet, None, None)
        if inventory:
            self._add_items(user_id, {k: int(v) for k, v in inventory.items() if int(v) > 0})
        for g in graveyard or []:
            if {"name", "species", "level", "born", "died"} <= g.keys():
                self._add_grave(user_id, g, 10)

    async def delete_user(self, user_id: int) -> None:
        await self._run(self._delete_user, user_id)

    def _delete_user(self, user_id: int) -> None:
        with self._db:
            for table in ("pets", "inventory", "graveyard", "settings", "daily"):
                self._db.execute(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))

    def _exec(self, sql: str, params: tuple = ()) -> None:
        with self._db:
            self._db.execute(sql, params)

    def _all(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        return self._db.execute(sql, params).fetchall()
