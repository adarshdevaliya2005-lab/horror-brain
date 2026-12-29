"""The library: every movie the app knows about.

starter.json   ships with the app: horror films from Wikipedia's American lists.
library.json   built on your computer while you swipe. It adds films from
               around the world, using three open sources:
                 Wikidata   which films are horror, country, director, RT score
                 Wikipedia  the description and poster
                 IMDb       the rating (their free non-commercial files)
"""
import csv
import gzip
import io
import json
import logging
import re
import time
from pathlib import Path

import requests

DATA = Path(__file__).parent / "data"
STARTER, LIBRARY = DATA / "starter.json", DATA / "library.json"
PAGES, FACTS = DATA / "pages.jsonl", DATA / "facts.jsonl"  # saved as we go, so we can always resume

WIKIDATA = "https://query.wikidata.org/sparql"
WIKIPEDIA = "https://en.wikipedia.org/w/api.php"
IMDB = "https://datasets.imdbws.com/title.ratings.tsv.gz"

web = requests.Session()
web.headers["User-Agent"] = "HorrorBrain/0.2 (personal student project; python-requests)"

# Sentences about the making of a film, not its story.
CREDITS = re.compile(
    r"\b(directed|written|starring|stars|produced|producer|production|released?|release|grossed|box office|"
    r"sequel|prequel|installment|instalment|premiered?|reviews?|critics?|critical|distributed|festival|composed|"
    r"adaptation|adapted|remake|screenplay|cinematograph\w*|filmed|shot|budget|award\w*|nominated|cult (film|classic|following)|"
    r"DVD|Blu-ray|Netflix|Shudder|theaters|theatrical\w*|cast includes|ensemble cast|title role|film debut|franchise|earlier films|popular in|well received|critically|was a (hit|success|flop)|lacked|based on|inspired by|soundtrack|dubbed|rights)\b", re.I)


# Backup for when Wikidata has no country or genre: read it off the first sentence.
NATIONS = {
    "American": "United States", "British": "United Kingdom", "English": "United Kingdom", "Canadian": "Canada",
    "Italian": "Italy", "Australian": "Australia", "French": "France", "German": "Germany", "Japanese": "Japan",
    "Mexican": "Mexico", "Spanish": "Spain", "Irish": "Ireland", "South Korean": "South Korea", "Korean": "South Korea",
    "New Zealand": "New Zealand", "Indian": "India", "Hindi": "India", "Tamil": "India", "Telugu": "India",
    "Malayalam": "India", "Bengali": "India", "Kannada": "India", "Filipino": "Philippines", "Philippine": "Philippines",
    "Indonesian": "Indonesia", "Thai": "Thailand", "Hong Kong": "Hong Kong", "Taiwanese": "Taiwan", "Chinese": "China",
    "Turkish": "Turkey", "Norwegian": "Norway", "Swedish": "Sweden", "Danish": "Denmark", "Finnish": "Finland",
    "Polish": "Poland", "Czech": "Czech Republic", "Czechoslovak": "Czechoslovakia", "Russian": "Russia",
    "Soviet": "Soviet Union", "Brazilian": "Brazil", "Argentine": "Argentina", "Belgian": "Belgium", "Dutch": "Netherlands",
    "Austrian": "Austria", "Nigerian": "Nigeria", "South African": "South Africa", "Iranian": "Iran", "Israeli": "Israel",
    "Malaysian": "Malaysia", "Singaporean": "Singapore", "Serbian": "Serbia", "Icelandic": "Iceland",
    "Vietnamese": "Vietnam", "Pakistani": "Pakistan", "Chilean": "Chile", "Greek": "Greece", "Hungarian": "Hungary"}
GENRES = ("slasher", "zombie", "vampire", "comedy", "science fiction", "psychological", "supernatural", "found footage",
          "thriller", "folk", "body horror", "monster", "anthology", "animated", "action", "fantasy", "mystery", "gothic",
          "werewolf", "ghost")


def read_intro(text):
    """Country, genre, director and year, as told by the first sentence or two."""
    first = re.sub(r"\s+", " ", text)[:260]
    director = re.search(r"directed by ((?:[A-Z]\.|[A-Z][\w'’-]+)(?: (?:[A-Z]\.|[A-Z][\w'’-]+|de|von|van|del))+)", text)
    year = re.search(r"\b(?:18|19|20)\d\d\b", first)
    return {
        "country": sorted({c for word, c in NATIONS.items() if re.search(rf"\b{word}\b(?!-language)", first)}),
        "tag": [g for g in GENRES if g in first.lower()],
        "director": [director.group(1)] if director else [],
        "date": [year.group(0) + "-01-01"] if year else []}


def story(text):
    """Keep the sentences that tell the story, if there are any."""
    text = re.sub(r"\s+", " ", text or "").strip()
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z\"'])", text)
    kept = " ".join(s for s in sentences if not CREDITS.search(s))
    return kept if len(kept) >= 70 else text


def load():
    """(films, finished?) - the biggest library available right now."""
    if LIBRARY.exists():
        saved = json.loads(LIBRARY.read_text(encoding="utf-8"))
        if isinstance(saved, dict):
            return saved["films"], saved["finished"]
    return json.loads(STARTER.read_text(encoding="utf-8")), False


# ---------- Building the big library ----------
def fetch(url, method="GET", **options):
    """One web request, with patience: wait and retry if the site is busy."""
    for attempt in range(5):
        try:
            r = web.request(method, url, timeout=90, **options)
            if r.status_code not in (429, 500, 502, 503, 504):
                r.raise_for_status()
                return r
            wait = r.headers.get("Retry-After", "")
            wait = int(wait) if wait.isdigit() else 3 * 2 ** attempt
        except (requests.ConnectionError, requests.Timeout):
            wait = 3 * 2 ** attempt
        time.sleep(min(wait, 60))
    raise RuntimeError(f"{url.split('/')[2]} is not answering. Try again later.")


def ask_wikidata(query):
    r = fetch(WIKIDATA, "POST", data={"query": query}, headers={"Accept": "application/sparql-results+json"})
    return [{k: v["value"] for k, v in row.items()} for row in r.json()["results"]["bindings"]]


def find_films():
    """{wikidata id: English Wikipedia title} for every horror film."""
    rows = ask_wikidata("""
        SELECT DISTINCT ?film ?title WHERE {
          ?genre wdt:P279* wd:Q200092 .
          ?film wdt:P136 ?genre ; wdt:P31 ?kind .
          VALUES ?kind { wd:Q11424 wd:Q24869 wd:Q506240 wd:Q202866 wd:Q20650540 wd:Q229390 }
          ?page schema:about ?film ; schema:isPartOf <https://en.wikipedia.org/> ; schema:name ?title .
        }""")
    return {r["film"].rsplit("/", 1)[1]: r["title"] for r in rows}


def get_facts(ids):
    """Country, director, IMDb id and so on for a batch of films."""
    label = lambda prop, name: (f'{{ ?film wdt:{prop}/rdfs:label ?v FILTER(LANG(?v) = "en") BIND("{name}" AS ?k) }}')
    plain = lambda prop, name: f'{{ ?film wdt:{prop} ?v BIND("{name}" AS ?k) }}'
    parts = [label("P495", "country"), label("P57", "director"), label("P136", "tag"),
             plain("P345", "imdb"), plain("P577", "date"), plain("P2047", "runtime"),
             '{ ?film p:P444 ?s . ?s ps:P444 ?v ; pq:P447 wd:Q105584 BIND("rt" AS ?k) }']
    rows = ask_wikidata("SELECT ?film ?k ?v WHERE { VALUES ?film { %s } %s }"
                        % (" ".join("wd:" + i for i in ids), " UNION ".join(parts)))
    facts = {i: {} for i in ids}
    for r in rows:
        values = facts[r["film"].rsplit("/", 1)[1]].setdefault(r["k"], [])
        if r["v"] not in values:
            values.append(r["v"])
    return facts


def get_pages(titles):
    """Description and poster for up to 20 Wikipedia pages."""
    data = fetch(WIKIPEDIA, params={
        "action": "query", "format": "json", "formatversion": 2, "redirects": 1,
        "prop": "extracts|pageimages", "exintro": 1, "explaintext": 1, "exlimit": 20,
        "piprop": "thumbnail", "pithumbsize": 500, "pilicense": "any", "pilimit": 20,
        "titles": "|".join(titles)}).json().get("query", {})
    renamed = {r["from"]: r["to"] for r in data.get("normalized", []) + data.get("redirects", [])}
    pages = {p["title"]: p for p in data.get("pages", [])}
    found = {}
    for title in titles:
        now = renamed.get(title, title)
        page = pages.get(renamed.get(now, now), {})
        found[title] = {"text": page.get("extract", ""), "image": page.get("thumbnail")}
    return found


def get_plot(title):
    """The full plot section of one page, as a list of paragraphs."""
    page = fetch(WIKIPEDIA, params={"action": "query", "format": "json", "formatversion": 2, "redirects": 1,
                                    "prop": "extracts", "explaintext": 1, "titles": title}).json()["query"]["pages"][0]
    section = re.search(r"^== *(?:Plot|Synopsis|Story|Plot summary|Premise|Plot synopsis|Summary) *==\s*$(.*?)(?=^== *[^=]|\Z)",
                        page.get("extract", ""), re.M | re.S | re.I)
    lines = section.group(1).split("\n") if section else []
    return [line.strip() for line in lines if line.strip() and not line.startswith("=")]


def get_imdb():
    raw = fetch(IMDB).content
    rows = csv.DictReader(io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(raw)), "utf-8"), delimiter="\t")
    return {r["tconst"]: (float(r["averageRating"]), int(r["numVotes"])) for r in rows}


def make_movie(title, facts, page, imdb):
    """Combine the sources, or return None if the film isn't good enough to show."""
    image, text = page["image"] or {}, page["text"]
    facts = {**facts, **{k: v for k, v in read_intro(text).items() if v and not facts.get(k)}}
    # No poster, no card. Wide pictures are film stills or locations, not posters.
    if not image.get("source") or image["height"] < 1.15 * image["width"]:
        return None
    if len(text) < 120 or "pornographic" in text.lower():
        return None
    years = [int(d[:4]) for d in facts.get("date", []) if re.match(r"\d{4}-", d)]
    if not years:
        return None
    rating = next((imdb[i] for i in facts.get("imdb", []) if i in imdb), (None, 0))
    rt = [int(v[:-1]) for v in facts.get("rt", []) if re.fullmatch(r"\d{1,3}%", v)]
    runtime = [float(v) for v in facts.get("runtime", []) if re.fullmatch(r"\+?\d+(\.\d+)?", v)]
    tags = {re.sub(r"\s+(film|movie|fiction)$", "", t.lower()) for t in facts.get("tag", [])}
    return {
        "id": title.replace(" ", "_"), "title": re.sub(r" \([^)]*\)$", "", title), "year": min(years),
        "text": text, "poster": re.sub(r"\?utm_.*", "", image["source"]) if "upload." in image["source"] else image["source"], "tags": sorted(tags - {"horror", "film"}),
        "countries": facts.get("country", []), "director": ", ".join(facts.get("director", [])[:2]),
        "runtime": int(runtime[0]) if runtime and 30 <= runtime[0] <= 400 else None,
        "imdb": rating[0], "votes": rating[1], "imdb_id": next(iter(facts.get("imdb", [])), None),
        "rt": rt[0] if rt else None,
    }


def merge(starter, found):
    """Add new films. A film that was in the starter keeps its old id, so your ratings survive."""
    name = lambda m: (re.sub(r"\W", "", m["title"].lower()), m["year"])
    films = {m["id"]: m for m in starter}
    known = {name(m): m["id"] for m in starter}
    for m in found:
        old = m["id"] if m["id"] in films else known.get(name(m), m["id"])
        films[old] = {**m, "id": old}
    return list(films.values())


def read_saved(path):
    saved = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                saved.update(json.loads(line))
            except ValueError:
                pass  # half-written line from being stopped
    return saved


def save_line(path, batch):
    with path.open("a", encoding="utf-8") as f:
        f.write("\n" + json.dumps(batch))


def build(progress=lambda message, done, total: None, publish=lambda films: None):
    """Grows the library, handing over a bigger one every few hundred films.

    Facts and ratings come first and pages second, so every new film arrives
    complete. Safe to stop: it carries on from where it was.
    """
    starter = json.loads(STARTER.read_text(encoding="utf-8"))
    pages, facts, imdb, clean = read_saved(PAGES), read_saved(FACTS), {}, True
    title_of = {m["id"].replace("_", " "): m for m in starter}
    for title, m in title_of.items():
        pages.setdefault(title, {"text": m["text"], "image": {"source": m["poster"], "width": 2, "height": 3}})

    def share(films, finished=False):
        found = [make_movie(t, facts.get(i, {}), pages[t], imdb) for i, t in films.items() if t in pages]
        library = merge(starter, [m for m in found if m])
        temporary = LIBRARY.with_suffix(".tmp")
        temporary.write_text(json.dumps({"finished": finished, "films": library}, ensure_ascii=False), encoding="utf-8")
        temporary.replace(LIBRARY)
        publish(library)
        return library

    progress("Finding horror from around the world", 0, 0)
    films = find_films()
    if len(films) < 500:
        raise RuntimeError("Wikidata sent back too few films. Try again later.")
    share(films)

    progress("Fetching IMDb ratings", 0, 0)
    try:
        imdb.update(get_imdb())
    except Exception:
        logging.exception("No IMDb ratings this time")
        clean = False

    # Films we already have pages for get their ratings first.
    todo = sorted((i for i in films if i not in facts), key=lambda i: films[i] not in pages)
    for n in range(0, len(todo), 150):
        progress("Matching films to their ratings", n, len(todo))
        try:
            batch = get_facts(todo[n:n + 150])
            facts.update(batch)
            save_line(FACTS, batch)
        except Exception:
            logging.exception("Skipped a batch of facts")
            clean = False
        if n // 150 % 10 == 9:
            share(films)
    share(films)

    def worth(i):
        """Fetch well-loved films first, and push ones from outside America up the queue."""
        votes = max((imdb[x][1] for x in facts.get(i, {}).get("imdb", []) if x in imdb), default=0)
        return votes * (1 if "United States" in facts.get(i, {}).get("country", []) else 5)

    todo = [films[i] for i in sorted(films, key=worth, reverse=True) if films[i] not in pages]
    for n in range(0, len(todo), 20):
        progress("Collecting posters and stories", len(films) - len(todo) + n, len(films))
        batch = get_pages(todo[n:n + 20])
        pages.update(batch)
        save_line(PAGES, batch)
        if n // 20 % 25 == 24:
            share(films)
    return share(films, finished=clean)


if __name__ == "__main__":
    done = build(lambda message, n, total: print(f"{message} {n}/{total}" if total else message))
    print(f"Done: {len(done)} films")
