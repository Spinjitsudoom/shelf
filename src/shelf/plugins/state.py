"""What Shelf remembers about plugins, in the database: whether each is on for the server (and why
it was switched off, if Shelf did that), the server's settings for it, each person's on/off and
settings, the plugin's own storage (per person, or shared: user 0) and its log."""

from __future__ import annotations

import json
import time
from typing import Iterable

LOG_KEEP = 500


class State:
    def __init__(self, db):
        self.db = db  # a function returning a connection context (db.session)

    # ---- the server's ----

    def server(self, plugin: str) -> tuple[bool, dict, str | None]:
        with self.db() as conn:
            r = conn.execute("SELECT enabled, settings, off_reason FROM plugin_server WHERE plugin = ?", (plugin,)).fetchone()
        return (bool(r["enabled"]), json.loads(r["settings"]), r["off_reason"]) if r else (False, {}, None)

    def set_server(self, plugin: str, on: bool | None = None, settings: dict | None = None, off_reason: str | None = None) -> None:
        """Change what's given. Turning it on clears the reason it was switched off."""
        was_on, was_settings, was_reason = self.server(plugin)
        on = was_on if on is None else on
        reason = None if on else (off_reason if off_reason is not None else was_reason)
        with self.db() as conn:
            conn.execute("INSERT INTO plugin_server(plugin, enabled, settings, off_reason) VALUES (?, ?, ?, ?) "
                         "ON CONFLICT(plugin) DO UPDATE SET enabled = excluded.enabled, settings = excluded.settings, off_reason = excluded.off_reason",
                         (plugin, int(on), json.dumps(was_settings if settings is None else settings), reason))

    # ---- each person's ----

    def person(self, plugin: str, user_id: int) -> tuple[bool, dict]:
        with self.db() as conn:
            r = conn.execute("SELECT enabled, settings FROM plugin_users WHERE plugin = ? AND user_id = ?", (plugin, user_id)).fetchone()
        return (bool(r["enabled"]), json.loads(r["settings"])) if r else (False, {})

    def set_person(self, plugin: str, user_id: int, on: bool | None = None, settings: dict | None = None) -> None:
        was_on, was_settings = self.person(plugin, user_id)
        with self.db() as conn:
            conn.execute("INSERT INTO plugin_users(plugin, user_id, enabled, settings) VALUES (?, ?, ?, ?) "
                         "ON CONFLICT(plugin, user_id) DO UPDATE SET enabled = excluded.enabled, settings = excluded.settings",
                         (plugin, user_id, int(was_on if on is None else on), json.dumps(was_settings if settings is None else settings)))

    def people_on(self, plugin: str) -> list[int]:
        with self.db() as conn:
            return [r[0] for r in conn.execute("SELECT user_id FROM plugin_users WHERE plugin = ? AND enabled = 1 ORDER BY user_id", (plugin,))]

    # ---- what was approved ----

    def granted(self, plugin: str, user_id: int) -> frozenset[str] | None:
        """The permissions approved (user 0: by the server), or None if nothing was ever recorded."""
        with self.db() as conn:
            r = conn.execute("SELECT perms FROM plugin_grants WHERE plugin = ? AND user_id = ?", (plugin, user_id)).fetchone()
        return frozenset(json.loads(r["perms"])) if r else None

    def grant(self, plugin: str, user_id: int, perms: Iterable[str]) -> None:
        """Record what was approved, replacing what was stored."""
        with self.db() as conn:
            conn.execute("INSERT INTO plugin_grants(plugin, user_id, perms) VALUES (?, ?, ?) "
                         "ON CONFLICT(plugin, user_id) DO UPDATE SET perms = excluded.perms",
                         (plugin, user_id, json.dumps(sorted(set(perms)))))

    # ---- the plugin's own storage ----

    def store_get(self, plugin: str, user_id: int, key: str, default=None):
        with self.db() as conn:
            r = conn.execute("SELECT value FROM plugin_store WHERE plugin = ? AND user_id = ? AND key = ?", (plugin, user_id, key)).fetchone()
        return json.loads(r[0]) if r else default

    def store_set(self, plugin: str, user_id: int, key: str, value) -> None:
        with self.db() as conn:
            conn.execute("INSERT INTO plugin_store(plugin, user_id, key, value, updated) VALUES (?, ?, ?, ?, ?) "
                         "ON CONFLICT(plugin, user_id, key) DO UPDATE SET value = excluded.value, updated = excluded.updated",
                         (plugin, user_id, str(key), json.dumps(value), time.time()))

    def store_delete(self, plugin: str, user_id: int, key: str) -> None:
        with self.db() as conn:
            conn.execute("DELETE FROM plugin_store WHERE plugin = ? AND user_id = ? AND key = ?", (plugin, user_id, key))

    def store_keys(self, plugin: str, user_id: int) -> list[str]:
        with self.db() as conn:
            return [r[0] for r in conn.execute("SELECT key FROM plugin_store WHERE plugin = ? AND user_id = ? ORDER BY key", (plugin, user_id))]

    def store_delete_older_than(self, plugin: str, user_id: int, days: float) -> int:
        with self.db() as conn:
            return conn.execute("DELETE FROM plugin_store WHERE plugin = ? AND user_id = ? AND updated < ?",
                                (plugin, user_id, time.time() - days * 86400)).rowcount

    def hidden(self, user_id: int) -> set[tuple[str, str]]:
        """The (plugin, kind) panels this person hid."""
        with self.db() as conn:
            return {(r[0], r[1]) for r in conn.execute("SELECT plugin, kind FROM plugin_hidden WHERE user_id = ?", (user_id,))}

    def hide(self, user_id: int, plugin: str, kind: str, hidden: bool) -> None:
        with self.db() as conn:
            if hidden:
                conn.execute("INSERT OR IGNORE INTO plugin_hidden(user_id, plugin, kind) VALUES (?, ?, ?)", (user_id, plugin, kind))
            else:
                conn.execute("DELETE FROM plugin_hidden WHERE user_id = ? AND plugin = ? AND kind = ?", (user_id, plugin, kind))

    def forget(self, plugin: str) -> None:
        """Everything about a plugin: when it's removed with its data."""
        with self.db() as conn:
            for table in ("plugin_server", "plugin_users", "plugin_store", "plugin_log", "plugin_grants", "plugin_hidden"):
                conn.execute(f"DELETE FROM {table} WHERE plugin = ?", (plugin,))

    # ---- its log ----

    def log(self, plugin: str, level: str, message: str) -> None:
        with self.db() as conn:
            conn.execute("INSERT INTO plugin_log(plugin, at, level, message) VALUES (?, ?, ?, ?)", (plugin, time.time(), level, str(message)[:4000]))
            conn.execute("DELETE FROM plugin_log WHERE plugin = ? AND id NOT IN "
                         "(SELECT id FROM plugin_log WHERE plugin = ? ORDER BY id DESC LIMIT ?)", (plugin, plugin, LOG_KEEP))

    def logs(self, plugin: str, limit: int = 100) -> list[dict]:
        with self.db() as conn:
            return [{"at": r["at"], "level": r["level"], "message": r["message"]} for r in conn.execute(
                "SELECT at, level, message FROM plugin_log WHERE plugin = ? ORDER BY id DESC LIMIT ?", (plugin, limit))]
