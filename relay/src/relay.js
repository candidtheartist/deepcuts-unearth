// The Unearth relay: a small Cloudflare Worker that helps the GitHub build in two ways.
//
// 1. /fetch: a few sites (First Floor on Substack, Boomkat) turn away every request from GitHub's servers but answer
//    the same bot from anywhere else. When one of them answers the build with a 403, the build asks again through
//    here. The relay asks as the same honest bot (DeepCutsUnearth, with a link to deepcuts.space/bot), only where
//    robots.txt allows, and hands back whatever the site said. It never pretends to be a browser and never tries to
//    get past a bot check: a site that challenges the relay too gets its 403 passed straight back.
// 2. On a timer: GitHub skips many scheduled runs, so the relay starts the feed build (and the daily label build)
//    on time through GitHub's own "run workflow" API, unless one is already running or ran recently.
//
// Settings (Worker secrets): RELAY_TOKEN, the shared password the build sends; GITHUB_TOKEN, a fine-grained token
// that may only start Actions runs on deepcuts-unearth. PAUSED = "yes" (a plain variable) stops both jobs.

import { RobotsRules } from "./robots.js";

export const USER_AGENT = "DeepCutsUnearth/1.2 (+https://deepcuts.space/bot)";
export const REPO = "candidtheartist/deepcuts-unearth";
const MAX_REDIRECTS = 5;

// The only sites the relay will ask, each one checked by hand first: it answers this bot (same User-Agent) with a 200
// from an ordinary connection and a 403 only from GitHub's servers, whatever the User-Agent, so the block is on
// GitHub's address range and not on us. A site that turns this bot away on purpose (by name, robots.txt, or a bot
// check everyone gets) never goes on it. Keep in step with RELAY_SITES in build_feed.py.
export const SITES = new Set(["firstfloor.substack.com", "boomkat.com", "www.boomkat.com"]);
const ROBOTS_HOURS = 6;

// What the timer starts: the feed every run (the Worker's cron fires every two hours), labels once a day.
// `gap` is how long after the last real run another isn't needed.
export const BUILDS = [
  { workflow: "unearth.yml", gapMinutes: 100, hours: null },
  { workflow: "labels.yml", gapMinutes: 20 * 60, hours: [4] },
];

export async function handle(request, env, upstream = fetch, sites = SITES) {
  const url = new URL(request.url);
  if (url.pathname === "/" || url.pathname === "") {
    return text(200, "The Deep Cuts Unearth relay. What it is and how it behaves: https://deepcuts.space/bot\n");
  }
  if (url.pathname !== "/fetch") return text(404, "Not here.\n");
  if (request.method !== "GET") return text(405, "GET only.\n");
  if (!env.RELAY_TOKEN) return text(503, "The relay isn't set up yet.\n");
  if (!sameSecret(request.headers.get("Authorization") || "", `Bearer ${env.RELAY_TOKEN}`)) return text(401, "No.\n");
  if (env.PAUSED === "yes") return text(503, "The relay is paused.\n");

  const target = checkedTarget(url.searchParams.get("url"));
  if (!target) return text(400, "Give an http(s) address on a named host.\n");
  const accept = request.headers.get("Accept") || "*/*";
  return relay(target, accept, upstream, sites);
}

// Follows redirects by hand so robots.txt is asked about every address on the way, not just the first.
export async function relay(target, accept, upstream = fetch, sites = SITES) {
  let address = target;
  for (let hop = 0; hop <= MAX_REDIRECTS; hop++) {
    if (!sites.has(new URL(address).hostname)) {
      return text(403, "The relay only asks the few sites on its list.\n", { "X-Relay-Refused": "not-listed" });
    }
    if (!(await allowed(address, upstream))) {
      return text(403, "robots.txt asks this job to keep out\n", { "X-Relay-Refused": "robots" });
    }
    const answer = await upstream(address, {
      headers: { "User-Agent": USER_AGENT, Accept: accept },
      redirect: "manual",
    });
    const next = answer.headers.get("Location");
    if ([301, 302, 303, 307, 308].includes(answer.status) && next) {
      const moved = checkedTarget(new URL(next, address).toString());
      if (!moved) return text(502, "Redirected somewhere the relay won't go.\n");
      address = moved;
      continue;
    }
    const headers = { "X-Relay-Status": String(answer.status), "Cache-Control": "no-store" };
    for (const name of ["Content-Type", "Retry-After", "Last-Modified"]) {
      const value = answer.headers.get(name);
      if (value) headers[name] = value;
    }
    if (answer.headers.get("cf-mitigated") === "challenge") headers["X-Relay-Refused"] = "challenge";
    return new Response(answer.body, { status: answer.status, headers });
  }
  return text(502, "Too many redirects.\n");
}

// robots.txt, read as build_feed.allowed() does: none there (404 and other 4xx) allows everything; one the site
// won't show (401, 403), a 429, or no answer keeps the job out. Remembered a few hours per Worker instance.
const ROBOTS = new Map();

export async function allowed(address, upstream = fetch) {
  const parts = new URL(address);
  if (parts.pathname === "/robots.txt") return true;
  const site = parts.origin;
  const kept = ROBOTS.get(site);
  let rules;
  if (kept && kept.until > Date.now()) {
    rules = kept.rules;
  } else {
    rules = null;
    try {
      const answer = await upstream(site + "/robots.txt", {
        headers: { "User-Agent": USER_AGENT, Accept: "text/plain,*/*" },
        redirect: "follow",
      });
      if (answer.ok) rules = new RobotsRules(await answer.text());
      else if (answer.status >= 400 && answer.status < 500 && ![401, 403, 429].includes(answer.status)) {
        rules = new RobotsRules("");
      }
    } catch {
      rules = null;
    }
    ROBOTS.set(site, { rules, until: Date.now() + ROBOTS_HOURS * 3600 * 1000 });
  }
  return Boolean(rules) && rules.canFetch(USER_AGENT, address);
}

// Only plain web addresses on a named host: no other schemes, no bare IP addresses, no local names.
export function checkedTarget(raw) {
  if (!raw) return null;
  let parts;
  try {
    parts = new URL(raw);
  } catch {
    return null;
  }
  if (!["http:", "https:"].includes(parts.protocol)) return null;
  if (parts.username || parts.password) return null;
  if (parts.port && !["80", "443"].includes(parts.port)) return null;
  const host = parts.hostname.toLowerCase();
  if (!host.includes(".") || host.endsWith(".local") || host.endsWith(".internal") || host === "localhost") return null;
  if (/^[\d.]+$/.test(host) || host.startsWith("[")) return null;
  return parts.toString();
}

function sameSecret(given, expected) {
  const a = new TextEncoder().encode(given);
  const b = new TextEncoder().encode(expected);
  let diff = a.length ^ b.length;
  for (let i = 0; i < b.length; i++) diff |= (a[i] ?? 0) ^ b[i];
  return diff === 0;
}

function text(status, body, extra = {}) {
  return new Response(body, { status, headers: { "Content-Type": "text/plain; charset=utf-8", ...extra } });
}

// ---------------------------------------------------------------------------------------------
// Starting builds on time
// ---------------------------------------------------------------------------------------------

// Which builds are due at this hour.
export function due(now) {
  return BUILDS.filter((b) => !b.hours || b.hours.includes(now.getUTCHours()));
}

// Whether to start a build, given its latest runs from GitHub: not while one is waiting or running, and not soon after
// the last one began. Runs that were skipped or cancelled before doing anything don't count.
export function shouldStart(runs, now, gapMinutes) {
  const real = runs.filter((r) => !["skipped", "cancelled"].includes(r.conclusion));
  if (real.some((r) => r.status !== "completed")) return false;
  const latest = Math.max(0, ...real.map((r) => Date.parse(r.created_at) || 0));
  return now.getTime() - latest >= gapMinutes * 60 * 1000;
}

export async function startBuilds(now, env, upstream = fetch) {
  if (env.PAUSED === "yes" || !env.GITHUB_TOKEN) {
    console.log("Not starting builds:", env.PAUSED === "yes" ? "paused" : "no GITHUB_TOKEN");
    return [];
  }
  const headers = {
    Authorization: `Bearer ${env.GITHUB_TOKEN}`,
    Accept: "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": USER_AGENT,
  };
  const started = [];
  for (const build of due(now)) {
    const base = `https://api.github.com/repos/${REPO}/actions/workflows/${build.workflow}`;
    try {
      const listed = await upstream(`${base}/runs?per_page=10`, { headers });
      if (!listed.ok) throw new Error(`listing runs: HTTP ${listed.status}`);
      const runs = (await listed.json()).workflow_runs || [];
      if (!shouldStart(runs, now, build.gapMinutes)) {
        console.log(`${build.workflow}: running or ran recently, left alone`);
        continue;
      }
      const answer = await upstream(`${base}/dispatches`, {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ ref: "main" }),
      });
      if (answer.status !== 204) throw new Error(`starting: HTTP ${answer.status}`);
      console.log(`${build.workflow}: started`);
      started.push(build.workflow);
    } catch (error) {
      console.log(`${build.workflow}: ${error.message}`);
    }
  }
  return started;
}
