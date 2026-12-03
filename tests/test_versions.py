from shelf import versions


def test_live_from_the_title():
    for title in ["Bohemian Rhapsody (Live at Wembley '86)", "Paranoid [Live]", "Hurt - Live", "Hurt – Live in Paris",
                  "One (Live)", "Creep (Live Version)", "Enter Sandman (Live 1993)", "Song - Live At The BBC",
                  "Song (Live from Brixton Academy)", "Song (2011 Remaster) [Live]", "Song (Recorded Live)",
                  "Song (Live / 2009 Remaster)", "Song - Live/Remastered 2015", "Song (Live on KEXP)", "Song (BBC Session)", "Song - Peel Session 1979"]:
        assert versions.kind(title, "Greatest Hits") == "live", title


def test_live_from_the_album():
    for album in ["Live at Leeds", "Live in Texas", "Live", "Alive in America (Live)", "Pearl Jam Live",
                  "Live: Right Here, Right Now", "Live 1975–85", "Live in Concert", "Some Band in Concert",
                  "Live After the Show", "Live and Dangerous", "Songs From Brixton [Live]"]:
        assert versions.kind("Song", album) == "live", album


def test_not_live():
    # songs and albums whose name merely has the word in it
    for title, album in [("Live Forever", "Definitely Maybe"), ("Live and Let Die", "Wings Greatest"),
                         ("Song", "Live Through This"), ("Song", "Long Live"), ("Song", "Alive"),
                         ("Song", "Where We Live"), ("Live Wire", "Too Fast for Love"),
                         ("Song - Live Forever", "Album"), ("Livewire", "Album"), ("Song", "Frampton Comes Alive!")]:
        assert versions.kind(title, album) is None, (title, album)


def test_demo_remix_acoustic():
    assert versions.kind("Song (Demo)", "Album") == "demo"
    assert versions.kind("Song [1987 Demo Version]", "Album") == "demo"
    assert versions.kind("Song - Demo", "Album") == "demo"
    assert versions.kind("Song (Rough Mix)", "Album") == "demo"
    assert versions.kind("Song (Alternate Take)", "Album") == "demo"
    assert versions.kind("Song (Rehearsal)", "Album") == "demo"
    assert versions.kind("Song", "The Demos") == "demo"
    assert versions.kind("Song (Tiësto Remix)", "Album") == "remix"
    assert versions.kind("Song (Club Mix)", "Album") == "remix"
    assert versions.kind("Song - Extended Mix", "Album") == "remix"
    assert versions.kind("Song (Extended Version)", "Album") == "remix"
    assert versions.kind("Song (Dub)", "Album") == "remix"
    assert versions.kind("Song (Mixed)", "DJ-Kicks") == "remix"  # a DJ mix compilation's track
    assert versions.kind("Song", "The Remixes") == "remix"
    assert versions.kind("Song (Acoustic)", "Album") == "acoustic"
    assert versions.kind("Song (Acoustic Version)", "Album") == "acoustic"
    assert versions.kind("Song (Unplugged)", "Album") == "acoustic"
    assert versions.kind("Song - Stripped", "Album") == "acoustic"
    assert versions.kind("Song", "MTV Unplugged in New York") == "acoustic"
    assert versions.kind("Song", "Unplugged") == "acoustic"


def test_album_versions_arent_versions():
    for title in ["Song", "Song (2011 Remaster)", "Song - Remastered 2009", "Song (Radio Edit)", "Song (Single Edit)",
                  "Song (feat. Someone)", "Song [feat. Someone]", "Song feat. Someone", "Song (Original Mix)",
                  "Song (Album Version)", "Song (2009 Stereo Mix)", "Song (Mono)", "Song (2018 Mix)", "Song (Radio Mix)",
                  "Song (Single Version)", "Mix Tape", "Song (Part 2)", "(I Can't Get No) Satisfaction",
                  "Song (Bonus Track)", "Megamix Medley", "Remix to Ignition"]:
        assert versions.kind(title, "Album") is None, title
    assert versions.kind(None, None) is None
    assert versions.kind("", "") is None


def test_base_is_the_song():
    same = ["Bohemian Rhapsody", "Bohemian Rhapsody (Live at Wembley '86)", "Bohemian Rhapsody - 2011 Remaster",
            "Bohemian Rhapsody [Remastered 2011]", "Bohemian Rhapsody (Live) [2011 Remaster]",
            "Bohemian Rhapsody (feat. Someone)", "Bohemian Rhapsody feat. Someone", "Bohemian Rhapsody (Demo)",
            "Bohemian Rhapsody (Tiësto Remix)", "Bohemian Rhapsody - Live", "Bohemian Rhapsody (Radio Edit)",
            "BOHEMIAN RHAPSODY (Acoustic Version)", "Bohemian Rhapsody (Album Version)"]
    assert {versions.base(t) for t in same} == {"bohemian rhapsody"}


def test_base_keeps_what_makes_a_different_song():
    assert versions.base("Song (Part 1)") != versions.base("Song (Part 2)")
    assert versions.base("(I Can't Get No) Satisfaction") == "i can t get no satisfaction"
    assert versions.base("Song - Something Else") == "song something else"
    assert versions.base("Live Forever") == "live forever"


def test_song_key_is_artist_and_base():
    a = {"title": "Hurt (Live)", "artist": "Johnny Cash feat. Someone", "album_title": "Live"}
    b = {"title": "Hurt", "artist": "Johnny Cash", "album_title": "American IV"}
    c = {"title": "Hurt", "artist": "Nine Inch Nails", "album_title": "The Downward Spiral"}
    assert versions.song_key(a) == versions.song_key(b) != versions.song_key(c)
    assert versions.of(a) == "live" and versions.of(b) is None


# ---------- fix round 1 ----------

def test_non_latin_titles_are_different_songs():
    rows = [{"id": i, "title": t, "artist": a} for i, (t, a) in enumerate(
        [("First Love", "宇多田ヒカル"), ("Automatic", "宇多田ヒカル"), ("光", "宇多田ヒカル"), ("誰かの願いが叶うころ", "宇多田ヒカル"),
         ("Группа крови", "Кино"), ("Кукушка", "Кино"), ("봄날", "방탄소년단"), ("Δρόμος", "Άλκηστις"), ("שיר", "אמן")], 1)]
    keys = [versions.song_key(r) for r in rows]
    assert len(set(keys)) == len(keys), keys
    # the same song in another version is still the same song
    assert versions.song_key({"id": 20, "title": "Кукушка (Live)", "artist": "Кино"}) == versions.song_key(rows[5])
    assert versions.song_key({"id": 21, "title": "光 - Live", "artist": "宇多田ヒカル"}) == versions.song_key(rows[2])
    # full-width brackets read like ordinary ones
    assert versions.kind("光（Live）", "Album") == "live"


def test_titles_with_nothing_to_compare_never_match():
    a, b = {"id": 1, "title": "???", "artist": "X"}, {"id": 2, "title": "!!!", "artist": "X"}
    assert versions.song_key(a) != versions.song_key(b)
    assert versions.song_key({"id": 3, "title": "", "artist": "X"}) != versions.song_key({"id": 4, "title": "", "artist": "X"})


def test_generic_titles_are_never_the_same_song():
    for t in ["Intro", "Outro", "Interlude", "Skit", "Untitled", "Hidden Track", "Bonus Track", "Intro 2", "Interlude #3",
              "Untitled 7", "Outro (Live)"]:
        assert versions.song_key({"id": 1, "title": t, "artist": "Band"}) != versions.song_key({"id": 2, "title": t, "artist": "Band"}), t
    assert versions.song_key({"id": 1, "title": "Introduction to Love", "artist": "B"}) == \
        versions.song_key({"id": 2, "title": "Introduction to Love (Live)", "artist": "B"})


def test_and_plus_ampersand_are_one_artist():
    k = lambda a: versions.song_key({"id": 1, "title": "Dog Days Are Over", "artist": a})
    assert k("Florence + the Machine") == k("Florence and the Machine") == k("Florence & The Machine")


def test_reissue_remixes_are_the_album_version():
    for title in ["Song - 2017 Remix", "Song (2019 Remix)", "Aqualung (Steven Wilson Stereo Remix)", "Song (Stereo Remix)",
                  "Song (Mono Remix)", "Song (2015 Stereo Remix)", "Song (Atmos Mix)", "Song (Dolby Atmos Mix)",
                  "Song - Remixed 2009"]:
        assert versions.kind(title, "Album") is None, title
    assert versions.kind("Dogs", "Animals (2018 Remix)") is None
    assert versions.kind("Song (Remix)", "Album") == "remix"
    assert versions.kind("Song (Tiësto Remix)", "Album") == "remix"
    assert versions.kind("Song", "The Remixes") == "remix"


def test_live_only_as_a_performance():
    for album in ["Live On", "Live, Laugh, Love", "Live and Let Die", "Acoustic Soul", "Live Your Life", "We Live in Hope"]:
        assert versions.kind("Song", album) is None, album
    for title in ["Song (Where We Live)", "Song (To Live)", "Song (Live On)", "Song (Live in My Head)", "Song (Love Live)",
                  "Song - Live Your Life", "Song (Live and Let Die)"]:
        assert versions.kind(title, "Album") is None, title
    for album in ["Live on Broadway", "Live On Two Legs", "Live and Dangerous", "Live, 1985", "Acoustic", "Acoustic Sessions",
                  "Greatest Hits Acoustic", "Live After Death"]:
        assert versions.kind("Song", album) is not None, album


def test_scripts_with_combining_vowel_signs_stay_distinct():
    k = lambda t: versions.song_key({"id": 1, "title": t, "artist": "Arijit Singh"})
    hindi = ["तुम ही हो", "तुम ही हा", "कि", "का", "की"]
    thai = ["ไม่", "ไม้", "ใจ", "ใจดี"]
    for titles in (hindi, thai):
        assert len({k(t) for t in titles}) == len(titles), [k(t) for t in titles]
    assert k("तुम ही हो") == k("तुम ही हो (Live)") and k("ไม่") == k("ไม่ - Live")
