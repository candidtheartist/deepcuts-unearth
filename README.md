# Deep Cuts — Unearth feed

A job that works out which albums and songs are getting attention from music blogs,
curators, radio DJs and listeners, and writes one ranked list (`feed.json`) for the Deep Cuts app.
Every entry is tagged with its genres, so the app can put music close to someone's taste first.
There are no accounts and no server: GitHub runs the job and hosts the file.

## Sources

| Kind of music | Sources |
|---|---|
| Everything | Pitchfork (reviews, Best New Music, tracks, Best New Track), Bandcamp Daily (Album of the Day, Essential Releases, and its monthly "The Best … on Bandcamp" columns: hip-hop, Latin, country, jazz, metal, punk, ambient, electronic, contemporary classical, soul, experimental, field recordings and folk, each tagged with its genre), Stereogum (Album of the Week, single-song posts), The Guardian, Treble (reviews, Album of the Week), The Quietus, Beats Per Minute, Clash, God Is in the TV, Dusted, Sun 13, Everything Is Noise, musicOMH, Jenesaispop and Muzikalia (Spanish-language), Aquarium Drunkard, The Needle Drop (through the YouTube Data API), Gorilla vs. Bear, NME, DIY, Uncut, Spectrum Culture, Spill Magazine, mxdwn, Rolling Stone, Variety, Albumism, PopMatters (reviews, PopMatters Picks), NPR New Music Friday (the show's five albums and its critics' five picks, each week), The Line of Best Fit, No Ripcord (reviews, and the ones it tags Highly Rated or Believe the Hype), Mondo Sonoro and Rockdelux (Spanish-language; Rockdelux's Song of the Day too), Boomkat (the shop's new arrivals, less its reissues); songs: BBC Radio 6 Music's weekly playlist (its A, B and C lists), The Current and KUTX (each station's Song of the Day) |
| Alternative & indie | Post-Trash, Various Small Flames, The Alternative |
| Folk | KLOF Mag, The Guardian Folk Album of the Month, Various Small Flames |
| Country & Americana | Saving Country Music, Americana Highways, Americana UK, No Depression |
| Punk & emo | The Alternative, Dying Scene, Louder Than War, Chorus.fm (songs) |
| Metal & heavy | Angry Metal Guy, Last Rites, Heavy Blog Is Heavy, The Sleeping Shaman, Echoes and Dust, Toilet ov Hell |
| Hip-hop | Boom Bap Nation (songs), RapReviews, Shatter the Standards, Grown Up Rap, Monkeyboxing, The Word Is Bond, Underground Hip Hop Blog |
| R&B, soul and funk | Shatter the Standards, Twisted Soul, Monkeyboxing |
| Jazz | The Guardian Jazz Album of the Month, Jazz Trail, The Free Jazz Collective, UK Vibe (4/5 and up), UK Jazz News |
| Electronic | First Floor, Igloo Magazine, Electronic Sound, Inverted Audio (reviews), Hard Wax (the shop's new arrivals: techno, jungle, footwork, dubstep), Ban Ban Ton Ton (Balearic, downtempo), Acid Stag; songs: Inverted Audio, The Ransom Note, Bolting Bits (house), Trommel (minimal), Trance Attack (trance), Stereofox (beats, downtempo) |
| Ambient & experimental | A Closer Listen, Headphone Commute, Ambientblog, Freq, Foxy Digitalis (its Capsule Garden round-ups of tapes and small-run records) |
| Classical | The Guardian Classical, I Care If You Listen, MusicWeb International, The Classic Review |
| Global | The NATIVE, beehype, Rhythm Passport (songs), World A Reggae (songs) |
| Rock | The Fire Note, At The Barrier, Louder Than War, Echoes and Dust, Raven Sings the Blues (songs) |
| Pop | The Singles Jukebox, The Bias List (K-pop), Scandipop (all songs) |
| Latin | none yet: the good outlets block feed readers or write headlines that don't name the record. Latin entries come from the general sources and Apple's genre. |
| Radio | KEXP, KCRW (Eclectic 24 and the DJs' shows), triple j, NTS (picked and latest shows): what was played over the last week |
| Listeners | ListenBrainz: albums and songs played well above their monthly average this week. |

Only posts about one album or one song are used (a review, an "album of the day"): news,
interviews, lists and round-ups are skipped. Most name the record in the headline ("Artist – Album"). Where the
headline is a sentence ("Leon Bridges Shakes Up His Sound Once Again": Rolling Stone, Variety, PopMatters, Albumism),
the record is read from the rest of the feed item with `tagged()`: the post is tagged with the artist, its link reads
artist-album-review, and the album is whatever the headline quotes or else the link's words after the artist.

A post can also list several records, one to a line (NPR's New Music Friday episode notes): give the source a
`list` made with `listed(...)` in place of `parse`, and `title` to say which of the feed's posts are lists. A list can
read the whole post (`item["html"]`, the feed's `content:encoded`) when the records are in its headings (Foxy Digitalis).

A few sources are web pages, not feeds: give the source a `listing`, a function that turns the page into items, and
the page is read only where robots.txt allows. BBC 6 Music's playlist page (`bbc_playlist`) gives one item per song,
dated the week's first day; The Line of Best Fit's albums page (`linked(...)`) gives the links to its reviews, and each
review's page gives the rest (see Review pages).

Blog feeds are RSS, which sites publish for other apps to read. The job says who it is in its User-Agent
(`DeepCutsUnearth/1.2 (+https://deepcuts.space/bot)`, whose page, `site/bot.html`, says what it reads, what it keeps and how to turn it away), asks for feeds as a feed reader does, waits as long as a
busy site's `Retry-After` asks, and reads robots.txt as RFC 9309 says (no robots.txt means nothing is off limits;
one the site won't show means keep out; the job's own `RobotsRules` does this, because Python's `urllib.robotparser`
stops a group at a blank line and so misses rules like Chorus.fm's `Disallow: /feed/`). ListenBrainz data is open, and the
stations' playlists come from the JSON their own sites and apps read.

`python3 probe_sources.py` (or the "Probe sources" workflow, which runs it from GitHub's own servers) asks every
source how it answers: the status, which firewall answered, what robots.txt says, and which official alternatives work.
Given addresses (`python3 probe_sources.py https://…`, or listed in `probe_urls.txt` for the workflow) it only keeps
what each answers, in `probe/fetched/`, to look at a feed's new format.

Treble, Uncut, Muzikalia, Americana UK and Headphone Commute are on the list but answer every request with a
Cloudflare check (or a plain 403), and Boomkat and First Floor do so only to GitHub's servers, so they show as failed
in `status` unless the Cloudflare relay (below) is set up. DJ Mag was dropped: its feed carries news only. Our Culture was dropped in Dec 2026: it
stopped writing album reviews. Hearing Things was looked at and left out: its weekly picks are for paying subscribers.

## The Cloudflare relay

Boomkat and First Floor (and maybe others) turn away every request from GitHub's servers with a 403 but answer the same
bot from anywhere else, and GitHub skips many scheduled runs. `relay/` is a small Cloudflare Worker (free plan) that helps
with both:

- **Asking again from Cloudflare.** When a site answers the build with a 403 and the relay is set up (`UNEARTH_RELAY_URL`
  and `UNEARTH_RELAY_TOKEN`), `fetch` asks once more through the relay's `/fetch`. The relay asks as the same bot (same
  User-Agent, the build's Accept, nothing else), reads robots.txt itself under the same RFC 9309 rules (`relay/src/robots.js`
  mirrors `RobotsRules`; keep them in step) at every redirect, and hands back whatever the site said, bot checks
  included: it never tries to get past one. A request that carries its own headers (an API key) never goes through
  it. robots.txt goes through it too, so a site whose robots.txt GitHub's servers can't see is read by its real rules.
  The end of a feed build's log lists each site the relay was asked about and how it went. Only the build can use it
  (it needs the password in `UNEARTH_RELAY_TOKEN`), and only for the sites on its list (below).
- **Starting builds on time.** Every two hours at ten past, the relay starts the feed build (and at 04:10 UTC the label
  build) through GitHub's "run workflow" API, unless one is waiting or running or began recently. Lists still follow
  each feed build. Once that's seen working, the repository variable `RELAY_STARTS_BUILDS = true` makes GitHub's own
  schedule stand down (its runs show as skipped), so the two don't queue a second build behind each other.

**Only the sites on its list** (`RELAY_SITES` in `build_feed.py` and `SITES` in `relay/src/relay.js`, kept in step;
the relay refuses anything else, redirects included): today First Floor and Boomkat. A site goes on the list only after
checking by hand that it answers this bot, same User-Agent, from an ordinary connection, and turns away GitHub's
servers whatever the User-Agent, so the block is on GitHub's address range and not aimed at the bot. A site that
refuses the bot by name, by robots.txt or with a bot check it shows everyone never goes on it, and if a listed site
starts turning the relay away too, take it off.

It changes nothing for sites that turn everyone away (Treble, Uncut, the Cloudflare checks above) or whose robots.txt
says no. `npm test` in `relay/` checks it; `.github/workflows/relay.yml` checks it on pull requests and deploys it.

Setting it up (once, after this is on `main`):

1. **A Cloudflare token for Workers.** dash.cloudflare.com › profile icon (top right) › My Profile › API Tokens › Create
   Token › "Edit Cloudflare Workers" › Use template. Account Resources: your account. Zone Resources: Specific zone ›
   deepcuts.space. Continue to summary › Create Token › copy it.
2. **A workers.dev address.** In the dashboard's left menu, Workers & Pages. If it asks you to pick a workers.dev
   subdomain, pick one (say `deepcuts`).
3. **A GitHub token that can only start builds.** github.com › your picture › Settings › Developer settings › Personal
   access tokens › Fine-grained tokens › Generate new token. Name "Unearth relay", the longest expiry offered, Repository
   access › Only select repositories › deepcuts-unearth, Permissions › Repository permissions › Actions › Read and write.
   Generate token › copy it. When it runs out, the relay stops starting builds, and with `RELAY_STARTS_BUILDS` on
   nothing starts them: put the expiry date in your calendar, or pick "No expiration" (it can only start Actions runs
   on this one repository).
4. **A password for the relay.** In Terminal on the Mac: `openssl rand -hex 32`, and copy what it prints.
5. **Give them to this repository.** Settings › Secrets and variables › Actions › New repository secret, three times:
   `CLOUDFLARE_WORKERS_TOKEN` (1), `UNEARTH_DISPATCH_TOKEN` (3), `UNEARTH_RELAY_TOKEN` (4). `CLOUDFLARE_ACCOUNT_ID` is
   already there from the site.
6. **Deploy.** Actions › Deploy the Cloudflare relay › Run workflow › Run. In the finished run, the last step prints the
   relay's address and what First Floor and Boomkat answered through it (200 means it works).
7. **Point the builds at it.** Settings › Secrets and variables › Actions › Variables › New repository variable:
   `UNEARTH_RELAY_URL` = the address from step 6.
8. **A day later**, when Actions shows feed builds started by `workflow_dispatch` every two hours, add the variable
   `RELAY_STARTS_BUILDS` = `true`.

To pause it: in Cloudflare, Workers & Pages › deepcuts-unearth-relay › Settings › Variables and Secrets › PAUSED = `yes`
(or delete the `UNEARTH_RELAY_URL` variable here, and the builds stop asking it). Removing `RELAY_STARTS_BUILDS` brings
GitHub's own schedule back.

Feeds, like pages, are read only where robots.txt allows. That keeps out Chorus.fm (it bars `/feed/`) and Acid Stag
(it won't show its robots.txt), which show as failed in `status`. YouTube's robots.txt bars its RSS feeds, so The Needle
Drop's videos come from the YouTube Data API instead, with a key kept in the repository's `YOUTUBE_API_KEY` secret
(without it, that one source shows as failed). The key goes to curl on stdin, never on its command line or in a log.
YouTube's API terms don't let what it gives be kept more than 30 days without asking again, so Needle Drop mentions
have `keep_days: 30` (a source's own limit on how long a mention counts and is remembered; others use 60).

A Bandcamp Daily column names its records only on its own page, so a source with `post` (a function that reads the
page) opens each such post once, under the same rules as review pages below, and keeps the records it found.

## Review pages

One outlet so far (The Line of Best Fit) has sentence headlines and no review feed, so the job opens each
of its review pages, once, and reads which album it's about and what it scored from the schema.org data the
page carries for search engines (`review_data`). A source asks for this with `page` in place of `parse`. The rules:

- Only where the site's robots.txt allows it; a site whose robots.txt can't be read is left alone.
- Each page is read once, at most 15 new pages a run, a second apart. What it said is kept in `memory.json` (`pages`) for 90 days.
- Only the artist, album and score are kept: never any of the review's words. The app links to the review.
- The job says who it is, as it does for feeds, and never pretends to be a browser. A site that turns it away stays out.

A score changes what the review weighs: under 6.5 out of 10 it isn't a recommendation and is left out,
8 and up counts half as much again, 9 and up twice.

Most outlets don't carry this data (Rolling Stone, NPR, Albumism and PopMatters mark reviews as plain articles),
and Pitchfork shows its scores to subscribers only, which is why the others are read from their feeds.

## Picks added by hand

Some outlets turn the job away (a Cloudflare check, or a robots.txt that says no), so their picks can be copied in by
hand: `hand_picks.json` holds them, and each counts exactly as if the job had read it from that outlet's feed, for 60
days from its date. Copy only the artist, the title, the date and the link, never the outlet's words.

To add one on GitHub's website:

1. Open the repository, click `hand_picks.json`, then the pencil (Edit this file) at the top right of the file.
2. Inside the square brackets after `"picks":`, add a line like this one (put a comma between picks, none after the last):

   ```json
   {"source": "treble-aotw", "artist": "Lily Seabird", "title": "Lightspheres On Their Way", "date": "2026-12-01", "url": "https://www.treblezine.com/…"}
   ```

3. Click **Commit changes…**, then **Commit changes** again. The feed rebuilds straight away (Actions › Build Unearth feed).

`source` is the outlet's id. An album goes under an album outlet and a song under a song outlet. The outlets that turn
the job away today:

| id | Outlet | Kind |
|---|---|---|
| `treble-aotw` | Treble Album of the Week | album |
| `treble` | Treble | album |
| `uncut` | Uncut | album |
| `muzikalia` | Muzikalia | album |
| `americana-uk` | Americana UK | album |
| `headphone-commute` | Headphone Commute | album |
| `boomkat` | Boomkat | album |
| `first-floor` | First Floor | album |
| `chorus-fm` | Chorus.fm | song |
| `acid-stag` | Acid Stag | album |
| `acid-stag-songs` | Acid Stag | song |

Any other id in `build_feed.py` works too. A pick the job can't use (an id it doesn't know, a missing title, a date not
written YYYY-MM-DD) is skipped and named under `hand-picks` in `feed.json`'s `status`. It never stops the build, and
neither does a broken file.

## Radio

A song counts as "getting played" with 3 or more spins across at least 2 broadcasts, or a play on more
than one station. An album counts when DJs are playing more than one track from it. Anything a station
says came out before last year is left out, and a pick that only radio is behind has to be known to be new
(from the station or from Apple). Each station's mention carries its spins (`plays`), which the app shows
as "Played 14 times this week". The stations are asked every 6 hours, not on every run; the answer is kept
in `memory.json`.

NTS is read differently: about 150 of its latest shows plus the picked ones. Its DJs rarely repeat each other
(in a week of 2,600 songs, about a dozen are played by two shows), so it's treated more like a curator than a
station on rotation:

- Two shows playing the same song is enough.
- One play counts too, a little (0.6, where a blog post is 1 to 2), when the record is known to be new, or when
  a blog or curator is behind it as well. That's also how a single NTS play can back an album a blog reviewed.
- NTS names the artist and song only, so the album and year come from Apple: up to 400 songs each time the
  stations are asked, starting with artists the blogs are writing about, then artists another station is playing,
  then artists more than one show played, then the rest. Answers are kept in `memory.json`, so after the first
  day or two only new songs are asked about. Tracklists credit artists their own way ("A, B" for Apple's
  "B & A"), so the title has to match but one shared artist name is enough.
- Rows with no real name ("Unknown Artist", "ID") are skipped.

Bump `RADIO_RULES` when these rules change, so the next run reads the stations again instead of reusing saved trends.

To add a station, write a reader that returns one row per play and add it to `RADIO`.

## How albums are ranked

- Each mention counts by source (hand-picked "best" feeds count most) and loses half its weight every 10 days.
- An acclaimed record lasts longer: one that a hand-picked "best" feed chose, or that three or more outlets wrote about,
  loses half its weight every 20 days and stays for two months, not one.
- One outlet can have at most 8 albums and 6 songs on the list that nobody else is behind (`MAX_SOLO`), so a blog that
  reviews a lot doesn't outnumber the ones that pick. Its other reviews still count when someone else agrees.
  Hand-picked "best" feeds aren't capped: they're few already.
- A listener trend adds to the score in proportion to how fast the album is rising.
- A radio station counts by how often it played the record: about half its weight for a few spins, all of it for ten or more.
- Agreement is what lifts an album: 20% per extra outlet, and 40% for each different kind of source that agrees
  (blogs, curators, radio, listeners). An album one blog reviewed sits below one that a blog reviewed and DJs are playing.
- At most 30 albums and 20 songs that only radio is behind, and 15 more of each that only NTS is behind.
- The very top of ListenBrainz's chart is skipped: those albums are already everywhere.
- The list is the top 120 albums and 60 songs, plus up to 25 more albums and 10 more songs for each genre
  a specialist outlet covers, so a metal or jazz fan has more than a handful to look through.

## Genres

Each entry's `genres` is Apple's genre for it. Only when Apple has none (the job couldn't find it there)
do the genres of the specialist outlets that covered it stand in. The table that sorts Apple's genre names into ours is `GENRES`; the app keeps the
same one in `UnearthGenre.swift` to read the genres in someone's library, so change both together.

## Memory

Many blogs keep only their last ten posts in the feed. `memory.json` remembers every mention for 60 days,
so a review still counts after it has scrolled away (past 30 days, only an acclaimed record's do). The workflow commits it next to `feed.json`.

Change the numbers at the top of `build_feed.py`, or add a source to `SOURCES`: give it a `parse`
(usually `titled(...)` with a pattern for its titles), and `genres` if it sticks to one kind of music.
More things a source can say: `category` keeps only the items the feed files under that name (DIY's "Album Reviews"),
`any_category` keeps items filed under any of several (No Ripcord's "Highly Rated" and "Believe The Hype"), and `top` takes only the first few of a feed that's in order of merit. Sources with the same `feed` ask for it once.

## Running it

```bash
python3 build_feed.py --verbose
```

Standard library only. The first run takes about a quarter of an hour because Apple's search allows about 20 lookups a minute;
results are remembered in `feed.json` so later runs are quick.

## Label releases

`build_labels.py` writes a second file, `labels.json`: what each record label in `labels_list.json` has put out
in the last year, according to [MusicBrainz](https://musicbrainz.org). Apple Music's own list for a label is
often years behind, and it can't be asked for everything on a label, so the app uses these records as a way in:
it finds them on Apple Music by barcode (or title and artist) and follows their artists from there.
The list is the same for everybody, so nothing about which labels anyone follows leaves their phone.

```bash
python3 build_labels.py --verbose     # writes labels.json (one request a second: a few minutes)
python3 build_labels.py --resolve     # finds the MusicBrainz id of any label on the list without one
```

To add a label, put `{"name": "…"}` in `labels_list.json` (with `"appleMusicID"` if it has a page on Apple Music)
and run `--resolve`. A label with no `"appleMusicID"` is one Apple Music has no page for (Warp, Columbia, Interscope):
the app makes a page for each of those itself, from the records listed here, once it has at least three.
`"aka"` lists other spellings of its name that albums carry (`"Universal-Island Records Ltd."` for Island Records).
For a label with no page on Apple Music the build also looks for a logo: MusicBrainz's link to Wikidata, then
Wikidata's logo image, written to `labels.json` as the address of a picture on Wikimedia Commons (`"logo"`).
About half have one. To give a label one by hand, add `"logo": "https://…"` to its entry in `labels_list.json`.
Labels it calls "unsure" share their name with others: look the right one up on
musicbrainz.org and add its id as `"mbid"` by hand. `.github/workflows/labels.yml` runs the build once a day.

## Year-end lists

`build_lists.py` writes a third file, `lists.json`, for the app's Best of the Year page: the music press's year-end
album lists, added up the way [Album of the Year's aggregate](https://www.albumoftheyear.org/list/summary/) does it.
On a numbered list an album gets 10 points for #1, 8 for #2, 6 for #3, 5 for the rest of the top 10, 3 for the top 25
and 1 below that; on a list in no particular order, 5 when the list has 10 albums or fewer, 3 when it has 25 or fewer,
and 1 when it's longer. Albums are ranked by points, then by how many lists they're on, then by their best place.

Where the lists come from:

- [yearendlists.com](https://www.yearendlists.com) keeps an index of each year's notable lists with links to the
  publications' own pages. It says which lists exist. Each list is then read from the publication's page
  (`read_original`: whichever kind of heading most often reads "Artist – Album", "Artist: Album", "Artist, Album" or
  "‘Album’ – Artist", with its place when the page numbers them), checked against the index's copy, and filled in from it where the page left albums out or its numbers
  weren't places. The index's copy is used on its own only when a publication's page can't be read (robots.txt,
  a site that turns the job away, or a layout it can't make out).
- The feeds the Unearth job reads are searched for "best albums of the year" posts, so a list counts the day it's
  published, before the index has it.
- The index lists a writer's own list ("Rob Sheffield: Top 20 Albums of 2025, as published by Rolling Stone") as
  well as staff lists, and critics of no publication (Robert Christgau) under their own name. Book, film and prize
  pages (Mercury, Polaris) that its music pages point to are left out. Pages read before a change to this are read
  again once (`INDEX_VERSION`).
- One list per publication: its staff list, or when it has none the longest one of its writers made. A list kept
  by hand can be marked `"standIn": true` to count only until the publication has another: The Needle Drop's
  writers' Top 30 for 2026 counts until Anthony Fantano's own Top 50 comes out (the list Album of the Year counts),
  then his takes its place. It stays a stand-in by its address, so it still gives way if the index carries it too.
- Many publications sit behind Cloudflare, which shows GitHub's servers a "checking your browser" page instead
  of the list. Where that happens the job asks the site's WordPress API for the same post (an official, public
  part of WordPress sites), and then the Internet Archive's copy of the page. Never for a page robots.txt keeps
  the job out of, a site that won't show its robots.txt, a paywalled outlet (`PAYWALLED`) or a site that asks
  to be paid (402). A page read well once keeps what it said if the site later turns the job away.
  `lists_memory.json` says how each page was read (`how`: page, wordpress, archive, robots.txt, firewall, paywall…).

Until this year's year-end lists are out, its mid-year lists ("The 50 Best Albums of 2026 So Far") make a "so far"
page, marked `"soFar": true` in `lists.json`. The index doesn't keep mid-year lists, so they're listed by hand in
`midyear_lists.json` (outlet and address; add one there). Where the readers get a page wrong (SPIN puts the album
before the artist, Rough Trade's headings are its staff's names), the albums can be copied into the file as
`"entries": [[place or null, artist, album], …]`, and the page isn't read. The feeds add any "so far" posts they carry. Once ten
of the year's year-end lists can be read, the full year takes the "so far" page's place. Year-end lists the index
doesn't carry go in the same file under `"yearEnd"`, by year, always with their albums copied in (Bleep, The Needle
Drop's writers' list). Copy the places and albums as the page has them, but credit a record the way the other lists
already do when the page names it another way (the names in another order, "and" for "&", an artist's other name:
Kenny Beats for Kenneth Blume, NBA YoungBoy for YoungBoy Never Broke Again). Lists are added up by credit before
Apple Music is asked, and the first 500 albums are asked about first, so a line under a credit of its own can count as
another album, with its votes missing from the page until Apple has been asked (Luxury Tax on Hip Hop Golden Age and Soul In Stereo). Albums copied by hand or taken from the index's own list aren't checked again by the rules
that keep page furniture out (a byline, a date), which would drop real ones: By Storm reads as a byline, Aquakultre's
"1783" as a date. The same goes for the index's rows in a list read from its own page (Still Listening's #6, By Storm).
When the index gives a page line's record under another credit ("Ted Hearne" on The Nation's page, "Ted Hearne / The
Crossing / Donald Nally" in the index; Louder Than War's "Charlie XCX"), it isn't added as a second album
(`same_record`: the same title, and one credit inside the other or a letter or two apart). The line keeps the other
name beside it, and counts under whichever of the two more lists use.

Lists credit a backing band their own way ("Avalon Emerson & The Charm" on one, "Avalon Emerson" on another, and
often just the lead on Apple Music), so albums are added up by the lead's name (`lead_artist`: only a band starting
"the", "his", "her" or "their" comes off, so "Simon & Garfunkel" stays whole), and an Apple look-up that misses with
the full credit tries the lead alone, the title still exact. The same look-up serves the feed.

Apple Music can have a record twice: one edition it only sells and one it streams (Johnny Blue Skies' "Mutiny After
Midnight (OG Sequence)" streams nothing, its "(Extended Edition)" does), or a record it took down and put out again
under a new id. The app can't play the first of each, so both jobs end with `playable_editions`: every matched album
is checked against Apple's tracks (`isStreamable`, eight albums to a look-up, each again after a week), and one that
doesn't stream moves to an edition of the same record, by the same artist, that does. Only the same title counts, never
a single or another recording of it (live, instrumental, remixed, sped up: `recordings`), and a record none of whose
editions streams stays as it was. Every page moves, the kept mid-year ones too. What Apple said is kept under `streams`
in `lists_memory.json` and `memory.json`; a run makes at most 120 such look-ups. When the week's re-asking uses up a
run's look-ups, an album moved before stays moved until a later run has looked for its editions again.

The store's look-up lists songs only for records it sells, so an edition on Apple Music alone comes back with none
(Djrum's "DJ - Kicks: Djrum (DJ Mix)", 33 songs, plays in Apple Music; the 64-song edition the store sells, the mix and
its tracks unmixed together, doesn't). An album that's out, has songs and no store price counts as streaming
(`album_tracks`). A DJ's mix on its own ("(DJ Mix)") stands for a record that holds it, when it has as many songs as
that record has "(Mixed)" ones; an EP never stands for an album. Bump `STREAM_RULES` when what counts as streaming
changes, so what was remembered is asked again.

Apple has most records that swear twice under one name: the record as made ("explicit") and a clean edition with the
swearing taken out ("cleaned"). The lists and the feed mean the first, so search and an artist's albums put the explicit
edition first (`cleaned`), and `playable_editions` moves a match to a clean edition to the explicit one Apple Music
streams (`explicit_edition`: the albums of the artist Apple credits the clean one to, two look-ups and no search; same
title and recording, never a single; of two with one name, the one with as many songs). A record with no explicit
edition that streams keeps the clean one.

Apple credits many records another way than the lists: "&" or "+" for "and" (`same_credit`), a collaborator under
another name ("Kenny Beats" for Kenneth Blume), one of three names. A record by two or more that the search misses is
looked for among the albums of each of the first two named (`credit_names`), the title exact and Apple's credit naming
the list's first artist with someone else, or alone when the list named the others as guests ("with", "feat.") or
Apple's title names one of them as its guest (The Bug's "Ladybug 5 (feat. YL Hooi) - EP"; `duo_credit`): an artist
called Belle isn't Belle and Sebastian. A record Apple dates more than a year from the list's year (a band naming a
new album after an old one, Chanel Beads' "Your Day Will Come") is swapped for the artist's own record of that name from
about then, or left unmatched rather than pointing at the old one (`in_year`, `Finder.this_years`, which asks again after
two days when it finds none), and a single that's
a cut from the album (a radio edit) never stands for it (`an_excerpt`).

`list_fixes.json` keeps the corrections no rule can make, each checked on Apple Music (music.apple.com) and with a
reason: `apple` names the record a list picked by its Apple Music id, for one the search can't find or finds wrongly
(artist and title as the list gave them; `listNames` keeps the list's names on the page when Apple's are glyphs);
`notAlbums` takes a line that isn't an album off the lists named (NPR's mid-year page has its songs after its albums),
and the list is a line shorter for it. Two entries that end up on one Apple record, after the moves above, become one
(`same_record_twice`). The mid-year page is kept as it was when the year-end lists took over, so each run brings it up to
these rules in place (`tidy`: fixes applied, unmatched and doubtful records looked for again, points and order worked
out again from its placements by `settle`).

Last year's lists are kept up to the end of February; this year's are added from November. Pages are read once and
kept in `lists_memory.json`; a run reads at most 150 new pages and makes 200 new Apple look-ups.
`lists.json` has the first 500 albums of each year (`MAX_ALBUMS`) and how many there are in all (`total`). Every album
of a year-end page, down to the ones a single list picked, is in the year's own file, `lists-2026.json`: the same shape
with one year in it, which the app reads only when someone asks to see them all. The albums past 500 are asked about
last, with the look-ups a run has left (`Finder.find_rest`), so after a new batch of lists it can take a day of runs
until they all have their covers; they're never looked for on MusicBrainz, and get a Bandcamp search instead. `.github/workflows/lists.yml`
runs it twice a day. Bump `VERSION` when the reading changes, so saved pages are read again.

```bash
python3 build_lists.py --verbose
```

## Hosting

Put this folder in a **public** GitHub repository. The workflow in `.github/workflows/unearth.yml`
runs every hour and commits `feed.json` and `memory.json`. The app reads it from:

```
https://raw.githubusercontent.com/candidtheartist/deepcuts-unearth/main/feed.json
```

Deep Cuts uses that address by default. It can be changed under Settings › Discover › Feed address.

## Deep Cuts links

The pages behind `deepcuts.space/album/…`, `/song/…` and `/artist/…` are drawn by `share/page.js` through `functions/`:
see [share/README.md](share/README.md).

## The website's icons

Two pictures by Wavid, both credited in every page's footer ("Logo design by Wavid."). Both are made from Wavid's
files by `design/logo/make-icon.py` in the app's repository, which keeps the originals; nothing is redrawn.

- **The app icon** (the D and record on glossy green): `apple-touch-icon.png` (a phone's home screen),
  `icon-192.png` and `icon-512.png` (the home page's big app icon), and `og.jpg` (the picture shown when the site is
  shared, with the icon pasted in at the top left).
- **The general logo** (the same D and record on clear, no green square): `logo-192.png` (beside "Deep Cuts" in every
  page's top bar) and `favicon-32.png` / `favicon.ico` (the browser tab). It reads better small and on the page's own
  colours than the icon does. They are the logo trimmed to the drawing and scaled down. Its maroon
  D is dark, so in the dark looks the top bar gives it a faint light edge (`landing.css`, `style.css`).

When an icon changes, change the `?v=` stamp on its links in all five pages too (`bot.html` included), or browsers keep
showing the old one.
