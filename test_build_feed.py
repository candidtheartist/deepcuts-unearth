import json
"""Checks for the title parsers and helpers. Run with: python3 -m unittest test_build_feed"""
import datetime as dt
import unittest

import build_feed as b


class ParserTests(unittest.TestCase):
    def test_pitchfork_takes_artist_from_the_link(self):
        item = {"title": "Popstar", "link": "https://pitchfork.com/reviews/albums/tinashe-popstar/"}
        self.assertEqual(b.pitchfork(item), ("Tinashe", "Popstar"))

    def test_pitchfork_skips_when_the_link_does_not_end_with_the_album(self):
        self.assertIsNone(b.pitchfork({"title": "Popstar", "link": "https://pitchfork.com/reviews/albums/something-else/"}))

    def test_bandcamp_album_of_the_day(self):
        self.assertEqual(b.bandcamp_daily({"title": "Stef Chura, “Dancing Alone on the Concrete”"}),
                         ("Stef Chura", "Dancing Alone on the Concrete"))

    def test_bandcamp_lists_are_skipped(self):
        self.assertIsNone(b.bandcamp_daily({"title": "The Best Punk on Bandcamp, September 2026"}))

    def test_aquarium_drunkard(self):
        self.assertEqual(b.aquarium_drunkard({"title": "Andy Boay :: Doomed"}), ("Andy Boay", "Doomed"))
        self.assertIsNone(b.aquarium_drunkard({"title": "The Sagegazers :: A Mixtape"}))

    def test_needle_drop(self):
        self.assertEqual(b.needle_drop({"title": "Tinashe - Popstar ALBUM REVIEW"}), ("Tinashe", "Popstar"))
        self.assertEqual(b.needle_drop({"title": "Pain of Truth - Self-Titled ALBUM REVIEW"}), ("Pain of Truth", "Pain of Truth"))
        self.assertIsNone(b.needle_drop({"title": "THIS OR THAT: new albums"}))

    def test_beats_per_minute(self):
        self.assertEqual(b.beats_per_minute({"title": "Album Review: Protomartyr – Hotel Usona"}), ("Protomartyr", "Hotel Usona"))

    def test_stereogum_has_no_artist_until_matched(self):
        self.assertEqual(b.stereogum_aotw({"title": "Album Of The Week: Gilla Band Pugnello"}), ("", "Gilla Band Pugnello"))
        self.assertIsNone(b.stereogum_aotw({"title": "Something else"}))


class SongParserTests(unittest.TestCase):
    def test_pitchfork_track_strips_quotes(self):
        item = {"title": "“Free Byrd”", "link": "https://pitchfork.com/reviews/tracks/lily-konigsberg-free-byrd/"}
        self.assertEqual(b.pitchfork_track(item), ("Lily Konigsberg", "Free Byrd"))

    def test_gorilla_vs_bear(self):
        self.assertEqual(b.gorilla_vs_bear({"title": "Helena Deland – How Do You Like Me Now"}), ("Helena Deland", "How Do You Like Me Now"))
        self.assertIsNone(b.gorilla_vs_bear({"title": "Boyhood – Sparkle Dub / I’ll Dream Instead"}))

    def test_stereogum_song_needs_one_quoted_title(self):
        self.assertEqual(b.stereogum_song({"title": "Marissa Nadler – “Sky Burial”"}), ("Marissa Nadler", "Sky Burial"))
        self.assertIsNone(b.stereogum_song({"title": "Marissa Nadler & Stephen Brodsky – “Sky Burial” & “Drive It In”"}))
        self.assertIsNone(b.stereogum_song({"title": "Shane Parish Surprise Releases New Album"}))

    def test_pitchfork_feeds_are_one_family(self):
        self.assertEqual(b.family("pitchfork-bnt"), b.family("pitchfork-tracks"))
        self.assertNotEqual(b.family("stereogum-songs"), b.family("stereogum"))


class NewSourceTests(unittest.TestCase):
    """One real title per title style, read with the parser of the source it came from."""

    def parse(self, source_id, title):
        source = next(s for s in b.SOURCES + b.SONG_SOURCES if s["id"] == source_id)
        return source["parse"]({"title": title, "link": ""})

    def test_titles(self):
        cases = [
            ("guardian", "Taylor Swift: The Life of a Showgirl: The Encore review – flashes of humanity", ("Taylor Swift", "The Life of a Showgirl: The Encore")),
            ("guardian-classical", "Geneva Lewis: Barber, Zorn, Glass album review – virtuosity and warmth", ("Geneva Lewis", "Barber, Zorn, Glass")),
            ("treble", "Lily Seabird : Lightspheres On Their Way", ("Lily Seabird", "Lightspheres On Their Way")),
            ("quietus", "Susanne Sundfør – Revelations of Divine Love", ("Susanne Sundfør", "Revelations of Divine Love")),
            ("god-is-in-the-tv", "Tinashe – Popstar (Nice Life/Tinashe Music)", ("Tinashe", "Popstar")),
            ("dusted", "Brain Tourniquet — Sinking Deeper into Madness (Iron Lung)", ("Brain Tourniquet", "Sinking Deeper into Madness")),
            ("post-trash", 'Wishy - "Nature\'s Pill" | Album Review', ("Wishy", "Nature's Pill")),
            ("saving-country-music", "Album Review – Mac Cornish’s “Wayfaring Woman”", ("Mac Cornish", "Wayfaring Woman")),
            ("americana-highways", "REVIEW: Pieta Brown “Dreamin’ Of”", ("Pieta Brown", "Dreamin’ Of")),
            ("the-alternative", "Review: Smidley – ‘Murphy Horse’", ("Smidley", "Murphy Horse")),
            ("angry-metal-guy", "Hippotraktor – Annihilist Review", ("Hippotraktor", "Annihilist")),
            ("sleeping-shaman", "Review: Green Lung ‘Necropolitan’", ("Green Lung", "Necropolitan")),
            ("rapreviews", "midwxst :: Secrets", ("midwxst", "Secrets")),
            ("shatter-the-standards", "Album Review: Purdy by The Koreatown Oddity", ("The Koreatown Oddity", "Purdy")),
            ("free-jazz", "Ava Mendoza - Alive Alone, Alive Together (Burning Ambulance Music, 2026)", ("Ava Mendoza", "Alive Alone, Alive Together")),
            ("uk-vibe", "Him & Earl ‘Falling Backwards’ 2LP (Wah Wah 45s) 5/5", ("Him & Earl", "Falling Backwards")),
            ("a-closer-listen", "Blair Coron ~ Woven Ground", ("Blair Coron", "Woven Ground")),
            ("igloo", "SUAHN :: Distort Everything Forever (Self Released)", ("SUAHN", "Distort Everything Forever")),
            ("the-native", "Review: ‘Swaguu’ by Seyi Vibez", ("Seyi Vibez", "Swaguu")),
            ("the-native", "Review: Davido’s ‘5ive’", ("Davido", "5ive")),
            ("the-native", "Review: Ruger’s “BlownBoy Ru”", ("Ruger", "BlownBoy Ru")),
            ("the-native", "Review: Rigo Kamp’s ‘Rigo Kamp’ EP", ("Rigo Kamp", "Rigo Kamp")),
            ("raven-sings-the-blues", "Ryley Walker – “Carrier”", ("Ryley Walker", "Carrier")),
            ("bias-list", "Song Review: WAYF Boys – A4M", ("WAYF Boys", "A4M")),
            ("inverted-audio", "Premiere: Yayoba – Transparent Waves", ("Yayoba", "Transparent Waves")),
            ("musicomh", "Victoria Monét – Frequency Of Love", ("Victoria Monét", "Frequency Of Love")),
            ("jenesaispop", "Aiko el grupo / Señales Brutales", ("Aiko el grupo", "Señales Brutales")),
            ("muzikalia", "From – Furar Hondo (Humo Internacional)", ("From", "Furar Hondo")),
            ("fire-note", "Psychic Flowers: Columbarium Niches [Album Review]", ("Psychic Flowers", "Columbarium Niches")),
            ("at-the-barrier", "Martin Simpson – Some Kind Of Jubilee: Album Review", ("Martin Simpson", "Some Kind Of Jubilee")),
            ("americana-uk", "Jayne Pomplas “This Is How The World Ends”", ("Jayne Pomplas", "This Is How The World Ends")),
            ("grown-up-rap", "The Koreatown Oddity – ‘Purdy’", ("The Koreatown Oddity", "Purdy")),
            ("grown-up-rap-songs", "Cavalier – ‘Bring It Back’ (video)", ("Cavalier", "Bring It Back")),
            ("monkeyboxing", "ELEVEN 76: A Day Of Unrest LP", ("ELEVEN 76", "A Day Of Unrest")),
            ("musicweb", "Brian: Symphonies 11 and 15 (Naxos)", ("Brian", "Symphonies 11 and 15")),
            ("classic-review", "Review: Verdi – Opera Arias – Lise Davidsen, Edward Gardner", ("Lise Davidsen", "Opera Arias")),
            ("beehype", "Japan: んoon – “Zoo” LP", ("んoon", "Zoo")),
            ("beehype-songs", "Argentina: Juana Sallies – “Ancora”", ("Juana Sallies", "Ancora")),
            ("rhythm-passport", "Daily Discovery: Karen y los Remedios – Curandera", ("Karen y los Remedios", "Curandera")),
            ("world-a-reggae", "Love Overflow – Protoje (Music Video)", ("Protoje", "Love Overflow")),
            ("scandipop", "Raylee – Going Out Out", ("Raylee", "Going Out Out")),
            ("hard-wax", "The Hacker & Rein: We Come Alive", ("The Hacker & Rein", "We Come Alive")),
            ("ban-ban-ton-ton", "Black Meteoric Star / Wet / Ransom Note – By John Matthews", ("Black Meteoric Star", "Wet")),
            ("acid-stag", "Logic1000 – Confirmation! (LP)", ("Logic1000", "Confirmation!")),
            ("acid-stag-songs", "Lance Savali – ‘All I See’", ("Lance Savali", "All I See")),
            ("ambientblog", "Looper – Interior-Day", ("Looper", "Interior-Day")),
            ("twisted-soul", "Album: Hania Derej Trio – Don’t Look Behind, Always Forward!", ("Hania Derej Trio", "Don’t Look Behind, Always Forward!")),
            ("twisted-soul-songs", "Carmen Quill – Plaza (TS Premiere)", ("Carmen Quill", "Plaza")),
            ("bolting-bits", "Harrison BDP – This One’s For You [Jupiter’s Depth]", ("Harrison BDP", "This One’s For You")),
            ("trommel", "Premiere: A2 – DJ Bowlcut – Dig This [PBAVINYL002]", ("DJ Bowlcut", "Dig This")),
            ("trance-attack", "Factor B feat. Cat Martin – Crashing Over (Lost Minds Remix)", ("Factor B feat. Cat Martin", "Crashing Over")),
            ("stereofox", "edbl – A Moment (ft. JONES)", ("edbl", "A Moment")),
            ("nme", "Troye Sivan – ‘She’s the Best’ review: late-night revelations set to a ’90s alt-dance groove", ("Troye Sivan", "She’s the Best")),
            ("diy", "Gilla Band — Pugnello", ("Gilla Band", "Pugnello")),
            ("uncut", "Julia Jacklin’s The Gem reviewed: Australian road warrior discovers there’s no place like home", ("Julia Jacklin", "The Gem")),
            ("uncut", "Neil Young & The Chrome Hearts’ Second Song reviewed: an epic meditation on memory", ("Neil Young & The Chrome Hearts", "Second Song")),
            ("no-ripcord", "Atlas Sound – Thanatos", ("Atlas Sound", "Thanatos")),
            ("no-ripcord-picks", "Steven Wilson - Requiem for a Village", ("Steven Wilson", "Requiem for a Village")),
            ("toilet-ov-hell", "Review: Wayfarer –  Riders of the Setting Sun", ("Wayfarer", "Riders of the Setting Sun")),
            ("freq", "ARC Soundtracks – Archive: Volume Two", ("ARC Soundtracks", "Archive: Volume Two")),
            ("bbc-6music", "BICEP - Gas (feat. Lauren Duffus & SOARR)", ("BICEP", "Gas")),
            ("the-current", "Moses Boyd - More To Life (feat. Shantéh)", ("Moses Boyd", "More To Life")),
            ("kutx", "Spirit Ghost: “Dungeon Crawler”", ("Spirit Ghost", "Dungeon Crawler")),
            ("spectrum-culture", "Jeremiah Chiu: Edge Conditions", ("Jeremiah Chiu", "Edge Conditions")),
            ("spill", "SPILL ALBUM REVIEW: TEENAGE FANCLUB – DON’T DARE TO DREAM", ("Teenage Fanclub", "Don’t Dare To Dream")),
            ("mxdwn", "Album Review: Meshell Ndegeocello – Synonym", ("Meshell Ndegeocello", "Synonym")),
            ("boomkat", "Olavi Louhivuori, Eivind Lønning & Kim Myhr - Nubes", ("Olavi Louhivuori, Eivind Lønning & Kim Myhr", "Nubes")),
            ("word-is-bond", "Jimmy B Fearless – ‘The Love is Real 2: Fortuna’ [Album Review]", ("Jimmy B Fearless", "The Love is Real 2: Fortuna")),
            ("inverted-audio-reviews", "Miles: Vault", ("Miles", "Vault")),
        ]
        for source, title, expected in cases:
            self.assertEqual(self.parse(source, title), expected, source)

    def test_news_interviews_and_low_marks_are_skipped(self):
        for source, title in [
            ("guardian", "Various artists: Asili ya Mama review – Tanzanian field recordings"),
            ("treble", "Carly Rae Jepsen announces 2027 tour dates"),
            ("quietus", "Reissue of the Week: Elastica’s Debut Album is “Untouchable Louche Perfection”"),
            ("sun-13", "Melanie Radford Interview: “I hope people can find comfort in it”"),
            ("americana-highways", "Show Review: Ringo Starr and His All Starr Band at MGM Music Hall"),
            ("angry-metal-guy", "Record(s) o’ the Month – June 2026"),
            ("first-floor", "First Floor #330 – Flying out the Door"),
            ("uk-vibe", "Rollo Doherty ‘The Jelly Man’ LP/Picture Disc/CD (Lewis Recordings) 3/5"),
            ("i-care-if-you-listen", "Review: Ultima Festival 2026"),
            ("the-native", "RAMPA LAGOS SERVES UP AN AFROHOUSE SPECTACLE"),
            ("trance-attack", "Group Therapy 696 (02.10.2026) with Above & Beyond and Mark Sherry"),
            ("ambientblog", "Liminal State: September 2026 overview"),
            ("musicomh", "LPO/Gardner review – a profoundly moving War Requiem opens the new season at the RFH"),
            ("muzikalia", "Placebo (Movistar Arena) Madrid 01/10/26"),
            ("americana-uk", "Live Review: Joe Martin + Maggie May Treanor, The Town Hall, Kirton in Lindsey – 26th September 2026"),
            ("grown-up-rap", "Cavalier – ‘Bring It Back’ (video)"),
            ("beehype", "Argentina: Juana Sallies – “Ancora”"),
            ("ban-ban-ton-ton", "Looking for The Balearic Beat / September 2026"),
            ("uncut", "Elvis Costello’s My Aim Is True reissued: the making of a new-wave masterpiece"),
            ("uncut", "Oasis: Don’t Look Back In Anger reviewed – the Gallaghers’ reunion as rock’n’roll psychodrama"),
            ("spectrum-culture", "Concert Review: Linda May Han Oh"),
            ("mxdwn", "Live Review: The Linda Lindas at Brooklyn Steel"),
            ("no-ripcord", "New Album Release Round-Up: October 2026"),
            ("kutx", "Paige Plaisance: “Swampwater” [Live In Studio 1A]"),
            ("kutx", "Flight By Nothing: “Stay the Night” [KUTX Live At ACL Fest 2026]"),
            ("word-is-bond", "Top submissions  EP2 Oct 2026"),
        ]:
            self.assertIsNone(self.parse(source, title), title)

    def test_electronic_sound_only_takes_its_reviews(self):
        review = {"title": "Marina Herlop ‘Dja Dja’ (Bandcamp)", "link": "https://www.electronicsound.co.uk/reviews/marina-herlop-dja-dja/"}
        column = {"title": "Ron Hardy ‘Sensation’", "link": "https://www.electronicsound.co.uk/columns/needs-must/ron-hardy/"}
        self.assertEqual(b.electronic_sound(review), ("Marina Herlop", "Dja Dja"))
        self.assertIsNone(b.electronic_sound(column))

    def test_the_plain_record_wins_over_an_extra_edition(self):
        # Apple's B-Sides Edition of Music, Fashion, Film doesn't stream; the list means the plain album.
        self.assertTrue(b.extra_edition("Music, Fashion, Film (B-Sides Edition)", "Music, Fashion, Film"))
        self.assertTrue(b.extra_edition("caroline 2 (deluxe)", "caroline 2"))
        self.assertFalse(b.extra_edition("Music, Fashion, Film", "Music, Fashion, Film"))
        self.assertFalse(b.extra_edition("People Watching (Deluxe Edition)", "People Watching (Deluxe Edition)"))
        self.assertFalse(b.extra_edition("(Don't Fear) The Reaper", "(Don't Fear) The Reaper"))
        self.assertFalse(b.extra_edition("U - EP", "U"))
        # Loosely worded editions are the same edition, and a named edition beats the plain record.
        self.assertFalse(b.extra_edition("caroline 2 (Deluxe Edition)", "caroline 2 (deluxe)"))
        self.assertLess(b.edition_rank("caroline 2 (Deluxe Edition)", "caroline 2 (Deluxe)"),
                        b.edition_rank("caroline 2", "caroline 2 (Deluxe)"))
        self.assertLess(b.edition_rank("caroline 2", "caroline 2 (Deluxe)"),
                        b.edition_rank("caroline 2 (Live)", "caroline 2 (Deluxe)"))
        # A hit saved before this rule is asked again; one saved since (`checked`) is kept, edition or not.
        old = {"musicfashionfilm|charlixcx": {"id": "1", "artist": "Charli xcx", "album": "Music, Fashion, Film (B-Sides Edition)", "genre": "Pop"}}
        kept = {"musicfashionfilm|charlixcx": {**old["musicfashionfilm|charlixcx"], "checked": True}}
        real, b.fetch = b.fetch, lambda url: (_ for _ in ()).throw(OSError("offline"))
        try:
            # Apple can't be reached: the saved edition stands rather than losing the match for this run.
            self.assertEqual(b.apple_lookup("Charli xcx", "Music, Fashion, Film", old)["id"], "1")
            self.assertEqual(b.apple_lookup("Charli xcx", "Music, Fashion, Film", kept)["id"], "1")
        finally:
            b.fetch = real

    def test_a_named_edition_and_a_record_only_out_as_an_edition_still_match(self):
        def answers(results, artist_albums):
            def fetch(url):
                if "entity=musicArtist" in url:
                    return json.dumps({"results": [{"artistName": "Charli xcx", "artistId": 9}]})
                if "lookup?id=" in url:
                    return json.dumps({"results": artist_albums})
                return json.dumps({"results": results})
            return fetch
        album = lambda i, name: {"wrapperType": "collection", "collectionId": i, "collectionName": name,
                                 "artistName": "Charli xcx", "primaryGenreName": "Pop", "releaseDate": "2026-01-01"}
        plain, sides, deluxe = album(1, "Music, Fashion, Film"), album(2, "Music, Fashion, Film (B-Sides Edition)"), album(3, "Music, Fashion, Film (Deluxe)")
        real_fetch, real_sleep = b.fetch, b.time.sleep
        b.time.sleep = lambda s: None
        try:
            # The list names the deluxe: the deluxe, though Apple lists the plain record first.
            b.fetch = answers([plain, sides, deluxe], [])
            self.assertEqual(b.apple_lookup("Charli xcx", "Music, Fashion, Film (Deluxe)", {})["id"], "3")
            # Search shows only the B-Sides: the artist's albums find the plain record.
            b.fetch = answers([sides], [sides, plain])
            self.assertEqual(b.apple_lookup("Charli xcx", "Music, Fashion, Film", {})["id"], "1")
            # Out only as an edition: the edition is still taken.
            b.fetch = answers([sides], [sides])
            self.assertEqual(b.apple_lookup("Charli xcx", "Music, Fashion, Film", {})["id"], "2")
            # A different album with a similar name isn't swapped in.
            b.fetch = answers([album(4, "Music, Fashion"), sides], [album(4, "Music, Fashion"), sides])
            self.assertEqual(b.apple_lookup("Charli xcx", "Music, Fashion, Film", {})["id"], "2")
            # Only the title track is out plain, as a single: the album edition is kept.
            b.fetch = answers([sides], [album(5, "Music, Fashion, Film - Single")])
            self.assertEqual(b.apple_lookup("Charli xcx", "Music, Fashion, Film", {})["id"], "2")
            # Search answers but the artist's page can't be reached: the edition search found is kept (and saved),
            # but not marked checked, so the next run asks again and then finds the plain record.
            found = answers([sides], [])
            b.fetch = lambda url: (_ for _ in ()).throw(OSError("offline")) if "musicArtist" in url else found(url)
            cache = {}
            self.assertEqual(b.apple_lookup("Charli xcx", "Music, Fashion, Film", cache)["id"], "2")
            self.assertEqual(cache["musicfashionfilm|charlixcx"]["id"], "2")
            self.assertNotIn("checked", cache["musicfashionfilm|charlixcx"])
            b.fetch = answers([sides], [sides, plain])
            self.assertEqual(b.apple_lookup("Charli xcx", "Music, Fashion, Film", cache)["id"], "1")
            self.assertTrue(cache["musicfashionfilm|charlixcx"]["checked"])
        finally:
            b.fetch, b.time.sleep = real_fetch, real_sleep

    def test_sources_that_share_a_feed_ask_once_and_take_their_own_threads(self):
        now = dt.datetime(2026, 10, 13, tzinfo=dt.timezone.utc)
        shared = "https://example.com/both.rss"
        posts = [{"title": f"{cat} Artist {i} - Album {i}", "link": f"https://x/{cat}/{i}", "date": now,
                  "image": None, "description": "", "categories": [cat]}
                 for i in range(20) for cat in ("rap", "indie")]
        sources = [{"id": f"s-{cat}", "name": cat, "kind": "blog", "weight": 1.0, "site": "https://example.com",
                    "feed": shared, "category": cat, "top": 15, "parse": b.titled(b.DASH)} for cat in ("rap", "indie")]
        asked = []
        real, b.read_feed = b.read_feed, lambda address: asked.append(address) or posts
        try:
            mentions, status = b.blog_mentions(now, sources)
        finally:
            b.read_feed = real
        self.assertEqual(asked, [shared])
        self.assertEqual(status, {"s-rap": "15 found", "s-indie": "15 found"})  # `top`: the first 15
        self.assertTrue(all(m["artist"].startswith(m["source"][2:]) for m in mentions))

    def read(self, source_id, title, link, *tags):
        source = next(s for s in b.SOURCES if s["id"] == source_id)
        return source["parse"]({"title": title, "link": link, "categories": list(tags)})

    def test_a_sentence_headline_is_read_from_the_posts_tags_and_link(self):
        # The tag names the artist, and the link reads artist-album-review.
        self.assertEqual(self.read("rolling-stone", "Leon Bridges Shakes Up His Sound Once Again",
                                   "https://www.rollingstone.com/music/music-album-reviews/leon-bridges-happiness-anytime-album-review-1235629868/",
                                   "Album Reviews", "Music", "Jungle", "Leon Bridges"), ("Leon Bridges", "Happiness Anytime"))
        self.assertEqual(self.read("rolling-stone", "Fontaines D.C. Make Dystopian Rock That Hits Just Right for Dark Times",
                                   "https://www.rollingstone.com/music/music-album-reviews/fontaines-d-c-dopamine-chamber-album-review-1235637810/",
                                   "Album Reviews", "Music", "Fontaines D.C."), ("Fontaines D.C.", "Dopamine Chamber"))
        # What the headline quotes is the album as it's written, apostrophe and all.
        self.assertEqual(self.read("variety", "Troye Sivan Is at His Best on ‘She’s the Best,’ a Weird, Wild Exploration",
                                   "https://variety.com/2026/music/album-reviews/troye-sivan-shes-the-best-album-review-1236905931/",
                                   "Album Reviews", "News", "Reviews", "Troye Sivan"), ("Troye Sivan", "She’s the Best"))
        self.assertEqual(self.read("rolling-stone", "On ‘Cocoon’, Yeat Returns to Familiar Territory With Mostly Dull Results",
                                   "https://www.rollingstone.com/music/music-album-reviews/yeat-cocoon-new-music-drake-feature-1235630031/",
                                   "Album Reviews", "Music", "Hip-Hop", "Rap", "Yeat"), ("Yeat", "Cocoon"))
        # A tag in small letters is spelled as the headline has it.
        self.assertEqual(self.read("popmatters", "Ibibio Sound Machine Nuance the Dancefloor Superbly",
                                   "https://www.popmatters.com/ibibio-sound-machine-chopping-mountain",
                                   "Music", "Music Reviews", "Reviews", "afro-funk", "ibibio sound machine"), ("Ibibio Sound Machine", "Chopping Mountain"))

    def test_with_no_tags_the_quoted_album_says_where_the_links_artist_ends(self):
        self.assertEqual(self.read("albumism", "Cleo Sol’s ‘Gentlewoman’ Embraces Stasis Amidst Moments of Musical Revelation | Album Review",
                                   "https://albumism.com/reviews/cleo-sol-gentlewoman", "REVIEW"), ("Cleo Sol", "Gentlewoman"))
        self.assertEqual(self.read("albumism", "With Confidence and Charisma, Ego Ella May Transforms Her ‘Good Intentions’ into Great Songs | Album Review",
                                   "https://albumism.com/reviews/ego-ella-may-good-intentions", "REVIEW"), ("Ego Ella May", "Good Intentions"))
        # A long run of link words the headline doesn't spell out isn't a name.
        self.assertIsNone(self.read("albumism", "Rakim, Kurupt & Masta Killa Join Forces for Collaborative ‘The Godbody LP’ | Album Review",
                                    "https://albumism.com/reviews/rakim-kurupt-masta-killa-dpg-wu-tang-wu-tang-dpg-the-godbody-lp", "REVIEW"))

    def test_when_the_link_is_the_headline_again_the_artist_is_the_tag_it_mentions(self):
        self.assertEqual(self.read("underground-hip-hop-blog", "Souls of Mischief’s New EP “Clean Getaway” Isn’t as Great as “All Said & Done” (EP Review)",
                                   "https://undergroundhiphopblog.com/albums/souls-of-mischiefs-new-ep-clean-getaway-isnt-as-great/",
                                   "Albums", "Reviews", "A-Plus", "Hieroglyphics", "Souls of Mischief"), ("Souls of Mischief", "Clean Getaway"))
        self.assertIsNone(self.read("underground-hip-hop-blog", "GZA Delivers a Night of Liquid Swords in Orange County",
                                    "https://undergroundhiphopblog.com/news/gza-delivers-a-night-of-liquid-swords/", "GZA"))

    def test_tagged_leaves_out_what_it_cannot_place(self):
        self.assertIsNone(self.read("popmatters", "Ohana Festival 2026: Grooving in the Sun with Pearl Jam",
                                    "https://www.popmatters.com/ohana-festival-2026", "Events", "Music Reviews", "abe laboriel jr."))
        self.assertIsNone(self.read("variety", "Joy Division’s Massive ‘Eternal’ Boxed Set Documents the Band’s Brilliance",
                                    "https://variety.com/2026/music/album-reviews/joy-division-eternal-live-boxed-set-album-review-1236/",
                                    "Album Reviews", "Joy Division"))
        self.assertIsNone(self.read("rolling-stone", "Leon Bridges Shakes Up His Sound Once Again",
                                    "https://www.rollingstone.com/music/music-album-reviews/leon-bridges-album-review-1235629868/", "Leon Bridges"))

    def test_stereogums_tag_says_where_the_artist_ends(self):
        item = {"title": "Album Of The Week: Sophia Stel the greatest album of all time", "link": "", "categories": ["Album Of The Week", "Reviews", "Sophia Stel"]}
        self.assertEqual(b.stereogum_aotw(item), ("Sophia Stel", "the greatest album of all time"))
        self.assertEqual(b.stereogum_aotw({**item, "categories": []}), ("", "Sophia Stel the greatest album of all time"))

    NPR_NOTES = """Host Stephen Thompson breaks down the best albums, and critics offer their picks in the lightning round.<br><br>
The Starting 5<br><br>(00:39) Album No. 1<br>- Cameron Winter, 'Live at Carnegie Hall'<br><br>(07:30) Album No. 2<br>- Troye Sivan, 'She's the Best'<br><br>
(34:27 The Lightning Round<br><br>- Dawn Richard, 'creole culture'<br>- Allison de Groot &amp; Rich Ruth, 'Allison de Groot &amp; Rich Ruth'<br><br>
Sample the albums via our <a href="https://x">New Music Friday playlist</a>.<br>Credits:<br>- Host: Stephen Thompson"""

    def npr(self, title="New Music Friday: The best albums out Oct. 9"):
        import xml.sax.saxutils as x
        rss = f"<rss><channel><item><title>{title}</title><link>https://npr.org/e/1</link><pubDate>Fri, 09 Oct 2026 10:00:00 +0000</pubDate>" \
              f"<description>{x.escape(self.NPR_NOTES)}</description></item></channel></rss>"
        items = list(b.feed_items(rss.encode()))
        real, b.read_feed = b.read_feed, lambda address: items
        try:
            sources = [s for s in b.SOURCES if s.get("family") == "npr"]
            return b.blog_mentions(dt.datetime(2026, 10, 13, tzinfo=dt.timezone.utc), sources)[0]
        finally:
            b.read_feed = real

    def test_a_post_that_lists_records_gives_one_mention_each(self):
        found = [(m["source"], m["artist"], m["album"], m["weight"]) for m in self.npr()]
        self.assertEqual(found, [
            ("npr-new-music-friday", "Cameron Winter", "Live at Carnegie Hall", 3.0),
            ("npr-new-music-friday", "Troye Sivan", "She's the Best", 3.0),
            ("npr-critics-picks", "Dawn Richard", "creole culture", 2.0),
            ("npr-critics-picks", "Allison de Groot & Rich Ruth", "Allison de Groot & Rich Ruth", 2.0),
        ])
        self.assertEqual(self.npr("Alt.Latino: Tim, The Beatles and all of Brazil"), [])  # the feed's other shows list songs the same way

    def test_every_record_of_a_list_is_remembered(self):
        now = dt.datetime(2026, 10, 13, tzinfo=dt.timezone.utc)
        old = [{**m, "date": "2026-10-09T10:00:00Z"} for m in self.npr()]
        merged = b.remember([], old, b.SOURCES, now)
        self.assertEqual(len(merged), 4)   # four records from one post: its address alone doesn't tell them apart

    LOBF_PAGE = """<html><script type="application/ld+json">{"@context": "http://schema.org", "@type": "MusicAlbum",
        "name": "do you love the color of the sky?", "review": {"@type": "Review", "reviewBody": "Basking in the afterglow",
        "reviewRating": {"@type": "Rating", "ratingValue": "%s", "bestRating": "10", "worstRating": "0"}}}</script>
        <a href="https://www.thelineofbestfit.com/news">News</a>
        <div class="uppercase"> <a href="https://www.thelineofbestfit.com/artists/dummy">Dummy</a> </div></html>"""

    def lobf(self, score, pages, robots="User-agent: *\nDisallow: /cache/", budget=None):
        now = dt.datetime(2026, 10, 13, tzinfo=dt.timezone.utc)
        item = {"title": "Dummy offer up a pastel-hued escape fantasy", "link": "https://www.thelineofbestfit.com/albums/dummy-offer-up",
                "date": now, "image": None, "description": "", "text": "", "categories": ["Albums"]}
        asked = []

        def fetch(url, timeout=30, accept=None):
            asked.append(url)
            return (robots if url.endswith("/robots.txt") else self.LOBF_PAGE % score).encode()
        source = [s for s in b.SOURCES if s["id"] == "line-of-best-fit"]
        real = b.read_listing, b.fetch, b.time.sleep, b.MAX_PAGES
        b.read_listing, b.fetch, b.time.sleep = (lambda address, listing: [item]), fetch, (lambda seconds: None)
        b.MAX_PAGES = real[3] if budget is None else budget
        b.ROBOTS.clear()
        try:
            return b.blog_mentions(now, source, pages)[0], [url for url in asked if not url.endswith("/robots.txt")]
        finally:
            b.read_listing, b.fetch, b.time.sleep, b.MAX_PAGES = real

    def test_a_review_page_says_which_album_and_its_score(self):
        pages = {}
        mentions, read = self.lobf(7, pages)
        self.assertEqual([(m["artist"], m["album"], m["weight"]) for m in mentions], [("Dummy", "do you love the color of the sky?", 1.5)])
        self.assertEqual(len(read), 1)
        self.assertNotIn("Basking", str(pages))                      # none of the review's words are kept
        mentions, read = self.lobf(7, pages)
        self.assertEqual((len(mentions), read), (1, []))             # the page is read once

    def test_a_score_changes_what_a_review_weighs(self):
        self.assertEqual(self.lobf(9, {})[0][0]["weight"], 3.0)      # 9/10: twice the weight
        self.assertEqual(self.lobf(8, {})[0][0]["weight"], 2.25)
        self.assertEqual(self.lobf(5, {})[0], [])                    # 5/10 isn't a recommendation
        now = dt.datetime(2026, 10, 13, tzinfo=dt.timezone.utc)
        great = [{**m, "date": "2026-10-13T00:00:00Z", "weight": None} for m in self.lobf(9, {})[0]]
        self.assertEqual(b.remember([], great, b.SOURCES, now)[0]["weight"], 3.0)   # and still does once it's only remembered

    def test_a_listed_review_takes_its_date_from_its_page(self):
        page = self.LOBF_PAGE.replace('"@type": "MusicAlbum",', '"@type": "MusicAlbum", "datePublished": "%s",')
        now = dt.datetime(2026, 10, 13, tzinfo=dt.timezone.utc)
        listing = b.linked(r"^https://www\.thelineofbestfit\.com/albums/[a-z0-9-]+$")
        self.assertEqual([i["link"] for i in listing('<a href="/albums/dummy-offer-up">x</a><a href="/albums">all</a>'
                                                      '<a href="/albums/dummy-offer-up">again</a>', "https://www.thelineofbestfit.com/albums")],
                         ["https://www.thelineofbestfit.com/albums/dummy-offer-up"])
        source = [s for s in b.SOURCES if s["id"] == "line-of-best-fit"]
        real = b.fetch, b.time.sleep
        b.time.sleep = lambda seconds: None
        try:
            for published, expected in [("2026-10-01T08:00:00+00:00", 1), ("2026-06-01T08:00:00+00:00", 0)]:
                b.ROBOTS.clear()
                b.fetch = lambda url, timeout=30, accept=None, headers=(), published=published: (
                    "User-agent: *" if url.endswith("/robots.txt") else
                    '<a href="/albums/dummy-offer-up">x</a>' if url.endswith("/albums") else page % (published, 7)).encode()
                mentions = b.blog_mentions(now, source, {})[0]
                self.assertEqual(len(mentions), expected, published)   # an old review is left out, as in a feed
            self.assertEqual(mentions, [])
        finally:
            b.fetch, b.time.sleep = real

    def test_a_review_read_before_dates_were_kept_uses_when_it_was_read(self):
        now = dt.datetime(2026, 12, 3, tzinfo=dt.timezone.utc)
        url = "https://www.thelineofbestfit.com/albums/dummy-offer-up"
        source = [s for s in b.SOURCES if s["id"] == "line-of-best-fit"]
        real = b.fetch
        b.fetch = lambda url, timeout=30, accept=None, headers=(): (
            "User-agent: *" if url.endswith("/robots.txt") else '<a href="/albums/dummy-offer-up">x</a>').encode()
        try:
            for at, expected in [("2026-11-20T10:00:00Z", 1), ("2026-08-01T10:00:00Z", 0)]:
                b.ROBOTS.clear()
                pages = {url: {"album": "Album", "artist": "Dummy", "score": 0.7, "at": at}}
                self.assertEqual(len(b.blog_mentions(now, source, pages)[0]), expected, at)
        finally:
            b.fetch = real

    def test_pages_are_left_alone_where_robots_txt_says_so_or_the_run_has_read_enough(self):
        self.assertEqual(self.lobf(7, {}, robots="User-agent: *\nDisallow: /albums/"), ([], []))
        self.assertEqual(self.lobf(7, {}, budget=0), ([], []))

    def test_every_source_has_what_the_job_needs(self):
        genres = {g for g, _, _ in b.GENRES}
        ids = [s["id"] for s in b.SOURCES + b.SONG_SOURCES]
        self.assertEqual(len(ids), len(set(ids)))
        for source in b.SOURCES + b.SONG_SOURCES:
            self.assertTrue(source["feed"].startswith("https://"), source["id"])
            self.assertTrue(set(source.get("genres", [])) <= genres, source["id"])


class GenreTests(unittest.TestCase):
    def test_apple_genre_names_are_sorted(self):
        """The same names and answers as UnearthTasteTests in the app: the two tables must agree."""
        expected = {
            "Alternative": "indie", "Hip-Hop/Rap": "hiphop", "Alternative Rap": "hiphop", "Trap": "hiphop",
            "R&B/Soul": "rnb", "Soul Jazz": "jazz", "Indie Folk": "folk", "Singer/Songwriter": "folk",
            "Post-Punk": "indie", "Pop Punk": "punk", "Death Metal/Black Metal": "metal", "Hard Rock": "rock",
            "K-Pop": "pop", "Pop Latino": "latin", "Afrobeats": "global", "Worldwide": "global",
            "Dance": "electronic", "Dubstep": "electronic", "Ambient": "ambient", "Americana": "country",
            "Classical Crossover": "classical", "Music": None, "Soundtrack": None,
        }
        for name, genre in expected.items():
            self.assertEqual(b.genre_of(name), genre, name)

    def test_apples_genre_wins_and_outlets_only_stand_in(self):
        mentions = [{"source": "angry-metal-guy"}, {"source": "pitchfork"}]
        self.assertEqual(b.entry_genres({"genre": "Rock"}, mentions), ["rock"])
        self.assertEqual(b.entry_genres(None, mentions), ["metal"])
        self.assertEqual(b.entry_genres({"genre": "Soundtrack"}, mentions), ["metal"])
        self.assertEqual(b.entry_genres({"genre": "Soundtrack"}, []), [])


class ListTests(unittest.TestCase):
    NOW = dt.datetime(2026, 10, 4, tzinfo=dt.timezone.utc)

    def test_each_genre_can_add_a_few_past_the_limit(self):
        general = [{"score": 10 - i, "mentions": [{"source": "pitchfork"}]} for i in range(5)]
        metal = [{"score": 1 - i / 10, "mentions": [{"source": "angry-metal-guy"}]} for i in range(5)]
        chosen = b.shortlist(general + metal, limit=3, extra_per_genre=2)
        self.assertEqual([e["score"] for e in chosen], [10, 9, 8, 1.0, 0.9])

    def test_listener_only_entries_are_capped(self):
        entries = [{"score": i, "mentions": []} for i in range(b.MAX_LISTENER_ONLY + 10)]
        self.assertEqual(len(b.shortlist(entries, limit=500, extra_per_genre=0)), b.MAX_LISTENER_ONLY)

    def test_mentions_are_remembered_while_they_are_in_the_window(self):
        sources = [{"id": "clash", "weight": 1.0}]
        fresh = [{"source": "clash", "artist": "A", "album": "B", "url": "https://x/1", "date": self.NOW, "image": None, "weight": 1.0}]
        remembered = [
            {"source": "clash", "artist": "A", "album": "B", "url": "https://x/1", "date": "2026-10-04T00:00:00Z"},   # already there
            {"source": "clash", "artist": "C", "album": "D", "url": "https://x/2", "date": "2026-09-20T00:00:00Z"},   # kept
            {"source": "clash", "artist": "E", "album": "F", "url": "https://x/3", "date": "2026-08-01T00:00:00Z"},   # too old
            {"source": "gone", "artist": "G", "album": "H", "url": "https://x/4", "date": "2026-10-01T00:00:00Z"},    # source removed
        ]
        merged = b.remember(fresh, remembered, sources, self.NOW)
        self.assertEqual([m["artist"] for m in merged], ["A", "C"])
        self.assertEqual(merged[1]["weight"], 1.0)

    def test_feeds_from_one_outlet_are_one_family(self):
        self.assertEqual(b.family("guardian-jazz"), b.family("guardian"))
        self.assertEqual(b.family("treble-aotw"), b.family("treble"))
        self.assertEqual(b.family("clash"), "clash")


class RadioTests(unittest.TestCase):
    NOW = dt.datetime(2026, 10, 4, tzinfo=dt.timezone.utc)

    def play(self, artist, song, album="", year="2026", broadcast="a"):
        return {"artist": artist, "song": song, "album": album, "year": year, "broadcast": broadcast, "at": self.NOW}

    def test_a_song_needs_a_few_spins_on_more_than_one_show(self):
        plays = {"kexp": [self.play("A", "Hit", broadcast=b) for b in "xyz"]          # three shows: counts
                 + [self.play("B", "Pet", broadcast="x") for _ in range(5)]          # one DJ's favourite: doesn't
                 + [self.play("C", "Once")]}
        trends = b.radio_trends(plays, "song", self.NOW)
        self.assertEqual([(t["artist"], t["stations"]["kexp"]["plays"]) for t in trends], [("A", 3)])

    def test_two_stations_are_enough_on_their_own(self):
        plays = {"kexp": [self.play("A", "Hit")], "kcrw": [self.play("a", "HIT (Radio Edit)", year=None)]}
        trends = b.radio_trends(plays, "song", self.NOW)
        self.assertEqual(sorted(trends[0]["stations"]), ["kcrw", "kexp"])
        self.assertEqual(trends[0]["year"], "2026")

    def test_old_music_is_left_out(self):
        plays = {"kexp": [self.play("Sepultura", "Dead Embryonic Cells", year="1991", broadcast=b) for b in "xyz"]}
        self.assertEqual(b.radio_trends(plays, "song", self.NOW), [])

    def test_an_album_needs_more_than_one_of_its_tracks_played(self):
        plays = {"kexp": [self.play("A", "One", "LP", broadcast=b) for b in "xy"] + [self.play("A", "Two", "LP", broadcast="z")]
                 + [self.play("B", "Single", "Single", broadcast=b) for b in "xyz"]          # a single, not an album
                 + [self.play("C", "Only", "Other LP", broadcast=b) for b in "xyz"]}        # one track on repeat
        self.assertEqual([t["album"] for t in b.radio_trends(plays, "album", self.NOW)], ["LP"])

    def test_more_spins_weigh_more_up_to_the_stations_weight(self):
        def trend(n):
            return {"artist": "A", "album": "B", "year": "2026", "stations": {"kexp": {"plays": n, "last": "2026-10-03T00:00:00Z"}}}
        few, many, lots = (b.radio_mentions([trend(n)])[0] for n in (3, 10, 40))
        self.assertLess(few["weight"], many["weight"])
        self.assertEqual(many["weight"], lots["weight"])
        self.assertEqual(few["plays"], 3)

    def test_square_bracket_notes_are_dropped(self):
        self.assertEqual(b.bare("Green Honda [triple j live recording, Laneway Festival]"), "Green Honda")
        self.assertEqual(b.bare("Song (Remix)"), "Song (Remix)")

    def test_two_nts_shows_are_enough(self):
        plays = {"nts": [self.play("A", "Rare", year=None, broadcast=b) for b in "xy"],
                 "kexp": [self.play("B", "Twice", broadcast=b) for b in "xy"]}
        self.assertEqual([t["artist"] for t in b.radio_trends(plays, "song", self.NOW)], ["A"])
        mention = b.radio_mentions(b.radio_trends(plays, "song", self.NOW))[0]
        self.assertGreater(mention["weight"], 2.0 * 0.5)

    def test_apple_gives_nts_plays_their_album_and_year(self):
        asked = []

        def lookup(artist, title, cache, kind, loose=False):
            asked.append(title)
            return {"One": {"collection": "LP", "year": "2026"}, "Two": {"collection": "Two - Single", "year": "2026"},
                    "Old": {"collection": "Classic - EP", "year": "1999"}}.get(title)

        real, b.apple_lookup = b.apple_lookup, lookup
        try:
            plays = {"kexp": [self.play("A", "Three", "LP")],
                     "nts": [self.play("A", "One", year=None), self.play("A", "Two", year=None),          # A is on KEXP too
                             self.play("B", "Old", year=None, broadcast="x"), self.play("B", "Old", year=None, broadcast="y"),
                             self.play("C", "Stranger", year=None),                                        # one show, nobody else: asked last
                             self.play("D", "Known", year=None, broadcast="x"), self.play("D", "Gone", year=None, broadcast="y")]}
            resolved = b.fill_in_from_apple(plays, {b.key("D", "Known"): {"album": "Saved", "year": "2025"}}, {})
        finally:
            b.apple_lookup = real
        self.assertEqual(sorted(asked), ["Gone", "Old", "One", "Stranger", "Two"])
        self.assertEqual(asked[-1], "Stranger")
        self.assertEqual([(p["album"], p["year"]) for p in plays["nts"]],
                         [("LP", "2026"), ("", "2026"), ("Classic", "1999"), ("Classic", "1999"), ("", None), ("Saved", "2025"), ("", None)])
        self.assertIsNone(resolved[b.key("D", "Gone")])
        # With the album known, NTS backs the album KEXP is playing, and the 1999 record is left out.
        self.assertEqual([(t["album"], sorted(t["stations"])) for t in b.radio_trends(plays, "album", self.NOW)], [("LP", ["kexp", "nts"])])
        self.assertNotIn("B", [t["artist"] for t in b.radio_trends(plays, "song", self.NOW)])

    def test_one_nts_play_of_something_new_counts_a_little(self):
        plays = {"nts": [self.play("A", "New"), self.play("B", "Who Knows", year=None), self.play("C", "Old", year="1999")],
                 "kexp": [self.play("D", "Once")]}                                    # one play elsewhere still isn't enough
        trends = b.radio_trends(plays, "song", self.NOW)
        self.assertEqual([t["artist"] for t in trends], ["A"])
        one = b.radio_mentions(trends)[0]["weight"]
        two = b.radio_mentions(b.radio_trends({"nts": [self.play("A", "New", broadcast=x) for x in "xy"]}, "song", self.NOW))[0]["weight"]
        self.assertEqual(one, 0.6)
        self.assertGreater(two, one)

    def test_one_nts_play_joins_what_a_blog_is_behind(self):
        plays = {"nts": [self.play("A", "Track", "Reviewed", year=None), self.play("B", "Track", "Ignored")],
                 "kexp": [self.play("C", "Track", "Reviewed Too")]}
        backed = {b.key("A", "Reviewed"), b.key("C", "Reviewed Too")}
        self.assertEqual([t["album"] for t in b.radio_trends(plays, "album", self.NOW, backed)], ["Reviewed"])
        self.assertEqual(b.radio_trends(plays, "album", self.NOW), [])

    def test_artists_blogs_write_about_are_looked_up_first(self):
        asked = []

        def lookup(artist, title, cache, kind, loose=False):
            asked.append(artist)

        real, real_budget, b.apple_lookup, b.RADIO_LOOKUPS = b.apple_lookup, b.RADIO_LOOKUPS, lookup, 3
        try:
            plays = {"kexp": [self.play("Elsewhere", "Other", "LP")],
                     "nts": [self.play("Nobody", "One", year=None), self.play("Twice", "Two", year=None, broadcast="x"),
                             self.play("Twice", "Three", year=None, broadcast="y"), self.play("Elsewhere", "Four", year=None),
                             self.play("Reviewed", "Five", year=None), self.play("Saved", "Six", year=None)]}
            cache = {"song:" + b.key("Saved", "Six"): {}}                              # already answered: costs nothing
            b.fill_in_from_apple(plays, {}, cache, wanted={b.key("Reviewed", "")})
        finally:
            b.apple_lookup, b.RADIO_LOOKUPS = real, real_budget
        self.assertEqual(asked[:3], ["Reviewed", "Elsewhere", "Twice"])
        self.assertEqual(sorted(asked[3:]), ["Saved"])

    def test_tracklist_rows_without_a_name_are_skipped(self):
        self.assertTrue(b.nameless("Unknown Artist", "Castles in the Sky"))
        self.assertTrue(b.nameless("(?)", "Bonus Track"))
        self.assertTrue(b.nameless("Someone", "ID"))
        self.assertFalse(b.nameless("حميد الشاعرى", "تعرف ليه"))

    def test_a_tracklists_credit_matches_apples(self):
        hits = [{"artistName": "Someone Else", "trackName": "Mimoun Marhaba", "trackId": 1},
                {"artistName": "Floating Points & Maalem Mahmoud Ghania", "trackName": "Mimoun Marhaba", "trackId": 2,
                 "collectionName": "Promises", "releaseDate": "2026-03-01", "primaryGenreName": "Electronic"}]
        asked = []

        def fetch(url, **_):
            asked.append(url)
            return b.json.dumps({"results": hits if "Ghania" not in url else []})     # only the first name alone finds it

        real, real_sleep, b.fetch, b.time.sleep = b.fetch, b.time.sleep, fetch, lambda _: None
        try:
            credit = "Floating Points, Maalem Mahmoud Ghania"
            self.assertIsNone(b.apple_lookup(credit, "Mimoun Marhaba", {}, "song"))
            cache = {}
            hit = b.apple_lookup(credit, "Mimoun Marhaba", cache, "song", loose=True)
            self.assertEqual((hit["id"], hit["collection"], hit["year"]), ("2", "Promises", "2026"))
            self.assertEqual(len(asked), 3)
            self.assertIsNone(b.apple_lookup("Floating Points", "Another Song", cache, "song", loose=True))
            self.assertTrue(cache["song:" + b.key("Floating Points", "Another Song")]["loose"])
        finally:
            b.fetch, b.time.sleep = real, real_sleep

    def test_a_classical_record_apple_names_its_own_way(self):
        self.assertTrue(b.same_work("Bach: Goldberg Variations", "J. S. Bach: Goldberg Variations (Live at Carnegie Hall, New York, 2025)"))
        self.assertTrue(b.same_work("Mendelssohn, Enescu: Octets", "Enescu & Mendelssohn: Octets"))
        self.assertFalse(b.same_work("Mahler: Symphony No. 9", "Mahler: Symphony No. 5"))
        self.assertTrue(b.same_work("Bach: Johannes Passion", "J.S. Bach: Johannes-Passion, BWV 245"))
        self.assertTrue(b.same_work("Mahler: Symphony No. 9", "Vladimir Jurowski conducts Mahler Symphony No. 9"))
        self.assertFalse(b.same_work("Mahler: Symphony No. 1", "Vladimir Jurowski conducts Mahler Symphony No. 10"))
        self.assertFalse(b.same_work("Octets", "Octets"))  # no composers: the plain match decides
        hits = {"Goldberg": [
                    {"artistName": "Yunchan Lim", "collectionName": "J. S. Bach: Goldberg Variations (Deluxe / Live at Carnegie Hall, New York, 2025)",
                     "collectionId": 6831706961, "releaseDate": "2026-11-10", "primaryGenreName": "Classical"},
                    {"artistName": "Yunchan Lim", "collectionName": "J. S. Bach: Goldberg Variations (Live at Carnegie Hall, New York, 2025)",
                     "collectionId": 1844602145, "releaseDate": "2026-02-06", "primaryGenreName": "Classical"},
                    {"artistName": "Someone Else", "collectionName": "Bach: Goldberg Variations", "collectionId": 9,
                     "releaseDate": "2020-01-01", "primaryGenreName": "Classical"}],
                "Octets": [
                    {"artistName": "Belcea Quartet & Quatuor Ébène", "collectionName": "Enescu & Mendelssohn: Octets",
                     "collectionId": 1852431459, "releaseDate": "2026-01-09", "primaryGenreName": "Classical"}]}

        def fetch(url, **_):
            if "entity=musicArtist" in url:
                return b.json.dumps({"results": []})
            return b.json.dumps({"results": next((h for word, h in hits.items() if word in url), [])})

        real, real_sleep, b.fetch, b.time.sleep = b.fetch, b.time.sleep, fetch, lambda _: None
        try:
            self.assertEqual(b.apple_lookup("Yunchan Lim", "Bach: Goldberg Variations", {})["id"], "1844602145")
            self.assertEqual(b.apple_lookup("Quatuor Ébène, Belcea Quartet", "Mendelssohn, Enescu: Octets", {})["id"], "1852431459")
            self.assertIsNone(b.apple_lookup("Yunchan Lim", "Bach: Partitas", {}))
        finally:
            b.fetch, b.time.sleep = real, real_sleep

    def test_the_artists_own_album_of_that_title_beats_a_looser_classical_match(self):
        answers = {"entity=musicArtist": {"results": [{"artistName": "Yunchan Lim", "artistId": 1}]},
                   "lookup": {"results": [
                       {"wrapperType": "collection", "artistName": "Yunchan Lim", "collectionName": "Bach: Goldberg Variations", "collectionId": 2},
                       {"wrapperType": "collection", "artistName": "Yunchan Lim", "collectionName": "Bach: Goldberg Variations, BWV 988", "collectionId": 3}]}}
        real, real_sleep = b.fetch, b.time.sleep
        b.fetch = lambda url, **_: b.json.dumps(next(a for word, a in answers.items() if word in url))
        b.time.sleep = lambda _: None
        try:
            self.assertEqual(b.album_by_artist("Yunchan Lim", "Bach: Goldberg Variations, BWV 988")["id"], "3")
        finally:
            b.fetch, b.time.sleep = real, real_sleep

    def test_a_recent_recording_of_the_same_work_beats_an_older_one(self):
        this_year = b.dt.datetime.now(b.dt.timezone.utc).year
        older = {"wrapperType": "collection", "artistName": "Yunchan Lim", "collectionName": "J. S. Bach: Goldberg Variations",
                 "collectionId": 2, "releaseDate": "2019-03-01"}
        newer = {"wrapperType": "collection", "artistName": "Yunchan Lim",
                 "collectionName": "J. S. Bach: Goldberg Variations (Live at Carnegie Hall)", "collectionId": 3,
                 "releaseDate": f"{this_year}-02-06"}
        exact = {"wrapperType": "collection", "artistName": "Yunchan Lim", "collectionName": "Bach: Goldberg Variations",
                 "collectionId": 4, "releaseDate": "2015-01-01"}
        answers = {"entity=musicArtist": {"results": [{"artistName": "Yunchan Lim", "artistId": 1}]},
                   "lookup": {"results": [older, newer]}}
        real, real_sleep = b.fetch, b.time.sleep
        b.fetch = lambda url, **_: b.json.dumps(next(a for word, a in answers.items() if word in url))
        b.time.sleep = lambda _: None
        try:
            # Through the artist's albums: the new recording, though its name is longer.
            self.assertEqual(b.album_by_artist("Yunchan Lim", "Bach: Goldberg Variations")["id"], "3")
            # The list's exact title still comes first, however old.
            answers["lookup"] = {"results": [older, newer, exact]}
            self.assertEqual(b.album_by_artist("Yunchan Lim", "Bach: Goldberg Variations")["id"], "4")
            # Through search: the same.
            answers = {"search": {"results": [older, newer]}}
            self.assertEqual(b.apple_lookup("Yunchan Lim", "Bach: Goldberg Variations", {})["id"], "3")
        finally:
            b.fetch, b.time.sleep = real, real_sleep

    def test_a_deluxe_edition_out_the_next_year_doesnt_beat_the_plain_record(self):
        this_year = b.dt.datetime.now(b.dt.timezone.utc).year
        plain = {"wrapperType": "collection", "artistName": "Yunchan Lim", "collectionName": "J. S. Bach: Goldberg Variations",
                 "collectionId": 2, "releaseDate": f"{this_year - 1}-03-01"}
        deluxe = {"wrapperType": "collection", "artistName": "Yunchan Lim",
                  "collectionName": "J. S. Bach: Goldberg Variations (Deluxe)", "collectionId": 3,
                  "releaseDate": f"{this_year}-02-06"}
        answers = {"entity=musicArtist": {"results": [{"artistName": "Yunchan Lim", "artistId": 1}]},
                   "lookup": {"results": [deluxe, plain]}}
        real, real_sleep = b.fetch, b.time.sleep
        b.fetch = lambda url, **_: b.json.dumps(next(a for word, a in answers.items() if word in url))
        b.time.sleep = lambda _: None
        try:
            self.assertEqual(b.album_by_artist("Yunchan Lim", "Bach: Goldberg Variations")["id"], "2")
        finally:
            b.fetch, b.time.sleep = real, real_sleep

    def test_a_recent_reissue_doesnt_beat_an_older_plain_record(self):
        this_year = b.dt.datetime.now(b.dt.timezone.utc).year
        plain = {"wrapperType": "collection", "artistName": "Yunchan Lim", "collectionName": "J. S. Bach: Goldberg Variations",
                 "collectionId": 2, "releaseDate": f"{this_year - 3}-03-01"}
        live = {"wrapperType": "collection", "artistName": "Yunchan Lim",
                "collectionName": "J. S. Bach: Goldberg Variations (Live at Carnegie Hall)", "collectionId": 5,
                "releaseDate": f"{this_year}-02-06"}
        real, real_sleep = b.fetch, b.time.sleep
        b.time.sleep = lambda _: None
        try:
            for n, edition in enumerate(["Deluxe Edition", "Remastered 2026", "10th Anniversary Edition", "Expanded"]):
                reissue = {"wrapperType": "collection", "artistName": "Yunchan Lim",
                           "collectionName": f"J. S. Bach: Goldberg Variations ({edition})", "collectionId": 3,
                           "releaseDate": f"{this_year}-01-10"}
                answers = {"entity=musicArtist": {"results": [{"artistName": "Yunchan Lim", "artistId": 1}]},
                           "lookup": {"results": [reissue, plain]}}
                b.fetch = lambda url, **_: b.json.dumps(next(a for word, a in answers.items() if word in url))
                self.assertEqual(b.album_by_artist("Yunchan Lim", "Bach: Goldberg Variations")["id"], "2", edition)
                answers = {"search": {"results": [reissue, plain]}}
                self.assertEqual(b.apple_lookup("Yunchan Lim", "Bach: Goldberg Variations", {})["id"], "2", edition)
            # A new recording still comes first.
            answers = {"entity=musicArtist": {"results": [{"artistName": "Yunchan Lim", "artistId": 1}]},
                       "lookup": {"results": [plain, live]}}
            self.assertEqual(b.album_by_artist("Yunchan Lim", "Bach: Goldberg Variations")["id"], "5")
        finally:
            b.fetch, b.time.sleep = real, real_sleep

    def test_records_apple_credits_its_own_way(self):
        self.assertEqual(b.credit_variants("Zoë Mc Pherson feat. Jay Mitta"), ["Zoë Mc Pherson"])
        self.assertEqual(b.credit_variants("Tomeka Reid Quartet"), ["Tomeka Reid"])
        self.assertEqual(b.credit_variants("Djrum"), [])
        self.assertEqual(b.credit_variants("Ca7riel y Paco Amoroso"), ["Ca7riel & Paco Amoroso"])
        self.assertEqual(b.credit_variants("Jenny Hval"), [])   # a "y" inside a name stays
        self.assertEqual(b.artist_names("Devon Rexi meets John T. Gast"), ["Devon Rexi", "John T. Gast"])
        self.assertFalse(b.extra_edition("3OK (feat. Jay Mitta)", "3OK"))  # a guest isn't an edition
        hits = {"Djrum": [{"artistName": "Djrum", "collectionName": "Psychic Video (DJ - Kicks) - Single", "collectionId": 1,
                           "releaseDate": "2026-09-02", "primaryGenreName": "Electronic"},
                          {"artistName": "Djrum", "collectionName": "DJ - Kicks: Djrum", "collectionId": 2,
                           "releaseDate": "2026-10-16", "primaryGenreName": "Electronic"}],
                "Mitta": [{"artistName": "Zoë Mc Pherson", "collectionName": "3OK (feat. Jay Mitta)", "collectionId": 3,
                           "releaseDate": "2026-10-29", "primaryGenreName": "Electronic"}],
                "Reid": [{"artistName": "Tomeka Reid", "collectionName": "dance! skip! hop! - EP", "collectionId": 4,
                          "releaseDate": "2025-12-12", "primaryGenreName": "Jazz"},
                         {"artistName": "Tomeka Reid", "collectionName": "dance! skip! hop! (feat. Jason Roebke, Mary Halvorson & Tomas Fujiwara)",
                          "collectionId": 5, "releaseDate": "2026-02-13", "primaryGenreName": "Jazz"}]}

        def fetch(url, **_):
            if "entity=musicArtist" in url:
                return b.json.dumps({"results": []})
            return b.json.dumps({"results": next((h for word, h in hits.items() if word in url), [])})

        real, real_sleep, b.fetch, b.time.sleep = b.fetch, b.time.sleep, fetch, lambda _: None
        try:
            self.assertEqual(b.apple_lookup("Djrum", "DJ-Kicks", {})["id"], "2")
            self.assertEqual(b.apple_lookup("Zoë Mc Pherson feat. Jay Mitta", "3OK", {})["id"], "3")
            self.assertEqual(b.apple_lookup("Tomeka Reid Quartet", "Dance! Skip! Hop!", {})["id"], "5")
            old_miss = {b.key("Djrum", "DJ-Kicks"): {"missAt": b.dt.datetime.now(b.dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}}
            self.assertIsNone(b.apple_lookup("Djrum", "DJ-Kicks", dict(old_miss)))                 # the feed trusts it
            self.assertEqual(b.apple_lookup("Djrum", "DJ-Kicks", dict(old_miss), fresh_misses=True)["id"], "2")
        finally:
            b.fetch, b.time.sleep = real, real_sleep

    def test_the_lead_artist_is_the_name_before_a_backing_band(self):
        self.assertEqual(b.lead_artist("Johnny Blue Skies & The Dark Clouds"), "Johnny Blue Skies")
        self.assertEqual(b.lead_artist("Avalon Emerson and the Charm"), "Avalon Emerson")
        self.assertEqual(b.lead_artist("Duke Ellington with His Orchestra"), "Duke Ellington")
        self.assertEqual(b.lead_artist("Florence + the Machine"), "Florence")
        for whole in ["Simon & Garfunkel", "Belle and Sebastian", "Mumford & Sons", "The Band", "Floating Points, Pharoah Sanders", ""]:
            self.assertEqual(b.lead_artist(whole), whole)

    def test_an_album_credited_to_the_lead_alone_is_found(self):
        def fetch(url, **_):
            asked.append(url)
            if "entity=album" in url:
                return b.json.dumps({"results": [
                    {"artistName": "Avalon Emerson", "collectionName": "Written Into Changes", "collectionId": 9,
                     "releaseDate": "2026-05-01", "primaryGenreName": "Electronic"},
                    {"artistName": "Avalon Emerson", "collectionName": "Something Else", "collectionId": 8}]})
            return b.json.dumps({"results": []})

        real, real_sleep, b.fetch, b.time.sleep = b.fetch, b.time.sleep, fetch, lambda _: None
        try:
            asked, cache = [], {}
            hit = b.apple_lookup("Avalon Emerson & The Charm", "Written into Changes", cache)
            self.assertEqual((hit["id"], hit["artist"]), ("9", "Avalon Emerson"))
            self.assertEqual(len(asked), 1)     # the first search's answers already had it
            # The title still has to match: another album by the lead isn't taken.
            asked = []
            self.assertIsNone(b.apple_lookup("Avalon Emerson & The Charm", "Not Out Yet", cache))
            self.assertTrue(cache[b.key("Avalon Emerson & The Charm", "Not Out Yet")]["lead"])
            # A miss saved before the lead was tried is tried again.
            asked = []
            old = {b.key("Avalon Emerson & The Charm", "Written into Changes"): {"missAt": b.dt.datetime.now(b.dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}}
            self.assertEqual(b.apple_lookup("Avalon Emerson & The Charm", "Written into Changes", old)["id"], "9")
        finally:
            b.fetch, b.time.sleep = real, real_sleep

    def test_a_recent_album_is_found_on_the_leads_own_page(self):
        def fetch(url, **_):
            asked.append(url)
            if "entity=musicArtist" in url:
                return b.json.dumps({"results": [{"artistName": "Johnny Blue Skies", "artistId": 5}]})
            if "lookup?id=5" in url:
                return b.json.dumps({"results": [
                    {"wrapperType": "artist", "artistName": "Johnny Blue Skies"},
                    {"wrapperType": "collection", "artistName": "Johnny Blue Skies", "collectionId": 7,
                     "collectionName": "Mutiny After Midnight (OG Sequence)", "releaseDate": "2026-07-04"}]})
            return b.json.dumps({"results": []})

        real, real_sleep, b.fetch, b.time.sleep = b.fetch, b.time.sleep, fetch, lambda _: None
        try:
            asked = []
            hit = b.apple_lookup("Johnny Blue Skies & The Dark Clouds", "Mutiny After Midnight", {})
            self.assertEqual((hit["id"], hit["year"]), ("7", "2026"))
        finally:
            b.fetch, b.time.sleep = real, real_sleep

    def test_nts_only_picks_have_their_own_limit_and_need_a_year(self):
        def entry(source, score, year="2026"):
            return {"score": score, "mentions": [{"source": source, "year": year}]}
        entries = [entry("kexp", 5)] * 3 + [entry("nts", 1)] * 4 + [entry("nts", 2, year=None)]
        chosen = b.shortlist(entries, limit=2, extra_per_genre=0, radio_only_limit=2, picks_only_limit=3)   # they come on top of the list
        self.assertEqual([e["mentions"][0]["source"] for e in chosen], ["kexp"] * 2 + ["nts"] * 3)
        self.assertTrue(all(e["mentions"][0]["year"] for e in chosen))

    def test_stations_are_asked_only_every_few_hours(self):
        saved = {"at": "2026-10-03T22:00:00Z", "rules": b.RADIO_RULES, "status": {"kexp": "5 found"}, "album": [], "song": [{"artist": "A"}]}
        status = {}
        self.assertIs(b.read_radio(self.NOW, {"radio": saved}, status, {}), saved)
        self.assertEqual(status, {"kexp": "5 found"})


class ScoreTests(unittest.TestCase):
    NOW = dt.datetime(2026, 10, 4, tzinfo=dt.timezone.utc)

    def mention(self, source, weight=1.5):
        return {"source": source, "weight": weight, "date": self.NOW}

    def test_a_different_kind_of_source_agreeing_counts_for_more_than_another_blog(self):
        two_blogs = b.score([self.mention("clash"), self.mention("treble")], None, self.NOW)
        blog_and_radio = b.score([self.mention("clash"), self.mention("kexp")], None, self.NOW)
        all_three = b.score([self.mention("clash"), self.mention("kexp")], {"momentum": 3.0, "listens": 500}, self.NOW)
        self.assertEqual(two_blogs, 3.6)
        self.assertGreater(blog_and_radio, two_blogs)
        self.assertGreater(all_three, blog_and_radio)

    def test_one_outlets_feeds_count_once(self):
        self.assertEqual(b.score([self.mention("pitchfork", 1.0), self.mention("pitchfork-bnm", 3.0)], None, self.NOW), 3.0)

    def test_radio_only_entries_are_capped(self):
        entries = [{"score": i, "mentions": [{"source": "kexp"}], "listeners": None} for i in range(30)]
        self.assertEqual(len(b.shortlist(entries, limit=500, extra_per_genre=0, radio_only_limit=20)), 20)


    def test_one_outlet_has_only_so_many_to_itself(self):
        def entry(i, *sources):
            return {"score": 100 - i, "mentions": [{"source": source} for source in sources], "listeners": None}
        alone = [entry(i, "musicweb") for i in range(20)]
        shared = [entry(30 + i, "musicweb", "guardian-classical") for i in range(5)]
        picks = [entry(40 + i, "bandcamp-daily") for i in range(12)]   # an outlet's hand-picked best isn't capped
        chosen = b.shortlist(alone + shared + picks, limit=500, extra_per_genre=0, solo_limit=8)
        self.assertEqual(len(chosen), 8 + 5 + 12)
        self.assertEqual([e["score"] for e in chosen[:8]], [100 - i for i in range(8)])
        self.assertEqual(b.lone_outlet(entry(0, "pitchfork", "pitchfork-bnm")), None)
        self.assertEqual(b.lone_outlet(entry(0, "treble", "treble")), "treble")

    def test_an_acclaimed_record_fades_more_slowly_and_stays_longer(self):
        def mention(source, days):
            return {"source": source, "weight": 1.0, "date": self.NOW - dt.timedelta(days=days)}
        self.assertEqual(b.score([mention("clash", 20)], None, self.NOW), 0.25)           # two half-lives of ten days
        self.assertEqual(b.score([mention("pitchfork-bnm", 20)], None, self.NOW), 0.5)    # one of twenty
        three = [mention("clash", 40), mention("treble", 40), mention("nme", 40)]
        self.assertTrue(b.acclaimed(three))
        self.assertEqual(len(b.still_counting(three, self.NOW)), 3)
        self.assertEqual(b.still_counting(three[:2], self.NOW), [])                       # two outlets: a month, as before
        self.assertEqual(len(b.still_counting([mention("stereogum", 55)], self.NOW)), 1)
        self.assertEqual(b.still_counting([mention("stereogum", 61)], self.NOW), [])
        self.assertFalse(b.acclaimed([mention("clash", 1), mention("kexp", 1), mention("kcrw", 1)]))  # stations aren't outlets


class AppleTests(unittest.TestCase):
    def test_an_album_search_misses_is_found_on_its_artists_page(self):
        answers = {
            "entity=album&limit=5&term=Geese+Getting+Killed": {"results": []},
            "entity=musicArtist": {"results": [{"artistName": "Geese", "artistId": 1}, {"artistName": "The Geese", "artistId": 2}]},
            "lookup?id=1": {"results": [{"wrapperType": "artist"},
                                        {"wrapperType": "collection", "collectionName": "Getting Killed - Single", "collectionId": 9, "artistName": "Geese"},
                                        {"wrapperType": "collection", "collectionName": "Getting Killed", "collectionId": 7, "artistName": "Geese",
                                         "releaseDate": "2025-09-26T07:00:00Z", "primaryGenreName": "Alternative", "artworkUrl100": "https://x/100x100bb.jpg"}]},
        }
        asked = []

        def fetch(url, timeout=30, accept=None):
            asked.append(url)
            return json.dumps(next(v for k, v in answers.items() if k in url)).encode()
        real = b.fetch, b.time.sleep
        b.fetch, b.time.sleep = fetch, (lambda s: None)
        try:
            found = b.apple_lookup("Geese", "Getting Killed", {})
        finally:
            b.fetch, b.time.sleep = real
        self.assertEqual((found["id"], found["album"], found["year"], found["artwork"]), ("7", "Getting Killed", "2025", "https://x/600x600bb.jpg"))
        self.assertFalse(any("lookup?id=2" in url for url in asked))   # "The Geese" isn't Geese


class HelperTests(unittest.TestCase):
    def test_key_ignores_case_editions_and_the(self):
        self.assertEqual(b.key("The Strokes", "Is This It (Deluxe)"), b.key("strokes", "IS THIS IT"))
        self.assertNotEqual(b.key("Cleo Sol", "Gold"), b.key("Alabaster DePlume", "Gold"))
        self.assertEqual(b.key("Blue Öyster Cult", "(Don't Fear) The Reaper"), "dontfearthereaper|blueoystercult")
        self.assertEqual(b.key("A", "(Intro) Song (Remix)"), b.key("A", "(Intro) Song"))
        self.assertNotEqual(b.key("حميد الشاعرى", "تعرف ليه"), b.key("Lu Hu", "看 (Look)"))
        self.assertNotIn("|", (b.key("Πύργος Αθηνών", "Αλφα Κενταυρου")[0], b.key("Πύργος Αθηνών", "Αλφα Κενταυρου")[-1]))

    def test_names_made_of_symbols_keep_them(self):
        # The band is really called "@" (Apple Music, The Quietus and the rest all credit it so): its name mustn't
        # vanish, or its plays are skipped as nameless and anyone's "Autosmile" with no real name counts as theirs.
        self.assertEqual(b.key("@", "Autosmile"), "autosmile|@")
        self.assertNotEqual(b.key("@", "Autosmile"), b.key("?", "Autosmile"))
        self.assertNotEqual(b.key("!!!", "Strange Weather, Isn't It?"), b.key("@", "Strange Weather, Isn't It?"))
        self.assertEqual(b.key("Ed Sheeran", "÷ (Deluxe)"), "÷|edsheeran")
        self.assertEqual(b.key("Louie Fresco", "# # # (Brazen Remix)"), "###|louiefresco")
        self.assertEqual(b.artist_names("@"), ["@"])
        self.assertEqual(b.credit_names("Tems & @"), ["Tems", "@"])
        self.assertFalse(b.nameless("@", "Autosmile"))
        # A placeholder is still no name at all.
        for nobody in ("?", "(?)", "-", "…", "", " "):
            self.assertEqual(b.key(nobody, "x"), "x|")
            self.assertTrue(b.nameless(nobody, "Song"))
        self.assertTrue(b.nameless("Someone", "?"))

    def test_dates(self):
        self.assertEqual(b.parse_date("Thu, 01 Oct 2026 04:03:00 +0000"), dt.datetime(2026, 10, 1, 4, 3, tzinfo=dt.timezone.utc))
        self.assertEqual(b.parse_date("2026-10-01T04:03:00Z"), dt.datetime(2026, 10, 1, 4, 3, tzinfo=dt.timezone.utc))
        self.assertEqual(b.parse_date("Wed, 23 Sept 2026 08:01:00 +0100"), dt.datetime(2026, 9, 23, 7, 1, tzinfo=dt.timezone.utc))
        self.assertIsNone(b.parse_date("not a date"))

    def test_feed_items_carry_their_categories(self):
        rss = b"<rss><channel><item><title>A</title><category>Album Reviews</category><category>Reviews</category></item></channel></rss>"
        atom = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>B</title><category term="indieheads" label="r/indieheads"/></entry></feed>'
        self.assertEqual(next(b.feed_items(rss))["categories"], ["Album Reviews", "Reviews"])
        self.assertEqual(next(b.feed_items(atom))["categories"], ["indieheads"])

    def test_feed_items_reads_web_page_entities(self):
        rss = b"<rss><channel><item><title>Orville Peck &mdash; Cowboy Heart&nbsp;</title></item></channel></rss>"
        self.assertEqual(next(b.feed_items(rss))["title"], "Orville Peck — Cowboy Heart")

    def test_feed_items_reads_rss_and_atom(self):
        rss = b"<rss><channel><item><title>A &amp; B</title><link>https://x/y</link><pubDate>Thu, 01 Oct 2026 04:03:00 +0000</pubDate></item></channel></rss>"
        atom = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>T</title><link href="https://x/z"/><published>2026-10-01T04:03:00+00:00</published></entry></feed>'
        self.assertEqual([i["title"] for i in b.feed_items(rss)], ["A & B"])
        self.assertEqual([i["link"] for i in b.feed_items(atom)], ["https://x/z"])


if __name__ == "__main__":
    unittest.main()


class NewerSourceTests(unittest.TestCase):
    def test_mondo_sonoro_reads_the_artist_from_the_link(self):
        self.assertEqual(b.slug_named({"title": "Madarikatu", "link": "https://www.mondosonoro.com/criticas/discos-musica/barrrk-madarikatu/"}),
                         ("Barrrk", "Madarikatu"))
        self.assertEqual(b.slug_named({"title": "Lucro Sucio, The Unfinished Business",
                                       "link": "https://www.mondosonoro.com/criticas/discos-musica/the-mars-volta-lucro-sucio-the-unfinished-business/"}),
                         ("The Mars Volta", "Lucro Sucio, The Unfinished Business"))
        self.assertIsNone(b.slug_named({"title": "Gargot", "link": "https://www.mondosonoro.com/criticas/discos-musica/gargot/"}))

    def test_no_depression_finds_the_artist_in_a_sentence(self):
        cases = [
            ("ALBUM REVIEW: On ‘Heirloom,’ Nathan Evans Fox Balances the Beauty and Brutality of Being",
             "https://nodepression.org/album-review-on-heirloom-nathan-evans-fox-balances-the-beauty-and-brutality-of-being/",
             ("Nathan Evans Fox", "Heirloom")),
            ("ALBUM REVIEW: Jim Kweskin's 'A Songster's Journey' Is a Timeless Trek Through American Roots Music",
             "https://nodepression.org/album-review-jim-kweskins-a-songsters-journey-is-a-timeless-trek-through-american-roots-music/",
             ("Jim Kweskin", "A Songster's Journey")),
            ("Kathleen Edwards’ 2005 Album ‘Back to Me’ Continues to Harness the Power of Survival",
             "https://nodepression.org/kathleen-edwards-2005-album-back-to-me-continues-to-harness-the-power-of-survival/", None),
        ]
        for title, link, expected in cases:
            self.assertEqual(b.no_depression({"title": title, "link": link}), expected, title)

    def test_capsule_garden_lists_each_record(self):
        post = {"html": '<h3><strong>Dream Crease <em>Blue Hour in the Living Room</em> (PFR Records)</strong></h3>'
                        '<h3><strong>Court of Violets s/t (Magnetism Crafts)</strong></h3>'
                        '<h3><strong>Steven R. Smith <em><a href="x">Half-light Unfolding</a></em> (Eiderdown)</strong></h3>'}
        self.assertEqual(b.capsule_garden(post), [("Dream Crease", "Blue Hour in the Living Room"),
                                                  ("Steven R. Smith", "Half-light Unfolding")])

    def test_bbc_playlist_reads_the_week_and_its_lists(self):
        page = """<h2>30 November - 6 December 2026</h2><p>New additions are in <strong>bold</strong></p>
            <p><h2 class="beta">A LIST</h2>
            <p>&uarr; Adult DVD - Jesus Christ Supercar</p><p><strong>BICEP - Gas (feat. Lauren Duffus &amp; SOARR)</strong></p>
            <p><h2 class="beta">C LIST</h2><p>UNIIQU3 - Raving All Night Long</p>
            <h3>ALBUMS OF THE YEAR - PRESENTER PICKS</h3><p><strong>Lip Critic - Theft World (selected by Nathan Shepherd)</strong></p>"""
        items = b.bbc_playlist(page, "https://www.bbc.co.uk/playlist")
        self.assertEqual([i["title"] for i in items],
                         ["Adult DVD - Jesus Christ Supercar", "BICEP - Gas (feat. Lauren Duffus & SOARR)", "UNIIQU3 - Raving All Night Long"])
        self.assertEqual(items[0]["date"], dt.datetime(2026, 11, 30, tzinfo=dt.timezone.utc))
        self.assertEqual(len({i["link"] for i in items}), 3)
        crossing = b.bbc_playlist(page.replace("30 November - 6 December 2026", "29 December - 4 January 2027"), "https://x")
        self.assertEqual(crossing[0]["date"], dt.datetime(2026, 12, 29, tzinfo=dt.timezone.utc))

    def test_a_feed_with_a_bare_ampersand_still_reads(self):
        feed = (b'<rss><channel><item><title>Review: Northlane \xe2\x80\x93 Anemoia</title>'
                b'<media:content xmlns:media="http://search.yahoo.com/mrss/" url="https://x/a.jpg?fit=710%2C375&ssl=1"/>'
                b'<content:encoded xmlns:content="http://purl.org/rss/1.0/modules/content/">&lt;h3&gt;Hi&lt;/h3&gt;</content:encoded></item></channel></rss>')
        items = list(b.feed_items(feed))
        self.assertEqual(items[0]["title"], "Review: Northlane – Anemoia")
        self.assertEqual(items[0]["html"], "<h3>Hi</h3>")

    def test_a_feed_robots_txt_keeps_out_is_left_alone(self):
        real = b.fetch
        asked = []

        def fetch(url, timeout=30, accept=None):
            asked.append(url)
            return b"User-agent: *\nDisallow: /feed/" if url.endswith("/robots.txt") else b"<rss><channel></channel></rss>"
        b.fetch = fetch
        b.ROBOTS.clear()
        try:
            self.assertIsInstance(b.read_feed("https://example.com/feed/"), Exception)
            self.assertEqual(b.read_feed("https://example.com/reviews/rss"), [])
            self.assertNotIn("https://example.com/feed/", asked)
        finally:
            b.fetch = real
            b.ROBOTS.clear()

    def test_rockdelux_reads_its_summaries(self):
        album = {"title": "Lorenzo Senni", "description": " Crítica de “All Ages” (2026), disco de Lorenzo Senni, en Rockdelux. Por Álvaro García Montoliu."}
        reissue = {"title": "Agorazein", "description": " Crítica de la reedición (2026) de “Siempre” (2016), disco de Agorazein, en Rockdelux."}
        song = {"title": "DVTR", "description": " Canción del día según Rockdelux. 30 de noviembre de 2026: “Queen Cong” (2026) de DVTR. Por Fran González."}
        self.assertEqual(b.rockdelux(album), ("Lorenzo Senni", "All Ages"))
        self.assertIsNone(b.rockdelux(reissue))
        self.assertEqual(b.rockdelux_song(song), ("DVTR", "Queen Cong"))

    def test_bandcamp_picks_reads_each_heading(self):
        page = """<h3>Aesop Rock x Blockhead<br><a href="https://blockheadnyc.bandcamp.com/album/trouble-mountain"><em>Trouble Mountain</em></a></h3>
            <h3><b>Artificial Brain<br></b><a href="https://artificialbrain.bandcamp.com/album/antillia"><b><i>Antillia</i></b></a></h3>
            <h3>Big Fancy &amp; The Shiddy Cowboys<br><em><a href="https://bigfancy.bandcamp.com/album/x">Crushing Weight</a></em></h3>
            <h3>Various Artists<br><a href="https://x.bandcamp.com/album/y"><em>Comp</em></a></h3>
            <h3>Someone<br><a href="https://x.bandcamp.com/track/z"><em>A Track</em></a></h3><h3>Genres</h3>"""
        self.assertEqual(b.bandcamp_picks(page), [("Aesop Rock x Blockhead", "Trouble Mountain"), ("Artificial Brain", "Antillia"),
                                                  ("Big Fancy & The Shiddy Cowboys", "Crushing Weight")])

    def test_boom_bap_nation_takes_single_songs(self):
        parse = next(s for s in b.SONG_SOURCES if s["id"] == "boom-bap-nation")["parse"]
        self.assertEqual(parse({"title": "Homeboy Sandman x Jack Splash x Masta Ace Drop Track “Signal”"}),
                         ("Homeboy Sandman x Jack Splash x Masta Ace", "Signal"))
        self.assertEqual(parse({"title": "Gently Da Spittah’ drops “Breathe” video off the Ground Beef Platter Vol.4 EP"}),
                         ("Gently Da Spittah", "Breathe"))
        self.assertIsNone(parse({"title": "Rome Streetz Drops Album “Hatred”"}))

    def test_the_needle_drop_needs_a_key_and_never_puts_it_in_the_address(self):
        source = next(s for s in b.SOURCES if s["id"] == "needle-drop")
        real, key = b.fetch, b.os.environ.pop("YOUTUBE_API_KEY", None)
        asked = []

        def fetch(url, timeout=30, accept=None, headers=()):
            asked.append((url, tuple(headers)))
            return b"" if url.endswith("/robots.txt") else json.dumps({"items": [{"snippet": {
                "title": "Tinashe - Popstar ALBUM REVIEW", "publishedAt": "2026-12-01T12:00:00Z",
                "resourceId": {"videoId": "abc"}}}]}).encode()
        b.fetch = fetch
        b.ROBOTS.clear()
        try:
            self.assertIsInstance(b.read_listing(source["feed"], source["listing"]), Exception)
            b.os.environ["YOUTUBE_API_KEY"] = "secret"
            items = b.read_listing(source["feed"], source["listing"])
            self.assertEqual(source["parse"](items[0]), ("Tinashe", "Popstar"))
            self.assertEqual(items[0]["link"], "https://www.youtube.com/watch?v=abc")
            self.assertNotIn("secret", source["feed"])
            self.assertIn(("X-Goog-Api-Key: secret",), [h for _, h in asked])
        finally:
            b.fetch = real
            b.ROBOTS.clear()
            b.os.environ.pop("YOUTUBE_API_KEY", None)
            if key:
                b.os.environ["YOUTUBE_API_KEY"] = key


class HandPickTests(unittest.TestCase):
    def picks(self, picks, kind_sources):
        import tempfile, os
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as file:
            file.write(picks if isinstance(picks, str) else json.dumps({"picks": picks}))
        try:
            return b.hand_picks(kind_sources, dt.datetime(2026, 12, 3, tzinfo=dt.timezone.utc), file.name)
        finally:
            os.unlink(file.name)

    def test_a_hand_pick_counts_as_its_outlet(self):
        picks = [
            {"source": "treble-aotw", "artist": "Lily Seabird", "title": "Lightspheres", "date": "2026-11-28", "url": "https://www.treblezine.com/x/"},
            {"source": "chorus-fm", "artist": "Band", "title": "Song", "date": "2026-11-28", "url": "https://chorus.fm/x/"},
            {"source": "treble-aotw", "artist": "Old", "title": "Record", "date": "2026-08-01", "url": "https://www.treblezine.com/y/"},
        ]
        albums, problems = self.picks(picks, b.SOURCES)
        self.assertEqual([(m["source"], m["artist"], m["album"], m["weight"]) for m in albums],
                         [("treble-aotw", "Lily Seabird", "Lightspheres", 3.0)])
        self.assertEqual(problems, [])
        self.assertEqual([m["album"] for m in self.picks(picks, b.SONG_SOURCES)[0]], ["Song"])

    def test_a_mistake_in_the_file_is_reported_not_fatal(self):
        found, problems = self.picks([{"source": "nobody", "artist": "A", "title": "B", "date": "2026-11-28"},
                                      {"source": "uncut", "artist": "", "title": "B", "date": "2026-11-28"},
                                      {"source": "uncut", "artist": "A", "title": "B", "date": "28/11/2026"}], b.SOURCES)
        self.assertEqual((found, len(problems)), ([], 3))
        self.assertEqual(self.picks('{"picks": [ {"source": "uncut",, } ]}', b.SOURCES)[0], [])
        self.assertIn("isn't valid JSON", self.picks('{"picks": [', b.SOURCES)[1][0])

    def test_a_pick_of_the_wrong_kind_is_reported_not_fatal(self):
        found, problems = self.picks([{"source": "uncut", "artist": 1999, "title": "B", "date": "2026-11-28"},
                                      {"source": "uncut", "artist": "A", "title": "B", "date": "2026-11-28", "url": 5},
                                      {"source": "uncut", "artist": "A", "title": "B", "date": "2026-13-45"}], b.SOURCES)
        self.assertEqual((found, len(problems)), ([], 3))
        self.assertEqual(self.picks('[]', b.SOURCES), ([], []))
        self.assertEqual(len(self.picks('{"picks": "x"}', b.SOURCES)[1]), 1)
        self.assertEqual(len(self.picks('"x"', b.SOURCES)[1]), 1)
        found, problems = self.picks([{"source": ["uncut"], "artist": "A", "title": "B", "date": "2026-11-28"},
                                      {"source": "uncut", "artist": "A", "title": "B", "date": "2026-11-28",
                                       "url": "https://x/a\n"}], b.SOURCES)
        self.assertEqual((found, len(problems)), ([], 2))


class RobotsTests(unittest.TestCase):
    def rules(self, text):
        return b.RobotsRules(text.splitlines())

    def test_a_blank_line_does_not_end_a_group(self):
        # Chorus.fm's: Python's own robotparser stops at the blank line and lets the job read /feed/.
        rules = self.rules("User-agent: *\nDisallow: /wp-admin/\nAllow: /wp-admin/admin-ajax.php\n\nDisallow: /feed/\n")
        self.assertFalse(rules.can_fetch(b.USER_AGENT, "https://chorus.fm/feed/"))
        self.assertTrue(rules.can_fetch(b.USER_AGENT, "https://chorus.fm/category/news/feed/"))

    def test_longest_rule_wins_and_wildcards_work(self):
        rules = self.rules("User-agent: *\nDisallow: /\nAllow: /feed\nDisallow: /*.rss$\n")
        self.assertTrue(rules.can_fetch(b.USER_AGENT, "https://x/feed/"))
        self.assertFalse(rules.can_fetch(b.USER_AGENT, "https://x/page"))
        self.assertFalse(rules.can_fetch(b.USER_AGENT, "https://x/new.rss"))
        self.assertFalse(self.rules("User-agent: *\nDisallow: /*/feed/\n").can_fetch(b.USER_AGENT, "https://x/reviews/feed/"))

    def test_a_group_naming_the_job_is_the_one_it_follows(self):
        text = "User-agent: *\nDisallow: /\n\nUser-agent: DeepCutsUnearth\nUser-agent: Other\nAllow: /\n"
        self.assertTrue(self.rules(text).can_fetch(b.USER_AGENT, "https://x/feed/"))
        self.assertFalse(self.rules("User-agent: *\nAllow: /\n\nUser-agent: deepcutsunearth\nDisallow: /\n").can_fetch(b.USER_AGENT, "https://x/"))
        self.assertTrue(self.rules("User-agent: *\nDisallow:\n").can_fetch(b.USER_AGENT, "https://x/"))

    def test_rules_meant_for_the_job_are_not_missed(self):
        for text in ["User-agent: DeepCutsUnearth/1.2\nDisallow: /\n",  # named with its version
                     "\ufeffUser-agent: *\nDisallow: /\n",  # a byte order mark before the first line
                     "User-agent: DeepCutsUnearth\nCrawl-delay: 5\nUser-agent: Other\nDisallow: /\n",  # one group
                     "User agent: *\nDissallow: /\n",  # spellings Google accepts
                     "User-agent *\nDisallow /feed/\n"]:  # a space where the colon should be
            self.assertFalse(self.rules(text).can_fetch(b.USER_AGENT, "https://x/feed/"), text)
        self.assertTrue(self.rules("User-agent: DeepCuts\nDisallow: /\n").can_fetch(b.USER_AGENT, "https://x/"))
        self.assertTrue(self.rules("User-agent: *\nDisallow: /?s=\n\nUser-agent: *AI*\nDisallow: /\n").can_fetch(b.USER_AGENT, "https://x/feed/"))

    def test_a_missing_robots_txt_allows_everything_and_an_unreadable_one_nothing(self):
        real = b.fetch
        try:
            for status, expected in [(404, True), (410, True), (401, False), (403, False), (429, False), (500, False), (503, False), (0, False)]:
                def refuse(url, timeout=30, accept=None, headers=(), status=status):
                    raise b.FetchError("no", status)
                b.fetch = refuse
                b.ROBOTS.clear()
                self.assertEqual(b.allowed("https://x/feed/"), expected, status)
        finally:
            b.fetch = real
            b.ROBOTS.clear()


class KeepDaysTests(unittest.TestCase):
    def test_youtube_mentions_are_kept_30_days_at_most(self):
        now = dt.datetime(2026, 12, 3, tzinfo=dt.timezone.utc)
        old = [{"source": "needle-drop", "artist": "A", "album": "B", "url": "u1", "date": "2026-10-20T00:00:00Z"},
               {"source": "needle-drop", "artist": "C", "album": "D", "url": "u2", "date": "2026-11-20T00:00:00Z"}]
        kept = b.remember([], old, b.SOURCES, now)
        self.assertEqual([m["album"] for m in kept], ["D"])


class RelayTests(unittest.TestCase):
    """A 403 from GitHub's servers is asked again through the Cloudflare relay, when it's set up."""

    def setUp(self):
        self.saved = b.fetch_direct, b.relay_once, b.RELAY_URL, b.RELAY_TOKEN, dict(b.RELAYED)
        self.relay_asked = []
        b.RELAYED.clear()

        def direct(url, timeout=30, accept="*/*", headers=()):
            if "firstfloor" in url:
                raise b.FetchError("The requested URL returned error: 403", 403)
            if "gone" in url:
                raise b.FetchError("The requested URL returned error: 404", 404)
            return b"direct"

        def once(url, timeout=30, accept="*/*", headers=()):
            self.relay_asked.append((url, accept, headers))
            if "boomkat" in url:
                raise b.FetchError("The requested URL returned error: 403", 403)
            return b"relayed"

        b.fetch_direct, b.relay_once = direct, once

    def tearDown(self):
        b.fetch_direct, b.relay_once, b.RELAY_URL, b.RELAY_TOKEN, saved = self.saved
        b.RELAYED.clear()
        b.RELAYED.update(saved)

    def test_without_the_relay_a_403_stands(self):
        b.RELAY_URL, b.RELAY_TOKEN = "", ""
        with self.assertRaises(b.FetchError):
            b.fetch("https://firstfloor.substack.com/feed")
        self.assertEqual(self.relay_asked, [])

    def test_a_403_is_asked_again_through_the_relay_with_the_password_off_the_command_line(self):
        b.RELAY_URL, b.RELAY_TOKEN = "https://relay.example", "pw"
        self.assertEqual(b.fetch("https://firstfloor.substack.com/feed", accept=b.FEED_ACCEPT), b"relayed")
        url, accept, headers = self.relay_asked[0]
        self.assertEqual(url, "https://relay.example/fetch?url=https%3A%2F%2Ffirstfloor.substack.com%2Ffeed")
        self.assertEqual(accept, b.FEED_ACCEPT)
        self.assertEqual(headers, ("Authorization: Bearer pw",))
        self.assertEqual(b.RELAYED["firstfloor.substack.com"], {"ok": 1, "refused": 0, "why": []})

    def test_only_a_403_and_never_a_request_with_its_own_key(self):
        b.RELAY_URL, b.RELAY_TOKEN = "https://relay.example", "pw"
        self.assertEqual(b.fetch("https://example.com/feed"), b"direct")
        with self.assertRaises(b.FetchError):
            b.fetch("https://gone.example/feed")
        with self.assertRaises(b.FetchError):
            b.fetch("https://firstfloor.substack.com/feed", headers=("X-Api-Key: k",))
        self.assertEqual(self.relay_asked, [])

    def test_only_sites_on_the_list_are_asked_again(self):
        b.RELAY_URL, b.RELAY_TOKEN = "https://relay.example", "pw"

        def direct(url, timeout=30, accept="*/*", headers=()):
            raise b.FetchError("The requested URL returned error: 403", 403)
        b.fetch_direct = direct
        for url in ("https://www.theguardian.com/music/2026/dec/01/best-albums", "https://treble.example/feed/",
                    "https://substack.com/feed", "https://firstfloor.substack.com.evil.example/feed"):
            with self.assertRaises(b.FetchError):
                b.fetch(url)
        self.assertEqual(self.relay_asked, [])
        self.assertEqual(b.RELAYED, {})

    def test_when_the_relay_is_turned_away_too_the_sites_own_answer_stands(self):
        b.RELAY_URL, b.RELAY_TOKEN = "https://relay.example", "pw"

        def direct(url, timeout=30, accept="*/*", headers=()):
            raise b.FetchError("The requested URL returned error: 403", 403)
        b.fetch_direct = direct
        with self.assertRaises(b.FetchError) as caught:
            b.fetch("https://boomkat.com/new-releases.rss")
        self.assertEqual(caught.exception.status, 403)
        self.assertEqual(b.RELAYED["boomkat.com"]["refused"], 1)
        self.assertIn("/new-releases.rss", b.RELAYED["boomkat.com"]["why"][0])

    def test_robots_txt_goes_through_the_relay_too(self):
        b.RELAY_URL, b.RELAY_TOKEN = "https://relay.example", "pw"
        saved = dict(b.ROBOTS)
        b.ROBOTS.clear()
        try:
            self.assertTrue(b.allowed("https://firstfloor.substack.com/feed"))  # "relayed" is a robots.txt with no rules
            self.assertIn("robots.txt", self.relay_asked[0][0])
        finally:
            b.ROBOTS.clear()
            b.ROBOTS.update(saved)


class RelayAnswerTests(unittest.TestCase):
    """What the build makes of the relay's answer, so a refusal in the log says whose it was."""

    def test_a_200_gives_the_body(self):
        raw = b"HTTP/2 200\r\ncontent-type: application/rss+xml\r\nx-relay-status: 200\r\n\r\n<rss/>"
        self.assertEqual(b.relay_answer(raw), b"<rss/>")

    def test_a_refusal_says_whose_it_was(self):
        cases = [
            (b"HTTP/2 403\r\nx-relay-refused: robots\r\n\r\nrobots.txt asks this job to keep out\n", "relay answered 403 (robots)"),
            (b"HTTP/2 403\r\nx-relay-status: 403\r\nx-relay-refused: challenge\r\n\r\nJust a moment",
             "relay answered 403 (challenge), the site answered it 403"),
            (b"HTTP/2 429\r\nx-relay-status: 429\r\n\r\nslow down", "relay answered 429, the site answered it 429"),
            (b"HTTP/2 401\r\ncontent-type: text/plain\r\n\r\nNo.\n", "relay answered 401: No."),
        ]
        for raw, why in cases:
            with self.assertRaises(b.FetchError) as caught:
                b.relay_answer(raw)
            self.assertEqual(str(caught.exception), why)
            self.assertEqual(caught.exception.status, int(raw[7:10]))


class RobotsReasonTests(unittest.TestCase):
    def test_a_robots_txt_that_cant_be_read_says_so_rather_than_that_the_site_said_no(self):
        real, saved = b.fetch, dict(b.ROBOTS)
        b.ROBOTS.clear()
        try:
            b.fetch = lambda url, **k: (_ for _ in ()).throw(b.FetchError("returned error: 403", 403))
            self.assertFalse(b.allowed("https://blocked.example/feed"))
            self.assertIn("couldn't be read (403)", b.keep_out_reason("https://blocked.example/feed"))
            b.fetch = lambda url, **k: b"User-agent: *\nDisallow: /\n"
            self.assertFalse(b.allowed("https://closed.example/feed"))
            self.assertEqual(b.keep_out_reason("https://closed.example/feed"), "robots.txt asks this job to keep out")
        finally:
            b.fetch = real
            b.ROBOTS.clear()
            b.ROBOTS.update(saved)


class StreamingEditionTests(unittest.TestCase):
    """Apple Music can have a record as an edition it only sells and one it streams: the one that streams is taken."""
    NOW = dt.datetime(2026, 12, 11, 22, tzinfo=dt.timezone.utc)

    @staticmethod
    def collection(i, name, artist="Johnny Blue Skies"):
        return {"wrapperType": "collection", "collectionId": i, "collectionName": name, "artistName": artist,
                "artworkUrl100": f"https://art/{i}/100x100bb.jpg", "releaseDate": "2026-04-01", "primaryGenreName": "Rock"}

    def setUp(self):
        self.real = b.fetch, b.time.sleep
        b.time.sleep = lambda _: None
        self.asked = []
        # Apple's answers: the artist, their albums, and each album's tracks (whether they stream).
        self.artist_albums = [self.collection(1888640227, "Mutiny After Midnight (OG Sequence)"),
                              self.collection(6767688274, "Mutiny After Midnight (Extended Edition)"),
                              self.collection(1888041684, "Passage Du Desir")]
        self.streams = {"1888640227": False, "6767688274": True, "1888041684": True, "42": True}

        def fetch(url, **_):
            self.asked.append(url)
            if "entity=musicArtist" in url:
                return json.dumps({"results": [{"artistName": "Johnny Blue Skies", "artistId": 1680254358}]})
            if "entity=album" in url:
                return json.dumps({"results": [{"wrapperType": "artist"}] + self.artist_albums})
            if "entity=song" in url:
                ids = url.split("id=")[1].split(",")
                return json.dumps({"results": [r for i in ids if i in self.streams for r in (
                    {"wrapperType": "collection", "collectionId": int(i)},
                    {"wrapperType": "track", "collectionId": int(i), "isStreamable": self.streams[i]})]})
            raise AssertionError(url)
        b.fetch = fetch

    def tearDown(self):
        b.fetch, b.time.sleep = self.real

    def page(self, i="1888640227", title="Mutiny After Midnight (OG Sequence)", artist="Johnny Blue Skies"):
        return {"appleMusicID": i, "title": title, "artist": artist, "artworkURL": "https://art/old.jpg", "year": "2026"}

    def test_the_artists_albums_put_an_edition_that_streams_first_only_when_asked(self):
        self.assertEqual(b.album_by_artist("Johnny Blue Skies", "Mutiny After Midnight")["id"], "1888640227")
        self.assertNotIn("streams", b.album_by_artist("Johnny Blue Skies", "Mutiny After Midnight"))
        hit = b.album_by_artist("Johnny Blue Skies", "Mutiny After Midnight", prefer_streaming=True)
        self.assertEqual((hit["id"], hit["streams"]), ("6767688274", True))
        # A single of that name that streams never beats the album, and nothing streaming says so.
        self.artist_albums[1] = self.collection(6767688274, "Mutiny After Midnight - Single")
        hit = b.album_by_artist("Johnny Blue Skies", "Mutiny After Midnight", prefer_streaming=True)
        self.assertEqual((hit["id"], hit["streams"]), ("1888640227", False))

    def test_an_album_apple_only_sells_moves_to_the_edition_it_streams_on_every_page(self):
        year_end, mid_year, other = self.page(), self.page(), self.page("1888041684", "Passage Du Desir")
        seen = {}
        self.assertEqual(b.playable_editions([year_end, mid_year, other], seen, self.NOW, [b.MAX_STREAM_CHECKS]), 2)
        for album in (year_end, mid_year):
            self.assertEqual((album["appleMusicID"], album["title"], album["artist"], album["artworkURL"], album["year"]),
                             ("6767688274", "Mutiny After Midnight (Extended Edition)", "Johnny Blue Skies",
                              "https://art/6767688274/600x600bb.jpg", "2026"))
        self.assertEqual(other["appleMusicID"], "1888041684")
        self.assertEqual(seen["1888640227"]["instead"]["id"], "6767688274")
        self.assertTrue(seen["1888041684"]["streams"])
        # The next run, the same day: nothing is asked again, and the match still moves.
        self.asked.clear()
        again = self.page()
        self.assertEqual(b.playable_editions([again], seen, self.NOW + dt.timedelta(hours=4), [b.MAX_STREAM_CHECKS]), 1)
        self.assertEqual((again["appleMusicID"], self.asked), ("6767688274", []))
        self.assertEqual(list(seen), ["1888640227"])  # what the output no longer holds is forgotten
        # A week on, Apple is asked again: now it streams the OG Sequence too, so that stays.
        self.streams["1888640227"] = True
        later = self.page()
        self.assertEqual(b.playable_editions([later], seen, self.NOW + dt.timedelta(days=7), [b.MAX_STREAM_CHECKS]), 0)
        self.assertEqual(later["appleMusicID"], "1888640227")

    def test_a_record_apple_put_out_again_under_a_new_id_moves_to_it(self):
        self.artist_albums = [self.collection(42, "Highway to Hell", "Star Moles")]
        gone = self.page("6802447505", "Highway to Hell", "Star Moles")  # not in Apple's answer at all
        b.fetch, fetch = (lambda url, **k: json.dumps({"results": [{"artistName": "Star Moles", "artistId": 7}]})
                          if "entity=musicArtist" in url else fetch(url, **k)), b.fetch
        self.assertEqual(b.playable_editions([gone], {}, self.NOW, [b.MAX_STREAM_CHECKS]), 1)
        self.assertEqual((gone["appleMusicID"], gone["title"]), ("42", "Highway to Hell"))

    def test_nothing_moves_when_no_edition_streams_or_only_a_single_or_another_record_does(self):
        for others, streams in (([], False), ([self.collection(5, "Mutiny After Midnight - Single")], True),
                                ([self.collection(5, "Mutiny")], True),
                                ([self.collection(5, "Mutiny After Midnight (Clean)")], False)):
            self.artist_albums = [self.collection(1888640227, "Mutiny After Midnight (OG Sequence)")] + others
            self.streams["5"] = streams
            album, seen = self.page(), {}
            b.playable_editions([album], seen, self.NOW, [b.MAX_STREAM_CHECKS])
            self.assertEqual(album["appleMusicID"], "1888640227", others)
            self.assertIsNone(seen["1888640227"]["instead"])

    def test_the_budget_and_a_throttled_answer_leave_the_rest_for_the_next_run(self):
        album, seen = self.page(), {}
        self.assertEqual(b.playable_editions([album], seen, self.NOW, [0]), 0)
        self.assertEqual((seen, self.asked), ({}, []))
        # Enough to learn it doesn't stream, not enough to look for another edition: that waits.
        self.assertEqual(b.playable_editions([album], seen, self.NOW, [2]), 0)
        self.assertNotIn("instead", seen["1888640227"])
        b.fetch, fetch = (lambda url, **k: (_ for _ in ()).throw(b.FetchError("returned error: 403", 403))
                          if "entity=musicArtist" in url else fetch(url, **k)), b.fetch
        self.assertEqual(b.playable_editions([album], seen, self.NOW, [b.MAX_STREAM_CHECKS]), 0)
        self.assertNotIn("instead", seen["1888640227"])
        b.fetch = fetch
        self.assertEqual(b.playable_editions([album], seen, self.NOW, [b.MAX_STREAM_CHECKS]), 1)
        self.assertEqual(album["appleMusicID"], "6767688274")

    def test_a_look_up_apple_keeps_turning_away_goes_last_and_is_settled_after_three_tries(self):
        stuck, fine = self.page("6826282530", "A Féreg Pusztulása", "Vér"), self.page()
        self.streams["6826282530"] = False
        real = b.fetch
        b.fetch = lambda url, **k: ((_ for _ in ()).throw(b.FetchError("returned error: 403", 403))
                                    if "entity=musicArtist" in url and "V%C3%A9r" in url else real(url, **k))
        seen = {}
        b.playable_editions([stuck, fine], seen, self.NOW, [b.MAX_STREAM_CHECKS])  # Vér's look-up fails: the run stops
        self.assertEqual((seen["6826282530"]["failed"], fine["appleMusicID"]), (1, "1888640227"))
        b.playable_editions([stuck, fine], seen, self.NOW, [b.MAX_STREAM_CHECKS])  # Vér waits: Mutiny goes first
        self.assertEqual((seen["6826282530"]["failed"], fine["appleMusicID"]), (2, "6767688274"))
        b.playable_editions([stuck, self.page()], seen, self.NOW, [b.MAX_STREAM_CHECKS])
        self.assertEqual((seen["6826282530"]["failed"], seen["6826282530"]["instead"]), (3, None))
        self.asked.clear()
        b.playable_editions([stuck, self.page()], seen, self.NOW, [b.MAX_STREAM_CHECKS])
        self.assertEqual(self.asked, [])  # settled until the week is up

    # An edition is the same recording in another package: a live, instrumental or sped-up album of the same name
    # plays something else, so it's never taken, however well it streams.
    def test_what_marks_another_recording(self):
        # Names from Apple's catalog: editions of one record, with nothing marked.
        for name in ("Mutiny After Midnight (OG Sequence)", "Mutiny After Midnight (Extended Edition)", "Blue (Deluxe)",
                     "Blue [2026 Remaster]", "Blue - EP", "(What's the Story) Morning Glory?", "Live Through This",
                     "Sessions", "Blue (Spatial Audio)", "Coloring Book (10 Year Anniversary Edition)",
                     "Highway 61 Revisited (2010 Mono Version)", "Acid Rap (10th Anniversary) [Complete Edition]",
                     "Dylan (1973) [Remastered]", "Holy (feat. Chance the Rapper) - Single"):
            self.assertEqual(b.recordings(name), set(), name)
        for name, marks in (("Blue (Live)", {"live"}), ("Blue (Live at the Roundhouse) [Deluxe]", {"live"}),
                            ("No Validation (Instrumentals)", {"instrumental"}), ("Blue (Sped Up)", {"speed"}),
                            ("Blue (Slowed + Reverb)", {"speed"}), ("Blue (The Remixes)", {"remix"}),
                            ("DJ - Kicks: Djrum (DJ Mix)", {"mix"}), ("Fabric Presents Djrum (Mixed)", {"mix"}), ("Blue [Acoustic]", {"acoustic"}),
                            ("Blue (Demos)", {"demo"}), ("Black Girl (Alternate Version) - Single", {"demo"}),
                            ("Blue (Track by Track Commentary)", {"spoken"}),
                            ("Blue (Original Motion Picture Soundtrack)", {"soundtrack"}), ("STAR LINE (Clean)", {"clean"}),
                            ("Triplicate (Sampler)", {"excerpt"}),
                            ("The Rolling Thunder Revue: The 1976 Live Recordings (Volume 2)", {"part 2"}),
                            ("Fragments - Time Out of Mind Sessions (1996-1997): The Bootleg Series, Vol. 17 (Deluxe Edition)",
                             {"part 17"}), ("I Wander (IV + V) - Single", {"part iv+v"})):
            self.assertEqual(b.recordings(name), marks, name)
        # The plain record and its deluxe edition of one volume are one record; two volumes aren't.
        self.assertEqual(b.recordings("Fragments - Time Out of Mind Sessions (1996-1997): The Bootleg Series, Vol. 17"),
                         {"part 17"})
        self.assertNotEqual(b.recordings("The 1976 Live Recordings (Volume 1)"), b.recordings("The 1976 Live Recordings (Volume 3)"))

    def test_a_live_or_sped_up_album_is_never_taken_for_the_record(self):
        self.artist_albums = [self.collection(1888640227, "Mutiny After Midnight (OG Sequence)"),
                              self.collection(11, "Mutiny After Midnight (Live)"),
                              self.collection(12, "Mutiny After Midnight (Sped Up)")]
        self.streams.update({"11": True, "12": True})
        album, seen = self.page(), {}
        self.assertEqual(b.playable_editions([album], seen, self.NOW, [b.MAX_STREAM_CHECKS]), 0)
        self.assertEqual(album["appleMusicID"], "1888640227")
        self.assertIsNone(seen["1888640227"]["instead"])
        # An edition of the same recording that streams is taken, though "(Live)" is the shorter name.
        self.artist_albums.append(self.collection(13, "Mutiny After Midnight (Deluxe Edition)"))
        self.streams["13"] = True
        album, seen = self.page(), {}
        self.assertEqual(b.playable_editions([album], seen, self.NOW, [b.MAX_STREAM_CHECKS]), 1)
        self.assertEqual((album["appleMusicID"], album["title"]), ("13", "Mutiny After Midnight (Deluxe Edition)"))

    def test_a_live_album_never_moves_to_the_studio_record(self):
        self.artist_albums = [self.collection(21, "Highway to Hell (Live in Paris)", "Star Moles"),
                              self.collection(22, "Highway to Hell", "Star Moles")]
        self.streams.update({"21": False, "22": True})
        b.fetch, fetch = (lambda url, **k: json.dumps({"results": [{"artistName": "Star Moles", "artistId": 7}]})
                          if "entity=musicArtist" in url else fetch(url, **k)), b.fetch
        album = self.page("21", "Highway to Hell (Live in Paris)", "Star Moles")
        self.assertEqual(b.playable_editions([album], {}, self.NOW, [b.MAX_STREAM_CHECKS]), 0)
        self.assertEqual(album["appleMusicID"], "21")

    # The week's re-asking mustn't put an edition that doesn't stream back on the page while the look for another
    # edition waits for a run with budget left.
    def test_a_move_stands_until_a_fresh_look_settles_it(self):
        seen = {}
        self.assertEqual(b.playable_editions([self.page()], seen, self.NOW, [b.MAX_STREAM_CHECKS]), 1)
        week = self.NOW + dt.timedelta(days=7)
        # A week on, the run's budget covers only the re-asking: the move stands.
        album = self.page()
        self.assertEqual(b.playable_editions([album], seen, week, [1]), 1)
        self.assertEqual(album["appleMusicID"], "6767688274")
        self.assertNotIn("instead", seen["1888640227"])
        self.assertEqual(seen["1888640227"]["was"]["id"], "6767688274")
        # The next run looks again and settles it.
        album = self.page()
        self.assertEqual(b.playable_editions([album], seen, week, [b.MAX_STREAM_CHECKS]), 1)
        self.assertEqual((album["appleMusicID"], seen["1888640227"]["instead"]["id"]), ("6767688274", "6767688274"))
        self.assertNotIn("was", seen["1888640227"])
        # Two weeks on, the Extended Edition is gone and the look finds nothing: the album stays where it is.
        self.artist_albums.pop(1)
        album = self.page()
        self.assertEqual(b.playable_editions([album], seen, week + dt.timedelta(days=7), [b.MAX_STREAM_CHECKS]), 0)
        self.assertEqual(album["appleMusicID"], "1888640227")
        self.assertIsNone(seen["1888640227"]["instead"])

    def test_a_move_stands_when_apple_keeps_turning_the_look_away(self):
        seen = {}
        b.playable_editions([self.page()], seen, self.NOW, [b.MAX_STREAM_CHECKS])
        real = b.fetch
        b.fetch = lambda url, **k: ((_ for _ in ()).throw(b.FetchError("returned error: 403", 403))
                                    if "entity=musicArtist" in url else real(url, **k))
        week = self.NOW + dt.timedelta(days=7)
        for _ in range(3):
            album = self.page()
            self.assertEqual(b.playable_editions([album], seen, week, [b.MAX_STREAM_CHECKS]), 1)
        self.assertEqual((seen["1888640227"]["failed"], seen["1888640227"]["instead"]["id"]), (3, "6767688274"))

    def test_a_throttled_streaming_check_asks_nothing_more_this_run(self):
        today = self.NOW.strftime("%Y-%m-%d")
        seen = {"1888640227": {"streams": False, "at": today}}  # known not to stream, another edition not looked for yet
        real = b.fetch
        b.fetch = lambda url, **k: ((_ for _ in ()).throw(b.FetchError("returned error: 403", 403))
                                    if "entity=song" in url else real(url, **k))
        other = self.page("1888041684", "Passage Du Desir")
        self.assertEqual(b.playable_editions([self.page(), other], seen, self.NOW, [b.MAX_STREAM_CHECKS]), 0)
        self.assertFalse([url for url in self.asked if "entity=musicArtist" in url])
        self.assertNotIn("instead", seen["1888640227"])



class AppleMusicOnlyTests(unittest.TestCase):
    """Djrum's DJ-Kicks: the store sells a 64-song edition (the mix and its tracks unmixed) that Apple Music doesn't
    stream, and Apple Music has "(DJ Mix)" (33 songs) and a six-song EP it doesn't sell, which the store lists no
    songs for. Apple's answers below are as they came on Dec 12 2026, cut down."""
    NOW = dt.datetime(2026, 12, 12, 18, tzinfo=dt.timezone.utc)

    @staticmethod
    def collection(i, name, tracks, price=None, released="2026-10-16T07:00:00Z", artist="Djrum"):
        return {"wrapperType": "collection", "collectionId": i, "collectionName": name, "artistName": artist,
                "artworkUrl100": f"https://art/{i}/100x100bb.jpg", "releaseDate": released, "trackCount": tracks,
                "primaryGenreName": "Electronic", **({"collectionPrice": price} if price is not None else {})}

    def setUp(self):
        self.real = b.fetch, b.time.sleep
        b.time.sleep = lambda _: None
        self.sold = self.collection(6799998932, "DJ - Kicks: Djrum", 64, price=23.99)
        self.mix = self.collection(6799949835, "DJ - Kicks: Djrum (DJ Mix)", 33)
        self.ep = self.collection(6799974482, "DJ - Kicks: Djrum - EP", 6)
        self.albums = [self.sold, self.mix, self.ep]
        # The store's songs: only the edition it sells, 33 of them mixed, none streaming.
        self.songs = {6799998932: [("Turning (Mixed)", False)] * 32 + [("Psychic Video (DJ - Kicks) [Mixed]", False)]
                      + [("Turning", False)] * 31}
        self.asked = []

        def fetch(url, **_):
            self.asked.append(url)
            if "entity=musicArtist" in url:
                return json.dumps({"results": [{"artistName": "Djrum", "artistId": 457834696}]})
            if "entity=album" in url:
                return json.dumps({"results": [{"wrapperType": "artist"}] + self.albums})
            if "entity=song" in url:
                ids = url.split("id=")[1].split(",")
                return json.dumps({"results": [r for a in self.albums if str(a["collectionId"]) in ids for r in
                                               [a] + [{"wrapperType": "track", "collectionId": a["collectionId"], "trackName": n,
                                                       "isStreamable": s} for n, s in self.songs.get(a["collectionId"], [])]]})
            raise AssertionError(url)
        b.fetch = fetch

    def tearDown(self):
        b.fetch, b.time.sleep = self.real

    def page(self, i="6799998932", title="DJ - Kicks: Djrum"):
        return {"appleMusicID": i, "title": title, "artist": "Djrum", "artworkURL": "https://art/old.jpg", "year": "2026"}

    def test_an_edition_apple_music_has_but_the_store_doesnt_sell_streams(self):
        tracks = b.album_tracks([6799998932, 6799949835, 6799974482, 1], self.NOW)
        self.assertEqual(tracks["6799998932"], {"streams": False, "mixed": 33})
        self.assertEqual(tracks["6799949835"], {"streams": True, "mixed": 0})
        self.assertEqual(tracks["6799974482"]["streams"], True)
        self.assertEqual(tracks["1"]["streams"], False)  # not there at all
        # Not out yet, or on sale with no songs listed: not taken to stream.
        self.mix["releaseDate"] = "2027-01-09T08:00:00Z"
        self.ep["collectionPrice"] = 5.99
        tracks = b.album_tracks([6799949835, 6799974482], self.NOW)
        self.assertEqual((tracks["6799949835"]["streams"], tracks["6799974482"]["streams"]), (False, False))

    def test_the_dj_mix_stands_for_the_edition_that_holds_it_and_the_ep_never_does(self):
        year_end, mid_year, seen = self.page(), self.page(), {}
        self.assertEqual(b.playable_editions([year_end, mid_year], seen, self.NOW, [b.MAX_STREAM_CHECKS]), 2)
        for album in (year_end, mid_year):
            self.assertEqual((album["appleMusicID"], album["title"]), ("6799949835", "DJ - Kicks: Djrum (DJ Mix)"))
        self.assertEqual(seen["6799998932"]["mixed"], 33)
        # Without the DJ mix, the EP alone doesn't stand for the album.
        self.albums.remove(self.mix)
        album, seen = self.page(), {}
        self.assertEqual(b.playable_editions([album], seen, self.NOW, [b.MAX_STREAM_CHECKS]), 0)
        self.assertEqual(album["appleMusicID"], "6799998932")

    def test_a_dj_mix_doesnt_stand_for_a_record_that_doesnt_hold_it(self):
        # The edition on sale has no mixed tracks: its "(DJ Mix)" is another recording.
        self.songs[6799998932] = [("Turning", False)] * 64
        album = self.page()
        self.assertEqual(b.playable_editions([album], {}, self.NOW, [b.MAX_STREAM_CHECKS]), 0)
        # Or it holds a mix of another length.
        self.songs[6799998932] = [("Turning (Mixed)", False)] * 20 + [("Turning", False)] * 44
        album = self.page()
        self.assertEqual(b.playable_editions([album], {}, self.NOW, [b.MAX_STREAM_CHECKS]), 0)
        self.assertEqual(album["appleMusicID"], "6799998932")

    def test_an_album_apple_music_has_but_doesnt_sell_stays_and_isnt_looked_past(self):
        album, seen = self.page("6799949835", "DJ - Kicks: Djrum (DJ Mix)"), {}
        self.assertEqual(b.playable_editions([album], seen, self.NOW, [b.MAX_STREAM_CHECKS]), 0)
        self.assertTrue(seen["6799949835"]["streams"])
        self.assertFalse(any("entity=musicArtist" in url for url in self.asked))

    def test_an_ep_can_stand_for_an_ep(self):
        self.albums = [self.collection(5, "Blue - EP", 6, price=5.99), self.collection(6, "Blue (Deluxe) - EP", 8)]
        self.songs = {5: [("Blue", False)] * 6}
        album = self.page("5", "Blue - EP")
        self.assertEqual(b.playable_editions([album], {}, self.NOW, [b.MAX_STREAM_CHECKS]), 1)
        self.assertEqual(album["appleMusicID"], "6")

    def test_what_was_found_under_the_old_rules_is_asked_again(self):
        seen = {"6799998932": {"streams": False, "at": "2026-12-12", "instead": None}}
        album = self.page()
        self.assertEqual(b.playable_editions([album], seen, self.NOW, [b.MAX_STREAM_CHECKS]), 1)
        self.assertEqual((album["appleMusicID"], seen["6799998932"]["v"]), ("6799949835", b.STREAM_RULES))


class CreditTests(unittest.TestCase):
    """Dec 12 2026 Best of the Year audit: records Apple Music has that the look-up missed, because Apple credits them
    another way or its search doesn't find them."""

    def test_one_credit_written_two_ways(self):
        self.assertTrue(b.same_credit("Florence and the Machine", "Florence + the Machine"))
        self.assertTrue(b.same_credit("The Messthetics and James Brandon Lewis", "The Messthetics & James Brandon Lewis"))
        self.assertTrue(b.same_credit("Melvins, Napalm Death", "Melvins & Napalm Death"))
        self.assertFalse(b.same_credit("Robert Plant", "Robert Plant with Suzi Dian"))
        self.assertFalse(b.same_credit("The The", "The"))
        self.assertEqual(b.credit_names("Kieran Hebden + William Tyler"), ["Kieran Hebden", "William Tyler"])
        self.assertEqual(b.credit_names("Robert Plant with Suzi Dian"), ["Robert Plant", "Suzi Dian"])
        self.assertTrue(b.shares_lead("Denzel Curry & Kenny Beats", "Denzel Curry & Kenneth Blume"))
        self.assertFalse(b.shares_lead("Kenny Beats", "Denzel Curry & Kenneth Blume"))  # the list's lead isn't on it

    def lookup(self, answers, artist, title):
        asked = []

        def fetch(url, timeout=30, accept=None):
            asked.append(url)
            return json.dumps(next((v for k, v in answers.items() if k in url), {"results": []})).encode()
        real = b.fetch, b.time.sleep
        b.fetch, b.time.sleep = fetch, (lambda s: None)
        try:
            return b.apple_lookup(artist, title, {}), asked
        finally:
            b.fetch, b.time.sleep = real

    def test_a_credit_with_and_finds_apples_plus(self):
        answers = {"term=Florence+and+the+Machine+Everybody+Scream": {"results": [
            {"collectionName": "Everybody Scream", "collectionId": 1833586446, "artistName": "Florence + the Machine",
             "releaseDate": "2025-10-31T07:00:00Z", "primaryGenreName": "Alternative", "artworkUrl100": "https://x/100x100bb.jpg"}]}}
        found, _ = self.lookup(answers, "Florence and the Machine", "Everybody Scream")
        self.assertEqual(found["id"], "1833586446")

    def test_a_duo_is_found_on_its_first_named_artists_page(self):
        """Denzel Curry & Kenneth Blume's "ii": Apple credits Kenneth Blume as Kenny Beats, and its search finds
        nothing under either name. Denzel Curry's own albums have it."""
        ii = {"wrapperType": "collection", "collectionName": "ii", "collectionId": 6788465743, "artistName": "Denzel Curry & Kenny Beats",
              "releaseDate": "2026-08-21T07:00:00Z", "primaryGenreName": "Hip-Hop/Rap", "artworkUrl100": "https://x/100x100bb.jpg"}
        answers = {
            "entity=musicArtist&limit=5&term=Denzel+Curry+%26+Kenneth+Blume": {"results": [{"artistName": "Denzel Curry", "artistId": 1}]},
            "entity=musicArtist&limit=5&term=Denzel+Curry": {"results": [{"artistName": "Denzel Curry", "artistId": 1}]},
            "lookup?id=1": {"results": [{"wrapperType": "artist"}, ii,
                                        {"wrapperType": "collection", "collectionName": "ii - Single", "collectionId": 5,
                                         "artistName": "Denzel Curry"}]},
        }
        found, asked = self.lookup(answers, "Denzel Curry & Kenneth Blume", "II")
        self.assertEqual((found["id"], found["album"], found["artist"]), ("6788465743", "ii", "Denzel Curry & Kenny Beats"))
        # Not when Apple's credit leaves out the list's first-named artist: someone else's record of that name.
        ii["artistName"] = "Kenny Beats & Someone"
        found, _ = self.lookup(answers, "Denzel Curry & Kenneth Blume", "II")
        self.assertIsNone(found)

    def test_an_artist_sharing_the_first_name_of_one_act_is_someone_else(self):
        """The albums of an artist called Belle aren't Belle and Sebastian's, however a title matches: Apple's credit
        has to name someone else too, unless the list named the others as guests ("Robert Plant with Suzi Dian")."""
        self.assertTrue(b.duo_credit("Denzel Curry & Kenny Beats", "Denzel Curry & Kenneth Blume"))
        self.assertTrue(b.duo_credit("Robert Plant", "Robert Plant with Suzi Dian"))
        self.assertTrue(b.duo_credit("Abel, Sef & IJSLAND", "Abel & Sef"))
        self.assertFalse(b.duo_credit("Belle", "Belle and Sebastian"))
        self.assertFalse(b.duo_credit("Earth", "Earth, Wind & Fire"))
        self.assertFalse(b.duo_credit("Kenny Beats", "Denzel Curry & Kenneth Blume"))
        live = {"wrapperType": "collection", "collectionName": "Live at the Barrowlands", "collectionId": 99, "artistName": "Belle",
                "releaseDate": "2011-01-01T00:00:00Z", "primaryGenreName": "Pop", "artworkUrl100": "https://x/100x100bb.jpg"}
        answers = {"entity=musicArtist": {"results": [{"artistName": "Belle", "artistId": 7}]},
                   "lookup?id=7": {"results": [{"wrapperType": "artist"}, live]}}
        found, _ = self.lookup(answers, "Belle and Sebastian", "Live at the Barrowlands")
        self.assertIsNone(found)
        grace = {**live, "collectionName": "Saving Grace", "artistName": "Robert Plant", "releaseDate": "2025-09-26T07:00:00Z"}
        answers = {"entity=musicArtist": {"results": [{"artistName": "Robert Plant", "artistId": 7}]},
                   "lookup?id=7": {"results": [{"wrapperType": "artist"}, grace]}}
        found, _ = self.lookup(answers, "Robert Plant with Suzi Dian", "Saving Grace")
        self.assertEqual((found["id"], found["artist"]), ("99", "Robert Plant"))

    def test_a_guest_apple_names_in_the_title_makes_the_leads_own_credit_the_duos(self):
        """Apple credits "The Bug & YL Hooi"'s "Ladybug 5" to The Bug alone and names the guest in the title, "Ladybug 5
        (feat. YL Hooi) - EP": that's the record. A lead's own record with no guest of the list's in its title still
        isn't, and nor is a stranger's with someone else as the guest."""
        self.assertTrue(b.duo_credit("The Bug", "The Bug & YL Hooi", "Ladybug 5 (feat. YL Hooi) - EP"))
        self.assertTrue(b.duo_credit("The Bug", "The Bug & YL Hooi", "Ladybug 5 [Featuring YL Hooi]"))
        self.assertTrue(b.duo_credit("Robert Plant", "Robert Plant & Suzi Dian", "Saving Grace (with Suzi Dian)"))
        self.assertFalse(b.duo_credit("The Bug", "The Bug & YL Hooi", "Ladybug 5 - EP"))
        self.assertFalse(b.duo_credit("The Bug", "The Bug & YL Hooi", "Ladybug 4 (feat. Hollie Cook) - EP"))
        self.assertFalse(b.duo_credit("Belle", "Belle and Sebastian", "Live at the Barrowlands (feat. Stuart Murdoch)"))
        self.assertFalse(b.duo_credit("YL Hooi", "The Bug & YL Hooi", "Ladybug 5 (feat. YL Hooi) - EP"))
        five = {"wrapperType": "collection", "collectionName": "Ladybug 5 (feat. YL Hooi) - EP", "collectionId": 6839629590,
                "artistName": "The Bug", "releaseDate": "2026-12-04T08:00:00Z", "primaryGenreName": "Electronic",
                "artworkUrl100": "https://x/100x100bb.jpg"}
        four = {**five, "collectionName": "Ladybug 4 - EP", "collectionId": 6836279326, "artistName": "The Bug & Hollie Cook"}
        answers = {"entity=musicArtist": {"results": [{"artistName": "The Bug", "artistId": 5782613}]},
                   "lookup?id=5782613": {"results": [{"wrapperType": "artist"}, four, five]}}
        found, _ = self.lookup(answers, "The Bug & YL Hooi", "Ladybug 5")
        self.assertEqual((found["id"], found["artist"]), ("6839629590", "The Bug"))
        answers["lookup?id=5782613"]["results"][2] = {**five, "collectionName": "Ladybug 5 - EP"}
        found, _ = self.lookup(answers, "The Bug & YL Hooi", "Ladybug 5")
        self.assertIsNone(found)

    def test_a_single_artist_is_not_looked_for_name_by_name(self):
        answers = {"entity=musicArtist": {"results": [{"artistName": "Suede", "artistId": 1}]},
                   "lookup?id=1": {"results": [{"wrapperType": "artist"}]}}
        found, asked = self.lookup(answers, "Suede", "Antidepressants")
        self.assertIsNone(found)
        self.assertEqual(sum("entity=musicArtist" in url for url in asked), 1)


class CleanEditionTests(unittest.TestCase):
    """Dec 12 2026 Best of the Year audit: 61 albums on the pages were matched to Apple's clean edition (the swearing
    taken out), Olivia Rodrigo's #3 among them. The record as made, the explicit edition, is taken instead."""
    NOW = dt.datetime(2026, 12, 12, 21, tzinfo=dt.timezone.utc)

    @staticmethod
    def collection(i, name, explicitness="explicit", artist="Olivia Rodrigo"):
        return {"wrapperType": "collection", "collectionId": i, "collectionName": name, "artistName": artist,
                "artistId": 979458609, "collectionExplicitness": explicitness, "artworkUrl100": f"https://art/{i}/100x100bb.jpg",
                "releaseDate": "2026-06-12T07:00:00Z", "primaryGenreName": "Pop", "trackCount": 13}

    def setUp(self):
        self.real = b.fetch, b.time.sleep
        b.time.sleep = lambda _: None
        self.asked = []
        self.albums = [self.collection(6779097512, "you seem pretty sad for a girl so in love", "cleaned"),
                       self.collection(6779846974, "you seem pretty sad for a girl so in love (with a bonus track)"),
                       self.collection(1889992111, "you seem pretty sad for a girl so in love"),
                       self.collection(5, "you seem pretty sad for a girl so in love - Single")]
        self.streams = {6779097512: True, 6779846974: True, 1889992111: True, 5: True}

        def fetch(url, **_):
            self.asked.append(url)
            if "entity=song" in url:
                ids = url.split("id=")[1].split(",")
                return json.dumps({"results": [r for a in self.albums if str(a["collectionId"]) in ids for r in
                                               [a, {"wrapperType": "track", "collectionId": a["collectionId"],
                                                    "isStreamable": self.streams[a["collectionId"]]}]]})
            if "lookup?id=979458609&entity=album" in url:
                return json.dumps({"results": [{"wrapperType": "artist"}] + self.albums})
            raise AssertionError(url)
        b.fetch = fetch

    def tearDown(self):
        b.fetch, b.time.sleep = self.real

    def page(self, i="6779097512", title="you seem pretty sad for a girl so in love"):
        return {"appleMusicID": i, "title": title, "artist": "Olivia Rodrigo", "artworkURL": "https://art/old.jpg", "year": "2026"}

    def test_the_store_says_which_edition_is_clean(self):
        tracks = b.album_tracks([6779097512, 1889992111], self.NOW)
        self.assertEqual(tracks["6779097512"], {"streams": True, "mixed": 0, "cleaned": True, "artistId": 979458609,
                                                "trackCount": 13})
        self.assertEqual(tracks["1889992111"], {"streams": True, "mixed": 0})

    def test_a_clean_match_moves_to_the_plain_explicit_edition_on_every_page(self):
        year_end, mid_year, seen, budget = self.page(), self.page(), {}, [b.MAX_STREAM_CHECKS]
        self.assertEqual(b.playable_editions([year_end, mid_year], seen, self.NOW, budget), 2)
        for album in (year_end, mid_year):
            self.assertEqual((album["appleMusicID"], album["title"], album["artworkURL"]),
                             ("1889992111", "you seem pretty sad for a girl so in love", "https://art/1889992111/600x600bb.jpg"))
        self.assertEqual(budget, [b.MAX_STREAM_CHECKS - 3])  # the check, the artist's albums, which of those stream
        self.assertFalse(any("entity=musicArtist" in url for url in self.asked))  # no search: Apple named the artist
        # The next run, the same day: nothing is asked again, and the match still moves.
        self.asked.clear()
        again = self.page()
        self.assertEqual(b.playable_editions([again], seen, self.NOW + dt.timedelta(hours=4), [b.MAX_STREAM_CHECKS]), 1)
        self.assertEqual((again["appleMusicID"], self.asked), ("1889992111", []))
        # A week on, the clean edition is asked again: the explicit one stands while the run has no budget left to look.
        later = self.page()
        self.assertEqual(b.playable_editions([later], seen, self.NOW + dt.timedelta(days=7), [1]), 1)
        self.assertEqual((later["appleMusicID"], seen["6779097512"]["was"]["id"]), ("1889992111", "1889992111"))

    def test_of_two_explicit_editions_with_one_name_the_one_with_the_clean_ones_songs(self):
        """SZA's "SOS Deluxe: LANA": a 38-song edition and a 42-song one, and the clean edition has 42."""
        self.albums = [self.collection(1796270264, "SOS Deluxe: LANA", "cleaned", "SZA"),
                       self.collection(1786643044, "SOS Deluxe: LANA", artist="SZA"), self.collection(1794644675, "SOS Deluxe: LANA", artist="SZA")]
        self.albums[0]["trackCount"], self.albums[1]["trackCount"], self.albums[2]["trackCount"] = 42, 38, 42
        self.streams = {1796270264: True, 1786643044: True, 1794644675: True}
        album = self.page("1796270264", "SOS Deluxe: LANA")
        self.assertEqual(b.playable_editions([album], {}, self.NOW, [b.MAX_STREAM_CHECKS]), 1)
        self.assertEqual(album["appleMusicID"], "1794644675")

    def test_an_explicit_match_or_a_record_with_no_explicit_edition_stays(self):
        album = self.page("1889992111")
        self.assertEqual(b.playable_editions([album], {}, self.NOW, [b.MAX_STREAM_CHECKS]), 0)
        self.assertEqual(album["appleMusicID"], "1889992111")
        # Only a single, or only an explicit edition that doesn't stream: the clean one stays.
        self.albums = [self.albums[0], self.albums[3], self.collection(7, "you seem pretty sad for a girl so in love")]
        self.streams[7] = False
        album, seen = self.page(), {}
        self.assertEqual(b.playable_editions([album], seen, self.NOW, [b.MAX_STREAM_CHECKS]), 0)
        self.assertEqual((album["appleMusicID"], seen["6779097512"]["instead"]), ("6779097512", None))

    def test_a_clean_edition_named_so_moves_to_the_record_as_made(self):
        self.albums[0] = self.collection(6779097512, "you seem pretty sad for a girl so in love (Clean)", "cleaned")
        album = self.page(title="you seem pretty sad for a girl so in love (Clean)")
        self.assertEqual(b.playable_editions([album], {}, self.NOW, [b.MAX_STREAM_CHECKS]), 1)
        self.assertEqual(album["appleMusicID"], "1889992111")

    def test_search_and_the_artists_albums_put_the_explicit_edition_first(self):
        clean, explicit = self.albums[0], self.albums[2]

        def fetch(url, **_):
            if "entity=musicArtist" in url:
                return json.dumps({"results": [{"artistName": "Olivia Rodrigo", "artistId": 979458609}]})
            if "lookup?id=" in url:
                return json.dumps({"results": [clean, explicit]})
            return json.dumps({"results": [clean, explicit]})
        b.fetch = fetch
        self.assertEqual(b.apple_lookup("Olivia Rodrigo", "you seem pretty sad for a girl so in love", {})["id"], "1889992111")
        self.assertEqual(b.album_by_artist("Olivia Rodrigo", "you seem pretty sad for a girl so in love")["id"], "1889992111")
