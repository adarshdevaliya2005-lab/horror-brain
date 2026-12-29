"""The brain: learns your horror taste and picks the next cards.

1. FEATURES  Each film becomes numbers: story words, tags, mood, director, place.
2. MOODS     Latent semantic analysis scores how well a story fits each kind of horror.
3. LEARNING  Ridge regression, written by hand, learns from your answers.
4. PICKING   Cards come from three lanes, so it never gets stuck in a rut:
               taste  what it thinks you'll love
               world  the best from countries you've seen least
               wild   strange films unlike the rest of the library
5. REASONS   The same maths explains each pick.
"""
from dataclasses import dataclass

import numpy as np
from scipy.sparse import csr_matrix, hstack
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.preprocessing import normalize

from library import story

# How much each kind of information matters. Change these and see what happens!
WEIGHTS = {"story": 0.30, "tag": 0.25, "mood": 0.25, "director": 0.10, "place": 0.10}

TASTE_STRENGTH = 1.5    # how far your taste can pull a guess from IMDb's score
MOOD_STRENGTH = 0.05    # lets the brain learn "this person rates everything low"
EXPLORE = 0.25          # 0 = only safe picks, higher = more surprises
SAMENESS_PENALTY = 1.2  # stops it showing look-alikes in a row
VIBE_PULL = 0.3         # how strongly your last few swipes count as tonight's mood
COLD_START = 5          # answers needed before it talks about your taste
ABROAD_BONUS = 0.4      # most lists are full of American films, so tip the scales a little
MIN_VOTES = 150         # films with fewer IMDb votes than this need a very good reason

# How sure each answer makes us (lower = surer), and how much you liked it
# compared with the crowd. A "no" is weak evidence: maybe it was just the poster.
NOISE = {"watched": 0.15, "saved": 0.4, "like": 0.6, "skip": 2.0}
SWING = {"saved": 0.9, "like": 0.7, "skip": -0.6}

# Which lane each card in a row of four comes from, and how much fame helps.
WEIRDNESS = {
    "classics": (["taste", "taste", "taste", "world"], 1.0),
    "mixed": (["taste", "world", "taste", "wild"], 0.5),
    "weird": (["world", "wild", "wild", "world"], 0.0),
}

# Each mood: button label, plain name, and words that signal it.
MOODS = {
    "funny": ("Make me laugh", "horror comedy", "comedy parody spoof satire comedic comic humor funny"),
    "gory": ("Blood and guts", "slashers and gore", "slasher splatter gore killer massacre chainsaw murders cannibal torture butcher masked"),
    "haunted": ("Haunt me", "hauntings", "ghost ghosts haunted haunting house spirit spirits paranormal poltergeist mansion"),
    "mind": ("Mess with my head", "psychological horror", "psychological hallucinations sanity paranoia nightmares reality dreams mind memories delusions insane"),
    "creature": ("Big nasty creatures", "monsters", "monster creature monsters creatures giant alien beast mutant shark werewolf"),
    "outbreak": ("End of the world", "zombies and outbreaks", "zombie zombies outbreak virus infected apocalypse survivors undead plague epidemic"),
    "occult": ("Cults and curses", "cults and curses", "witch witches cult satanic ritual demon demonic possessed possession exorcism curse occult devil"),
    "gothic": ("Vampires and velvet", "vampires", "vampire vampires dracula gothic castle count blood coffin immortal"),
    "sad": ("Break my heart", "sad stories", "grief grieving loss mourning tragic dying dead son daughter mother widow suicide child"),
}

# Good first cards while there are no IMDb ratings yet: well known and all different.
FIRST_CARDS = ["Train to Busan", "Get Out", "Ring", "The Shining", "Tumbbad", "Let the Right One In", "Alien", "The Wailing",
               "Suspiria", "Hereditary", "REC", "Audition", "The Thing", "A Tale of Two Sisters", "Martyrs", "Scream",
               "Shaun of the Dead", "The Exorcist", "Shutter", "The Orphanage", "Under the Shadow", "Midsommar", "House",
               "Goodnight Mommy", "The Host", "Cure", "Psycho", "Raw", "The Descent", "Satan's Slaves", "The Babadook"]

STOP_WORDS = list(ENGLISH_STOP_WORDS.union(
    "film films movie horror american based novel story plot follows centers directed written starring stars produced "
    "released release feature titled known set events character characters year years".split()))


@dataclass
class Feedback:
    movie_id: str
    status: str                  # "watched", "like", "saved" or "skip"
    rating: float | None = None  # 1.0 to 5.0, only when watched


class Brain:
    def __init__(self, movies):
        self.movies = movies
        self.row_of = {m["id"]: i for i, m in enumerate(movies)}
        self.stories = [story(m["text"]) for m in movies]
        self._score_moods()
        self._build_features()
        self._build_crowd_score()

    # ---------- 2. MOODS (needed first, because moods are also features) ----------
    def _score_moods(self):
        """LSA squeezes thousands of words into 120 themes, so 'spectre' can
        match 'ghost' even when the exact word is missing."""
        text = [f"{s} {' '.join(m['tags'])} {' '.join(m['tags'])}" for s, m in zip(self.stories, self.movies)]
        self.words = TfidfVectorizer(min_df=3, max_df=0.4, max_features=20000, stop_words=STOP_WORDS, sublinear_tf=True)
        self.story_matrix = self.words.fit_transform(text)
        svd = TruncatedSVD(min(120, self.story_matrix.shape[1] - 1), random_state=0)
        themes = normalize(svd.fit_transform(self.story_matrix))

        scores, fits = [], []
        for _, _, seeds in MOODS.values():
            seed = self.words.transform([seeds])
            exact = (self.story_matrix @ seed.T).toarray().ravel()
            similar = themes @ normalize(svd.transform(seed)).ravel()
            both = exact / max(exact.max(), 1e-9) + 0.5 * similar
            scores.append(both.argsort().argsort() / max(len(both) - 1, 1))  # 0 = worst fit, 1 = best
            fits.append((scores[-1] > 0.85) & (exact > 0))  # clearly this mood, not just nearby
        self.moods, self.fits = np.array(scores).T, np.array(fits).T

    # ---------- 1. FEATURES ----------
    def _build_features(self):
        as_is = lambda items: TfidfVectorizer(analyzer=lambda m: items(m), min_df=2)
        blocks = [("story", self.story_matrix, self.words.get_feature_names_out())]
        for kind, maker in {
            "tag": as_is(lambda m: m["tags"]),
            "director": as_is(lambda m: [m["director"]] if m["director"] else []),
            "place": as_is(lambda m: [c for c in m["countries"] if c != "United States"] + [f"{m['year'] // 10 * 10}s"]),
        }.items():
            blocks.append((kind, maker.fit_transform(self.movies), maker.get_feature_names_out()))
        blocks.append(("mood", normalize(csr_matrix(self.moods * self.fits)), [name for _, name, _ in MOODS.values()]))

        self.X = hstack([b * np.sqrt(WEIGHTS[k]) for k, b, _ in blocks]).tocsr()
        self.features = [(k, n) for k, _, names in blocks for n in names]
        centre = normalize(np.asarray(self.X.mean(0)))
        usual = np.asarray(self.X @ centre.T).ravel()
        self.odd = (-usual).argsort().argsort() / max(len(usual) - 1, 1)  # 0 = typical, 1 = strangest
        self.abroad = np.array([bool(m["countries"]) and "United States" not in m["countries"] for m in self.movies])
        self.size = np.asarray(self.X.multiply(self.X).sum(1)).ravel()

    def _build_crowd_score(self):
        """Starting guess for each film: IMDb's score, on our 1 to 5 scale.

        A 9/10 from 12 people is less believable than an 8/10 from 5,000, so
        films with few votes get pulled towards the average.
        """
        self.votes = votes = np.array([m["votes"] or 0 for m in self.movies], float)
        score = np.array([m["imdb"] or 0 for m in self.movies], float)
        average = score[votes > 0].mean() if votes.any() else 5.5
        shrunk = (votes * score + 500 * average) / (votes + 500)
        self.crowd = 1 + (shrunk - 1) / 9 * 4
        if votes.any():
            self.fame = np.log1p(votes) / np.log1p(votes).max()
        else:  # before the IMDb file arrives: famous films have longer articles
            length = np.array([len(m["text"]) for m in self.movies], float)
            self.fame = 0.6 * np.clip(length / 1200, 0, 1)
        first = {name: i for i, name in enumerate(FIRST_CARDS)}
        newest = {}
        for i, m in enumerate(self.movies):
            if m["title"] in first:
                best = newest.get(m["title"])
                if best is None or self.fame[i] > self.fame[best]:
                    newest[m["title"]] = i
        for i in newest.values():
            self.fame[i] = max(self.fame[i], 0.95)

    # ---------- 3. LEARNING ----------
    def _target(self, f, row):
        """What each answer means as a number from 1 to 5."""
        if f.status == "watched":
            return f.rating
        return float(np.clip(self.crowd[row] + SWING[f.status], 1, 5))

    def _alike(self, rows):
        return (self.X @ self.X[rows].T).toarray()

    def learn(self, feedback):
        """Ridge regression in its "dual" form.

        We learn how you DIFFER from the public score. The matrix is only
        (answers x answers), so relearning after every swipe is instant.
        """
        rows = np.array([self.row_of[f.movie_id] for f in feedback], dtype=int)
        own = TASTE_STRENGTH * self.size + MOOD_STRENGTH
        if len(rows) == 0:
            return rows, np.zeros(0), self.crowd.copy(), np.sqrt(own)

        difference = np.array([self._target(f, r) for f, r in zip(feedback, rows)]) - self.crowd[rows]
        similarity = TASTE_STRENGTH * self._alike(rows) + MOOD_STRENGTH
        inverse = np.linalg.inv(similarity[rows] + np.diag([NOISE[f.status] for f in feedback]))
        influence = inverse @ difference
        predicted = np.clip(self.crowd + similarity @ influence, 1, 5)
        explained = np.einsum("ij,ij->i", similarity @ inverse, similarity)
        return rows, influence, predicted, np.sqrt(np.clip(own - explained, 0, None))

    def predict(self, movie_id, feedback):
        """(our guess, the public score) for one film."""
        row = self.row_of[movie_id]
        return float(self.learn(feedback)[2][row]), float(self.crowd[row])

    def vibe(self, feedback):
        """Guess tonight's mood from your last 8 answers. One number per mood."""
        total = np.zeros(len(MOODS))
        for age, f in enumerate(reversed(feedback[-8:])):
            liked = {"like": 1, "saved": 1, "skip": -0.3}.get(f.status, ((f.rating or 3) - 3) / 2)
            total += liked * 0.85 ** age * self.fits[self.row_of[f.movie_id]]
        return total / max(np.abs(total).max(), 1)

    # ---------- 4. PICKING ----------
    def allowed(self, countries=(), abroad=False, decades=(), kinds=(), min_imdb=0):
        """Which films survive the filters."""
        ok = np.ones(len(self.movies), bool)
        if countries:
            ok &= np.array([any(c in countries for c in m["countries"]) for m in self.movies])
        if abroad:
            ok &= self.abroad
        if decades:
            ok &= np.array([m["year"] // 10 * 10 in decades for m in self.movies])
        if kinds:
            ok &= self.fits[:, [list(MOODS).index(k) for k in kinds]].any(1)
        if min_imdb:
            ok &= np.array([(m["imdb"] or 0) >= min_imdb for m in self.movies])
        return ok

    def deck(self, feedback, weirdness="mixed", exclude=(), count=3, **filters):
        rows, influence, predicted, unsure = self.learn(feedback)
        waiting = [self.row_of[i] for i in exclude if i in self.row_of]
        open_to = self.allowed(**filters)
        open_to[rows] = open_to[waiting] = False
        lanes, fame_bonus = WEIRDNESS[weirdness]

        base = predicted + fame_bonus * self.fame + VIBE_PULL * self.fits @ self.vibe(feedback) + EXPLORE * unsure + ABROAD_BONUS * self.abroad
        if self.votes.any():
            base = base - 1.0 * (self.votes < MIN_VOTES)
        visited = {}  # how often you've been shown each country
        for row in list(rows) + waiting:
            for c in self.movies[row]["countries"]:
                visited[c] = visited.get(c, 0) + 1

        recent = (list(rows) + waiting)[-6:]
        cards = []
        while len(cards) < count and open_to.any():
            lane = lanes[(len(rows) + len(waiting) + len(cards)) % 4]
            score = base - (SAMENESS_PENALTY * self._alike(np.array(recent)).max(1) if recent else 0)
            if lane == "world" and (open_to & self.abroad).any():
                fresh = np.array([max((1 / (1 + visited.get(c, 0)) for c in m["countries"]), default=0) for m in self.movies])
                score = np.where(self.abroad, score + 0.8 * fresh, -np.inf)
            elif lane == "wild":
                score = score + 1.2 * self.odd
            score = np.where(open_to, score, -np.inf)
            if not np.isfinite(score.max()):
                score = np.where(open_to, base, -np.inf)
            pick = int(np.argmax(score))
            rated = sum(f.status == "watched" for f in feedback)
            cards.append({**self.describe(pick), "lane": lane,
                          "predicted": round(float(predicted[pick]), 1) if rated >= 3 else None,
                          "why": self._why(pick, rows, influence, feedback, lane, visited)})
            open_to[pick] = False
            recent = (recent + [pick])[-6:]
            for c in self.movies[pick]["countries"]:
                visited[c] = visited.get(c, 0) + 1
        return cards

    def describe(self, row):
        m = self.movies[row]
        names = [name for _, name, _ in MOODS.values()]
        fits = [names[i] for i in np.argsort(-self.moods[row] * self.fits[row])[:2] if self.fits[row, i]]
        keep = ("id", "title", "year", "poster", "countries", "director", "runtime", "imdb", "votes", "imdb_id", "rt")
        return {**{k: m[k] for k in keep}, "plot": self.stories[row], "moods": fits, "tags": m["tags"][:4]}

    def wall(self, count=40):
        """Well-known films for the background."""
        return [self.movies[i]["poster"] for i in np.argsort(-self.fame, kind="stable")[:count]]

    # ---------- 5. REASONS ----------
    def _top_features(self, values, count, sign=1):
        """Strongest readable features. Single story words are too noisy to show."""
        chosen = []
        for i in np.argsort(-sign * values):
            if sign * values[i] <= 0.01 or len(chosen) == count:
                break
            kind, name = self.features[i]
            if kind != "story" and not name[0].isdigit():  # decades make dull reasons
                chosen.append({"name": name, "strength": round(float(values[i]), 3)})
        return chosen

    def _why(self, pick, rows, influence, feedback, lane, visited):
        parts = []
        if lane == "world" and self.abroad[pick]:
            country = min(self.movies[pick]["countries"], key=lambda c: visited.get(c, 0))
            the = "the " if country in ("United Kingdom", "Philippines", "Netherlands", "Czech Republic", "Soviet Union") else ""
            parts.append(f"Your first stop in {the}{country}." if not visited.get(country) else f"One of the better ones from {the}{country}.")
        elif lane == "wild":
            parts.append("A strange one. Not much else here is like it.")
        if len(rows):
            pulls = (self.X[rows] @ self.X[pick].T).toarray().ravel() * influence
            best = int(np.argmax(pulls))
            if pulls[best] > 0.06 and feedback[best].status != "skip":
                f, title = feedback[best], self.movies[rows[best]]["title"]
                did = f"gave {f.rating:.1f}" if f.status == "watched" else {"like": "liked", "saved": "saved"}[f.status]
                parts.append(f"Shares some DNA with {title}, which you {did}.")
        if len(rows) >= COLD_START and len(parts) < 2:
            weights = TASTE_STRENGTH * np.asarray(self.X[rows].T @ influence).ravel()
            liked = self._top_features(weights * self.X[pick].toarray().ravel(), 2)
            if liked:
                parts.append("You keep going for " + " and ".join(x["name"] for x in liked) + ".")
        return " ".join(parts) or ("Horror fans rate this one highly." if self.crowd[pick] > 3.4 else "A hunch. Tell me if I'm wrong.")

    def taste(self, feedback):
        if len(feedback) < COLD_START:
            return {"likes": [], "dislikes": []}
        rows, influence, _, _ = self.learn(feedback)
        weights = TASTE_STRENGTH * np.asarray(self.X[rows].T @ influence).ravel()
        return {"likes": self._top_features(weights, 6), "dislikes": self._top_features(weights, 4, sign=-1)}
