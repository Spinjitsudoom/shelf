"""What a plugin may do right now: what it asks for (plugin.toml) against what was approved."""

from __future__ import annotations

from . import LEGACY_PERMISSIONS, PERMISSIONS


def effective(manifest, state, plugin_id: str, user_id: int | None) -> frozenset[str]:
    """The permissions in force. user_id None is a server part, which uses the server's grant (row 0)."""
    wants = manifest.wants
    if manifest.legacy:
        return wants
    row = 0 if user_id is None else user_id
    granted = state.granted(plugin_id, row)
    if granted is not None:
        return wants & granted
    # No row: only a turn-on from before permissions existed. Keep what it had, never anything newer.
    on = state.server(plugin_id)[0] if user_id is None else state.person(plugin_id, user_id)[0]
    return wants & frozenset(LEGACY_PERMISSIONS) if on else frozenset()


def missing(manifest, state, plugin_id: str, user_id: int | None) -> list[str]:
    """What it asks for that isn't approved, in PERMISSIONS order."""
    have = effective(manifest, state, plugin_id, user_id)
    return [p for p in PERMISSIONS if p in manifest.wants and p not in have]
