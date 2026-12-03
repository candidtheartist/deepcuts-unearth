// The same cases as RobotsTests in test_build_feed.py, so the relay and the build read robots.txt alike.
import { test } from "node:test";
import assert from "node:assert/strict";
import { RobotsRules } from "../src/robots.js";

const UA = "DeepCutsUnearth/1.2 (+https://deepcuts.space/bot)";

test("a blank line doesn't end a group", () => {
  const r = new RobotsRules("User-agent: *\nAllow: /\n\nDisallow: /feed/\n");
  assert.equal(r.canFetch(UA, "https://chorus.fm/feed/"), false);
  assert.equal(r.canFetch(UA, "https://chorus.fm/news/"), true);
});

test("the job's own group wins over *, found by the name before the version", () => {
  const r = new RobotsRules("User-agent: *\nDisallow: /\n\nUser-agent: DeepCutsUnearth/1.2\nAllow: /\n");
  assert.equal(r.canFetch(UA, "https://example.com/feed"), true);
});

test("the longest rule wins and Allow wins a tie", () => {
  const r = new RobotsRules("User-agent: *\nDisallow: /reviews\nAllow: /reviews/feed\nDisallow: /x\nAllow: /x\n");
  assert.equal(r.canFetch(UA, "https://example.com/reviews/feed/"), true);
  assert.equal(r.canFetch(UA, "https://example.com/reviews/1"), false);
  assert.equal(r.canFetch(UA, "https://example.com/x"), true);
});

test("* and $ work in paths", () => {
  const r = new RobotsRules("User-agent: *\nDisallow: /*.rss$\nDisallow: /search*q=\n");
  assert.equal(r.canFetch(UA, "https://boomkat.com/new-releases.rss"), false);
  assert.equal(r.canFetch(UA, "https://boomkat.com/new-releases.rss?page=2"), true);
  assert.equal(r.canFetch(UA, "https://boomkat.com/search?q=x"), false);
});

test("an empty Disallow and no matching group allow everything", () => {
  assert.equal(new RobotsRules("User-agent: *\nDisallow:\n").canFetch(UA, "https://a.com/x"), true);
  assert.equal(new RobotsRules("User-agent: Googlebot\nDisallow: /\n").canFetch(UA, "https://a.com/x"), true);
  assert.equal(new RobotsRules("").canFetch(UA, "https://a.com/x"), true);
});

test("Google's spellings count, and *AI* is nobody's name", () => {
  const r = new RobotsRules("﻿User agent: *\nDissallow /private\n");
  assert.equal(r.canFetch(UA, "https://a.com/private/x"), false);
  const ai = new RobotsRules("User-agent: *AI*\nDisallow: /\n");
  assert.equal(ai.canFetch(UA, "https://a.com/x"), true);
});

test("Substack-style rules keep the feed open", () => {
  const r = new RobotsRules("User-agent: *\nDisallow: /action/\nDisallow: /publish\nDisallow: /sign-in\nDisallow: /embed\n");
  assert.equal(r.canFetch(UA, "https://firstfloor.substack.com/feed"), true);
});
