"""SQLite storage. One connection per call site; WAL lets the scanner write while requests read."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks (
    id           INTEGER PRIMARY KEY,
    path         TEXT NOT NULL UNIQUE,
    mtime        REAL NOT NULL,
    size         INTEGER NOT NULL,
    title        TEXT NOT NULL,
    artist       TEXT NOT NULL,
    album_artist TEXT,
    album        TEXT NOT NULL,
    album_key    TEXT NOT NULL,
    track_no     INTEGER,
    disc_no      INTEGER,
    year         INTEGER,
    genre        TEXT,
    duration     REAL NOT NULL DEFAULT 0,
    codec        TEXT,
    mime         TEXT,
    bitrate      INTEGER,
    sample_rate  INTEGER,
    bits         INTEGER,
    lufs         REAL,
    peak         REAL,
    loud_checked INTEGER NOT NULL DEFAULT 0,
    has_art      INTEGER NOT NULL DEFAULT 0,
    added_at     REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS tracks_album_key ON tracks(album_key);

-- Each song's audio fingerprint (~2 KB), for finding the same recording twice (fingerprint.py).
-- Kept out of tracks, so reading every song doesn't read these too.
CREATE TABLE IF NOT EXISTS fingerprints (
    track_id INTEGER PRIMARY KEY REFERENCES tracks(id) ON DELETE CASCADE,
    fp       BLOB NOT NULL
);

CREATE TABLE IF NOT EXISTS albums (
    id          INTEGER PRIMARY KEY,
    key         TEXT NOT NULL UNIQUE,
    title       TEXT NOT NULL,
    artist      TEXT NOT NULL,
    year        INTEGER,
    genre       TEXT,
    track_count INTEGER NOT NULL,
    duration    REAL NOT NULL,
    cover_src   TEXT,
    color       TEXT,
    added_at    REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS albums_artist ON albums(artist COLLATE NOCASE);

-- One row per listen (counted after half the track or 4 minutes, like scrobbling).
-- Keyed by album_key rather than album id so history survives album rebuilds.
CREATE TABLE IF NOT EXISTS plays (
    id         INTEGER PRIMARY KEY,
    track_id   INTEGER NOT NULL,
    album_key  TEXT NOT NULL,
    played_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS plays_album ON plays(album_key, played_at);
CREATE INDEX IF NOT EXISTS plays_time ON plays(played_at);

-- Lyrics looked up online, keyed by artist/title/album/length so rescans don't lose them.
-- Misses are stored too (found = 0) so songs without lyrics aren't looked up every play.
CREATE TABLE IF NOT EXISTS lyrics_cache (
    key          TEXT PRIMARY KEY,
    fetched_at   REAL NOT NULL,
    found        INTEGER NOT NULL,
    synced       TEXT,
    plain        TEXT,
    instrumental INTEGER NOT NULL DEFAULT 0
);

-- YouTube music video found for a song (video_id NULL: looked, found none).
CREATE TABLE IF NOT EXISTS video_cache (
    key        TEXT PRIMARY KEY,
    fetched_at REAL NOT NULL,
    video_id   TEXT,
    title      TEXT,
    channel    TEXT
);

CREATE TABLE IF NOT EXISTS playlists (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);

-- Songs in a playlist, in order. Entries go when the song's file leaves the library.
CREATE TABLE IF NOT EXISTS playlist_tracks (
    id          INTEGER PRIMARY KEY,
    playlist_id INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    track_id    INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    position    REAL NOT NULL,
    added_at    REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS playlist_tracks_order ON playlist_tracks(playlist_id, position);
CREATE INDEX IF NOT EXISTS playlist_tracks_track ON playlist_tracks(track_id);

-- Things looked up about artists: their Wikipedia summary and their other music videos.
CREATE TABLE IF NOT EXISTS artist_cache (
    key        TEXT NOT NULL,
    kind       TEXT NOT NULL,
    fetched_at REAL NOT NULL,
    data       TEXT,
    PRIMARY KEY (key, kind)
);

-- Favourites (liked songs), per person. A song that leaves the library leaves the list too.
CREATE TABLE IF NOT EXISTS shares (
    token      TEXT PRIMARY KEY,  -- the secret part of the link (/s/<token>)
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,     -- track, album or playlist
    item_id    INTEGER NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL,              -- NULL: never runs out
    opened     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS resume_points (
    user_id    INTEGER NOT NULL,
    track_id   INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    position   REAL NOT NULL,  -- seconds
    comment    TEXT,
    updated_at REAL NOT NULL,
    PRIMARY KEY (user_id, track_id)
);

CREATE TABLE IF NOT EXISTS likes (
    user_id   INTEGER NOT NULL DEFAULT 1,
    track_id  INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    liked_at  REAL NOT NULL,
    PRIMARY KEY (user_id, track_id)
);

-- People who can sign in. Likes, playlists and history belong to one of them (the first
-- account, id 1, keeps whatever was there before accounts existed).
CREATE TABLE IF NOT EXISTS users (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    username    TEXT NOT NULL UNIQUE COLLATE NOCASE,
    pw_hash     TEXT NOT NULL,
    is_admin    INTEGER NOT NULL DEFAULT 0,
    created_at  REAL NOT NULL,
    last_seen   REAL,
    session_ver INTEGER NOT NULL DEFAULT 1
);

-- Listens waiting to be sent to ListenBrainz.
CREATE TABLE IF NOT EXISTS scrobbles (
    id        INTEGER PRIMARY KEY,
    user_id   INTEGER NOT NULL,
    track_id  INTEGER NOT NULL,
    played_at REAL NOT NULL
);

-- What people do with the DJ: skips, "switch it up", thumbs on what the host said.
-- What suggestions learn from: skips, and suggestions taken back out of a playlist (feedback.py).
CREATE TABLE IF NOT EXISTS feedback (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL,
    track_id    INTEGER NOT NULL,
    kind        TEXT NOT NULL,   -- skip, removed
    playlist_id INTEGER,         -- for removed: the playlist it came out of
    at          REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS feedback_user ON feedback(user_id, at);
-- Genre picks: genres someone wants more (lean 1) or less (lean -1) of (picks.py). Neutral: no row.
CREATE TABLE IF NOT EXISTS genre_picks (
    user_id INTEGER NOT NULL,
    genre   TEXT NOT NULL,   -- as genres.norm gives it
    lean    INTEGER NOT NULL,
    at      REAL NOT NULL,
    PRIMARY KEY (user_id, genre)
);
CREATE TABLE IF NOT EXISTS dj_feedback (
    id        INTEGER PRIMARY KEY,
    user_id   INTEGER NOT NULL,
    track_id  INTEGER,
    theme     TEXT,
    kind      TEXT NOT NULL,   -- skip, switch, up, down
    text      TEXT,            -- for up/down: the line
    at        REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS dj_feedback_user ON dj_feedback(user_id, at);

-- Someone else's shared playlist, saved to your library.
-- Plugins (plugins/): whether each is on for the server and its server settings; each
-- person's own on/off and settings; plugins' own storage (user_id 0: shared); their logs.
CREATE TABLE IF NOT EXISTS plugin_server (
    plugin      TEXT PRIMARY KEY,
    enabled     INTEGER NOT NULL DEFAULT 0,
    settings    TEXT NOT NULL DEFAULT '{}',
    off_reason  TEXT
);
CREATE TABLE IF NOT EXISTS plugin_users (
    plugin      TEXT NOT NULL,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    enabled     INTEGER NOT NULL DEFAULT 0,
    settings    TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (plugin, user_id)
);
-- What each person (user_id 0: the server) approved a plugin to do (plugins/grants.py).
CREATE TABLE IF NOT EXISTS plugin_grants (
    plugin      TEXT NOT NULL,
    user_id     INTEGER NOT NULL,
    perms       TEXT NOT NULL DEFAULT '[]',   -- JSON list of permission names
    PRIMARY KEY (plugin, user_id)
);
-- Panels a person hid: one plugin's panels on one kind of screen.
CREATE TABLE IF NOT EXISTS plugin_hidden (
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    plugin      TEXT NOT NULL,
    kind        TEXT NOT NULL,
    PRIMARY KEY (user_id, plugin, kind)
);
CREATE TABLE IF NOT EXISTS plugin_store (
    plugin      TEXT NOT NULL,
    user_id     INTEGER NOT NULL DEFAULT 0,
    key         TEXT NOT NULL,
    value       TEXT NOT NULL,
    updated     REAL NOT NULL,
    PRIMARY KEY (plugin, user_id, key)
);
CREATE TABLE IF NOT EXISTS plugin_log (
    id          INTEGER PRIMARY KEY,
    plugin      TEXT NOT NULL,
    at          REAL NOT NULL,
    level       TEXT NOT NULL,
    message     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS plugin_log_plugin ON plugin_log(plugin, id);

-- Webhooks: where to tell another program what happens (webhooks.py). Admins add them.
CREATE TABLE IF NOT EXISTS webhooks (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    url         TEXT NOT NULL,
    events      TEXT NOT NULL,           -- JSON list: playing, paused, played, library
    secret      TEXT NOT NULL DEFAULT '',
    created_at  REAL NOT NULL,
    last_at     REAL,
    last_status TEXT
);

-- Podcasts (podcasts.py): each show's feed is stored once, followed by any number of people.
-- Internet radio stations, for Subsonic apps (and the Radio row): added by an admin.
CREATE TABLE IF NOT EXISTS radio_stations (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    stream_url TEXT NOT NULL,
    home_url   TEXT,
    added_by   INTEGER,
    added_at   REAL NOT NULL
);

-- The Subsonic chat: a few lines everyone on the server sees (the last thousand are kept).
CREATE TABLE IF NOT EXISTS chat_messages (
    id      INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    message TEXT NOT NULL,
    at      REAL NOT NULL
);

-- API keys: sign-in for apps without a username or password (OpenSubsonic apiKeyAuthentication).
-- Only a hash of each key is kept; the key itself is shown once, when it's made.
CREATE TABLE IF NOT EXISTS api_keys (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    key_hash   TEXT NOT NULL UNIQUE,
    hint       TEXT NOT NULL,             -- the key's last few characters, to tell keys apart
    created_at REAL NOT NULL,
    used_at    REAL
);

CREATE TABLE IF NOT EXISTS podcasts (
    id          INTEGER PRIMARY KEY,
    feed_url    TEXT NOT NULL UNIQUE,
    title       TEXT NOT NULL,
    author      TEXT,
    description TEXT,
    image_url   TEXT,
    link        TEXT,
    added_at    REAL NOT NULL,
    checked_at  REAL,
    error       TEXT              -- why the last check failed, if it did
);

CREATE TABLE IF NOT EXISTS episodes (
    id           INTEGER PRIMARY KEY,
    podcast_id   INTEGER NOT NULL REFERENCES podcasts(id) ON DELETE CASCADE,
    guid         TEXT NOT NULL,
    title        TEXT NOT NULL,
    description  TEXT,
    audio_url    TEXT NOT NULL,
    mime         TEXT,
    size         INTEGER,
    duration     REAL,
    published_at REAL,
    image_url    TEXT,
    UNIQUE (podcast_id, guid)
);
CREATE INDEX IF NOT EXISTS episodes_show ON episodes(podcast_id, published_at);

CREATE TABLE IF NOT EXISTS podcast_subs (
    user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    podcast_id    INTEGER NOT NULL REFERENCES podcasts(id) ON DELETE CASCADE,
    subscribed_at REAL NOT NULL,
    PRIMARY KEY (user_id, podcast_id)
);

-- Where each person is in an episode, and whether they've finished it.
CREATE TABLE IF NOT EXISTS episode_state (
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    episode_id INTEGER NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
    position   REAL NOT NULL DEFAULT 0,
    finished   INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL,
    PRIMARY KEY (user_id, episode_id)
);

-- Your Episodes: episodes someone kept to hear later (or downloaded), newest kept first.
CREATE TABLE IF NOT EXISTS episode_saves (
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    episode_id INTEGER NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
    saved_at   REAL NOT NULL,
    PRIMARY KEY (user_id, episode_id)
);

-- Which Home rows someone opens things from (home.py): rows they use climb, others sink.
CREATE TABLE IF NOT EXISTS home_taps (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    row     TEXT NOT NULL,
    at      REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS home_taps_user ON home_taps(user_id, at);

CREATE TABLE IF NOT EXISTS playlist_follows (
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    playlist_id INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    followed_at REAL NOT NULL,
    PRIMARY KEY (user_id, playlist_id)
);

-- Stars on albums and artists from Subsonic apps (a starred song is a like). ref: the album's
-- key, or the artist's folded name, so they last through rescans.
CREATE TABLE IF NOT EXISTS stars (
    user_id INTEGER NOT NULL,
    kind    TEXT NOT NULL,
    ref     TEXT NOT NULL,
    at      REAL NOT NULL,
    PRIMARY KEY (user_id, kind, ref)
);

-- Music people ask for: an artist, or one album (requests.py). Admins mark them done or
-- declined; a scan that brings the music in marks them done by itself.
CREATE TABLE IF NOT EXISTS requests (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    artist      TEXT NOT NULL,
    album       TEXT,             -- NULL: anything by the artist
    note        TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'open',  -- open, done, declined
    created_at  REAL NOT NULL,
    resolved_at REAL,
    artist_mbid TEXT,             -- the artist on MusicBrainz, when it was picked from there
    album_mbid  TEXT,             -- the album (release group) on MusicBrainz
    year        INTEGER,
    kind        TEXT              -- Album, EP, Single (MusicBrainz's word)
);

-- Songs an imported playlist asked for that aren't in the library yet (missing.py). `position`
-- shares playlist_tracks' numbering, so they keep their place; a scan that brings one in swaps
-- it for the real song.
CREATE TABLE IF NOT EXISTS playlist_missing (
    id          INTEGER PRIMARY KEY,
    playlist_id INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    position    REAL NOT NULL,
    artist      TEXT NOT NULL DEFAULT '',
    title       TEXT NOT NULL DEFAULT '',
    album       TEXT NOT NULL DEFAULT '',
    duration    REAL,
    text        TEXT NOT NULL DEFAULT '',  -- a line of free text (a video title), when artist and title aren't known apart
    path        TEXT NOT NULL DEFAULT '',  -- a file path from another player
    added_at    REAL NOT NULL,
    added_by    INTEGER,
    request_id  INTEGER REFERENCES requests(id) ON DELETE SET NULL  -- the request asking for its album
);
CREATE INDEX IF NOT EXISTS playlist_missing_order ON playlist_missing(playlist_id, position);

-- Every field the tag editor in Admin changed in a file, with what it was (tagedit.py).
CREATE TABLE IF NOT EXISTS tag_edits (
    id      INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    at      REAL NOT NULL,
    path    TEXT NOT NULL,
    field   TEXT NOT NULL,
    old     TEXT,
    new     TEXT
);
-- Albums whose own cover (or lack of one) the admin chose to keep ("Use the album's own"):
-- Library health doesn't list them while their cover is still the one kept, and Find covers
-- leaves them alone.
CREATE TABLE IF NOT EXISTS covers_kept (
    album_key TEXT PRIMARY KEY,
    cover_src TEXT
);

-- Each cover's size at its source, for Library health (covers.size_of): measured once, again
-- only when the picture (or the song carrying it) changes.
CREATE TABLE IF NOT EXISTS cover_sizes (
    src    TEXT PRIMARY KEY,
    mtime  REAL NOT NULL,
    width  INTEGER,
    height INTEGER
);

-- A cover replaced at the same path (the tag editor's cover.jpg): its revision goes into the
-- cover's version, so its URL changes (covers.version).
CREATE TABLE IF NOT EXISTS cover_revs (
    src TEXT PRIMARY KEY,
    rev INTEGER NOT NULL
);

-- Albums looked up on MusicBrainz (mbfill.py): the release they are (picked on the tag editor's
-- page, or found sure), and the signature of their songs when last looked at, so the pass after
-- scans asks again only about albums that changed.
CREATE TABLE IF NOT EXISTS mb_albums (
    album_key  TEXT PRIMARY KEY,
    release_id TEXT,
    picked     INTEGER NOT NULL DEFAULT 0,
    sig        TEXT,
    checked_at REAL
);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""


def connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


# Every column of tracks but rev (the catalog's change stamp): what queries over many songs select.
# tests/test_scale.py checks this matches the table.
TRACK_COLUMNS = (
    "id, path, mtime, size, title, artist, album_artist, album, album_key, track_no, disc_no, year, genre, "
    "duration, codec, mime, bitrate, sample_rate, bits, lufs, peak, loud_checked, has_art, added_at, bpm, "
    "musical_key, rhythm_checked, mix_points, sound, sound_checked, cutoff, cutoff_checked, fp_checked, extra"
)
T_COLUMNS = ", ".join("t." + c.strip() for c in TRACK_COLUMNS.split(","))


# The tracks columns the library catalog (catalog.py) holds: changing one stamps the song with the
# change counter (library_rev), so the catalog reads just the songs that changed.
CATALOG_FIELDS = ("title", "artist", "album_artist", "album", "album_key", "track_no", "disc_no", "year", "genre",
                  "duration", "codec", "mime", "bitrate", "sample_rate", "bits", "lufs", "peak", "added_at", "bpm",
                  "musical_key", "mix_points", "sound")


def _change_counter(conn) -> None:
    """library_rev: one row counting changes to songs and to albums, kept by triggers."""
    conn.execute("CREATE TABLE IF NOT EXISTS library_rev (songs INTEGER NOT NULL, albums INTEGER NOT NULL)")
    if conn.execute("SELECT COUNT(*) FROM library_rev").fetchone()[0] == 0:
        conn.execute("INSERT INTO library_rev(songs, albums) VALUES(0, 0)")
    stamp = ("UPDATE library_rev SET songs = songs + 1;"
             " UPDATE tracks SET rev = (SELECT songs FROM library_rev) WHERE id = NEW.id;")
    album = "UPDATE library_rev SET albums = albums + 1;"
    changed = " OR ".join(f"OLD.{c} IS NOT NEW.{c}" for c in ("id", "key", "title", "artist", "cover_src"))
    triggers = {
        "tracks_rev_insert": f"AFTER INSERT ON tracks BEGIN {stamp} END",
        "tracks_rev_update": f"AFTER UPDATE OF {', '.join(CATALOG_FIELDS)} ON tracks BEGIN {stamp} END",
        "tracks_rev_delete": "AFTER DELETE ON tracks BEGIN UPDATE library_rev SET songs = songs + 1; END",
        "albums_rev_insert": f"AFTER INSERT ON albums BEGIN {album} END",
        "albums_rev_delete": f"AFTER DELETE ON albums BEGIN {album} END",
        "albums_rev_update": f"AFTER UPDATE ON albums WHEN {changed} BEGIN {album} END",
    }
    # Made again at every start, so a field added to CATALOG_FIELDS later stamps songs on
    # databases made before it too.
    conn.executescript("".join(f"DROP TRIGGER IF EXISTS {name}; CREATE TRIGGER {name} {body};"
                               for name, body in triggers.items()))


def init_db(db_path: Path) -> None:
    with connect(db_path) as conn:
        conn.executescript(SCHEMA)
        # Columns added after the first release.
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(tracks)")}
        for name, decl in (
            ("bits", "INTEGER"),
            ("lufs", "REAL"),
            ("peak", "REAL"),
            ("loud_checked", "INTEGER NOT NULL DEFAULT 0"),
            ("bpm", "REAL"),
            ("musical_key", "TEXT"),
            ("rhythm_checked", "INTEGER NOT NULL DEFAULT 0"),
            ("mix_points", "TEXT"),  # beats, intro and outro, for Mix (JSON)
            ("sound", "TEXT"),  # how it sounds, for "sounds like" (JSON numbers, see sound.py)
            ("sound_checked", "INTEGER NOT NULL DEFAULT 0"),
            ("cutoff", "REAL"),  # Hz where a lossless file's sound stops dead (made from an MP3?), see lossy.py
            ("cutoff_checked", "INTEGER NOT NULL DEFAULT 0"),
            ("fp_checked", "INTEGER NOT NULL DEFAULT 0"),  # fingerprinted (the fingerprints table)
            ("extra", "TEXT"),  # the less common tags: MusicBrainz ids, composers, ISRCs, labels (JSON, see tags.extras_from)
            ("rev", "INTEGER NOT NULL DEFAULT 0"),  # the change counter when a catalog field last changed
        ):
            _add_column(conn, "tracks", cols, name, decl)
        if "fp" in cols:
            _move_fingerprints(conn)
        if get_meta(conn, "fold") != "2":  # names fold with every script's letters (2.1.6)
            from . import follows
            follows.refold(conn)
            set_meta(conn, "fold", "2")
        _change_counter(conn)
        # The library's numbers (Admin, Library) read this instead of every song.
        conn.execute("CREATE INDEX IF NOT EXISTS tracks_numbers ON tracks"
                     "(loud_checked, rhythm_checked, sound_checked, duration, size)")
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(albums)")}
        _add_column(conn, "albums", cols, "extra", "TEXT")  # the album's share of them (scanner.album_extra)
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(shares)")}
        _add_column(conn, "shares", cols, "description", "TEXT")  # what the sharer wrote about it (Subsonic apps)
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(playlists)")}
        _add_column(conn, "playlists", cols, "mix", "INTEGER NOT NULL DEFAULT 0")
        # Accounts: what was there before belongs to the first one.
        _add_column(conn, "playlists", cols, "user_id", "INTEGER NOT NULL DEFAULT 1")
        # Sharing: 0 private, 1 public (others can play and follow it), 2 collaborative (and add songs).
        _add_column(conn, "playlists", cols, "shared", "INTEGER NOT NULL DEFAULT 0")
        # A smart playlist: rules (JSON, see smart.py) pick its songs instead of playlist_tracks.
        _add_column(conn, "playlists", cols, "rules", "TEXT")
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(playlist_tracks)")}
        _add_column(conn, "playlist_tracks", cols, "added_by", "INTEGER")
        _add_column(conn, "playlist_tracks", cols, "suggested", "INTEGER NOT NULL DEFAULT 0")  # added from its suggestions
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
        _add_column(conn, "users", cols, "share_activity", "INTEGER NOT NULL DEFAULT 1")
        _add_column(conn, "users", cols, "genres_asked", "INTEGER NOT NULL DEFAULT 0")  # offered the genre picker
        _add_column(conn, "users", cols, "listenbrainz_token", "TEXT")
        _add_column(conn, "users", cols, "listenbrainz_user", "TEXT")
        _add_column(conn, "users", cols, "lastfm_session", "TEXT")
        _add_column(conn, "users", cols, "lastfm_user", "TEXT")
        _add_column(conn, "users", cols, "lastfm_token", "TEXT")  # waiting to be approved on last.fm
        _add_column(conn, "users", cols, "subsonic_secret", "TEXT")  # the app password for Subsonic apps, sealed
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(scrobbles)")}
        _add_column(conn, "scrobbles", cols, "service", "TEXT NOT NULL DEFAULT 'listenbrainz'")
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(plays)")}
        _add_column(conn, "plays", cols, "user_id", "INTEGER NOT NULL DEFAULT 1")
        # Played in a private session: counts for its listener, hidden from everyone else.
        _add_column(conn, "plays", cols, "private", "INTEGER NOT NULL DEFAULT 0")
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(likes)")}
        if "user_id" not in cols:  # liked songs were keyed by song alone
            conn.executescript("""
                CREATE TABLE likes_new (
                    user_id INTEGER NOT NULL DEFAULT 1,
                    track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
                    liked_at REAL NOT NULL,
                    PRIMARY KEY (user_id, track_id));
                INSERT INTO likes_new(user_id, track_id, liked_at) SELECT 1, track_id, liked_at FROM likes;
                DROP TABLE likes;
                ALTER TABLE likes_new RENAME TO likes;
            """)
        conn.executescript("""
            CREATE INDEX IF NOT EXISTS likes_time ON likes(user_id, liked_at);
            CREATE INDEX IF NOT EXISTS plays_user ON plays(user_id, played_at);
            CREATE INDEX IF NOT EXISTS plays_track ON plays(track_id, played_at);
            CREATE INDEX IF NOT EXISTS playlists_user ON playlists(user_id, updated_at);
        """)
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(requests)")}
        for name, decl in (("artist_mbid", "TEXT"), ("album_mbid", "TEXT"), ("year", "INTEGER"), ("kind", "TEXT")):
            _add_column(conn, "requests", cols, name, decl)
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(playlist_tracks)")}
        # How this song hands over to the next one in Mix: auto, blend, swap, rise, fade or cut.
        _add_column(conn, "playlist_tracks", cols, "transition", "TEXT")
        # A song a scan found gone keeps its entry's own settings while it waits (missing.keep).
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(playlist_missing)")}
        _add_column(conn, "playlist_missing", cols, "transition", "TEXT")
        _add_column(conn, "playlist_missing", cols, "suggested", "INTEGER NOT NULL DEFAULT 0")


def _move_fingerprints(conn) -> None:
    """Fingerprints used to sit in tracks (63 MB of a 36,000-song library's 141 MB songs table):
    move them to their own table, and give the space back."""
    conn.execute("INSERT OR IGNORE INTO fingerprints (track_id, fp) SELECT id, fp FROM tracks WHERE fp IS NOT NULL")
    conn.execute("ALTER TABLE tracks DROP COLUMN fp")
    conn.commit()
    conn.execute("VACUUM")


def _add_column(conn, table: str, existing: set[str], name: str, decl: str) -> None:
    if name in existing:
        return
    try:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
    except sqlite3.OperationalError as e:  # another process added it first
        if "duplicate column" not in str(e):
            raise


@contextmanager
def session(db_path: Path):
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def get_meta(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
