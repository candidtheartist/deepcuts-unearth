import datetime as dt
import json
import os
import tempfile
import types
import unittest
import unittest.mock

import build_feed as feed
import build_lists as b


class PointsTests(unittest.TestCase):
    def test_album_of_the_years_points(self):
        self.assertEqual([b.points(r, 50) for r in (1, 2, 3, 4, 10, 11, 25, 26, 50)], [10, 8, 6, 5, 5, 3, 3, 1, 1])
        # A list in no particular order: by how long it is.
        self.assertEqual([b.points(None, n) for n in (10, 11, 25, 26)], [5, 3, 3, 1])


class EntryTests(unittest.TestCase):
    def test_the_ways_publications_write_an_entry(self):
        self.assertEqual(b.entry("12. Geese – Getting Killed"), (12, "Geese", "Getting Killed"))
        self.assertEqual(b.entry("Perfume Genius: Glory"), (None, "Perfume Genius", "Glory"))
        self.assertEqual(b.entry("Bon Iver, ‘Sable, Fable’"), (None, "Bon Iver", "Sable, Fable"))
        self.assertEqual(b.entry("#3 Rosalía — Lux (Columbia)"), (3, "Rosalía", "Lux"))
        self.assertEqual(b.entry("Dawn Richard: Creole Culture [Merge]"), (None, "Dawn Richard", "Creole Culture"))
        self.assertEqual(b.entry("Bruno Mars, The Romantic"), (None, "Bruno Mars", "The Romantic"))
        self.assertEqual(b.entry("‘Westside Trapped’ – heavensouls"), (None, "heavensouls", "Westside Trapped"))

    def test_a_dollar_sign_reads_as_an_s(self):
        self.assertEqual(feed.key("Slayyyter", "WOR$T GIRL IN AMERICA"), feed.key("Slayyyter", "Worst Girl in America"))

    def test_a_lists_heading_is_not_an_entry(self):
        self.assertFalse(b.plausible("The 20 best albums of 2026, ranked", "Dazed"))
        self.assertTrue(b.plausible("Best Coast", "Always Tomorrow"))

    def test_labels_and_prose_are_not_entries(self):
        for text in ("Produced By: DJ Toomp", "Listen/Buy: Bandcamp", "Featuring: Quavo", "A year of great records"):
            self.assertIsNone(b.entry(text), text)


class PageTests(unittest.TestCase):
    PITCHFORK = """<nav><h2>Menu: Reviews</h2></nav>
        <div role="heading" aria-level="3">3.</div><h2>Bassvictim: <em>Forever</em></h2><p>…</p>
        <div role="heading" aria-level="3">2.</div><h2>Dijon: <em>Baby</em></h2><p>…</p>
        <div role="heading" aria-level="3">1.</div><h2>Los Thuthanaka: <em>Los Thuthanaka</em></h2>
        <strong>Listen/Buy:</strong> <strong>Listen/Buy:</strong>"""

    def test_a_rank_just_before_each_heading(self):
        self.assertEqual(b.list_entries(self.PITCHFORK),
                         [(3, "Bassvictim", "Forever"), (2, "Dijon", "Baby"), (1, "Los Thuthanaka", "Los Thuthanaka")])

    def test_numbers_that_repeat_are_not_places(self):
        page = "".join(f"<span>7</span><h3>Artist {i} – Album {i}</h3>" for i in range(6))
        self.assertTrue(all(rank is None for rank, _, _ in b.list_entries(page)))

    def test_the_kind_of_element_that_reads_most_like_entries_wins(self):
        page = "<h2>Our favourites</h2>" + "".join(f"<h3>{i}. Artist {i} – Album {i}</h3>" for i in range(1, 8))
        found = b.list_entries(page)
        self.assertEqual(len(found), 7)
        self.assertEqual(found[0], (1, "Artist 1", "Album 1"))


class MergeTests(unittest.TestCase):
    INDEX = [(1, "Geese", "Getting Killed"), (2, "Rosalía", "Lux"), (3, "Blood Orange", "Essex Honey"), (4, "Dijon", "Baby")]

    def test_the_pages_places_stand_when_they_match_the_index(self):
        page = [(1, "Geese", "Getting Killed"), (2, "Rosalía", "Lux"), (3, "Blood Orange", "Essex Honey")]
        self.assertEqual(b.merged(page, self.INDEX), self.INDEX)  # and Dijon, whom the page didn't give, comes from the index

    def test_numbers_on_the_page_that_were_not_places_give_way_to_the_index(self):
        page = [(60, "Geese", "Getting Killed"), (58, "Rosalía", "LUX"), (56, "Blood Orange", "Essex Honey")]
        self.assertEqual([r for r, _, _ in b.merged(page, self.INDEX)], [1, 2, 3, 4])

    def test_a_page_line_split_in_the_wrong_place_takes_the_indexs_names(self):
        # The Line of Best Fit's "URGH by Mandy, Indiana", Louder Than War's "Sunn 0)))" with a zero, Complex's
        # "& Alchemist" and "And" for "&": each is the index's album, not a second one under a name no one else uses.
        index = self.INDEX + [(6, "Mandy, Indiana", "Urgh"), (7, "Sunn O)))", "Sunn O)))"),
                              (8, "Erykah Badu & The Alchemist", "Before the World Blows"),
                              (10, "Evil Blizzard", "Death Songs & Lullabies")]
        page = self.INDEX + [(6, "URGH by Mandy", "Indiana"), (7, "Sunn 0)))", "Sunn 0)))"),
                             (8, "Erykah Badu & Alchemist", "Before the World Blows"),
                             (10, "Evil Blizzard", "Death Songs And Lullabies")]
        self.assertEqual(b.merged(page, index), index)

    def test_a_page_line_with_two_possible_twins_is_left_as_it_is(self):
        index = self.INDEX + [(5, "Indiana", "Mandy"), (6, "Mandy", "Indiana")]
        page = self.INDEX + [(6, "Mandy Indiana", "")]
        self.assertIn((6, "Mandy Indiana", ""), b.merged(page, index))
        self.assertTrue(b.same_words((1, "Rosalía", "Lux"), (1, "Rosalia", "LUX")))
        self.assertFalse(b.same_words((1, "Sunn O)))", "Life Metal"), (1, "Sunn O)))", "Pyroclasts")))

    def test_the_index_giving_a_page_lines_record_another_credit_is_not_a_second_album(self):
        # The Nation's page reads "Ted Hearne – Farming", the index has the full credit; Louder Than War's page misspells
        # Charli XCX. Each is the page line's record: kept aside as its other name, not added as another album. Two
        # records that only share a title are both kept.
        index = self.INDEX + [(None, "Ted Hearne / The Crossing / Donald Nally", "Farming"), (99, "Charli XCX", "Music, Fashion, Film"),
                              (None, "Bartees Strange", "Horror")]
        page = self.INDEX + [(None, "Ted Hearne", "Farming"), (99, "Charlie XCX", "Music Fashion Film"), (14, "Mekons", "Horror")]
        alternates = {}
        got = b.merged(page, index, alternates)
        self.assertEqual(sorted(got, key=str), sorted(page + [(None, "Bartees Strange", "Horror")], key=str))
        self.assertEqual(alternates, {("Ted Hearne", "Farming"): ("Ted Hearne / The Crossing / Donald Nally", "Farming"),
                                      ("Charlie XCX", "Music Fashion Film"): ("Charli XCX", "Music, Fashion, Film")})

    def test_a_page_line_read_without_its_place_takes_the_index_rows(self):
        # TIME's page reads "1.Wendy Eisenberg" with no place; the index has Wendy Eisenberg at #1. Folding the index's
        # row into the line keeps the #1. BrooklynVegan's "Geese- Getting Killed / Cameron Winter" line keeps #3 the same way.
        index = self.INDEX + [(1, "Wendy Eisenberg", "Wendy Eisenberg")]
        page = self.INDEX + [(None, "1.Wendy Eisenberg", "Wendy Eisenberg")]
        got = b.merged(page, index, {})
        self.assertIn((1, "1.Wendy Eisenberg", "Wendy Eisenberg"), got)

    def test_a_page_line_the_index_gives_under_its_own_name_is_not_another_rows_record(self):
        # The index lists both, so they're two records: "The Men" and "Men I Trust" each with an album called "II".
        index = self.INDEX + [(None, "The Men", "II"), (None, "Men I Trust", "II")]
        page = self.INDEX + [(None, "The Men", "II")]
        self.assertIn((None, "Men I Trust", "II"), b.merged(page, index, {}))

    def test_a_record_one_list_gives_two_ways_counts_under_the_name_another_list_uses(self):
        # Glide's page says "Slow Motion Cowboy", its index row and one other list "Slow Motion Cowboys": both lists
        # count under the name the other list uses, not one each.
        other = {"id": "other", "entries": [(None, "Slow Motion Cowboys", "Wolf of St. Elmo")] + [(None, f"A{i}", f"B{i}") for i in range(5)]}
        glide = {"id": "glide", "from": "page", "entries": [(None, "Slow Motion Cowboy", "Wolf of St. Elmo")] + [(None, f"C{i}", f"D{i}") for i in range(5)],
                 "trusted": {("Slow Motion Cowboys", "Wolf of St. Elmo")},
                 "alternates": {("Slow Motion Cowboy", "Wolf of St. Elmo"): ("Slow Motion Cowboys", "Wolf of St. Elmo")}}
        found = [e for e in b.aggregate([other, glide]) if e["title"] == "Wolf of St. Elmo"]
        self.assertEqual([(e["artist"], e["lists"]) for e in found], [("Slow Motion Cowboys", 2)])

    def test_a_tie_between_a_page_line_and_the_index_row_goes_to_the_index(self):
        # TIME's page reads "1.Wendy Eisenberg" for the index's #1. With no other list to break the tie, the album
        # takes the index's name, not the misread one (Apple Music wouldn't find "1.Wendy Eisenberg").
        index = [(1, "Wendy Eisenberg", "Wendy Eisenberg")] + [(i, f"Artist {i}", f"Album {i}") for i in range(2, 7)]
        page = [(None, "1.Wendy Eisenberg", "Wendy Eisenberg")] + index[1:]
        alternates = {}
        time_list = {"id": "time", "from": "page", "entries": b.merged(page, index, alternates),
                     "trusted": {(a, t) for _, a, t in index}, "alternates": alternates}
        found = [e for e in b.aggregate([time_list]) if e["title"] == "Wendy Eisenberg"]
        self.assertEqual([(e["artist"], e["points"]) for e in found], [("Wendy Eisenberg", 10)])

    def test_one_record_credited_two_ways(self):
        same = lambda one, other: b.same_record((None, one, "Same Title"), (None, other, "Same Title"))
        self.assertTrue(same("Robert Plant", "Robert Plant with Suzi Dian"))
        self.assertTrue(same("Slikback", "Silkback"))
        self.assertTrue(same("The Headcoatees", "Thee Headcoatees"))
        self.assertTrue(same("PARTYNEXTDOOR & Drake", "PartyNextDoor and Drake"))
        self.assertFalse(same("Mekons", "Bartees Strange"))
        self.assertFalse(same("Ye", "Kanye West"))
        self.assertFalse(b.same_record((None, "Robert Plant", "Saving Grace"), (None, "Robert Plant", "Band of Joy")))

    def test_a_page_has_to_find_most_of_the_indexs_albums(self):
        self.assertTrue(b.agrees(self.INDEX[:3], self.INDEX))
        self.assertFalse(b.agrees([(1, "Someone", "Else")] * 6, self.INDEX))
        self.assertFalse(b.agrees([(None, f"A{i}", f"B{i}") for i in range(9)], []))   # with nothing to check against, 10 albums at least
        self.assertTrue(b.agrees([(None, f"A{i}", f"B{i}") for i in range(10)], []))


class FindingListsTests(unittest.TestCase):
    def test_a_list_found_in_a_feed_still_counts_once_the_post_leaves_the_feed(self):
        memory = {}
        post = {"url": "https://example.com/aoty-2026", "outlet": "Saving Country Music", "title": "Albums of 2026",
                "year": 2026, "soFar": False}
        self.assertEqual(b.remember_discovered(memory, [post], {2026}), [post])
        self.assertEqual(b.remember_discovered(memory, [], {2026}), [post])     # gone from the feed, still counted
        self.assertEqual(b.remember_discovered(memory, [], {2027}), [])         # a year no longer built is let go

    def test_which_headlines_are_year_end_album_lists(self):
        for title, year in [("The 50 Best Albums of 2025", 2025), ("Albums of the Year 2025", 2025),
                            ("2025 Albums of the Year", 2025), ("Our Favourite Albums of 2026", 2026),
                            ("The Best Albums of 2026 So Far", None), ("The 25 Best Songs of 2025", None),
                            ("The Best Albums of September 2026", None), ("The 100 Best Albums of All Time", None),
                            ("The 100 More Best Rap Albums of 2026 (Honorable Mentions)", None),
                            ("The Best Albums of 2026: Bubbling Under", None), ("Other Notable Albums of 2026", None),
                            ("Vote For Your Favorite Albums of 2026", None),
                            ("Vote for Your Favorite Roots Music Albums of 2026 in ND's Reader Poll", None)]:
            self.assertEqual(b.year_of_list(title), year, title)

    def test_which_headlines_are_mid_year_album_lists(self):
        for title, year in [("The 50 Best Albums of 2026 So Far", 2026), ("Our 50 Favorite Albums of 2026 (So Far)", 2026),
                            ("Mid-Year Report: The Best Albums of 2026", 2026), ("The Best Songs of 2026 So Far", None),
                            ("The 50 Best Albums of 2025", None), ("The Best Albums of June 2026 So Far", None)]:
            self.assertEqual(b.year_of_midyear_list(title), year, title)

    def test_the_hand_kept_mid_year_lists(self):
        lists = b.midyear_lists(2026)
        self.assertGreaterEqual(len(lists), b.SO_FAR_FROM)
        self.assertTrue(all(l["outlet"] and l["url"].startswith("https://") for l in lists))
        self.assertEqual(b.midyear_lists(1999), [])
        for l in lists:
            for e in l.get("entries", []):
                self.assertEqual(len(e), 3, e)
                self.assertTrue(e[1] and e[2], e)

    def test_albums_copied_into_the_file_are_used_without_reading_the_page(self):
        entries = [[None, f"Artist {n}", f"Album {n}"] for n in range(6)]
        real_lists, real_read = b.midyear_lists, b.read_original
        b.midyear_lists = lambda year: [{"outlet": "SPIN", "url": "https://spin.example/so-far", "entries": entries}]
        b.read_original = lambda url, now: self.fail("the page was read")
        try:
            got = b.gather(2026, b.dt.datetime(2026, 11, 10, tzinfo=b.dt.timezone.utc), {}, [10], [], so_far=True)
        finally:
            b.midyear_lists, b.read_original = real_lists, real_read
        self.assertEqual([(g["outlet"], len(g["entries"]), g["from"]) for g in got], [("SPIN", 6, "file")])

    def test_a_feed_source_is_named_by_its_publication(self):
        self.assertEqual([b.publication(n) for n in ("NPR New Music Friday (critics’ picks)", "The Guardian Jazz Album of the Month",
                                                     "Pitchfork Best New Music", "PopMatters Picks", "Rolling Stone")],
                         ["NPR", "The Guardian", "Pitchfork", "PopMatters", "Rolling Stone"])

    def test_one_vote_per_publication(self):
        def made(outlet, writer, size):
            return {"outlet": outlet, "writer": writer, "entries": [(None, f"a{i}", f"b{i}") for i in range(size)]}
        chosen = b.votes([made("NPR", "Ann Powers", 10), made("NPR Music", None, 50), made("NPR", "Nate Chinen", 10),
                          made("Uproxx", "Steven Hyden", 40), made("Uproxx", "Ian Cohen", 25), made("Uproxx", "Ian Cohen", 10),
                          made("The Guardian", None, 50), made("Guardian", None, 20),
                          made("Variety", "Chris Willman", 22), made("Variety", "Jem Aswad", 17), made("Variety", "Steven J. Horowitz", 15)])
        self.assertEqual(sorted((c["outlet"], c["writer"] or "", len(c["entries"]), round(c["share"], 3)) for c in chosen),
                         [("NPR Music", "", 50, 1.0), ("The Guardian", "", 50, 1.0),
                          ("Uproxx", "Ian Cohen", 25, 0.5), ("Uproxx", "Steven Hyden", 40, 0.5),
                          ("Variety", "Chris Willman", 22, 0.333), ("Variety", "Jem Aswad", 17, 0.333),
                          ("Variety", "Steven J. Horowitz", 15, 0.333)])

    def test_a_stand_in_gives_way_to_the_publications_other_list(self):
        def made(writer, size, stand_in=False):
            return {"outlet": "The Needle Drop", "writer": writer, "standIn": stand_in,
                    "entries": [(None, f"a{i}", f"b{i}") for i in range(size)]}
        writers, fantano = made(None, 30, stand_in=True), made("Anthony Fantano", 50)
        cast = lambda lists: [(g["writer"], len(g["entries"]), g["share"]) for g in b.votes(lists)]
        self.assertEqual(cast([writers]), [(None, 30, 1.0)])
        self.assertEqual(cast([writers, fantano]), [("Anthony Fantano", 50, 1.0)])
        self.assertEqual(cast([fantano, writers]), [("Anthony Fantano", 50, 1.0)])
        # Without the mark, the staff list wins as it always has.
        self.assertEqual(cast([made(None, 30), fantano]), [(None, 30, 1.0)])

    def test_a_critics_own_list_is_left_out_and_critics_on_one_page_use_the_indexs_copies(self):
        def critic(name, url, solo=False):
            return {"outlet": name if solo else "Variety", "writer": None if solo else name, "title": "The Best Albums of 2026",
                    "url": url, "ranked": True, "solo": solo, "version": b.INDEX_VERSION,
                    "entries": [[r, f"{name} Artist {r}", f"Album {r}"] for r in range(1, 11)]}
        page = "https://variety.com/lists/best-albums-2026/"
        index = {"/2026/willman": critic("Chris Willman", page), "/2026/aswad": critic("Jem Aswad", page),
                 "/2026/terry": critic("Josh Terry", "https://www.noexpectations.fyi/p/the-100-best", solo=True)}
        # The page read once holds both critics' albums: neither critic's list is that reading.
        memory = {"index": index, "pages": {page: {"entries": [[None, f"Mixed {i}", f"Album {i}"] for i in range(30)],
                                                   "how": "page", "at": "2026-12-08T00:00:00Z", "version": b.VERSION}}}
        real_index, real_by_hand = b.index_years_lists, b.yearend_lists
        b.index_years_lists = lambda year: [{"index": p} for p in index]
        b.yearend_lists = lambda year: []
        try:
            got = b.gather(2026, b.dt.datetime(2026, 12, 10, tzinfo=b.dt.timezone.utc), memory, [0], [])
        finally:
            b.index_years_lists, b.yearend_lists = real_index, real_by_hand
        self.assertEqual(sorted((g["writer"], g["from"], g["entries"][0][1], g["share"]) for g in got),
                         [("Chris Willman", "index", "Chris Willman Artist 1", 0.5), ("Jem Aswad", "index", "Jem Aswad Artist 1", 0.5)])

    def test_a_short_list_isnt_lost_with_its_pages_own_lines(self):
        """Americana Highways, Dec 30 2026: 8 albums and 3 links, on no index page. Ten lines are asked for before the
        page is taken for a list, so the links count towards that and are left out after."""
        page = "https://americanahighways.org/best-2026/"
        entries = [[None, f"Artist {i}", f"Album {i}"] for i in range(8)] + [
            [None, "click this link to join", "https://www.patreon.com/x"], [None, "Emily", "Rough Trade Office"], [None, "RSS", "Posts"]]
        memory = {"index": {}, "pages": {page: {"entries": entries, "how": "page", "at": "2026-12-08T00:00:00Z", "version": b.VERSION}}}
        found = [{"url": page, "outlet": "Americana Highways", "title": "Best Albums of 2026", "year": 2026, "soFar": False}]
        real = b.index_years_lists, b.yearend_lists
        b.index_years_lists = b.yearend_lists = lambda year: []
        try:
            got = b.gather(2026, b.dt.datetime(2026, 12, 10, tzinfo=b.dt.timezone.utc), memory, [0], found)
        finally:
            b.index_years_lists, b.yearend_lists = real
        self.assertEqual([len(g["entries"]) for g in got], [8])

    def test_an_index_page_read_by_an_older_reader_is_read_again_a_few_a_run(self):
        old = {f"/2026/list-{i}": {"outlet": f"Outlet {i}", "writer": None, "title": "Best Albums of 2026", "url": f"https://x{i}.com/",
                                   "ranked": False, "entries": [], "version": b.INDEX_VERSION - 1} for i in range(b.INDEX_REFRESH + 5)}
        old["/2026/a-film-list"] = {"skip": True, "version": b.INDEX_VERSION - 1}
        memory, read = {"index": dict(old), "pages": {}}, []
        real = b.index_years_lists, b.read_index_list, b.yearend_lists, b.read_original
        b.index_years_lists = lambda year: [{"index": p} for p in old]
        b.read_index_list = lambda path: read.append(path) or None
        b.yearend_lists = lambda year: []
        b.read_original = lambda url, now: ([], "no list found")
        try:
            b.gather(2026, b.dt.datetime(2026, 12, 10, tzinfo=b.dt.timezone.utc), memory, [100], [])
        finally:
            b.index_years_lists, b.read_index_list, b.yearend_lists, b.read_original = real
        self.assertEqual(len(read), b.INDEX_REFRESH)
        self.assertNotIn("/2026/a-film-list", read)

    def test_a_stand_in_stays_one_when_the_index_carries_its_page(self):
        writers = [[r, f"Artist {r}", f"Album {r}"] for r in range(1, 31)]
        index = {"/2026/tnd-writers": {"outlet": "The Needle Drop", "writer": None, "title": "The TND Writers' Top 30",
                                       "url": "https://www.theneedledrop.com/the-tnd-writers-top-30-albums-of-2026",
                                       "ranked": True, "entries": writers, "version": b.INDEX_VERSION},
                 "/2026/fantano": {"outlet": "The Needle Drop", "writer": "Anthony Fantano", "title": "Top 50 Albums of 2026",
                                   "url": "https://www.youtube.com/watch?v=x", "ranked": True, "version": b.INDEX_VERSION,
                                   "entries": [[r, f"Artist {r + 100}", f"Album {r + 100}"] for r in range(1, 51)]}}
        by_hand = [{"outlet": "The Needle Drop", "url": "https://theneedledrop.com/the-tnd-writers-top-30-albums-of-2026/",
                    "standIn": True, "entries": writers}]
        real_index, real_by_hand = b.index_years_lists, b.yearend_lists
        b.yearend_lists = lambda year: by_hand
        now = b.dt.datetime(2026, 12, 20, tzinfo=b.dt.timezone.utc)
        try:
            b.index_years_lists = lambda year: [{"index": "/2026/tnd-writers"}]
            alone = b.gather(2026, now, {"index": dict(index)}, [0], [])
            b.index_years_lists = lambda year: [{"index": "/2026/tnd-writers"}, {"index": "/2026/fantano"}]
            both = b.gather(2026, now, {"index": dict(index)}, [0], [])
        finally:
            b.index_years_lists, b.yearend_lists = real_index, real_by_hand
        self.assertEqual([(g["writer"], len(g["entries"])) for g in alone], [(None, 30)])
        self.assertEqual([(g["writer"], len(g["entries"])) for g in both], [("Anthony Fantano", 50)])

    def test_the_hand_kept_year_end_lists(self):
        lists = b.yearend_lists(2026)
        self.assertTrue(any(l["outlet"] == "The Needle Drop" and l.get("standIn") for l in lists))
        for l in lists:
            self.assertTrue(l["outlet"] and l["url"].startswith("https://"), l)
            self.assertGreaterEqual(len(l["entries"]), b.MIN_ENTRIES, l["outlet"])
            places = [e[0] for e in l["entries"] if e[0] is not None]
            # Metal Hammer's #3 is two albums, Converge's pair from the same year.
            shared = 1 if l["outlet"] == "Metal Hammer" else 0
            self.assertEqual(len(places), len(set(places)) + shared, l["outlet"])
            for e in l["entries"]:
                self.assertEqual(len(e), 3, e)
                self.assertTrue(e[1] and e[2], e)

    def test_the_index_list_page(self):
        page = """<a href="/category/2025-albums">2025 Albums</a><h2>Ann Powers: NPR: Top 10 Albums of 2025</h2>
            <p><a href="/list_publishers/npr-1"><em>NPR</em></a>: <a href="https://www.npr.org/best" class="post_title">Top 10 Albums of 2025</a></p>
            <ol><li value="1"><div class="album-artist"><a href="/artists/geese">Geese</a></div><div class="album-title"><a href="/albums/x">Getting Killed</a></div></li>
            <li value="2"><div class="album-artist"><a>Rosalía</a></div><div class="album-title"><a>Lux</a></div></li></ol>"""
        real = feed.fetch, b.time.sleep
        feed.fetch, b.time.sleep = (lambda url, timeout=30, accept=None: page.encode()), (lambda s: None)
        try:
            got = b.read_index_list("/2025/ann-powers")
        finally:
            feed.fetch, b.time.sleep = real
        self.assertEqual(got, {"outlet": "NPR", "writer": "Ann Powers", "title": "Top 10 Albums of 2025", "url": "https://www.npr.org/best",
                               "ranked": True, "entries": [(1, "Geese", "Getting Killed"), (2, "Rosalía", "Lux")], "solo": False})

    def test_honourable_mentions_on_the_index_are_in_no_place(self):
        page = """<a href="/category/2026-albums">x</a><h2>Jon Caramanica: New York Times: Best Albums of 2026</h2>
            <p><a href="/list_authors/jon-caramanica-b">Jon Caramanica</a>: <a href="https://www.nytimes.com/best" class="post_title">Best Albums of 2026</a>, as published by <a href="/list_publishers/new-york-times-f"><em>The New York Times</em></a></p>
            <ol><li value="1"><div class="album-artist"><a>Tiffany Day</a></div><div class="album-title"><a>Halo</a></div></li>
            <li value="2"><div class="album-artist"><a>Zach Bryan</a></div><div class="album-title"><a>With Heaven on Top</a></div></li></ol>
            <h3>Honorable mentions</h3><ul><li value="1"><div class="album-artist"><a>Erykah Badu &amp; The Alchemist</a></div><div class="album-title"><a>Before the World Blows</a></div></li></ul>
            <h3 id="trending">Trending Lists</h3><ul><li class="post-list-item"><a class="post-list-link" href="/2026/x">Something</a></li></ul>"""
        got = self.read("/2026/jon-caramanica-best-albums-of-2026", page)
        self.assertEqual((got["ranked"], got["entries"]), (True, [(1, "Tiffany Day", "Halo"), (2, "Zach Bryan", "With Heaven on Top"),
                                                                  (None, "Erykah Badu & The Alchemist", "Before the World Blows")]))

    def read(self, path, page):
        real = feed.fetch, b.time.sleep
        feed.fetch, b.time.sleep = (lambda url, timeout=30, accept=None: page.encode()), (lambda s: None)
        try:
            return b.read_index_list(path)
        finally:
            feed.fetch, b.time.sleep = real

    ENTRIES = """<ol><li value="1"><div class="album-artist">Geese</div><div class="album-title">Getting Killed</div></li></ol>"""

    def test_a_writers_list_as_published_by_a_publication(self):
        page = """<a href="/category/2025-albums">2025 Albums</a><h2>Rob Sheffield: Rolling Stone: Top 20 Albums of 2025</h2>
            <p><a href="/list_authors/rob-sheffield-1">Rob Sheffield</a>: <a href="https://www.rollingstone.com/rob" class="post_title">Top 20 Albums of 2025</a>, as published by <a href="/list_publishers/rolling-stone-3"><em>Rolling Stone</em></a></p>""" + self.ENTRIES
        got = self.read("/2025/rob-sheffield-top-20-albums-of-2025", page)
        self.assertEqual((got["outlet"], got["writer"], got["title"], got["url"]),
                         ("Rolling Stone", "Rob Sheffield", "Top 20 Albums of 2025", "https://www.rollingstone.com/rob"))

    def test_a_writers_list_on_their_own_show(self):
        page = """<a href="/category/2025-albums">x</a><h2>Anthony Fantano: The Needle Drop: Top 50 Albums of 2025</h2>
            <p><a href="/list_authors/anthony-fantano-5">Anthony Fantano</a>: <a href="https://www.youtube.com/watch?v=x" class="post_title">Top 50 Albums of 2025</a>, as posted on his YouTube channel, <a href="/list_programs/the-needle-drop-e"><em>The Needle Drop</em></a></p>""" + self.ENTRIES
        got = self.read("/2025/anthony-fantano-top-50-albums-of-2025", page)
        self.assertEqual((got["outlet"], got["writer"], got["solo"]), ("The Needle Drop", "Anthony Fantano", False))

    def test_a_critic_of_no_publication(self):
        page = """<a href="/category/2025-albums">x</a><h2>Robert Christgau: Dean&#39;s List 2025</h2>
            <p><a href="/list_authors/robert-christgau-a">Robert Christgau</a>: <a href="https://robertchristgau.substack.com/p/deans-list-2025" class="post_title">Dean&#39;s List 2025</a></p>""" + self.ENTRIES
        got = self.read("/2025/robert-christgau-dean-s-list-2025", page)
        self.assertEqual((got["outlet"], got["writer"], got["title"], got["solo"]), ("Robert Christgau", None, "Dean's List 2025", True))

    def test_books_and_prizes_are_not_album_lists(self):
        books = """<a href="/category/2025-books">2025 Books</a><a href="/category/2025-albums.rss">rss</a><h2>The Center for Fiction: 2025 First Novel Prize</h2>
            <p><a href="/list_publishers/the-center-for-fiction-b"><em>The Center for Fiction</em></a>: <a href="https://centerforfiction.org/x" class="post_title">2025 First Novel Prize</a></p>""" + self.ENTRIES
        self.assertIsNone(self.read("/2025/the-center-for-fiction-2025-first-novel-prize", books))
        prize = """<a href="/category/2025-albums">x</a><h2>The Mercury Prize: 2025 Award</h2>
            <p><a href="/list_programs/the-mercury-prize-0"><em>The Mercury Prize</em></a>: <a href="https://www.mercuryprize.com/" class="post_title">2025 Award</a></p>""" + self.ENTRIES
        self.assertIsNone(self.read("/2025/the-mercury-prize-2025-award", prize))


class LayoutTests(unittest.TestCase):
    """Layouts found on real list pages that the headings alone didn't read."""

    def entries(self, page):
        return [(r, a, b_) for r, a, b_ in b.list_entries(page)]

    def test_artist_in_bold_album_in_italics(self):
        magnet = "".join(f"<strong>{n}) {a}</strong> <em>{t}</em> (Label)<br>" for n, a, t in
                         [(1, "Geese", "Getting Killed"), (2, "Horsegirl", "Phonetics On And On"), (3, "Snocaps", "Snocaps"),
                          (4, "Midlake", "A Bridge To Far"), (5, "Panda Bear", "Sinister Grift")])
        self.assertEqual(self.entries("<p>" + magnet + "</p>")[:2], [(1, "Geese", "Getting Killed"), (2, "Horsegirl", "Phonetics On And On")])
        flood = "".join(f'<p class="x"><strong><a href="/t/x">{a}</a>, <em>{t}</em></strong><br>Words about it.</p>' for a, t in
                        [("Bill Callahan", "My Days of 58"), ("Boards of Canada", "Inferno"), ("Gorillaz", "The Mountain"),
                         ("Jessie Ware", "Superbloom"), ("Neurosis", "An Undying Love")])
        self.assertEqual(self.entries(flood)[1], (None, "Boards of Canada", "Inferno"))

    def test_one_to_a_line_with_a_bar(self):
        gvb = "<p>" + "".join(f"0{n} <b>{a}</b> | <i><a href='x'>{t}</a></i><br>" for n, a, t in
                              [(1, "STAR MOLES", "Highway to Hell"), (2, "JUMP SOURCE", "Fold"), (3, "JANA HORN", "Jana Horn"),
                               (4, "GUN OUTFIT", "Morning Star"), (5, "helllhound", "here in the valley")]) + "</p>"
        self.assertEqual(self.entries(gvb)[0], (1, "STAR MOLES", "Highway to Hell"))

    def test_album_by_artist_and_heading_pairs(self):
        lobf = "".join(f"<h2>{n} {t} by {a}</h2><p>Listen on Bandcamp</p>" for n, t, a in
                       [(5, "Getting Killed", "Geese"), (4, "LUX", "Rosalia"), (3, "Bleeds", "Wednesday"), (2, "Baby", "Dijon"), (1, "ICONOCLASTS", "Anna von Hausswolff")])
        self.assertEqual(self.entries(lobf)[-1], (1, "Anna von Hausswolff", "ICONOCLASTS"))
        vinyl = "".join(f"<h2><strong>{a}</strong></h2><h3><strong>{t}</strong></h3><p>(Label)</p>" for a, t in
                        [("Big Thief", "Double Infinity"), ("billy woods", "GOLLIWOG"), ("Blood Orange", "Essex Honey"), ("CMAT", "Euro Country"), ("Tortoise", "Touch")])
        self.assertEqual(self.entries(vinyl)[0], (None, "Big Thief", "Double Infinity"))

    def test_a_title_then_its_performers_labelled_by_the_page(self):
        # The Classic Review's year-end page: the work as the heading, the performers (with their roles) under it.
        classic = "".join(f'<div class="tcr-boty-num">0{n}</div><h2 class="tcr-boty-h2">{t}</h2>'
                          f'<p class="tcr-boty-artists">{a}</p><blockquote>Words about it, with commas.</blockquote>'
                          for n, t, a in [(1, "Mendelssohn, Enescu: Octets", "Quatuor Ébène, Belcea Quartet"),
                                          (2, "Bach: Goldberg Variations", "Yunchan Lim, Piano"),
                                          (3, "Martinů: The Symphonies", "Bamberger Symphoniker, Jakub Hrůša"),
                                          (4, "“Forgotten Melodies”", "Alexander Malofeev, Piano"),
                                          (5, "Mel Bonis: Orchestral Works", "Elizabeth Watts, BBC Scottish Symphony Orchestra, Rumon Gamba")])
        classic += '<p>Get the latest reviews, guides, and recommendations delivered free to your inbox</p>'
        self.assertEqual(self.entries(classic), [
            (1, "Quatuor Ébène, Belcea Quartet", "Mendelssohn, Enescu: Octets"),
            (2, "Yunchan Lim", "Bach: Goldberg Variations"),
            (3, "Bamberger Symphoniker, Jakub Hrůša", "Martinů: The Symphonies"),
            (4, "Alexander Malofeev", "Forgotten Melodies"),
            (5, "Elizabeth Watts, BBC Scottish Symphony Orchestra, Rumon Gamba", "Mel Bonis: Orchestral Works")])
        self.assertEqual(b.performers("Aigul Akhmetshina, Mezzo-Soprano, Antonio Pappano, Piano"), "Aigul Akhmetshina, Antonio Pappano")
        # A long credit of several performers still counts when the lists are added up.
        lists = [{"id": "the-classic-2026", "entries": [(n, a, t) for n, a, t in self.entries(classic)]}]
        self.assertIn("Mel Bonis: Orchestral Works", [e["title"] for e in b.aggregate(lists)])
        self.assertFalse(b.plausible("Words by Someone Who Writes A Lot About Records", "Album"))

    def test_bylines_and_dates_are_not_entries(self):
        for text in ("Chris Published – June 26, 2026", "Words: FLOOD Staff", "Photo: Ran Liwen", "Join our community – Join our community"):
            self.assertIsNone(b.entry(text), text)
        self.assertEqual(b.entry("Rosalía – Stream Lux"), (None, "Rosalía", "Lux"))


class ReadingTests(unittest.TestCase):
    CHALLENGE = "<html><title>Just a moment...</title><script src='/cdn-cgi/challenge-platform/x'></script></html>"
    LIST = "".join(f"<h2>{n}. {a} – {t}</h2>" for n, a, t in
                   [(1, "Geese", "Getting Killed"), (2, "Rosalía", "Lux"), (3, "Dijon", "Baby"), (4, "Wednesday", "Bleeds"), (5, "Clipse", "Let God Sort Em Out")])

    def read(self, answers, url="https://www.example.com/music/best-albums-2026/"):
        asked = []

        def fetch(address, timeout=30, accept=None):
            asked.append(address)
            for part, answer in answers.items():
                if part in address:
                    if isinstance(answer, Exception):
                        raise answer
                    return answer.encode()
            raise feed.FetchError("404", 404)
        real = feed.fetch, b.time.sleep, feed.time.sleep
        feed.fetch, b.time.sleep, feed.time.sleep = fetch, (lambda s: None), (lambda s: None)
        feed.ROBOTS.clear()
        try:
            entries, how = b.read_original(url, None)
            return len(entries or []), how, asked
        finally:
            feed.fetch, b.time.sleep, feed.time.sleep = real

    def test_a_site_with_no_robots_txt_can_be_read(self):
        self.assertEqual(self.read({"/music/": self.LIST})[:2], (5, "page"))     # robots.txt answers 404

    def test_a_site_that_hides_its_robots_txt_is_left_alone(self):
        n, how, asked = self.read({"robots.txt": feed.FetchError("403", 403), "/music/": self.LIST})
        self.assertEqual((n, how), (0, "robots.txt"))
        self.assertEqual(len(asked), 1)

    def test_behind_a_firewall_the_wordpress_api_then_the_archive(self):
        api = b.json.dumps([{"content": {"rendered": self.LIST}}])
        self.assertEqual(self.read({"robots.txt": "", "wp-json": api, "/music/": self.CHALLENGE})[:2], (5, "wordpress"))
        archive = b.json.dumps({"archived_snapshots": {"closest": {"available": True, "timestamp": "20260701000000"}}})
        got = self.read({"robots.txt": "", "archive.org/wayback": archive, "web.archive.org": self.LIST,
                         "/music/": feed.FetchError("403", 403)})
        self.assertEqual(got[:2], (5, "archive"))

    def test_a_new_reading_that_finds_a_list_replaces_the_old_one(self):
        old = {"entries": [[1, "Quatuor Ébène", "Belcea Quartet"]] * 10 + [[None, "Get the latest reviews", "guides"]], "how": "page"}
        new = [(n, "Artist", f"Album {n}") for n in range(1, 11)]
        self.assertEqual(b.kept_reading(old, new, "page"), (new, "page"))       # shorter, but a list: it stands
        self.assertEqual(b.kept_reading(old, None, "firewall")[1], "page")     # turned away: the old reading stays
        self.assertEqual(len(b.kept_reading(old, new[:2], "page")[0]), 11)     # two lines aren't a list
        self.assertEqual(b.kept_reading(None, None, "firewall"), (None, "firewall"))

    def test_never_round_a_paywall_or_a_disallow(self):
        archive = b.json.dumps({"archived_snapshots": {"closest": {"available": True, "timestamp": "20260701000000"}}})
        answers = {"robots.txt": "", "archive.org/wayback": archive, "web.archive.org": self.LIST, "/culture/": feed.FetchError("403", 403)}
        n, how, asked = self.read(answers, "https://www.economist.com/culture/best-albums")
        self.assertEqual(n, 0)
        self.assertFalse(any("archive.org" in a for a in asked))
        n, how, asked = self.read({**answers, "robots.txt": "User-agent: *\nDisallow: /culture/"}, "https://www.example.com/culture/best")
        self.assertEqual((n, how), (0, "robots.txt"))
        self.assertEqual(self.read({"robots.txt": "", "/music/": feed.FetchError("402", 402)})[:2], (0, "paywall"))


class BelievableTests(unittest.TestCase):
    def test_how_many_albums_a_title_says(self):
        self.assertEqual([b.title_size(t) for t in ("We Have The Power – The Top 25 Power And Power-Related Albums Of 2026",
                                                     "Alex Neilson’s Top 10 Albums of 2026 (Folk, Jazz, Experimental)",
                                                     "The 150 Best Albums of 2026", "25 Best Rock + Metal Albums of 2026",
                                                     "Albums of the Year 2026", "2026 Saving Country Music Album of the Year Nominees",
                                                     "The Thirteen Best Albums of 2026")],
                         [25, 10, 150, 25, None, None, None])

    def test_a_reading_far_longer_than_its_title_is_not_the_list(self):
        lines = lambda n, ranked=False: [((i + 1) if ranked else None, f"Artist {i}", f"Album {i}") for i in range(n)]
        self.assertEqual(b.believable(lines(245), "The Top 25 Power Albums Of 2026"), [])
        self.assertEqual(b.believable(lines(16), "Top 10 Albums of 2026"), [])
        self.assertEqual(len(b.believable(lines(11), "The 10 Best Americana Albums of 2026")), 11)
        self.assertEqual(len(b.believable(lines(82), "The 80 Best Albums of 2026")), 82)
        self.assertEqual(len(b.believable(lines(300), "Albums of the Year 2026")), 300)
        # A numbered list that runs on (its honourable mentions read as more places) keeps its places up to the count.
        self.assertEqual(len(b.believable(lines(40, ranked=True), "The 20 Best Albums of 2026")), 20)

    def test_a_pages_own_words_are_not_albums(self):
        for artist, album in [("click this link to join", "https://www.patreon.com/c/americanahighways335/membership"),
                              ("© 2026 Drowned in Sound", "Published with Ghost & Drowned in Sound"),
                              ("Bruce", "Rough Trade East"), ("Nina", "Rough Trade Berlin Office"), ("RSS", "Posts"),
                              ("MONKEYBOXING.COM", "Top Ten Albums 2026"), ("Dec 1, 2026", "9:00 AM"), ("Matt Leppier", "Rough Trade East"),
                              ("Feature by Tallah Brash", "04 Dec 2026"), ("Spotify", "Apple"),
                              ("Handel’s Messiah review", "a bracing seasonal Handel")]:
            self.assertTrue(b.page_line(artist, album), (artist, album))
        for artist, album in [("Polo & Pan", "22:22"), ("Apple", "Bandcamp"), ("Los Campesinos!", "Rough Trade Nights Out Again and Again"),
                              ("Tinashe", "Popstar"), ("Various Artists", "Best of 2026"), ("Bon Iver", "22, A Million"),
                              ("A-TOTA-SO", "I TOLD YOU SO"), ("Someone", "2:22 AM"), ("Someone", "In No Particular Order"),
                              ("Someone", "Click Here"), ("Various Artists", "Rough Trade Counter Culture 26")]:
            self.assertFalse(b.page_line(artist, album), (artist, album))

    def test_one_name_on_most_lines_is_not_a_list(self):
        junk = [(None, "Try", f"Track {i}") for i in range(9)] + [(None, f"Artist {i}", f"Album {i}") for i in range(3)]
        self.assertEqual(b.believable(junk, "Glenn Kimpton’s Top 10 Albums of 2026"), [])
        various = [(None, "Various Artists", f"Comp {i}") for i in range(6)] + [(None, "Artist", "Album")]
        self.assertEqual(len(b.believable(various, "Best Compilations")), 7)


class AggregateTests(unittest.TestCase):
    def test_a_publications_critics_share_its_vote(self):
        lists = [{"id": "nyt-a", "share": 0.5, "entries": [(1, "Tiffany Day", "Halo"), (4, "Tinashe", "Popstar")]},
                 {"id": "nyt-b", "share": 0.5, "entries": [(1, "Phoebe Bridgers", "Lost Weekend"), (4, "Tinashe", "Popstar")]},
                 {"id": "staff", "entries": [(5, "Tiffany Day", "Halo")]}]
        ranked = b.aggregate(lists)
        # Tinashe is 5 + 5 halved; Tiffany Day 10 halved + 5; Phoebe Bridgers 10 halved.
        self.assertEqual([(e["artist"], e["score"], e["points"], e["lists"]) for e in ranked],
                         [("Tiffany Day", 10.0, 10, 2), ("Tinashe", 5.0, 5, 2), ("Phoebe Bridgers", 5.0, 5, 1)])
        third = b.aggregate([{"id": f"v{i}", "share": 1 / 3, "entries": [(2, "Madonna", "Confessions II")]} for i in range(2)])
        self.assertEqual((third[0]["points"], round(third[0]["score"], 2)), (5, 5.33))

    def test_an_honourable_mention_on_a_numbered_list_is_below_its_last_place(self):
        numbered = {"id": "nyt", "entries": [(1, "Tiffany Day", "Halo"), (2, "Zach Bryan", "With Heaven on Top"),
                                             (None, "Erykah Badu & The Alchemist", "Before the World Blows")]}
        unnumbered = {"id": "ap", "entries": [(None, "Erykah Badu & The Alchemist", "Before the World Blows"), (None, "A", "B")]}
        self.assertEqual({e["artist"]: e["points"] for e in b.aggregate([numbered])}["Erykah Badu & The Alchemist"], 1)
        self.assertEqual({e["artist"]: e["points"] for e in b.aggregate([unnumbered])}["Erykah Badu & The Alchemist"], 5)

    def test_albums_by_points_then_lists_then_best_place(self):
        lists = [
            {"id": "a", "entries": [(1, "Geese", "Getting Killed"), (2, "Rosalía", "Lux"), (3, "Dijon", "Baby")]},
            {"id": "b", "entries": [(1, "Rosalía", "Lux"), (2, "Geese", "Getting Killed")]},
            {"id": "c", "entries": [(None, "Dijon", "Baby"), (None, "Geese", "Getting Killed"), (None, "Geese", "Getting killed")]},
        ]
        ranked = b.aggregate(lists)
        self.assertEqual([(e["artist"], e["points"], e["lists"], e["top10"], e["firsts"]) for e in ranked],
                         [("Geese", 23, 3, 2, 1), ("Rosalía", 18, 2, 2, 1), ("Dijon", 11, 2, 1, 0)])
        self.assertEqual(ranked[0]["placements"], [{"list": "a", "rank": 1}, {"list": "b", "rank": 2}, {"list": "c"}])

    def test_a_backing_band_in_one_credit_is_the_same_album(self):
        lists = [
            {"id": "a", "entries": [(7, "Johnny Blue Skies & The Dark Clouds", "Mutiny After Midnight"),
                                    (24, "Avalon Emerson & The Charm", "Written into Changes")]},
            {"id": "b", "entries": [(None, "Avalon Emerson and the Charm", "Written Into Changes"),
                                    (None, "Johnny Blue Skies & The Dark Clouds", "Mutiny After Midnight")]},
            {"id": "c", "entries": [(20, "Avalon Emerson", "Written into Changes"), (None, "Avalon Emerson", "Something Else")]},
            {"id": "d", "entries": [(None, "Simon & Garfunkel", "Bookends"), (None, "Simon", "Bookends")]},
        ]
        ranked = {(e["artist"], e["title"]): e["lists"] for e in b.aggregate(lists)}
        self.assertEqual(ranked, {("Johnny Blue Skies & The Dark Clouds", "Mutiny After Midnight"): 2,
                                  ("Avalon Emerson & The Charm", "Written into Changes"): 3,
                                  ("Avalon Emerson", "Something Else"): 1,
                                  ("Simon & Garfunkel", "Bookends"): 1, ("Simon", "Bookends"): 1})

    def test_only_a_pages_own_reading_is_checked_again(self):
        # "By Storm" reads like a byline and "1783" like a date. Off a page they're dropped, as a stale reading may hold
        # such lines; copied by hand or from the index's list they're an artist and an album, and count.
        entries = [(9, "By Storm", "My Ghosts Go Ghost"), (12, "Aquakultre", "1783")]
        counted = lambda source: sorted(e["artist"] for e in b.aggregate([{"id": "x", "from": source, "entries": entries}]))
        self.assertEqual(counted("file"), ["Aquakultre", "By Storm"])
        self.assertEqual(counted("index"), ["Aquakultre", "By Storm"])
        self.assertEqual(counted("page"), [])

    def test_the_index_rows_in_a_list_read_from_its_page_count_as_they_are(self):
        # Still Listening's page is read and filled in from the index: its #6, By Storm, came from the index's copy.
        page_list = {"id": "still-listening", "from": "page", "entries": [(6, "By Storm", "My Ghosts Go Ghost"), (7, "By Line", "Junk")],
                     "trusted": {("By Storm", "My Ghosts Go Ghost")}}
        self.assertEqual([e["artist"] for e in b.aggregate([page_list])], ["By Storm"])

    def test_a_record_a_list_gives_under_two_credits_counts_once_under_the_one_others_use(self):
        others = [{"id": f"x{i}", "entries": [(1, "Charli XCX", "Music, Fashion, Film"), (2, "Ted Hearne", "Farming")]} for i in range(2)]
        page_list = {"id": "ltw", "from": "page", "entries": [(99, "Charlie XCX", "Music Fashion Film"), (None, "Ted Hearne", "Farming")],
                     "trusted": {("Charli XCX", "Music, Fashion, Film"), ("Ted Hearne / The Crossing / Donald Nally", "Farming")},
                     "alternates": {("Charlie XCX", "Music Fashion Film"): ("Charli XCX", "Music, Fashion, Film"),
                                    ("Ted Hearne", "Farming"): ("Ted Hearne / The Crossing / Donald Nally", "Farming")}}
        ranked = b.aggregate(others + [page_list])
        self.assertEqual(sorted((e["artist"], e["lists"]) for e in ranked), [("Charli XCX", 3), ("Ted Hearne", 3)])


class ElsewhereTests(unittest.TestCase):
    """Albums Apple Music doesn't have get a cover, a tracklist and a Bandcamp link from MusicBrainz."""

    def answers(self, path):
        if path.startswith("release/?"):
            return {"releases": [
                {"id": "wrong", "score": 100, "title": "A ? of WHEN (Ultimate Drive Time Mix)", "status": "Promotion",
                 "artist-credit": [{"name": "Panda Bear"}]},
                {"id": "cd", "score": 100, "title": "A ? of WHEN", "status": "Official", "artist-credit": [{"name": "Panda Bear"}, {"name": "Sonic Boom"}]},
                {"id": "web", "score": 100, "title": "A ? of WHEN", "status": "Official", "artist-credit": [{"name": "Panda Bear"}, {"name": "Sonic Boom"}]}]}
        if path.startswith("release/cd"):
            return {"id": "cd", "cover-art-archive": {"front": False}, "relations": [{"url": {"resource": "https://www.discogs.com/release/1"}}],
                    "media": [{"tracks": [{"title": "Never Givin’ In", "length": 330693}]}]}
        return {"id": "web", "cover-art-archive": {"front": True},
                "relations": [{"url": {"resource": "https://pandabearmusic.bandcamp.com/album/a-of-when"}}],
                "media": [{"tracks": [{"title": "Never Givin’ In", "length": 330703}, {"title": "Lucky Charm"}]}]}

    def test_finds_the_bandcamp_page_cover_and_tracks(self):
        real, b.musicbrainz = b.musicbrainz, self.answers
        try:
            albums = [{"artist": "Panda Bear and Sonic Boom", "title": "A ? of When", "appleMusicID": None, "artworkURL": None},
                      {"artist": "Geese", "title": "Getting Killed", "appleMusicID": "1"}]
            now = b.dt.datetime(2026, 12, 3, tzinfo=b.dt.timezone.utc)
            cache = {}
            b.add_elsewhere(albums, cache, now, [5])
        finally:
            b.musicbrainz = real
        found = albums[0]["elsewhere"]
        self.assertEqual(found["url"], "https://pandabearmusic.bandcamp.com/album/a-of-when")
        self.assertTrue(found["page"])
        self.assertEqual(found["tracks"], [{"title": "Never Givin’ In", "length": 331}, {"title": "Lucky Charm"}])
        self.assertEqual(albums[0]["artworkURL"], "https://coverartarchive.org/release/web/front-500")
        self.assertNotIn("elsewhere", albums[1])  # on Apple Music: nothing to add
        # Kept for a week: the next run asks nothing.
        b.add_elsewhere([dict(albums[0], elsewhere=None)], cache, now, [0])
        self.assertEqual(len(cache), 1)

    def test_only_bandcamp_album_pages_count_as_its_page(self):
        self.assertTrue(b.bandcamp_album("https://pandabearmusic.bandcamp.com/album/a-of-when"))
        self.assertTrue(b.bandcamp_album("https://some-label.bandcamp.com/album/x"))
        self.assertFalse(b.bandcamp_album("http://label.bandcamp.com/album/x"))  # https only
        self.assertFalse(b.bandcamp_album("https://evil.net\\.bandcamp.com/album/x"))
        self.assertFalse(b.bandcamp_album("https://evilbandcamp.com/album/x"))
        self.assertFalse(b.bandcamp_album("https://evil net.bandcamp.com/album/x"))
        self.assertFalse(b.bandcamp_album("https://evil\tnet.bandcamp.com/album/x"))
        self.assertFalse(b.bandcamp_album("https://label.bandcamp.com:8443/album/x"))
        self.assertFalse(b.bandcamp_album("https://bandcamp.com/album/x"))  # not an artist's or label's page
        self.assertFalse(b.bandcamp_album("https://pandabearmusic.bandcamp.com/track/x"))
        self.assertFalse(b.bandcamp_album("https://elsewhere.example?x.bandcamp.com/album/y"))
        self.assertFalse(b.bandcamp_album("https://elsewhere.example#.bandcamp.com/album/y"))
        self.assertFalse(b.bandcamp_album("https://x.bandcamp.com@elsewhere.example/album/y"))
        self.assertFalse(b.bandcamp_album("https://x.bandcamp.com.elsewhere.example/album/y"))
        self.assertFalse(b.bandcamp_album("https://open.spotify.com/album/1"))

    def test_nothing_found_still_points_to_a_bandcamp_search(self):
        self.assertEqual(b.bandcamp_search("Djrum", "DJ-Kicks"), "https://bandcamp.com/search?item_type=a&q=Djrum+DJ-Kicks")
        self.assertEqual(b.bandcamp_search("Various Artists", "The Collected Works of Dek Bass"),
                         "https://bandcamp.com/search?item_type=a&q=The+Collected+Works+of+Dek+Bass")
        self.assertEqual(b.bandcamp_search("⣎⡇ꉺლ༽இ", "Wingdings"), "https://bandcamp.com/search?item_type=a&q=Wingdings")



class ElsewhereByHandTests(unittest.TestCase):
    def test_a_link_copied_from_the_list_comes_before_musicbrainz(self):
        import json, os, tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "elsewhere.json")
            with open(path, "w") as f:
                json.dump({"albums": [
                    {"artist": "Various Artists", "title": "The Collected Works of Dek Bass", "site": "Bandcamp",
                     "url": "https://baalti.bandcamp.com/album/competition-sound", "note": "A scene, not one record."},
                    {"artist": "Nobody", "title": "Plain Web", "url": "http://not-https.example/x"}]}, f)
            by_hand = b.elsewhere_by_hand(path)
        self.assertEqual(list(by_hand), [feed.key("Various Artists", "The Collected Works of Dek Bass")])
        albums = [{"artist": "Various Artists", "title": "The Collected Works of Dek Bass", "appleMusicID": None}]
        b.add_elsewhere(albums, {}, b.dt.datetime.now(b.dt.timezone.utc), [0], by_hand=by_hand)
        self.assertEqual(albums[0]["elsewhere"], {"url": "https://baalti.bandcamp.com/album/competition-sound",
                                                  "site": "Bandcamp", "page": True, "note": "A scene, not one record.",
                                                  "tracks": []})


if __name__ == "__main__":
    unittest.main()


class BandcampCoverTests(unittest.TestCase):
    def test_a_bandcamp_page_gives_the_cover_the_cover_art_archive_lacks(self):
        page = b'<head><meta property="og:image" content="https://f4.bcbits.com/img/a3086820908_5.jpg"></head>'
        asked = []

        def fetch(url, **_):
            asked.append(url)
            return page

        real = (feed.fetch, feed.allowed, b.time.sleep)
        feed.fetch, feed.allowed, b.time.sleep = fetch, (lambda url: True), (lambda _: None)
        try:
            now = b.dt.datetime.now(b.dt.timezone.utc)
            cache = {feed.key("Zoë Mc Pherson", "3OK"): {"at": b.stamp(now), "found": {
                "url": "https://svbkvlt.bandcamp.com/album/3ok", "site": "Bandcamp", "page": True, "tracks": []}}}
            albums = [{"artist": "Zoë Mc Pherson", "title": "3OK", "appleMusicID": None, "artworkURL": None}]
            b.add_elsewhere(albums, cache, now, [5], by_hand={})
            self.assertEqual(albums[0]["artworkURL"], "https://f4.bcbits.com/img/a3086820908_5.jpg")
            albums[0]["artworkURL"] = None
            b.add_elsewhere(albums, cache, now, [5], by_hand={})            # kept: the page isn't read again
            self.assertEqual(len(asked), 1)
            self.assertEqual(albums[0]["artworkURL"], "https://f4.bcbits.com/img/a3086820908_5.jpg")
            self.assertIsNone(b.bandcamp_cover("https://bandcamp.com/search?q=3OK"))   # only album pages
        finally:
            feed.fetch, feed.allowed, b.time.sleep = real

    def test_a_link_copied_by_hand_gets_its_bandcamp_cover_too(self):
        page = b'<meta property="og:image" content="https://f4.bcbits.com/img/a111_5.jpg">'
        asked = []
        real = (feed.fetch, feed.allowed, b.time.sleep)
        feed.fetch, feed.allowed, b.time.sleep = (lambda url, **_: asked.append(url) or page), (lambda url: True), (lambda _: None)
        try:
            now = b.dt.datetime.now(b.dt.timezone.utc)
            by_hand = {feed.key("Various Artists", "Dek Bass"): {"url": "https://baalti.bandcamp.com/album/dek-bass",
                                                                 "site": "Bandcamp", "page": True}}
            cache = {}
            for _ in range(2):
                albums = [{"artist": "Various Artists", "title": "Dek Bass", "appleMusicID": None, "artworkURL": None}]
                b.add_elsewhere(albums, cache, now, [5], by_hand=by_hand)
                self.assertEqual(albums[0]["artworkURL"], "https://f4.bcbits.com/img/a111_5.jpg")
            self.assertEqual(len(asked), 1)                                   # read once, then kept
            self.assertNotIn(feed.key("Various Artists", "Dek Bass"), cache)  # MusicBrainz's own record is left alone
            # A page that couldn't be read is asked again later, not given up on for good.
            failed = {}
            feed.fetch = lambda url, **_: (_ for _ in ()).throw(OSError("timed out"))
            b.add_elsewhere([{"artist": "Various Artists", "title": "Dek Bass", "appleMusicID": None, "artworkURL": None}],
                            failed, now, [5], by_hand=by_hand)
            feed.fetch = lambda url, **_: page
            later = [{"artist": "Various Artists", "title": "Dek Bass", "appleMusicID": None, "artworkURL": None}]
            b.add_elsewhere(later, failed, now, [5], by_hand=by_hand)
            self.assertIsNone(later[0]["artworkURL"])                         # not straight away
            b.add_elsewhere(later, failed, now + b.dt.timedelta(days=b.ELSEWHERE_DAYS), [5], by_hand=by_hand)
            self.assertEqual(later[0]["artworkURL"], "https://f4.bcbits.com/img/a111_5.jpg")
        finally:
            feed.fetch, feed.allowed, b.time.sleep = real



class AuditTests(unittest.TestCase):
    """Dec 12 2026 audit of every Best of the Year album: wrong records, a page's songs counted as albums, one record
    counted twice, and the mid-year page kept with the rules of its day."""

    def page(self):
        lists = [{"id": "npr-2026", "outlet": "NPR", "title": "t", "url": "u", "ranked": False, "size": 4},
                 {"id": "slant-2026", "outlet": "Slant", "title": "t", "url": "u", "ranked": True, "size": 20},
                 {"id": "nyt-a-2026", "outlet": "NYT", "title": "t", "url": "u", "ranked": True, "size": 10, "share": 0.3333}]
        def album(key, title, artist, aid, placements):
            return {"id": "2026:" + key, "title": title, "artist": artist, "year": "2026", "appleMusicID": aid,
                    "artworkURL": None, "genres": [], "points": 0, "lists": 0, "top10": 0, "firsts": 0, "placements": placements}
        return {"year": 2026, "soFar": True, "lists": lists, "albums": [
            album("urgh|mandyindiana", "URGH", "Mandy, Indiana", "1846434012", [{"list": "nyt-a-2026", "rank": 2}]),
            album("sowhat|muna", "So What", "MUNA", None, [{"list": "npr-2026"}]),
            album("indianaurgh|mandy", "Indiana, Urgh", "Mandy", None, [{"list": "slant-2026", "rank": 1}]),
            {**album("yourdaywillcome|chanelbeads", "Your Day Will Come", "Chanel Beads", "1796190717", [{"list": "slant-2026", "rank": 3}]),
             "year": "2024"},
            album("dayspass|leabertucci", "The Days Pass (Excerpt) [Radio Edit] - Single", "Lea Bertucci", "1878787714", [{"list": "slant-2026", "rank": 9}]),
        ]}

    def test_hand_kept_fixes(self):
        fixes = b.list_fixes(os.path.join(os.path.dirname(os.path.abspath(__file__)), "list_fixes.json"))
        self.assertEqual(fixes["apple"][feed.key("Mandy", "Indiana, Urgh")], "1846434012")
        self.assertIn(feed.key("Wingdings", "Wingdings"), fixes["listNames"])
        self.assertTrue(b.left_out(fixes, "npr-2026", "MUNA", "So What"))
        self.assertFalse(b.left_out(fixes, "npr-music-2026", "MUNA", "So What"))   # only on the list it's named for
        self.assertTrue(b.left_out(fixes, "any-list", "sent weekly", "and subscribe to the"))  # every list

    def test_a_record_dated_years_before_the_list_is_not_its_pick(self):
        self.assertTrue(b.in_year({"year": "2025"}, 2026))
        self.assertTrue(b.in_year({"year": "2027"}, 2026))
        self.assertFalse(b.in_year({"year": "2024"}, 2026))
        self.assertTrue(b.in_year({"year": ""}, 2026))  # Apple gave no date: nothing to go on
        self.assertTrue(b.an_excerpt({"album": "The Days Pass (Excerpt) [Radio Edit] - Single"}, "The Days Pass"))
        self.assertFalse(b.an_excerpt({"album": "Evergreen In Your Mind - Single"}, "Evergreen In Your Mind"))

    def test_this_years_record_of_the_same_name(self):
        """Chanel Beads named their 2026 album after their 2024 one: the search finds 2024's."""
        old = {"id": "1796190717", "album": "Your Day Will Come", "artist": "Chanel Beads", "year": "2024", "artwork": "", "genre": "Alternative"}
        new = {"wrapperType": "collection", "collectionId": 1891413506, "collectionName": "Your Day Will Come",
               "artistName": "Chanel Beads", "releaseDate": "2026-06-26T07:00:00Z"}
        real = feed.apple_lookup, feed.fetch, feed.time.sleep
        feed.apple_lookup = lambda *a, **k: old
        feed.time.sleep = lambda s: None
        feed.fetch = lambda url, **_: json.dumps({"results": [{"artistName": "Chanel Beads", "artistId": 1}]} if "musicArtist" in url
                                                 else {"results": [{**new, "collectionId": 1796190717, "releaseDate": "2024-04-19T07:00:00Z"}, new]})
        try:
            cache, budget = {}, [5]
            finder = b.Finder(cache, budget, {"apple": {}, "notAlbums": {}, "listNames": set()})
            self.assertEqual(finder.find("yourdaywillcome|chanelbeads", "Chanel Beads", "Your Day Will Come", 2026)["id"], "1891413506")
            self.assertEqual(budget[0], 3)
            feed.fetch = lambda url, **_: (_ for _ in ()).throw(AssertionError("asked again"))
            self.assertEqual(finder.find("yourdaywillcome|chanelbeads", "Chanel Beads", "Your Day Will Come", 2026)["id"], "1891413506")
            # An artist with no record of that name from about then: not found, rather than a record from years before.
            feed.apple_lookup = lambda *a, **k: {**old, "album": "Wingdings - EP", "artist": "Wingdings", "year": "2019"}
            today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            nothing = b.Finder({"y2026|wingdings|wingdings": {"missAt": today}}, [5], finder.fixes)
            self.assertIsNone(nothing.find("wingdings|wingdings", "Wingdings", "Wingdings", 2026))
        finally:
            feed.apple_lookup, feed.fetch, feed.time.sleep = real

    def test_this_years_record_not_found_is_looked_for_again_later(self):
        """A look for this year's record that finds none is asked again after a couple of days, as a search's miss is:
        the old record the search found is kept for good, so a kept miss would hide the new one once Apple has it."""
        old = {"id": "1796190717", "album": "Your Day Will Come", "artist": "Chanel Beads", "year": "2024", "artwork": "", "genre": "Alternative"}
        new = {"wrapperType": "collection", "collectionId": 1891413506, "collectionName": "Your Day Will Come",
               "artistName": "Chanel Beads", "releaseDate": "2026-06-26T07:00:00Z"}
        albums = {"results": [{**new, "collectionId": 1796190717, "releaseDate": "2024-04-19T07:00:00Z"}]}
        real = feed.apple_lookup, feed.fetch, feed.time.sleep
        feed.apple_lookup = lambda *a, **k: old
        feed.time.sleep = lambda s: None
        feed.fetch = lambda url, **_: json.dumps({"results": [{"artistName": "Chanel Beads", "artistId": 1}]} if "musicArtist" in url
                                                 else albums)
        try:
            cache, budget = {feed.key("Chanel Beads", "Your Day Will Come"): old}, [5]  # the search's old record, kept
            finder = b.Finder(cache, budget, {"apple": {}, "notAlbums": {}, "listNames": set()})
            self.assertIsNone(finder.find("yourdaywillcome|chanelbeads", "Chanel Beads", "Your Day Will Come", 2026))
            self.assertIn("missAt", cache["y2026|yourdaywillcome|chanelbeads"])
            self.assertEqual(budget[0], 4)
            spent = budget[0]
            albums["results"].append(new)  # Apple Music has the new record now
            self.assertIsNone(finder.find("yourdaywillcome|chanelbeads", "Chanel Beads", "Your Day Will Come", 2026))
            self.assertEqual(budget[0], spent)  # a fresh miss isn't asked again
            two_days_ago = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=b.THIS_YEARS_RETRY_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
            cache["y2026|yourdaywillcome|chanelbeads"] = {"missAt": two_days_ago}
            self.assertEqual(finder.find("yourdaywillcome|chanelbeads", "Chanel Beads", "Your Day Will Come", 2026)["id"], "1891413506")
            self.assertEqual(budget[0], spent - 1)
            cache["y2026|yourdaywillcome|chanelbeads"] = {}  # a miss kept with no date is asked again too
            self.assertEqual(finder.find("yourdaywillcome|chanelbeads", "Chanel Beads", "Your Day Will Come", 2026)["id"], "1891413506")
        finally:
            feed.apple_lookup, feed.fetch, feed.time.sleep = real

    def test_a_kept_page_is_tidied_and_one_record_counted_twice_is_one_entry(self):
        page = self.page()
        b.settle(page)
        fixes = {"apple": {"indianaurgh|mandy": "1846434012"}, "notAlbums": {"sowhat|muna": {"npr-2026"}}, "listNames": set()}
        found = {"indianaurgh|mandy": {"id": "1846434012", "album": "URGH", "artist": "Mandy, Indiana", "year": "2026", "artwork": "a", "genre": "Rock"},
                 "yourdaywillcome|chanelbeads": {"id": "1891413506", "album": "Your Day Will Come", "artist": "Chanel Beads", "year": "2026", "artwork": "c", "genre": "Pop"}}
        asked = []

        def find(key, artist, title, year):
            asked.append((key, title))
            return found.get(key)
        now = b.dt.datetime(2026, 12, 12, tzinfo=b.dt.timezone.utc)
        b.tidy(page, 2026, fixes, find, {}, now, [0])
        self.assertNotIn("sowhat|muna", [a["id"].split(":")[1] for a in page["albums"]])   # NPR's song is gone
        self.assertEqual(next(l for l in page["lists"] if l["id"] == "npr-2026")["size"], 3)  # and its list a line shorter
        chanel = next(a for a in page["albums"] if "chanelbeads" in a["id"])
        self.assertEqual(chanel["appleMusicID"], "1891413506")
        lea = next(a for a in page["albums"] if "leabertucci" in a["id"])
        self.assertIsNone(lea["appleMusicID"])                                   # the radio edit isn't the album
        self.assertEqual(lea["title"], "The Days Pass")                          # shown under the album's name
        self.assertIn(("dayspass|leabertucci", "The Days Pass"), asked)          # asked for under the album's name
        self.assertNotIn("urgh|mandyindiana", [k for k, _ in asked])             # a sound match isn't asked about again
        self.assertEqual(b.same_record_twice(page["albums"]), 1)
        b.settle(page)
        urgh = [a for a in page["albums"] if a["appleMusicID"] == "1846434012"]
        self.assertEqual(len(urgh), 1)
        # Slant's #1 (10) and a third of the Times' #2 (8 / 3) together, ahead of the rest.
        self.assertEqual((urgh[0]["points"], urgh[0]["lists"], urgh[0]["firsts"], page["albums"][0] is urgh[0]), (13, 2, 1, True))

    def test_an_album_one_list_spells_twice_is_one(self):
        def album(artist, title, apple=None, rank=None, lists=("one",)):
            return {"artist": artist, "title": title, "appleMusicID": apple,
                    "placements": [{"list": name, **({"rank": rank} if rank else {})} for name in lists]}
        albums = [album("Teen Suicide", "Nude descending a staircase headless", rank=22),
                  album("Teen Suicide", "Nude descending staircase headless", "1867892454", rank=22),
                  album("Cecil Taylor New Unit", "Words and Music: The Last Bandstand"),
                  album("Cecil Taylor New Unit", "Words & Music: The Last Bandstand"),
                  album("Fucked Up", "Live, Volume 1"), album("Fucked Up", "Live, Volume 2"),      # two records
                  album("Wire", "Live in Chicago Volume I"), album("Wire", "Live in Chicago Volume II"),
                  album("Low", "Songs, Side A"), album("Low", "Songs, Side B"),
                  album("Mekons", "Horror", "1"), album("Mekons", "Horrors", "2"),                  # Apple has both
                  album("Sadurn", "The Underworld"), album("Sadurn", "The Underworlds", lists=("two",)),
                  album("Sadurn", "The Underworldz", lists=("one", "two"))]                         # not one list's alone
        self.assertEqual(b.spelt_twice(albums), 2)
        self.assertEqual([a["title"] for a in albums][:2], ["Nude descending staircase headless", "Words and Music: The Last Bandstand"])
        self.assertEqual(len(albums), 13)

    def test_settling_a_page_keeps_its_order(self):
        page = self.page()
        b.settle(page)
        once = [(a["id"], a["points"]) for a in page["albums"]]
        b.settle(page)
        self.assertEqual([(a["id"], a["points"]) for a in page["albums"]], once)
        self.assertEqual(b.exact_share(0.3333), 1 / 3)


class EveryAlbumTests(unittest.TestCase):
    """lists.json's first MAX_ALBUMS, and the year's own file with all of them."""

    def run_main(self, folder, lists, apple, year=2026, month=12, lookups=200):
        """One run of the job over `lists`, with Apple answering from `apple` ({title: id}, None for a look-up that
        fails). Returns (lists.json, the year's own file, the titles asked about in order)."""
        asked = []

        def lookup(artist, title, cache, *_, **__):
            k = b.feed.key(artist, title)
            if k in cache:
                return cache[k] if "id" in cache[k] else None
            asked.append(title)
            if title in apple and apple[title] is None:
                return None  # turned away: not kept
            cache[k] = ({"id": apple[title], "artist": artist, "album": title, "artwork": "a", "year": str(year), "genre": "Rock",
                         "checked": True} if title in apple
                        else {"missAt": b.stamp(dt.datetime.now(dt.timezone.utc)), "v": b.feed.MATCH_VERSION})
            return cache[k] if "id" in cache[k] else None

        class Clock(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(year, month, 20, tzinfo=tz)
        clock = types.SimpleNamespace(datetime=Clock, timezone=dt.timezone, timedelta=dt.timedelta)
        with unittest.mock.patch.multiple(b, OUTPUT=os.path.join(folder, "lists.json"), MEMORY=os.path.join(folder, "memory.json"),
                                          MAX_ALBUMS=2, MAX_LOOKUPS=lookups, YEAR_END_FROM=1, SO_FAR_FROM=1, MIN_ENTRIES=1, dt=clock,
                                          lists_in_feeds=lambda years: [], elsewhere=lambda artist, title: None,
                                          list_fixes=lambda: {"apple": {}, "notAlbums": {}, "listNames": set()},
                                          gather=lambda y, *a, **k: [] if (k.get("so_far") or (len(a) > 4 and a[4]))
                                          else [dict(l) for l in lists.get(y, [])]), \
                unittest.mock.patch.multiple(b.feed, apple_lookup=lookup, playable_editions=lambda *a: 0), \
                unittest.mock.patch("builtins.print"):
            b.main()
        with open(os.path.join(folder, "lists.json")) as file:
            short = json.load(file)
        with open(os.path.join(folder, f"lists-{year}.json")) as file:
            return short, json.load(file), asked

    @staticmethod
    def a_list(name, *titles):
        return {"id": name, "outlet": name, "title": name, "url": "https://x.com/" + name, "ranked": True, "from": "file",
                "entries": [(i + 1, "Artist " + t, t) for i, t in enumerate(titles)]}

    def test_the_page_is_cut_and_the_years_own_file_has_them_all(self):
        with tempfile.TemporaryDirectory() as folder:
            lists = {2026: [self.a_list("one", "Alpha", "Bravo", "Charlie", "Delta")], 2025: [self.a_list("old", "Echo", "Foxtrot", "Golf")]}
            short, full, asked = self.run_main(folder, lists, {"Alpha": "1", "Charlie": "3"})
            page = next(y for y in short["years"] if y["year"] == 2026)
            self.assertEqual([a["title"] for a in page["albums"]], ["Alpha", "Bravo"])
            self.assertEqual(page["total"], 4)
            self.assertEqual([y["year"] for y in full["years"]], [2026])
            self.assertEqual([a["title"] for a in full["years"][0]["albums"]], ["Alpha", "Bravo", "Charlie", "Delta"])
            self.assertEqual(full["years"][0]["albums"][:2], page["albums"])
            self.assertEqual(full["years"][0]["albums"][2]["appleMusicID"], "3")
            self.assertIn("bandcamp.com/search", full["years"][0]["albums"][3]["elsewhere"]["url"])
            self.assertEqual(short["generatedAt"], full["generatedAt"])
            # The newest page's albums first, then last year's, and only then the ones past each page's end.
            self.assertEqual(asked, ["Alpha", "Bravo", "Echo", "Foxtrot", "Charlie", "Delta", "Golf"])

    def test_the_rest_get_only_the_look_ups_left(self):
        with tempfile.TemporaryDirectory() as folder:
            lists = {2026: [self.a_list("one", "Alpha", "Bravo", "Charlie", "Delta")]}
            found = {"Alpha": "1", "Bravo": "2", "Charlie": "3", "Delta": "4"}
            _, full, asked = self.run_main(folder, lists, found, lookups=3)
            self.assertEqual(asked, ["Alpha", "Bravo", "Charlie"])
            self.assertIsNone(full["years"][0]["albums"][3]["appleMusicID"])
            _, full, asked = self.run_main(folder, lists, found, lookups=3)  # the next run goes on from there
            self.assertEqual(asked, ["Delta"])
            self.assertEqual([a["appleMusicID"] for a in full["years"][0]["albums"]], ["1", "2", "3", "4"])

    def test_the_rest_stop_when_apple_turns_look_ups_away(self):
        with tempfile.TemporaryDirectory() as folder:
            titles = ["Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot", "Golf"]
            _, _, asked = self.run_main(folder, {2026: [self.a_list("one", *titles)]}, {"Alpha": "1", "Bravo": "2", **dict.fromkeys(titles[2:])})
            self.assertEqual(asked, titles[:5])

    def test_a_record_past_the_end_adds_its_votes_to_the_page(self):
        with tempfile.TemporaryDirectory() as folder:
            lists = {2026: [self.a_list("one", "Alpha", "Bravo", "Charlie"), self.a_list("two", "Charlie (Deluxe)")]}
            lists[2026][1]["entries"] = [(30, "Artist Bravo & Friend", "Bravo Too")]
            short, full, _ = self.run_main(folder, lists, {"Alpha": "1", "Bravo": "2", "Bravo Too": "2"})
            bravo = short["years"][0]["albums"][1]
            self.assertEqual((bravo["title"], bravo["lists"], bravo["points"]), ("Bravo", 2, 9))
            self.assertEqual(full["years"][0]["total"], 3)

    def test_a_year_no_longer_built_keeps_its_every_album(self):
        with tempfile.TemporaryDirectory() as folder:
            self.run_main(folder, {2025: [self.a_list("one", "Alpha", "Bravo", "Charlie")]}, {}, year=2025)
            # A year and more later the page is kept as it was, read back from the files.
            self.run_main(folder, {2027: [self.a_list("new", "Zulu")]}, {}, year=2027)
            with open(os.path.join(folder, "lists-2025.json")) as file:
                full = json.load(file)
            with open(os.path.join(folder, "lists.json")) as file:
                short = next(y for y in json.load(file)["years"] if y["year"] == 2025)
            self.assertEqual([a["title"] for a in full["years"][0]["albums"]], ["Alpha", "Bravo", "Charlie"])
            self.assertEqual((len(short["albums"]), short["total"]), (2, 3))

    def test_a_miss_past_the_end_is_asked_about_again_after_two_weeks_out_of_the_budget(self):
        real = b.feed.apple_lookup
        asked = []
        b.feed.apple_lookup = lambda artist, title, *a, **k: asked.append(title)
        try:
            def missed(days):
                return {"missAt": b.stamp(dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)), "v": b.feed.MATCH_VERSION}
            cache, budget = {b.feed.key("A", "Song Cycle"): missed(b.REST_RETRY_DAYS - 1)}, [1]
            finder = b.Finder(cache, budget, {"apple": {}, "notAlbums": {}, "listNames": set()})
            self.assertIsNone(finder.find_rest("songcycle|a", "A", "Song Cycle", 2026))
            self.assertEqual((asked, budget), ([], [1]))
            cache[b.feed.key("A", "Song Cycle")] = missed(b.REST_RETRY_DAYS)
            finder.find_rest("songcycle|a", "A", "Song Cycle", 2026)
            self.assertEqual((asked, budget), (["Song Cycle"], [0]))
            finder.find_rest("songcycle|a", "A", "Song Cycle", 2026)  # nothing left to ask with
            self.assertEqual(asked, ["Song Cycle"])
        finally:
            b.feed.apple_lookup = real
