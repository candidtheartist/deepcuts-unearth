import unittest

from build_labels import about, article, best_known, choose, credit, due, extracts, logo_file, logo_url, plain, records, wikidata_id


class LabelNames(unittest.TestCase):
    def test_records_on_the_end_doesnt_matter(self):
        self.assertEqual(plain("Sub Pop Records"), "sub pop")
        self.assertEqual(plain("Domino Recording Co."), "domino")
        self.assertEqual(plain("[PIAS]"), "pias")
        # A name that is only such a word keeps it.
        self.assertEqual(plain("Music"), "music")

    def test_the_only_label_with_the_name_is_chosen(self):
        candidates = [
            {"id": "a", "name": "Epitaph", "type": "Original Production"},
            {"id": "b", "name": "Epitaph Records", "type": "Holding"},
            {"id": "c", "name": "Epitaph Europe", "type": "Imprint"},
        ]
        self.assertEqual(choose("Epitaph Records", candidates), "a")

    def test_a_holding_company_counts_when_nothing_else_has_the_name(self):
        self.assertEqual(choose("Thrill Jockey Records", [{"id": "h", "name": "Thrill Jockey Records", "type": "Holding"}]), "h")

    def test_same_named_labels_are_told_apart_by_whos_putting_records_out(self):
        candidates = [
            {"id": "old", "name": "Young", "type": "Original Production"},
            {"id": "live", "name": "Young", "type": "Original Production"},
            {"id": "other", "name": "Young Money", "type": "Original Production"},
        ]
        self.assertIsNone(choose("Young", candidates))
        self.assertEqual(choose("Young", candidates, {"old": 0, "live": 33}), "live")
        # Too close to call is left for a person.
        self.assertIsNone(choose("Young", candidates, {"old": 20, "live": 33}))

    def test_nothing_with_the_name_is_nothing(self):
        self.assertIsNone(choose("BPitch Berlin", [{"id": "x", "name": "BPitch Control", "type": None}]))


class Records(unittest.TestCase):
    def release(self, group, title, date, barcode=None, artists=(("Sunn O)))", ""),)):
        return {"id": title + str(date), "title": title, "date": date, "barcode": barcode,
                "release-group": {"id": group, "title": title},
                "artist-credit": [{"name": name, "joinphrase": join} for name, join in artists]}

    def test_editions_of_one_record_become_one_entry_with_every_barcode(self):
        found = records([
            self.release("g1", "Glory Black", "2026-03-06", "098787170566"),
            self.release("g1", "Glory Black", "2026-03-01", "098787965360"),
            self.release("g1", "Glory Black", "2026-03-06"),
            self.release("g2", "Older", "2025-11-02"),
        ])
        self.assertEqual([r["title"] for r in found], ["Glory Black", "Older"])
        self.assertEqual(found[0]["date"], "2026-03-01")
        self.assertEqual(found[0]["upcs"], ["098787170566", "098787965360"])
        self.assertEqual(found[1]["upcs"], [])

    def test_artists_are_joined_the_way_theyre_credited(self):
        release = self.release("g", "What of Our Nature", "2025-11-21", artists=(("Haley Heynderickx", " & "), ("Max García Conover", "")))
        self.assertEqual(credit(release), "Haley Heynderickx & Max García Conover")

    def test_a_record_with_no_artist_is_left_out(self):
        self.assertEqual(records([self.release("g", "Untitled", "2026-01-01", artists=())]), [])


class Build(unittest.TestCase):
    def test_a_label_with_no_apple_music_page_keeps_its_other_spellings(self):
        import datetime
        import build_labels
        asked, wikidata, popular = build_labels.releases_of, build_labels.add_wikidata, build_labels.add_popular
        build_labels.releases_of = lambda mbid, today, years=1: []
        # Neither is what this is about, and both would go out to the network.
        build_labels.add_wikidata = lambda out, labels, kept: None
        build_labels.add_popular = lambda out, kept, today: None
        try:
            out, failed = build_labels.build([
                {"name": "Island Records", "mbid": "a", "aka": ["Universal-Island Records Ltd."]},
                {"name": "Sub Pop Records", "mbid": "b", "appleMusicID": "1544001416"},
                {"name": "Not Resolved"},
            ], {}, datetime.date(2026, 10, 6))
        finally:
            build_labels.releases_of, build_labels.add_wikidata, build_labels.add_popular = asked, wikidata, popular
        self.assertEqual(failed, 0)
        self.assertEqual(out[0], {"name": "Island Records", "mbid": "a", "releases": [], "aka": ["Universal-Island Records Ltd."]})
        self.assertNotIn("aka", out[1])
        self.assertEqual(len(out), 2)


    def test_a_quiet_label_is_looked_at_over_two_years(self):
        import datetime
        import build_labels
        asked, made = build_labels.releases_of, build_labels.records
        wikidata, popular = build_labels.add_wikidata, build_labels.add_popular
        build_labels.releases_of = lambda mbid, today, years=1: ["r"] * (1 if years == 1 else 4)
        build_labels.records = lambda found: list(found)
        build_labels.add_wikidata = lambda out, labels, kept: None
        build_labels.add_popular = lambda out, kept, today: None
        try:
            out, _ = build_labels.build([{"name": "Soulection", "mbid": "s"}], {}, datetime.date(2026, 12, 2))
        finally:
            build_labels.releases_of, build_labels.records = asked, made
            build_labels.add_wikidata, build_labels.add_popular = wikidata, popular
        self.assertEqual(len(out[0]["releases"]), 4)


class LongLists(unittest.TestCase):
    def test_a_busy_label_is_asked_for_in_halves(self):
        import datetime
        import build_labels
        # 600 releases, one a day: more than MusicBrainz will page through in one go.
        start = datetime.date(2025, 1, 1)
        days = [(start + datetime.timedelta(days=n)).isoformat() for n in range(600)]
        asked = []

        def ask(path, query, limit, offset):
            since, until = query.split("date:[")[1].rstrip("]").split(" TO ")
            asked.append((since, until, offset))
            inside = [day for day in days if since <= day <= until]
            self.assertLess(offset, build_labels.MOST_PER_ASK)
            return {"count": len(inside), "releases": [{"id": day} for day in inside[offset:offset + limit]]}

        real = build_labels.ask
        build_labels.ask = ask
        try:
            found = build_labels.between("x", start, start + datetime.timedelta(days=599))
        finally:
            build_labels.ask = real
        self.assertEqual(sorted(r["id"] for r in found), days)



class Logos(unittest.TestCase):
    def test_the_wikidata_id_comes_from_musicbrainzs_links(self):
        label = {"relations": [
            {"type": "official site", "url": {"resource": "https://warp.net/"}},
            {"type": "wikidata", "url": {"resource": "https://www.wikidata.org/wiki/Q1312934"}},
        ]}
        self.assertEqual(wikidata_id(label), "Q1312934")
        self.assertEqual(wikidata_id({"relations": []}), "")
        self.assertEqual(wikidata_id({}), "")

    def test_the_logo_is_wikidatas_logo_image(self):
        entity = {"claims": {"P154": [{"mainsnak": {"datavalue": {"value": "Warp Records logo.svg"}}}]}}
        self.assertEqual(logo_file(entity), "Warp Records logo.svg")
        self.assertIsNone(logo_file({"claims": {"P18": []}}))
        # A claim that says "no value" has nothing to show.
        self.assertIsNone(logo_file({"claims": {"P154": [{"mainsnak": {"snaktype": "novalue"}}]}}))

    def test_the_address_asks_commons_for_a_picture_of_the_file(self):
        self.assertEqual(logo_url("Logo for 300 Entertainment.svg"),
                         "https://commons.wikimedia.org/wiki/Special:FilePath/Logo_for_300_Entertainment.svg?width=330")
        self.assertIn("Def%20Jam".replace("%20", "_"), logo_url("Def Jam & Co.png"))
        self.assertIn("%26", logo_url("Def Jam & Co.png"))



class WriteUps(unittest.TestCase):
    def test_the_article_is_the_english_wikipedia_one(self):
        self.assertEqual(article({"sitelinks": {"enwiki": {"site": "enwiki", "title": "Warp Records"}}}), "Warp Records")
        self.assertEqual(article({"sitelinks": {"enwiki": {"site": "enwiki", "title": "Warp Records", "badges": []}}}), "Warp Records")
        self.assertIsNone(article({"sitelinks": {}}))
        self.assertIsNone(article({}))

    def test_a_link_wikidata_marks_as_a_redirect_isnt_the_labels_article(self):
        # Backwoodz Studioz's link goes to a page that redirects to billy woods; Monkeytown's to Modeselektor.
        for badge in ("Q70894304", "Q70893996"):
            entity = {"sitelinks": {"enwiki": {"site": "enwiki", "title": "Backwoodz Studioz", "badges": [badge]}}}
            self.assertIsNone(article(entity))

    def test_a_short_opening_is_kept_whole_with_its_paragraphs_apart(self):
        text = "Warp Records is a British independent record label founded in Sheffield in 1989.\nWarp began as a record shop in 1987.\n"
        self.assertEqual(about(text), "Warp Records is a British independent record label founded in Sheffield in 1989.\n\nWarp began as a record shop in 1987.")

    def test_a_long_opening_stops_at_the_end_of_a_sentence(self):
        sentence = "Columbia Records is an American record label owned by Sony Music Entertainment. "
        cut = about(sentence * 30, most=300)
        self.assertLessEqual(len(cut), 300)
        self.assertTrue(cut.endswith("Entertainment."))
        # A second paragraph that doesn't fit is cut the same way, or left off.
        two = about(sentence.strip() + "\n" + sentence * 30, most=200)
        self.assertTrue(two.endswith("Entertainment."))
        self.assertLessEqual(len(two), 204)

    def test_a_pronunciation_left_in_brackets_is_taken_out(self):
        text = "Arista Records ( ARR-ist-ə) is an American record label owned by Sony Music Entertainment () since 2004."
        self.assertEqual(about(text), "Arista Records is an American record label owned by Sony Music Entertainment since 2004.")
        # Ordinary brackets stay.
        kept = "Warner Records Inc. (known as Warner Bros. Records Inc. until 2019) is an American record label."
        self.assertEqual(about(kept), kept)

    def test_what_a_stripped_pronunciation_or_footnote_leaves_behind_is_tidied(self):
        text = "Anjunabeats (, an-JOO-nə-beets) is a British record label started in 2000 by Above & Beyond."
        self.assertEqual(about(text), "Anjunabeats is a British record label started in 2000 by Above & Beyond.")
        text = "Resonance Records has also released recordings by Charles Mingus and Jaco Pastorius ."
        self.assertEqual(about(text), "Resonance Records has also released recordings by Charles Mingus and Jaco Pastorius.")
        kept = "World Circuit celebrated its 20th anniversary by releasing World Circuit Presents..., a retrospective."
        self.assertEqual(about(kept), kept)

    def test_nothing_much_is_nothing(self):
        self.assertIsNone(about(""))
        self.assertIsNone(about(None))
        self.assertIsNone(about("A label."))

    def test_answers_are_filed_under_the_title_asked_for(self):
        answer = {"normalized": [{"from": "warp (record label)", "to": "Warp (record label)"}],
                  "redirects": [{"from": "Warp (record label)", "to": "Warp Records"}],
                  "pages": {"1": {"title": "Warp Records", "extract": "Warp."}, "2": {"title": "4AD", "extract": "4AD."},
                            "-1": {"title": "Nothing Here", "missing": ""}}}
        self.assertEqual(extracts(["warp (record label)", "4AD", "Nothing Here"], answer, by_hand={"warp (record label)"}),
                         {"warp (record label)": "Warp.", "4AD": "4AD."})

    def test_a_redirect_is_followed_only_for_an_article_named_by_hand(self):
        answer = {"redirects": [{"from": "Backwoodz Studioz", "to": "Billy Woods"}],
                  "pages": {"1": {"title": "Billy Woods", "extract": "Billy Woods is a rapper."}, "2": {"title": "4AD", "extract": "4AD."}}}
        # From Wikidata: the page is about the founder, not the label.
        self.assertEqual(extracts(["Backwoodz Studioz", "4AD"], answer), {"4AD": "4AD."})
        # Named by hand in labels_list.json: someone checked it's the right article.
        self.assertEqual(extracts(["Backwoodz Studioz"], answer, by_hand={"Backwoodz Studioz"}), {"Backwoodz Studioz": "Billy Woods is a rapper."})
        # Only tidying the title ("warp records" to "Warp Records") isn't a redirect.
        tidied = {"normalized": [{"from": "warp records", "to": "Warp records"}], "pages": {"1": {"title": "Warp records", "extract": "Warp."}}}
        self.assertEqual(extracts(["warp records"], tidied), {"warp records": "Warp."})


class WikidataStep(unittest.TestCase):
    """add_wikidata as a whole, with Wikimedia's answers made up."""

    def run_step(self, labels, kept, entities, pages, credit=frozenset(), lagged=False):
        import build_labels
        real = build_labels.wiki
        self.asked = []

        def wiki(api, params):
            self.asked.append(api)
            if params["action"] == "wbgetentities":
                if lagged:
                    raise build_labels.Lagged("www.wikidata.org is behind")
                return {"entities": {i: entities[i] for i in params["ids"].split("|") if i in entities}}
            titles = params["titles"].split("|")
            if api == build_labels.COMMONS_API:
                return {"query": {"pages": {str(n): {"title": t, "imageinfo": [{"extmetadata": {"AttributionRequired": {
                    "value": "true" if t[5:] in credit else "false"}}}]} for n, t in enumerate(titles)}}}
            return {"query": {"pages": {str(n): {"title": t, "extract": pages[t]} for n, t in enumerate(titles) if t in pages}}}

        build_labels.wiki = wiki
        try:
            out = [{"name": l["name"], "mbid": l["mbid"], "releases": [], **({"appleMusicID": l["appleMusicID"]} if l.get("appleMusicID") else {})}
                   for l in labels]
            build_labels.add_wikidata(out, labels, kept)
        finally:
            build_labels.wiki = real
        return {entry["name"]: entry for entry in out}

    def test_only_a_label_with_no_apple_music_page_gets_a_logo_but_every_label_gets_a_write_up(self):
        warp = "Warp Records is a British independent record label founded in Sheffield in 1989."
        sub = "Sub Pop is an American independent record label founded in Seattle in 1986."
        entity = lambda title, logo: {"claims": {"P154": [{"mainsnak": {"datavalue": {"value": logo}}}]},
                                      "sitelinks": {"enwiki": {"title": title}}}
        labels = [{"name": "Warp Records", "mbid": "w"}, {"name": "Sub Pop", "mbid": "s", "appleMusicID": "1"},
                  {"name": "Hand", "mbid": "h", "appleMusicID": "2", "logo": "https://example.com/hand.png"}]
        kept = {"w": {"wikidata": "Q1"}, "s": {"wikidata": "Q2", "logo": "https://example.com/old.png"}, "h": {"wikidata": ""}}
        out = self.run_step(labels, kept, {"Q1": entity("Warp Records", "Warp.svg"), "Q2": entity("Sub Pop", "Sub Pop.svg")},
                            {"Warp Records": warp, "Sub Pop": sub})
        self.assertIn("Warp.svg", out["Warp Records"]["logo"])
        # Apple Music has a page for Sub Pop: its own picture, not Wikidata's logo (one kept from before goes too).
        self.assertNotIn("logo", out["Sub Pop"])
        self.assertEqual(out["Sub Pop"]["about"], sub)
        self.assertEqual(out["Sub Pop"]["aboutURL"], "https://en.wikipedia.org/wiki/Sub_Pop")
        # A logo set by hand stays, page or not.
        self.assertEqual(out["Hand"]["logo"], "https://example.com/hand.png")
        # The article's title is kept, for days Wikidata is behind.
        self.assertEqual(out["Sub Pop"]["article"], "Sub Pop")

    def test_an_empty_article_named_by_hand_switches_the_write_up_off(self):
        entity = {"sitelinks": {"enwiki": {"title": "London Symphony Orchestra"}}}
        labels = [{"name": "LSO Live", "mbid": "l", "appleMusicID": "3", "wikipedia": ""}]
        kept = {"l": {"wikidata": "Q4", "about": "The London Symphony Orchestra (LSO) is a British ensemble based in London.",
                      "aboutURL": "https://en.wikipedia.org/wiki/London_Symphony_Orchestra"}}
        out = self.run_step(labels, kept, {"Q4": entity}, {"London Symphony Orchestra": "The London Symphony Orchestra is an orchestra."})
        self.assertNotIn("about", out["LSO Live"])
        self.assertNotIn("aboutURL", out["LSO Live"])

    def test_a_logo_that_needs_a_credit_isnt_kept(self):
        entity = {"claims": {"P154": [{"mainsnak": {"datavalue": {"value": "Mulogo.jpg"}}}]}, "sitelinks": {}}
        labels = [{"name": "Planet Mu", "mbid": "p"}]
        kept = {"p": {"wikidata": "Q3", "logo": "https://commons.wikimedia.org/wiki/Special:FilePath/Mulogo.jpg?width=330"}}
        out = self.run_step(labels, kept, {"Q3": entity}, {}, credit={"Mulogo.jpg"})
        self.assertNotIn("logo", out["Planet Mu"])
        self.assertIn("Mulogo.jpg", self.run_step(labels, kept, {"Q3": entity}, {})["Planet Mu"]["logo"])

    def test_while_wikidata_is_behind_the_kept_title_still_gets_a_fresh_write_up(self):
        labels = [{"name": f"Label {n}", "mbid": f"m{n}"} for n in range(60)]
        kept = {f"m{n}": {"wikidata": f"Q{n}", "logo": "https://example.com/kept.png"} for n in range(60)}
        kept["m0"].update({"article": "Warp Records", "about": "Old words about Warp Records, kept from yesterday.",
                           "aboutURL": "https://en.wikipedia.org/wiki/Warp_Records"})
        warp = "Warp Records is a British independent record label founded in Sheffield in 1989."
        out = self.run_step(labels, kept, {}, {"Warp Records": warp}, lagged=True)
        self.assertEqual(out["Label 0"]["about"], warp)
        self.assertEqual(out["Label 0"]["logo"], "https://example.com/kept.png")
        # Asked once, not once per batch of fifty: it said it's behind.
        self.assertEqual(self.asked.count(__import__("build_labels").WIKIDATA), 1)

    def test_commons_answers_are_filed_under_the_name_asked_for(self):
        from build_labels import unrestricted
        answer = {"normalized": [{"from": "File:warp logo.svg", "to": "File:Warp logo.svg"}],
                  "pages": {"1": {"title": "File:Warp logo.svg", "imageinfo": [{"extmetadata": {"AttributionRequired": {"value": "false"}}}]},
                            "2": {"title": "File:Mulogo.jpg", "imageinfo": [{"extmetadata": {"AttributionRequired": {"value": "true"}}}]},
                            "-1": {"title": "File:Gone.png", "missing": ""}}}
        self.assertEqual(unrestricted(["warp logo.svg", "Mulogo.jpg", "Gone.png"], answer), {"warp logo.svg"})

    def test_once_wikimedia_says_too_many_nothing_more_is_asked_this_run(self):
        import build_feed
        import build_labels
        asked, real = [], build_feed.fetch_once

        def refuse(url, *args, **kwargs):
            asked.append(url)
            raise build_feed.FetchError("The requested URL returned error: 429", 429)

        build_feed.fetch_once = refuse
        try:
            with self.assertRaises(build_feed.FetchError):
                build_labels.wiki(build_labels.WIKIPEDIA, {"action": "query", "titles": "Warp Records"})
            with self.assertRaises(RuntimeError):
                build_labels.wiki(build_labels.WIKIDATA, {"action": "wbgetentities", "ids": "Q1"})
            # And what Wikipedia was asked for is kept as it was, title by title.
            found, answered = build_labels.openings(["Warp Records"])
            self.assertEqual((found, answered), ({}, set()))
        finally:
            build_feed.fetch_once = real
            build_labels.WIKIMEDIA_REFUSED.clear()
        self.assertEqual(len(asked), 1)


class BestKnown(unittest.TestCase):
    @staticmethod
    def release(group, title, artist, date, barcode=None):
        release = {"id": group + date, "title": title, "date": date, "release-group": {"id": group, "title": title},
                   "artist-credit": [{"name": artist}]}
        if barcode:
            release["barcode"] = barcode
        return release

    def test_the_most_played_come_first_with_every_barcode(self):
        releases = [self.release("a", "Quiet One", "Plone", "1999-09-13", "1"),
                    self.release("b", "Big One", "Aphex Twin", "1996-11-04", "3"),
                    self.release("b", "Big One", "Aphex Twin", "1995-04-24", "2"),
                    self.release("c", "Unheard", "Nobody", "2001-01-01")]
        found = best_known(releases, {"a": 10, "b": 900})
        self.assertEqual([r["title"] for r in found], ["Big One", "Quiet One"])
        self.assertEqual(found[0], {"title": "Big One", "artist": "Aphex Twin", "date": "1995-04-24", "upcs": ["2", "3"]})

    def test_one_artist_doesnt_take_the_whole_list(self):
        releases = [self.release(str(n), f"Album {n}", "Bob Dylan", "1970-01-01") for n in range(6)]
        releases.append(self.release("x", "Kind of Blue", "Miles Davis", "1959-08-17"))
        releases.append(self.release("v", "Hits", "Various Artists", "1980-01-01"))
        counts = {str(n): 1000 - n for n in range(6)} | {"x": 5, "v": 5000}
        found = best_known(releases, counts, per_artist=2)
        self.assertEqual([r["title"] for r in found], ["Album 0", "Album 1", "Kind of Blue"])

    def test_its_worked_out_again_after_a_month_or_so(self):
        import datetime
        today = datetime.date(2026, 10, 7)
        entry = {"mbid": "00aa"}
        self.assertTrue(due(entry, {}, today))
        self.assertTrue(due(entry, {"popular": [], "popularAt": "nonsense"}, today))
        self.assertFalse(due(entry, {"popular": [], "popularAt": "2026-10-01"}, today))
        self.assertTrue(due(entry, {"popular": [], "popularAt": "2026-08-01"}, today))


if __name__ == "__main__":
    unittest.main()
