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
