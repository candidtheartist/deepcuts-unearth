# Deep Cuts links

`https://deepcuts.space/album/<id>/<words>`, `/song/<id>/<words>` and `/artist/<id>/<words>`. The id is the Apple Music
catalog id. The words ("in-rainbows-radiohead") are optional: they make the link readable, stand in for the title when
Apple can't be asked (never when it says it has nothing there), and let the app find the album under another id in the
friend's country.

- **With Deep Cuts installed**, iOS opens the link in the app without loading a page.
  `site/.well-known/apple-app-site-association` says which addresses, and the app names `applinks:deepcuts.space` in
  its entitlements. `site/_headers` keeps that file out of every cache, because Apple's copy of a cached one can stay
  out of date for days. The app's side is `DeepCuts/App/DeepCutsLink.swift`.
- **Everywhere else**, `share/page.js` draws a page: the cover, the title, Apple Music's own player (30 seconds a song for
  anyone not signed in), Listen on Apple Music and, on an iPhone or iPad, Open in Deep Cuts (second,
  since it does nothing for someone without the app).

`functions/` holds one small file for each kind of link. Wrangler finds that folder by itself when `site.yml` publishes
from the top of the repository, and only those three addresses run code: the feeds and the rest of the site stay plain
files. If they stop compiling, `site.yml` publishes the feeds without them and then fails, so the feeds never go out of date
because of a link page (the links then land on the home page until it's fixed). `share.yml` runs the tests and compiles
them on every pull request that touches them. To try the site locally:

```bash
(cd share && npm test)
mkdir -p /tmp/out && cp -r site/. /tmp/out/ && npx wrangler@3 pages dev /tmp/out
```

Details come from Apple's public look-up (`itunes.apple.com/lookup`). It's meant for about 20 questions a minute from one
address, and Cloudflare's addresses are shared, so it turns most of ours away (all eight albums tried on the live site on Dec 26). Then the album's,
song's or artist's own page on music.apple.com is read, for what it tells search engines about itself. Each answer is kept
a day near the visitor. If neither answers, the page still opens with the link's own words.

**When the app is on the App Store**, put the number from its address in `APP_STORE_ID` (`share/page.js`): the page then
links to it and iOS shows its own Open/Get banner.

**`/tv`** is the code Deep Cuts shows on a TV, to link it to an iPhone. It opens the app the same way; `site/tv.html` is for a
phone without it. Publish `/tv` in `apple-app-site-association` only once the version of the app that knows it is on the
App Store: from then on iOS opens whatever version is installed, and an older one (1.0 included) does nothing with the code and
never shows the page. So the TV's own screen has to say which version is needed. The code's contents come after a #, so they never reach the website.
The app's side is `docs/dev/tv-plays.md` in its repository.

**Free for later, and not used by anything else:** `/invite/`, `/w/`, `/@name`, `/m/`, `/playlist/`, `/station/`, `/label/`.
