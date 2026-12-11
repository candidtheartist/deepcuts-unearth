#!/usr/bin/env python3
"""Review run for deepcuts-unearth PR 84 (label write-ups and best-known albums). NOT FOR MERGING.

Runs the PR's own add_wikidata over every label on the list, and add_popular over a sample of labels with no
Apple Music page, from GitHub's runners (the review machine is turned away by Wikipedia and MusicBrainz).
Releases aren't asked for again: they're taken from main's labels.json. Everything it asks is logged with the
answer's status and how long it took, and the result is kept in probe/fetched/ for the reviewer.
"""

import datetime
import json
import os
import sys
import time

import build_feed
import build_labels

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "probe", "fetched")
SAMPLE = ["Bella Union", "Merge Records", "kranky", "Mute", "Nonesuch", "Dreamville", "Planet Mu",
          "Big Loud Records", "Late Night Tales", "Atlantic Records"]

asked = []
real_fetch = build_feed.fetch


def logged_fetch(url, *args, **kwargs):
    start = time.time()
    try:
        data = real_fetch(url, *args, **kwargs)
        asked.append({"url": url[:300], "status": 200, "seconds": round(time.time() - start, 2), "bytes": len(data)})
        return data
    except Exception as error:
        asked.append({"url": url[:300], "status": getattr(error, "status", None), "error": str(error)[:200],
                      "seconds": round(time.time() - start, 2)})
        raise


build_labels.fetch = logged_fetch
lines = []
real_log = build_feed.log


def logged(message):
    lines.append(message)
    real_log(message)


build_labels.log = logged


def main():
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(HERE, "labels_list.json")) as file:
        labels = json.load(file)
    with open(os.path.join(HERE, "labels.json")) as file:
        before = json.load(file)
    kept = {entry.get("mbid"): entry for entry in before.get("labels", [])}
    today = datetime.datetime.now(datetime.timezone.utc).date()
    out = []
    for label in labels:
        if not label.get("mbid"):
            continue
        entry = {"name": label["name"], "mbid": label["mbid"], "releases": (kept.get(label["mbid"]) or {}).get("releases", [])}
        if label.get("appleMusicID"):
            entry["appleMusicID"] = label["appleMusicID"]
        if label.get("aka"):
            entry["aka"] = label["aka"]
        out.append(entry)
    started = time.time()
    build_labels.add_wikidata(out, labels, kept)
    wikidata_seconds = round(time.time() - started)
    sample = [entry for entry in out if entry["name"] in SAMPLE]
    started = time.time()
    build_labels.add_popular(sample, kept, today)
    popular_seconds = round(time.time() - started)
    with open(os.path.join(OUT, "review-labels.json"), "w") as file:
        json.dump({"generatedAt": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "source": "MusicBrainz", "labels": out}, file, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(OUT, "review-log.json"), "w") as file:
        json.dump({"wikidataSeconds": wikidata_seconds, "popularSeconds": popular_seconds, "log": lines, "asked": asked},
                  file, ensure_ascii=False, indent=1)
    print(f"done: wikidata {wikidata_seconds}s, popular {popular_seconds}s, {len(asked)} requests")


if __name__ == "__main__":
    main()
