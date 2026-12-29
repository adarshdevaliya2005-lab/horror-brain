# Horror Brain

[![Tests](https://github.com/adarshdevaliya2005-lab/horror-brain/actions/workflows/tests.yml/badge.svg)](https://github.com/adarshdevaliya2005-lab/horror-brain/actions/workflows/tests.yml)

Swipe through thousands of horror films from around the world. It learns your taste, goes looking in countries you haven't tried, and says why it picked each one.

![A film card for The Wicker Man, with its scores, story and the reason it was picked](docs/card.jpg)

| The Crypt, your watchlist | Rating a film |
|---|---|
| ![A grid of saved film posters](docs/crypt.jpg) | ![A five-star rating box with decimals](docs/rating.jpg) |

## Controls

- **Swipe right:** I like it
- **Swipe left:** not for me
- **Swipe up:** seen it, then rate it from 1 to 5
- **Swipe down:** save it to The Crypt, your watchlist
- **Tap:** the story, and the full plot if you want it

Buttons and arrow keys do the same things.

## Run it

You need Python 3.10 or newer.

- **Mac:** double-click `start.command`
- **Windows:** double-click `start.bat`
- **Linux:** run `sh start.sh`

It starts with 1,592 films, and collects thousands more from around the world while you swipe. New films and IMDb ratings appear as they arrive. This needs internet. If you stop it halfway, it carries on next time.

To collect the list again later, delete `library.json`, `pages.jsonl` and `facts.jsonl` in `data`, then restart.

## How it works

1. **Features:** TF-IDF turns each story into numbers, next to tags, director, country and decade.
2. **Moods:** latent semantic analysis scores how well each story fits nine kinds of horror. Your last few swipes hint at tonight's mood.
3. **Learning:** ridge regression, written by hand in `brain.py`, learns how you differ from IMDb's score. A rating counts most, a "not for me" least.
4. **Picking:** cards come from three lanes: your taste, the best from countries you've seen least, and strange films unlike the rest. A bandit rule adds a bonus for films it is unsure about.
5. **Reasons:** the learned weights show what led to each pick.

| File | Job |
|---|---|
| `brain.py` | The recommender |
| `library.py` | Collects films from Wikidata, Wikipedia and IMDb |
| `app.py` | The API and database (FastAPI, SQLite) |
| `static/` | The swipe interface |
| `make_starter.py` | Rebuilds the starter list |
| `test_app.py` | Tests: `pip install -r requirements-dev.txt`, then `python -m pytest` |

## Limits

- Only films with an English Wikipedia page and a poster are included.
- Rotten Tomatoes scores come from Wikidata, so many films don't have one and some may be old.
- Posters are copyrighted and load straight from Wikipedia. Sort out permission before putting this online.
- It learns from one person, so it can't say "people like you also liked".

## Credits

Descriptions: Wikipedia, CC BY-SA 4.0. The starter list was made from github.com/prust/wikipedia-movie-data. Facts: Wikidata, CC0.
Rating information courtesy of IMDb (https://www.imdb.com). Used with permission. IMDb's files are for personal, non-commercial use, so don't share `data/library.json`.
Font: Archivo, SIL Open Font License.
