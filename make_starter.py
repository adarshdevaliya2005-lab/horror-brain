"""Builds data/starter.json from github.com/prust/wikipedia-movie-data (movies.json)."""
import json
import re
import sys
from urllib.parse import unquote

from library import STARTER

NATIONS = {"American": "United States", "British": "United Kingdom", "Canadian": "Canada", "Italian": "Italy",
           "Australian": "Australia", "French": "France", "German": "Germany", "Japanese": "Japan",
           "Mexican": "Mexico", "Spanish": "Spain", "Irish": "Ireland", "South Korean": "South Korea",
           "New Zealand": "New Zealand", "Indian": "India", "Filipino": "Philippines"}

films = {}
for m in json.load(open(sys.argv[1], encoding="utf-8")):
    text = m.get("extract") or ""
    wide = (m.get("thumbnail_width") or 0) > (m.get("thumbnail_height") or 1)
    if "Horror" not in m["genres"] or not m.get("thumbnail") or wide or len(text) < 120:
        continue
    key = unquote(m["href"]).split("#")[0]
    first = text[:220]
    director = re.search(r"directed by ([A-Z][\w.'’-]+(?: (?:[A-Z][\w.'’-]*|de|von|van|del))+)", text)
    films[key] = {
        "id": key, "title": m["title"], "year": m["year"], "text": text, "poster": m["thumbnail"],
        "tags": sorted({g.lower() for g in m["genres"]} - {"horror"}),
        "countries": [c for word, c in NATIONS.items() if re.search(rf"\b{word}\b", first)],
        "director": director.group(1).rstrip(".") if director else "", "runtime": None,
        "imdb": None, "votes": 0, "imdb_id": None, "rt": None}
STARTER.write_text(json.dumps(list(films.values()), ensure_ascii=False), encoding="utf-8")
print(len(films), "films")
