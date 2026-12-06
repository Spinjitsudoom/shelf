"""The order search gives songs and albums (searchrank.py), with the owner's searches from
2026-12-06: the song typed comes first."""

from shelf import searchrank
from shelf.fuzzy import Match


def ms(q, **alts):
    """The words of a search, as fuzzy.matches gives them (`alts`: word -> spellings)."""
    return [Match(w, spellings=alts.get(w, [])) for w in q.split()]


def song(title, artist="Bob Seger", album="Greatest Hits", year=2000, i=0):
    return {"id": i, "title": title, "artist": artist, "album_title": album, "year": year}


def order(q, rows, plays=None, **alts):
    m = ms(q, **alts)
    return [r["title"] for r in sorted(rows, key=lambda r: searchrank.track_key(m, r, (plays or {}).get(r["title"], 0)))]


def test_the_song_typed_beats_its_album_mates():
    rows = [song("Come To Poppa", album="Night Moves"), song("Mainstreet", album="Night Moves"),
            song("Night Moves", album="Night Moves"), song("Night Moves - Live", album="Nine Tonight")]
    assert order("night moves bob seger", rows)[0] == "Night Moves"
    assert order("bob seger night moves", rows)[0] == "Night Moves"
    assert order("night moves", rows)[:2] == ["Night Moves", "Night Moves - Live"]


def test_a_whole_word_beats_part_of_one():
    rows = [song("Bad", "Michael Jackson", "Number Ones"), song("Beat It", "Michael Jackson", "Number Ones"),
            song("Numb / Encore", "JAY-Z, Linkin Park", "Collision Course"), song("Numb", "Linkin Park", "Meteora")]
    assert order("numb", rows)[:2] == ["Numb", "Numb / Encore"]


def test_the_album_version_first_unless_asked():
    rows = [song("In the End (Live)", "Linkin Park", "Live in Texas"),
            song("In the End (Instrumental)", "Linkin Park", "Papercuts"),
            song("In the End", "Linkin Park", "Hybrid Theory"),
            song("In the End (Demo)", "Linkin Park", "Hybrid Theory (20th Anniversary)")]
    assert order("in the end linkin", rows)[0] == "In the End"
    assert order("in the end live", rows)[0] == "In the End (Live)"
    assert order("in the end", rows)[-2:] != ["In the End", "In the End (Live)"]


def test_plays_then_the_earliest_album_break_ties():
    rows = [song("Hound Dog", "Elvis Presley", "Elvis 30 #1 Hits", 2002, 1),
            song("Hound Dog", "Elvis Presley", "A Golden Hour Of Elvis", 1994, 2),
            song("Hound Dog", "Elvis Presley", "Elvis' Golden Records", 1958, 3)]
    m = ms("hound dog elvis")
    first = lambda plays: min(rows, key=lambda r: searchrank.track_key(m, r, plays.get(r["id"], 0)))["album_title"]
    assert first({}) == "Elvis' Golden Records"
    assert first({2: 5}) == "A Golden Hour Of Elvis"


def test_a_spelling_mistake_still_finds_it_after_the_plain_matches():
    rows = [song("Night Moves"), song("Nights Moves Me", "Somebody")]
    # "nigth" isn't in the library; fuzzy found "night" for it
    assert order("nigth moves", rows, nigth=["night"])[0] == "Night Moves"
    assert order("nights moves", [song("Night Moves"), song("Nights Moves Me", "Somebody")], nights=["night"])[0] == "Nights Moves Me"


def test_artist_only_search_lists_their_most_played():
    rows = [song("Against the Wind"), song("Turn the Page"), song("Night Moves")]
    assert order("bob seger", rows, plays={"Turn the Page": 9})[0] == "Turn the Page"


def test_albums_by_name():
    m = ms("night moves")
    albums = [{"title": "Nights in White Satin", "artist": "Moody Blues", "year": 1967},
              {"title": "Night Moves", "artist": "Bob Seger", "year": 1976},
              {"title": "Greatest Moves at Night", "artist": "Someone", "year": 2001}]
    assert sorted(albums, key=lambda a: searchrank.album_key(m, a))[0]["title"] == "Night Moves"


def test_titles_in_any_script():
    rows = [song("夜の踊り子", "サカナクション", "sakanaction"), song("踊り子", "Vaundy", "strobo")]
    assert order("踊り子", rows)[0] == "踊り子"


def test_an_artists_hits_come_first():
    # the songs on most of their albums (the compilations too): their hits
    m = ms("bob seger")
    rows = [song("Chain Smokin'", year=1966), song("Night Moves", year=1976), song("Florida Time", year=1966)]
    copies = {"Night Moves": 6}
    best = min(rows, key=lambda r: searchrank.track_key(m, r, 0, copies.get(r["title"], 1)))
    assert best["title"] == "Night Moves"


def test_the_artists_name_is_the_artist():
    rows = [song("Johnny Reb", "Johnny Cash"), song("Ring of Fire", "Johnny Cash"), song("Johnny 99", "Johnny Cash")]
    m = ms("johnny cash")
    best = min(rows, key=lambda r: searchrank.track_key(m, r, 0, 5 if r["title"] == "Ring of Fire" else 1))
    assert best["title"] == "Ring of Fire"


def test_songs_by_the_artist_before_songs_naming_them():
    rows = [song("Detroit City - from the Johnny Cash TV show", "Bobby Bare", "The Best Of The Johnny Cash TV Show"),
            song("I Walk the Line", "Johnny Cash", "The Essential Johnny Cash"),
            song("Bitch Please II (feat. Snoop Dogg)", "Eminem", "The Marshall Mathers LP"),
            song("Gin and Juice", "Snoop Dogg", "Doggystyle")]
    assert order("johnny cash", rows[:2])[0] == "I Walk the Line"
    assert order("snoop", rows[2:])[0] == "Gin and Juice"


def test_little_words_dont_name_an_artist():
    rows = [song("Surrender", "Elvis Presley, The Jordanaires"), song("The End", "The Doors"), song("The End.", "My Chemical Romance")]
    assert set(order("the end", rows)[:2]) == {"The End", "The End."}

