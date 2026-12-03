"""The library as plugins read it (context.Library): plain data, in the shapes the apps get.

Built from the database alone, so the job process (runner.py) can use it too; the app adds
people's playlist summaries (which need its own code) by passing `summary`.
"""

from __future__ import annotations

from typing import Callable


class DbLibrary:
    def __init__(self, db, track_select: str, track_order: str, track_json: Callable, album_json: Callable,
                 artist_of: Callable[[list], list[dict]], summary: Callable | None = None):
        self.db = db
        self.TRACK_SELECT, self.TRACK_ORDER = track_select, track_order
        self.track_json, self.album_json = track_json, album_json
        self.artist_of = artist_of          # album rows → [{"name", "albums", "tracks", "coverAlbumId", "cover"}]
        self.summary = summary              # (user_id, playlist_id) → summary, or None

    def song(self, song_id) -> dict | None:
        if not isinstance(song_id, int):
            return None
        with self.db() as conn:
            r = conn.execute(f"{self.TRACK_SELECT} WHERE t.id = ?", (song_id,)).fetchone()
        return self.track_json(r) if r else None

    def songs(self, artist: str | None = None, album_id: int | None = None, genre: str | None = None,
              not_played_by: int | None = None, since: float | None = None, limit: int = 1000) -> list[dict]:
        where, args = [], []
        if artist:
            where.append("(t.artist = ? COLLATE NOCASE OR a.artist = ? COLLATE NOCASE)")
            args += [artist, artist]
        if album_id is not None:
            where.append("a.id = ?")
            args.append(album_id)
        if genre:
            where.append("t.genre LIKE ?")
            args.append(f"%{genre}%")
        if not_played_by is not None:
            # Private-session plays left out: any plugin may ask this about anyone.
            where.append("t.id NOT IN (SELECT track_id FROM plays WHERE user_id = ? AND played_at > ? AND private = 0)")
            args += [not_played_by, since or 0]
        sql = f"{self.TRACK_SELECT}{' WHERE ' + ' AND '.join(where) if where else ''} ORDER BY t.id LIMIT ?"
        with self.db() as conn:
            return [self.track_json(r) for r in conn.execute(sql, (*args, max(1, min(int(limit), 20000))))]

    def albums(self) -> list[dict]:
        with self.db() as conn:
            return [self.album_json(r) for r in conn.execute("SELECT * FROM albums ORDER BY artist COLLATE NOCASE, year")]

    def album(self, album_id, tracks: bool = True) -> dict | None:
        if not isinstance(album_id, int):
            return None
        with self.db() as conn:
            r = conn.execute("SELECT * FROM albums WHERE id = ?", (album_id,)).fetchone()
            if not r:
                return None
            out = self.album_json(r)
            if tracks:
                out["tracks"] = [self.track_json(t) for t in conn.execute(f"{self.TRACK_SELECT} WHERE a.id = ? {self.TRACK_ORDER}", (album_id,))]
        return out

    def artist(self, name) -> dict | None:
        if not isinstance(name, str) or not name.strip():
            return None
        with self.db() as conn:
            rows = conn.execute("SELECT id, artist, year, track_count, cover_src FROM albums").fetchall()
        want = name.strip().casefold()
        return next((a for a in self.artist_of(rows) if a["name"].casefold() == want), None)

    def search(self, words: str) -> dict:
        like = f"%{str(words).strip()}%"
        with self.db() as conn:
            songs = [self.track_json(r) for r in conn.execute(
                f"{self.TRACK_SELECT} WHERE t.title LIKE ? OR t.artist LIKE ? OR a.title LIKE ? LIMIT 50", (like, like, like))]
            albums = [self.album_json(r) for r in conn.execute("SELECT * FROM albums WHERE title LIKE ? OR artist LIKE ? LIMIT 24", (like, like))]
        return {"songs": songs, "albums": albums}

    def plays(self, user_id: int, since: float | None = None, limit: int = 1000) -> list[dict]:
        with self.db() as conn:
            rows = conn.execute(f"SELECT p.played_at AS played, x.* FROM plays p JOIN ({self.TRACK_SELECT}) x ON x.id = p.track_id "
                                "WHERE p.user_id = ? AND p.played_at > ? AND p.private = 0 ORDER BY p.played_at DESC LIMIT ?",
                                (user_id, since or 0, max(1, min(int(limit), 20000)))).fetchall()
        return [{"song": self.track_json(r), "at": r["played"]} for r in rows]

    def likes(self, user_id: int) -> list[dict]:
        with self.db() as conn:
            return [self.track_json(r) for r in conn.execute(
                f"{self.TRACK_SELECT} JOIN likes l ON l.track_id = t.id WHERE l.user_id = ? ORDER BY l.liked_at DESC", (user_id,))]

    def playlists(self, user_id: int) -> list[dict]:
        with self.db() as conn:
            rows = conn.execute("SELECT p.id, p.name, (SELECT COUNT(*) FROM playlist_tracks e WHERE e.playlist_id = p.id) AS n "
                                "FROM playlists p WHERE p.user_id = ? ORDER BY p.updated_at DESC", (user_id,)).fetchall()
        if self.summary:
            return [s for s in (self.summary(user_id, r["id"]) for r in rows) if s]
        return [{"id": r["id"], "name": r["name"], "trackCount": r["n"]} for r in rows]

    def playlist_for(self, user_id: int, pid) -> dict | None:
        """A playlist this person may see (theirs, or public)."""
        if not isinstance(pid, int):
            return None
        with self.db() as conn:
            p = conn.execute("SELECT id, name, user_id, shared FROM playlists WHERE id = ?", (pid,)).fetchone()
        if not p or not (p["user_id"] == user_id or p["shared"] >= 1):
            return None
        return self.summary(user_id, pid) if self.summary else {"id": p["id"], "name": p["name"]}
