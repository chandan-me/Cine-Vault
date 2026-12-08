"""Flask Backend API & Static Frontend Server for CineVault Hybrid Movie Recommendation System."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

from backend.recommender import HybridRecommender
from backend.seed_data import seed_database
from nosql.db import NoSQLDatabase, get_database


PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"


def create_app(data_dir: Optional[Path] = None) -> Flask:
    """Create and configure the Flask application serving both backend API and frontend UI."""
    app = Flask(
        __name__,
        static_folder=str(FRONTEND_DIR),
        static_url_path="",
    )
    CORS(app)

    db: NoSQLDatabase = get_database(data_dir=data_dir)
    seed_database(db)
    recommender = HybridRecommender(db)

    # ---------- Frontend Routes ----------
    @app.route("/")
    def index():
        return send_from_directory(FRONTEND_DIR, "index.html")

    @app.route("/css/<path:filename>")
    def serve_css(filename: str):
        return send_from_directory(FRONTEND_DIR / "css", filename)

    @app.route("/js/<path:filename>")
    def serve_js(filename: str):
        return send_from_directory(FRONTEND_DIR / "js", filename)

    # ---------- API Routes ----------
    @app.get("/api/health")
    def health():
        return jsonify({"status": "ok", "nosql": db.stats()})

    @app.get("/api/meta")
    def metadata():
        movies = db["movies"].find()
        languages = sorted({m["language"] for m in movies})
        genres = sorted({g for m in movies for g in m.get("genres", [])})
        lang_counts: Dict[str, int] = {}
        for m in movies:
            lang_counts[m["language"]] = lang_counts.get(m["language"], 0) + 1
        return jsonify(
            {
                "total_movies": len(movies),
                "languages": languages,
                "language_counts": lang_counts,
                "genres": genres,
                "trending_count": sum(1 for m in movies if m.get("is_trending")),
            }
        )

    @app.get("/api/movies")
    def list_movies():
        language = request.args.get("language", "All")
        genre = request.args.get("genre", "All")
        search = (request.args.get("search") or "").strip().lower()
        trending_only = request.args.get("trending", "false").lower() == "true"
        sort_by = request.args.get("sort", "trending")
        user_id = request.args.get("user_id", "guest")

        query: Dict[str, Any] = {}
        if language and language != "All":
            query["language"] = language
        if genre and genre != "All":
            query["genres"] = genre
        if trending_only:
            query["is_trending"] = True

        movies = db["movies"].find(query)

        if search:
            movies = [
                m
                for m in movies
                if search in m["title"].lower()
                or search in m["director"].lower()
                or search in m["language"].lower()
                or any(search in c.lower() for c in m.get("cast", []))
                or any(search in g.lower() for g in m.get("genres", []))
                or any(search in t.lower() for t in m.get("tags", []))
            ]

        sort_map = {
            "trending": lambda m: (m.get("trending_score", 0), m.get("rating", 0)),
            "rating": lambda m: (m.get("rating", 0), m.get("trending_score", 0)),
            "year": lambda m: (m.get("year", 0), m.get("trending_score", 0)),
            "title": lambda m: m.get("title", "").lower(),
        }
        reverse = sort_by != "title"
        movies.sort(key=sort_map.get(sort_by, sort_map["trending"]), reverse=reverse)

        # Attach user ratings & watchlist status
        user_doc = db["users"].find_one({"user_id": user_id}) or {}
        watchlist = set(user_doc.get("watchlist", []))
        user_ratings = {
            i["movie_id"]: i["rating"]
            for i in db["interactions"].find({"user_id": user_id})
        }

        enriched = [
            {
                **m,
                "user_rating": user_ratings.get(m["movie_id"]),
                "in_watchlist": m["movie_id"] in watchlist,
            }
            for m in movies
        ]
        return jsonify({"count": len(enriched), "movies": enriched})

    @app.get("/api/movies/<movie_id>")
    def movie_detail(movie_id: str):
        movie = db["movies"].find_one({"movie_id": movie_id})
        if not movie:
            return jsonify({"error": "Movie not found"}), 404

        user_id = request.args.get("user_id", "guest")
        user_doc = db["users"].find_one({"user_id": user_id}) or {}
        rating_doc = db["interactions"].find_one({"user_id": user_id, "movie_id": movie_id})
        similar = recommender.get_similar_movies(movie_id, top_n=6)

        return jsonify(
            {
                "movie": {
                    **movie,
                    "user_rating": rating_doc["rating"] if rating_doc else None,
                    "in_watchlist": movie_id in set(user_doc.get("watchlist", [])),
                },
                "similar_movies": similar,
            }
        )

    @app.get("/api/users")
    def list_users():
        users = db["users"].find()
        interactions = db["interactions"].find()
        counts: Dict[str, int] = {}
        for inter in interactions:
            counts[inter["user_id"]] = counts.get(inter["user_id"], 0) + 1

        result = [
            {
                **u,
                "rated_count": counts.get(u["user_id"], 0),
                "watchlist_count": len(u.get("watchlist", [])),
            }
            for u in users
        ]
        return jsonify({"users": result})

    @app.post("/api/users")
    def create_user():
        payload = request.get_json(silent=True) or {}
        name = (payload.get("name") or "").strip()
        if not name:
            return jsonify({"error": "User name is required"}), 400

        slug = "".join(ch if ch.isalnum() else "_" for ch in name.lower()).strip("_")[:18] or "viewer"
        user_id = f"user_{slug}"
        if db["users"].find_one({"user_id": user_id}):
            user_id = f"{user_id}_{db['users'].count_documents() + 1}"

        new_user = {
            "user_id": user_id,
            "name": name,
            "avatar_color": payload.get("avatar_color", "#e50914"),
            "bio": payload.get("bio", "Custom viewer profile"),
            "preferred_languages": payload.get("preferred_languages", ["Kannada", "Hindi", "Telugu", "Tamil", "English"]),
            "preferred_genres": payload.get("preferred_genres", ["Action", "Thriller", "Drama"]),
            "watchlist": [],
        }
        db["users"].insert_one(new_user)
        return jsonify({"user": new_user}), 201

    @app.get("/api/recommendations")
    def get_recommendations():
        user_id = request.args.get("user_id", "guest")
        top_n = int(request.args.get("top_n", 12))
        language = request.args.get("language", "All")
        genre = request.args.get("genre", "All")
        include_rated = request.args.get("include_rated", "false").lower() == "true"

        weights = {
            "content": float(request.args.get("w_content", 0.45)),
            "collaborative": float(request.args.get("w_collab", 0.35)),
            "trending": float(request.args.get("w_trend", 0.20)),
        }
        result = recommender.recommend_for_user(
            user_id=user_id,
            top_n=max(1, min(top_n, 65)),
            language_filter=language,
            genre_filter=genre,
            weights=weights,
            include_rated=include_rated,
        )
        return jsonify(result)

    @app.get("/api/search")
    def search_movies():
        q = request.args.get("q", "")
        user_id = request.args.get("user_id", "guest")
        top_n = int(request.args.get("top_n", 8))
        return jsonify(recommender.search_or_recommend(query=q, user_id=user_id, top_n=top_n))

    @app.post("/api/ratings")
    def upsert_rating():
        payload = request.get_json(silent=True) or {}
        user_id = payload.get("user_id", "guest")
        movie_id = payload.get("movie_id")
        rating = payload.get("rating")

        if not movie_id or rating is None:
            return jsonify({"error": "movie_id and rating are required"}), 400
        if not db["movies"].find_one({"movie_id": movie_id}):
            return jsonify({"error": "Movie not found"}), 404

        rating_val = max(0.5, min(5.0, float(rating)))
        now = datetime.now(timezone.utc).isoformat()
        db["interactions"].update_one(
            {"user_id": user_id, "movie_id": movie_id},
            {"$set": {"rating": rating_val, "updated_at": now}},
            upsert=True,
        )
        return jsonify({"status": "saved", "user_id": user_id, "movie_id": movie_id, "rating": rating_val})

    @app.delete("/api/ratings")
    def delete_rating():
        payload = request.get_json(silent=True) or {}
        user_id = payload.get("user_id", "guest")
        movie_id = payload.get("movie_id")
        if not movie_id:
            return jsonify({"error": "movie_id is required"}), 400
        removed = db["interactions"].delete_one({"user_id": user_id, "movie_id": movie_id})
        return jsonify({"status": "removed" if removed else "not_found"})

    @app.post("/api/watchlist")
    def toggle_watchlist():
        payload = request.get_json(silent=True) or {}
        user_id = payload.get("user_id", "guest")
        movie_id = payload.get("movie_id")
        if not movie_id:
            return jsonify({"error": "movie_id is required"}), 400

        user = db["users"].find_one({"user_id": user_id})
        if not user:
            return jsonify({"error": "User not found"}), 404

        watchlist: List[str] = user.get("watchlist", [])
        if movie_id in watchlist:
            db["users"].update_one({"user_id": user_id}, {"$pull": {"watchlist": movie_id}})
            in_watchlist = False
        else:
            db["users"].update_one({"user_id": user_id}, {"$addToSet": {"watchlist": movie_id}})
            in_watchlist = True

        return jsonify({"user_id": user_id, "movie_id": movie_id, "in_watchlist": in_watchlist})

    @app.get("/api/nosql/stats")
    def nosql_stats():
        stats = db.stats()
        sample_movie = db["movies"].find_one()
        sample_user = db["users"].find_one()
        sample_interaction = db["interactions"].find_one()
        return jsonify(
            {
                "stats": stats,
                "sample_documents": {
                    "movies": sample_movie,
                    "users": sample_user,
                    "interactions": sample_interaction,
                },
            }
        )

    return app
