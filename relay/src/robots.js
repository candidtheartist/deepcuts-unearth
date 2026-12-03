// robots.txt read the way RFC 9309 says, the same rules as RobotsRules in build_feed.py (keep the two in step):
// a blank line doesn't end a group, groups for the same agent add up, `*` and `$` work in paths, the longest matching
// rule wins and Allow wins a tie. A group is found by the name before any version ("DeepCutsUnearth/1.2"), and the
// spellings Google accepts ("User agent", "Dissallow") count.

const MISSPELT = { dissallow: "disallow", dissalow: "disallow", disalow: "disallow" };

function agentName(value) {
  return (value.match(/^[A-Za-z_-]*/) || [""])[0].toLowerCase();
}

export class RobotsRules {
  constructor(text) {
    this.groups = []; // [{ agents: [...], rules: [[allow, path], …] }]
    let current = null;
    let inAgents = false;
    for (const raw of String(text).split(/\r?\n|\r/)) {
      const line = raw.split("#", 1)[0].trim().replace(/^﻿/, "");
      let field, value;
      const colon = line.indexOf(":");
      if (colon >= 0) {
        field = line.slice(0, colon).trim();
        value = line.slice(colon + 1).trim();
      } else if (line.split(/\s+/).length === 2) {
        [field, value] = line.split(/\s+/);
      } else {
        continue;
      }
      field = field.toLowerCase().replace(/[\s_-]/g, "");
      field = MISSPELT[field] || field;
      if (field === "useragent") {
        if (!inAgents) {
          current = { agents: [], rules: [] };
          this.groups.push(current);
        }
        current.agents.push(value.split(/\s+/)[0] === "*" ? "*" : agentName(value));
        inAgents = true;
      } else if (field === "allow" || field === "disallow") {
        if (current) current.rules.push([field === "allow", value]);
        inAgents = false;
      }
      // Anything else (Sitemap, Crawl-delay…) neither starts nor ends a group.
    }
  }

  canFetch(agent, url) {
    const token = agentName(agent);
    let mine = this.groups.filter((g) => g.agents.includes(token));
    if (!mine.length) mine = this.groups.filter((g) => g.agents.includes("*"));
    const parts = new URL(url);
    const path = safeDecode((parts.pathname || "/") + parts.search);
    let best = null; // [length, allow]
    for (const group of mine) {
      for (const [allow, pattern] of group.rules) {
        if (!pattern) continue; // "Disallow:" with nothing after it allows everything
        const anchored = pattern.endsWith("$");
        const body = anchored ? pattern.replace(/\$+$/, "") : pattern;
        const regex = body.split("*").map((piece) => escapeRegex(safeDecode(piece))).join(".*");
        if (new RegExp("^" + regex + (anchored ? "$" : ""), "s").test(path)) {
          if (!best || pattern.length > best[0] || (pattern.length === best[0] && allow)) best = [pattern.length, allow];
        }
      }
    }
    return !best || best[1];
  }
}

function escapeRegex(text) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function safeDecode(text) {
  try {
    return decodeURIComponent(text);
  } catch {
    return text;
  }
}
