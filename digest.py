"""Select and summarize four daily papers from arXiv and verified publications."""
import argparse
import datetime as dt
import itertools
import json
import os
import re
import subprocess
import time
import urllib.parse
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from pathlib import Path
from zoneinfo import ZoneInfo

import models
import publications
from briefs import make_brief, connect, validate_edition
from publications import normalize

ROOT = Path(__file__).resolve().parent
PROFILE = json.loads((ROOT / "profile.json").read_text())
TRACKS = PROFILE["tracks"]
ARCHIVE = ROOT / "editions"
SYDNEY = ZoneInfo("Australia/Sydney")
SHORTLIST_SIZE = 24
PUBLICATION_POINTS = 30
ACCEPTED_TARGET = 3
SEMANTIC_MATCH = 0.65


def parse_feed(xml):
    feed = ET.fromstring(xml)
    papers = []
    for entry in feed.findall("{*}entry"):
        identifier = entry.findtext("{*}id").split("/")[-1]
        if not re.fullmatch(r"\d{4}\.\d{4,5}(v\d+)?", identifier):
            raise ValueError("Unexpected arXiv response: " + identifier)
        summary = " ".join(entry.findtext("{*}summary").split())
        doi = entry.findtext("{*}doi")
        papers.append({
            **({"doi": doi.lower()} if doi else {}),
            "id": re.sub(r"v\d+$", "", identifier),
            "version": identifier,
            "title": " ".join(entry.findtext("{*}title").split()),
            "authors": [a.text for a in entry.findall("{*}author/{*}name")],
            "published": entry.findtext("{*}published")[:10],
            "abstract": summary,
        })
    return papers


def arxiv_query(query, limit):
    params = urllib.parse.urlencode(dict(search_query=query, sortBy="submittedDate",
                                         sortOrder="descending", max_results=limit))
    url = "https://export.arxiv.org/api/query?" + params
    return subprocess.check_output(["curl", "-fsSL", "--max-time", "35", "-A", "PaperOrbit/1.0", url])


def discover(cache=None):
    pool = {}
    for index, track in enumerate(TRACKS):
        source = cache / (track["id"] + ".xml") if cache else None
        try:
            if source and source.exists():
                xml = source.read_bytes()
            else:
                if index:
                    time.sleep(4)
                query = " OR ".join(f'abs:"{term}"' for term in track["queries"])
                try:
                    xml = arxiv_query(query, 70)
                except subprocess.CalledProcessError:
                    time.sleep(8)
                    xml = arxiv_query(query, 70)
            papers = parse_feed(xml)
        except (subprocess.CalledProcessError, ET.ParseError, ValueError, AttributeError):
            print(f"::warning::arXiv unavailable for {track['id']}")
            continue
        if source and not source.exists():
            source.write_bytes(xml)
        print(track["name"], len(papers), flush=True)
        pool.update({paper["id"]: paper for paper in papers})
    return list(pool.values())


def open_copies(records):
    """Look for open copies by title, then verify identity when merging."""
    titles = list(dict.fromkeys(normalize(p["title"]) for p in records))
    for offset in range(0, min(len(titles), 48), 8):
        query = " OR ".join(f'ti:"{title[:140]}"' for title in titles[offset:offset+8] if title)
        if not query:
            continue
        time.sleep(4)
        try:
            for paper in parse_feed(arxiv_query(query, 20)):
                if normalize(paper["title"]) in titles:
                    yield paper
        except (subprocess.CalledProcessError, ET.ParseError, ValueError, AttributeError):
            print("::warning::Could not retrieve additional open copies")


def matches(terms, text):
    return [term for term in terms if re.search(r"\b" + re.escape(term) + r"s?\b", text)]


def evaluate(paper, track, day, similarity=None, best_semantic_match=False):
    title = normalize(paper["title"])
    combined = title + " " + normalize(paper["abstract"])
    terms = matches(track["terms"], combined)
    lexical_match = terms and matches(track["context"], combined)
    if not lexical_match and not best_semantic_match:
        return None
    projects = [p["name"] for p in PROFILE["projects"] if matches(p["terms"], combined)]
    age = (day - dt.date.fromisoformat(paper["published"])).days
    if age < 0:
        return None
    # These are abstract-level signals, not assessments of scientific quality.
    relevance = 10 + min(10, 5 * len(terms)) + 8 * bool(matches(track["terms"], title)) + 7 * bool(projects)
    novelty = 8 * bool(re.search(r"\b(introduce|propose|novel|new|first)\b", combined))
    novelty += 6 * bool(re.search(r"\b(release|open source|dataset|benchmark|code is available)\b", combined))
    novelty += 6 * bool(re.search(r"\b(outperform\w*|improv\w*|reduc\w*|generaliz\w*)\b", combined))
    rigor = 5 * bool(re.search(r"\b(baselines?|compared|comparison|control group)\b", combined))
    rigor += 5 * bool(re.search(r"\b(ablations?|user stud\w+|human evaluat\w*|confidence interval|experiments?)\b", combined))
    rigor += 5 * bool(re.search(r"\d+(?:\.\d+)?\s*(?:%|points|participants|models|datasets|tasks|benchmarks)", paper["abstract"], re.I))
    merit = (relevance + novelty + rigor + 10 / (1 + age / 90)) / 80
    if similarity is not None:
        merit = 0.65 * merit + 0.35 * similarity
    return merit, projects, terms


@dataclass
class Candidate:
    paper: dict
    status: str
    merit: float

    @property
    def score(self):
        return (100 - PUBLICATION_POINTS) * self.merit + PUBLICATION_POINTS * (self.status == "accepted")


def best_four(ranked, recent):
    groups = defaultdict(list)
    for c in ranked:
        groups[c.paper["track"], c.status].append(c)

    # Only four papers can be selected, so no fifth choice in the same group
    # can beat all four alternatives, even if three fill other tracks.
    choices = []
    for group in groups.values():
        choices.extend(group[:4])

    def priority(bundle):
        counts = Counter(c.paper["track"] for c in bundle)
        balance = sum(max(0, recent[t] + counts[t] - 7) for t in counts)
        statuses = Counter(c.status for c in bundle)
        return (min(ACCEPTED_TARGET, statuses["accepted"]), len(counts), min(1, statuses["recent"]),
                -balance, sum(c.score for c in bundle))

    bundles = (bundle for bundle in itertools.combinations(choices, 4)
               if len({c.paper["id"] for c in bundle}) == 4)
    best = max(bundles, key=priority, default=None)
    if best is None:
        raise ValueError("Fewer than four distinct matches. Keeping the last complete edition.")
    return sorted(best, key=rank_order)


def rank_order(candidate):
    return -candidate.score, candidate.paper["id"], candidate.paper["track"]


def shortlist(ranked, seed):
    # Retain a feasible edition and alternatives for each track and source before filling by score.
    papers = {c.paper["id"]: c.paper for c in seed}
    represented = set()
    for c in ranked:
        group = (c.paper["track"], c.status)
        if group not in represented:
            papers.setdefault(c.paper["id"], c.paper)
            represented.add(group)
    for c in ranked:
        if len(papers) >= SHORTLIST_SIZE:
            break
        papers.setdefault(c.paper["id"], c.paper)
    return list(papers.values())[:SHORTLIST_SIZE]


def select(pool, history, day, use_model=False, strict=False):
    recent = Counter(p["track"] for issue in history
                     if 0 < (day - dt.date.fromisoformat(issue["date"])).days < 7
                     for p in issue["papers"])
    eligible = [p for p in publications.merge(pool, history) if p["published"] <= day.isoformat()]
    similarities = {}
    if use_model and eligible:
        try:
            similarities = models.similarities(eligible, TRACKS)
        except models.MODEL_ERRORS as error:
            if strict:
                raise
            print(f"::warning::Semantic embeddings unavailable, using lexical matches ({error})")
    ranked = []
    for paper in eligible:
        age = (day - dt.date.fromisoformat(paper["published"])).days
        status = "accepted" if paper.get("venue") else "recent" if age <= 30 else "older"
        scores = similarities.get(paper["id"], {})
        best = max(scores, key=scores.get) if scores else None
        for track in TRACKS:
            similarity = scores.get(track["id"])
            strong_match = track["id"] == best and similarity >= SEMANTIC_MATCH
            fit = evaluate(paper, track, day, similarity, strong_match)
            if fit:
                merit, projects, terms = fit
                ranked.append(Candidate(dict(paper, track=track["id"], projects=projects, matches=terms),
                                        status, merit))
    ranked.sort(key=rank_order)
    picks = best_four(ranked, recent)
    if use_model:
        papers = shortlist(ranked, picks)
        try:
            scores = models.rerank(papers, PROFILE)
        except models.MODEL_ERRORS as error:
            if strict:
                raise
            print(f"::warning::LLM reranking unavailable, using retrieval scores ({error})")
        else:
            final = [replace(c, merit=(c.merit + scores[c.paper["id"]]) / 2)
                     for c in ranked if c.paper["id"] in scores]
            picks = best_four(sorted(final, key=rank_order), recent)
    print(f"Selected {sum(c.status == 'accepted' for c in picks)} verified publications "
          f"out of four papers (target {ACCEPTED_TARGET}).", flush=True)
    return [c.paper for c in picks]


def today():
    return dt.datetime.now(SYDNEY).date()


def history():
    return [json.loads(path.read_text()) for path in sorted(ARCHIVE.glob("*.json"), reverse=True)]


def generate(day, pool, past, use_model, strict=False, enrich=False):
    papers = select(pool, past, day, use_model, strict)
    if enrich:
        # Attach open copies after ranking so the models run once per edition.
        copies = open_copies([p for p in papers if not p.get("version")])
        papers = publications.merge(itertools.chain(papers, copies), [])
    for index, paper in enumerate(papers):
        track = next(t for t in TRACKS if t["id"] == paper["track"])
        brief = make_brief(paper, track, use_model)
        paper.update(brief, top=index == 0)
        paper.pop("matches")
        code = re.search(r"https://github\.com/[\w.-]+/[\w.-]+", paper["abstract"])
        if code:
            paper["code"] = code.group().rstrip(".")
        print(paper["track"], paper["id"], paper.get("venue", "arXiv preprint"),
              paper["source"], paper["title"], flush=True)
    issue = {"date": day.isoformat(), "papers": papers, "synthesis": connect(papers, use_model)}
    validate_edition(issue)
    return issue


def run(day, dry_run=False):
    ARCHIVE.mkdir(exist_ok=True)
    output = ARCHIVE / f"{day}.json"
    if output.exists() and not dry_run:
        print("This edition already exists.")
        return
    pool = discover()
    records = list(publications.papers(day, TRACKS))
    pool.extend(records)
    pool.extend(open_copies([p for p in records if not p.get("abstract")]))
    past = history()
    issue = generate(day, pool, past, os.getenv("USE_OLLAMA") == "1", strict=dry_run, enrich=True)
    if dry_run:
        for paper in issue["papers"]:
            preview = {key: paper[key] for key in ("gap", "approach", "result")}
            print(json.dumps(preview, ensure_ascii=False))
        print(json.dumps(issue["synthesis"], ensure_ascii=False))
        print("Preview only, no changes saved.")
        return
    temp = output.with_suffix(".tmp")
    temp.write_text(json.dumps(issue, ensure_ascii=False, indent=2) + "\n")
    temp.replace(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="Check the next four picks without publishing")
    run(today(), parser.parse_args().dry_run)
