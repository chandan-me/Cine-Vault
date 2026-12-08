# CineVault — Hybrid Movie Recommendation System

A full-stack **Hybrid Movie Recommendation System** built with **HTML5, External CSS3, Vanilla JavaScript, Python (Flask + Scikit-Learn), and a Document-Oriented NoSQL Store** — runnable with a single command (`python run.py`).

## Features

- **65 Real Multilingual Movies**: 13 curated trending & acclaimed films each across **Kannada, Hindi, Telugu, Tamil, and English**, complete with original movie poster artwork.
- **Hybrid Recommendation Engine**: Combines Content-Based Filtering (TF-IDF cosine similarity across genres, cast, director, language, tags, and synopsis), User-User Collaborative Filtering (mean-centered cosine similarity over user ratings), and Trending/Quality ranking.
- **Smart Search with Fallback Recommendations**: Searching redirects to the movie list; if a searched movie is not in the catalog, the engine automatically recommends relevant alternative movies instead.
- **Auto-Rotating Trending Spotlight**: Cycles through top trending movies with manual navigation controls.
- **Interactive Watchlist, Ratings & Viewer Profiles**: Rate any movie (1–5 stars), manage your watchlist, switch between sample viewer personas, or create a new profile — all persisted in the NoSQL JSON collections.
- **Pure External CSS UI**: Clean, responsive dark cinematic layout built with pure CSS Grid/Flexbox (no CSS framework dependencies).

## Folder Structure

```text
Hybrid Movie Recommendation System/
├── run.py                  # Single-file runner (starts Backend + Frontend + NoSQL)
├── requirements.txt        # Python dependencies
├── .gitignore
├── .gitattributes
├── LICENSE
├── README.md
├── frontend/
│   ├── index.html          # Main HTML page
│   ├── css/
│   │   └── style.css       # External CSS stylesheet
│   └── js/
│       └── app.js          # Vanilla JS frontend controller
├── backend/
│   ├── __init__.py
│   ├── app.py              # Flask REST API & static file server
│   ├── recommender.py      # Hybrid recommendation & smart search engine
│   └── seed_data.py        # 65 real movies + sample users & ratings
└── nosql/
    ├── __init__.py
    ├── db.py               # Thread-safe JSON Document NoSQL engine
    └── data/               # Persisted NoSQL collections (movies, users, interactions)
```

## Quick Start

1. **Clone the repository**
   ```bash
   git clone <your-repo-url>
   cd "Hybrid Movie Recommendation System"
   ```

2. **Install dependencies** (Python 3.10+ recommended)
   ```bash
   pip install -r requirements.txt
   ```

3. **Run the entire project with one file**
   ```bash
   python run.py
   ```
   This initializes/syncs the NoSQL database, starts the backend API + frontend server at **http://127.0.0.1:5000** (`http://localhost:5000`), and opens your browser automatically.

   Optional flags:
   ```bash
   python run.py --port 8080 --no-browser
   ```

## REST API Endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/meta` | Catalog counts, languages, and genres |
| `GET` | `/api/movies` | List/filter/sort movies with user rating & watchlist state |
| `GET` | `/api/movies/<movie_id>` | Movie details + 6 content-similar related movies |
| `GET` | `/api/recommendations` | Personalized hybrid recommendations for `user_id` |
| `GET` | `/api/search?q=...` | Search movies or return fallback recommendations if not found |
| `GET` / `POST` | `/api/users` | List viewer profiles or create a new profile |
| `POST` / `DELETE` | `/api/ratings` | Save or remove a user movie rating |
| `POST` | `/api/watchlist` | Toggle a movie in the user's watchlist |
| `GET` | `/api/health` | Health check and NoSQL collection stats |

## License

Licensed under the [MIT License](LICENSE).
