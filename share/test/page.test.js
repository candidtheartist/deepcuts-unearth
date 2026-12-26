import test from "node:test";
import assert from "node:assert/strict";
import { addresses, answer, ask, cover, lookUp, page, readAnswer, readPage, readPath, titleFromWords } from "../page.js";

const art = "https://is1-ssl.mzstatic.com/image/thumb/Music126/v4/dd/50/c7/cover.jpg/100x100bb.jpg";
const album = { wrapperType: "collection", collectionId: 1109714933, collectionName: "In Rainbows", artistName: "Radiohead", releaseDate: "2007-12-28T08:00:00Z", artworkUrl100: art };
const song = { wrapperType: "track", kind: "song", trackId: 1109715161, trackName: "Bodysnatchers", artistName: "Radiohead", collectionId: 1109714933, collectionName: "In Rainbows", releaseDate: "2007-10-10T12:00:00Z", artworkUrl100: art };
const artist = { wrapperType: "artist", artistId: 657515, artistName: "Radiohead", primaryGenreName: "Alternative" };

test("reads an id, with or without words", () => {
  assert.deepEqual(readPath(["1109714933"]), { id: "1109714933", words: "" });
  assert.deepEqual(readPath(["1109714933", "in-rainbows-radiohead"]), { id: "1109714933", words: "in-rainbows-radiohead" });
  assert.deepEqual(readPath(["1109714933", "<script>"]), { id: "1109714933", words: "" });
  for (const bad of [undefined, [], ["abc"], ["12/34"], ["1", "a", "b"], ["1".repeat(21)]]) assert.equal(readPath(bad), null);
});

test("words stand in for a title", () => {
  assert.equal(titleFromWords("in-rainbows-radiohead"), "In Rainbows Radiohead");
  assert.equal(titleFromWords(""), "");
});

test("covers come only from Apple's picture servers", () => {
  assert.equal(cover(art, 600), art.replace("100x100bb", "600x600bb"));
  assert.equal(cover("https://mzstatic.com.example.com/a/100x100bb.jpg", 600), null);
  assert.equal(cover("http://is1-ssl.mzstatic.com/a/100x100bb.jpg", 600), null);
  assert.equal(cover("nonsense", 600), null);
});

test("reads Apple's answers, and only the thing asked for", () => {
  assert.equal(readAnswer("album", "1109714933", { results: [album] }).year, "2007");
  assert.equal(readAnswer("song", "1109715161", { results: [song] }).albumID, 1109714933);
  assert.equal(readAnswer("artist", "657515", { results: [artist, album] }).art, art);
  assert.equal(readAnswer("album", "1", { results: [album] }), null);
  assert.equal(readAnswer("song", "1109714933", { results: [album] }), null);
  assert.equal(readAnswer("album", "1", {}), null);
});

const pageOf = (about) => `<html><head><script id=schema:x type="application/ld+json">${JSON.stringify(about)}</script></head><body>`;
const by = [{ name: "Radiohead" }];
const albumPage = pageOf({ name: "In Rainbows", url: "https://music.apple.com/us/album/in-rainbows/1109714933", image: art, datePublished: "2007-10-10", byArtist: by });
const songPage = pageOf({ name: "Bodysnatchers", url: "https://music.apple.com/us/song/bodysnatchers/1109715161", image: art, datePublished: "2007-10-10",
  audio: { byArtist: by, inAlbum: { name: "In Rainbows", url: "https://music.apple.com/us/album/in-rainbows/1109714933" } } });
const artistPage = pageOf({ name: "Radiohead", url: "https://music.apple.com/us/artist/radiohead/657515", image: art, genre: ["Alternative"] });

test("reads Apple Music's own pages, and only the thing asked for", () => {
  assert.deepEqual(readPage("album", "1109714933", albumPage), { title: "In Rainbows", art, artist: "Radiohead", year: "2007" });
  assert.deepEqual(readPage("song", "1109715161", songPage), { title: "Bodysnatchers", art, artist: "Radiohead", album: "In Rainbows", albumID: "1109714933", year: "2007" });
  assert.deepEqual(readPage("artist", "657515", artistPage), { title: "Radiohead", art, genre: "Alternative" });
  assert.equal(readPage("album", "1", albumPage), undefined);
  assert.equal(readPage("album", "1", "<html>Something else"), undefined);
});

test("Apple Music's page is read when the look-up turns us away", async (t) => {
  const asked = [];
  let there = () => new Response(albumPage);
  t.mock.method(globalThis, "fetch", async (address) => {
    asked.push(new URL(address).hostname);
    return asked.at(-1) === "itunes.apple.com" ? new Response("busy", { status: 403 }) : there();
  });
  assert.equal((await ask("album", "1109714933", "us")).title, "In Rainbows");
  assert.deepEqual(asked, ["itunes.apple.com", "music.apple.com"]);
  there = () => new Response("", { status: 404 });
  assert.equal(await ask("album", "1", "us"), null);
  there = () => new Response("", { status: 503 });
  assert.equal(await ask("album", "1", "us"), undefined);
});

test("asks where the visitor is, then the US", async () => {
  const asked = [];
  const asking = (answers) => async (kind, id, country) => { asked.push(country); return answers[country]; };
  assert.deepEqual(await lookUp("album", "1", "gb", asking({ gb: null, us: album })), { found: album, country: "us", failed: false });
  assert.deepEqual(asked, ["gb", "us"]);
  assert.deepEqual(await lookUp("album", "1", "gb", asking({ gb: undefined, us: album })), { found: album, country: "us", failed: true });
  assert.deepEqual(await lookUp("album", "1", "us", asking({ us: undefined })), { found: null, country: "us", failed: true });
  assert.equal((await lookUp("album", "1", "gb", asking({ gb: null, us: null }))).failed, false);
});

test("a song plays on its album", () => {
  const found = readAnswer("song", "1109715161", { results: [song] });
  assert.equal(addresses("song", "1109715161", "gb", found).listen, "https://music.apple.com/gb/album/1109714933?i=1109715161");
  assert.equal(addresses("artist", "657515", "us", {}).player, null);
  assert.equal(addresses("album", "1", "us", null).player, null);
});

test("the page has what a message shows, and nothing gets out of its place", () => {
  const found = { ...readAnswer("album", "1109714933", { results: [album] }), title: `"><script>alert(1)</script>` };
  const html = page({ kind: "album", id: "1109714933", words: "in-rainbows-radiohead", country: "us", found });
  assert.ok(!html.includes("<script>alert"));
  assert.ok(html.includes('property="og:image" content="https://is1-ssl.mzstatic.com/'));
  assert.ok(html.includes('href="deepcuts://open/album/1109714933/in-rainbows-radiohead"'));
});

test("the page still works when Apple can't be asked", () => {
  const html = page({ kind: "album", id: "1", words: "in-rainbows-radiohead", country: "us", found: null, failed: true });
  assert.ok(html.includes("<h1>In Rainbows Radiohead</h1>"));
  assert.ok(html.includes("https://music.apple.com/us/album/1"));
  assert.ok(html.includes("https://deepcuts.space/og.jpg"));
  assert.ok(!html.includes("<iframe"));
});

test("words aren't shown for something Apple says it doesn't have", () => {
  const html = page({ kind: "album", id: "1", words: "you-won-a-prize", country: "us", found: null, failed: false });
  assert.ok(html.includes("<h1>An album on Apple Music</h1>"));
  assert.ok(!html.includes("You Won A Prize"));
});

test("an address that isn't a link goes on to the rest of the site", async () => {
  const next = Symbol("the rest of the site");
  assert.equal(await answer({ params: { path: ["abc"] }, next: () => next }, "album"), next);
});

test("Apple failing gives a page kept only briefly", async (t) => {
  t.mock.method(globalThis, "fetch", async () => new Response("busy", { status: 403 }));
  const response = await answer({ params: { path: ["1", "hejira"] }, request: { cf: { country: "GB" } }, waitUntil() {} }, "album");
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("Cache-Control"), "public, max-age=300");
  assert.ok((await response.text()).includes("<h1>Hejira</h1>"));
});
