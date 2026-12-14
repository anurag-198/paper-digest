"""Public venue evidence and identity matching for the daily candidate pool."""
import datetime as dt
import hashlib
import html
import json
import re
import subprocess
import time
import unicodedata
import urllib.parse

# Match complete accepted venue IDs. Submission, workshop and decision IDs
# frequently share the same prefix, so prefix matches are unsafe here.
OPENREVIEW = {
    "ICLR.cc": "ICLR", "ICML.cc": "ICML", "NeurIPS.cc": "NeurIPS",
    "thecvf.com/CVPR": "CVPR", "thecvf.com/ICCV": "ICCV",
    "thecvf.com/ECCV": "ECCV", "colmweb.org": "COLM", "MLSys.org": "MLSys",
}
PROCEEDINGS = {
    "CVPR": r"computer vision and pattern recognition",
    "ICCV": r"international conference on computer vision",
    "ECCV": r"european conference on computer vision|computer vision eccv",
    "NAACL": r"north american chapter of the association for computational linguistics",
    "ACL": r"annual meeting of the association for computational linguistics",
    "EMNLP": r"empirical methods in natural language processing",
    "CHI": r"chi conference on human factors in computing systems",
    "UIST": r"user interface software and technology",
    "HAI": r"international conference on human agent interaction",
    "AAMAS": r"autonomous agents and multiagent systems",
    "ICML": r"international conference on machine learning",
    "NeurIPS": r"advances in neural information processing systems",
    "ICLR": r"international conference on learning representations",
    "COLM": r"conference on language modeling",
    "MLSys": r"machine learning and systems",
}
JOURNALS = {
    "TMLR": "transactions on machine learning research",
    "TACL": "transactions of the association for computational linguistics",
    "JMLR": "journal of machine learning research",
    "TPAMI": "ieee transactions on pattern analysis and machine intelligence",
}


def normalize(text):
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", ascii_text.lower()).strip()


def identifiers(paper):
    keys = {paper["id"]}
    if paper.get("doi"):
        keys.add("doi:" + paper["doi"].lower())
    if paper.get("version"):
        keys.add(re.sub(r"v\d+$", "", paper["version"]))
    return keys


def authors_match(a, b):
    def names(p):
        return {name.split()[-1] for author in p["authors"] if (name := normalize(author))}
    left, right = names(a), names(b)
    return len(left & right) >= min(2, len(left), len(right)) and bool(left and right)


def merge(records, past):
    """Keep historical keys stable and combine matching proceedings and arXiv copies."""
    by_key, by_title = {}, {}
    previous = [p for issue in past for p in issue["papers"]]
    seen = {key for p in previous for key in identifiers(p)}
    titles = {normalize(p["title"]) for p in previous}
    for paper in records:
        title = normalize(paper["title"])
        keys = identifiers(paper)
        if title in titles or seen & keys:
            continue
        match = next((by_key[k] for k in keys if k in by_key), None)
        if match is None and title in by_title:
            match = by_title[title]
            if not authors_match(match, paper):
                continue
        if match is None:
            match = paper.copy()
        else:
            # Prefer the bibliographic record for the badge and the open copy for reading.
            if paper.get("venue") and not match.get("venue"):
                match.update(venue=paper["venue"], record=paper["record"], published=paper["published"])
            for field in ("doi", "version", "abstract"):
                if paper.get(field) and not match.get(field):
                    match[field] = paper[field]
            if paper.get("version"):
                match["id"] = paper["id"]
        by_title[title] = match
        for key in keys:
            by_key[key] = match
    return [p for p in {p["id"]: p for p in by_title.values()}.values() if p.get("abstract")]


def accepted_note(note):
    content = {key: field.get("value") for key, field in note["content"].items() if isinstance(field, dict)}
    group = content.get("venueid") or ""
    label = content.get("venue") or ""
    if not note.get("pdate") or note.get("ddate") or re.search(
            r"reject|withdraw|submission|under review|desk reject", label, re.I):
        return
    date = dt.datetime.fromtimestamp(note["pdate"] / 1000, dt.timezone.utc).date()
    if group == "TMLR":
        venue = f"TMLR {date.year}"
    else:
        match = re.fullmatch(r"(.+)/(20\d\d)/(Conference|Evaluations_and_Datasets_Track|Datasets_and_Benchmarks_Track)", group)
        if not match or match[1] not in OPENREVIEW:
            return
        name = OPENREVIEW[match[1]]
        if name.lower() not in label.lower() or match[2] not in label:
            return
        venue = name + " " + match[2]
        distinction = re.search(r"\b(oral|spotlight|poster)\b", label, re.I)
        if distinction:
            venue += " " + distinction[1].title()
    identifier = note["id"]
    if not re.fullmatch(r"[\w-]+", identifier):
        return
    authors = content.get("authors")
    if not content.get("title") or not authors or not all(isinstance(a, str) for a in authors):
        return
    paper = dict(id="or-" + identifier, title=content["title"], authors=authors, venue=venue,
                 published=date.isoformat(), abstract=content.get("abstract") or "",
                 record="https://openreview.net/forum?id=" + identifier)
    if content.get("doi"):
        paper["doi"] = content["doi"].lower()
    return paper


def plain(text):
    return " ".join(html.unescape(re.sub("<[^>]+>", " ", text)).split())


def publication(work):
    container = normalize(" ".join(work.get("container-title", [])))
    if not container or work.get("update-to") or work.get("updated-by"):
        return
    if work["type"] == "proceedings-article":
        if re.search(r"\b(workshops?|adjunct|companion|demos?|tutorials?|findings|extended abstracts)\b", container):
            return
        venue = next((name for name, pattern in PROCEEDINGS.items() if re.search(pattern, container)), None)
    elif work["type"] == "journal-article":
        venue = next((name for name, title in JOURNALS.items() if title == container), None)
        if container == "proceedings of the acm on human computer interaction" and "CSCW" in work.get("issue", ""):
            venue = "CSCW"
    else:
        return
    if not venue or not work.get("title") or not work.get("published"):
        return
    authors = [" ".join([a.get("given", ""), a["family"]]).strip()
               for a in work.get("author", []) if a.get("family")]
    if not authors:
        return
    parts = work["published"]["date-parts"][0]
    published = dt.date(*(parts + [1, 1])[:3])
    doi = work["DOI"].lower()
    identifier = "doi-" + hashlib.sha256(doi.encode()).hexdigest()[:20]
    return dict(id=identifier, title=plain(work["title"][0]), authors=authors, doi=doi,
                record="https://doi.org/" + urllib.parse.quote(doi, safe="/:().-"),
                abstract=plain(work.get("abstract", "")), published=published.isoformat(),
                venue=f"{venue} {published.year}")


def fetch(endpoint, params):
    url = endpoint + "?" + urllib.parse.urlencode(params)
    data = subprocess.check_output(["curl", "-fsSL", "--max-time", "20", "--retry", "1",
                                    "-A", "PaperOrbit/1.0 (+https://github.com/anurag-198/paper-digest)", url])
    return json.loads(data)


def papers(day, tracks):
    start = day.replace(year=day.year-2, day=28 if (day.month, day.day) == (2, 29) else day.day)
    for track in tracks:
        terms = track["queries"]
        term = terms[day.toordinal() % len(terms)]
        # Rotate a secondary query so the candidate pool evolves on quiet days.
        for query in dict.fromkeys([terms[0], term]):
            try:
                data = fetch("https://api2.openreview.net/notes/search",
                             dict(term=query, content="title", source="forum", limit=150))
                yield from parse_records(data["notes"], accepted_note, start, day)
            except (subprocess.CalledProcessError, ValueError, TypeError, KeyError) as error:
                print(f"::warning::OpenReview unavailable for {query} ({type(error).__name__})")
            time.sleep(1)
        filters = f"type:proceedings-article,type:journal-article,from-pub-date:{start},until-pub-date:{day}"
        try:
            data = fetch("https://api.crossref.org/works", {"query.title": term, "filter": filters,
                         "rows": 100, "select": "title,author,DOI,container-title,abstract,published,type,issue,update-to,updated-by"})
            yield from parse_records(data["message"]["items"], publication, start, day)
        except (subprocess.CalledProcessError, ValueError, TypeError, KeyError) as error:
            print(f"::warning::Crossref unavailable for {term} ({type(error).__name__})")


def parse_records(records, parse, start, end):
    for record in records:
        try:
            paper = parse(record)
            if paper and start.isoformat() <= paper["published"] <= end.isoformat():
                yield paper
        except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError):
            continue
