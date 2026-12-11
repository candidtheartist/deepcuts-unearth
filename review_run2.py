#!/usr/bin/env python3
"""Second review run for deepcuts-unearth PR 84, with the reviewer's fixes. NOT FOR MERGING.

Pass 1 runs add_wikidata exactly as the fixed job would (maxlag 5). Pass 2 is for the review only: it asks Wikidata
with a looser maxlag (60) so every label's write-up can be read and checked while Wikidata's query service is behind.
Release lists and Wikidata ids come from the first review run's output (no MusicBrainz requests).
"""

import copy
import datetime
import json
import os
import time

import build_feed
import build_labels

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "probe", "fetched")
asked = []
real_fetch_once = build_feed.fetch_once


def logged_fetch_once(url, *args, **kwargs):
    start = time.time()
    try:
        data = real_fetch_once(url, *args, **kwargs)
        asked.append({"url": url[:200], "status": 200, "seconds": round(time.time() - start, 2), "bytes": len(data)})
        return data
    except Exception as error:
        asked.append({"url": url[:200], "status": getattr(error, "status", None), "error": str(error)[:200],
                      "seconds": round(time.time() - start, 2)})
        raise


build_feed.fetch_once = logged_fetch_once
lines = []
build_labels.log = lambda message: lines.append(message)


def run(labels, kept, name):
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
    lines.append(f"== {name} (maxlag {build_labels.MAXLAG})")
    start = len(asked)
    build_labels.add_wikidata(out, labels, copy.deepcopy(kept))
    lines.append(f"   {len(asked) - start} requests")
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(HERE, "labels_list.json")) as file:
        labels = json.load(file)
    with open(os.path.join(OUT, "review-labels.json")) as file:
        kept = {entry["mbid"]: entry for entry in json.load(file)["labels"]}
    first = run(labels, kept, "pass 1: as the job asks")
    time.sleep(10)
    build_labels.MAXLAG = 60
    build_labels.WIKIMEDIA_REFUSED.clear()
    second = run(labels, kept, "pass 2: review only, looser maxlag")
    with open(os.path.join(OUT, "review2-pass1.json"), "w") as file:
        json.dump({"labels": first}, file, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(OUT, "review2-pass2.json"), "w") as file:
        json.dump({"labels": second}, file, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(OUT, "review2-log.json"), "w") as file:
        json.dump({"log": lines, "asked": asked}, file, ensure_ascii=False, indent=1)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
