"""Run with: python -m pytest"""
import gzip
import os
import tempfile

os.environ["HORROR_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["HORROR_OFFLINE"] = "1"

import json
import pytest
from fastapi.testclient import TestClient

import app as website
import library
from brain import MOODS, Brain, Feedback

brain = website.brain = Brain(json.loads(library.STARTER.read_text(encoding="utf-8")))
client = TestClient(website.app)


def column(mood):
    return list(MOODS).index(mood)


def test_moods_find_obvious_films():
    def fits(title, mood):
        row = next(i for i, m in enumerate(brain.movies) if m["title"] == title)
        return brain.fits[row, column(mood)]
    for title, mood in [("Zombieland", "outbreak"), ("Dracula", "gothic"), ("The Exorcist", "occult"),
                        ("The Conjuring 2", "haunted"), ("Lake Placid", "creature"), ("A Haunted House", "funny")]:
        assert fits(title, mood), (title, mood)


@pytest.mark.parametrize("mood", ["haunted", "outbreak", "gothic"])
def test_learns_from_swipes_alone(mood):
    """A made-up person who only swipes right on one kind of horror."""
    feedback, hits = [], []
    for _ in range(40):
        card = brain.deck(feedback, count=1)[0]
        hit = bool(brain.fits[brain.row_of[card["id"]], column(mood)])
        hits.append((card["lane"], hit))
        feedback.append(Feedback(card["id"], "like" if hit else "skip"))
    assert len({f.movie_id for f in feedback}) == 40
    taste = [hit for lane, hit in hits[16:] if lane == "taste"]
    assert sum(taste) / len(taste) > 2 * brain.fits[:, column(mood)].mean()


def test_world_cards_come_from_abroad_and_travel():
    cards = [c for c in brain.deck([], weirdness="weird", count=16) if c["lane"] == "world"]
    assert len(cards) == 8 and all("United States" not in c["countries"] for c in cards)
    assert len({c["countries"][0] for c in cards}) >= 4


def test_filters():
    for card in brain.deck([], count=8, countries=["Canada", "Italy"], decades=[1980]):
        assert {"Canada", "Italy"} & set(card["countries"]) and 1980 <= card["year"] < 1990
    for card in brain.deck([], count=8, abroad=True, kinds=["gothic"]):
        assert "United States" not in card["countries"] and brain.fits[brain.row_of[card["id"]], column("gothic")]
    assert brain.deck([], min_imdb=9.9) == []


def test_running_out_of_films_is_fine():
    small = Brain(brain.movies[:40])
    assert len(small.deck([], count=100)) == 40


def test_full_trip_through_the_website():
    first = client.get("/api/deck?count=2").json()["cards"]
    sent = {"movie_id": first[0]["id"], "status": "watched", "rating": 4.3}
    assert client.post("/api/feedback", json=sent).status_code == 200
    assert client.get("/api/me").json()["watched"][0]["rating"] == 4.3
    assert client.get("/api/deck?count=1").json()["cards"][0]["id"] != first[0]["id"]
    assert client.delete("/api/feedback/" + first[0]["id"]).status_code == 200
    assert client.get("/api/deck?count=1").json()["cards"][0]["id"] == first[0]["id"]


def test_bad_answers_are_refused():
    movie = brain.movies[0]["id"]
    for bad in ({"status": "watched", "rating": 5.1}, {"status": "watched"}, {"status": "like", "rating": 3}):
        assert client.post("/api/feedback", json={"movie_id": movie, **bad}).status_code == 422
    assert client.post("/api/feedback", json={"movie_id": "nope", "status": "like"}).status_code == 404
    assert client.get("/api/deck?kind=banana").status_code == 422


class Reply:
    def __init__(self, data=None, content=b""):
        self.data, self.content = data, content

    def json(self):
        return self.data


def test_building_the_library(monkeypatch, tmp_path):
    """Pretend to be Wikidata, Wikipedia and IMDb."""
    films = {f"Q{i}": f"Film {i}" for i in range(600)} | {"Q900": "Train to Busan", "Q901": "Get Out", "Q902": "No Poster"}
    value = lambda **row: {k: {"value": v} for k, v in row.items()}
    entity = "http://www.wikidata.org/entity/"

    def fake(url, method="GET", **o):
        if url == library.IMDB:
            return Reply(content=gzip.compress(b"tconst\taverageRating\tnumVotes\ntt5700672\t7.6\t250000\n"))
        if url == library.WIKIPEDIA:
            pages = []
            for t in o["params"]["titles"].split("|"):
                page = {"title": t, "extract": f"{t} is a horror film. " + "Passengers fight to survive as a zombie outbreak spreads. " * 3}
                if t != "No Poster":
                    page["thumbnail"] = {"source": f"https://x/{t}.jpg", "width": 250, "height": 370}
                pages.append(page)
            return Reply({"query": {"pages": pages}})
        query = o["data"]["query"]
        if "DISTINCT" in query:
            rows = [value(film=entity + q, title=t) for q, t in films.items()]
        else:
            rows = [value(film=entity + q, k="date", v="2017-02-24T00:00:00Z") for q in films if f"wd:{q} " in query]
            if "wd:Q900 " in query:
                rows += [value(film=entity + "Q900", k=k, v=v) for k, v in [
                    ("country", "South Korea"), ("imdb", "tt5700672"), ("rt", "8.1/10"), ("rt", "95%"), ("tag", "zombie film"), ("runtime", "118")]]
        return Reply({"results": {"bindings": rows}})

    monkeypatch.setattr(library, "fetch", fake)
    monkeypatch.setattr(library, "LIBRARY", tmp_path / "library.json")
    monkeypatch.setattr(library, "PAGES", tmp_path / "pages.jsonl")
    monkeypatch.setattr(library, "FACTS", tmp_path / "facts.jsonl")
    shared = []
    result = {m["id"]: m for m in library.build(publish=shared.append)}
    assert len(shared) >= 3 and len(shared[0]) < len(shared[-1])       # it grows as you swipe
    assert library.load()[1] is True
    busan = result["Train_to_Busan"]
    assert (busan["countries"], busan["imdb"], busan["rt"], busan["tags"], busan["runtime"]) == (["South Korea"], 7.6, 95, ["zombie"], 118)
    assert "No_Poster" not in result                                   # no poster, no card
    assert sum(m["title"] == "Get Out" for m in result.values()) == 1  # not listed twice
    assert Brain(list(result.values())).deck([], countries=["South Korea"])[0]["title"] == "Train to Busan"


def test_reading_facts_from_the_first_sentence():
    facts = library.read_intro("Shutter is a 2004 Thai supernatural horror film directed by Banjong Pisanthanakun and Parkpoom Wongpoom.")
    assert facts["country"] == ["Thailand"] and facts["director"] == ["Banjong Pisanthanakun"] and facts["date"] == ["2004-01-01"]
    assert library.read_intro("It is a 2016 English-language Spanish horror film.")["country"] == ["Spain"]


def test_old_swipes_are_kept(monkeypatch, tmp_path):
    import sqlite3
    monkeypatch.setattr(website, "DB_PATH", str(tmp_path / "old.db"))
    with sqlite3.connect(website.DB_PATH) as old:
        old.execute("CREATE TABLE feedback (movie_id, status, rating, predicted, crowd, warm, added)")
        old.execute("INSERT INTO feedback VALUES ('Get_Out', 'want', NULL, 3, 3, 1, 1), ('Scream_(1996_film)', 'watched', 4.5, 3, 3, 1, 2)")
    me = client.get("/api/me").json()
    assert [m["title"] for m in me["saved"]] == ["Get Out"] and me["watched"][0]["rating"] == 4.5


def test_full_plot(monkeypatch):
    text = "Intro.\n\n\n== Plot ==\nA man digs.\n=== Part two ===\nHe finds it.\n\n\n== Cast ==\nSomeone"
    monkeypatch.setattr(library, "fetch", lambda *a, **k: Reply({"query": {"pages": [{"extract": text}]}}))
    assert client.get("/api/plot/Get_Out").json()["plot"] == ["A man digs.", "He finds it."]


def test_director_stops_at_the_full_stop():
    read = lambda name: library.read_intro(f"It is a 2013 Japanese horror film directed by {name}. The film stars nobody.")["director"]
    assert read("Hideo Nakata") == ["Hideo Nakata"] and read("George A. Romero") == ["George A. Romero"]
