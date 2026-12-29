"""The backend: connects the page, the brain, the library and the database."""
import logging
import os
import sqlite3
import threading
from collections import Counter
from contextlib import asynccontextmanager, closing
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

import library
from brain import COLD_START, MOODS, Brain, Feedback

HERE = Path(__file__).parent
DB_PATH = os.environ.get("HORROR_DB", str(HERE / "data" / "swipes.db"))
films, finished = library.load()
brain = Brain(films)
status = {"building": False, "message": "", "done": 0, "total": 0, "error": None}


def use(films):
    global brain
    brain = Brain(films)


def grow_library():
    """Runs in the background, so you can swipe while it works."""
    status.update(building=True, error=None)
    try:
        library.build(lambda message, done, total: status.update(message=message, done=done, total=total), use)
    except Exception as e:
        logging.exception("Could not finish the big library")
        status["error"] = str(e)
    finally:
        status["building"] = False


@asynccontextmanager
async def lifespan(_):
    connect().close()  # sets up the database before the first visitor
    if not finished and not os.environ.get("HORROR_OFFLINE"):
        threading.Thread(target=grow_library, daemon=True).start()
    yield


app = FastAPI(title="Horror Brain", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


@app.middleware("http")
async def always_fresh(request, call_next):
    """Without this, browsers can keep showing an old design after an update."""
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-cache"
    return response


def connect():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    tables = {r["name"] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if "answers" not in tables:
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS answers (
                movie_id  TEXT PRIMARY KEY,
                status    TEXT NOT NULL CHECK (status IN ('watched', 'like', 'saved', 'skip')),
                rating    REAL CHECK (rating BETWEEN 1 AND 5),
                predicted REAL NOT NULL,    -- our guess BEFORE you answered
                crowd     REAL NOT NULL,    -- the simple guess we want to beat
                warm      INTEGER NOT NULL, -- 1 if the brain had enough answers to guess
                added     INTEGER NOT NULL)""")
            if "feedback" in tables:  # bring over swipes from version 2
                db.execute("""INSERT OR IGNORE INTO answers SELECT movie_id, REPLACE(status, 'want', 'saved'),
                              rating, predicted, crowd, 0, added FROM feedback""")
    return db


def load(db, brain):
    return [r for r in db.execute("SELECT * FROM answers ORDER BY added") if r["movie_id"] in brain.row_of]


def to_feedback(rows):
    return [Feedback(r["movie_id"], r["status"], r["rating"]) for r in rows]


class Answer(BaseModel):
    movie_id: str
    status: Literal["watched", "like", "saved", "skip"]
    rating: float | None = Field(default=None, ge=1, le=5)

    @model_validator(mode="after")
    def rating_matches_status(self):
        if (self.status == "watched") != (self.rating is not None):
            raise ValueError("Give a rating if you watched it, and only then")
        return self


@app.get("/")
def page():
    return FileResponse(HERE / "static" / "index.html")


@app.get("/api/library")
def about_library():
    b = brain
    countries = Counter(c for m in b.movies for c in m["countries"])
    return {**status, "films": len(b.movies), "abroad": int(b.abroad.sum()), "rated": sum(m["imdb"] is not None for m in b.movies),
            "kinds": [{"key": k, "name": name} for k, (_, name, _) in MOODS.items()],
            "decades": sorted({m["year"] // 10 * 10 for m in b.movies}, reverse=True),
            "countries": [{"name": c, "films": n} for c, n in countries.most_common()]}


@app.get("/api/wall")
def wall():
    return brain.wall()


@app.get("/api/deck")
def deck(weirdness: Literal["classics", "mixed", "weird"] = "mixed", country: list[str] = Query([]), abroad: bool = False,
         decade: list[int] = Query([]), kind: list[str] = Query([]), min_imdb: float = Query(0, ge=0, le=10),
         count: int = Query(3, ge=1, le=10), exclude: list[str] = Query([])):
    if any(k not in MOODS for k in kind):
        raise HTTPException(422, "I don't know that kind of horror")
    b = brain
    with closing(connect()) as db:
        rows = load(db, b)
    return {"cards": b.deck(to_feedback(rows), weirdness, exclude, count, countries=country, abroad=abroad,
                            decades=decade, kinds=kind, min_imdb=min_imdb)}


@app.get("/api/plot/{movie_id:path}")
def plot(movie_id: str):
    if movie_id not in brain.row_of:
        raise HTTPException(404, "I don't know that film")
    try:
        return {"plot": library.get_plot(movie_id.replace("_", " "))}
    except Exception as e:
        raise HTTPException(502, "Wikipedia is not answering") from e


@app.post("/api/feedback")
def save(answer: Answer):
    b = brain
    if answer.movie_id not in b.row_of:
        raise HTTPException(404, "I don't know that film")
    with closing(connect()) as db, db:
        others = [r for r in load(db, b) if r["movie_id"] != answer.movie_id]
        # Guess first, then look at the answer. Otherwise we'd be cheating.
        predicted, crowd = b.predict(answer.movie_id, to_feedback(others))
        added = db.execute("SELECT COALESCE(MAX(added), 0) + 1 FROM answers").fetchone()[0]
        db.execute("INSERT OR REPLACE INTO answers VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (answer.movie_id, answer.status, answer.rating, predicted, crowd,
                    int(len(others) >= COLD_START and b.votes.any()), added))
    return {"ok": True}


@app.delete("/api/feedback/{movie_id:path}")
def undo(movie_id: str):
    with closing(connect()) as db, db:
        if db.execute("DELETE FROM answers WHERE movie_id = ?", (movie_id,)).rowcount == 0:
            raise HTTPException(404, "You haven't answered that one")
    return {"ok": True}


@app.get("/api/me")
def me():
    b = brain
    with closing(connect()) as db:
        rows = load(db, b)
    shelf = lambda kind: [{**b.describe(b.row_of[r["movie_id"]]), "rating": r["rating"]}
                          for r in reversed(rows) if r["status"] == kind]

    # Fair test: only ratings where the brain had already warmed up.
    tested = [r for r in rows if r["status"] == "watched" and r["warm"]]
    error = lambda key: round(sum(abs(r["rating"] - r[key]) for r in tested) / len(tested), 2)
    return {"answers": len(rows), "saved": shelf("saved"), "liked": shelf("like"), "watched": shelf("watched"),
            "taste": b.taste(to_feedback(rows)),
            "score": {"count": len(tested), "brain": error("predicted"), "crowd": error("crowd")} if tested else None}
