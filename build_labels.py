#!/usr/bin/env python3
"""Builds labels.json: what each record label on the list has put out in the last year.

Apple Music can't be asked "what's new on this label": its own list for a label is often years
behind. MusicBrainz can, so once a day this asks it about every label in labels_list.json and
writes the answers to labels.json. The app reads that one file, finds the records on Apple Music
itself (by barcode, or by title and artist) and uses them as a way in to the label's newer artists.

Each label also gets a logo and a short write-up when Wikidata and Wikipedia have them, and a label
Apple Music has no page for gets its best-known albums (the ones ListenBrainz's listeners play most).

Nothing here knows which labels anyone follows: the list is the same for everybody.

    python3 build_labels.py             # writes labels.json
    python3 build_labels.py --resolve   # finds the MusicBrainz id of any label on the list without one
"""

import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import build_feed
from build_feed import fetch, log

# MusicBrainz asks for a User-Agent that says who is calling and where to find them: build_feed's does.

HERE = os.path.dirname(os.path.abspath(__file__))
LIST = os.path.join(HERE, "labels_list.json")
OUT = os.path.join(HERE, "labels.json")
API = "https://musicbrainz.org/ws/2/"
# MusicBrainz allows one request a second.
PAUSE = 1.1
# How far back releases are kept, and how far ahead (records announced but not out yet).
DAYS_BACK, DAYS_AHEAD = 365, 240
FEWEST = 3                 # the app makes a page for a label with no Apple Music page once it has this many (AppBuiltLabel.fewest)
# A label with more than this many releases in a year is cut off at the newest.
MOST = 400
# Words on the end of a label's name that don't tell two labels apart.
ENDINGS = {"records", "record", "recordings", "recording", "recs", "music", "inc", "llc", "ltd", "co", "company", "group", "entertainment"}
# Where a label's logo is looked up, and how wide the picture the app shows is asked for.
WIKIDATA = "https://www.wikidata.org/w/api.php"
COMMONS = "https://commons.wikimedia.org/wiki/Special:FilePath/"
# Where a logo's licence is looked up. Only logos Commons says need no credit (public domain, CC0) are kept: the app
# shows a logo with no author or licence beside it, which a CC BY-SA logo would need.
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
LOGO_WIDTH = 330
# Where a label's write-up comes from (the opening of its English Wikipedia article), and about how long it's kept.
WIKIPEDIA = "https://en.wikipedia.org/w/api.php"
ABOUT_LENGTH = 700
# Wikimedia's own rules for bots (mediawiki.org, API:Etiquette): one request at a time, and step back while their
# databases are behind by more than this many seconds (they answer "maxlag" and ask to be tried again in a moment).
MAXLAG = 5
# Wikidata's marks on a link to a Wikipedia page that only redirects somewhere else. A label with no article of its
# own is often linked to one that sends readers to its founder's or its band's (Backwoodz Studioz goes to billy woods):
# that's not a write-up of the label.
REDIRECT_BADGES = {"Q70893996", "Q70894304"}
# Where a record's popularity comes from: how many times ListenBrainz's listeners have played it.
POPULARITY = "https://api.listenbrainz.org/1/popularity/release-group"
# How many of a label's best-known records are kept, how many of them one artist can have,
# and how many days go by before they're worked out again (it's slow, and it hardly changes).
POPULAR_MOST, POPULAR_PER_ARTIST, POPULAR_DAYS = 40, 3, 30
# A label with more albums than MOST_PER_ASK is asked about a stretch of years at a time, this many releases from each.
POPULAR_PER_STRETCH = 300
STRETCHES = [(1900, 1969), (1970, 1979), (1980, 1989), (1990, 1999), (2000, 2009), (2010, 2019), (2020, 2100)]
# What a label "is" on MusicBrainz. A publisher or holding company with the same name isn't the label.
NOT_LABELS = {"Publisher", "Holding", "Rights Society", "Manufacturer", "Bootleg Production"}


def ask(path, **query):
    query["fmt"] = "json"
    answer = json.loads(fetch(API + path + "?" + urllib.parse.urlencode(query)))
    time.sleep(PAUSE)
    return answer


def plain(name):
    """A label's name with case, punctuation and "Records" taken off: "Sub Pop Records" is "sub pop"."""
    words = "".join(c.lower() if c.isalnum() else " " for c in name).split()
    while len(words) > 1 and words[-1] in ENDINGS:
        words.pop()
    return " ".join(words)


def choose(name, candidates, activity=None):
    """The MusicBrainz label that is this one, from a search's answers.

    It has to have the same name ("Records" and the like aside). When several do ("Young", "Black Box"),
    `activity` (how many releases each had lately, by id) settles it: the one that's putting records out,
    if it's well ahead of the rest. A publisher or holding company only counts when nothing else has the name.
    None when it can't be told.
    """
    wanted = plain(name)
    same = [c for c in candidates if plain(c.get("name", "")) == wanted]
    labels = [c for c in same if c.get("type") not in NOT_LABELS] or same
    if len(labels) == 1:
        return labels[0]["id"]
    if len(labels) > 1 and activity is not None:
        ranked = sorted(labels, key=lambda c: activity.get(c["id"], 0), reverse=True)
        first, second = activity.get(ranked[0]["id"], 0), activity.get(ranked[1]["id"], 0)
        if first >= 3 and first >= 3 * second:
            return ranked[0]["id"]
    return None


def same_named(name, candidates):
    """The candidates `choose` would have to pick between."""
    wanted = plain(name)
    same = [c for c in candidates if plain(c.get("name", "")) == wanted]
    return [c for c in same if c.get("type") not in NOT_LABELS] or same


def credit(release):
    """The artist as MusicBrainz credits it: "Haley Heynderickx & Max García Conover"."""
    return "".join(part.get("name", "") + part.get("joinphrase", "") for part in release.get("artist-credit", [])).strip()


def records(releases):
    """One entry per record, newest first. MusicBrainz lists every edition of a record (the LP, the CD,
    the download) as its own release; they're gathered under the record, with all their barcodes."""
    groups = {}
    for release in releases:
        group = (release.get("release-group") or {}).get("id") or release.get("id")
        groups.setdefault(group, []).append(release)
    found = []
    for editions in groups.values():
        dates = sorted(e["date"] for e in editions if e.get("date"))
        first = editions[0]
        found.append({
            "title": (first.get("release-group") or {}).get("title") or first.get("title", ""),
            "artist": credit(first),
            "date": dates[0] if dates else None,
            "upcs": sorted({e["barcode"] for e in editions if e.get("barcode")}),
        })
    found = [r for r in found if r["title"] and r["artist"]]
    found.sort(key=lambda r: (r["date"] or "", r["title"]), reverse=True)
    return found[:MOST]


def releases_of(mbid, today, years=1):
    """Everything MusicBrainz has on the label from the last year (or `years`), and what's announced."""
    return between(mbid, today - datetime.timedelta(days=years * DAYS_BACK), today + datetime.timedelta(days=DAYS_AHEAD))


# MusicBrainz refuses to page far into a long list of answers, so a stretch with more than this is asked for in two halves.
MOST_PER_ASK = 400


def between(mbid, since, until):
    """The label's releases dated from `since` to `until`, both included."""
    found, offset = [], 0
    while True:
        answer = ask("release", query=f"laid:{mbid} AND date:[{since.isoformat()} TO {until.isoformat()}]", limit=100, offset=offset)
        count = answer.get("count", 0)
        if count > MOST_PER_ASK and until > since:
            middle = since + (until - since) // 2
            return between(mbid, since, middle) + between(mbid, middle + datetime.timedelta(days=1), until)
        found += answer.get("releases", [])
        offset += 100
        if offset >= count or offset >= MOST_PER_ASK:
            return found


def resolve(labels, today):
    """Fills in the MusicBrainz id of each label that has none. Ones that can't be told apart are left for a person."""
    since = (today - datetime.timedelta(days=DAYS_BACK)).isoformat()
    until = (today + datetime.timedelta(days=DAYS_AHEAD)).isoformat()
    unsure = []
    for label in labels:
        if label.get("mbid"):
            continue
        try:
            # Searched without "Records" on the end: MusicBrainz often files "Epitaph Records" as plain "Epitaph".
            candidates = ask("label", query='label:"%s"' % plain(label["name"]), limit=25).get("labels", [])
            mbid = choose(label["name"], candidates)
            rivals = same_named(label["name"], candidates)
            if not mbid and len(rivals) > 1:
                activity = {c["id"]: ask("release", query=f'laid:{c["id"]} AND date:[{since} TO {until}]', limit=1).get("count", 0)
                            for c in rivals[:6]}
                mbid = choose(label["name"], candidates, activity)
        except Exception as error:
            unsure.append(f'{label["name"]}: {error}')
            continue
        if mbid:
            label["mbid"] = mbid
        else:
            names = ", ".join(f'{c.get("name")} [{c.get("type")}] {c.get("id")}' for c in (rivals or candidates)[:4])
            unsure.append(f'{label["name"]}: {names or "nothing found"}')
    return unsure


def wikidata_id(label):
    """The label's Wikidata id ("Q1312934") from MusicBrainz's links for it, or "" when it has none."""
    for relation in label.get("relations", []):
        if relation.get("type") == "wikidata":
            return (relation.get("url") or {}).get("resource", "").rstrip("/").rsplit("/", 1)[-1]
    return ""


def logo_file(entity):
    """The file Wikidata gives as the label's logo ("Warp Records logo.svg"), or None."""
    for claim in (entity.get("claims") or {}).get("P154", []):
        value = ((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value")
        if isinstance(value, str) and value:
            return value
    return None


def logo_url(file):
    """Where Wikimedia Commons serves that file as a picture this wide (a PNG, whatever the file is)."""
    return COMMONS + urllib.parse.quote(file.replace(" ", "_")) + f"?width={LOGO_WIDTH}"


def article(entity):
    """The title of the label's English Wikipedia article ("Warp Records"), or None. A link Wikidata marks as going
    to a redirect doesn't count: the label has no article of its own."""
    link = (entity.get("sitelinks") or {}).get("enwiki") or {}
    if REDIRECT_BADGES & set(link.get("badges") or []):
        return None
    return link.get("title") or None


# Set when Wikimedia turns the job away (429 "too many requests", or 503): nothing more is asked of it this run, and
# every label keeps yesterday's logo and write-up. Its limits are shared by all its sites, so this covers Wikidata too.
WIKIMEDIA_REFUSED = []


class Lagged(RuntimeError):
    """A Wikimedia site said, on every try, that it's behind by more than MAXLAG seconds. Wikidata counts its query
    service's lag too (a minute behind there is a second here), which can stay high for hours: the job stops asking
    that site for the rest of the run, and every label keeps what it had."""


def wiki(api, params):
    """One answer from a Wikimedia API (Wikipedia's or Wikidata's), asked the way their rules for bots say
    (wikitech.wikimedia.org/wiki/Robot_policy, mediawiki.org API:Etiquette): with `maxlag`, waiting a little and asking
    once more when they say their databases are behind; waiting 5 seconds after an answer that took more than one; and,
    once they say "too many requests", not asking again this run (curl has already waited out their Retry-After)."""
    if WIKIMEDIA_REFUSED:
        raise RuntimeError(WIKIMEDIA_REFUSED[0])
    query = urllib.parse.urlencode({**params, "maxlag": MAXLAG})
    for attempt in range(3):
        started = time.monotonic()
        try:
            answer = json.loads(build_feed.fetch_once(api + "?" + query))
        except build_feed.FetchError as error:
            if error.status in (429, 503):
                WIKIMEDIA_REFUSED.append(f"Wikimedia turned the job away ({error.status}); every label keeps what it had")
            raise
        if time.monotonic() - started > 1:
            time.sleep(5)
        if (answer.get("error") or {}).get("code") != "maxlag":
            return answer
        time.sleep(5 * (attempt + 1))
    raise Lagged(f'{urllib.parse.urlsplit(api).hostname} is behind ({answer["error"].get("info", "maxlag")}); asked again next run')


def about(text, most=ABOUT_LENGTH):
    """The opening of a Wikipedia article, cut to about `most` characters at the end of a sentence.
    Paragraphs are kept apart by a blank line. None when there's nothing worth showing."""
    # Wikipedia's plain text leaves the brackets of a pronunciation behind with a gap where the symbols were:
    # "Arista Records ( ARR-ist-ə) is…", "Anjunabeats (, an-JOO-nə-beets) is…". Those go, and so do brackets left
    # empty, and the gap a footnote leaves before a full stop ("…and Jaco Pastorius .").
    text = re.sub(r"\s*\(\s+[^()]*\)|\s*\(\s*[,;][^()]*\)|\s*\(\s*\)", "", text or "")
    text = re.sub(r" +([.,;:])(?=\s|$)", r"\1", text)
    paragraphs = [" ".join(p.split()) for p in text.split("\n")]
    paragraphs = [p for p in paragraphs if p]
    kept, length = [], 0
    for paragraph in paragraphs:
        if length + len(paragraph) <= most:
            kept.append(paragraph)
            length += len(paragraph)
            continue
        # The part of this paragraph that fits, up to its last full stop.
        room = paragraph[:max(0, most - length)]
        stop = room.rfind(". ")
        if stop > 80 or (kept and stop > 0):
            kept.append(room[:stop + 1])
        elif not kept:
            # One long sentence: all of it rather than half.
            stop = paragraph.find(". ", most)
            kept.append(paragraph if stop < 0 or stop > most * 2 else paragraph[:stop + 1])
        break
    result = "\n\n".join(kept).strip()
    return result if len(result) >= 40 else None


def article_url(title):
    return "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))


def openings(titles, by_hand=frozenset()):
    """The opening of each of these Wikipedia articles, as plain text, by the title asked for, and the titles
    Wikipedia answered for (a title it answered for with no text has no write-up any more). Only a title named by
    hand (`by_hand`) may be a redirect: one from Wikidata that redirects isn't the label's own article."""
    found, answered = {}, set()
    for start in range(0, len(titles), 20):
        batch = titles[start:start + 20]
        try:
            answer = wiki(WIKIPEDIA, {"action": "query", "prop": "extracts", "exintro": 1, "explaintext": 1, "exlimit": 20,
                                      "redirects": 1, "format": "json", "titles": "|".join(batch)}).get("query", {})
        except Exception as error:
            log(f"  Wikipedia: {error}")
            if WIKIMEDIA_REFUSED or isinstance(error, Lagged):
                break
            continue
        found.update(extracts(batch, answer, by_hand))
        if answer.get("pages"):
            answered.update(batch)
        time.sleep(0.5)
    return found, answered


def extracts(titles, answer, by_hand=frozenset()):
    """Wikipedia answers under the article's own title, which isn't always the one asked for:
    it tidies titles ("normalized") and follows redirects. This files each answer under what was asked.
    A redirect is followed only for a title named by hand: Wikidata can link a label with no article of its own
    to a page that redirects to its founder's or its band's, which isn't about the label."""
    tidied = {change["from"]: change["to"] for change in answer.get("normalized", [])}
    redirected = {change["from"]: change["to"] for change in answer.get("redirects", [])}
    by_title = {page.get("title"): page.get("extract") for page in (answer.get("pages") or {}).values()}
    found = {}
    for title in titles:
        now = tidied.get(title, title)
        if now in redirected:
            if title not in by_hand:
                continue
            for _ in range(3):
                now = redirected.get(now, now)
        if by_title.get(now):
            found[title] = by_title[now]
    return found


def free_files(files):
    """Of these Commons files ("Warp Records logo.svg"), the ones Commons says can be shown with no credit: public
    domain or CC0 (its `AttributionRequired` is "false"). None when Commons couldn't be asked."""
    free = set()
    for start in range(0, len(files), 50):
        batch = files[start:start + 50]
        try:
            answer = wiki(COMMONS_API, {"action": "query", "prop": "imageinfo", "iiprop": "extmetadata",
                                        "iiextmetadatafilter": "AttributionRequired|LicenseShortName", "format": "json",
                                        "titles": "|".join("File:" + file for file in batch)}).get("query", {})
        except Exception as error:
            log(f"  Commons: {error}")
            return None
        free |= unrestricted(batch, answer)
        time.sleep(0.5)
    return free


def unrestricted(files, answer):
    """The files in one Commons answer that need no credit, by the name asked for (Commons tidies names: "File:" in front,
    a capital first letter, spaces for underscores)."""
    tidied = {change["from"]: change["to"] for change in answer.get("normalized", [])}
    needs = {}
    for page in (answer.get("pages") or {}).values():
        metadata = ((page.get("imageinfo") or [{}])[0].get("extmetadata") or {})
        needs[page.get("title")] = (metadata.get("AttributionRequired") or {}).get("value")
    return {file for file in files if needs.get(tidied.get("File:" + file, "File:" + file)) == "false"}


def add_wikidata(out, labels, kept):
    """Gives each label a short write-up, and each label Apple Music has no page for its logo, when Wikidata and
    Wikipedia have them. The app shows the write-up only when Apple Music has no description. A label with a page
    gets no logo (unless one is set by hand): the app shows a logo in place of Apple Music's own picture wherever the
    copy of the label it has carries none, and doesn't then go and ask Apple Music for the picture (`LabelStore.wantPicture`).
    A logo or an article set by hand in labels_list.json wins. The Wikidata id is looked up once and kept in labels.json,
    and so is the title of the article Wikidata links (`article`): the write-up is read from Wikipedia each day even when
    Wikidata is behind. Logos and titles are asked of Wikidata each day it answers, since they get added and replaced.
    A label that can't be asked about keeps what it had."""
    by_hand = {label.get("mbid"): label["logo"] for label in labels if label.get("logo")}
    wanted = []
    for entry in out:
        before = kept.get(entry["mbid"]) or {}
        for field in ("logo", "about", "aboutURL", "article"):
            if before.get(field):
                entry[field] = before[field]
        if "wikidata" in before:
            entry["wikidata"] = before["wikidata"]
        else:
            try:
                entry["wikidata"] = wikidata_id(ask("label/" + entry["mbid"], inc="url-rels"))
            except Exception as error:
                log(f'  {entry["name"]}: no Wikidata id ({error})')
                continue
        if entry["wikidata"]:
            wanted.append(entry)
    files = {}
    for start in range(0, len(wanted), 50):
        batch = wanted[start:start + 50]
        try:
            entities = wiki(WIKIDATA, {"action": "wbgetentities", "props": "claims|sitelinks", "sitefilter": "enwiki", "format": "json",
                                       "ids": "|".join(entry["wikidata"] for entry in batch)}).get("entities", {})
        except Exception as error:
            log(f"  Wikidata: {error}")
            if WIKIMEDIA_REFUSED or isinstance(error, Lagged):
                break
            continue
        for entry in batch:
            entity = entities.get(entry["wikidata"]) or {}
            file = logo_file(entity)
            if file and not entry.get("appleMusicID"):
                files[entry["mbid"]] = file
            else:
                entry.pop("logo", None)
            if article(entity):
                entry["article"] = article(entity)
            else:
                for field in ("article", "about", "aboutURL"):
                    entry.pop(field, None)
    # A logo is kept only when Commons says it needs no credit. If Commons can't be asked, each label keeps the logo it had.
    free = free_files(sorted(set(files.values()))) if files else set()
    if free is not None:
        for entry in out:
            if entry["mbid"] in files:
                if files[entry["mbid"]] in free:
                    entry["logo"] = logo_url(files[entry["mbid"]])
                else:
                    entry.pop("logo", None)
    articles = {entry["mbid"]: entry["article"] for entry in out if entry.get("article")}
    # An article named by hand in labels_list.json ("wikipedia") wins: MusicBrainz sometimes links a label to a
    # Wikidata entry with no article of its own (RCA's points at "RCA Records Label"). An empty one ("wikipedia": "")
    # means no write-up: the article Wikidata links is about something else (LSO Live's is the orchestra's).
    named, none = set(), set()
    for label in labels:
        if "wikipedia" in label and label.get("mbid"):
            if label["wikipedia"]:
                articles[label["mbid"]] = label["wikipedia"]
                named.add(label["wikipedia"])
            else:
                articles.pop(label["mbid"], None)
                none.add(label["mbid"])
    texts, answered = openings(sorted(set(articles.values())), named)
    for entry in out:
        title = articles.get(entry["mbid"])
        text = about(texts.get(title)) if title else None
        if text:
            entry["about"], entry["aboutURL"] = text, article_url(title)
        elif title in answered or entry["mbid"] in none:
            # Wikipedia answered, and there's nothing worth showing (the article went, or now redirects elsewhere),
            # or the write-up was switched off by hand.
            entry.pop("about", None)
            entry.pop("aboutURL", None)
        if entry["mbid"] in by_hand:
            entry["logo"] = by_hand[entry["mbid"]]
        elif entry.get("appleMusicID"):
            entry.pop("logo", None)
    log(f'{sum(1 for entry in out if entry.get("logo"))} logos, {sum(1 for entry in out if entry.get("about"))} write-ups')


def albums_of(mbid):
    """The label's albums, as MusicBrainz releases (every edition its own). All of them for a label with a few
    hundred; for a bigger one, some from each stretch of years, so its early records get a look in beside its new ones."""
    query = f"laid:{mbid} AND primarytype:album AND status:official"
    first = ask("release", query=query, limit=100, offset=0)
    count = first.get("count", 0)
    if count <= MOST_PER_ASK:
        found, offset = first.get("releases", []), 100
        while offset < count:
            found += ask("release", query=query, limit=100, offset=offset).get("releases", [])
            offset += 100
        return found
    found = []
    for since, until in STRETCHES:
        offset = 0
        while offset < POPULAR_PER_STRETCH:
            answer = ask("release", query=f"{query} AND date:[{since} TO {until}]", limit=100, offset=offset)
            found += answer.get("releases", [])
            offset += 100
            if offset >= answer.get("count", 0):
                break
    return found


def listens(groups):
    """How many times each of these records (MusicBrainz release groups) has been played on ListenBrainz."""
    counts = {}
    for start in range(0, len(groups), 400):
        body = json.dumps({"release_group_mbids": groups[start:start + 400]}).encode()
        for row in json.loads(listenbrainz(body)):
            counts[row["release_group_mbid"]] = row.get("total_listen_count") or 0
        time.sleep(PAUSE)
    return counts


def listenbrainz(body):
    """One answer from ListenBrainz's popularity API. It says how many more requests it takes before it wants a
    rest (X-RateLimit-Remaining) and how long that rest is (X-RateLimit-Reset-In): this waits it out, and asks
    once more after a 429 ("too many"), as its documentation asks."""
    for attempt in range(2):
        request = urllib.request.Request(POPULARITY, data=body, headers={"User-Agent": build_feed.USER_AGENT, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                if response.headers.get("X-RateLimit-Remaining") == "0":
                    time.sleep(rest(response.headers))
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code != 429 or attempt:
                raise
            time.sleep(rest(error.headers))


def rest(headers):
    """How long ListenBrainz asks to be left alone, in seconds (at most a minute)."""
    try:
        return min(60, int(headers.get("X-RateLimit-Reset-In") or headers.get("Retry-After") or 10) + 1)
    except ValueError:
        return 10


def best_known(releases, counts, most=POPULAR_MOST, per_artist=POPULAR_PER_ARTIST):
    """The label's most-played albums, most played first, in the shape `records` gives: one entry per record
    with every barcode. Nobody gets more than `per_artist` (or Columbia's list would be all Bob Dylan),
    compilations by various artists are left out, and so is anything nobody has played."""
    groups = {}
    for release in releases:
        group = (release.get("release-group") or {}).get("id")
        if group:
            groups.setdefault(group, []).append(release)
    ranked = sorted(groups, key=lambda group: (-counts.get(group, 0), group))
    found, taken = [], {}
    for group in ranked:
        if counts.get(group, 0) <= 0 or len(found) >= most:
            break
        editions = groups[group]
        first = editions[0]
        artist = credit(first)
        title = (first.get("release-group") or {}).get("title") or first.get("title", "")
        if not title or not artist or artist.lower() == "various artists" or taken.get(artist.lower(), 0) >= per_artist:
            continue
        taken[artist.lower()] = taken.get(artist.lower(), 0) + 1
        dates = sorted(e["date"] for e in editions if e.get("date"))
        found.append({"title": title, "artist": artist, "date": dates[0] if dates else None,
                      "upcs": sorted({e["barcode"] for e in editions if e.get("barcode")})[:12]})
    return found


def due(entry, before, today):
    """Whether a label's best-known records should be worked out again: never done, or done long enough ago.
    Labels take turns (by their id), so they don't all come round on the same day."""
    if "popular" not in before or not before.get("popularAt"):
        return True
    try:
        done = datetime.date.fromisoformat(before["popularAt"])
    except ValueError:
        return True
    return (today - done).days >= POPULAR_DAYS + int(entry["mbid"][:2], 16) % 10


def add_popular(out, kept, today):
    """Gives each label Apple Music has no page for its best-known albums. (A label with a page has Apple
    Music's own list.) Worked out once a month per label; one that can't be asked about keeps what it had."""
    done = 0
    for entry in out:
        if entry.get("appleMusicID"):
            continue
        before = kept.get(entry["mbid"]) or {}
        if "popular" in before:
            entry["popular"], entry["popularAt"] = before["popular"], before.get("popularAt")
        if not due(entry, before, today):
            continue
        try:
            releases = albums_of(entry["mbid"])
            groups = sorted({(r.get("release-group") or {}).get("id") for r in releases} - {None})
            entry["popular"] = best_known(releases, listens(groups))
            entry["popularAt"] = today.isoformat()
            done += 1
            log(f'{entry["name"]}: {len(entry["popular"])} best known, from {len(groups)} albums')
        except Exception as error:
            log(f'  {entry["name"]}: no best known ({error})')
    log(f"Best known worked out for {done} labels")


def build(labels, before, today):
    """labels.json's contents. A label MusicBrainz didn't answer for keeps what it had last time."""
    kept = {entry.get("mbid"): entry for entry in before.get("labels", [])}
    out, failed = [], 0
    for label in labels:
        if not label.get("mbid"):
            continue
        entry = {"name": label["name"], "mbid": label["mbid"], "releases": []}
        if label.get("appleMusicID"):
            entry["appleMusicID"] = label["appleMusicID"]
        # Other spellings of its name that albums carry. The app goes by these for a label with no page on Apple Music.
        if label.get("aka"):
            entry["aka"] = label["aka"]
        try:
            entry["releases"] = records(releases_of(label["mbid"], today))
            if len(entry["releases"]) < FEWEST:
                # A quiet year: the year before too, so the app still has enough to make the label a page.
                entry["releases"] = records(releases_of(label["mbid"], today, years=2))
        except Exception as error:
            failed += 1
            log(f'  {label["name"]}: {error}')
            entry["releases"] = (kept.get(label["mbid"]) or {}).get("releases", [])
        log(f'{label["name"]}: {len(entry["releases"])}')
        out.append(entry)
    add_wikidata(out, labels, kept)
    add_popular(out, kept, today)
    return out, failed


def main():
    with open(LIST) as file:
        labels = json.load(file)
    today = datetime.datetime.now(datetime.timezone.utc).date()
    if "--resolve" in sys.argv:
        unsure = resolve(labels, today)
        with open(LIST, "w") as file:
            json.dump(labels, file, indent=1, ensure_ascii=False)
            file.write("\n")
        print(f"{sum(1 for l in labels if l.get('mbid'))} of {len(labels)} labels have a MusicBrainz id.")
        for line in unsure:
            print("  unsure:", line)
        return
    before = {}
    if os.path.exists(OUT):
        with open(OUT) as file:
            before = json.load(file)
    out, failed = build(labels, before, today)
    # MusicBrainz down for the day: leave yesterday's file as it is.
    if not out or failed > len(out) / 2:
        sys.exit(f"MusicBrainz didn't answer for {failed} of {len(out)} labels. labels.json left alone.")
    result = {
        "generatedAt": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "MusicBrainz",
        "labels": out,
    }
    with open(OUT, "w") as file:
        json.dump(result, file, ensure_ascii=False, separators=(",", ":"))
        file.write("\n")
    print(f"{len(out)} labels, {sum(len(l['releases']) for l in out)} records, {failed} unanswered.")


if __name__ == "__main__":
    main()
