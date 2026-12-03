import { test } from "node:test";
import assert from "node:assert/strict";
import { handle as handleListed, relay, checkedTarget, shouldStart, due, startBuilds, USER_AGENT, SITES } from "../src/relay.js";

// The made-up sites these tests ask, put on the relay's list for them.
const TEST_SITES = new Set([...SITES, "chorus.fm", "acidstag.example", "norobots.example", "robots.example", "treble.example",
  "a.example", "b.example"]);
const handle = (request, env, upstream) => handleListed(request, env, upstream, TEST_SITES);

// A pretend internet: address -> Response (or a function making one). Records what was asked.
function web(pages) {
  const asked = [];
  const upstream = async (address, init = {}) => {
    asked.push({ address, init });
    const page = pages[address];
    if (page === undefined) return new Response("missing", { status: 404 });
    return typeof page === "function" ? page(init) : page.clone();
  };
  return { upstream, asked };
}

const env = { RELAY_TOKEN: "s3cret", PAUSED: "no" };
const ask = (target, token = "s3cret") =>
  new Request(`https://relay.example/fetch?url=${encodeURIComponent(target)}`, {
    headers: { Authorization: `Bearer ${token}`, Accept: "application/rss+xml" },
  });

test("hands back what the site said, asking as the named bot", async () => {
  const { upstream, asked } = web({
    "https://firstfloor.substack.com/robots.txt": new Response("User-agent: *\nDisallow: /action/\n"),
    "https://firstfloor.substack.com/feed": new Response("<rss/>", { headers: { "Content-Type": "application/rss+xml" } }),
  });
  const answer = await handle(ask("https://firstfloor.substack.com/feed"), env, upstream);
  assert.equal(answer.status, 200);
  assert.equal(await answer.text(), "<rss/>");
  assert.equal(answer.headers.get("X-Relay-Status"), "200");
  const page = asked.find((a) => a.address.endsWith("/feed"));
  assert.equal(page.init.headers["User-Agent"], USER_AGENT);
  assert.equal(page.init.headers.Accept, "application/rss+xml");
  assert.equal(Object.keys(page.init.headers).length, 2); // nothing else goes along, the password least of all
});

test("keeps out where robots.txt says so, or where it can't be read", async () => {
  const { upstream, asked } = web({
    "https://chorus.fm/robots.txt": new Response("User-agent: *\nDisallow: /feed/\n"),
    "https://acidstag.example/robots.txt": new Response("no", { status: 403 }),
  });
  let answer = await handle(ask("https://chorus.fm/feed/"), env, upstream);
  assert.equal(answer.status, 403);
  assert.equal(answer.headers.get("X-Relay-Refused"), "robots");
  answer = await handle(ask("https://acidstag.example/feed/"), env, upstream);
  assert.equal(answer.status, 403);
  assert.ok(!asked.some((a) => a.address.endsWith("/feed/")), "the feeds themselves were never asked for");
});

test("a site with no robots.txt is open, and robots.txt itself can be fetched", async () => {
  const { upstream } = web({ "https://norobots.example/feed": new Response("<rss/>") });
  assert.equal((await handle(ask("https://norobots.example/feed"), env, upstream)).status, 200);
  const r = web({ "https://robots.example/robots.txt": new Response("User-agent: *\nDisallow: /\n") });
  assert.equal((await handle(ask("https://robots.example/robots.txt"), env, r.upstream)).status, 200);
});

test("a bot check is passed straight back, never answered", async () => {
  const { upstream } = web({
    "https://treble.example/robots.txt": new Response(""),
    "https://treble.example/feed/": new Response("Just a moment...", { status: 403, headers: { "cf-mitigated": "challenge" } }),
  });
  const answer = await handle(ask("https://treble.example/feed/"), env, upstream);
  assert.equal(answer.status, 403);
  assert.equal(answer.headers.get("X-Relay-Refused"), "challenge");
});

test("redirects are followed with robots.txt asked at each stop", async () => {
  const { upstream } = web({
    "https://a.example/robots.txt": new Response(""),
    "https://a.example/feed": new Response("", { status: 301, headers: { Location: "https://b.example/feed" } }),
    "https://b.example/robots.txt": new Response("User-agent: *\nDisallow: /\n"),
  });
  const answer = await handle(ask("https://a.example/feed"), env, upstream);
  assert.equal(answer.headers.get("X-Relay-Refused"), "robots");
});

test("only the build may use it, and only for plain web addresses", async () => {
  const { upstream } = web({});
  assert.equal((await handle(ask("https://a.example/feed", "wrong"), env, upstream)).status, 401);
  assert.equal((await handle(ask("https://a.example/feed"), {}, upstream)).status, 503);
  assert.equal((await handle(ask("https://a.example/feed"), { ...env, PAUSED: "yes" }, upstream)).status, 503);
  for (const bad of ["file:///etc/passwd", "http://127.0.0.1/", "http://localhost/x", "http://[::1]/", "https://intranet/x",
    "https://a.example:8080/", "https://user:pw@a.example/"]) {
    assert.equal(checkedTarget(bad), null, bad);
  }
  assert.equal(checkedTarget("https://boomkat.com/new-releases.rss"), "https://boomkat.com/new-releases.rss");
  assert.equal((await handle(new Request("https://relay.example/"), env, upstream)).status, 200);
});

test("asks only the sites on its list, redirects included, and nothing at all for others", async () => {
  const { upstream, asked } = web({
    "https://firstfloor.substack.com/robots.txt": new Response(""),
    "https://firstfloor.substack.com/feed": new Response("", { status: 302, headers: { Location: "https://elsewhere.example/feed" } }),
  });
  let answer = await handleListed(ask("https://pitchfork.example/feed"), env, upstream);
  assert.equal(answer.status, 403);
  assert.equal(answer.headers.get("X-Relay-Refused"), "not-listed");
  assert.equal(asked.length, 0, "not even its robots.txt");
  answer = await handleListed(ask("https://firstfloor.substack.com/feed"), env, upstream);
  assert.equal(answer.headers.get("X-Relay-Refused"), "not-listed");
  assert.ok(!asked.some((a) => a.address.includes("elsewhere")));
});

const run = (minutesAgo, status = "completed", conclusion = "success") =>
  ({ status, conclusion, created_at: new Date(Date.parse("2026-12-03T12:10:00Z") - minutesAgo * 60000).toISOString() });
const noon = new Date("2026-12-03T12:10:00Z");

test("a build starts only when none is going and the last began long enough ago", () => {
  assert.equal(shouldStart([], noon, 100), true);
  assert.equal(shouldStart([run(130)], noon, 100), true);
  assert.equal(shouldStart([run(40)], noon, 100), false);
  assert.equal(shouldStart([run(300, "queued", null)], noon, 100), false);
  assert.equal(shouldStart([run(300, "in_progress", null)], noon, 100), false);
  // GitHub's own schedule standing down (a skipped run) or a cancelled one doesn't count as a build.
  assert.equal(shouldStart([run(5, "completed", "skipped"), run(5, "completed", "cancelled"), run(200)], noon, 100), true);
});

test("labels are due once a day, the feed every time", () => {
  assert.deepEqual(due(noon).map((b) => b.workflow), ["unearth.yml"]);
  assert.deepEqual(due(new Date("2026-12-03T04:10:00Z")).map((b) => b.workflow), ["unearth.yml", "labels.yml"]);
});

test("starting a build asks GitHub's run-workflow API for main", async () => {
  const posted = [];
  const upstream = async (address, init = {}) => {
    if (address.endsWith("/runs?per_page=10")) return Response.json({ workflow_runs: [run(150)] });
    posted.push({ address, init });
    return new Response(null, { status: 204 });
  };
  const started = await startBuilds(noon, { GITHUB_TOKEN: "t" }, upstream);
  assert.deepEqual(started, ["unearth.yml"]);
  assert.match(posted[0].address, /deepcuts-unearth\/actions\/workflows\/unearth\.yml\/dispatches$/);
  assert.deepEqual(JSON.parse(posted[0].init.body), { ref: "main" });
  assert.deepEqual(await startBuilds(noon, {}, upstream), []);
  assert.deepEqual(await startBuilds(noon, { GITHUB_TOKEN: "t", PAUSED: "yes" }, upstream), []);
});
