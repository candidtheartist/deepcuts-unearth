// The page behind a Deep Cuts link (deepcuts.space/album/<id>/<words>, /song/…, /artist/…), for anyone whose phone
// doesn't open it in the app: the cover, the title, Apple Music's own player and a way to Apple Music. Messages and
// other apps read the same page for the picture and title they show with the link. See README.md.

/** The number in the app's App Store address. Empty until Deep Cuts is out: the page then says it's coming soon. */
export const APP_STORE_ID = "";

const SITE = "https://deepcuts.space";
/** How long Apple's answer about an album, song or artist is kept, in seconds. */
const KEEP_FOUND = 24 * 60 * 60;
/** And how long a "not here" is, or a failure, so a busy spell at Apple's end doesn't stick. */
const KEEP_MISSING = 5 * 60;
/** How long Apple gets to answer, all told, before the page goes ahead without it. */
const PATIENCE = 6000;

/** The id and words of a link's path after its kind, or null if it isn't one of ours. */
export function readPath(parts) {
  const [id, words = "", ...rest] = parts ?? [];
  if (rest.length || !/^[0-9]{1,20}$/.test(id ?? "")) return null;
  return { id, words: /^[a-z0-9-]{1,200}$/.test(words) ? words : "" };
}

/** What the page says when Apple can't be asked: the link's own words, "radiohead-in-rainbows" → "Radiohead In Rainbows". */
export function titleFromWords(words) {
  return words.split("-").filter(Boolean).map((word) => word[0].toUpperCase() + word.slice(1)).join(" ");
}

const escapes = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
export const escape = (text) => String(text).replace(/[&<>"']/g, (c) => escapes[c]);

/** A cover from Apple's answer at the size asked for. Only ever from Apple's own picture servers. */
export function cover(address, size) {
  let url;
  try { url = new URL(address); } catch { return null; }
  if (url.protocol !== "https:" || !url.hostname.endsWith(".mzstatic.com")) return null;
  return url.href.replace(/\/[0-9]+x[0-9]+[a-z]*\.(jpg|png|webp)$/, `/${size}x${size}bb.jpg`);
}

/** The part of Apple's answer the page needs, or null when it has nothing under this id. */
export function readAnswer(kind, id, answer) {
  const results = Array.isArray(answer?.results) ? answer.results : [];
  const same = (value) => String(value) === id;
  const album = results.find((r) => r.wrapperType === "collection");
  switch (kind) {
    case "album": {
      const found = results.find((r) => r.wrapperType === "collection" && same(r.collectionId));
      return found ? { title: found.collectionName, artist: found.artistName, year: year(found), art: found.artworkUrl100 } : null;
    }
    case "song": {
      const found = results.find((r) => r.wrapperType === "track" && r.kind === "song" && same(r.trackId));
      return found
        ? { title: found.trackName, artist: found.artistName, album: found.collectionName, albumID: found.collectionId, year: year(found), art: found.artworkUrl100 }
        : null;
    }
    case "artist": {
      const found = results.find((r) => r.wrapperType === "artist" && same(r.artistId));
      return found ? { title: found.artistName, genre: found.primaryGenreName, art: album?.artworkUrl100 } : null;
    }
  }
  return null;
}

/** The year of a release date. Read off the text: Apple's dates are the day itself, not a moment. */
function year(item) {
  return /^[0-9]{4}/.exec(item.releaseDate ?? "")?.[0];
}

/** The same from Apple Music's own page, which describes itself for search engines. Undefined when it doesn't say. */
export function readPage(kind, id, html) {
  let about;
  try { about = JSON.parse(/<script[^>]*type="?application\/ld\+json"?[^>]*>([^]*?)<\/script>/.exec(html)?.[1]); } catch { return undefined; }
  if (!about?.name || lastPart(about.url) !== id) return undefined;
  const artist = (item) => item?.byArtist?.map((one) => one.name).join(", ");
  const shared = { title: about.name, art: about.image };
  const released = /^[0-9]{4}/.exec(about.datePublished ?? "")?.[0];
  switch (kind) {
    case "album": return { ...shared, artist: artist(about), year: released };
    case "song": {
      const album = about.audio?.inAlbum;
      return { ...shared, artist: artist(about.audio), album: album?.name, albumID: lastPart(album?.url), year: released };
    }
    case "artist": return { ...shared, genre: about.genre?.[0] };
  }
}

/** The number an Apple Music address ends with. */
function lastPart(address) {
  return /\/([0-9]+)$/.exec(address ?? "")?.[1];
}

/** What Apple has under this id in one country. Undefined when it couldn't be asked, null when it has nothing there.
 *  Apple's look-up counts questions by address, and Cloudflare's are shared with everyone else's sites, so it turns most
 *  of ours away. Then Apple Music's own page is read instead. */
export async function ask(kind, id, country, signal) {
  const found = await askLookUp(kind, id, country, signal);
  return found === undefined ? askPage(kind, id, country, signal) : found;
}

async function askPage(kind, id, country, signal) {
  try {
    const response = await fetch(`https://music.apple.com/${country}/${kind}/${id}`, { signal });
    if (response.status === 404) return null;
    if (!response.ok) return undefined;
    return readPage(kind, id, await head(response));
  } catch {
    return undefined;
  }
}

/** A page's head, where it describes itself: the rest is ten times as long and isn't needed. */
async function head(response) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let html = "";
  while (!html.includes("</head>")) {
    const { done, value } = await reader.read();
    if (done) return html;
    html += value;
  }
  await reader.cancel();
  return html;
}

async function askLookUp(kind, id, country, signal) {
  const address = new URL("https://itunes.apple.com/lookup");
  address.searchParams.set("id", id);
  address.searchParams.set("country", country);
  // An artist's answer has no picture of its own, so one of their albums is asked for with it.
  if (kind === "artist") { address.searchParams.set("entity", "album"); address.searchParams.set("limit", "1"); }
  try {
    const response = await fetch(address, { signal });
    if (!response.ok) return undefined;
    return readAnswer(kind, id, await response.json());
  } catch {
    return undefined;
  }
}

/** What Apple has under this id where the visitor is, or in the US when it's not sold there. `failed` says a country
 *  couldn't be asked, so the answer may be the wrong one and shouldn't be kept long. */
export async function lookUp(kind, id, country, asking = ask) {
  const signal = AbortSignal.timeout(PATIENCE);
  let failed = false;
  for (const place of country === "us" ? ["us"] : [country, "us"]) {
    const found = await asking(kind, id, place, signal);
    failed ||= found === undefined;
    if (found) return { found, country: place, failed };
  }
  return { found: null, country, failed };
}

/** Apple Music's page and player for this. */
export function addresses(kind, id, country, found) {
  if (kind === "song" && found?.albumID) {
    const path = `/${country}/album/${found.albumID}?i=${id}`;
    return { listen: `https://music.apple.com${path}`, player: `https://embed.music.apple.com${path}` };
  }
  return {
    listen: `https://music.apple.com/${country}/${kind}/${id}`,
    // There's no player for an artist, and none is shown for something Apple wasn't found to have.
    player: found && kind !== "artist" ? `https://embed.music.apple.com/${country}/${kind}/${id}` : null,
  };
}

const NOUN = { album: "An album", song: "A song", artist: "An artist" };
const TYPE = { album: "music.album", song: "music.song", artist: "profile" };

/** The whole page. `found` is null when Apple couldn't be asked (`failed`) or has nothing. The link's words stand in for
 *  the title only when it couldn't be asked: anyone can write a link, so words Apple says belong to nothing aren't shown. */
export function page({ kind, id, words, country, found, failed = false }) {
  const title = found?.title || (failed && titleFromWords(words)) || `${NOUN[kind]} on Apple Music`;
  const by = found && kind !== "artist" ? found.artist : null;
  const heading = by ? `${title} by ${by}` : title;
  const details = found
    ? (kind === "song" ? [found.album, found.year] : kind === "album" ? [found.year] : [found.genre]).filter(Boolean).join(" · ")
    : "";
  const { listen, player } = addresses(kind, id, country, found);
  const large = found?.art ? cover(found.art, 1200) : null;
  const shown = found?.art ? cover(found.art, 600) : null;
  const picture = large ?? `${SITE}/og.jpg`;
  const path = `/${kind}/${id}${words ? `/${words}` : ""}`;
  const store = APP_STORE_ID ? `https://apps.apple.com/app/id${APP_STORE_ID}` : null;
  const height = kind === "song" ? 175 : 450;

  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${escape(heading)} · Deep Cuts</title>
<meta name="description" content="${NOUN[kind]} shared from Deep Cuts.">
<meta name="robots" content="noindex">
<link rel="canonical" href="${SITE}${path}">
<meta property="og:site_name" content="Deep Cuts"><meta property="og:type" content="${TYPE[kind]}"><meta property="og:url" content="${SITE}${path}">
<meta property="og:title" content="${escape(heading)}"><meta property="og:description" content="${NOUN[kind]} shared from Deep Cuts.">
<meta property="og:image" content="${escape(picture)}"><meta name="twitter:card" content="${large ? "summary" : "summary_large_image"}">
${APP_STORE_ID ? `<meta name="apple-itunes-app" content="app-id=${APP_STORE_ID}, app-argument=${SITE}${path}">\n` : ""}<script>try{var t=localStorage.getItem("dc-theme");document.documentElement.dataset.theme=t==="dark"||t==="light"?t:"cover"}catch(e){document.documentElement.dataset.theme="cover"}</script>
<link rel="stylesheet" href="/landing.css"><link rel="stylesheet" href="/share.css"><link rel="icon" href="/favicon-32.png" sizes="32x32" type="image/png"><link rel="apple-touch-icon" href="/apple-touch-icon.png">
</head>
<body class="home share"><div class="wrap">
<div class="nav"><a class="brand" href="/"><img src="/logo-192.png" alt="" width="30" height="30">Deep Cuts</a></div>
<main>
${shown ? `<img class="cover" src="${escape(shown)}" width="600" height="600" alt="">` : ""}
<p class="tag">${NOUN[kind]} for you</p>
<h1>${escape(title)}</h1>
${by ? `<p class="by">${escape(by)}</p>` : ""}
${details ? `<p class="note">${escape(details)}</p>` : ""}
<div class="ways">
<a class="way first" href="${escape(listen)}">Listen on Apple Music</a>
<a class="way" id="open" href="deepcuts://open${path}" hidden>Have the app? Open in Deep Cuts</a>
</div>
${player ? `<iframe class="player" title="Apple Music player" height="${height}" allow="autoplay *; encrypted-media *; fullscreen *; clipboard-write" sandbox="allow-forms allow-popups allow-same-origin allow-scripts allow-storage-access-by-user-activation allow-top-navigation-by-user-activation" src="${escape(player)}"></iframe>` : ""}
<section class="about"><h2>What’s Deep Cuts?</h2>
<p>An app that brings back the albums you used to love and stopped playing, from your own Apple Music library. For iPhone and iPhone Duo, with iPad coming shortly after the iPhone launch.</p>
<p>${store ? `<a href="${store}">Get Deep Cuts on the App Store</a>` : `<span class="soon">Coming soon to the App Store</span>`}</p>
<p class="more"><a href="/">See what it does →</a></p></section>
</main>
<footer><a href="/privacy.html">Privacy Policy</a> · <a href="/terms.html">Terms of Use</a> · <a href="/support.html">Support</a><br>
Deep Cuts is an independent app envisioned by Jeremelle Jeans Corporation, and isn’t made or endorsed by Apple. Apple Music is a trademark of Apple Inc.</footer>
</div>
<script>
// Second, and worded for people who have the app: without it, Safari can't open the address. Only an iPhone or iPad can have the app. (An iPad calls itself a Mac, but no Mac has a touch screen.)
if(/iPhone|iPad/.test(navigator.userAgent)||(/Macintosh/.test(navigator.userAgent)&&navigator.maxTouchPoints>1))document.getElementById("open").hidden=false;
</script></body></html>
`;
}

/** Answers a request for a link of this kind. Anything that isn't one of ours goes on to the rest of the site. */
export async function answer(context, kind) {
  const link = readPath(context.params.path);
  if (!link) return context.next();
  const asked = context.request.cf?.country?.toLowerCase();
  const country = /^[a-z]{2}$/.test(asked ?? "") ? asked : "us";

  // Kept near the visitor, one copy a country, so a link that gets around asks Apple once (its look-up is meant for
  // about 20 questions a minute). The words are part of the page, so they're part of its key.
  const key = new Request(`${SITE}/${kind}/${link.id}/${link.words}?country=${country}&v=1`);
  const cache = globalThis.caches?.default;
  const kept = await cache?.match(key);
  if (kept) return kept;

  const { found, country: place, failed } = await lookUp(kind, link.id, country);
  const response = new Response(page({ kind, ...link, country: place, found, failed }), {
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": `public, max-age=${found && !failed ? KEEP_FOUND : KEEP_MISSING}`,
      "X-Content-Type-Options": "nosniff",
      "Referrer-Policy": "strict-origin-when-cross-origin",
    },
  });
  if (cache) context.waitUntil(cache.put(key, response.clone()));
  return response;
}
