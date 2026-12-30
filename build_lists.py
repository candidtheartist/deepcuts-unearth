#!/usr/bin/env python3
"""Builds lists.json for Deep Cuts' Best of the Year page: the year-end album lists the music press publishes,
added up the way Album of the Year's aggregate does it.

Each publication's list gives an album points for where it placed it: 10 for #1, 8 for #2, 6 for #3, 5 for the
rest of the top 10, 3 for the top 25 and 1 below that (honourable mentions too). A list in no particular order gives
every album on it the same: 5 when it has 10 albums or fewer, 3 when it has 25 or fewer, 1 when it's longer. An
album's score is its points from every list, and the page ranks albums by it.

Where the lists come from:
- yearendlists.com keeps an index of the year's notable lists, each with a link to the publication's own page.
  It says which lists exist; the albums are read from the publication's page (`read_original`), and the index's
  copy of a list is used only when the page can't be read or doesn't agree with it.
- The feeds the Unearth job reads (build_feed.SOURCES) are searched for "best albums of the year" posts, so a
  list counts the day it's published, before the index has it.
One vote per publication: its staff list when it has one, otherwise its critics' lists, which share the vote (two
critics count half a list each). A critic's own list, for no publication, isn't counted.

lists.json has each year's first MAX_ALBUMS albums. A year-end page's every album, down to those only one list
picked, goes in a file of its own (lists-2026.json, the same shape with one year in it), which the app reads only
when someone asks to see them all.

    python3 build_lists.py            # writes lists.json, lists-<year>.json and lists_memory.json next to this file
    python3 build_lists.py --verbose  # also prints what each list gave
"""

import collections
import concurrent.futures
import datetime as dt
import difflib
import html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse

import build_feed as feed

HERE = os.path.dirname(os.path.abspath(__file__))
OUTPUT = os.path.join(HERE, "lists.json")
MEMORY = os.path.join(HERE, "lists_memory.json")
MIDYEAR = os.path.join(HERE, "midyear_lists.json")
ELSEWHERE_FILE = os.path.join(HERE, "elsewhere.json")
FIXES_FILE = os.path.join(HERE, "list_fixes.json")
INDEX = "https://www.yearendlists.com"

# Album of the Year's points.
RANKED_POINTS = [(1, 10), (2, 8), (3, 6), (10, 5), (25, 3)]
RANKED_OTHER = 1
UNRANKED_POINTS = [(10, 5), (25, 3)]
UNRANKED_OTHER = 1

MIN_ENTRIES = 5            # fewer than this isn't a list
MAX_ALBUMS = 500           # per year, in lists.json (every album is in the year's own file)
MAX_PAGES = 150            # new pages one run may read (index and publications together), a second apart
MAX_LOOKUPS = 200          # new Apple look-ups one run may make (about 20 a minute)
THIS_YEARS_RETRY_DAYS = 2  # a look for this year's record of a name that found none is made again after this
REST_RETRY_DAYS = 14       # an album past MAX_ALBUMS that Apple Music didn't have is asked about again after this
MAX_ELSEWHERE = 40         # albums Apple Music doesn't have that one run may look for on MusicBrainz
ELSEWHERE_DAYS = 7         # a MusicBrainz answer (found or not) is trusted this long
RETRY_DAYS = 3             # a page that couldn't be read is tried again after this long
AGREEMENT = 0.6            # a publication's page has to find this share of the index's albums to be believed
VERSION = 5                # bump when reading changes, so saved pages are read again
INDEX_VERSION = 3          # bump when reading the index's own list pages changes, so they're read again
INDEX_REFRESH = 30         # index pages one run may read again after INDEX_VERSION changes, per year
YEAR_END_FROM = 10         # this year's year-end lists replace its mid-year ones once there are this many
SO_FAR_FROM = 3            # fewer mid-year lists than this isn't worth a page

YEAR_END = re.compile(r"\b(?:best|top|favou?rite|essential)\b[^:|]*\balbums?\b[^:|]*\b(20\d\d)\b"
                      r"|\balbums? of (?:the year )?(20\d\d)\b|\b(20\d\d)\b[^:|]*\balbums? of the year\b", re.I)
NOT_YEAR_END = re.compile(r"so far|mid-?year|first half|half-?way|\bsongs?\b|\btracks?\b|singles|reissues?|of all time|"
                          r"decade|ranked|most anticipated|upcoming|\bmonth\b|\bweek\b|january|february|march|april|may\b|"
                          r"june|july|august|september|october|"
                          # Not the list: its honourable mentions, the runners-up, a readers' poll and its ballot.
                          r"honou?rable mentions?|bubbling under|other notable|\bvote\b|\breaders?\b|\bpoll\b", re.I)

# "The 50 Best Albums of 2026 (So Far)", "Mid-Year Report: Best Albums of 2026".
SO_FAR = re.compile(r"so far|mid-?year|first half|half-?way", re.I)
NOT_SO_FAR = re.compile(r"\bsongs?\b|\btracks?\b|singles|reissues?|most anticipated|upcoming|\bmonth\b|\bweek\b|"
                        r"january|february|march|april|\bmay\b|june|july|august|september|october", re.I)

# A list entry as publications write it. A rank may lead ("12. ", "#12 ", "No. 12: ").
RANK = r"^(?:#|No\.?\s*)?(?P<rank>\d{1,3})(?:\.|\)|:|\s*[-–—])?\s+"
ENTRY_FORMS = [
    r"[‘“\"'](?P<album>[^’”\"]+?)[’”\"']\s+[–—-]\s+(?P<artist>[^–—:]+?)",            # ‘Album’ – Artist (Time Out)
    r"(?P<artist>[^–—:‘“\"]+?)\s+[–—-]\s+[‘“\"']?(?P<album>[^’”\"]+?)[’”\"']?",  # Artist – Album
    r"(?P<artist>[^:‘“\"]+?):\s+[‘“\"']?(?P<album>[^’”\"]+?)[’”\"']?",          # Artist: Album
    r"(?P<artist>[^,‘“\"]+?),\s+[‘“\"'](?P<album>.+?)[’”\"']",                   # Artist, ‘Album’
    r"(?P<artist>[^,:‘“\"]+?),\s+(?P<album>[^,:‘“\"][^:]*?)",                       # Artist, Album (Billboard, Complex)
    r"(?P<artist>[^|‘“\"]+?)\s+\|\s+[‘“\"']?(?P<album>[^’”\"|]+?)[’”\"']?",       # Artist | Album (Gorilla vs. Bear)
    r"[‘“\"']?(?P<album>[^’”\"]+?)[’”\"']?\s+by\s+(?P<artist>.+?)",                    # Album by Artist (Atwood, The Line of Best Fit)
]
# The artist in bold and the album in italics, with or without anything between (Magnet's "<strong>7) Midlake</strong>
# <em>A Bridge To Far</em>", FLOOD's "<strong>Bill Callahan, <em>My Days of 58</em></strong>"): the markup says which is which.
MARKED = re.compile(r"^\s*(?:(?:#|No\.?\s*)?(?P<rank>\d{1,3})[.):]?\s*)?<(?P<b>b|strong)\b[^>]*>"
                    r"(?:(?P<artist>(?:(?!<(?:i|em)\b).)*?)</(?P=b)>\s*(?:[,|:–—-]\s*)?|(?P<inside>(?:(?!</?(?:i|em|b|strong)\b).)*?))"
                    r"<(?P<i>i|em)\b[^>]*>(?P<album>.*?)</(?P=i)>", re.S | re.I)
# Where one line of a page ends.
LINE_BREAKS = r"(?i)<br\s*/?>|</(?:p|li|div|h[1-6]|figcaption|td)>"
LOOSE_FORMS = (ENTRY_FORMS[2], ENTRY_FORMS[4], ENTRY_FORMS[6])
# An artist's name as one heading and the album as the next, smaller one (The Vinyl Factory).
HEADING_PAIR = re.compile(r"<h([2-4])\b[^>]*>(.*?)</h\1>\s*<h([3-5])\b[^>]*>(.*?)</h\3>", re.S | re.I)
# A record's title as a heading and its performers in the element under it, labelled as such by the page's own class
# ("<h2>Bach: Goldberg Variations</h2><p class="…-artists">Yunchan Lim</p>", The Classic Review). The order is the
# page's own markup, not a guess, so these pairs win over any other reading.
TITLE_THEN_ARTISTS = re.compile(r"<h([2-4])\b[^>]*>(.*?)</h\1>\s*<(p|div|span)\b[^>]*\bclass=\"[^\"]*\b(?:artists?|performers?)\b"
                                r"[^\"]*\"[^>]*>(.*?)</\3>", re.S | re.I)
TAIL = r"\s*(?:[\(\[][^\)\]]*[\)\]])?\s*$"  # "(Label)" or "[Label, 2025]"
ENTRY_TAGS = ("h2", "h3", "h4", "strong", "b", "li", "p")
# Headings that label something else ("Produced By: …", "Listen: …").
# Page furniture that reads like an entry: "Chris Published – June 26, 2026", "Words: FLOOD Staff", "Photo: Ran Liwen".
BYLINE = r"(?i)\b(?:published|updated|posted|words|photos?|images?|illustrations?|credit|staff|editor|contributors?)\b|^(?:by|join|sign|subscribe|follow|share|read|more)\b"
DATE = r"(?i)^(?:\d{1,2}\s+)?(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}\b|^\d{4}$"
LABELS = r"(?i)(?:listen|read|buy|stream|produced by|featuring|feat|label|genre|release(?:d| date)?|written by|for fans of|watch|order|pre-?order|out now|tracklist)\b"


def log(*args):
    feed.log(*args)


def stamp(when):
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def text_of(fragment):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


# ---------------------------------------------------------------------------------------------
# Points
# ---------------------------------------------------------------------------------------------


def points(rank, size):
    """What one list gives an album: by its place on a ranked list, or by the list's length on an unranked one."""
    if rank is not None:
        return next((p for top, p in RANKED_POINTS if rank <= top), RANKED_OTHER)
    return next((p for most, p in UNRANKED_POINTS if size <= most), UNRANKED_OTHER)


# ---------------------------------------------------------------------------------------------
# Reading a list
# ---------------------------------------------------------------------------------------------


# The list's own heading ("The 20 best albums of 2026, ranked") read as an entry.
HEADING = r"(?i)\b(?:best|top)\s+(?:\d+\s+)?(?:albums|records|lps)\b"


def plausible(artist, album, credit=False):
    """Whether a pair read off a page could be an artist and an album, not a byline, a date or a heading.
    `credit`: the artist was read from a place the page marks as its performers, so a classical credit of several
    names ("Elizabeth Watts, BBC Scottish Symphony Orchestra, Rumon Gamba") counts by name, not as one."""
    if credit and artist and len(artist) <= 160:
        names = [n.strip() for n in artist.split(",")]
        if 1 < len(names) <= 5 and all(n and len(n.split()) <= 7 for n in names):
            artist = names[0]
    return (bool(artist and album) and len(artist) <= 80 and len(artist.split()) <= 7 and len(album) <= 120
            and not re.match(LABELS, artist) and not re.search(BYLINE, artist) and not re.match(DATE, album)
            and not re.search(HEADING, artist))


def entry(text, strict=False):
    """(rank, artist, album) from one heading of a list ("12. Geese – Getting Killed"), or None.
    `strict`, for lines of running text rather than headings: "Artist: Album" and "Artist, Album" count only with a place
    in front, since any sentence with a colon or a comma would read as one."""
    text = text.strip().strip("*")
    rank = None
    m = re.match(RANK, text)
    if m:
        rank, text = int(m.group("rank")), text[m.end():]
    for form in ENTRY_FORMS:
        if strict and rank is None and form in LOOSE_FORMS:
            continue
        m = re.match("^" + form + TAIL, text)
        if m:
            artist, album = m.group("artist").strip(feed.QUOTES), m.group("album").strip(feed.QUOTES + ".,")
            album = re.sub(r"(?i)^(?:stream|listen to)\s+", "", album)  # NPR's "Stream Lux" button, read with the title
            if plausible(artist, album):
                return rank, artist, album
    return None


def marked_entry(fragment):
    """(rank, artist, album) from one line of a page that sets the artist in bold and the album in italics, or None."""
    m = MARKED.match(fragment)
    if not m:
        return None
    artist, rank = text_of(m.group("artist") or m.group("inside") or ""), int(m.group("rank")) if m.group("rank") else None
    ranked = re.match(RANK, artist)
    if ranked:
        rank, artist = int(ranked.group("rank")), artist[ranked.end():]
    artist, album = artist.strip(feed.QUOTES + " ,|:–—-"), text_of(m.group("album")).strip(feed.QUOTES + ".,")
    return (rank, artist, album) if plausible(artist, album) else None


def line_entries(body):
    """Entries written one to a line rather than one to an element ("06 <b>Artist</b> | <i>Album</i><br>")."""
    found = []
    for line in re.split(LINE_BREAKS, body):
        line = re.sub(r"^(?:\s*<(?!/?(?:b|strong|i|em)\b)[^>]*>)*", "", line)  # the paragraph or link it starts with
        parsed = marked_entry(line) or entry(text_of(line), strict=True)
        if parsed:
            found.append(parsed)
    return found


def list_entries(page):
    """The albums a publication's list page names, in page order, each with its rank when the page gives one.
    Entries are whatever kind of element (h2, h3, strong…) most often reads as "Artist – Album"; a rank is in the
    entry ("12. …") or in an element just before it (Pitchfork's "12." above each heading)."""
    body = re.sub(r"<(script|style|nav|footer|header)\b[^>]*>.*?</\1>", " ", page, flags=re.S | re.I)
    best = []
    labelled = []
    for m in TITLE_THEN_ARTISTS.finditer(body):
        album, artist = text_of(m.group(2)).strip(feed.QUOTES + " "), text_of(m.group(4)).strip(feed.QUOTES + " ")
        artist = performers(artist)
        if artist and album and len(album) <= 120 and len(artist) <= 160:
            before = re.findall(r">\s*(?:#|No\.?\s*)?(\d{1,3})\.?\s*<", body[max(0, m.start() - 600):m.start()])
            labelled.append((int(before[-1]) if before else None, artist, album))
    if len(labelled) >= MIN_ENTRIES:
        return ranked_or_not(unique_entries(labelled))
    for tag in ENTRY_TAGS:
        found = []
        for m in re.finditer(rf"<{tag}\b[^>]*>(.*?)</{tag}>", body, re.S | re.I):
            parsed = entry(text_of(m.group(1)))
            if not parsed:
                continue
            rank, artist, album = parsed
            if rank is None:
                before = re.findall(r">\s*(?:#|No\.?\s*)?(\d{1,3})\.?\s*<", body[max(0, m.start() - 600):m.start()])
                rank = int(before[-1]) if before else None
            found.append((rank, artist, album))
        if len(found) > len(best):
            best = found
    by_line = line_entries(body)
    if len(by_line) > len(best):
        best = by_line
    pairs = [(None, text_of(m.group(2)), text_of(m.group(4))) for m in HEADING_PAIR.finditer(body)
             if int(m.group(3)) > int(m.group(1)) and plausible(text_of(m.group(2)), text_of(m.group(4)))]
    if len(pairs) > len(best):
        best = pairs
    return ranked_or_not(unique_entries(best))


# What classical credits put after a name ("Yunchan Lim, Piano", "Aigul Akhmetshina, Mezzo-Soprano"): a role, not
# another performer, and never part of how Apple Music credits the record.
ROLE = re.compile(r"(?i)^(?:(?:mezzo-?)?soprano|alto|contralto|counter-?tenor|tenor|baritone|bass-?baritone|bass|"
                  r"piano(?:forte)?|fortepiano|harpsichord|organ|violin|viola|cello|double bass|guitar|lute|harp|flute|"
                  r"oboe|clarinet|bassoon|horn|trumpet|trombone|percussion|conductor|director|"
                  r"(?:piano|violin|cello|harpsichord) (?:and|&) (?:direction|conductor))$")


def performers(credit):
    """A classical credit without its roles: "Yunchan Lim, Piano" is Yunchan Lim, "Aigul Akhmetshina,
    Mezzo-Soprano, Antonio Pappano, Piano" is Aigul Akhmetshina, Antonio Pappano."""
    return ", ".join(name.strip() for name in credit.split(",") if name.strip() and not ROLE.match(name.strip()))


def unique_entries(found):
    seen, unique = set(), []
    for rank, artist, album in found:
        if feed.key(artist, album) not in seen:
            seen.add(feed.key(artist, album))
            unique.append((rank, artist, album))
    return unique


def ranked_or_not(unique):
    """Ranks count only when nearly every entry has one and none repeats; otherwise the numbers were something else."""
    ranks = [rank for rank, _, _ in unique if rank is not None]
    if len(ranks) < 0.8 * len(unique) or len(set(ranks)) != len(ranks):
        unique = [(None, artist, album) for _, artist, album in unique]
    return unique


# Firewalls that turn the job away with a page asking for a browser, by what that page says.
CHALLENGE = re.compile(r"challenge-platform|Just a moment\.\.\.|Attention Required! \| Cloudflare|cf-error-details|"
                       r"Sucuri WebSite Firewall|captcha-delivery\.com|_Incapsula_Resource|px-captcha", re.I)
# Sites whose lists are for subscribers: never read from an archived copy, which would get round the paywall.
PAYWALLED = {"economist.com", "thetimes.com", "ft.com", "nytimes.com", "wsj.com", "newyorker.com", "theatlantic.com",
             "telegraph.co.uk", "washingtonpost.com", "ew.com"}
ARCHIVE = "https://archive.org/wayback/available?url="


def site_of(url):
    return re.sub(r"^www\.", "", urllib.parse.urlsplit(url).netloc.lower())


def wordpress_copy(url):
    """The same post from the site's WordPress API (`/wp-json/wp/v2/posts?slug=…`), which many publications answer
    when their firewall won't show the job the page itself: the post's own HTML, or None."""
    parts = urllib.parse.urlsplit(url)
    slug = ([p for p in parts.path.split("/") if p] or [""])[-1]
    if not slug or "." in slug:
        return None
    api = f"{parts.scheme}://{parts.netloc}/wp-json/wp/v2/posts?slug={urllib.parse.quote(slug)}&_fields=content"
    if not feed.allowed(api):
        return None
    try:
        posts = json.loads(feed.fetch(api, accept="application/json"))
        time.sleep(1)
    except Exception:
        return None
    if isinstance(posts, list) and posts and isinstance(posts[0].get("content"), dict):
        return posts[0]["content"].get("rendered") or None
    return None


def archived_copy(url):
    """The Internet Archive's latest copy of a page, as the site served it (`id_`: without the archive's own bar)."""
    try:
        closest = json.loads(feed.fetch(ARCHIVE + urllib.parse.quote(url, safe=""), accept="application/json"))
        snapshot = closest.get("archived_snapshots", {}).get("closest") or {}
        if not snapshot.get("available") or not snapshot.get("timestamp"):
            return None
        page = feed.fetch(f"https://web.archive.org/web/{snapshot['timestamp']}id_/{url}", accept=feed.PAGE_ACCEPT, timeout=60)
        time.sleep(1)
        return page.decode(errors="replace")
    except Exception:
        return None


def read_original(url, now):
    """A publication's list from its own page: (entries, how), entries None when it couldn't be read and `how` saying why.

    The page is read where robots.txt allows. When the site's firewall turns the job away (a Cloudflare check,
    which asks for a browser) or the page has its list somewhere the job can't see, two official copies are tried:
    the site's WordPress API, then the Internet Archive's copy, which is only used where robots.txt allows the
    page and the publication isn't behind a paywall."""
    if not feed.allowed(url):
        return None, "robots.txt"
    page, why = None, None
    try:
        page = feed.fetch(url, accept=feed.PAGE_ACCEPT).decode(errors="replace")
        time.sleep(1)
        if CHALLENGE.search(page[:20000]):
            page, why = None, "firewall"
    except feed.FetchError as error:
        why = "paywall" if error.status == 402 else "firewall" if error.status in (403, 429, 503) else f"http {error.status or 'error'}"
        log(f"  couldn't read {url}: {error}")
    except Exception as error:
        why = "error"
        log(f"  couldn't read {url}: {error}")
    entries = list_entries(page) if page else None
    if entries is not None and len(entries) >= MIN_ENTRIES:
        return entries, "page"
    if why in (None, "firewall"):
        copy = wordpress_copy(url)
        found = list_entries(copy) if copy else None
        if found and len(found) >= MIN_ENTRIES:
            return found, "wordpress"
    if why == "firewall" and site_of(url) not in PAYWALLED and not any(site_of(url).endswith("." + p) for p in PAYWALLED):
        copy = archived_copy(url)
        found = list_entries(copy) if copy and not CHALLENGE.search(copy[:20000]) else None
        if found and len(found) >= MIN_ENTRIES:
            return found, "archive"
    return entries, why or "no list found"


def index_years_lists(year):
    """The index's lists of albums for one year: [{index, outlet, title}], from its category pages."""
    found, page = {}, 1
    while True:
        url = f"{INDEX}/category/{year}-albums" + ("" if page == 1 else f"/page/{page}")
        try:
            listing = feed.fetch(url).decode(errors="replace")
        except Exception as error:
            log(f"  couldn't read {url}: {error}")
            break
        listing = re.sub(r'<a class="main-nav-post-link".*?</a>', " ", listing, flags=re.S)  # "Trending" films and books
        new = 0
        for path in re.findall(rf'href="(/{year}/[^"]+)"', listing):
            if path not in found:
                found[path] = {"index": path}
                new += 1
        if not new or page >= 30:
            break
        page += 1
        time.sleep(1)
    return list(found.values())


LIST_BY = re.compile(r'<a href="/list_(publishers|authors|programs)/[^"]*"[^>]*>(.*?)</a>', re.S)
TITLE = re.compile(r'<a href="([^"]+)"[^>]*class="post_title"[^>]*>(.*?)</a>', re.S)


def read_index_list(path):
    """One list as the index has it: {outlet, writer, title, url, ranked, entries}."""
    page = feed.fetch(INDEX + path).decode(errors="replace")
    time.sleep(1)
    year = path.strip("/").split("/")[0]
    if f'href="/category/{year}-albums"' not in page:
        return None  # a book or film list the index's music pages pointed to
    title_link = TITLE.search(page)
    if not title_link:
        return None
    # The line above the list names who made it, in one of these shapes:
    #   <publication>: <title>                                   (the staff's list)
    #   <writer>: <title>, as published by <publication>         (a writer's list)
    #   <writer>: <title>, as posted on his YouTube channel, <program>
    #   <writer>: <title>                                        (a critic of no publication, like Christgau)
    line_start = page.rfind("<p>", 0, title_link.start())
    line_end = page.find("</p>", title_link.end())
    before = LIST_BY.findall(page[line_start:title_link.start()])
    after = LIST_BY.findall(page[title_link.end():line_end if line_end >= 0 else None])
    if not before:
        return None
    kind, name = before[-1][0], text_of(before[-1][1])
    url, title = html.unescape(title_link.group(1)), text_of(title_link.group(2))
    writer, solo = None, False
    if kind == "authors":
        writer = name
        if after:
            name = text_of(after[0][1])
        else:
            writer, solo = None, True  # their own list, under their own name: a newsletter, a blog, a personal page
    else:
        # Older pages put a writer's list under the publication and gave the writer only in the heading:
        # "Writer: Publication: Title".
        heading = re.search(r"<h2>(.*?)</h2>", page, re.S)
        parts = [p.strip() for p in text_of(heading.group(1)).split(":")] if heading else []
        writer = parts[0] if len(parts) >= 3 else None
    if re.search(r"(?i)\b(?:books?|films?|movies?|tv|television|podcasts?|poems?|poetry|songs?|tracks?|singles?|shows?|"
                 r"awards?|prizes?|shortlist|longlist)\b", title):
        return None  # the index's music section has the odd list of something else, and prizes aren't year-end lists
    # The list itself is an <ol> when it's numbered. Honourable mentions follow it as a <ul> whose items carry values
    # from 1 again ("<h3>Honorable mentions</h3><ul><li value="1">"): they're on the list, but in no place on it.
    entries = []
    for tag, items in re.findall(r"<(ol|ul)\b[^>]*>(.*?)</\1>", page, re.S):
        for li in re.findall(r"<li\b([^>]*)>(.*?)</li>", items, re.S):
            artist = re.search(r'class="album-artist"[^>]*>(.*?)</div>', li[1], re.S)
            album = re.search(r'class="album-title"[^>]*>(.*?)</div>', li[1], re.S)
            if artist and album:
                value = re.search(r'value="(\d+)"', li[0])
                rank = int(value.group(1)) if tag == "ol" and value else None
                entries.append((rank, text_of(artist.group(1)), text_of(album.group(1))))
    ranked = any(rank is not None for rank, _, _ in entries)
    return {"outlet": name, "writer": writer, "title": title, "url": url, "ranked": ranked, "entries": entries, "solo": solo}


def merged(page_entries, index_entries, alternates=None):
    """A publication's page, checked against the index's copy of the same list. The page's places stand when they
    match the index's; where they don't (a number on the page that wasn't the place) the index's are used, and
    albums the page didn't give (a list split over several pages) come from the index.
    An album the index gives under another credit than the page's line for it ("Ted Hearne" on the page, "Ted Hearne /
    The Crossing / Donald Nally" in the index; "Charlie XCX" for "Charli XCX") is that line's record, not a second
    one: it's left out, and `alternates`, when given, maps the page's (artist, album) to the index's."""
    if not index_entries:
        return page_entries
    places = {feed.key(a, b): r for r, a, b in index_entries}
    # A page line read with its names split in the wrong place ("URGH by Mandy, Indiana" as the artist "URGH by
    # Mandy" and the album "Indiana") or spelt a little differently ("Sunn 0)))", "& Alchemist") is the index's
    # album with the same words, when exactly one of those is left over: it takes the index's names, or the list
    # would count the album twice, once under a name no one else uses.
    given = {feed.key(a, b) for _, a, b in page_entries}
    spare = [e for e in index_entries if feed.key(e[1], e[2]) not in given]
    def twin(entry):
        if feed.key(entry[1], entry[2]) in places:
            return entry
        same = [e for e in spare if same_words(e, entry)]
        return (entry[0], same[0][1], same[0][2]) if len(same) == 1 else entry
    page_entries = [twin(e) for e in page_entries]
    shared = [(r, places[feed.key(a, b)]) for r, a, b in page_entries if feed.key(a, b) in places]
    if any(r is not None for r, _, _ in index_entries) and sum(1 for ours, theirs in shared if ours == theirs) < 0.7 * len(shared):
        page_entries = [(places.get(feed.key(a, b)), a, b) for _, a, b in page_entries]
    ours = {feed.key(a, b) for _, a, b in page_entries}
    extra = []
    for e in index_entries:
        if feed.key(e[1], e[2]) in ours:
            continue
        # A page line the index gives under its own name is that record, not this one: the index lists both.
        same = [i for i, p in enumerate(page_entries) if feed.key(p[1], p[2]) not in places and same_record(p, e)]
        if len(same) == 1:
            p = page_entries[same[0]]
            if p[0] is None and e[0] is not None:
                page_entries[same[0]] = (e[0], p[1], p[2])  # a line read without its place takes the index's
            if alternates is not None:
                alternates.setdefault((p[1], p[2]), (e[1], e[2]))
        else:
            extra.append(e)
    combined = page_entries + extra
    return sorted(combined, key=lambda e: (e[0] is None, e[0] or 0)) if any(r is not None for r, _, _ in combined) else combined


LINKING_WORDS = {"the", "and", "by", "y"}


def same_words(one, other):
    """Whether two (place, artist, album) lines name the same words, wherever the artist ends and the album starts:
    "&", "+" and "and" are one, "the", "by" and Spanish "y" don't count, and a lone "0" is the letter."""
    def words(entry):
        text = "".join(c for c in unicodedata.normalize("NFKD", f"{entry[1]} {entry[2]}") if not unicodedata.combining(c))
        text = text.lower().replace("&", " and ").replace("+", " and ")
        found = ["o" if w == "0" else w for w in re.findall(r"[^\W_]+", text)]
        return sorted(w for w in found if w not in LINKING_WORDS)
    mine = words(one)
    return bool(mine) and mine == words(other)


def credit_words(artist):
    """An artist credit's words, as same_words reads them ("&" is "and"; "the", "and", "by" and "y" don't count)."""
    text = "".join(c for c in unicodedata.normalize("NFKD", artist or "") if not unicodedata.combining(c))
    text = text.lower().replace("&", " and ").replace("+", " and ")
    return [w for w in re.findall(r"[^\W_]+", text) if w not in LINKING_WORDS]


def same_record(one, other):
    """Whether two (place, artist, album) lines of one list are one record credited two ways: the same title, and one
    credit inside the other ("Robert Plant" and "Robert Plant with Suzi Dian") or a letter or two apart ("Slikback" and
    "Silkback"). Two records that only share a title ("Horror" by Mekons and by Bartees Strange) aren't."""
    if feed.key("", one[2]) != feed.key("", other[2]) or feed.key(one[1], one[2]) == feed.key(other[1], other[2]):
        return False
    mine, theirs = credit_words(one[1]), credit_words(other[1])
    if not mine or not theirs:
        return False
    if set(mine) <= set(theirs) or set(theirs) <= set(mine):
        return True
    return difflib.SequenceMatcher(None, " ".join(mine), " ".join(theirs)).ratio() >= 0.85


def agrees(page_entries, index_entries):
    """Whether what a publication's page gave is the same list the index has: enough of the same albums."""
    if not index_entries:
        return len(page_entries) >= 10
    theirs = {feed.key(a, b) for _, a, b in index_entries}
    ours = {feed.key(a, b) for _, a, b in page_entries}
    return len(theirs & ours) >= AGREEMENT * len(theirs)


def title_size(title):
    """How many albums a list's title says it has: 25 for "The Top 25 Power And Power-Related Albums Of 2026", 10 for
    "Alex Neilson's Top 10 Albums of 2026". None when it doesn't say ("Albums of the Year 2026")."""
    found = re.search(r"(?<![\d.])(\d{1,3})(?![\d.])(?=\D*?\b(?:albums?|records|lps)\b)", title or "", re.I)
    return int(found.group(1)) if found else None


def believable(entries, title):
    """A page's reading, or [] when it can't be the list: far more lines than the title says it has (Last Rites' top
    25 read as 245 lines, the comments and sidebar with it), or one name on most of its lines (a player's "Try" button
    read as an artist). A numbered reading that runs on past the title's count keeps its places up to it."""
    size = title_size(title)
    if size and len(entries) > size + max(5, size // 4):
        placed = [e for e in entries if e[0] is not None and e[0] <= size]
        entries = placed if len(placed) >= 0.8 * size else []
    names = collections.Counter(feed.key(a, "") for _, a, _ in entries)
    if len(entries) >= MIN_ENTRIES and names:
        name, count = names.most_common(1)[0]
        if count > len(entries) / 2 and name.lstrip("|") not in feed.NOBODY:
            return []
    return entries


# Words a page's own lines have and a record's names don't: a link, the page's footer, a review's date.
PAGE_WORDS = re.compile(r"https?://|\bwww\.|©|\bclick (?:this link|here to)\b|\bcheck out our\b|\bskip to content\b|"
                        r"\bfacebook\s*/|\bpresented in no particular order\b", re.I)
PAGE_NAMES = re.compile(r"rss|see all|buy here|review here\.?|artwork by .+|feature by .+|live review|(?:album|festival) review|"
                        r"editor in chief|"
                        # A record shop's staff picks, signed with the shop: "Bruce – Rough Trade East".
                        r"rough trade(?: (?:east|west|office|warehouse|berlin|bristol|liverpool|london|nottingham|nyc))+|"
                        r"\d{1,2} [a-z]{3,9} 20\d\d|[a-z]{3,9} \d{1,2}, 20\d\d", re.I)


def page_line(artist, album):
    """Whether a line read as an artist and an album is the page's own words: a link, the footer, the list's own
    headline, a staff member's name under their pick."""
    for text in (artist or "", album or ""):
        text = text.strip()
        if PAGE_WORDS.search(text) or YEAR_END.search(text) or PAGE_NAMES.fullmatch(text):
            return True
    if re.fullmatch(r".+ (?:review|writers)", (artist or "").strip(), re.I):
        return True
    return (artist or "").strip().lower() in ("spotify", "bandcamp") and (album or "").strip().lower() == "apple"


# ---------------------------------------------------------------------------------------------
# Finding the year's lists
# ---------------------------------------------------------------------------------------------


def year_of_midyear_list(title):
    """The year a mid-year list ("… of 2026 so far") is for, from its headline, or None when it isn't one."""
    if not SO_FAR.search(title) or NOT_SO_FAR.search(title) or not re.search(r"(?i)\balbums?\b", title):
        return None
    m = re.search(r"\b(20\d\d)\b", title)
    return int(m.group(1)) if m else None


def year_of_list(title):
    """The year a year-end list is for, from its headline, or None when it isn't one."""
    if NOT_YEAR_END.search(title):
        return None
    m = YEAR_END.search(title)
    return int(next(g for g in m.groups() if g)) if m else None


def publication(source_name):
    """The publication behind one of the feed job's sources: "NPR New Music Friday (critics’ picks)" is NPR."""
    name, previous = source_name, None
    while name != previous:
        previous = name
        name = re.sub(r"\s*(?:\([^)]*\)|New Music Friday|Best New Music|Best New Track|Album of the (?:Week|Month)|"
                      r"Picks|Tracks|Reviews?|Classical|Jazz|Folk)\s*$", "", name).strip()
    return name or source_name


def lists_in_feeds(years):
    """Year-end and mid-year lists posted in the feeds the Unearth job reads: [{url, outlet, title, year, soFar}]."""
    found = []
    sources = [s for s in feed.SOURCES + feed.SONG_SOURCES if s.get("kind") != "listeners"]
    addresses = {}
    for source in sources:
        addresses.setdefault(source["feed"], source)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        feeds = dict(zip(addresses, pool.map(feed.read_feed, addresses)))
    for address, source in addresses.items():
        items = feeds[address]
        if isinstance(items, Exception):
            continue
        for item in items:
            year, so_far = year_of_list(item["title"]), False
            if year is None:
                year, so_far = year_of_midyear_list(item["title"]), True
            if year in years and item["link"]:
                outlet = publication(source["name"])
                found.append({"url": item["link"], "outlet": outlet, "title": item["title"], "year": year, "soFar": so_far})
    return found


def remember_discovered(memory, found, years):
    """The lists found in the feeds this run and in earlier ones: a post drops out of its feed after a few days (or
    the feed doesn't answer one run), and its list still counts. Lists for years no longer built are let go."""
    kept = memory.setdefault("discovered", {})
    for item in found:
        kept[item["url"]] = item
    # Lists for years no longer built are let go, and so are posts the headline rules no longer take for a list.
    def still_one(item):
        title = item.get("title") or ""
        return (year_of_midyear_list(title) if item.get("soFar") else year_of_list(title)) == item.get("year")
    for url in [u for u, item in kept.items() if item.get("year") not in years or not still_one(item)]:
        del kept[url]
    return list(kept.values())


def outlet_key(name):
    """'The Guardian' and 'Guardian', 'Clash Magazine' and 'Clash' are one publication."""
    name = re.sub(r"(?i)^the\s+|\s+(?:magazine|mag|music|online)$", "", name.strip())
    return feed.slugify(name)


def votes(lists):
    """Each publication's vote, as the lists that cast it, each with its `share` of the vote.

    A publication's staff list when it has one: the longest, if it has several, and it's the whole vote. Otherwise its
    critics' lists share the vote: the New York Times' two critics count half a list each, Variety's three a third,
    so every critic's picks count and no publication outvotes another (Album of the Year counts each critic as a whole
    list). A critic with two lists there keeps the longer. A list marked as a stand-in (`standIn` in midyear_lists.json:
    The Needle Drop's writers' list, until Anthony Fantano's own Top 50 is out) gives way to any other list of the same
    publication. A tie keeps the list that came first."""
    by_outlet = {}
    for item in lists:
        by_outlet.setdefault(outlet_key(item["outlet"]), []).append(item)
    chosen = []
    for group in by_outlet.values():
        group = [g for g in group if not g.get("standIn")] or group
        staff = [g for g in group if not g.get("writer")]
        if staff:
            casting = [max(staff, key=lambda g: len(g["entries"]))]  # max keeps the first of a tie
        else:
            critics = {}
            for g in group:
                held = critics.get(g["writer"])
                if held is None or len(g["entries"]) > len(held["entries"]):
                    critics[g["writer"]] = g
            casting = list(critics.values())
        chosen += [{**g, "share": 1 / len(casting)} for g in casting]
    return chosen


# ---------------------------------------------------------------------------------------------
# Adding up
# ---------------------------------------------------------------------------------------------


def aggregate(lists):
    """Albums by points, as Album of the Year's aggregate ranks them: points, then how many lists, then the best place.
    A list counts at its `share` of a vote (a publication's critics share one, see `votes`)."""
    albums, credits = {}, {}
    # How many lists give each album, so a record one list gives under two credits counts under the one others use.
    support = collections.Counter()
    for item in lists:
        alts = item.get("alternates") or {}
        support.update({feed.key(feed.lead_artist(n[0]), n[1]) for _, a, b in item["entries"]
                        for n in [(a, b)] + ([alts[(a, b)]] if (a, b) in alts else [])})
    for item in lists:
        size, share = len(item["entries"]), item.get("share", 1)
        # A line in no place on a numbered list (its honourable mentions) is below its last place: "other".
        numbered = any(r is not None for r, _, _ in item["entries"])
        # Only a page's own reading is checked again here. Albums copied by hand or taken from the index's list come
        # as an artist and an album already, and the page rules would throw real ones away: By Storm read as a
        # byline ("By …"), Aquakultre's "1783" as a date. That holds for the index's rows in a list read from its
        # page too (`trusted`).
        checked = item.get("from") not in ("file", "index")
        trusted, alternates = item.get("trusted") or set(), item.get("alternates") or {}
        for rank, artist, album in item["entries"]:
            names = [(artist, album)] + ([alternates[(artist, album)]] if (artist, album) in alternates else [])
            # read before a rule that now keeps it out, and still held in memory
            names = [n for n in names if not checked or n in trusted or plausible(*n, credit=True)]
            if not names:
                continue
            # A tie goes to the index's name: it was typed by a person, and the page's line is often the misread one
            # ("1.Wendy Eisenberg", Louder Than War's "King Gizzard & The Lizard Wizzard").
            artist, album = max(names, key=lambda n: (support[feed.key(feed.lead_artist(n[0]), n[1])], n in trusted))
            # "Avalon Emerson & The Charm" on one list and "Avalon Emerson" on another is one album.
            k = feed.key(feed.lead_artist(artist), album)
            entry = albums.setdefault(k, {"key": k, "artist": artist, "title": album, "score": 0.0, "lists": 0,
                                          "top10": 0, "firsts": 0, "placements": []})
            credits.setdefault(k, []).append(artist)
            if any(p["list"] == item["id"] for p in entry["placements"]):
                continue
            entry["score"] += share * (RANKED_OTHER if rank is None and numbered else points(rank, size))
            entry["lists"] += 1
            entry["top10"] += 1 if rank is not None and rank <= 10 else 0
            entry["firsts"] += 1 if rank == 1 else 0
            entry["placements"].append({"list": item["id"], **({"rank": rank} if rank is not None else {})})
    for k, entry in albums.items():
        # The credit most lists use (the first of those that tie), so the lookup and the page go by the usual one.
        named = credits[k]
        entry["artist"] = max(dict.fromkeys(named), key=named.count)
        # Shown as a whole number (half up); ranked by the exact score, so a half point still counts.
        entry["points"] = int(entry["score"] + 0.5 + 1e-9)
    def order(e):
        best = min([p["rank"] for p in e["placements"] if "rank" in p] or [999])
        return (-round(e["score"], 6), -e["lists"], best, e["artist"].lower())
    ranked = sorted(albums.values(), key=order)
    for e in ranked:
        e["placements"].sort(key=lambda p: (p.get("rank", 999), p["list"]))
    return ranked


# ---------------------------------------------------------------------------------------------
# Putting it together
# ---------------------------------------------------------------------------------------------


def list_fixes(path=None):
    """Corrections kept by hand in list_fixes.json, each with the list's artist and title and why it's there:
    `apple` ({key: Apple id}): the record on Apple Music, for one its names can't find or find wrongly (RA's pick
    credited in Wingdings, "Lana" for SZA's "SOS Deluxe: LANA"), shown under the list's names when the row says
    `listNames` (Apple's are glyphs); `notAlbums` ({key: {list ids}}, an empty set for
    every list): a line that isn't an album on those lists (NPR's mid-year page has its songs on it too, and a
    page's newsletter box was read as a line). Keys are `feed.key` of the list's lead artist and title, as
    `aggregate` gives them."""
    try:
        with open(path or FIXES_FILE, encoding="utf-8") as file:
            rows = json.load(file)
    except (OSError, ValueError):
        return {"apple": {}, "notAlbums": {}, "listNames": set()}
    apple = {feed.key(feed.lead_artist(r["artist"]), r["title"]): str(r["id"])
             for r in rows.get("apple", []) if r.get("artist") and r.get("title") and str(r.get("id", "")).isdigit()}
    named = {feed.key(feed.lead_artist(r["artist"]), r["title"]) for r in rows.get("apple", []) if r.get("listNames")}
    not_albums = {}
    for r in rows.get("notAlbums", []):
        if r.get("artist") is not None and r.get("title") is not None:
            not_albums.setdefault(feed.key(feed.lead_artist(r["artist"]), r["title"]), set()).update(r.get("lists") or [])
    return {"apple": apple, "notAlbums": not_albums, "listNames": named}


def left_out(fixes, list_id, artist, album):
    """Whether a list's line is one `list_fixes` says isn't an album on that list."""
    lists = fixes["notAlbums"].get(feed.key(feed.lead_artist(artist), album))
    return lists is not None and (not lists or list_id in lists)


def in_year(apple, year):
    """Whether Apple dates a record the list's year, the year before (December's records are on either year's lists) or
    the year after (a release date moved). A record dated years before isn't the one the list picked: Chanel Beads
    named their 2026 album "Your Day Will Come" after their 2024 one, and an artist called Wingdings has a 2019 EP of
    that name."""
    found = str((apple or {}).get("year") or "")
    return not found.isdigit() or year - 1 <= int(found) <= year + 1


def an_excerpt(apple, title):
    """Whether Apple's record is a single cut from the album rather than the album: "The Days Pass Quickly Immersed in
    the Shadow of Eternity (Excerpt) (feat. Norbert Rodenkirchen) [Radio Edit] - Single" for Lea Bertucci's album."""
    name = (apple or {}).get("album") or ""
    return name.endswith(" - Single") and feed.extra_edition(name, title)


def exact_share(share):
    """A critic's share of a publication's vote as lists.json keeps it (0.3333) back to the fraction it was (1/3)."""
    k = round(1 / share) if share else 1
    return 1 / k if k and abs(1 / k - share) < 1e-3 else share


def settle(page):
    """A page's albums ranked again from their placements, after `tidy` has left lines out or put two entries of one
    record together: the points each list gives (as `aggregate` counts them), then the order `aggregate` gives."""
    lists = {l["id"]: l for l in page["lists"]}
    for album in page["albums"]:
        score = 0.0
        for p in album["placements"]:
            l = lists.get(p["list"])
            if not l:
                continue
            rank = p.get("rank")
            score += exact_share(l.get("share", 1)) * (RANKED_OTHER if rank is None and l["ranked"] else points(rank, l["size"]))
        album["_score"] = score
        album["points"] = int(score + 0.5 + 1e-9)
        album["lists"] = len(album["placements"])
        album["top10"] = sum(1 for p in album["placements"] if p.get("rank") is not None and p["rank"] <= 10)
        album["firsts"] = sum(1 for p in album["placements"] if p.get("rank") == 1)
        album["placements"].sort(key=lambda p: (p.get("rank", 999), p["list"]))

    def order(a):
        # Albums that tie keep the order they had: `aggregate` broke the tie by the credit the lists gave, which an
        # entry Apple Music has no longer shows.
        best = min([p["rank"] for p in a["placements"] if "rank" in p] or [999])
        return (-round(a["_score"], 6), -a["lists"], best)
    page["albums"] = [a for a in page["albums"] if a["placements"]]
    page["albums"].sort(key=order)
    for album in page["albums"]:
        del album["_score"]


def same_record_twice(albums):
    """Entries of one page that Apple Music has as one record (a record two lists credit two ways, "The Messthetics and
    James Brandon Lewis" and "The Messthetics & James Brandon Lewis", or a line read with its names in the wrong place)
    put together: the placements of both, a list's best place where both were on it, under the entry with more
    points. Returns how many were put together."""
    first, merged = {}, 0
    for album in list(albums):
        aid = album.get("appleMusicID")
        if not aid:
            continue
        held = first.get(aid)
        if held is None:
            first[aid] = album
            continue
        places = {p["list"]: p for p in held["placements"]}
        for p in album["placements"]:
            other = places.get(p["list"])
            if other is None:
                places[p["list"]] = p
            elif p.get("rank") is not None and (other.get("rank") is None or p["rank"] < other["rank"]):
                places[p["list"]] = p
        held["placements"] = list(places.values())
        albums.remove(album)
        merged += 1
        log(f"  {album['artist']} – {album['title']} is {held['artist']} – {held['title']} on Apple Music: put together")
    return merged


# A word that tells one volume from another: "2", "II", "two", the "B" of "Side B".
NUMBER_WORD = re.compile(r"\d+|[ivx]+|b|c|d|one|two|three|four|five|six|seven|eight|nine|ten|first|second|third|fourth|fifth")


def spelt_twice(albums):
    """Albums only one list has, given by it twice in slightly different words ("Nude Descending a Staircase Headless"
    and "Nude Descending Staircase Headless", from the list's page and the index's copy, or two of its critics), made
    one: the entry Apple Music has stays. Numbers have to agree, however they're written, so "Volume 1" and "Volume 2",
    "Vol. I" and "Vol. II" or "Side A" and "Side B" are two. Returns how many were left out."""
    alone, dropped = {}, 0
    for album in albums:
        if len(album["placements"]) == 1:
            alone.setdefault((album["placements"][0]["list"], album["placements"][0].get("rank")), []).append(album)
    for group in alone.values():
        kept = []  # (album, its words)
        for album in sorted(group, key=lambda a: not a.get("appleMusicID")):
            words = sorted(w for w in credit_words(f"{album['artist']} {album['title']}") if w != "a")
            numbers = [w for w in words if NUMBER_WORD.fullmatch(w)]
            twin = next((k for k, theirs in kept if [w for w in theirs if NUMBER_WORD.fullmatch(w)] == numbers and (
                theirs == words or difflib.SequenceMatcher(None, " ".join(theirs), " ".join(words)).ratio() >= 0.93)), None)
            if twin is None or album.get("appleMusicID"):
                kept.append((album, words))
                continue
            albums.remove(album)
            dropped += 1
            log(f"  {album['artist']} – {album['title']} is {twin['artist']} – {twin['title']}, spelt twice by one list")
    return dropped


class Finder:
    """Apple Music's record for each album on a page, out of one run's budget of look-ups (`budget`, [number]) and
    kept in `cache` (lists_memory's appleCache) between runs, with list_fixes.json's corrections (`fixes`)."""

    def __init__(self, cache, budget, fixes):
        self.cache, self.budget, self.fixes = cache, budget, fixes

    def lookup(self, artist, title):
        cached = self.cache.get(feed.key(artist, title))
        if cached is not None and "missAt" in cached and cached.get("v") != feed.MATCH_VERSION:
            cached = None  # a miss from before matching last changed: asked again, out of this run's budget
        if cached is None and self.budget[0] <= 0:
            return None
        if cached is None:
            self.budget[0] -= 1
        started = time.time()
        apple = feed.apple_lookup(artist, title, self.cache, "album", fresh_misses=True)
        if cached is None:
            log(f"  looked up {artist} – {title}: {'found' if apple else 'not found'} ({time.time() - started:.0f}s)")
        return apple

    def by_hand(self, aid):
        """The record list_fixes.json names, by its Apple id: asked once and kept, as look-ups are."""
        held = self.cache.get("id:" + aid)
        if held is None and self.budget[0] > 0:
            self.budget[0] -= 1
            try:
                answer = json.loads(feed.fetch(f"https://itunes.apple.com/lookup?id={aid}"))
                time.sleep(3.2)
                hit = next((r for r in answer.get("results", []) if r.get("wrapperType") == "collection"), None)
                held = {"id": aid, "artist": hit["artistName"], "album": hit["collectionName"],
                        "artwork": hit.get("artworkUrl100", "").replace("100x100", "600x600"),
                        "year": (hit.get("releaseDate") or "")[:4], "genre": hit.get("primaryGenreName", "")} if hit else {}
                self.cache["id:" + aid] = held
            except Exception as error:
                log(f"  couldn't look up {aid}: {error}")
        return held or None

    def this_years(self, artist, title, year):
        """This year's record of that name when Apple's search found an older one (see `in_year`): the artist's own
        albums are asked, the title exact. None when they have no record of that name from about the list's year.
        A miss is asked again after `THIS_YEARS_RETRY_DAYS`, as the search's are: the new record may reach Apple Music
        after the lists name it, and the old one the search found is kept for good."""
        k = f"y{year}|{feed.key(artist, title)}"
        held = self.cache.get(k)
        if held is not None and "id" not in held:
            when = feed.parse_date(held.get("missAt") or "")
            if when is None or (dt.datetime.now(dt.timezone.utc) - when).days >= THIS_YEARS_RETRY_DAYS:
                held = None  # asked again, out of this run's budget
        if held is None and self.budget[0] > 0:
            self.budget[0] -= 1
            held = {}
            try:
                for credit in dict.fromkeys([artist, feed.lead_artist(artist)]):
                    hit = feed.album_by_artist(credit, title, fits=lambda a: in_year(
                        {"year": (a.get("releaseDate") or "")[:4]}, year) and not a["collectionName"].endswith(" - Single")
                        and feed.key("", re.sub(r" - EP$", "", a["collectionName"])) == feed.key("", title))
                    if hit:
                        held = hit
                        break
                self.cache[k] = held or {"missAt": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
            except Exception as error:
                log(f"  couldn't look for this year's {artist} – {title}: {error}")
                held = None
        return held if held and "id" in held else None

    def find(self, key, artist, title, year):
        """Apple's record for one of the year's albums: the one list_fixes.json names, else the one its names find,
        when Apple dates it about the list's year."""
        if key in self.fixes["apple"]:
            return self.by_hand(self.fixes["apple"][key])
        apple = self.lookup(artist, title)
        if not apple and " / " in title:
            # Two records picked as one ("Eeeeeeee / Uuuuuuuu", Picture's pair of albums on RA's list): the
            # first of them Apple Music has stands for the pick.
            for part in [p.strip() for p in title.split(" / ") if p.strip()]:
                apple = self.lookup(artist, part)
                if apple:
                    break
        if apple and an_excerpt(apple, title):
            log(f"  {artist} – {title}: Apple has only {apple['album']}")
            apple = None
        if apple and not in_year(apple, year):
            log(f"  {artist} – {title}: Apple's {apple['album']} is from {apple['year']}, looking for {year}'s")
            apple = self.this_years(artist, title, year)
        return apple

    def find_rest(self, key, artist, title, year):
        """`find` for an album past the first MAX_ALBUMS, most of them on one list: what's already known costs nothing,
        and Apple is asked only with what's left of the run's budget. There are hundreds Apple Music doesn't have, so
        one is asked about again after `REST_RETRY_DAYS`, out of the budget, not every other day as the page's are."""
        cached = self.cache.get(feed.key(artist, title))
        if key not in self.fixes["apple"] and (cached is None or "missAt" in cached):
            when = feed.parse_date(cached["missAt"]) if cached and cached.get("v") == feed.MATCH_VERSION else None
            if when and (dt.datetime.now(dt.timezone.utc) - when).days < REST_RETRY_DAYS:
                return None
            if self.budget[0] <= 0:
                return None
            if when:
                self.budget[0] -= 1  # `lookup` counts only what was never asked
        return self.find(key, artist, title, year)


def full_file(year):
    """Where a year-end page's every album goes: lists-2026.json, beside lists.json."""
    return os.path.join(os.path.dirname(OUTPUT), f"lists-{year}.json")


def every_album(page):
    """A page read back from lists.json with every album it had, from the year's own file when there is one. That file
    is written in the same run as lists.json, so its first albums are the page's."""
    if page.get("soFar"):
        return page
    try:
        with open(full_file(page["year"]), encoding="utf-8") as file:
            return next(y for y in json.load(file)["years"] if y["year"] == page["year"])
    except (OSError, ValueError, KeyError, StopIteration):
        return page


def write_pages(pages, now):
    """Writes lists.json, each page cut to its first MAX_ALBUMS, and every album of each year-end page in the year's
    own file. `total` is how many there are in all; a mid-year page has none, since nothing holds its others."""
    head = {
        "version": 1,
        "generatedAt": stamp(now),
        "points": {"ranked": {"1": 10, "2": 8, "3": 6, "top10": 5, "top25": 3, "other": 1},
                   "unranked": {"upTo10": 5, "upTo25": 3, "longer": 1}},
    }
    short = [{**{k: v for k, v in page.items() if k != "albums"},
              **({} if page.get("soFar") else {"total": len(page["albums"])}),
              "albums": page["albums"][:MAX_ALBUMS]} for page in pages]
    with open(OUTPUT, "w") as f:
        json.dump({**head, "years": short}, f, indent=1, ensure_ascii=False)
    for page in pages:
        if page.get("soFar"):
            continue
        with open(full_file(page["year"]), "w") as f:
            json.dump({**head, "years": [{**page, "total": len(page["albums"])}]}, f, indent=1, ensure_ascii=False)


def tidy(page, year, fixes, find, elsewhere_cache, now, others):
    """A kept page brought up to this run's rules (see main): the lines list_fixes.json says aren't albums taken off,
    a record Apple dates years before the list's looked for again (`in_year`), and the albums with no Apple Music
    record looked for again under the names the lists gave them (`find`: list_fixes.json first, then Apple's
    search, out of the run's budget of look-ups). Changes `page` in place."""
    sizes = {l["id"]: l for l in page["lists"]}
    for album in page["albums"]:
        key = album["id"].split(":", 1)[1]
        lists = fixes["notAlbums"].get(key)
        if lists is None:
            continue
        for p in [p for p in album["placements"] if not lists or p["list"] in lists]:
            album["placements"].remove(p)
            if p["list"] in sizes:
                sizes[p["list"]]["size"] -= 1  # the list is a line shorter
    settle(page)
    for album in page["albums"][:MAX_ALBUMS]:
        key = album["id"].split(":", 1)[1]
        if (album.get("appleMusicID") and key not in fixes["apple"] and in_year(album, year)
                and not an_excerpt({"album": album["title"]}, "")):
            continue
        title = album["title"]
        if album.get("appleMusicID") and an_excerpt({"album": album["title"]}, ""):
            title = re.sub(r"\s*[\(\[].*$", "", re.sub(r" - Single$", "", title))  # the album it was cut from
        apple = find(key, album["artist"], title, year)
        if apple:
            if key not in fixes["listNames"]:
                album.update({"title": apple["album"], "artist": apple["artist"]})
            album.update({"year": apple["year"], "appleMusicID": apple["id"], "artworkURL": apple["artwork"],
                          "genres": [g for g in [feed.genre_of(apple.get("genre"))] if g]})
            album.pop("elsewhere", None)
        elif album.get("appleMusicID") and key not in fixes["apple"]:
            # Apple's record isn't this year's (or is a cut from the album) and the artist has none that is: what the
            # lists named, not found. A record kept by hand that couldn't be asked about this run stays as it was.
            album.update({"appleMusicID": None, "artworkURL": None, "genres": [], "year": str(year), "title": title})
    add_elsewhere(page["albums"][:MAX_ALBUMS], elsewhere_cache, now, others)
    add_elsewhere(page["albums"][MAX_ALBUMS:], elsewhere_cache, now, [0])


def midyear_lists(year):
    """The mid-year lists kept by hand in midyear_lists.json for one year: [{outlet, url, entries?}]."""
    try:
        return json.load(open(MIDYEAR)).get(str(year), [])
    except (OSError, ValueError):
        return []


def yearend_lists(year):
    """Year-end lists kept by hand in midyear_lists.json under "yearEnd" (a page the index doesn't carry and the
    readers get wrong): [{outlet, url, title?, standIn?, entries}], the albums copied from the page."""
    try:
        return json.load(open(MIDYEAR)).get("yearEnd", {}).get(str(year), [])
    except (OSError, ValueError):
        return []


def page_address(url):
    """A list's address as two copies of it can differ: "https://www.x.com/list/" and "http://x.com/list" are one page."""
    parts = urllib.parse.urlsplit(url.strip())
    return parts.netloc.lower().removeprefix("www.") + parts.path.rstrip("/")


def kept_reading(saved, entries, how):
    """What to keep after reading a page again: the new reading when it found a list, else the earlier one.
    A page read well before and now behind a firewall keeps what it said then. A new reading that finds a list
    wins even when it's shorter: a reader that has learned the page's layout drops lines it took for entries
    before (The Classic Review's newsletter box read as an album)."""
    if saved and len(entries or []) < MIN_ENTRIES and len(saved.get("entries") or []) > len(entries or []):
        return saved["entries"], saved.get("how") or "page"
    return entries, how


def gather(year, now, memory, budget, discovered, so_far=False):
    """Every list for one year, each read once and kept in memory: [{id, outlet, title, url, ranked, entries, from}].
    `so_far`: the year's mid-year lists instead, from midyear_lists.json and the feeds (the index doesn't keep them)."""
    pages = memory.setdefault("pages", {})
    index = memory.setdefault("index", {})

    def can_read():
        if budget[0] <= 0:
            return False
        budget[0] -= 1
        return True

    lists, refreshed = [], 0
    for found in ([] if so_far else index_years_lists(year)):
        path = found["index"]
        held = index.get(path)
        # A list the index page was read for by an older reader is read again, a few a run, so the new ones keep
        # most of the budget. Pages it skipped (books, films) stay skipped.
        stale = held is not None and held.get("version") != INDEX_VERSION and not held.get("skip")
        if (held is None or (stale and refreshed < INDEX_REFRESH)) and can_read():
            refreshed += 1 if stale else 0
            try:
                index[path] = {**(read_index_list(path) or {"skip": True}), "version": INDEX_VERSION}
            except Exception as error:
                log(f"  couldn't read {path}: {error}")
                continue
        item = index.get(path)
        if not item or item.get("skip") or not item.get("url"):
            continue
        if item.get("solo"):
            # A critic's own list, for no publication (a newsletter, a personal page). Album of the Year leaves these
            # out, and Acclaimed Music rules them out too: the page is the publications' lists.
            log(f"  {year} {item['outlet']}: a critic's own list, left out")
            continue
        lists.append({**item, "index": path})
    # Several critics' lists on one page (Variety's three, the New York Times' two): a reading of the page holds all of
    # them at once, so each critic's list is the index's copy of it.
    addresses = collections.Counter(page_address(l["url"]) for l in lists)
    shared_pages = {a for a, n in addresses.items() if n > 1}
    if so_far:
        # A list whose page the readers get wrong can carry its albums in the file ("entries"), copied from the
        # page by hand. Those are used as they are, and the page isn't read.
        lists += [{"outlet": m["outlet"], "title": m.get("title", f"Best albums of {year} so far"), "url": m["url"],
                   "ranked": None, "entries": [tuple(e) for e in m.get("entries", [])], "writer": None,
                   "byHand": bool(m.get("entries"))}
                  for m in midyear_lists(year)]
    else:
        held = {l["url"] for l in lists}
        lists += [{"outlet": m["outlet"], "title": m.get("title", f"Best albums of {year}"), "url": m["url"],
                   "ranked": None, "entries": [tuple(e) for e in m.get("entries", [])], "writer": None,
                   "byHand": bool(m.get("entries"))}
                  for m in yearend_lists(year) if m["url"] not in held]
    known = {l["url"] for l in lists}
    lists += [{"outlet": d["outlet"], "title": d["title"], "url": d["url"], "ranked": None, "entries": [], "writer": None}
              for d in discovered if d["year"] == year and d.get("soFar", False) == so_far and d["url"] not in known]
    # A stand-in stays one by its address, so it still gives way when the index or a feed carries the same page.
    stand_ins = set() if so_far else {page_address(m["url"]) for m in yearend_lists(year) if m.get("standIn")}

    result = []
    for item in lists:
        if item.get("byHand"):
            entries = [tuple(e) for e in item["entries"]]
            result.append({"id": feed.slugify(f"{item['outlet']} {year}"), "outlet": item["outlet"], "writer": None,
                           "title": item["title"], "url": item["url"], "ranked": any(r is not None for r, _, _ in entries),
                           "entries": entries, "from": "file", "standIn": page_address(item["url"]) in stand_ins})
            log(f"  {year} {item['outlet']}: {len(entries)} albums from midyear_lists.json")
            continue
        index_entries = [tuple(e) for e in item.get("entries", [])]
        if page_address(item["url"]) in shared_pages and len(index_entries) >= MIN_ENTRIES:
            saved = None
        else:
            saved = pages.get(item["url"])
            tried = feed.parse_date(saved.get("at")) if saved else None
            if (saved is None or saved.get("version") != VERSION
                    or (not saved.get("entries") and tried and (now - tried).days >= RETRY_DAYS)):
                if can_read():
                    entries, how = kept_reading(saved, *read_original(item["url"], now))
                    saved = pages[item["url"]] = {"entries": entries or [], "how": how, "at": stamp(now), "version": VERSION}
        page_entries = believable([tuple(e) for e in (saved or {}).get("entries", [])], item["title"])
        alternates = {}
        if len(page_entries) >= MIN_ENTRIES and agrees(page_entries, index_entries):
            # Only once the page is known to be the list: a short list is counted with its page's own lines, or it
            # could fall under what agrees() asks for and be lost whole (Americana Highways, 8 albums of 11 lines).
            own = [e for e in page_entries if not page_line(e[1], e[2])]
            entries, source = merged(own, index_entries, alternates), "page"
        elif len(index_entries) >= MIN_ENTRIES:
            entries, source = index_entries, "index"
        else:
            why = "not believable" if (saved or {}).get("entries") and not page_entries else (saved or {}).get("how")
            log(f"  {year} {item['outlet']}: nothing readable ({why or 'not read yet'})")
            continue
        result.append({"id": feed.slugify(f"{item['outlet']} {item.get('writer') or ''} {year}"), "outlet": item["outlet"],
                       "writer": item.get("writer"), "title": item["title"], "url": item["url"],
                       "ranked": any(r is not None for r, _, _ in entries), "entries": entries, "from": source,
                       "standIn": page_address(item["url"]) in stand_ins,
                       "trusted": {(a, b) for _, a, b in index_entries}, "alternates": alternates})
        log(f"  {year} {item['outlet']}{' (' + item['writer'] + ')' if item.get('writer') else ''}: {len(entries)} albums from the {source}")
    return votes(result)



# ---------------------------------------------------------------------------------------------
# Albums Apple Music doesn't have: their cover, tracklist and where to get them, from MusicBrainz
# (its open data; one request a second, as it asks) and the Cover Art Archive. Never another streaming
# service: the link is the record's Bandcamp page when MusicBrainz knows it, else a Bandcamp search.
# ---------------------------------------------------------------------------------------------

def named(artist):
    """Whether an artist credit is a name a search can use: mostly letters and digits, not a string of symbols."""
    chars = [c for c in artist if not c.isspace()]
    return bool(chars) and sum(c.isalnum() for c in chars) / len(chars) > 0.6


def bandcamp_album(url):
    """Whether a link is an album page on Bandcamp itself (an artist's or label's *.bandcamp.com), read the way a
    browser would, so a look-alike such as `https://elsewhere.example?x.bandcamp.com/album/` never passes."""
    # Spaces, tabs and backslashes are dropped or bent by some readers, and the app can't read an address with them.
    if not isinstance(url, str) or re.search(r"[\s\\\x00-\x1f\x7f]", url):
        return False
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    # The whole address part, not just the host: no login, no port, no stray characters.
    return (parts.scheme == "https" and re.fullmatch(r"[a-z0-9-]+\.bandcamp\.com", parts.netloc.lower()) is not None
            and parts.path.startswith("/album/"))


def bandcamp_search(artist, title):
    """Bandcamp's own search for the record: where to look when nobody has written down its page."""
    words = f"{artist} {title}" if named(artist) and artist.lower() != "various artists" else title
    return "https://bandcamp.com/search?item_type=a&q=" + urllib.parse.quote_plus(words)


def musicbrainz(path):
    data = json.loads(feed.fetch("https://musicbrainz.org/ws/2/" + path, accept="application/json"))
    time.sleep(1.1)  # MusicBrainz allows one request a second
    return data


def elsewhere(artist, title):
    """{url, site, cover?, tracks} for a record, or None when MusicBrainz has no release that's clearly it."""
    if not named(artist):
        return None  # a credit made of symbols can't tell one record of that name from another
    def quoted(text):
        return text.replace('\\', ' ').replace('"', '\\"')
    query = f'release:"{quoted(title)}" AND artist:"{quoted(artist)}"'
    found = musicbrainz("release/?fmt=json&limit=10&query=" + urllib.parse.quote(query)).get("releases", [])
    wanted = feed.key("", title)
    names = {feed.key(n, "") for n in feed.artist_names(artist)}
    def credited(r):
        return {feed.key(c.get("name", ""), "") for c in r.get("artist-credit", [])} | {feed.key(c.get("artist", {}).get("name", ""), "") for c in r.get("artist-credit", [])}
    same = [r for r in found if r.get("score", 0) >= 90 and feed.key("", r.get("title", "")) == wanted
            and names & credited(r) and r.get("status", "Official") == "Official"]
    best, url = None, None
    for r in same[:4]:
        full = musicbrainz(f"release/{r['id']}?fmt=json&inc=url-rels+recordings")
        links = [x["url"]["resource"] for x in full.get("relations", []) if "url" in x]
        camp = next((u for u in links if bandcamp_album(u)), None)
        art = full.get("cover-art-archive", {}).get("front")
        score = (bool(camp), bool(art))
        if best is None or score > best[0]:
            best, url = (score, full), camp
        if camp and art:
            break
    if not best:
        return None
    full = best[1]
    tracks = [{"title": t.get("title", ""), **({"length": round(t["length"] / 1000)} if t.get("length") else {})}
              for m in full.get("media", []) for t in m.get("tracks", [])]
    return {"url": url or bandcamp_search(artist, title), "site": "Bandcamp", "page": bool(url),
            **({"cover": f"https://coverartarchive.org/release/{full['id']}/front-500"}
               if full.get("cover-art-archive", {}).get("front") else {}),
            "tracks": tracks[:60]}


def elsewhere_by_hand(path=None):
    """Where to find records Apple Music doesn't have, copied by hand into elsewhere.json from the list that picked
    them (a list's own "Listen on Bandcamp" link, say): {key: {url, site, page, note?}}. Only https addresses are
    kept."""
    try:
        with open(path or ELSEWHERE_FILE, encoding="utf-8") as file:
            rows = json.load(file).get("albums", [])
    except (OSError, ValueError):
        return {}
    found = {}
    for row in rows:
        url = row.get("url") or ""
        if not (row.get("artist") and row.get("title") and url.startswith("https://") and not re.search(r"\s", url)):
            continue
        found[feed.key(row["artist"], row["title"])] = {
            "url": url, "site": row.get("site") or site_of(url), "page": True,
            **({"note": row["note"]} if row.get("note") else {})}
    return found


def add_elsewhere(albums, cache, now, budget, by_hand=None):
    """Fills in `elsewhere` (and a cover) for the albums Apple Music doesn't have, best placed first."""
    by_hand = elsewhere_by_hand() if by_hand is None else by_hand
    for album in albums:
        if album.get("appleMusicID"):
            continue
        hand = by_hand.get(feed.key(album["artist"], album["title"]))
        if hand:
            album["elsewhere"] = {**hand, "tracks": []}
            if not album.get("artworkURL") and bandcamp_album(hand["url"]):
                # The cover from the Bandcamp page copied by hand, read once and kept apart from MusicBrainz's answers.
                # A page that gave no cover (or couldn't be read) is asked again after ELSEWHERE_DAYS.
                kept = cache.setdefault("hand|" + feed.key(album["artist"], album["title"]), {})
                tried = parse_date_safe(kept.get("at"))
                stale = not kept.get("bandcampCover") and (tried is None or (now - tried).days >= ELSEWHERE_DAYS)
                if stale and budget[0] > 0:
                    budget[0] -= 1
                    kept.update(bandcampCover=bandcamp_cover(hand["url"]), at=stamp(now))
                if kept.get("bandcampCover"):
                    album["artworkURL"] = kept["bandcampCover"]
            continue
        k = feed.key(album["artist"], album["title"])
        held = cache.get(k)
        fresh = held and (now - (parse_date_safe(held.get("at")) or now)).days < ELSEWHERE_DAYS
        if not fresh and budget[0] > 0:
            budget[0] -= 1
            try:
                held = {"at": stamp(now), "found": elsewhere(album["artist"], album["title"])}
                cache[k] = held
            except Exception as error:  # MusicBrainz busy or away: tried again next run
                feed.log(f"  MusicBrainz failed for {album['artist']} – {album['title']}: {error}")
        found = (held or {}).get("found")
        album["elsewhere"] = {"url": (found or {}).get("url") or bandcamp_search(album["artist"], album["title"]),
                              "site": "Bandcamp", "page": bool((found or {}).get("page")),
                              "tracks": (found or {}).get("tracks", [])}
        if not album.get("artworkURL") and (found or {}).get("cover"):
            album["artworkURL"] = found["cover"]
        page = album["elsewhere"]["url"] if album["elsewhere"]["page"] else None
        if not album.get("artworkURL") and page and bandcamp_album(page) and held is not None:
            # No cover in the Cover Art Archive: the one on the record's own Bandcamp page, read once and kept.
            if "bandcampCover" not in held and budget[0] > 0:
                budget[0] -= 1
                held["bandcampCover"] = bandcamp_cover(page)
            if held.get("bandcampCover"):
                album["artworkURL"] = held["bandcampCover"]


# The cover Bandcamp puts in an album page's link preview, on its own image server.
BANDCAMP_COVER = re.compile(r'<meta\s+property="og:image"\s+content="(https://f\d+\.bcbits\.com/img/a\d+_\d+\.jpg)"')


def bandcamp_cover(url):
    """The cover from a record's Bandcamp album page (its og:image, 700 px), read the way the job reads any page:
    as DeepCutsUnearth, where robots.txt allows (Bandcamp allows album pages). None when there's none to read."""
    if not bandcamp_album(url) or not feed.allowed(url):
        return None
    try:
        page = feed.fetch(url, accept=feed.PAGE_ACCEPT).decode(errors="replace")
        time.sleep(1)
    except Exception as error:
        feed.log(f"  couldn't read the Bandcamp page {url}: {error}")
        return None
    m = BANDCAMP_COVER.search(page[:60000])
    return m.group(1) if m else None


def parse_date_safe(value):
    try:
        return dt.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc) if value else None
    except ValueError:
        return None


def main():
    now = dt.datetime.now(dt.timezone.utc)
    memory = {}
    if os.path.exists(MEMORY):
        try:
            memory = json.load(open(MEMORY))
        except ValueError:
            pass
    previous = {}
    if os.path.exists(OUTPUT):
        try:
            previous = json.load(open(OUTPUT))
        except ValueError:
            pass
    apple_cache = memory.setdefault("appleCache", {})
    # Last year's lists until the end of February (a few come late), and this year's from November. Until this
    # year's year-end lists are out, its mid-year ones make a "so far" page.
    years = sorted({now.year - 1} | ({now.year} if now.month >= 11 else set()))
    budget, lookups, others = [MAX_PAGES], [MAX_LOOKUPS], [MAX_ELSEWHERE]
    elsewhere_cache = memory.setdefault("elsewhere", {})
    log("Looking for year-end and mid-year lists in the feeds…")
    discovered = remember_discovered(memory, lists_in_feeds(set(years) | {now.year}), set(years) | {now.year})

    fixes = list_fixes()
    finder = Finder(apple_cache, lookups, fixes)
    find = finder.find

    def apply(album, apple, key, e, year):
        """An entry with Apple's record on it, or with the lists' own names when there's none."""
        named = apple and key not in fixes["listNames"]
        album.update({
            "title": apple["album"] if named else e["title"], "artist": apple["artist"] if named else e["artist"],
            "year": apple["year"] if apple else str(year),
            "appleMusicID": apple["id"] if apple else None, "artworkURL": apple["artwork"] if apple else None,
            "genres": [g for g in [feed.genre_of(apple.get("genre")) if apple else None] if g]})

    rest = []  # (album, its entry from `aggregate`, year) for the albums past MAX_ALBUMS

    def build(year, so_far):
        log(f"Reading the {'mid-year ' if so_far else ''}lists of {year}…")
        lists = gather(year, now, memory, budget, discovered, so_far)
        # Lines that aren't albums on a list (list_fixes.json) are left out before anything is added up.
        lists = [{**l, "entries": [e for e in l["entries"] if not left_out(fixes, l["id"], e[1], e[2])]} for l in lists]
        lists = [l for l in lists if len(l["entries"]) >= MIN_ENTRIES]
        albums = []
        for place, e in enumerate(aggregate(lists)):
            album = {"id": f"{year}:{e['key']}", "title": "", "artist": "", "year": "", "appleMusicID": None,
                     "artworkURL": None, "genres": [], "points": e["points"], "lists": e["lists"], "top10": e["top10"],
                     "firsts": e["firsts"], "placements": e["placements"]}
            # Those past the page's end wait until every page's own albums have been asked about (below).
            apply(album, find(e["key"], e["artist"], e["title"], year) if place < MAX_ALBUMS else None, e["key"], e, year)
            if place >= MAX_ALBUMS and not so_far:
                rest.append((album, e, year))
            albums.append(album)
        add_elsewhere(albums[:MAX_ALBUMS], elsewhere_cache, now, others)
        print(f"{year}{' so far' if so_far else ''}: {len(lists)} lists, {len(albums)} albums "
              f"({sum(1 for a in albums[:MAX_ALBUMS] if a['appleMusicID'])} of the first {MAX_ALBUMS} found on Apple Music)")
        for a in albums[:10]:
            print(f"  {a['points']:4} pts  {a['lists']:3} lists  {a['artist']} – {a['title']}")
        return {
            "year": year, **({"soFar": True} if so_far else {}),
            "lists": [{"id": l["id"], "outlet": l["outlet"], **({"writer": l["writer"]} if l.get("writer") else {}),
                       "title": l["title"], "url": l["url"], "ranked": l["ranked"], "size": len(l["entries"]),
                       **({"share": round(l["share"], 4)} if l.get("share", 1) < 1 else {})}
                      for l in sorted(lists, key=lambda l: l["outlet"].lower())],
            "albums": albums,
        }

    # Year-end and mid-year lists are kept side by side, so the app can look back at either: keyed by year and kind.
    built = {(y["year"], bool(y.get("soFar"))): every_album(y) for y in previous.get("years", [])}
    made_now = set()
    for year in reversed(years):  # the newest first: it has first call on the run's look-ups
        made = build(year, so_far=False)
        if year < now.year or len(made["lists"]) >= YEAR_END_FROM:
            built[(year, False)] = made
            made_now.add((year, False))
    for year in sorted(set(years) | {now.year}):
        # A year's mid-year lists are read until its year-end lists take over the page, then kept as they were.
        # A past year's are read once, when they were never built.
        if (year, False) in built and (year, True) in built:
            continue
        if year < now.year and (year, True) in built:
            continue
        made = build(year, so_far=True)
        if len(made["lists"]) >= SO_FAR_FROM:
            built[(year, True)] = made
            made_now.add((year, True))

    # A page kept as it was (a year's mid-year lists once its year-end ones are out) is made with the rules of its
    # day: what list_fixes.json leaves out is taken off it, and its albums Apple Music wasn't found to have are
    # looked for again, as this run's pages' are.
    for (year, so_far), page in built.items():
        if (year, so_far) not in made_now:
            tidy(page, year, fixes, find, elsewhere_cache, now, others)

    # Then the albums past each page's end, with what's left of the look-ups. A run that Apple starts turning away
    # stops asking: a look-up that failed isn't kept, so it's made again next time.
    failed = 0
    for album, e, year in rest:
        left = lookups[0]
        apple = finder.find_rest(e["key"], e["artist"], e["title"], year)
        if lookups[0] < left and not apple and feed.key(e["artist"], e["title"]) not in apple_cache:
            failed += 1
            if failed == 3:
                log("  Apple is turning look-ups away: the rest wait for the next run")
                lookups[0] = 0
        apply(album, apple, e["key"], e, year)
    add_elsewhere([album for album, _, _ in rest], elsewhere_cache, now, [0])  # a Bandcamp search, nothing asked

    # Every page's albums, the kept ones too, point at an edition Apple Music streams (`feed.playable_editions`).
    pages = [built[k] for k in sorted(built, key=lambda k: (k[0], not k[1]), reverse=True)]
    # The first MAX_ALBUMS of each come first; the others get what's left of the run's look-ups.
    streams, checks = memory.setdefault("streams", {}), [feed.MAX_STREAM_CHECKS]
    moved = sum(feed.playable_editions([a for page in pages for a in part(page["albums"])], streams, now, checks)
                for part in (lambda albums: albums[:MAX_ALBUMS], lambda albums: albums[MAX_ALBUMS:]))
    if moved:
        print(f"{moved} albums moved to an edition Apple Music streams")
    # Two entries Apple Music has as one record are one entry.
    for page in pages:
        if same_record_twice(page["albums"]) + spelt_twice(page["albums"]):
            settle(page)
    write_pages(pages, now)
    with open(MEMORY, "w") as f:
        json.dump(memory, f, indent=1, ensure_ascii=False)
    if not any(page["albums"] for page in pages):
        sys.exit("No lists could be read.")


if __name__ == "__main__":
    main()
