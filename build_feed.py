#!/usr/bin/env python3
"""Builds feed.json for Deep Cuts' Unearth page.

Reads music blogs' RSS feeds, radio stations' playlists and ListenBrainz's open listening stats, works out which
albums and songs are getting attention right now, and writes one ranked list, each entry tagged
with its genres so the app can lean towards what someone plays most. Runs once an hour
(see .github/workflows/unearth.yml). Standard library only, so there is nothing to install.

    python3 build_feed.py            # writes feed.json next to this file
    python3 build_feed.py --verbose  # also prints what each source returned
"""

import concurrent.futures
import datetime as dt
import email.utils
import html
import json
import math
import os
import re
import shutil
import string
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
OUTPUT = os.path.join(HERE, "feed.json")
# Mentions seen on earlier runs. Many blogs only keep their last ten posts in the feed, so without this
# a review would drop out of Unearth a few days after it was written.
MEMORY = os.path.join(HERE, "memory.json")
HAND_PICKS = os.path.join(HERE, "hand_picks.json")
# Who the job is and where to find out more, as sites ask of anything that reads them automatically. Firewalls are
# quick to turn away a nameless reader coming from a cloud server, so the address has to lead somewhere real.
# Who the job says it is. The page explains what it reads and how to turn it away; sites match on "DeepCutsUnearth".
USER_AGENT = "DeepCutsUnearth/1.2 (+https://deepcuts.space/bot)"
# What the job asks for: a feed reader that says it wants feeds is less likely to be taken for a scraper.
FEED_ACCEPT = "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.9, */*;q=0.8"
PAGE_ACCEPT = "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"
VERBOSE = "--verbose" in sys.argv

# How far back a blog post still counts, and how fast it fades (a post loses half its weight in HALF_LIFE days).
WINDOW_DAYS = 30
HALF_LIFE_DAYS = 10
# A record that an outlet's hand-picked "best of" feed chose, or that several outlets wrote about, stays
# twice as long and fades half as fast: the month's best shouldn't be gone three weeks after it came out.
LONG_WINDOW_DAYS = 60
LONG_HALF_LIFE_DAYS = 20
ACCLAIM_OUTLETS = 3
PICK_WEIGHT = 3.0  # a feed that weighs this much is an outlet's hand-picked best
# How many records may make the list with only one outlet behind them, per outlet. A blog that reviews
# everything would otherwise outnumber the ones that pick; its other reviews still count as agreement.
MAX_SOLO = {"album": 8, "song": 6}
# Review pages (for the few outlets whose feed doesn't name the record): how many new ones a run may read,
# how long what a page said is kept, and what a score does to a review's weight. A page is read once.
MAX_PAGES = 15
PAGE_DAYS = 90
LOW_SCORE = 0.65       # below this share of full marks, the review isn't a recommendation
GOOD_SCORE = (0.8, 1.5)
GREAT_SCORE = (0.9, 2.0)
# How many albums and songs make the list, and how many more each genre may add on top of that
# (so there's enough metal, jazz or country for the people who mostly play that).
MAX_ALBUMS = 120
MAX_SONGS = 60
EXTRA_PER_GENRE = {"album": 25, "song": 10}
# Albums that only listeners (no blog or curator) are behind: keep the list from filling up with them.
MAX_LISTENER_ONLY = 20
# Radio: how many days of playlists count, how often the stations are asked (the job runs hourly, and
# a week of plays barely moves in an hour), and what it takes to count as "getting played":
# a few spins across more than one broadcast, or more than one station.
RADIO_DAYS = 7
RADIO_REFRESH_HOURS = 6
RADIO_MIN_SPINS = 3
RADIO_MIN_BROADCASTS = 2
# How many of NTS's latest shows are read (it has dozens a day), and how many songs a refresh may look up
# on Apple to find the album and year NTS doesn't give.
NTS_SHOWS = 150
RADIO_LOOKUPS = 400
# Bump when the rules for what counts change, so the stations are read again instead of reusing saved trends.
RADIO_RULES = 2
# Albums and songs only radio is behind: enough to notice, not enough to take the list over.
MAX_RADIO_ONLY = {"album": 30, "song": 20}
# The same for a station whose single plays count (NTS). Kept apart, because one play there
# never outscores a song the other stations have on repeat.
MAX_PICKS_ONLY = {"album": 15, "song": 15}

# ---------------------------------------------------------------------------------------------
# Parsers. Each turns a feed item into (artist, album), or None to skip it.
# ---------------------------------------------------------------------------------------------


def split_on(separators):
    """'Artist – Album' style titles."""
    def parse(item):
        for sep in separators:
            if sep in item["title"]:
                artist, album = item["title"].split(sep, 1)
                return artist.strip(), album.strip()
        return None
    return parse


def pitchfork(item):
    """Pitchfork titles are just the album. The artist is the start of the link's slug."""
    album = item["title"]
    slug = item["link"].rstrip("/").rsplit("/", 1)[-1]
    album_slug = slugify(album)
    if album_slug and slug.endswith(album_slug) and len(slug) > len(album_slug) + 1:
        artist = slug[: -len(album_slug)].strip("-").replace("-", " ")
        return artist.title(), album
    return None


def bandcamp_daily(item):
    """Album of the Day posts look like: Artist, “Album”. Lists and features don't."""
    m = re.match(r"^(.+?),\s*[“\"](.+?)[”\"]\s*$", item["title"])
    return (m.group(1).strip(), m.group(2).strip()) if m else None


def aquarium_drunkard(item):
    parsed = split_on([" :: "])(item)
    if not parsed or re.search(r"mixtape|sirius|show\b|interview|session", item["title"], re.I):
        return None
    return parsed


def needle_drop(item):
    m = re.match(r"^(.+?)\s+-\s+(.+?)\s+ALBUM REVIEW\s*$", item["title"])
    if not m:
        return None
    artist, album = m.group(1).strip(), m.group(2).strip()
    return artist, (artist if album.lower() == "self-titled" else album)


def beats_per_minute(item):
    title = re.sub(r"^Album Review:\s*", "", item["title"])
    return split_on([" – ", " - "])({"title": title})


def stereogum_aotw(item):
    """'Album Of The Week: Artist Album' has no separator. The post is tagged with the artist, which says
    where the name ends; without that, another source (or Apple's catalog) has to."""
    text = re.sub(r"^Album Of The Week:\s*", "", item["title"])
    if text == item["title"]:
        return None
    for tag in sorted(item.get("categories", []), key=len, reverse=True):
        if tag and text.lower().startswith(tag.lower() + " "):
            return tag, text[len(tag):].strip(QUOTES)
    return "", text


# ‘…’ and '…' may hold an apostrophe (‘She’s the Best’): the quote ends where no letter follows.
IN_QUOTES = (r"‘((?:[^‘’]|’(?=\w))+?)[,.]?’(?!\w)|[“\"]([^“”\"]+?)[,.]?[”\"]"
             r"|(?<![\w’'])'((?:[^']|'(?=\w))+?)[,.]?'(?!\w)")
FILING_TAGS = r"(?:(?:album|music|ep) )?reviews?|albums?|music|news|features?|long reads|album review"  # tags that say what a post is, not who it's about
REVIEW_ENDING = r"-(?:(?:album|ep|mixtape|lp)-)?review(?:-.*)?$|-new-music(?:-.*)?$"


def link_words(item):
    """The words of a link's last part: '…/reviews/leon-bridges-happiness-anytime-album-review-1235629868/' →
    'leon-bridges-happiness-anytime'."""
    words = slugify(urllib.parse.urlsplit(item["link"]).path.rstrip("/").rsplit("/", 1)[-1].removesuffix(".html"))
    return re.sub(REVIEW_ENDING, "", re.sub(r"-\d{5,}$", "", words))


def quoted(title):
    """What a headline puts in quotes, in order."""
    return [(a or b or c).strip() for a, b, c in re.findall(IN_QUOTES, title)]


def spelled(words, title, or_capitals=True):
    """Link words as the headline writes them ('fontaines-d-c' → 'Fontaines D.C.'), or in plain capitals when it doesn't."""
    tokens = title.split()
    for start in range(len(tokens)):
        for end in range(start + 1, min(len(tokens), start + 8) + 1):
            span = re.sub(r"[’']s?$|[,:]$", "", " ".join(tokens[start:end]))
            if slugify(span) == words:
                return span.strip(QUOTES)
    return string.capwords(words.replace("-", " ")) if or_capitals else None


def tagged(skip=None):
    """A parser for outlets whose headline is a sentence ("Leon Bridges Shakes Up His Sound Once Again").
    The record is still named, just not there: the post is tagged with the artist, and its link reads
    artist-album-review. The album is whatever the headline quotes, or else the link's words after the artist.
    With no tags (Albumism), the album quoted in the headline says where the link's artist ends; and when the
    link is only the headline again (Underground Hip Hop Blog), the artist is the tag the headline mentions."""
    skip_regex = re.compile(skip, re.I) if skip else None

    def parse(item):
        title, tags = item["title"], [t for t in item.get("categories", []) if t and not re.fullmatch(FILING_TAGS, t, re.I)]
        if skip_regex and skip_regex.search(title):
            return None
        words, quotes = link_words(item), quoted(title)
        for tag in sorted(tags, key=len, reverse=True):
            if words.startswith(slugify(tag) + "-"):
                rest = words[len(slugify(tag)) + 1:]
                album = next((q for q in quotes if slugify(q) and slugify(q) in rest), None)
                artist = tag if tag != tag.lower() else spelled(slugify(tag), title)  # some tags are all in small letters
                return (artist, album or spelled(rest, title)) if rest else None
        named = [t for t in tags if re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", title, re.I)]
        if named and quotes:
            named.sort(key=lambda t: title.lower().index(t.lower()))
            return " & ".join(named), quotes[0]
        for album in quotes:
            ending = "-" + slugify(album)
            if not tags and words.endswith(ending) and len(words) > len(ending):
                artist = words[:-len(ending)]
                # A long run of words that the headline doesn't spell out isn't a name.
                name = spelled(artist, title, or_capitals=artist.count("-") < 4)
                return (name, album) if name else None
        return None
    return parse


def pitchfork_track(item):
    """Track titles come wrapped in quotes; the artist is the start of the link's slug, as for albums."""
    return pitchfork({"title": item["title"].strip("“”\"' "), "link": item["link"]})


def gorilla_vs_bear(item):
    parsed = split_on([" – ", " - "])(item)
    # "A / B" posts are two songs at once: skip them rather than guess.
    return None if not parsed or " / " in parsed[1] else parsed


def stereogum_song(item):
    """Single-song posts look like: Artist – “Title”. News posts and two-song posts don't."""
    m = re.match(r"^(.+?)\s+[–-]\s+[“\"]([^”\"]+)[”\"]\s*$", item["title"])
    return (m.group(1).strip(), m.group(2).strip()) if m else None


def spill(item):
    """Spill's titles are in capitals: 'SPILL ALBUM REVIEW: ARTIST – ALBUM'."""
    m = re.match(r"^SPILL ALBUM REVIEW: (.+?) [–-] (.+)$", item["title"])
    return (string.capwords(m.group(1)), string.capwords(m.group(2))) if m else None


def native_review(item):
    """The NATIVE's reviews: "Review: ‘Industry Machine’ by ODUMODUBLVCK" or "Review: Davido’s ‘5ive’" (quotes of any kind)."""
    title = item["title"].strip()
    m = re.match(r"^Review: [‘'“\"](?P<album>.+?)[’'”\"] by (?P<artist>.+)$", title, re.I) or \
        re.match(r"^Review: (?P<artist>.+?)[’']s [‘'“\"](?P<album>.+?)[’'”\"](?: (?:EP|LP|album|mixtape))?$", title, re.I)
    return (m.group("artist").strip(), m.group("album").strip()) if m else None


def electronic_sound(item):
    """Reviews, features and columns all read 'Artist ‘Album’' (often about an old record): the link says which is a review."""
    m = re.match(r"^([^‘']+?) [‘'](.+)[’'](?: \([^)]*\))?$", item["title"])
    return (m.group(1).strip(), m.group(2).strip()) if m and "/reviews/" in item["link"] else None


def rockdelux(item):
    """Rockdelux's headlines are only the artist; the summary says the rest: 'Crítica de “All Ages” (2026), disco de
    Lorenzo Senni, en Rockdelux.' Reissues ('Crítica de la reedición…') are left out."""
    m = re.search(r"Crítica de [“\"](?P<album>[^”\"]+)[”\"] \(\d{4}\), disco de (?P<artist>.+?), en Rockdelux", item["description"])
    return (m.group("artist").strip(), m.group("album").strip()) if m else None


def rockdelux_song(item):
    """Its song of the day: 'Canción del día según Rockdelux. 2 de diciembre de 2026: “Sartayaña Salay” (2026) de Chuquimamani-Condori.'"""
    m = re.search(r"[“\"](?P<song>[^”\"]+)[”\"] \(\d{4}\) de (?P<artist>.+?)\.(?: Por\b|\s*$)", item["description"])
    return (m.group("artist").strip(), m.group("song").strip()) if m else None


def bandcamp_picks(page):
    """A Bandcamp Daily list's records, each under a heading that reads 'Artist<br>' then a link to the album
    ('<a …/album/…><em>Album</em></a>', its tags in any order). Tracks and various-artists records are left out."""
    def text(part):
        return html.unescape(re.sub(r"<[^>]+>", "", part)).strip(" \n“”\"")
    found = []
    for heading in re.findall(r"<h3[^>]*>(.*?)</h3>", page, re.S):
        parts = re.split(r"<br\s*/?>", heading, maxsplit=1)
        if len(parts) == 2 and "/album/" in parts[1]:
            artist, album = text(parts[0]), text(parts[1])
            if artist and album and not re.match(r"various artists?$", artist, re.I):
                found.append((artist, album))
    return found


def youtube_uploads():
    """The Needle Drop's videos through the YouTube Data API (its RSS feed is barred by YouTube's robots.txt), as feed
    items. Needs an API key in the YOUTUBE_API_KEY secret; it's sent in a header, so it never shows in a log."""
    def listing(page, address):
        return [{"title": html.unescape(v["snippet"]["title"]), "link": f"https://www.youtube.com/watch?v={v['snippet']['resourceId']['videoId']}",
                 "date": parse_date(v["snippet"].get("publishedAt")), "image": None, "description": "", "text": "", "html": "",
                 "categories": []} for v in json.loads(page).get("items", [])]
    listing.headers = lambda: [f"X-Goog-Api-Key: {os.environ['YOUTUBE_API_KEY']}"] if os.environ.get("YOUTUBE_API_KEY") else None
    return listing


def slug_named(item):
    """Headlines that are only the album (Mondo Sonoro's "Madarikatu"), whose link reads artist-album:
    '…/discos-musica/barrrk-madarikatu/' → ('Barrrk', 'Madarikatu'). A link that is only the album is skipped."""
    title = re.sub(r",.*$", "", item["title"]) if "," in item["title"] and slugify(item["title"]) not in item["link"] else item["title"]
    return pitchfork({"title": title, "link": item["link"]})


def no_depression(item):
    """No Depression's headlines are sentences that quote the album: "On ‘Heirloom,’ Nathan Evans Fox Balances…"
    or "Jim Kweskin's 'A Songster's Journey' Is…". The link spells the artist out; the headline says how to write them.
    Looks back at old records ("2005 album", anniversaries) are left out."""
    title = item["title"]
    if re.search(r"\b(?:19|20)\d\d\b|anniversary|reissue|revisit|\byears\b", title, re.I):
        return None
    albums = quoted(title)
    if not albums:
        return None
    album = albums[0]
    words = slugify(urllib.parse.urlsplit(item["link"]).path.rstrip("/").rsplit("/", 1)[-1])  # "album-review-on-heirloom-nathan-evans-fox-…"
    tokens = re.sub(r"^ALBUM REVIEW:\s*", "", title).replace(album, " ").split()
    names, run = [], []
    for i, token in enumerate(tokens + [""]):
        after = tokens[i + 1] if i + 1 < len(tokens) else ""
        if token[:1].isupper() or token[:1].isdigit() or (run and token in ("and", "of", "the", "de", "la")):
            run.append(token)
            # A verb ends the name: "Nathan Evans Fox Balances the Beauty…" (a word in -s before a small word).
            if token.endswith("s") and after[:1].islower() and after not in ("and", "of", "de", "la"):
                run.pop()
                names.append(run)
                run = []
            elif re.search(r"[’']s?$|[,:]$", token):
                names.append(run)
                run = []
        else:
            names.append(run)
            run = []
    for run in names:
        run = [re.sub(r"[’']s?$|[,:]$", "", t) for t in run]
        while run:  # the name is the longest start of the run that the link spells out
            name = " ".join(run)
            if name.lower() in ("on", "in", "with", "the", "a", "an", "for", "at", "from"):
                break
            if slugify(name) and re.search("(?:^|-)" + re.escape(slugify(name)) + "s?-", words) and slugify(name) != slugify(album):
                return name, album
            run.pop()
    return None


def capsule_garden(item):
    """Foxy Digitalis's Capsule Garden: a dozen tapes and small-run records, each under a heading that reads
    'Artist <em>Album</em> (Label)'."""
    found = []
    for heading in re.findall(r"<h3[^>]*>(.*?)</h3>", item.get("html", ""), re.S):
        m = re.match(r"^\s*(?P<artist>[^<]+?)\s*<em>(?P<album>[^<]+?)</em>", re.sub(r"</?(?:strong|a)[^>]*>", "", heading))
        if m:
            found.append((html.unescape(m.group("artist")).strip(), html.unescape(m.group("album")).strip(" .")))
    return found


def bbc_playlist(page, address):
    """BBC 6 Music's weekly playlist page: its A, B and C lists, one "Artist - Song" to a line, under a heading
    that gives the week ("30 November - 6 December 2026"). Each song is an item dated the week's first day."""
    week = re.search(r"<h2>\s*(\d{1,2})(?: ([A-Z][a-z]+))? - \d{1,2} ([A-Z][a-z]+) (\d{4})\s*</h2>", page)
    if not week:
        raise RuntimeError("the page doesn't say which week it is")
    day, month, end_month, year = week.groups()
    month = month or end_month
    start = dt.datetime.strptime(f"{day} {month} {year}", "%d %B %Y").replace(tzinfo=dt.timezone.utc)
    if start.month == 12 and end_month == "January":  # a week that runs into a new year starts in the old one
        start = start.replace(year=start.year - 1)
    start_at = page.find("A LIST")
    end_at = min([i for i in (page.find(h, start_at) for h in ("<h3", "</article>")) if i > 0] or [len(page)])
    items = []
    for line in re.findall(r"<p>((?:(?!<p>).)*?)</p>", page[start_at:end_at], re.S):  # the innermost: a list's heading opens a <p> it never closes
        text = html.unescape(re.sub(r"<[^>]+>", "", line)).replace("↑", "").strip()
        if " - " in text and "LIST" not in text:
            items.append({"title": text, "link": f"{address}#{slugify(text)}", "date": start, "image": None,
                          "description": "", "text": "", "html": "", "categories": []})
    return items


def linked(pattern):
    """A listing: the links on a page whose addresses match `pattern`, as items with no title or date yet
    (the review's own page gives those, see `page` in SOURCES)."""
    regex = re.compile(pattern)

    def listing(page, address):
        links = dict.fromkeys(urllib.parse.urljoin(address, href) for href in re.findall(r'href="([^"]+)"', page)
                              if regex.search(urllib.parse.urljoin(address, href)))
        return [{"title": "", "link": link, "date": None, "image": None, "description": "", "text": "", "html": "",
                 "categories": []} for link in links]
    return listing


def listed(pattern, after, before=None):
    """A parser for a post that lists several records, one to a line: every (artist, album) on a line matching
    `pattern`, in the part of the post that follows the heading `after` (and stops at the heading `before`)."""
    regex = re.compile(pattern, re.I)

    def parse(item):
        found, inside = [], False
        for line in (line.strip() for line in item.get("text", "").splitlines()):
            heading = re.sub(r"^\(\d+:\d+\)?\s*", "", line)  # podcast notes put a time before each heading
            if re.fullmatch(after, heading):
                inside = True
            elif before and re.fullmatch(before, heading):
                inside = False
            elif inside and regex.match(line):
                m = regex.match(line)
                found.append((m.group("artist").strip(), m.group("album").strip()))
        return found
    return parse


NPR_LINE = r"^-\s*(?P<artist>.+?), [‘'](?P<album>.+)[’']$"


QUOTES = "“”‘’\"' "


def strip_label(title):
    """'Album (Label)' and 'Album (Label, 2026)' → 'Album'."""
    return re.sub(r"\s*[\(\[][^\(\)\[\]]*[\)\]]\s*$", "", title).strip() or title


def titled(pattern, skip=None):
    """A parser made from a regular expression with `artist` and `album` groups.
    Titles matching `skip` (news, interviews, round-ups) are left out."""
    regex = re.compile(pattern, re.I)
    skip_regex = re.compile(skip, re.I) if skip else None

    def parse(item):
        title = item["title"]
        if skip_regex and skip_regex.search(title):
            return None
        m = regex.match(title)
        if not m:
            return None
        artist, album = m.group("artist").strip(QUOTES), strip_label(m.group("album").strip(QUOTES))
        return (artist, album) if artist and album and len(artist) <= 80 else None
    return parse


DASH = r"^(?P<artist>[^:]+?) [–—-] (?P<album>.+)$"
QUOTED = r"[“”‘’\"']"

# ---------------------------------------------------------------------------------------------
# Genres. The app keeps the same table (UnearthGenre.swift) to read the genres in your library,
# so change both together. A keyword counts when it starts a word: "rap" matches "Rap" but not "Trap".
# The order matters: "Alternative Rap" is hip-hop, "Indie Folk" is folk, "Post-Punk" is indie.
# ---------------------------------------------------------------------------------------------

GENRES = [
    ("latin", "Latin", ["latin", "mexicana", "urbano", "reggaeton", "salsa", "brazil", "mpb", "samba", "bossa", "tango", "flamenco", "cumbia"]),
    ("pop", "Pop", ["k-pop", "j-pop", "c-pop", "mandopop", "cantopop"]),
    ("hiphop", "Hip-Hop", ["hip-hop", "hip hop", "rap", "trap", "grime", "drill"]),
    ("jazz", "Jazz", ["jazz", "bop", "bebop", "big band", "swing"]),
    ("rnb", "R&B & Soul", ["r&b", "soul", "funk", "gospel", "disco", "motown"]),
    ("metal", "Metal", ["metal", "doom", "grindcore", "sludge"]),
    ("classical", "Classical", ["classical", "opera", "orchestral", "baroque", "chamber", "choral", "symphon", "minimalism",
                                "avant-garde", "early music", "medieval", "renaissance", "impressionist", "contemporary era", "romantic era"]),
    ("country", "Country", ["country", "americana", "bluegrass", "honky", "outlaw"]),
    ("folk", "Folk & Blues", ["folk", "singer/songwriter", "singer-songwriter", "blues", "celtic"]),
    ("indie", "Alternative & Indie", ["post-punk", "indie", "alternative", "shoegaze", "new wave", "dream pop", "college"]),
    ("punk", "Punk & Emo", ["punk", "hardcore", "emo", "ska"]),
    ("ambient", "Ambient & Experimental", ["ambient", "new age", "experimental", "drone", "noise", "meditation", "environmental", "modern composition"]),
    ("electronic", "Electronic", ["electro", "dance", "house", "techno", "idm", "dubstep", "jungle", "drum", "bass", "trance", "breakbeat", "downtempo", "edm", "club"]),
    ("global", "Global", ["world", "africa", "afro", "reggae", "dancehall", "dub", "caribbean", "arabic", "indian", "bollywood", "asia",
                          "turkish", "international", "highlife", "amapiano", "fado", "korean", "japan", "chinese"]),
    ("rock", "Rock", ["rock", "psychedel", "prog", "grunge", "surf", "jam band", "britpop"]),
    ("pop", "Pop", ["pop", "vocal", "easy listening", "adult contemporary", "teen", "schlager"]),
]


def genre_of(name):
    """Which of our genres one of Apple's genre names ('Hip-Hop/Rap', 'Singer/Songwriter') belongs to, or None."""
    name = (name or "").lower()
    for genre, _, keywords in GENRES:
        for keyword in keywords:
            if re.search(r"(?<![a-z])" + re.escape(keyword), name):
                return genre
    return None


# ---------------------------------------------------------------------------------------------
# Sources. `weight` is how much one mention counts: hand-picked "best of" feeds count the most.
# ---------------------------------------------------------------------------------------------

# `genres` is set for outlets that stick to one kind of music; general ones leave it out and
# the genre comes from Apple's catalog. `family` groups feeds from one outlet, so it counts once.
SOURCES = [
    # General
    {"id": "pitchfork-bnm", "name": "Pitchfork Best New Music", "kind": "blog", "weight": 3.0, "family": "pitchfork",
     "site": "https://pitchfork.com/reviews/best/albums/",
     "feed": "https://pitchfork.com/feed/reviews/best/albums/rss", "parse": pitchfork},
    {"id": "pitchfork", "name": "Pitchfork", "kind": "blog", "weight": 1.0, "family": "pitchfork",
     "site": "https://pitchfork.com/reviews/albums/",
     "feed": "https://pitchfork.com/feed/feed-album-reviews/rss", "parse": pitchfork},
    {"id": "bandcamp-daily", "name": "Bandcamp Daily", "kind": "blog", "weight": 3.0,
     "site": "https://daily.bandcamp.com/album-of-the-day",
     "feed": "https://daily.bandcamp.com/feed", "parse": bandcamp_daily, "family": "bandcamp-daily"},
    # Bandcamp Daily's monthly column for each kind of music ("The Best Hip-Hop on Bandcamp, November 2026"): the feed
    # gives only the headline, so the post's page is read once for the records it lists (see `read_post`).
    {"id": "bandcamp-best-hiphop", "name": "Bandcamp Daily: The Best Hip-Hop", "kind": "blog", "weight": 2.0, "family": "bandcamp-daily",
     "genres": ["hiphop"], "site": "https://daily.bandcamp.com/best-hip-hop",
     "feed": "https://daily.bandcamp.com/feed", "category": "Best Hip-Hop", "post": bandcamp_picks},
    {"id": "bandcamp-best-latin", "name": "Bandcamp Daily: The Best Latin", "kind": "blog", "weight": 2.0, "family": "bandcamp-daily",
     "genres": ["latin"], "site": "https://daily.bandcamp.com/best-latin",
     "feed": "https://daily.bandcamp.com/feed", "category": "Best Latin", "post": bandcamp_picks},
    {"id": "bandcamp-best-country", "name": "Bandcamp Daily: The Best Country", "kind": "blog", "weight": 2.0, "family": "bandcamp-daily",
     "genres": ["country"], "site": "https://daily.bandcamp.com/best-country",
     "feed": "https://daily.bandcamp.com/feed", "category": "Best Country", "post": bandcamp_picks},
    {"id": "bandcamp-best-jazz", "name": "Bandcamp Daily: The Best Jazz", "kind": "blog", "weight": 2.0, "family": "bandcamp-daily",
     "genres": ["jazz"], "site": "https://daily.bandcamp.com/best-jazz",
     "feed": "https://daily.bandcamp.com/feed", "category": "Best Jazz", "post": bandcamp_picks},
    {"id": "bandcamp-best-metal", "name": "Bandcamp Daily: The Best Metal", "kind": "blog", "weight": 2.0, "family": "bandcamp-daily",
     "genres": ["metal"], "site": "https://daily.bandcamp.com/best-metal",
     "feed": "https://daily.bandcamp.com/feed", "category": "Best Metal", "post": bandcamp_picks},
    {"id": "bandcamp-best-punk", "name": "Bandcamp Daily: The Best Punk", "kind": "blog", "weight": 2.0, "family": "bandcamp-daily",
     "genres": ["punk"], "site": "https://daily.bandcamp.com/best-punk",
     "feed": "https://daily.bandcamp.com/feed", "category": "Best Punk", "post": bandcamp_picks},
    {"id": "bandcamp-best-ambient", "name": "Bandcamp Daily: The Best Ambient", "kind": "blog", "weight": 2.0, "family": "bandcamp-daily",
     "genres": ["ambient"], "site": "https://daily.bandcamp.com/best-ambient",
     "feed": "https://daily.bandcamp.com/feed", "category": "Best Ambient", "post": bandcamp_picks},
    {"id": "bandcamp-best-electronic", "name": "Bandcamp Daily: The Best Electronic", "kind": "blog", "weight": 2.0, "family": "bandcamp-daily",
     "genres": ["electronic"], "site": "https://daily.bandcamp.com/best-electronic",
     "feed": "https://daily.bandcamp.com/feed", "category": "Best Electronic", "post": bandcamp_picks},
    {"id": "bandcamp-best-classical", "name": "Bandcamp Daily: The Best Contemporary Classical", "kind": "blog", "weight": 2.0, "family": "bandcamp-daily",
     "genres": ["classical"], "site": "https://daily.bandcamp.com/best-contemporary-classical",
     "feed": "https://daily.bandcamp.com/feed", "category": "Best Contemporary Classical", "post": bandcamp_picks},
    {"id": "bandcamp-best-soul", "name": "Bandcamp Daily: The Best Soul", "kind": "blog", "weight": 2.0, "family": "bandcamp-daily",
     "genres": ["rnb"], "site": "https://daily.bandcamp.com/best-soul",
     "feed": "https://daily.bandcamp.com/feed", "category": "Best Soul", "post": bandcamp_picks},
    {"id": "bandcamp-best-experimental", "name": "Bandcamp Daily: The Best Experimental", "kind": "blog", "weight": 2.0, "family": "bandcamp-daily",
     "genres": ["ambient"], "site": "https://daily.bandcamp.com/best-experimental",
     "feed": "https://daily.bandcamp.com/feed", "category": "Best Experimental", "post": bandcamp_picks},
    {"id": "bandcamp-best-field-recordings", "name": "Bandcamp Daily: The Best Field Recordings", "kind": "blog", "weight": 2.0, "family": "bandcamp-daily",
     "genres": ["ambient"], "site": "https://daily.bandcamp.com/best-field-recordings",
     "feed": "https://daily.bandcamp.com/feed", "category": "Best Field Recordings", "post": bandcamp_picks},
    {"id": "bandcamp-best-folk", "name": "Bandcamp Daily: The Best Folk", "kind": "blog", "weight": 2.0, "family": "bandcamp-daily",
     "genres": ["folk"], "site": "https://daily.bandcamp.com/best-folk",
     "feed": "https://daily.bandcamp.com/feed", "category": "Best Folk", "post": bandcamp_picks},
    {"id": "bandcamp-essential", "name": "Bandcamp Daily Essential Releases", "kind": "blog", "weight": 2.0, "family": "bandcamp-daily",
     "site": "https://daily.bandcamp.com/essential-releases",
     "feed": "https://daily.bandcamp.com/feed", "category": "Essential Releases", "post": bandcamp_picks},
    {"id": "stereogum", "name": "Stereogum Album of the Week", "kind": "blog", "weight": 3.0,
     "site": "https://www.stereogum.com/category/reviews/album-of-the-week/",
     "feed": "https://www.stereogum.com/category/reviews/album-of-the-week/feed/", "parse": stereogum_aotw},
    {"id": "aquarium-drunkard", "name": "Aquarium Drunkard", "kind": "curator", "weight": 2.5,
     "site": "https://aquariumdrunkard.com",
     "feed": "https://aquariumdrunkard.com/feed/", "parse": aquarium_drunkard},
    {"id": "needle-drop", "name": "The Needle Drop", "kind": "curator", "weight": 1.5,
     "site": "https://www.youtube.com/@theneedledrop",  # its uploads, through the YouTube Data API
     "feed": "https://www.googleapis.com/youtube/v3/playlistItems?part=snippet&maxResults=50&playlistId=UUt7fwAhXDy3oNFTAzF2o8Pw",
     "listing": youtube_uploads(), "parse": needle_drop,
     "keep_days": 30},  # YouTube's API terms: what it gives isn't kept more than 30 days without asking again
    {"id": "beats-per-minute", "name": "Beats Per Minute", "kind": "blog", "weight": 1.5,
     "site": "https://beatsperminute.com/category/reviews/album-reviews/",
     "feed": "https://beatsperminute.com/category/reviews/album-reviews/feed/", "parse": beats_per_minute},
    {"id": "guardian", "name": "The Guardian", "kind": "blog", "weight": 1.5, "family": "guardian",
     "site": "https://www.theguardian.com/music+tone/albumreview",
     "feed": "https://www.theguardian.com/music+tone/albumreview/rss",
     "parse": titled(r"^(?P<artist>[^:]+): (?P<album>.+?) (?:album )?review\b", skip=r"^various artists")},
    {"id": "treble-aotw", "name": "Treble Album of the Week", "kind": "blog", "weight": 3.0, "family": "treble",
     "site": "https://www.treblezine.com/category/reviews/album-of-the-week/",
     "feed": "https://www.treblezine.com/category/reviews/album-of-the-week/feed/", "parse": titled(DASH)},
    {"id": "treble", "name": "Treble", "kind": "blog", "weight": 1.0, "family": "treble",
     "site": "https://www.treblezine.com",
     "feed": "https://www.treblezine.com/feed/", "parse": titled(r"^(?P<artist>[^:]+?) : (?P<album>.+)$")},
    {"id": "quietus", "name": "The Quietus", "kind": "blog", "weight": 2.0,
     "site": "https://thequietus.com",
     "feed": "https://thequietus.com/feed/",
     "parse": titled(r"^(?P<artist>[^:–]+?) – (?P<album>[^:]+)$", skip=r"interview|playlist|subscriber|festival")},
    {"id": "clash", "name": "Clash", "kind": "blog", "weight": 1.0,
     "site": "https://www.clashmusic.com/reviews/",
     "feed": "https://www.clashmusic.com/reviews/feed/", "parse": titled(r"^(?P<artist>[^:]+?) – (?P<album>.+)$")},
    {"id": "god-is-in-the-tv", "name": "God Is in the TV", "kind": "blog", "weight": 1.0,
     "site": "https://www.godisinthetvzine.co.uk",
     "feed": "https://www.godisinthetvzine.co.uk/feed/",
     "parse": titled(r"^(?P<artist>[^:]+?) – (?P<album>.+ \([^)]+\))$", skip=r"in conversation|interview|live")},
    {"id": "dusted", "name": "Dusted", "kind": "curator", "weight": 2.0,
     "site": "https://dustedmagazine.tumblr.com",
     "feed": "https://dustedmagazine.tumblr.com/rss",
     "parse": titled(r"^(?P<artist>[^:]+?) — (?P<album>.+ \([^)]+\))$")},
    {"id": "sun-13", "name": "Sun 13", "kind": "curator", "weight": 1.5,
     "site": "https://sun-13.com",
     "feed": "https://sun-13.com/feed/",
     "parse": titled(r"^(?P<artist>[^:]+): (?P<album>[^:]+)$", skip=r"interview|playlist|premiere|\blive\b|albums of|tracks of")},
    {"id": "musicomh", "name": "musicOMH", "kind": "blog", "weight": 1.5,
     "site": "https://www.musicomh.com/reviews/albums",
     "feed": "https://www.musicomh.com/feed",
     "parse": titled(r"^(?P<artist>[^:/]+?) – (?P<album>[^:]+)$", skip=r"review|\blive\b|festival|interview|prom \d")},
    {"id": "jenesaispop", "name": "Jenesaispop", "kind": "blog", "weight": 1.5,
     "site": "https://jenesaispop.com",  # Spanish-language pop and indie
     "feed": "https://jenesaispop.com/feed/", "parse": titled(r"^(?P<artist>[^/:]+?) / (?P<album>[^/:]+)$")},
    {"id": "muzikalia", "name": "Muzikalia", "kind": "blog", "weight": 1.0,
     "site": "https://muzikalia.com",  # Spanish-language reviews
     "feed": "https://muzikalia.com/feed/", "parse": titled(r"^(?P<artist>[^:(]+?) – (?P<album>.+ \([^)]+\))$", skip=r"\d\d/\d\d/\d\d")},
    {"id": "nme", "name": "NME", "kind": "blog", "weight": 1.5,
     "site": "https://www.nme.com/reviews/album",
     "feed": "https://www.nme.com/reviews/album/feed",
     "parse": titled(r"^(?P<artist>.+?) – [‘'](?P<album>.+)[’'] (?:EP )?review\b")},
    {"id": "diy", "name": "DIY", "kind": "blog", "weight": 1.5,
     "site": "https://diymag.com/reviews/album-reviews",
     "feed": "https://diymag.com/reviews/feed", "category": "Album Reviews", "parse": titled(DASH)},
    {"id": "uncut", "name": "Uncut", "kind": "blog", "weight": 1.5,
     "site": "https://www.uncut.co.uk/reviews/",
     "feed": "https://www.uncut.co.uk/reviews/feed/",
     "parse": titled(r"^(?P<artist>[^:]+?)[’']s? (?P<album>.+?) reviewed\b")},
    {"id": "spectrum-culture", "name": "Spectrum Culture", "kind": "blog", "weight": 1.0,
     "site": "https://spectrumculture.com/category/music/",
     "feed": "https://spectrumculture.com/category/music/feed/",
     "parse": titled(r"^(?P<artist>[^:]+): (?P<album>[^:]+)$",
                     skip=r"^concert review|^interview|^revisit|^rediscover|^holy hell|^discography|^bargain bin|^from the vaults|^oeuvre|^playlist")},
    {"id": "spill", "name": "Spill Magazine", "kind": "blog", "weight": 1.0,
     "site": "https://spillmagazine.com/category/reviews/album-reviews/",
     "feed": "https://spillmagazine.com/category/reviews/album-reviews/feed/", "parse": spill},
    {"id": "mxdwn", "name": "mxdwn", "kind": "blog", "weight": 1.0,
     "site": "https://music.mxdwn.com/category/reviews/",
     "feed": "https://music.mxdwn.com/category/reviews/feed/",
     "parse": titled(r"^Album Review: (?P<artist>.+?) [–-] (?P<album>.+)$")},
    # Headlines that are sentences: the record is read from the post's tags and link (see `tagged`).
    {"id": "rolling-stone", "name": "Rolling Stone", "kind": "blog", "weight": 1.5,
     "site": "https://www.rollingstone.com/music/music-album-reviews/",
     "feed": "https://www.rollingstone.com/music/music-album-reviews/feed/", "category": "Album Reviews",
     "parse": tagged(skip=r"box(?:ed)? set|reissue|anniversary|deluxe")},
    {"id": "variety", "name": "Variety", "kind": "blog", "weight": 1.5,
     "site": "https://variety.com/v/music/album-reviews/",
     "feed": "https://variety.com/v/music/album-reviews/feed/", "category": "Album Reviews",
     "parse": tagged(skip=r"box(?:ed)? set|reissue|anniversary|deluxe")},
    {"id": "albumism", "name": "Albumism", "kind": "blog", "weight": 1.5,
     "site": "https://albumism.com/reviews",
     "feed": "https://albumism.com/reviews?format=rss", "parse": tagged(skip=r"anniversary|turns \d+|tribute|retrospective")},
    {"id": "popmatters-picks", "name": "PopMatters Picks", "kind": "blog", "weight": 2.0, "family": "popmatters",
     "site": "https://www.popmatters.com/category/music/music-reviews",
     "feed": "https://www.popmatters.com/category/music/music-reviews/feed", "category": "PopMatters Picks",
     "parse": tagged(skip=r"festival|\blive\b|interview|best .* of|reissue|anniversary")},
    {"id": "popmatters", "name": "PopMatters", "kind": "blog", "weight": 1.0, "family": "popmatters",
     "site": "https://www.popmatters.com/category/music/music-reviews",
     "feed": "https://www.popmatters.com/category/music/music-reviews/feed", "category": "Music Reviews",
     "parse": tagged(skip=r"festival|\blive\b|interview|best .* of|reissue|anniversary")},
    # NPR's New Music Friday: each week's episode notes list the five albums the show is about ("The Starting 5")
    # and five more its critics picked ("The Lightning Round"), one to a line: "- Cameron Winter, 'Live at Carnegie Hall'".
    {"id": "npr-new-music-friday", "name": "NPR New Music Friday", "kind": "blog", "weight": 3.0, "family": "npr",
     "site": "https://www.npr.org/sections/allsongs/", "feed": "https://feeds.npr.org/510019/podcast.xml",
     "title": r"^New Music Friday", "list": listed(NPR_LINE, after=r"The Starting 5", before=r"The Lightning Round")},
    {"id": "npr-critics-picks", "name": "NPR New Music Friday (critics’ picks)", "kind": "blog", "weight": 2.0, "family": "npr",
     "site": "https://www.npr.org/sections/allsongs/", "feed": "https://feeds.npr.org/510019/podcast.xml",
     "title": r"^New Music Friday", "list": listed(NPR_LINE, after=r"The Lightning Round")},
    # The Line of Best Fit's feed has carried only news since late 2026, so its reviews are read from its albums
    # page. Each review's page says which album it is, when it came out and what it scored, in the data it carries
    # for search engines (see `read_review`). That data leaves the artist out, so `artist` is where the page links to them.
    {"id": "line-of-best-fit", "name": "The Line of Best Fit", "kind": "blog", "weight": 1.5,
     "site": "https://www.thelineofbestfit.com/albums",
     "feed": "https://www.thelineofbestfit.com/albums", "listing": linked(r"^https://www\.thelineofbestfit\.com/albums/[a-z0-9-]+$"),
     "page": {"artist": r'href="[^"]*/artists/[^"]+">\s*([^<]+?)\s*</a>'}},
    # No Ripcord: every review, and the ones it tags "Highly Rated" or "Believe the Hype" as its picks.
    {"id": "no-ripcord-picks", "name": "No Ripcord Picks", "kind": "blog", "weight": 2.5, "family": "no-ripcord",
     "site": "https://www.noripcord.com/reviews",
     "feed": "https://www.noripcord.com/feed", "any_category": ["Highly Rated", "Believe The Hype"],
     "parse": titled(DASH, skip=r"round-up|best albums|missed")},
    {"id": "no-ripcord", "name": "No Ripcord", "kind": "blog", "weight": 1.0, "family": "no-ripcord",
     "site": "https://www.noripcord.com/reviews",
     "feed": "https://www.noripcord.com/feed", "category": "Reviews",
     "parse": titled(DASH, skip=r"round-up|best albums|missed")},
    {"id": "rockdelux", "name": "Rockdelux", "kind": "blog", "weight": 2.0, "family": "rockdelux",
     "site": "https://www.rockdelux.com/es/discos",  # Spanish, since 1984
     "feed": "https://www.rockdelux.com/feed", "category": "albumes", "parse": rockdelux},
    # Spanish reviews: the headline is only the album, the link reads artist-album.
    {"id": "mondo-sonoro", "name": "Mondo Sonoro", "kind": "blog", "weight": 1.5,
     "site": "https://www.mondosonoro.com/criticas/discos-musica/",
     "feed": "https://www.mondosonoro.com/criticas/feed/", "category": "Discos", "parse": slug_named},
    # A shop's new arrivals, as Hard Wax is: dozens a day, so it weighs little by itself and mostly
    # adds its voice to what others picked. Its many reissues are left out by what the blurb says.
    {"id": "boomkat", "name": "Boomkat", "kind": "curator", "weight": 0.8,
     "site": "https://boomkat.com/new-releases",
     "feed": "https://boomkat.com/new-releases.rss",
     "parse": titled(r"^(?P<artist>[^:]+?) - (?P<album>.+)$", skip=r"^various|^V/A"),
     "skip_description": r"reissue|repress|remaster|back in (?:print|stock|circulation)|anniversary|originally (?:released|issued)|"
                         r"first time on vinyl|first ever vinyl|archiv|\b(?:19[5-9]\d|20[01]\d)\b"},

    # Rock
    {"id": "fire-note", "name": "The Fire Note", "kind": "blog", "weight": 1.5, "genres": ["rock", "indie"],
     "site": "https://thefirenote.com",
     "feed": "https://thefirenote.com/feed/", "parse": titled(r"^(?P<artist>[^:]+): (?P<album>.+?) \[Album Review\]$")},
    {"id": "at-the-barrier", "name": "At The Barrier", "kind": "blog", "weight": 1.5, "genres": ["rock", "folk"],
     "site": "https://atthebarrier.com",
     "feed": "https://atthebarrier.com/feed/", "parse": titled(r"^(?P<artist>[^:]+?) – (?P<album>.+?): (?:Album|EP) Review$")},

    # Indie, folk and DIY
    {"id": "post-trash", "name": "Post-Trash", "kind": "curator", "weight": 2.0, "genres": ["indie"],
     "site": "https://post-trash.com",
     "feed": "https://post-trash.com/news?format=rss",
     "parse": titled(r"^(?P<artist>.+?) - " + QUOTED + r"(?P<album>.+?)" + QUOTED + r"(?: LP| EP)? \| Album Review")},
    {"id": "various-small-flames", "name": "Various Small Flames", "kind": "curator", "weight": 2.0, "genres": ["folk", "indie"],
     "site": "https://varioussmallflames.co.uk",
     "feed": "https://varioussmallflames.co.uk/feed/", "parse": titled(DASH, skip=r"weekly listening|interview|premiere")},
    {"id": "klof", "name": "KLOF Mag", "kind": "blog", "weight": 2.0, "genres": ["folk"],
     "site": "https://klofmag.com",
     "feed": "https://klofmag.com/feed/",
     "parse": titled(DASH, skip=r"KLOF No|announce|premiere|video|interview|\blive\b|tour|shares?\b")},
    {"id": "guardian-folk", "name": "The Guardian Folk Album of the Month", "kind": "blog", "weight": 3.0, "family": "guardian",
     "genres": ["folk"], "site": "https://www.theguardian.com/music/series/folk-album-of-the-month",
     "feed": "https://www.theguardian.com/music/series/folk-album-of-the-month/rss",
     "parse": titled(r"^(?P<artist>[^:]+): (?P<album>.+?) (?:album )?review\b", skip=r"^various artists")},

    # Country and Americana
    {"id": "saving-country-music", "name": "Saving Country Music", "kind": "curator", "weight": 2.0, "genres": ["country"],
     "site": "https://savingcountrymusic.com",
     "feed": "https://savingcountrymusic.com/feed/",
     "parse": titled(r"^Album Review – (?P<artist>.+?)[’']s? [“\"](?P<album>.+?)[”\"]")},
    {"id": "americana-highways", "name": "Americana Highways", "kind": "blog", "weight": 1.5, "genres": ["country", "folk"],
     "site": "https://americanahighways.org",
     "feed": "https://americanahighways.org/feed/",
     "parse": titled(r"^REVIEW: (?P<artist>.+?) [“\"](?P<album>.+?)[”\"]")},
    {"id": "no-depression", "name": "No Depression", "kind": "blog", "weight": 1.5, "genres": ["country", "folk"],
     "site": "https://www.nodepression.com/album-reviews/",
     "feed": "https://www.nodepression.com/feed/", "category": "Album Reviews", "parse": no_depression},
    {"id": "americana-uk", "name": "Americana UK", "kind": "blog", "weight": 1.5, "genres": ["country", "folk"],
     "site": "https://americana-uk.com/category/reviews",
     "feed": "https://americana-uk.com/category/reviews/feed",
     "parse": titled(r"^(?P<artist>[^:]+?) [“\"](?P<album>.+?)[”\"]$", skip=r"^live review|classic clips|video|track")},

    # Punk and emo
    {"id": "the-alternative", "name": "The Alternative", "kind": "blog", "weight": 2.0, "genres": ["punk", "indie"],
     "site": "https://www.getalternative.com",
     "feed": "https://www.getalternative.com/feed/",
     "parse": titled(r"^Review: (?P<artist>.+?) – " + QUOTED + r"(?P<album>.+?)" + QUOTED + r"$")},
    {"id": "dying-scene", "name": "Dying Scene", "kind": "blog", "weight": 1.5, "genres": ["punk"],
     "site": "https://dyingscene.com",
     "feed": "https://dyingscene.com/feed/", "category": "album reviews",  # "DS Album Review: The Brickbats Are Back…", tagged with the band
     "parse": tagged(skip=r"^(?!DS (?:Album|Record) Review)")},
    {"id": "louder-than-war", "name": "Louder Than War", "kind": "blog", "weight": 1.0, "genres": ["punk", "rock"],
     "site": "https://louderthanwar.com",
     "feed": "https://louderthanwar.com/feed/",
     "parse": titled(r"^(?P<artist>[^:]+): (?P<album>.+?) [–-] album review")},

    # Metal and heavy
    {"id": "angry-metal-guy", "name": "Angry Metal Guy", "kind": "blog", "weight": 1.5, "genres": ["metal"],
     "site": "https://www.angrymetalguy.com",
     "feed": "https://www.angrymetalguy.com/feed/", "parse": titled(r"^(?P<artist>[^:]+?) – (?P<album>.+?) Review$")},
    {"id": "last-rites", "name": "Last Rites", "kind": "blog", "weight": 1.5, "genres": ["metal"],
     "site": "https://yourlastrites.com",
     "feed": "https://yourlastrites.com/feed/", "parse": titled(r"^(?P<artist>[^:]+?) – (?P<album>.+?) Review$")},
    {"id": "heavy-blog", "name": "Heavy Blog Is Heavy", "kind": "blog", "weight": 1.5, "genres": ["metal"],
     "site": "https://www.heavyblogisheavy.com",
     "feed": "https://www.heavyblogisheavy.com/feed/",
     "parse": titled(r"^(?P<artist>[^:/]+?) - (?P<album>[^:]+)$", skip=r"premiere|roundup|reviews|picks|playlist")},
    {"id": "sleeping-shaman", "name": "The Sleeping Shaman", "kind": "blog", "weight": 1.5, "genres": ["metal"],
     "site": "https://www.thesleepingshaman.com",
     "feed": "https://www.thesleepingshaman.com/feed/",
     "parse": titled(r"^Review: (?P<artist>.+?) [‘'](?P<album>.+)[’']$")},
    {"id": "toilet-ov-hell", "name": "Toilet ov Hell", "kind": "blog", "weight": 1.5, "genres": ["metal"],
     "site": "https://www.toiletovhell.com/category/reviews/",
     "feed": "https://www.toiletovhell.com/category/reviews/feed/", "parse": titled(r"^Review: (?P<artist>.+?) – +(?P<album>.+)$")},
    {"id": "echoes-and-dust", "name": "Echoes and Dust", "kind": "blog", "weight": 1.0, "genres": ["metal", "rock"],
     "site": "https://echoesanddust.com",
     "feed": "https://echoesanddust.com/feed/", "parse": titled(DASH, skip=r" at |\blive\b|interview|premiere")},
    {"id": "everything-is-noise", "name": "Everything Is Noise", "kind": "blog", "weight": 1.5,
     "site": "https://everythingisnoise.net",
     "feed": "https://everythingisnoise.net/feed/",
     "parse": titled(r"^(?P<artist>[^:]+?) – " + QUOTED + r"(?P<album>.+?)" + QUOTED + r"$")},

    # Hip-hop and R&B
    {"id": "rapreviews", "name": "RapReviews", "kind": "blog", "weight": 1.5, "genres": ["hiphop"],
     "site": "https://www.rapreviews.com",
     "feed": "https://www.rapreviews.com/feed/", "parse": titled(r"^(?P<artist>.+?) :: (?P<album>.+)$")},
    {"id": "shatter-the-standards", "name": "Shatter the Standards", "kind": "curator", "weight": 2.0, "genres": ["hiphop", "rnb"],
     "site": "https://www.shatterthestandards.com",
     "feed": "https://www.shatterthestandards.com/feed",
     "parse": titled(r"^Album Review: (?P<album>.+) by (?P<artist>.+)$")},
    {"id": "grown-up-rap", "name": "Grown Up Rap", "kind": "curator", "weight": 2.0, "genres": ["hiphop"], "family": "grown-up-rap",
     "site": "https://grownuprap.com",
     "feed": "https://grownuprap.com/feed/",
     "parse": titled(r"^(?P<artist>.+?) – [‘'](?P<album>.+?)[’']$")},  # singles say "(video)" or "feat." after the title
    {"id": "monkeyboxing", "name": "Monkeyboxing", "kind": "curator", "weight": 1.5, "genres": ["rnb", "hiphop"],
     "site": "https://www.monkeyboxing.com",  # funk, soul, breaks and hip-hop
     "feed": "https://www.monkeyboxing.com/feed/", "parse": titled(r"^(?P<artist>[^:]+): +(?P<album>.+?) (?:LP|EP)$")},
    {"id": "underground-hip-hop-blog", "name": "Underground Hip Hop Blog", "kind": "blog", "weight": 1.5, "genres": ["hiphop"],
     "site": "https://undergroundhiphopblog.com/albums/",
     "feed": "https://undergroundhiphopblog.com/feed/", "category": "Albums",
     "parse": tagged(skip=r"^(?!.*\((?:album|ep|mixtape) review\))")},
    {"id": "word-is-bond", "name": "The Word Is Bond", "kind": "blog", "weight": 1.5, "genres": ["hiphop"],
     "site": "https://www.thewordisbond.com",
     "feed": "https://www.thewordisbond.com/feed/",
     "parse": titled(r"^(?P<artist>.+?) – [‘'](?P<album>.+)[’'] \[Album Review\]$")},

    # Jazz
    {"id": "guardian-jazz", "name": "The Guardian Jazz Album of the Month", "kind": "blog", "weight": 3.0, "family": "guardian",
     "genres": ["jazz"], "site": "https://www.theguardian.com/music/series/jazz-album-of-the-month",
     "feed": "https://www.theguardian.com/music/series/jazz-album-of-the-month/rss",
     "parse": titled(r"^(?P<artist>[^:]+): (?P<album>.+?) (?:album )?review\b", skip=r"^various artists")},
    {"id": "jazz-trail", "name": "Jazz Trail", "kind": "curator", "weight": 2.0, "genres": ["jazz"],
     "site": "https://jazztrail.net",
     "feed": "https://jazztrail.net/blog?format=rss", "parse": titled(r"^(?P<artist>.+?) - (?P<album>.+)$")},
    {"id": "free-jazz", "name": "The Free Jazz Collective", "kind": "curator", "weight": 2.0, "genres": ["jazz"],
     "site": "https://www.freejazzblog.org",
     "feed": "https://www.freejazzblog.org/feeds/posts/default?max-results=50",
     "parse": titled(r"^(?P<artist>[^:]+?) - (?P<album>.+ \([^)]*\d{4}\))")},
    {"id": "uk-vibe", "name": "UK Vibe", "kind": "blog", "weight": 2.0, "genres": ["jazz"],
     "site": "https://ukvibe.org",
     "feed": "https://ukvibe.org/feed/",  # only records it gave 4 or 5 out of 5
     "parse": titled(r"^(?P<artist>.+?) [‘'](?P<album>.+?)[’'] .*\b[45]/5\s*$")},
    {"id": "uk-jazz-news", "name": "UK Jazz News", "kind": "blog", "weight": 1.5, "genres": ["jazz"],
     "site": "https://ukjazznews.com",
     "feed": "https://ukjazznews.com/feed/", "parse": titled(r"^(?P<artist>[^:]+?) – [‘'](?P<album>.+?)[’']$")},

    # Electronic, ambient and experimental
    {"id": "first-floor", "name": "First Floor", "kind": "curator", "weight": 2.0, "genres": ["electronic"],
     "site": "https://firstfloor.substack.com",
     "feed": "https://firstfloor.substack.com/feed", "parse": titled(DASH, skip=r"^First Floor #")},
    {"id": "igloo", "name": "Igloo Magazine", "kind": "blog", "weight": 1.5, "genres": ["electronic"],
     "site": "https://igloomag.com",
     "feed": "https://igloomag.com/feed", "parse": titled(r"^(?P<artist>.+?) :: (?P<album>.+)$", skip=r"^V/A|^various")},
    {"id": "electronic-sound", "name": "Electronic Sound", "kind": "blog", "weight": 1.5, "genres": ["electronic"],
     "site": "https://www.electronicsound.co.uk/reviews/",
     "feed": "https://electronicsound.co.uk/feed/", "parse": electronic_sound},
    {"id": "inverted-audio-reviews", "name": "Inverted Audio", "kind": "curator", "weight": 2.0, "genres": ["electronic"],
     "family": "inverted-audio", "site": "https://inverted-audio.com/review/",
     "feed": "https://inverted-audio.com/review/feed/",
     "parse": titled(r"^(?P<artist>[^:]+): (?P<album>[^:]+)$", skip=r"^various|^V/A")},
    {"id": "a-closer-listen", "name": "A Closer Listen", "kind": "curator", "weight": 2.0, "genres": ["ambient"],
     "site": "https://acloserlisten.com",
     "feed": "https://acloserlisten.com/feed/", "parse": titled(r"^(?P<artist>.+?) ~ (?P<album>.+)$", skip=r"^V/A|^various")},
    {"id": "headphone-commute", "name": "Headphone Commute", "kind": "curator", "weight": 2.0, "genres": ["ambient"],
     "site": "https://headphonecommute.com",
     "feed": "https://headphonecommute.com/feed/",
     "parse": titled(DASH, skip=r"interview|featured artist|\bmix\b|headphone commute|in the studio")},

    {"id": "freq", "name": "Freq", "kind": "curator", "weight": 2.0, "genres": ["ambient"],
     "site": "https://freq.org.uk/reviews/",  # experimental, ambient and outsider records, from the UK
     "feed": "https://freq.org.uk/feed/", "category": "album review", "parse": titled(DASH)},
    {"id": "foxy-digitalis", "name": "Foxy Digitalis", "kind": "curator", "weight": 2.0, "genres": ["ambient"],
     "site": "https://foxydigitalis.zone/category/the-capsule-garden/",  # tapes and small-run records
     "feed": "https://foxydigitalis.zone/feed/", "title": r"^The Capsule Garden", "list": capsule_garden},

    {"id": "hard-wax", "name": "Hard Wax", "kind": "curator", "weight": 1.0, "genres": ["electronic"],
     "site": "https://hardwax.com/this-week/",  # the Berlin shop's new arrivals: techno, jungle, footwork, dubstep, dub techno
     "feed": "https://hardwax.com/feeds/news/",
     "parse": titled(r"^(?P<artist>[^:]+): (?P<album>.+)$", skip=r"^various|^V/A"),
     "skip_description": r"reggae|roots|dancehall|rocksteady|lovers rock|\bska\b|calypso|gospel"},  # its reggae racks aren't electronic
    {"id": "ban-ban-ton-ton", "name": "Ban Ban Ton Ton", "kind": "curator", "weight": 2.0, "genres": ["electronic"],
     "site": "https://banbantonton.com",  # Balearic and downtempo
     "feed": "https://banbantonton.com/feed/",
     "parse": titled(r"^(?P<artist>[^/:]+?) / (?P<album>[^/]+?) / .+$", skip=r"^looking for|interview|\bmix\b")},
    {"id": "acid-stag", "name": "Acid Stag", "kind": "blog", "weight": 1.5, "genres": ["electronic"], "family": "acid-stag",
     "site": "https://acidstag.com",
     "feed": "https://acidstag.com/feed/", "parse": titled(r"^(?P<artist>.+?) – (?P<album>.+?) \((?:LP|EP)\)$")},
    {"id": "ambientblog", "name": "Ambientblog", "kind": "curator", "weight": 2.0, "genres": ["ambient"],
     "site": "https://www.ambientblog.net",
     "feed": "https://www.ambientblog.net/blog/feed/",
     "parse": titled(DASH, skip=r"overview|dreamscenes|introducing|liminal state|\bmix\b")},

    # Soul and beats
    {"id": "twisted-soul", "name": "Twisted Soul", "kind": "curator", "weight": 2.0, "genres": ["rnb", "jazz"], "family": "twisted-soul",
     "site": "https://twistedsoulmusic.org",
     "feed": "https://twistedsoulmusic.org/feed", "parse": titled(r"^Album: (?P<artist>.+?) – (?P<album>.+)$")},

    # Classical
    {"id": "guardian-classical", "name": "The Guardian Classical", "kind": "blog", "weight": 2.0, "family": "guardian",
     "genres": ["classical"], "site": "https://www.theguardian.com/music/classical-music-and-opera+tone/albumreview",
     "feed": "https://www.theguardian.com/music/classical-music-and-opera+tone/albumreview/rss",
     "parse": titled(r"^(?P<artist>[^:]+): (?P<album>.+?) (?:album )?review\b", skip=r"^various artists")},
    {"id": "i-care-if-you-listen", "name": "I Care If You Listen", "kind": "blog", "weight": 1.5, "genres": ["classical"],
     "site": "https://icareifyoulisten.com",
     "feed": "https://icareifyoulisten.com/feed/",
     "parse": titled(r"^Review: (?P<artist>.+?) [“\"](?P<album>.+?)[”\"]$")},
    {"id": "musicweb", "name": "MusicWeb International", "kind": "blog", "weight": 1.5, "genres": ["classical"],
     "site": "https://musicwebinternational.com",
     "feed": "https://musicwebinternational.com/feed/", "parse": titled(r"^(?P<artist>[^:]+): (?P<album>.+ \([^)]+\))$")},
    {"id": "classic-review", "name": "The Classic Review", "kind": "blog", "weight": 1.5, "genres": ["classical"],
     "site": "https://theclassicreview.com",  # "Review: Composer – Work – Performers": the performers are who Apple lists it under
     "feed": "https://theclassicreview.com/feed/",
     "parse": titled(r"^Review: [^–]+ – (?P<album>.+?) – (?P<artist>[^,–]+)")},

    # Global
    {"id": "beehype", "name": "beehype", "kind": "curator", "weight": 2.0, "genres": ["global"], "family": "beehype",
     "site": "https://beehy.pe",  # the best new music from each country
     "feed": "https://beehy.pe/feed/", "parse": titled(r"^[^:]+: (?P<artist>.+?) – [“\"](?P<album>.+?)[”\"] (?:LP|EP)$")},
    {"id": "the-native", "name": "The NATIVE", "kind": "blog", "weight": 2.0, "genres": ["global"],
     "site": "https://thenativemag.com",
     "feed": "https://thenativemag.com/feed/", "parse": native_review},  # its reviews feed stopped in Oct 2025; they're in the main one
]

SONG_SOURCES = [
    {"id": "pitchfork-bnt", "name": "Pitchfork Best New Track", "kind": "blog", "weight": 3.0, "family": "pitchfork",
     "site": "https://pitchfork.com/reviews/best/tracks/",
     "feed": "https://pitchfork.com/feed/reviews/best/tracks/rss", "parse": pitchfork_track},
    {"id": "pitchfork-tracks", "name": "Pitchfork Tracks", "kind": "blog", "weight": 1.5, "family": "pitchfork",
     "site": "https://pitchfork.com/reviews/tracks/",
     "feed": "https://pitchfork.com/feed/feed-track-reviews/rss", "parse": pitchfork_track},
    {"id": "gorilla-vs-bear", "name": "Gorilla vs. Bear", "kind": "curator", "weight": 2.5,
     "site": "https://www.gorillavsbear.net",
     "feed": "https://www.gorillavsbear.net/feed/", "parse": gorilla_vs_bear},
    {"id": "stereogum-songs", "name": "Stereogum", "kind": "blog", "weight": 1.5,
     "site": "https://www.stereogum.com/category/music/",
     "feed": "https://www.stereogum.com/category/music/feed/", "parse": stereogum_song},
    # Radio stations' own picks: a weekly playlist chosen by BBC 6 Music's team, and two public stations' Song of the Day.
    {"id": "bbc-6music", "name": "BBC Radio 6 Music Playlist", "kind": "curator", "weight": 2.0,
     "site": "https://www.bbc.co.uk/programmes/articles/5JDPyPdDGs3yCLdtPhGgWM7/bbc-radio-6-music-playlist",
     "feed": "https://www.bbc.co.uk/programmes/articles/5JDPyPdDGs3yCLdtPhGgWM7/bbc-radio-6-music-playlist",
     "listing": bbc_playlist, "parse": titled(r"^(?P<artist>.+?) - (?P<album>.+)$")},
    {"id": "the-current", "name": "The Current Song of the Day", "kind": "curator", "weight": 2.0,
     "site": "https://www.thecurrent.org/",
     "feed": "https://feeds.publicradio.org/public_feeds/song-of-the-day/rss/rss",
     "parse": titled(r"^(?P<artist>.+?) - (?P<album>.+)$")},
    {"id": "kutx", "name": "KUTX Song of the Day", "kind": "curator", "weight": 1.5,
     "site": "https://kutx.org/category/song-of-the-day/",
     "feed": "https://kutx.org/category/song-of-the-day/feed/",
     "parse": titled(r"^(?P<artist>[^:]+): [“\"](?P<album>[^”\"]+)[”\"]", skip=r"\[(?:KUTX )?live|live in studio|live at")},
    {"id": "rockdelux-songs", "name": "Rockdelux Song of the Day", "kind": "blog", "weight": 2.0, "family": "rockdelux",
     "site": "https://www.rockdelux.com/es/actualidad",
     "feed": "https://www.rockdelux.com/feed", "category": "cancion-del-dia", "parse": rockdelux_song},
    {"id": "boom-bap-nation", "name": "Boom Bap Nation", "kind": "curator", "weight": 1.5, "genres": ["hiphop"],
     "site": "https://boombapnation.com",  # underground and boom-bap rap: "Homeboy Sandman x Jack Splash x Masta Ace Drop Track “Signal”"
     "feed": "https://boombapnation.com/feed/",
     "parse": titled(r"^(?P<artist>.+?)[’']? (?:drops?|releases?|shares?|unveils?|premieres?) .*?[“\"](?P<album>[^”\"]+)[”\"]",
                     skip=r"\b(?:album|LP|EP|tape|mixtape)\s+[“\"]")},  # a post about a whole record
    {"id": "raven-sings-the-blues", "name": "Raven Sings the Blues", "kind": "curator", "weight": 2.0, "genres": ["rock"],
     "site": "https://www.ravensingstheblues.com",
     "feed": "https://www.ravensingstheblues.com/feed/",
     "parse": titled(r"^(?P<artist>.+?) – [“\"](?P<album>.+?)[”\"]$")},
    {"id": "singles-jukebox", "name": "The Singles Jukebox", "kind": "curator", "weight": 2.0, "genres": ["pop"],
     "site": "https://www.thesinglesjukebox.com",
     "feed": "https://www.thesinglesjukebox.com/?feed=rss2", "parse": titled(r"^(?P<artist>.+?) – (?P<album>.+)$")},
    {"id": "bias-list", "name": "The Bias List", "kind": "curator", "weight": 1.5, "genres": ["pop"],
     "site": "https://thebiaslist.com",
     "feed": "https://thebiaslist.com/feed/",
     "parse": titled(r"^(?:Song Review|Buried Treasure): (?P<artist>.+?) – (?P<album>.+)$")},
    {"id": "chorus-fm", "name": "Chorus.fm", "kind": "blog", "weight": 1.0, "genres": ["punk"],
     "site": "https://chorus.fm",
     "feed": "https://chorus.fm/feed/", "parse": titled(r"^(?P<artist>[^:]+?) – [“\"](?P<album>.+?)[”\"]")},
    {"id": "inverted-audio", "name": "Inverted Audio", "kind": "curator", "weight": 1.5, "genres": ["electronic"],
     "family": "inverted-audio", "site": "https://inverted-audio.com",
     "feed": "https://inverted-audio.com/feed/", "parse": titled(r"^Premiere: (?P<artist>.+?) – (?P<album>.+)$")},
    {"id": "scandipop", "name": "Scandipop", "kind": "curator", "weight": 1.5, "genres": ["pop"],
     "site": "https://www.scandipop.co.uk",
     "feed": "https://www.scandipop.co.uk/feed/", "parse": titled(r"^(?P<artist>[^:]+?) – (?P<album>.+)$", skip=r"interview|playlist|album")},
    {"id": "grown-up-rap-songs", "name": "Grown Up Rap", "kind": "curator", "weight": 1.5, "genres": ["hiphop"], "family": "grown-up-rap",
     "site": "https://grownuprap.com",
     "feed": "https://grownuprap.com/feed/",
     "parse": titled(r"^(?P<artist>.+?) – [‘'](?P<album>.+?)[’'] (?:\(video\)|feat\.)")},
    {"id": "beehype-songs", "name": "beehype", "kind": "curator", "weight": 2.0, "genres": ["global"], "family": "beehype",
     "site": "https://beehy.pe",
     "feed": "https://beehy.pe/feed/", "parse": titled(r"^[^:]+: (?P<artist>.+?) – [“\"](?P<album>.+?)[”\"]$")},
    {"id": "rhythm-passport", "name": "Rhythm Passport", "kind": "curator", "weight": 1.5, "genres": ["global"],
     "site": "https://rhythmpassport.com",
     "feed": "https://www.rhythmpassport.com/feed/", "parse": titled(r"^Daily Discovery: (?P<artist>.+?) – (?P<album>.+)$")},
    {"id": "world-a-reggae", "name": "World A Reggae", "kind": "blog", "weight": 1.5, "genres": ["global"],
     "site": "https://www.worldareggae.com",  # titles read "Song – Artist"
     "feed": "https://www.worldareggae.com/feed/",
     "parse": titled(r"^(?P<album>[^:]+?) – (?P<artist>[^(]+?)(?: \(.*\))?$", skip=r"interview|festival|album|riddim")},
    {"id": "ransom-note", "name": "The Ransom Note", "kind": "curator", "weight": 2.0, "genres": ["electronic"],
     "site": "https://www.theransomnote.com",
     "feed": "https://www.theransomnote.com/feed/", "parse": titled(r"^Premiere: (?P<artist>.+?) – (?P<album>.+)$")},
    {"id": "bolting-bits", "name": "Bolting Bits", "kind": "curator", "weight": 1.5, "genres": ["electronic"],
     "site": "https://boltingbits.com",  # house
     "feed": "https://boltingbits.com/feed/",
     "parse": titled(r"^(?P<artist>[^:]+?) ?[–-] ?(?P<album>.+ \[[^\]]+\])$", skip=r"times & tunes|\bmix\b|interview")},
    {"id": "trommel", "name": "Trommel", "kind": "curator", "weight": 1.5, "genres": ["electronic"],
     "site": "https://trommelmusic.com",  # minimal and house
     "feed": "https://trommelmusic.com/feed/",
     "parse": titled(r"^Premiere: (?:[A-D]\d – )?(?P<artist>.+?) – (?P<album>.+ \[[^\]]+\])$")},
    {"id": "trance-attack", "name": "Trance Attack", "kind": "blog", "weight": 1.5, "genres": ["electronic"],
     "site": "https://www.tranceattack.net",
     "feed": "https://www.tranceattack.net/feed/",
     "parse": titled(r"^(?P<artist>[^:]+?) – (?P<album>.+)$", skip=r"\(\d\d\.\d\d\.\d{4}\)|\bmix\b|interview")},  # radio shows carry a date
    {"id": "stereofox", "name": "Stereofox", "kind": "curator", "weight": 1.5, "genres": ["electronic"],
     "site": "https://www.stereofox.com",  # beats and downtempo
     "feed": "https://www.stereofox.com/feed/", "parse": titled(r"^(?P<artist>[^:]+?) – (?P<album>.+)$", skip=r"interview|playlist")},
    {"id": "acid-stag-songs", "name": "Acid Stag", "kind": "blog", "weight": 1.5, "genres": ["electronic"], "family": "acid-stag",
     "site": "https://acidstag.com",
     "feed": "https://acidstag.com/feed/", "parse": titled(r"^(?P<artist>.+?) – [‘'](?P<album>.+?)[’']$")},
    {"id": "twisted-soul-songs", "name": "Twisted Soul", "kind": "curator", "weight": 2.0, "genres": ["rnb", "jazz"], "family": "twisted-soul",
     "site": "https://twistedsoulmusic.org",
     "feed": "https://twistedsoulmusic.org/feed", "parse": titled(r"^(?P<artist>.+?) – (?P<album>.+?) \(TS Premiere\)$")},
]

FAMILIES = {s["id"]: s.get("family", s["id"]) for s in SOURCES + SONG_SOURCES}
PICKS = {s["id"] for s in SOURCES + SONG_SOURCES if s["weight"] >= PICK_WEIGHT}
LISTS = {s["id"] for s in SOURCES + SONG_SOURCES if "list" in s or "post" in s}
SOURCE_GENRES = {s["id"]: s.get("genres", []) for s in SOURCES + SONG_SOURCES}

LISTENERS = {"id": "listenbrainz", "name": "ListenBrainz listeners", "kind": "listeners",
             "site": "https://listenbrainz.org/statistics/"}

# ---------------------------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------------------------


def log(*args):
    if VERBOSE:
        print(*args, file=sys.stderr)


class FetchError(RuntimeError):
    """A request that failed, with the HTTP status when there was one (0 when the site didn't answer)."""
    def __init__(self, message, status=0):
        super().__init__(message)
        self.status = status


# The Cloudflare relay (relay/ and the README's "The Cloudflare relay"): a few sites turn away every request from
# GitHub's servers with a 403 but answer the same bot from anywhere else. When the relay is set up, a 403 is asked
# again through it. It asks as the same named bot, only where robots.txt allows, and passes back any bot check.
RELAY_URL = os.environ.get("UNEARTH_RELAY_URL", "").strip().rstrip("/")
RELAY_TOKEN = os.environ.get("UNEARTH_RELAY_TOKEN", "").strip()
# Only these sites are ever asked again through the relay. Each was checked by hand first: it answers this bot (same
# User-Agent) from an ordinary connection and turns away only GitHub's servers, whatever the User-Agent, so the block is
# on GitHub's address range and not aimed at us. A site that refuses this bot by name, by robots.txt or with a bot check
# everyone gets never goes on the list. Keep in step with SITES in relay/src/relay.js (the relay enforces it too).
RELAY_SITES = {"firstfloor.substack.com", "boomkat.com", "www.boomkat.com"}
# What the relay did this run, site by site: {"firstfloor.substack.com": {"ok": 2, "refused": 0}}.
RELAYED = {}


def fetch(url, timeout=30, accept="*/*", headers=()):
    """Downloads a URL, asking through the Cloudflare relay when GitHub's servers are turned away (403) and the relay is
    set up. A request that carries its own headers (an API key) never goes through the relay."""
    try:
        return fetch_direct(url, timeout, accept, headers)
    except FetchError as error:
        if (error.status != 403 or headers or not (RELAY_URL and RELAY_TOKEN) or url.startswith(RELAY_URL)
                or (urllib.parse.urlsplit(url).hostname or "").lower() not in RELAY_SITES):
            raise
        return fetch_via_relay(url, timeout, accept, error)


def fetch_via_relay(url, timeout, accept, original):
    site = urllib.parse.urlsplit(url).netloc
    tally = RELAYED.setdefault(site, {"ok": 0, "refused": 0, "why": []})
    address = f"{RELAY_URL}/fetch?url={urllib.parse.quote(url, safe='')}"
    try:
        data = relay_once(address, timeout, accept, headers=(f"Authorization: Bearer {RELAY_TOKEN}",))
    except Exception as error:
        tally["refused"] += 1
        tally["why"].append(f"{urllib.parse.urlsplit(url).path or '/'}: {error}")
        log(f"  relay couldn't read {url} either: {error}")
        raise original from error  # the site's own answer is the one that counts
    tally["ok"] += 1
    log(f"  read {url} through the relay")
    return data


def relay_once(address, timeout, accept, headers):
    """One request to the relay. Unlike `fetch_once` it keeps the relay's answer when it says no, so the log can say
    why: the relay's own refusal (`X-Relay-Refused`: robots, challenge, not-listed) and what the site answered it.
    It retries as `fetch_once` does. Headers and body go to files: curl adds each try's headers to the header file but
    starts the body afresh, so the last block of headers belongs to the body that's kept."""
    if not shutil.which("curl"):
        return fetch_once(address, timeout, accept, headers)
    with tempfile.TemporaryDirectory() as folder:
        head_file, body_file = os.path.join(folder, "head"), os.path.join(folder, "body")
        result = subprocess.run(
            ["curl", "--silent", "--show-error", "--compressed", "--max-time", str(timeout),
             "--retry", "2", "--retry-max-time", "60", "--dump-header", head_file, "--output", body_file,
             "--user-agent", USER_AGENT, "--header", f"Accept: {accept}", "--header", "@-", address],
            input="\n".join(headers).encode(), capture_output=True)  # the password goes in on stdin, never on the command line
        if result.returncode != 0:
            raise FetchError(result.stderr.decode(errors="replace").strip() or f"curl exit {result.returncode}")
        with open(head_file, "rb") as file:
            blocks = [block for block in file.read().split(b"\r\n\r\n") if block.strip()]
        with open(body_file, "rb") as file:
            body = file.read()
    return relay_answer((blocks[-1] if blocks else b"") + b"\r\n\r\n" + body)


def relay_answer(raw):
    """The body of a relay answer (headers, a blank line, then the body), or a FetchError that says why it said no."""
    head, _, body = raw.partition(b"\r\n\r\n")
    lines = head.decode(errors="replace").split("\r\n")
    status = int(re.search(r"\s(\d{3})", lines[0]).group(1)) if lines and re.search(r"\s(\d{3})", lines[0]) else 0
    fields = {k.strip().lower(): v.strip() for k, _, v in (line.partition(":") for line in lines[1:])}
    if 200 <= status < 300:
        return body
    refused, site_said = fields.get("x-relay-refused"), fields.get("x-relay-status")
    why = f"relay answered {status}"
    if refused:
        why += f" ({refused})"
    if site_said:
        why += f", the site answered it {site_said}"
    elif not refused:
        why += f": {body[:80].decode(errors='replace').strip()}"
    raise FetchError(why, status)


def fetch_direct(url, timeout=30, accept="*/*", headers=()):
    """Downloads a URL, trying once more after a pause if it fails: with this many feeds,
    one of them hiccups on most days. A site that says it's busy (429, 503) is given the time it asks for."""
    try:
        return fetch_once(url, timeout, accept, headers)
    except FetchError as error:
        if error.status in (401, 403, 404, 410):
            raise  # asking again won't change the answer
        time.sleep(3)
        return fetch_once(url, timeout, accept, headers)
    except Exception:
        time.sleep(3)
        return fetch_once(url, timeout, accept, headers)


def fetch_once(url, timeout=30, accept="*/*", headers=()):
    """Downloads a URL with curl, falling back to Python's own client if curl isn't installed.

    curl is used on purpose: Bandcamp's bot filter serves an HTML check page (not the feed) to
    Python's built-in client from cloud servers, but serves the feed normally to curl.
    Either way the job says who it is in the User-Agent and never pretends to be a browser.
    curl's own retry waits as long as a 429 or 503 answer's Retry-After asks, up to a minute.
    """
    if shutil.which("curl"):
        result = subprocess.run(
            ["curl", "--silent", "--show-error", "--fail", "--location", "--compressed", "--max-time", str(timeout),
             "--retry", "2", "--retry-max-time", "60",
             "--user-agent", USER_AGENT, "--header", f"Accept: {accept}",
             *(["--header", "@-"] if headers else []), url],  # other headers (an API key) go in on stdin, never on the command line
            input="\n".join(headers).encode() if headers else None, capture_output=True)
        if result.returncode != 0:
            message = result.stderr.decode(errors="replace").strip() or f"curl exit {result.returncode}"
            status = re.search(r"returned error: (\d{3})", message)
            raise FetchError(message, int(status.group(1)) if status else 0)
        return result.stdout
    return fetch_with_urllib(url, timeout, accept=accept, headers=headers)


def fetch_with_urllib(url, timeout=30, redirects=5, accept="*/*", headers=()):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept,
                                                   **dict(h.split(": ", 1) for h in headers)})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        # Older Pythons don't follow 307/308 redirects on their own.
        target = error.headers.get("Location")
        if error.code in (307, 308) and target and redirects > 0:
            return fetch_with_urllib(urllib.parse.urljoin(url, target), timeout, redirects - 1, accept, headers)
        raise FetchError(f"HTTP {error.code}", error.code) from error


def slugify(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


# What a tracklist or list writes where it doesn't know a name: "?", "(?)", "-", "…", "*". A name made only of these
# is no name at all (see `key`).
PLACEHOLDER = r"[\s?¿\-‐‑‒–—―.…()\[\]{}/\\*_,'\"‘’“”:;|]*"


def key(artist, album):
    """Same idea as the app's matchKey: ignore case, accents, punctuation, '(Deluxe)' and a leading 'The'.
    Letters of any alphabet are kept, and so is a bracket the title opens with: "(Don't Fear) The Reaper".
    A name that is nothing but symbols keeps them, so it doesn't vanish: the band "@" (whose "Autosmile" is on 4AD),
    "!!!", Ed Sheeran's "÷". Only placeholders such as "?" or "(?)" come out empty."""
    def clean(s):
        # "WOR$T GIRL IN AMERICA" is "Worst Girl in America" on most lists, and "A$AP" is "ASAP".
        s = unicodedata.normalize("NFKD", s.replace("$", "s")).lower().strip()
        s = re.sub(r"(?<!^)[\(\[].*$", "", s)
        s = re.sub(r"^the\s+", "", s)
        words = re.sub(r"[\W_]", "", s)
        if words or re.fullmatch(PLACEHOLDER, s):
            return words
        return re.sub(r"[\s|]", "", s)
    return clean(album) + "|" + clean(artist)


ARTIST_JOINS = r",|&|\bfeat(?:uring)?\b\.?|\bft\b\.?|\bvs\b\.?|\bx\b|\band\b|\bmeets\b"


def artist_names(artist):
    """The separate names in "A, B & C feat. D", as written, first-named first."""
    return [name.strip() for name in re.split(ARTIST_JOINS, artist, flags=re.I) if key(name, "") != "|"]


# " & The Dark Clouds", " and the Charm", " with His Orchestra": a backing band named after the lead.
BACKING = r"\s+(?:&|\+|\band\b|\bwith\b)\s+(?:the|his|her|their)\s+\S.*$"


def lead_artist(artist):
    """The name before a backing band: "Johnny Blue Skies & The Dark Clouds" is "Johnny Blue Skies", which is how
    Apple Music often credits the record. Only a band that starts "the", "his", "her" or "their" is taken off, so
    "Simon & Garfunkel" and "Belle and Sebastian" stay whole; anything else comes back as it was."""
    lead = re.sub(BACKING, "", artist or "", flags=re.I).strip()
    return lead if lead and key(lead, "") != "|" else artist


# What tracklists put where a name isn't known.
NOBODY = {"", "unknown", "unknownartist", "various", "variousartists", "id", "tba"}


def nameless(artist, song):
    """A tracklist row with no real artist or title ("Unknown Artist", "(?)", "ID"): nothing to look up or count."""
    title, name = key(artist, song).split("|")
    return name in NOBODY or title in {"", "id", "unknown"}


def parse_date(text):
    if not text:
        return None
    text = text.replace(" Sept ", " Sep ")  # DIY writes September its own way
    try:
        return email.utils.parsedate_to_datetime(text).astimezone(dt.timezone.utc)
    except (TypeError, ValueError):
        pass
    try:
        return dt.datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(dt.timezone.utc)
    except ValueError:
        return None


def feed_items(xml_bytes):
    """Yields {title, link, date, image} for RSS and Atom feeds."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        # A feed that uses web-page entities XML doesn't know (DIY's "&nbsp;"): spell them as numbers and try again.
        def numbered(m):
            character = html.unescape(m.group(0).decode())
            return f"&#{ord(character)};".encode() if len(character) == 1 else b""
        xml_bytes = re.sub(rb"&(?!(?:amp|lt|gt|quot|apos);)[A-Za-z][A-Za-z0-9]*;", numbered, xml_bytes)
        # and a bare "&" in an address (Toilet ov Hell's image links: "?fit=710%2C375&ssl=1") as "&amp;"
        root = ET.fromstring(re.sub(rb"&(?!#?\w+;)", b"&amp;", xml_bytes))
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag not in ("item", "entry"):
            continue
        item = {"title": "", "link": "", "date": None, "image": None, "description": "", "text": "", "html": "", "categories": []}
        for child in element:
            name = child.tag.rsplit("}", 1)[-1]
            if name == "category":
                item["categories"].append((child.attrib.get("term") or child.text or "").strip())
            elif name == "title":
                item["title"] = html.unescape((child.text or "").strip())
            elif name == "link":
                item["link"] = child.attrib.get("href") or (child.text or "").strip() or item["link"]
            elif name in ("pubDate", "published", "updated", "date") and not item["date"]:
                item["date"] = parse_date((child.text or "").strip())
            elif name in ("description", "summary") and not item["description"]:
                item["description"] = re.sub(r"<[^>]+>", " ", html.unescape(child.text or ""))[:400]
                # The same with its line breaks kept, for posts that list records one to a line.
                item["text"] = re.sub(r"<[^>]+>", " ", re.sub(r"(?i)<br\s*/?>|</p>|</li>|</div>", "\n", html.unescape(child.text or "")))[:8000]
            elif name == "encoded" and not item["html"]:  # content:encoded, the whole post, for posts that name records in headings
                item["html"] = html.unescape(child.text or "")[:60000]
            elif name == "thumbnail" and child.attrib.get("url"):
                item["image"] = child.attrib["url"]
        yield item


# ---------------------------------------------------------------------------------------------
# Collecting mentions
# ---------------------------------------------------------------------------------------------


def read_feed(address):
    """The items in one feed, or the error that stopped it. A feed is read only where robots.txt allows, as a page is."""
    try:
        if not allowed(address):
            raise RuntimeError(keep_out_reason(address))
        data = fetch(address, accept=FEED_ACCEPT)
        if data.lstrip()[:15].lower().startswith((b"<!doctype html", b"<html")):
            raise RuntimeError("got a web page instead of a feed (the site may be turning this client away)")
        return list(feed_items(data.lstrip()))  # a few sites put a blank line before the XML
    except Exception as error:  # one broken feed shouldn't stop the others
        return error


def read_listing(address, listing):
    """The items a web page lists (see `listing` in SOURCES), or the error that stopped it. Read only where
    robots.txt allows, as a feed is. A listing that needs an API key says so with `listing.headers`."""
    try:
        if not allowed(address):
            raise RuntimeError(keep_out_reason(address))
        headers = listing.headers() if hasattr(listing, "headers") else ()
        if headers is None:
            raise RuntimeError("needs an API key (see README)")
        return listing(fetch(address, accept=PAGE_ACCEPT, headers=headers).decode(errors="replace"), address)
    except Exception as error:
        return error


ROBOTS = {}
# Why a site's robots.txt couldn't be read, for the status line: "keep out" alone hid whether the site said so.
ROBOTS_WHY = {}


class RobotsRules:
    """A robots.txt read the way RFC 9309 says (Python's own `urllib.robotparser` doesn't): a blank line doesn't end a
    group (so Chorus.fm's "Disallow: /feed/", written below a blank line, counts), groups for the same agent add up,
    `*` and `$` work in paths, and the longest matching rule wins, Allow winning a tie. A group is found by the name
    before any version ("DeepCutsUnearth/1.2"), and the spellings Google accepts ("User agent", "Dissallow") count."""

    def __init__(self, lines):
        self.groups = []  # (agents, [(allow, path), …])
        agents, rules, in_agents = [], [], False
        for raw in lines:
            line = raw.split("#", 1)[0].strip().lstrip("\ufeff")  # a file saved with a byte order mark
            if ":" in line:
                field, value = (part.strip() for part in line.split(":", 1))
            elif len(line.split()) == 2:  # "Disallow /feed/": Google takes a space for the colon when that's all there is
                field, value = line.split()
            else:
                continue
            field = re.sub(r"[\s_-]", "", field.lower())  # "User-agent", "User agent", "useragent"
            field = {"dissallow": "disallow", "dissalow": "disallow", "disalow": "disallow"}.get(field, field)
            if field == "useragent":
                if not in_agents:
                    agents, rules = [], []
                    self.groups.append((agents, rules))
                # The name before any "/1.2": a group for "DeepCutsUnearth/1.2" is a group for the job.
                # "*" alone is everyone; "*AI*" is no one's name, so it isn't (beehy.pe bars "*AI*" only).
                agents.append("*" if value.split()[:1] == ["*"] else re.match(r"[A-Za-z_-]*", value).group(0).lower())
                in_agents = True
            elif field in ("allow", "disallow"):
                if self.groups:
                    rules.append((field == "allow", value))
                in_agents = False
            # Anything else (Sitemap, Crawl-delay, Content-Signal…) neither starts nor ends a group, as Google reads it.

    def can_fetch(self, agent, url):
        token = re.match(r"[A-Za-z_-]*", agent).group(0).lower()
        mine = [rules for agents, rules in self.groups if token in agents]
        if not mine:
            mine = [rules for agents, rules in self.groups if "*" in agents]
        parts = urllib.parse.urlsplit(url)
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        best = None  # (length, allow)
        for rules in mine:
            for allow, pattern in rules:
                if not pattern:
                    continue  # "Disallow:" with nothing after it allows everything
                anchored = pattern.endswith("$")
                regex = ".*".join(re.escape(urllib.parse.unquote(piece)) for piece in pattern.rstrip("$").split("*"))
                if re.match(regex + ("$" if anchored else ""), urllib.parse.unquote(path)):
                    if best is None or len(pattern) > best[0] or (len(pattern) == best[0] and allow):
                        best = (len(pattern), allow)
        return best is None or best[1]


def keep_out_reason(url):
    parts = urllib.parse.urlsplit(url)
    return ROBOTS_WHY.get(f"{parts.scheme}://{parts.netloc}", "robots.txt asks this job to keep out")


def allowed(url):
    """Whether the site's robots.txt lets this job read the page, read the way RFC 9309 says: a site with no
    robots.txt (404, 410 or another 4xx) allows everything, one that refuses to show it (401, 403), asks the job to
    slow down (429) or can't be reached allows nothing. Asked once per site per run."""
    parts = urllib.parse.urlsplit(url)
    site = f"{parts.scheme}://{parts.netloc}"
    if site not in ROBOTS:
        ROBOTS_WHY.pop(site, None)
        try:
            ROBOTS[site] = RobotsRules(fetch(site + "/robots.txt", accept="text/plain,*/*").decode(errors="replace").splitlines())
        except FetchError as error:
            # 429 (too many requests) is the site saying "not now", so it keeps the job out as a 5xx would, as Google does.
            if 400 <= error.status < 500 and error.status not in (401, 403, 429):
                ROBOTS[site] = RobotsRules([])  # no robots.txt: nothing is off limits
            else:
                ROBOTS[site] = None
                ROBOTS_WHY[site] = f"robots.txt couldn't be read ({error.status or error}), so this job keeps out"
        except Exception as error:
            ROBOTS[site] = None
            ROBOTS_WHY[site] = f"robots.txt couldn't be read ({error}), so this job keeps out"
    return bool(ROBOTS[site]) and ROBOTS[site].can_fetch(USER_AGENT, url)


def review_data(page, artist_pattern=None):
    """The album a review page says it's about and its score as a share of full marks, from the schema.org
    data pages carry for search engines: a MusicAlbum with a review, or a Review of one. When that leaves the
    artist out, `artist_pattern` finds the name elsewhere on the page. None of the review's own words are kept."""
    def things(node):
        if isinstance(node, dict):
            yield node
            for value in node.values():
                yield from things(value)
        elif isinstance(node, list):
            for value in node:
                yield from things(value)

    for block in re.findall(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", page, re.S | re.I):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for thing in things(data):
            album, review = None, None
            if thing.get("@type") == "MusicAlbum" and isinstance(thing.get("review"), dict):
                album, review = thing, thing["review"]
            elif thing.get("@type") == "Review" and isinstance(thing.get("itemReviewed"), dict) \
                    and thing["itemReviewed"].get("@type") == "MusicAlbum":
                album, review = thing["itemReviewed"], thing
            if not album or not album.get("name"):
                continue
            by, rating, score = album.get("byArtist"), review.get("reviewRating") or {}, None
            try:
                low = float(rating.get("worstRating", 0))
                score = (float(rating["ratingValue"]) - low) / (float(rating.get("bestRating", 5)) - low)
            except (KeyError, TypeError, ValueError, ZeroDivisionError):
                pass
            elsewhere = re.search(artist_pattern, page) if artist_pattern else None
            published = review.get("datePublished") or album.get("datePublished") or \
                (re.search(r'"datePublished"\s*:\s*"([^"]+)"', page) or [None, None])[1]
            return {"album": html.unescape(album["name"]).strip(),
                    "date": published,
                    "artist": html.unescape(by["name"] if isinstance(by, dict) and by.get("name")
                                            else elsewhere.group(1) if elsewhere else "").strip(),
                    "score": round(score, 3) if score is not None else None}
    return None


def read_review(item, pages, now, budget, how):
    """What a review's page says: {artist, album, score}, or None. Each page is read once and the answer kept
    in memory.json; a run reads only a few new ones (`budget`), a second apart, and only where robots.txt allows."""
    url, stamp = item["link"], now.strftime("%Y-%m-%dT%H:%M:%SZ")
    known = pages.get(url)
    if known is None:
        if budget[0] <= 0 or not allowed(url):
            return None
        budget[0] -= 1
        try:
            known = review_data(fetch(url, accept=PAGE_ACCEPT).decode(errors="replace"), how.get("artist")) or {}
            time.sleep(1)
        except Exception as error:
            log(f"  couldn't read {url}: {error}")
            return None  # not kept: tried again next run
        pages[url] = {**known, "at": stamp}
        known = pages[url]
    return known if known.get("album") and known.get("artist") else None


def read_post(item, pages, now, budget, records_of):
    """The records a post lists on its own page, when the feed carries only its headline (Bandcamp Daily's monthly
    "The Best Hip-Hop on Bandcamp"). Read once and kept in memory.json like a review page, under the same rules."""
    url, stamp = item["link"], now.strftime("%Y-%m-%dT%H:%M:%SZ")
    known = pages.get(url)
    if known is None:
        if budget[0] <= 0 or not allowed(url):
            return []
        budget[0] -= 1
        try:
            known = {"records": records_of(fetch(url, accept=PAGE_ACCEPT).decode(errors="replace"))}
            time.sleep(1)
        except Exception as error:
            log(f"  couldn't read {url}: {error}")
            return []
        pages[url] = {**known, "at": stamp}
    return [tuple(record) for record in known.get("records", [])]


def score_factor(score):
    """What a review's score does to its weight: a low one isn't a recommendation, a high one counts for more."""
    if score is None:
        return 1.0
    if score < LOW_SCORE:
        return 0
    return GREAT_SCORE[1] if score >= GREAT_SCORE[0] else GOOD_SCORE[1] if score >= GOOD_SCORE[0] else 1.0


def blog_mentions(now, sources, pages=None):
    """Every record the sources' feeds name. `pages` is what review pages said on earlier runs (see `read_review`)."""
    pages = {} if pages is None else pages
    budget = [MAX_PAGES]
    mentions, status = [], {}
    addresses = list(dict.fromkeys(s["feed"] for s in sources if "listing" not in s))  # sources that share a feed ask for it once
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        feeds = dict(zip(addresses, pool.map(read_feed, addresses)))
    for source in sources:
        if "listing" in source:
            feeds[source["feed"]] = read_listing(source["feed"], source["listing"])
    for source in sources:
        items = feeds[source["feed"]]
        if isinstance(items, Exception):
            status[source["id"]] = f"failed: {items}"
            log(f"  {source['id']}: FAILED {items}")
            continue
        found = 0
        for item in items:
            if found >= source.get("top", len(items)):  # `top`: only the first few of a feed that's in order of merit
                break
            undated = not item["date"] and "page" in source  # a listed review whose page says when it came out
            if not undated and (not item["date"] or (now - item["date"]).days > source.get("keep_days", LONG_WINDOW_DAYS)):
                continue
            if "category" in source and source["category"] not in item["categories"]:
                continue
            if "any_category" in source and not set(source["any_category"]) & set(item["categories"]):
                continue
            if "title" in source and not re.search(source["title"], item["title"], re.I):
                continue
            if "skip_description" in source and re.search(source["skip_description"], item["description"], re.I):
                continue
            factor = 1.0
            if "list" in source:
                records = source["list"](item)
            elif "post" in source:
                records = read_post(item, pages, now, budget, source["post"])
            elif "page" in source:
                review = read_review(item, pages, now, budget, source["page"])
                if review and undated:
                    # Pages read before reviews kept their date have none: when the job first read them, from the
                    # feed while they were new, is close enough.
                    item = {**item, "date": parse_date(review["date"] or "") if "date" in review else parse_date(review.get("at"))}
                    if not item["date"] or (now - item["date"]).days > LONG_WINDOW_DAYS:
                        continue
                factor = score_factor(review.get("score")) if review else 0
                records = [(review["artist"], review["album"])] if factor else []
            else:
                records = [source["parse"](item)]
            for artist, album in filter(None, records):
                mentions.append({"source": source["id"], "artist": artist, "album": album, "url": item["link"],
                                 "date": item["date"], "image": item["image"], "weight": source["weight"] * factor,
                                 **({"factor": factor} if factor != 1 else {})})
                found += 1
        status[source["id"]] = f"{found} found"
        log(f"  {source['id']}: {found} found in {len(items)} items")
    return mentions, status


def hand_picks(sources, now, path=None):
    """Picks copied by hand into hand_picks.json from outlets that turn the job away: each a mention from that
    outlet, weighed as its feed's would be, for as long as one read from its feed would count. Picks whose
    outlet isn't one of `sources` (a song outlet's, when reading albums) are for the other list.
    Returns the mentions and what was wrong with any pick that couldn't be used, so a typo never stops a build."""
    try:
        with open(path or HAND_PICKS, encoding="utf-8") as file:
            picks = json.load(file)
    except FileNotFoundError:
        return [], []
    except ValueError as error:
        return [], [f"hand_picks.json isn't valid JSON ({error})"]
    picks = picks.get("picks", []) if isinstance(picks, dict) else picks
    if not isinstance(picks, list):
        return [], ['"picks" should be a list: [ {…}, {…} ]']
    weights = {s["id"]: s["weight"] for s in sources}
    known = {s["id"] for s in SOURCES + SONG_SOURCES}
    found, problems = [], []
    for number, pick in enumerate(picks, 1):
        if not isinstance(pick, dict):
            problems.append(f"pick {number} isn't a {{…}} entry")
            continue
        text = str(pick.get("date", ""))
        date = parse_date(text + "T12:00:00Z") if re.fullmatch(r"\d{4}-\d\d-\d\d", text) else None
        if not isinstance(pick.get("source"), str) or pick["source"] not in known:
            problems.append(f"pick {number}: no outlet with the id {pick.get('source')!r}")
        elif not all(isinstance(pick.get(field), str) and pick[field].strip() for field in ("artist", "title")):
            problems.append(f"pick {number}: needs an artist and a title, each in quotes")
        elif pick.get("url") is not None and not (isinstance(pick["url"], str) and re.fullmatch(r"https?://\S+", pick["url"])):
            problems.append(f"pick {number}: the url should start with https://")
        elif not date:
            problems.append(f"pick {number}: the date should read YYYY-MM-DD")
        elif pick["source"] in weights and (now - date).days <= LONG_WINDOW_DAYS and date <= now + dt.timedelta(days=1):
            found.append({"source": pick["source"], "artist": pick["artist"].strip(), "album": pick["title"].strip(),
                          "url": pick.get("url"), "date": date, "image": None, "weight": weights[pick["source"]]})
    return found, problems


def remember(fresh, remembered, sources, now):
    """Adds mentions from earlier runs that have scrolled out of their feed but are still inside the window.
    A source that has been removed takes its old mentions with it; weights are today's."""
    weights = {s["id"]: s["weight"] for s in sources}
    keep = {s["id"]: s.get("keep_days", LONG_WINDOW_DAYS) for s in sources}
    def post(m):  # one post is one mention, except for a source that lists several records in a post
        return (m["source"], m.get("url")) + ((key(m["artist"], m["album"]),) if m["source"] in LISTS else ())
    seen = {post(m) for m in fresh}
    merged = list(fresh)
    for old in remembered:
        date = parse_date(old.get("date"))
        if old.get("source") not in weights or post(old) in seen:
            continue
        if not date or (now - date).days > keep[old["source"]]:
            continue
        seen.add(post(old))
        merged.append({"source": old["source"], "artist": old["artist"], "album": old["album"], "url": old.get("url"),
                       "date": date, "image": old.get("image"), "weight": weights[old["source"]] * old.get("factor", 1),
                       **({"factor": old["factor"]} if "factor" in old else {})})
    return merged


def listener_trends(kind):
    """Albums (or songs) whose listening last week is well above their monthly average.
    Skips the very top (already on every chart), small audiences, and anything that isn't
    in the monthly list (without a baseline there's no way to tell it's rising)."""
    entity, name_field = ("release-groups", "release_group_name") if kind == "album" else ("recordings", "track_name")

    def top(range_name, count):
        url = f"https://api.listenbrainz.org/1/stats/sitewide/{entity}?range={range_name}&count={count}"
        rows = json.loads(fetch(url, timeout=60))["payload"][entity.replace("-", "_")]
        merged = {}
        for row in rows:  # the same album can appear more than once, under different editions
            if not row.get("artist_name") or not row.get(name_field):
                continue
            k = key(row["artist_name"], row[name_field])
            merged.setdefault(k, {"artist": row["artist_name"], "album": row[name_field], "listens": 0})
            merged[k]["listens"] += row["listen_count"]
        return merged

    week, month = top("week", 1000), top("month", 1000)
    ranked = sorted(week.items(), key=lambda kv: -kv[1]["listens"])
    trends = []
    for rank, (k, item) in enumerate(ranked):
        monthly = month.get(k, {}).get("listens", 0)
        if rank < 40 or item["listens"] < 300 or not monthly:
            continue
        momentum = item["listens"] / max(monthly / 4.3, 1)
        if momentum >= 1.4:
            trends.append({**item, "momentum": round(min(momentum, 4.3), 2)})
    trends.sort(key=lambda a: -(a["momentum"] * math.log10(a["listens"])))
    return trends[:60]


# ---------------------------------------------------------------------------------------------
# Radio: what DJs at listener-supported stations are playing
# ---------------------------------------------------------------------------------------------
#
# Each reader returns one row per song played: {artist, song, album, year, broadcast, at}.
# `broadcast` names one show on one day, so "played on four different shows" can be told
# from "one DJ played it four times". `year` is the release year when the station gives it.


def bare(title):
    """triple j adds notes in square brackets: "Green Honda [triple j live recording, …]"."""
    return re.sub(r"\s*\[[^\]]*\]\s*$", "", title or "").strip()


def kexp_plays(now):
    cutoff, plays = now - dt.timedelta(days=RADIO_DAYS), []
    url = "https://api.kexp.org/v2/plays/?limit=200"
    for _ in range(16):  # about a week at 200 a page
        page = json.loads(fetch(url, timeout=60))
        for row in page.get("results", []):
            at = parse_date(row.get("airdate"))
            if row.get("play_type") != "trackplay" or not at or not row.get("artist") or not row.get("song"):
                continue
            if at < cutoff:
                return plays
            plays.append({"artist": row["artist"], "song": row["song"], "album": row.get("album") or "",
                          "year": (row.get("release_date") or "")[:4] or None,
                          "broadcast": str(row.get("show")), "at": at})
        url = page.get("next")
        if not url:
            break
    return plays


def kcrw_plays(now):
    """Eclectic 24 (the music channel) and the DJs' live shows, a day at a time."""
    plays, failures = [], []
    today = now - dt.timedelta(hours=8)  # the station's day is Los Angeles's, and asking for tomorrow is an error
    for back in range(RADIO_DAYS + 1):
        day = today - dt.timedelta(days=back)
        for channel in ("Music", "Simulcast"):
            try:
                rows = json.loads(fetch(f"https://tracklist-api.kcrw.com/{channel}/date/{day:%Y/%m/%d}?page_size=500", timeout=60))
            except Exception as error:  # one missing day shouldn't lose the week
                failures.append(error)
                continue
            for row in rows:
                at = parse_date(row.get("datetime"))
                if not at or not row.get("title") or not row.get("artist") or row["artist"].startswith("["):  # "[BREAK]"
                    continue
                plays.append({"artist": row["artist"], "song": row["title"], "album": row.get("album") or "",
                              "year": row.get("year") or None,
                              "broadcast": f"{row.get('program_title')} {row.get('date')}", "at": at})
    if not plays and failures:
        raise failures[0]
    return plays


def triple_j_plays(now):
    start, plays = now - dt.timedelta(days=RADIO_DAYS), []
    for offset in range(0, 3000, 100):  # 100 is the most it gives at once
        url = ("https://music.abcradio.net.au/api/v1/plays/search.json?station=triplej&limit=100"
               f"&offset={offset}&from={start:%Y-%m-%dT%H:%M:%SZ}&to={now:%Y-%m-%dT%H:%M:%SZ}")
        page = json.loads(fetch(url, timeout=60))
        for row in page.get("items", []):
            recording, at = row.get("recording") or {}, parse_date(row.get("played_time"))
            artists = [a["name"] for a in recording.get("artists") or [] if a.get("name")]
            if not at or not artists or not recording.get("title"):
                continue
            release = row.get("release") or {}
            if re.search(r"like a version", release.get("title") or "", re.I):  # the station's own covers series
                release = {}
            # There's no show in the data, so a morning play and an evening play count as two broadcasts.
            plays.append({"artist": " & ".join(artists) if len(artists) < 3 else artists[0],
                          "song": bare(recording["title"]), "album": bare(release.get("title") or ""),
                          "year": release.get("release_year") or None,
                          "broadcast": f"{at:%Y-%m-%d} {at.hour // 6}", "at": at})
        if offset + 100 >= page.get("total", 0):
            break
    return plays


def nts_plays(now):
    """The tracklists of NTS's picked shows and its latest ones. NTS names the artist and song only:
    the album and the year come from Apple afterwards (`fill_in_from_apple`), which matters here
    because much of what NTS plays is old."""
    base = "https://www.nts.live/api/v2"
    episodes = {}
    for row in json.loads(fetch(f"{base}/collections/nts-picks")).get("results", []):
        if row.get("show_alias") and row.get("episode_alias"):
            episodes[f"/shows/{row['show_alias']}/episodes/{row['episode_alias']}"] = parse_date(row.get("broadcast"))
    for offset in range(0, NTS_SHOWS, 12):  # 12 is the most it gives at once
        for row in json.loads(fetch(f"{base}/search/episodes?offset={offset}&limit=12")).get("results", []):
            path = (row.get("article") or {}).get("path")
            if path:
                try:
                    day = dt.datetime.strptime(row.get("local_date") or "", "%d %b %Y").replace(tzinfo=dt.timezone.utc)
                except ValueError:
                    day = None
                episodes.setdefault(path, day)

    def tracklist(path):
        try:
            return json.loads(fetch(f"{base}{path}/tracklist")).get("results", [])
        except Exception:  # some shows have no tracklist
            return []

    plays = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for (path, day), rows in zip(episodes.items(), pool.map(tracklist, episodes)):
            at = day or now
            if (now - at).days > RADIO_DAYS:
                continue
            for row in rows:
                if row.get("artist") and row.get("title") and not nameless(row["artist"], row["title"]):
                    plays.append({"artist": row["artist"], "song": row["title"], "album": "", "year": None,
                                  "broadcast": path, "at": at})
    return plays


RADIO = [
    {"id": "kexp", "name": "KEXP", "kind": "radio", "weight": 2.0,
     "site": "https://www.kexp.org/playlist/", "read": kexp_plays},
    {"id": "kcrw", "name": "KCRW", "kind": "radio", "weight": 2.0,
     "site": "https://www.kcrw.com/playlist", "read": kcrw_plays},
    # triple j plays its favourites far more often than the others, and they're closer to the charts.
    {"id": "triple-j", "name": "triple j", "kind": "radio", "weight": 1.5,
     "site": "https://www.abc.net.au/triplej/featured-music/recently-played", "read": triple_j_plays},
    # NTS's DJs almost never repeat each other, so two shows playing the same song already says something,
    # and one play of something new is a DJ's pick, much as a blog post is: `one_play` is what it weighs.
    {"id": "nts", "name": "NTS Radio", "kind": "radio", "weight": 2.0, "min_spins": 2, "full_at": 4, "one_play": 0.6,
     "site": "https://www.nts.live/latest", "read": nts_plays},
]
RADIO_IDS = {s["id"] for s in RADIO}
STATIONS = {s["id"]: s for s in RADIO}
SOURCE_KINDS = {s["id"]: s["kind"] for s in SOURCES + SONG_SOURCES + RADIO}


def radio_trends(plays_by_station, kind, now, backed=frozenset()):
    """What's getting played: albums (or songs) with a few spins across more than one broadcast,
    or on more than one station. Each comes back with its spins per station.

    At a station whose single plays count (NTS), one play is enough when the record is known to be
    new, or when a blog or curator is behind it too (`backed`, their keys).

    An album counts when DJs are playing more than one track from it: one song on repeat is a
    single doing well, and that belongs in the songs list.
    Anything a station says came out before last year is left out: this is about new music."""
    found = {}
    for station, plays in plays_by_station.items():
        for play in plays:
            title = play["song"] if kind == "song" else play["album"]
            if not title or (kind == "album" and key("", title) == key("", play["song"])):
                continue
            item = found.setdefault(key(play["artist"], title), {"artist": play["artist"], "album": title,
                                                                 "year": None, "stations": {}, "songs": set()})
            item["songs"].add(key("", play["song"]))
            if play.get("year"):
                item["year"] = max(item["year"] or "", str(play["year"]))
            spins = item["stations"].setdefault(station, {"plays": 0, "broadcasts": set(), "last": play["at"]})
            spins["plays"] += 1
            spins["broadcasts"].add(play["broadcast"])
            spins["last"] = max(spins["last"], play["at"])
    trends = []
    for k, item in found.items():
        plays = sum(s["plays"] for s in item["stations"].values())
        broadcasts = sum(len(s["broadcasts"]) for s in item["stations"].values())
        picked = any("one_play" in STATIONS.get(station, {}) for station in item["stations"])
        if kind == "album" and len(item["songs"]) < 2 and not (picked and k in backed):
            continue
        if item["year"] and item["year"] < str(now.year - 1):
            continue
        enough = min(STATIONS.get(station, {}).get("min_spins", RADIO_MIN_SPINS) for station in item["stations"])
        if len(item["stations"]) < 2 and (plays < enough or broadcasts < RADIO_MIN_BROADCASTS):
            if not (picked and (item["year"] or k in backed)):  # a year that got this far is a new one
                continue
        trends.append({"artist": item["artist"], "album": item["album"], "year": item["year"],
                       "stations": {station: {"plays": s["plays"], "last": s["last"].strftime("%Y-%m-%dT%H:%M:%SZ")}
                                    for station, s in item["stations"].items()}})
    trends.sort(key=lambda t: -sum(s["plays"] for s in t["stations"].values()))
    return trends


def fill_in_from_apple(plays_by_station, known, apple_cache, wanted=frozenset()):
    """Gives plays that came without an album (NTS's) the album and year Apple files the song under,
    so they can back an album and old music can be told from new.

    Looking up every song at once would take hours, so each refresh asks about `RADIO_LOOKUPS` of them,
    the promising ones first: artists a blog or curator is writing about (`wanted`, their keys), then
    artists another station is playing, then artists more than one show played, then the rest, newest
    first. Answers are returned (and kept in memory.json) by song, so each is asked once for as long as
    the song stays on the air; a song Apple didn't have is asked about again after two days."""
    elsewhere, shows = set(), {}
    for plays in plays_by_station.values():
        for play in plays:
            artist = key(play["artist"], "")
            if play["album"]:
                elsewhere.add(artist)
            else:
                shows.setdefault(artist, set()).add(play["broadcast"])

    def order(play):
        artist = key(play["artist"], "")
        tier = 0 if artist in wanted else 1 if artist in elsewhere else 2 if len(shows[artist]) > 1 else 3
        return tier, -len(shows[artist]), -play["at"].timestamp()

    resolved, budget = {}, RADIO_LOOKUPS
    bare_plays = [p for plays in plays_by_station.values() for p in plays if not p["album"]]
    for play in sorted(bare_plays, key=order):
        song = key(play["artist"], play["song"])
        if song not in resolved:
            if known.get(song):
                resolved[song] = known[song]
            else:
                if "song:" + song not in apple_cache:  # an answer already saved costs nothing to read again
                    if budget <= 0:
                        continue
                    budget -= 1
                hit = apple_lookup(play["artist"], play["song"], apple_cache, "song", loose=True)
                # "Song - Single" isn't an album; "Name - EP" is, without the label.
                album = re.sub(r" - EP$", "", hit.get("collection") or "") if hit else ""
                resolved[song] = {"album": "" if album.endswith(" - Single") else album, "year": hit["year"]} if hit else None
        if resolved[song]:
            play["album"], play["year"] = resolved[song]["album"], resolved[song]["year"] or None
    return resolved


def read_radio(now, memory, status, apple_cache):
    """This week's radio trends, {"album": […], "song": […]}. The stations are asked every few hours;
    in between, the last answer (kept in memory.json) is used again."""
    saved = memory.get("radio") or {}
    asked = parse_date(saved.get("at"))
    if asked and saved.get("rules") == RADIO_RULES and (now - asked).total_seconds() < RADIO_REFRESH_HOURS * 3600:
        status.update(saved.get("status", {}))
        return saved

    def read(station):
        try:
            return station["read"](now)
        except Exception as error:  # one station being down shouldn't stop the others
            return error

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(RADIO)) as pool:
        answers = list(pool.map(read, RADIO))
    plays, radio_status = {}, {}
    for station, answer in zip(RADIO, answers):
        if isinstance(answer, Exception):
            radio_status[station["id"]] = f"failed: {answer}"
        else:
            plays[station["id"]] = answer
            radio_status[station["id"]] = f"{len(answer)} found"
        log(f"  {station['id']}: {radio_status[station['id']]}")
    # What the blogs and curators had on the last run: their artists are looked up first, and one play of
    # a record they're behind is enough to count.
    written = {kind: [m for m in memory.get(kind, []) if m.get("artist")] for kind in ("album", "song")}
    wanted = {key(m["artist"], "") for mentions in written.values() for m in mentions}
    backed = {kind: {key(m["artist"], m["album"]) for m in mentions} for kind, mentions in written.items()}
    resolved = fill_in_from_apple(plays, saved.get("resolved", {}), apple_cache, wanted)
    log(f"  {sum(1 for r in resolved.values() if r)} of {len(resolved)} songs without an album found on Apple")
    fresh = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "rules": RADIO_RULES, "status": radio_status, "resolved": resolved,
             "album": radio_trends(plays, "album", now, backed["album"]),
             "song": radio_trends(plays, "song", now, backed["song"])}
    # A station that failed keeps what it had last time, so one bad afternoon doesn't empty its picks.
    failed = {station for station, result in radio_status.items() if result.startswith("failed")}
    for kind in ("album", "song"):
        known = {key(t["artist"], t["album"]): t for t in fresh[kind]}
        for old in saved.get(kind, []):
            kept = {station: spins for station, spins in old["stations"].items() if station in failed}
            if kept:
                known.setdefault(key(old["artist"], old["album"]), {**old, "stations": {}})["stations"].update(kept)
        fresh[kind] = list(known.values())
    memory["radio"] = fresh
    status.update(radio_status)
    return fresh


def radio_mentions(trends):
    """One mention per station that's playing it. A handful of spins counts for about half
    a station's weight, ten or more for all of it (fewer at a station that rarely repeats itself).
    A single play counts only where the station says what it's worth (`one_play`)."""
    weights = STATIONS
    mentions = []
    for trend in trends:
        for station, spins in trend["stations"].items():
            if station not in weights:
                continue
            weight = weights[station]["weight"] * min(1.0, math.sqrt(spins["plays"] / weights[station].get("full_at", 10)))
            if spins["plays"] == 1:
                weight = weights[station].get("one_play", weight)
            mentions.append({"source": station, "artist": trend["artist"], "album": trend["album"],
                             "url": weights[station]["site"], "date": parse_date(spins["last"]), "image": None,
                             "weight": round(weight, 3),
                             "plays": spins["plays"], "year": trend.get("year")})
    return mentions


def only_radio(entry):
    return bool(entry["mentions"]) and all(m["source"] in RADIO_IDS for m in entry["mentions"]) and not entry.get("listeners")


def only_picks(entry):
    """Radio-only, and every station behind it is one whose single plays count (NTS)."""
    return only_radio(entry) and all("one_play" in STATIONS[m["source"]] for m in entry["mentions"])


# ---------------------------------------------------------------------------------------------
# Matching to Apple Music (best effort: the app retries anything left unmatched)
# ---------------------------------------------------------------------------------------------


# Lookups asked for on this run. Anything else in the saved cache is dropped, so feed.json doesn't grow forever.
USED_LOOKUPS = set()


def extra_edition(name, title):
    """Whether Apple's name for a record adds an edition the list didn't ask for: "Music, Fashion, Film
    (B-Sides Edition)" for "Music, Fashion, Film". Those can be a later, smaller or region-only release that
    Apple Music doesn't stream, so the plain record is taken whenever Apple has it too."""
    return edition_rank(name, title) == 2


def editions(s):
    """The bracketed editions in a name, worded loosely: "(Deluxe)" and "[Deluxe Edition]" are the same one.
    A guest ("(feat. Jay Mitta)") isn't an edition: Apple puts guests in the title, lists put them with the artist."""
    found = re.findall(r"(?<!^)[\(\[]([^)\]]*)[\)\]]", re.sub(r" - (?:EP|Single)$", "", s))
    found = [e for e in found if not re.match(r"(?i)\s*(?:feat(?:uring)?\b|ft\b|with\b)", e)]
    words = (re.sub(r"\b(?:edition|version|the)\b|[\W_]", "", e.lower()) for e in found)
    return {w for w in words if w}


def cleaned(hit):
    """Whether Apple's record (or song) is the clean edition, with the swearing taken out: Apple has most records
    that swear twice under one name, "explicit" and "cleaned", and the lists and the feed mean the record as made."""
    return "cleaned" in (hit.get("collectionExplicitness"), hit.get("trackExplicitness"))


def edition_rank(name, title):
    """How well Apple's name fits the edition the list asked for: 0 the same edition (or both plain), 1 the plain
    record when the list named an edition, 2 an edition the list didn't name."""
    have, asked = editions(name), editions(title)
    return 2 if have - asked else 0 if have == asked else 1


def reissue(name):
    """Whether Apple's name marks a new edition of an old record ("(Deluxe Edition)", "(Remastered 2026)") rather
    than a new recording ("(Live at Carnegie Hall)")."""
    return bool(re.search(r"[\(\[][^)\]]*\b(?:deluxe|remaster(?:ed)?|anniversary|expanded|bonus|reissue|special|collector'?s)\b",
                          name, re.I))


def recent(hit, name_field="collectionName"):
    """Whether Apple dates a recording this year or last: the years the lists and the feed are about. A performer
    who has recorded a work twice is on them for the new recording. A reissue is dated when it came out, not when
    it was recorded, so it never counts as recent: a deluxe or remastered edition is left to the edition rules."""
    year = (hit.get("releaseDate") or "")[:4]
    return (year.isdigit() and int(year) >= dt.datetime.now(dt.timezone.utc).year - 1
            and not reissue(hit.get(name_field, "")))


def album_by_artist(artist, title, prefer_streaming=False, fits=None):
    """An album found through its artist's page on Apple rather than by search: up to two artists of that name,
    and an album of theirs with the same title ("- EP" and "- Single" aside, a single only when nothing else fits).
    With `prefer_streaming`, an edition Apple Music streams comes before one it only sells (see `streaming`), and
    the answer says whether the album it settles on streams. `fits` (Apple's album → whether it may be taken) leaves
    out the rest before any of that is asked."""
    term = urllib.parse.quote_plus(artist)
    artists = json.loads(fetch(f"https://itunes.apple.com/search?media=music&entity=musicArtist&limit=5&term={term}")).get("results", [])
    time.sleep(3.2)
    wanted = key("", title)
    for found in [a for a in artists if key(a["artistName"], "") == key(artist, "") or same_credit(a["artistName"], artist)][:2]:
        albums = json.loads(fetch(f"https://itunes.apple.com/lookup?id={found['artistId']}&entity=album&limit=200")).get("results", [])
        time.sleep(3.2)
        same = [a for a in albums if a.get("wrapperType") == "collection"
                and (key("", re.sub(r" - (?:EP|Single)$", "", a.get("collectionName", ""))) == wanted
                     or same_work(title, a.get("collectionName", "")))]
        # The title itself before a classical record Apple names its own way, then the plainest edition. Among
        # the records named their own way, a recent recording comes before an older one of the same work.
        def looser(a):
            return key("", re.sub(r" - (?:EP|Single)$", "", a["collectionName"])) != wanted

        def rank(a):
            return (a["collectionName"].endswith(" - Single"), looser(a), looser(a) and not recent(a),
                    edition_rank(a["collectionName"], title), cleaned(a), len(a["collectionName"]))
        same.sort(key=rank)
        if fits:
            same = [a for a in same if fits(a)]
        streams = {}
        if same and prefer_streaming:
            # Streaming comes after the title itself and before which edition: it never lifts a single or a
            # classical record named its own way above the title, only one edition of it above another. Nor does it
            # lift another recording of the record ("(Live)", "(Sped Up)") above an edition of the same one.
            streams = streaming([a["collectionId"] for a in same[:STREAM_BATCH]])
            same.sort(key=lambda a: (a["collectionName"].endswith(" - Single"), looser(a),
                                     recordings(a["collectionName"]) != recordings(title),
                                     not streams.get(str(a["collectionId"]), False), cleaned(a)))
        if same:
            hit = same[0]
            return {"id": str(hit["collectionId"]), "artist": hit["artistName"], "album": hit["collectionName"],
                    "artwork": hit.get("artworkUrl100", "").replace("100x100", "600x600"),
                    "year": (hit.get("releaseDate") or "")[:4], "genre": hit.get("primaryGenreName", ""),
                    **({"streams": streams.get(str(hit["collectionId"]), False)} if prefer_streaming else {})}
    return None


# Apple Music can have a record twice, one edition it only sells and one it streams, and the app can't play the first.
# Matched albums are checked for that this many to a look-up, each again after a week (Apple takes records down and
# puts them out again under a new id), and one run makes at most `MAX_STREAM_CHECKS` look-ups for it.
STREAM_BATCH = 8
STREAM_RECHECK_DAYS = 7
MAX_STREAM_CHECKS = 120

# What in a record's name, after the title, makes it another record or another recording rather than another edition
# of the same one: "Mutiny After Midnight (Extended Edition)" is the record "(OG Sequence)" is, "(Live)",
# "(Instrumentals)", "(Sped Up)", "(Clean)", "(Sampler)" and "(Volume 2)" aren't. Apple has all of those under one
# title (Che Noir's "No Validation (Instrumentals)", Dylan's "The 1976 Live Recordings (Volume 1)" to "(Volume 3)").
# Wider than it has to be on purpose: a word wrongly here only leaves an album where it was.
OTHER_RECORDINGS = {
    "live": r"\blive\b|\bunplugged\b|\bin concert\b",
    "instrumental": r"\binstrumentals?\b|\bkaraoke\b|\ba[ -]?cappella\b|\bacapella\b",
    "remix": r"\bremix(?:es|ed)?\b|\brework(?:s|ed)?\b|\bre-?imagined\b|\bredux\b|\bdub\b|\bversions\b",
    # A DJ's mix of the record's tracks. It can still be the record: see `playable_editions`.
    "mix": r"\bmix(?:ed)?\b",
    "acoustic": r"\bacoustic\b|\bstripped\b|\bpiano\b|\borchestral\b|\bsymphonic\b",
    "demo": r"\bdemos?\b|\bsessions?\b|\brehearsals?\b|\bre-?recorded\b|\balternate\b|\balternative\b|\b(?:out)?takes\b",
    "spoken": r"\bcommentary\b|\btrack[ -]by[ -]track\b|\binterviews?\b",
    "speed": r"\bsped[ -]?up\b|\bslowed\b|\breverb\b|\bnightcore\b|\bchopped\b|\bscrewed\b",
    "soundtrack": r"\bsoundtrack\b|\bscore\b",
    "clean": r"\bclean\b|\bedited\b|\bcensored\b",
    "excerpt": r"\bsampler\b|\bhighlights\b|\bexcerpts?\b|\bselections?\b",
}
# Which part of a record in parts: "(Volume 2)", "Vol. 17", "Pt. 2", "(III)", "(IV + V)".
PART = r"\b(?:vol(?:ume)?|part|pt|chapter|act|book|disc|cd)\.?\s*(\d+|[ivx]+)\b"
PARTS_ONLY = r"[\(\[]\s*((?:\d{1,2}|[ivx]+)(?:\s*(?:\+|&|,|and)\s*(?:\d{1,2}|[ivx]+))*)\s*[\)\]]"


def recordings(name):
    """Which of `OTHER_RECORDINGS` a record's name marks it as, and which part it is, from what follows its title
    (where `key` cuts it): nothing for "Mutiny After Midnight (OG Sequence)" or "(Deluxe Edition)", {"live"} for
    "Hurricane (Live in Paris)", {"part 2"} for "The 1976 Live Recordings (Volume 2)"."""
    tail = re.search(r"(?<!^)[\(\[].*$", re.sub(r" - (?:EP|Single)$", "", name or ""))
    words = tail.group(0).lower() if tail else ""
    marks = {mark for mark, pattern in OTHER_RECORDINGS.items() if re.search(pattern, words)}
    marks |= {"part " + n for n in re.findall(PART, words)}
    marks |= {"part " + re.sub(r"\s+", "", n) for n in re.findall(PARTS_ONLY, words)}
    return marks


# A track of a DJ mix, as Apple names it: "Turning (Mixed)", "Psychic Video (DJ - Kicks) [Mixed]".
MIXED_TRACK = r"[\(\[]\s*(?:dj\s+)?mixed\s*[\)\]]"
# Bumped when what counts as streaming changes, so what was remembered under the old rules is asked again.
# 3: whether it's the clean edition is remembered too.
STREAM_RULES = 3


def album_tracks(ids, now=None):
    """What Apple's store says about these albums' tracks, in one look-up: for each, whether Apple Music streams it,
    how many of its tracks are a DJ's mix ("Turning (Mixed)"), and whether it's the clean edition (`cleaned`, with
    the id of the artist Apple credits it to, where their other editions are). An album streams when one of its tracks does, or
    when Apple Music has it but the store doesn't sell it: the store lists no songs for those, though Apple Music plays
    them all (Djrum's "DJ - Kicks: Djrum (DJ Mix)", 33 songs, none of them in the store's answer). An album on sale whose
    tracks don't stream (Johnny Blue Skies' "Mutiny After Midnight (OG Sequence)"; Djrum's 64-song "DJ - Kicks: Djrum",
    its mix and the tracks unmixed together), one not out yet, and one Apple no longer has don't."""
    ids = [str(i) for i in ids][:STREAM_BATCH]
    answer = json.loads(fetch("https://itunes.apple.com/lookup?entity=song&limit=200&id=" + ",".join(ids)))
    time.sleep(3.2)
    found, listed = {}, set()
    tracks = {i: {"streams": False, "mixed": 0} for i in ids}
    for result in answer.get("results", []):
        i = str(result.get("collectionId"))
        if i not in tracks:
            continue
        if result.get("wrapperType") == "collection":
            found[i] = result
        elif result.get("wrapperType") == "track":
            listed.add(i)
            tracks[i]["streams"] |= bool(result.get("isStreamable"))
            tracks[i]["mixed"] += bool(re.search(MIXED_TRACK, result.get("trackName") or "", re.I))
    today = (now or dt.datetime.now(dt.timezone.utc)).strftime("%Y-%m-%d")
    for i, album in found.items():
        if cleaned(album):
            tracks[i].update(cleaned=True, artistId=album.get("artistId"), trackCount=album.get("trackCount"))
        if (i not in listed and album.get("collectionPrice") is None and album.get("trackCount")
                and "" < (album.get("releaseDate") or "")[:10] <= today):
            tracks[i]["streams"] = True  # on Apple Music only
    return tracks


def streaming(ids):
    """Which of these Apple Music albums it streams (see `album_tracks`)."""
    return {i: info["streams"] for i, info in album_tracks(ids).items()}


def explicit_edition(artist_id, title, fits, tracks=None):
    """The record as made, for one matched to Apple's clean edition: an explicit edition of it (`fits`) among the albums
    of the artist Apple credits the clean one to, when Apple Music streams it. The plainest first, and of editions with
    one name the one with as many songs as the clean one (`tracks`: SZA's 42-song "SOS Deluxe: LANA" has a 38-song
    edition too). None when there's none. Two look-ups: the artist's albums, and which of those editions stream."""
    albums = json.loads(fetch(f"https://itunes.apple.com/lookup?id={artist_id}&entity=album&limit=200")).get("results", [])
    time.sleep(3.2)
    same = [a for a in albums if a.get("wrapperType") == "collection" and a.get("collectionExplicitness") == "explicit"
            and fits(a)]
    same.sort(key=lambda a: (edition_rank(a["collectionName"], title), bool(tracks) and a.get("trackCount") != tracks,
                             len(a["collectionName"])))
    if not same:
        return None
    streams = streaming([a["collectionId"] for a in same[:STREAM_BATCH]])
    hit = next((a for a in same[:STREAM_BATCH] if streams.get(str(a["collectionId"]))), None)
    return hit and {"id": str(hit["collectionId"]), "artist": hit["artistName"], "album": hit["collectionName"],
                    "artwork": hit.get("artworkUrl100", "").replace("100x100", "600x600")}


def playable_editions(albums, seen, now, budget):
    """Moves every album matched to an edition Apple Music doesn't stream to one of the same record, by the same artist,
    that it does: "Mutiny After Midnight (OG Sequence)" to "Mutiny After Midnight (Extended Edition)", or a record Apple
    took down and put out again under a new id (Nova Twins' "Parasites & Butterflies") to the new one. Only an album
    with the same title is taken, never a single or another recording of it (`recordings`: live, instrumental, sped
    up…), and a record none of whose editions streams is left as it was. An album matched to Apple's clean edition
    (Olivia Rodrigo's "you seem pretty sad for a girl so in love" with the swearing taken out) moves the same way to
    the explicit one, the record as made, when Apple Music streams that (`explicit_edition`).

    `albums` are the output's entries (title, artist and appleMusicID are Apple's), changed in place. `seen` remembers
    what Apple said about each id ("streams", "at", and "instead": the edition that streams, or None when there's none),
    kept between runs and asked again after `STREAM_RECHECK_DAYS`. Until a fresh look for another edition settles a
    re-asked album that still doesn't stream, the edition it moved to before stands ("was"), so a run whose budget
    runs out after the week's re-asking doesn't put the unplayable edition back for a run. `budget` caps the look-ups
    ([number], as the jobs' other budgets are): what it doesn't reach is checked on a later run. Returns how many
    albums were moved."""
    today = now.strftime("%Y-%m-%d")

    def fresh(i):
        when = parse_date((seen.get(i) or {}).get("at", "") + "T00:00:00Z")
        return when is not None and (now - when).days < STREAM_RECHECK_DAYS and seen[i].get("v") == STREAM_RULES

    ids = list(dict.fromkeys(a["appleMusicID"] for a in albums if a.get("appleMusicID")))
    stale = [i for i in ids if not fresh(i)]
    turned_away = False
    for start in range(0, len(stale), STREAM_BATCH):
        if budget[0] <= 0:
            break
        budget[0] -= 1
        batch = stale[start:start + STREAM_BATCH]
        try:
            answer = album_tracks(batch, now)
        except Exception as error:
            log(f"  streaming check failed: {error}")
            turned_away = True
            break  # a throttled answer: the rest wait for the next run
        for i in batch:
            before = (seen.get(i) or {}).get("instead") or (seen.get(i) or {}).get("was")
            streams, mixed, clean = answer[i]["streams"], answer[i]["mixed"], answer[i].get("cleaned", False)
            seen[i] = {"streams": streams, "at": today, "v": STREAM_RULES, **({"mixed": mixed} if mixed and not streams else {}),
                       **({"cleaned": True, "artistId": answer[i].get("artistId"), "tracks": answer[i].get("trackCount")}
                          if clean else {}),
                       **({"was": before} if before and (clean or not streams) else {})}
    first = {}
    for album in albums:
        first.setdefault(album.get("appleMusicID"), album)
    # One whose look-up failed before goes after the others, so it can't hold them up, and is settled after three tries.
    # After a throttled answer nothing more is asked this run: the next look-up would be turned away too.
    order = [] if turned_away else sorted(ids, key=lambda i: (seen.get(i) or {}).get("failed", 0))
    for i in order:
        record = seen.get(i)
        if not record or (record["streams"] and not record.get("cleaned")) or "instead" in record:
            continue
        album = first[i]
        title = re.sub(r" - (?:EP|Single)$", "", album["title"])

        # A clean edition named so ("(Clean)") is the same recording as the explicit one.
        def fits(other, i=i, title=title, ours=recordings(title) - ({"clean"} if record.get("cleaned") else set()),
                 whole=not album["title"].endswith(" - EP"), mixed=record.get("mixed")):
            """Another edition of the same record: the same title, never a single, nor an EP for an album (Djrum's
            six-song "DJ - Kicks: Djrum - EP" isn't the record), and the same recording, except that the DJ's mix on
            its own stands for a record that holds the mix with its tracks unmixed, when it has as many songs as that
            record has mixed ones (DJ-Kicks: "(DJ Mix)", 33 songs, for the 64-song edition with 33 "(Mixed)")."""
            name = other.get("collectionName", "")
            theirs = recordings(name)
            return (str(other.get("collectionId")) != i and not name.endswith(" - Single")
                    and not (whole and name.endswith(" - EP"))
                    and key("", re.sub(r" - EP$", "", name)) == key("", title)
                    and (theirs == ours or (theirs == ours | {"mix"} and bool(mixed) and other.get("trackCount") == mixed)))
        instead, stopped = None, False
        if record["streams"]:  # the clean edition: the explicit one, if Apple Music streams it
            if budget[0] < 2 or not record.get("artistId"):
                stopped = budget[0] < 2
            else:
                budget[0] -= 2
                try:
                    instead = explicit_edition(record["artistId"], title, fits, record.get("tracks"))
                    if instead:
                        log(f"  {album['artist']} – {album['title']} ({i}) is the clean edition: {instead['id']} is the record as made")
                except Exception as error:
                    log(f"  no explicit edition of {album['artist']} – {album['title']} could be looked for: {error}")
                    record["failed"] = record.get("failed", 0) + 1
                    stopped = True
        for credit in dict.fromkeys([album["artist"], lead_artist(album["artist"])]) if not record["streams"] else []:
            if budget[0] < 4:  # the artist, their albums (up to two of that name), and which of those stream
                stopped = True
                break
            budget[0] -= 4
            try:
                hit = album_by_artist(credit, title, prefer_streaming=True, fits=fits)
            except Exception as error:
                log(f"  no other edition of {album['artist']} – {album['title']} could be looked for: {error}")
                record["failed"] = record.get("failed", 0) + 1
                stopped = True
                break
            if hit and hit["id"] != i and hit.get("streams"):  # `fits` has seen to the rest
                instead = {k: hit[k] for k in ("id", "artist", "album", "artwork")}
                log(f"  {album['artist']} – {album['title']} doesn't stream: {hit['album']} ({hit['id']}) does")
                break
        if not stopped:
            record["instead"] = instead
            record.pop("was", None)
        elif record.get("failed", 0) >= 3:
            record["instead"] = record.pop("was", None)  # what was known before Apple kept turning the look away
        if stopped:
            break  # out of budget, or Apple turned a look-up away: the rest wait for the next run
    moved = 0
    for album in albums:
        record = seen.get(album.get("appleMusicID")) or {}
        instead = record["instead"] if "instead" in record else record.get("was")
        if instead:
            album.update({"appleMusicID": instead["id"], "title": instead["album"], "artist": instead["artist"],
                          "artworkURL": instead["artwork"] or album.get("artworkURL")})
            moved += 1
    for i in [i for i in seen if i not in ids]:
        del seen[i]  # only what the output still holds is remembered
    return moved


# What a group's name adds to its leader's: "Tomeka Reid Quartet" is often just "Tomeka Reid" on Apple Music.
ENSEMBLE = r"\s+(?:quartet|quintet|sextet|septet|octet|trio|duo|ensemble|band|orchestra|group)$"


def credit_variants(artist):
    """Other ways Apple Music may credit the same record: without a guest ("Zoë Mc Pherson feat. Jay Mitta" is
    "Zoë Mc Pherson", the guest in the title), without "Quartet" or "Trio" after the leader's name, and with
    Spanish "y" as "&" ("Ca7riel y Paco Amoroso" is "CA7RIEL & Paco Amoroso")."""
    plain = re.split(r"(?i)\s+(?:feat(?:uring)?\.?|ft\.?)\s+", artist or "")[0].strip()
    variants = [plain, re.sub(ENSEMBLE, "", plain, flags=re.I).strip(), re.sub(r"\s+y\s+", " & ", plain)]
    return [v for v in dict.fromkeys(variants) if v and v != artist and key(v, "") != "|"]


def composers_and_work(title):
    """A classical record's title split the way it's written, "Composers: Work": the composers' surnames and the
    work, or None for a title without a colon. "J. S. Bach" is Bach, "Mendelssohn, Enescu" and "Enescu &
    Mendelssohn" are the same pair."""
    m = re.match(r"^\s*([^:]{2,80}):\s*(\S.*)$", re.sub(r" - (?:EP|Single)$", "", title or ""))
    if not m:
        return None
    surnames = {slugify(name.split()[-1]) for name in re.split(r",|&|/|\band\b", m.group(1)) if name.split()}
    work = key("", without_catalogue(m.group(2))).rstrip("|")
    return (surnames - {""}, work) if surnames - {""} and work else None


# A catalogue number at the end of a work's name, which lists usually leave out: "Johannes-Passion, BWV 245",
# "The Nutcracker, Op. 71, TH 14".
CATALOGUE = r"(?:,\s*|\s+)(?:BWV|HWV|RV|Hob\.?|K\.|KV|D\.|Op\.|WoO|TH|S\.|L\.)\s*[\w.:/-]+.*$"


def without_catalogue(work):
    return re.sub(CATALOGUE, "", work, flags=re.I).strip()


def names_work(title, name):
    """Whether Apple's name, written without "Composer:" ("Vladimir Jurowski conducts Mahler Symphony No. 9"),
    still names the list's composers and work as whole words."""
    ours = composers_and_work(title)
    if not ours:
        return False
    m = re.match(r"^\s*[^:]{2,80}:\s*(\S.*)$", title)
    words = "-" + slugify(re.sub(r"[\(\[].*$", "", name)) + "-"
    work = slugify(without_catalogue(m.group(1)))
    return bool(work) and f"-{work}-" in words and all(f"-{c}-" in words for c in ours[0])


def same_work(title, name):
    """Whether Apple's name for a classical record is the title a list gave it: the same composers, in any order
    and however their first names are written, and the same work, an edition in brackets aside.
    "Bach: Goldberg Variations" is "J. S. Bach: Goldberg Variations (Live at Carnegie Hall, New York, 2025)"."""
    ours, theirs = composers_and_work(title), composers_and_work(name)
    return bool(ours and theirs and ours == theirs) or (bool(ours) and theirs is None and names_work(title, name))


def same_performers(artist, credit):
    """Whether two credits name the same performers, in any order: "Quatuor Ébène, Belcea Quartet" is Apple's
    "Belcea Quartet & Quatuor Ébène"."""
    ours = {key(n, "") for n in artist_names(artist)}
    return len(ours) > 1 and ours == {key(n, "") for n in artist_names(credit)}


def credit_words(artist):
    """A credit's words, however it joins its names: "&", "+", "and" and "with" are one, and "the" doesn't count.
    "Florence and the Machine" is Apple's "Florence + the Machine", "The Messthetics and James Brandon Lewis" its
    "The Messthetics & James Brandon Lewis"."""
    text = "".join(c for c in unicodedata.normalize("NFKD", artist or "") if not unicodedata.combining(c))
    text = text.lower().replace("&", " and ").replace("+", " and ")
    return sorted(w for w in re.findall(r"[^\W_]+", text) if w not in {"the", "and", "with"})


def same_credit(one, other):
    """Whether two credits are one, written two ways (see `credit_words`)."""
    mine = credit_words(one)
    return bool(mine) and mine == credit_words(other)


def credit_names(artist):
    """The names in a credit, the way a list may join them: "A & B", "A and B", "A + B", "A with B", "A / B", "A x B"."""
    names = re.split(ARTIST_JOINS + r"|\+|/|\bwith\b", artist or "", flags=re.I)
    return [n.strip() for n in names if key(n.strip(), "") != "|"]


def shares_lead(credit, artist):
    """Whether Apple's credit for a record names the list's first-named artist: "Denzel Curry & Kenny Beats" for
    "Denzel Curry & Kenneth Blume" (the same producer, under his own name since 2026)."""
    lead = key(credit_names(artist)[0], "") if credit_names(artist) else None
    return bool(lead) and lead in {key(n, "") for n in credit_names(credit)}


# A list naming its other names as guests: "Robert Plant with Suzi Dian", "Tems feat. Wizkid".
GUESTS = r"\b(?:with|feat(?:uring)?|ft)\b"
# A guest Apple names in a record's title rather than in its credit: "Ladybug 5 (feat. YL Hooi) - EP".
TITLE_GUESTS = r"[\(\[]\s*(?:feat(?:uring)?|ft|with)\b\.?\s*([^\)\]]+)[\)\]]"


def duo_credit(credit, artist, name=""):
    """Whether Apple's credit can be the list's record by two or more, found among one named artist's albums: it names
    the list's first-named artist (`shares_lead`) and someone else too, or the lead alone when the list named the others
    as guests (Apple's "Robert Plant" for "Robert Plant with Suzi Dian") or Apple's name for the record (`name`) names
    one of the others as its guest (The Bug's "Ladybug 5 (feat. YL Hooi) - EP" for "The Bug & YL Hooi"). An artist who
    only shares the first name of one act's ("Belle" for "Belle and Sebastian", "Earth" for "Earth, Wind & Fire") is
    someone else."""
    if not shares_lead(credit, artist):
        return False
    if len(credit_names(credit)) > 1 or re.search(GUESTS, artist or "", re.I):
        return True
    others = {key(n, "") for n in credit_names(artist)[1:]}
    return any(key(n, "") in others for guest in re.findall(TITLE_GUESTS, name or "", re.I) for n in credit_names(guest))


# Bumped when matching learns new ways to find a record, so the Best of the Year job (`fresh_misses`) asks again about
# records it couldn't find before, within its own budget of look-ups.
MATCH_VERSION = 4


def apple_lookup(artist, title, cache, kind="album", loose=False, fresh_misses=False):
    """Finds the album or song in Apple's public search. Returns None when there's no confident match.

    `loose` is for tracklists, which credit artists their own way ("A, B" for Apple's "B & A", or one
    name of the two): the title still has to match, but one shared artist name is enough, and when the
    full credit finds nothing the first-named artist is tried alone."""
    k = key(artist, title)
    # "A & The Band" is often just "A" on Apple Music: the lead's name is tried too, with the title still exact.
    lead = lead_artist(artist)
    wanted = {k, key(lead, title)} | {key(v, title) for v in credit_variants(artist)}
    if kind == "album" and artist:
        # A series named first and the artist after ("DJ - Kicks: Djrum" for Djrum's "DJ-Kicks").
        wanted.add(key(artist, f"{title} {artist}"))
    cache_key = k if kind == "album" else "song:" + k
    USED_LOOKUPS.add(cache_key)
    unsure = False  # the plain-record check couldn't be made
    if cache_key in cache:
        hit = cache[cache_key]
        # Hits saved before genres were kept are looked up again, and so are extra editions found before the
        # plain record was preferred (`checked` marks a hit made since).
        if "missAt" not in hit and "genre" in hit and (hit.get("checked") or not extra_edition(hit.get("album", ""), title)):
            return hit
        # A miss is trusted for two days, then tried again (new releases show up late).
        # A loose search doesn't trust a miss from a strict one.
        if ("missAt" in hit and (not loose or hit.get("loose")) and (lead == artist or hit.get("lead"))
                and (not fresh_misses or hit.get("v") == MATCH_VERSION)
                and (dt.datetime.now(dt.timezone.utc) - parse_date(hit["missAt"])).days < 2):
            return None
    name_field, id_field = ("collectionName", "collectionId") if kind == "album" else ("trackName", "trackId")
    names = artist_names(artist) if loose else []
    credits = list(dict.fromkeys([artist] + ([names[0]] if len(names) > 1 else []) + [lead]))
    terms = [(credit, title) for credit in credits]
    work = composers_and_work(title) if kind == "album" and artist else None
    if kind == "album" and artist and (work or len(artist_names(artist)) > 1):
        # A classical credit is often too long for the search to find anything ("Elizabeth Watts, BBC Scottish
        # Symphony Orchestra, Rumon Gamba Mel Bonis: Orchestral Works"): its first performer is tried as well.
        # Orchestras go by many names ("Los Angeles Philharmonic Orchestra" is Apple's "Los Angeles Philharmonic"),
        # so a classical record's last-named performer, usually the conductor, is tried after that.
        terms.append((artist_names(artist)[0], title))
        if work:
            terms.append((artist_names(artist)[-1], title))
    terms = list(dict.fromkeys(terms))
    result = None
    try:
        for credit, title_term in terms:
            term = urllib.parse.quote_plus(f"{credit} {title_term}".strip())
            hits = json.loads(fetch(f"https://itunes.apple.com/search?media=music&entity={kind}&limit=5&term={term}")).get("results", [])
            time.sleep(3.2)  # Apple's search allows roughly 20 requests a minute
            found = None
            # The plain record before an extra edition of it ("(B-Sides Edition)"): see `extra_edition`.
            # The record as made before its clean edition, which has the same name.
            hits = sorted(hits, key=lambda hit: (edition_rank(hit.get(name_field, ""), title), cleaned(hit)))
            for hit in hits:
                if kind == "album" and re.search(r" - Single$", hit[name_field]):
                    continue  # "Eusexua (Anyma Remix) - Single" isn't the album Eusexua
                if artist:
                    if key(hit["artistName"], hit[name_field]) in wanted or (
                            kind == "album" and key("", hit[name_field]) == key("", title)
                            and same_credit(hit["artistName"], artist)):
                        found = hit
                        break
                    shared = {key(n, "") for n in names} & {key(n, "") for n in artist_names(hit["artistName"])}
                    if not found and shared and key("", hit[name_field]) == key("", title):
                        found = hit  # kept in case no later result matches exactly
                    elif kind == "album" and (
                            (same_performers(artist, hit["artistName"]) and key("", hit[name_field]) == key("", title))
                            or (work and {key(n, "") for n in artist_names(artist)}
                                & {key(n, "") for n in artist_names(hit["artistName"])} and same_work(title, hit[name_field]))):
                        # The same performers credited in another order, or a classical record Apple names its own
                        # way ("J. S. Bach: …" for "Bach: …", "Enescu & Mendelssohn" for "Mendelssohn, Enescu")
                        # with at least one performer in common. A recent recording of those comes before an older
                        # one (see `recent`), and the shortest name is the plainest edition.
                        if found is None or (found.get("_near") and (not recent(hit, name_field), len(hit[name_field]))
                                             < (not recent(found, name_field), len(found[name_field]))):
                            found = {**hit, "_near": True}
                else:  # Stereogum: "Artist Album" with no separator
                    squashed = re.sub(r"[^a-z0-9]", "", slugify(title))
                    if squashed == re.sub(r"[^a-z0-9]", "", slugify(hit["artistName"] + " " + hit[name_field])):
                        found = hit
                        break
            if found:
                result = {"id": str(found[id_field]), "artist": found["artistName"], "album": found[name_field],
                          "artwork": found.get("artworkUrl100", "").replace("100x100", "600x600"),
                          "year": (found.get("releaseDate") or "")[:4], "genre": found.get("primaryGenreName", ""),
                          **({"collection": found.get("collectionName", "")} if kind == "song" else {}), "checked": True}
                break
        if result and kind == "album" and artist and extra_edition(result["album"], title):
            # Search's five results may hold only an edition ("(B-Sides Edition)") when Apple has the plain
            # record too: the artist's own list of albums is asked before settling for the edition.
            # A failure here keeps the edition search found, and a single of the same name never replaces an album.
            try:
                for credit in dict.fromkeys([artist, lead]):
                    plain = album_by_artist(credit, title)
                    if plain and not extra_edition(plain["album"], title) and not plain["album"].endswith(" - Single"):
                        result = plain
                        break
            except Exception as error:
                log(f"  plain record check failed for {artist} / {title}: {error}")
                # Saved without `checked`, so the next run asks the artist's page again: one throttled answer
                # mustn't settle on the edition for good.
                result.pop("checked", None)
                unsure = True
        if not result and kind == "album" and artist:
            # Apple's search leaves out many recent albums ("Geese Getting Killed" finds nothing), but the artist's
            # own list of albums has them: find the artist, then the album among theirs.
            for credit in dict.fromkeys([artist, lead] + credit_variants(artist)):
                result = album_by_artist(credit, title)
                if result:
                    break
            # A record by two or more ("Denzel Curry & Kenneth Blume", "Nine Inch Nails & Boys Noize") that search
            # doesn't find, or that Apple credits with another name for one of them ("Kenny Beats"): the albums of
            # each of the first two named, the title exact and Apple's credit naming the list's first-named artist
            # with someone else, or alone for a record whose list or Apple title names the others as guests
            # (`duo_credit`).
            names = credit_names(artist)
            if not result and len(names) > 1:
                for credit in dict.fromkeys(names[:2]):
                    result = album_by_artist(credit, title, fits=lambda a: duo_credit(a["artistName"], artist, a["collectionName"])
                                             and not a["collectionName"].endswith(" - Single")
                                             and key("", re.sub(r" - EP$", "", a["collectionName"])) == key("", title))
                    if result:
                        break
    except Exception as error:
        log(f"  apple lookup failed for {artist} / {title}: {error}")
        stale = cache.get(cache_key) or {}
        # Don't cache failures. A saved edition being checked again still stands until Apple answers.
        return stale if "missAt" not in stale and "genre" in stale else None
    if result and not unsure:
        result["checked"] = True
    cache[cache_key] = result or {"missAt": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                  **({"loose": True} if loose else {}), **({"lead": True} if lead != artist else {}),
                                  "v": MATCH_VERSION}
    return result


# ---------------------------------------------------------------------------------------------
# Putting it together
# ---------------------------------------------------------------------------------------------


def family(source_id):
    """An outlet's 'best of' feed repeats reviews from its plain feed: they count, and show, once."""
    return FAMILIES.get(source_id, source_id)


def entry_genres(apple, mentions):
    """Apple's genre for it. Only when Apple has none (it isn't there, or it's filed under something
    like "Soundtrack") do the genres of the specialist outlets that covered it stand in: an outlet's
    genres are a guess about everything it writes about, and Apple's is about this one record."""
    apple_genre = genre_of(apple.get("genre")) if apple else None
    if apple_genre:
        return [apple_genre]
    genres = [g for m in mentions for g in SOURCE_GENRES.get(m["source"], [])]
    return list(dict.fromkeys(genres))


def shortlist(entries, limit, extra_per_genre, radio_only_limit=MAX_RADIO_ONLY["album"], picks_only_limit=MAX_PICKS_ONLY["album"],
              solo_limit=MAX_SOLO["album"]):
    """The top `limit` by score, plus up to `extra_per_genre` more for each genre a specialist outlet covers.
    Listener-only and radio-only entries are capped so they don't crowd out what people chose to write about,
    and so is what any one outlet has to itself, so no blog fills the list by reviewing a lot."""
    chosen, listener_only, radio_only, picks_only, extras, solo = [], 0, 0, 0, {}, {}
    for entry in sorted(entries, key=lambda e: -e["score"]):
        if not entry["mentions"]:
            listener_only += 1
            if listener_only > MAX_LISTENER_ONLY:
                continue
        elif only_picks(entry):
            # Without a year it can't be shown to be new, and would be dropped later: don't spend a place on it.
            if not any(m.get("year") for m in entry["mentions"]):
                continue
            if picks_only < picks_only_limit:  # on top of the list, as the genres' extras are: one play never makes the cut
                picks_only += 1
                chosen.append(entry)
            continue
        elif only_radio(entry):
            radio_only += 1
            if radio_only > radio_only_limit:
                continue
        elif lone_outlet(entry):
            outlet = lone_outlet(entry)
            solo[outlet] = solo.get(outlet, 0) + 1
            if solo[outlet] > solo_limit:
                continue
        if len(chosen) - sum(extras.values()) - picks_only < limit:
            chosen.append(entry)
            continue
        genres = [g for g in entry_genres(None, entry["mentions"]) if extras.get(g, 0) < extra_per_genre]
        if genres:
            extras[genres[0]] = extras.get(genres[0], 0) + 1
            chosen.append(entry)
    return chosen


def kind_of(source_id):
    """What sort of source this is: a blog, a radio station, listeners…"""
    return SOURCE_KINDS.get(source_id, "blog")


def acclaimed(mentions):
    """An outlet's hand-picked "best of" feed chose it, or several outlets wrote about it."""
    outlets = {family(m["source"]) for m in mentions if m["source"] not in RADIO_IDS}
    return len(outlets) >= ACCLAIM_OUTLETS or any(m["source"] in PICKS for m in mentions)


def still_counting(mentions, now):
    """The mentions that are inside the window: a month, or two for a record that's acclaimed."""
    days = LONG_WINDOW_DAYS if acclaimed(mentions) else WINDOW_DAYS
    return [m for m in mentions if (now - m["date"]).days <= days]


def lone_outlet(entry):
    """The outlet behind an entry nobody else has picked up, or None when it has more behind it
    (another outlet, listeners) or is one of an outlet's hand-picked best, which are few already."""
    outlets = {family(m["source"]) for m in entry["mentions"]}
    if len(outlets) != 1 or entry.get("listeners") or any(m["source"] in PICKS for m in entry["mentions"]):
        return None
    return outlets.pop()


def score(mentions, listeners, now):
    """Each mention fades with age and an outlet counts once, however many of its feeds picked it up.
    Agreement is rewarded: a little for each extra outlet, and a lot when a different kind of source
    agrees (a blog reviewed it and DJs are playing it and listeners are rising)."""
    best = {}
    half_life = LONG_HALF_LIFE_DAYS if acclaimed(mentions) else HALF_LIFE_DAYS
    for m in mentions:
        age = max(0.0, (now - m["date"]).total_seconds() / 86400)
        value = m["weight"] * 0.5 ** (age / half_life)
        best[family(m["source"])] = max(best.get(family(m["source"]), 0), value)
    kinds = {kind_of(m["source"]) for m in mentions}
    if listeners:
        best["listenbrainz"] = min(listeners["momentum"], 3.0) * 0.5
        kinds.add("listeners")
    return round(sum(best.values()) * (1 + 0.2 * (len(best) - 1)) * (1 + 0.4 * (len(kinds) - 1)), 3)


def build_list(kind, sources, now, apple_cache, status, memory, radio=()):
    """Collects, scores, ranks and matches one list: 'album' or 'song'."""
    log(f"Reading {kind} feeds…")
    pages = memory.setdefault("pages", {})
    mentions, feed_status = blog_mentions(now, sources, pages)
    for url in [url for url, page in pages.items() if (now - (parse_date(page.get("at")) or now)).days > PAGE_DAYS]:
        del pages[url]
    status.update(feed_status)
    mentions = remember(mentions, memory.get(kind, []), sources, now)
    memory[kind] = [{**m, "date": m["date"].strftime("%Y-%m-%dT%H:%M:%SZ"), "weight": None} for m in mentions]
    mentions += radio_mentions(radio)  # not remembered with the blogs' posts: radio is read fresh, a week at a time
    by_hand, problems = hand_picks(sources, now)  # not remembered either: the file keeps them
    status["hand-picks" if kind == "album" else "hand-picks-songs"] = \
        f"{len(by_hand)} found" + (f"; skipped: {'; '.join(problems)}" if problems and kind == "album" else "")
    mentions += by_hand

    log(f"Reading ListenBrainz {kind}s…")
    listener_key = "listenbrainz" if kind == "album" else "listenbrainz-songs"
    try:
        trends = listener_trends(kind)
        status[listener_key] = f"{len(trends)} found"
    except Exception as error:
        trends = []
        status[listener_key] = f"failed: {error}"
    log(f"  {listener_key}: {status[listener_key]}")

    # Group mentions by album/song. Entries with no artist (Stereogum's Album of the Week) join one from
    # another source when "artist + title" reads the same, e.g. "Gilla Band Pugnello".
    entries = {}
    for m in (m for m in mentions if m["artist"]):
        entry = entries.setdefault(key(m["artist"], m["album"]),
                                   {"artist": m["artist"], "album": m["album"], "mentions": [], "listeners": None})
        entry["mentions"].append(m)
    squashed = {re.sub(r"[^a-z0-9]", "", slugify(e["artist"] + " " + e["album"])): k for k, e in entries.items()}
    orphans = []
    for m in (m for m in mentions if not m["artist"]):
        k = squashed.get(re.sub(r"[^a-z0-9]", "", slugify(m["album"])))
        if k:
            entries[k]["mentions"].append(m)
        else:
            orphans.append(m)
    # Posts are kept for two months, but only an acclaimed record's count for that long.
    for entry in entries.values():
        entry["mentions"] = still_counting(entry["mentions"], now)
    entries = {k: entry for k, entry in entries.items() if entry["mentions"]}
    orphans = [m for m in orphans if still_counting([m], now)]
    for trend in trends:
        entry = entries.setdefault(key(trend["artist"], trend["album"]),
                                   {"artist": trend["artist"], "album": trend["album"], "mentions": [], "listeners": None})
        entry["listeners"] = {"listens": trend["listens"], "momentum": trend["momentum"]}

    for entry in entries.values():
        entry["score"] = score(entry["mentions"], entry["listeners"], now)

    ranked = shortlist(entries.values(), MAX_ALBUMS if kind == "album" else MAX_SONGS, EXTRA_PER_GENRE[kind], MAX_RADIO_ONLY[kind],
                       MAX_PICKS_ONLY[kind], MAX_SOLO[kind])

    def stamp(date):
        return date.strftime("%Y-%m-%dT%H:%M:%SZ")

    log(f"Matching {len(ranked)} {kind}s (+{len(orphans)} without an artist) to Apple Music…")
    output = []
    for entry in ranked:
        apple = apple_lookup(entry["artist"], entry["album"], apple_cache, kind)
        if only_radio(entry):
            # Stations play old favourites too. With nobody writing about it, it has to be known to be new.
            year = max([m.get("year") or "" for m in entry["mentions"]] + [apple["year"] if apple else ""])
            if year < str(now.year - 1):
                continue
        image = next((m["image"] for m in entry["mentions"] if m["image"]), None)
        seen, out_mentions = set(), []
        for m in sorted(entry["mentions"], key=lambda m: -m["weight"]):  # the heaviest feed in a family is the one shown
            if family(m["source"]) in seen:
                continue
            seen.add(family(m["source"]))
            out_mentions.append({"source": m["source"], "url": m["url"], "date": stamp(m["date"]),
                                 **({"plays": m["plays"]} if m.get("plays") else {})})
        output.append({
            "id": ("" if kind == "album" else "song:") + key(entry["artist"], entry["album"]),
            "type": kind,
            "title": apple["album"] if apple else entry["album"],
            "artist": apple["artist"] if apple else entry["artist"],
            "year": apple["year"] if apple else None,
            "appleMusicID": apple["id"] if apple else None,
            "artworkURL": (apple["artwork"] if apple else None) or image,
            "score": entry["score"],
            "genres": entry_genres(apple, entry["mentions"]),
            "mentions": out_mentions,
            "listeners": entry["listeners"],
        })
    for m in orphans:  # only usable if Apple's catalog can split "Artist Album"
        apple = apple_lookup("", m["album"], apple_cache, kind)
        if apple:
            output.append({
                "id": ("" if kind == "album" else "song:") + key(apple["artist"], apple["album"]), "type": kind,
                "title": apple["album"], "artist": apple["artist"],
                "year": apple["year"], "appleMusicID": apple["id"], "artworkURL": apple["artwork"] or m["image"],
                "score": score([m], None, now),
                "genres": entry_genres(apple, [m]),
                "mentions": [{"source": m["source"], "url": m["url"], "date": stamp(m["date"])}],
                "listeners": None,
            })
    output.sort(key=lambda e: -e["score"])
    return output


def main():
    now = dt.datetime.now(dt.timezone.utc)
    previous = {}
    if os.path.exists(OUTPUT):
        try:
            previous = json.load(open(OUTPUT))
        except ValueError:
            pass
    apple_cache = dict(previous.get("appleCache", {}))
    memory = {}
    if os.path.exists(MEMORY):
        try:
            memory = json.load(open(MEMORY))
        except ValueError:
            pass
    status = {}

    log("Reading radio playlists…")
    radio = read_radio(now, memory, status, apple_cache)
    albums = build_list("album", SOURCES, now, apple_cache, status, memory, radio.get("album", []))
    songs = build_list("song", SONG_SOURCES, now, apple_cache, status, memory, radio.get("song", []))
    moved = playable_editions(albums, memory.setdefault("streams", {}), now, [MAX_STREAM_CHECKS])
    if moved:
        print(f"{moved} albums moved to an edition Apple Music streams")

    feed = {
        "version": 3,
        "generatedAt": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sources": [{**{k: s[k] for k in ("id", "name", "kind", "site")}, "genres": s.get("genres", [])}
                    for s in SOURCES + SONG_SOURCES + RADIO] + [LISTENERS],
        "genres": [{"id": g, "name": name} for g, name in dict((g, name) for g, name, _ in GENRES).items()],
        "status": status,
        "albums": albums,
        "songs": songs,
        # Remembered between runs so the same album or song isn't looked up every run.
        "appleCache": {k: v for k, v in apple_cache.items() if k in USED_LOOKUPS},
    }
    with open(OUTPUT, "w") as f:
        json.dump(feed, f, indent=1, ensure_ascii=False)
    with open(MEMORY, "w") as f:
        json.dump({kind: [{k: v for k, v in m.items() if k != "weight"} for m in items] if kind in ("album", "song") else items
                   for kind, items in memory.items()}, f, indent=1, ensure_ascii=False)
    for name, items in (("albums", albums), ("songs", songs)):
        matched = sum(1 for item in items if item["appleMusicID"])
        print(f"Wrote {len(items)} {name} ({matched} matched to Apple Music)")
    for source, result in status.items():
        print(f"  {source}: {result}")
    for site, tally in sorted(RELAYED.items()):
        print(f"  through the relay: {site}: {tally['ok']} read, {tally['refused']} turned away there too")
        for why in tally.get("why", [])[:3]:
            print(f"    {why}")
    for genre, name in dict((g, name) for g, name, _ in GENRES).items():
        print(f"  {name}: {sum(genre in a['genres'] for a in albums)} albums, {sum(genre in a['genres'] for a in songs)} songs")
    if not albums and not songs:
        sys.exit("Nothing found: every source failed.")


if __name__ == "__main__":
    main()
