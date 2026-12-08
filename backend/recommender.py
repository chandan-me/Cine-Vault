"""Hybrid Movie Recommendation Engine combining:
1. Content-Based Filtering (TF-IDF + Cosine Similarity on genres, cast, director, tags, language, synopsis)
2. User-Based & Item-Based Collaborative Filtering (Cosine Similarity over NoSQL user-movie ratings)
3. Trending & Quality Ranking Signal
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from nosql.db import NoSQLDatabase


class HybridRecommender:
    """Computes real-time hybrid movie recommendations from NoSQL collections."""

    def __init__(self, db: NoSQLDatabase) -> None:
        self.db = db

    def _load_state(self) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
        movies = self.db["movies"].find()
        users = self.db["users"].find()
        interactions = self.db["interactions"].find()
        return movies, users, interactions

    @staticmethod
    def _build_content_corpus(movies: List[Dict[str, Any]]) -> List[str]:
        corpus: List[str] = []
        for m in movies:
            genres = " ".join(m.get("genres", []))
            cast = " ".join(m.get("cast", []))
            tags = " ".join(m.get("tags", []))
            director = m.get("director", "")
            language = m.get("language", "")
            synopsis = m.get("synopsis", "")
            # Weight genres, director, cast, and tags higher than raw synopsis words
            doc = (
                f"{language} {language} "
                f"{genres} {genres} {genres} "
                f"{director} {director} "
                f"{cast} {cast} "
                f"{tags} {tags} "
                f"{synopsis}"
            )
            corpus.append(doc)
        return corpus

    def _compute_tfidf(self, movies: List[Dict[str, Any]]) -> Tuple[np.ndarray, Dict[str, int]]:
        corpus = self._build_content_corpus(movies)
        vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
        tfidf_matrix = vectorizer.fit_transform(corpus)
        sim_matrix = cosine_similarity(tfidf_matrix, tfidf_matrix)
        id_to_idx = {m["movie_id"]: idx for idx, m in enumerate(movies)}
        return sim_matrix, id_to_idx

    def get_similar_movies(self, movie_id: str, top_n: int = 6) -> List[Dict[str, Any]]:
        """Return content-similar movies for a given movie_id."""
        movies, _, interactions = self._load_state()
        if not movies:
            return []
        sim_matrix, id_to_idx = self._compute_tfidf(movies)
        if movie_id not in id_to_idx:
            return []

        idx = id_to_idx[movie_id]
        target = movies[idx]
        target_genres = set(target.get("genres", []))

        # Compute item-item collaborative boost from co-ratings
        movie_raters: Dict[str, Dict[str, float]] = {}
        for inter in interactions:
            movie_raters.setdefault(inter["movie_id"], {})[inter["user_id"]] = float(inter["rating"])

        scored: List[Tuple[float, float, Dict[str, Any]]] = []
        for j, cand in enumerate(movies):
            if cand["movie_id"] == movie_id:
                continue
            content_sim = float(sim_matrix[idx, j])
            # Language affinity bonus (small nudge for cross-lingual discovery while valuing same language)
            lang_bonus = 0.08 if cand["language"] == target["language"] else 0.0
            genre_overlap = len(target_genres & set(cand.get("genres", []))) / max(len(target_genres), 1)
            score = 0.72 * content_sim + 0.20 * genre_overlap + lang_bonus
            scored.append((score, content_sim, cand))

        scored.sort(key=lambda x: x[0], reverse=True)
        results: List[Dict[str, Any]] = []
        for score, content_sim, cand in scored[:top_n]:
            shared_genres = sorted(target_genres & set(cand.get("genres", [])))
            reason = (
                f"Shares {', '.join(shared_genres)}" if shared_genres else f"Similar themes to {target['title']}"
            )
            if cand["director"] == target["director"]:
                reason = f"Same director ({target['director']}) & style"
            results.append(
                {
                    **cand,
                    "similarity_score": round(min(score, 0.99) * 100, 1),
                    "content_match": round(content_sim * 100, 1),
                    "reason": reason,
                }
            )
        return results

    def recommend_for_user(
        self,
        user_id: str,
        top_n: int = 12,
        language_filter: Optional[str] = None,
        genre_filter: Optional[str] = None,
        weights: Optional[Dict[str, float]] = None,
        include_rated: bool = False,
    ) -> Dict[str, Any]:
        """Generate personalized hybrid recommendations with transparent score breakdown."""
        movies, users, interactions = self._load_state()
        if not movies:
            return {"recommendations": [], "weights": {"content": 0.45, "collaborative": 0.35, "trending": 0.20}}

        # Normalize hybrid weights
        w = weights or {}
        w_content = max(float(w.get("content", 0.45)), 0.0)
        w_collab = max(float(w.get("collaborative", 0.35)), 0.0)
        w_trend = max(float(w.get("trending", 0.20)), 0.0)
        total_w = w_content + w_collab + w_trend
        if total_w <= 0:
            w_content, w_collab, w_trend = 0.45, 0.35, 0.20
            total_w = 1.0
        w_content, w_collab, w_trend = w_content / total_w, w_collab / total_w, w_trend / total_w

        sim_matrix, id_to_idx = self._compute_tfidf(movies)
        user_doc = next((u for u in users if u["user_id"] == user_id), None)

        # Build user x movie rating matrix
        user_ids = sorted({u["user_id"] for u in users} | {i["user_id"] for i in interactions} | {user_id})
        u_to_idx = {uid: i for i, uid in enumerate(user_ids)}
        rating_matrix = np.zeros((len(user_ids), len(movies)), dtype=np.float64)

        for inter in interactions:
            uid = inter["user_id"]
            mid = inter["movie_id"]
            if uid in u_to_idx and mid in id_to_idx:
                rating_matrix[u_to_idx[uid], id_to_idx[mid]] = float(inter["rating"])

        target_u_idx = u_to_idx[user_id]
        target_ratings = rating_matrix[target_u_idx]
        rated_indices = np.where(target_ratings > 0)[0]

        # 1) Content-Based Score per movie
        content_scores = np.zeros(len(movies), dtype=np.float64)
        seed_titles: Dict[int, str] = {}
        if len(rated_indices) > 0:
            # Weight ratings relative to neutral 3.0
            pref_weights = np.clip((target_ratings[rated_indices] - 2.5) / 2.5, -0.5, 1.0)
            for j in range(len(movies)):
                sims = sim_matrix[j, rated_indices]
                denom = np.sum(np.abs(pref_weights)) or 1.0
                raw = float(np.dot(sims, pref_weights) / denom)
                content_scores[j] = np.clip(raw, 0.0, 1.0)
                best_seed_pos = int(np.argmax(sims * np.maximum(pref_weights, 0.1)))
                seed_titles[j] = movies[rated_indices[best_seed_pos]]["title"]

        # Blend explicit user preferences (from NoSQL user profile) for cold-start or refinement
        pref_langs = set(user_doc.get("preferred_languages", [])) if user_doc else set()
        pref_genres = set(user_doc.get("preferred_genres", [])) if user_doc else set()
        for j, m in enumerate(movies):
            profile_boost = 0.0
            if pref_genres:
                overlap = len(pref_genres & set(m.get("genres", []))) / len(pref_genres)
                profile_boost += 0.35 * overlap
            if pref_langs and m.get("language") in pref_langs:
                profile_boost += 0.15
            if len(rated_indices) == 0:
                content_scores[j] = min(1.0, profile_boost * 1.4)
            else:
                content_scores[j] = min(1.0, 0.80 * content_scores[j] + 0.20 * profile_boost)

        # Normalize content scores to [0, 1] relative spread for clearer UX differentiation
        if content_scores.max() > content_scores.min():
            content_norm = (content_scores - content_scores.min()) / (content_scores.max() - content_scores.min())
        else:
            content_norm = content_scores

        # 2) Collaborative Filtering Score (Mean-centered User-User Cosine Similarity)
        collab_scores = np.zeros(len(movies), dtype=np.float64)
        has_collab_signal = False
        if len(rated_indices) > 0 and rating_matrix.shape[0] > 1:
            # Mean-center non-zero ratings per user
            centered = np.zeros_like(rating_matrix)
            for r in range(rating_matrix.shape[0]):
                nz = rating_matrix[r] > 0
                if np.any(nz):
                    centered[r, nz] = rating_matrix[r, nz] - np.mean(rating_matrix[r, nz])
            user_sims = cosine_similarity(centered[target_u_idx : target_u_idx + 1], centered)[0]
            user_sims[target_u_idx] = 0.0
            # Fallback to raw cosine similarity if mean-centered is all zero (e.g. uniform 5-star ratings)
            if np.allclose(user_sims, 0):
                user_sims = cosine_similarity(rating_matrix[target_u_idx : target_u_idx + 1], rating_matrix)[0]
                user_sims[target_u_idx] = 0.0

            top_peer_name = ""
            if np.max(user_sims) > 0:
                has_collab_signal = True
                best_peer_idx = int(np.argmax(user_sims))
                best_peer_uid = user_ids[best_peer_idx]
                peer_doc = next((u for u in users if u["user_id"] == best_peer_uid), None)
                top_peer_name = peer_doc["name"].split("(")[0].strip() if peer_doc else best_peer_uid

                for j in range(len(movies)):
                    raters = rating_matrix[:, j] > 0
                    sim_raters = np.maximum(user_sims[raters], 0.0)
                    denom = float(np.sum(sim_raters))
                    if denom > 0:
                        pred = float(np.dot(sim_raters, rating_matrix[raters, j]) / denom)
                        collab_scores[j] = np.clip(pred / 5.0, 0.0, 1.0)
        else:
            top_peer_name = ""

        # 3) Trending & Quality Score
        trend_scores = np.array(
            [
                0.60 * (m.get("trending_score", 70) / 100.0) + 0.40 * (m.get("rating", 7.0) / 10.0)
                for m in movies
            ],
            dtype=np.float64,
        )

        # Combine into Hybrid Score
        candidates: List[Dict[str, Any]] = []
        watchlist = set(user_doc.get("watchlist", [])) if user_doc else set()

        for j, m in enumerate(movies):
            is_rated = target_ratings[j] > 0
            if is_rated and not include_rated:
                continue
            if language_filter and language_filter != "All" and m["language"] != language_filter:
                continue
            if genre_filter and genre_filter != "All" and genre_filter not in m.get("genres", []):
                continue

            c_val = float(content_norm[j])
            cf_val = float(collab_scores[j]) if has_collab_signal else float(trend_scores[j] * 0.75)
            t_val = float(trend_scores[j])

            hybrid = (w_content * c_val) + (w_collab * cf_val) + (w_trend * t_val)

            # Build crisp explanation
            reasons: List[str] = []
            if j in seed_titles and c_val >= 0.45:
                reasons.append(f"Similar vibe to {seed_titles[j]}")
            if has_collab_signal and cf_val >= 0.75 and top_peer_name:
                reasons.append(f"Loved by similar viewer {top_peer_name}")
            if m.get("is_trending") and t_val >= 0.85:
                reasons.append(f"Trending in {m['language']}")
            if not reasons:
                reasons.append(f"Top-rated {', '.join(m['genres'][:2])} pick")

            candidates.append(
                {
                    **m,
                    "hybrid_score": round(hybrid * 100, 1),
                    "content_score": round(c_val * 100, 1),
                    "collab_score": round(cf_val * 100, 1),
                    "trending_component": round(t_val * 100, 1),
                    "user_rating": float(target_ratings[j]) if is_rated else None,
                    "in_watchlist": m["movie_id"] in watchlist,
                    "reason": " • ".join(reasons[:2]),
                }
            )

        candidates.sort(key=lambda item: item["hybrid_score"], reverse=True)
        return {
            "user_id": user_id,
            "user_name": user_doc["name"] if user_doc else user_id,
            "rated_count": int(len(rated_indices)),
            "weights": {
                "content": round(w_content, 2),
                "collaborative": round(w_collab, 2),
                "trending": round(w_trend, 2),
            },
            "recommendations": candidates[:top_n],
        }

    def search_or_recommend(self, query: str, user_id: str = "guest", top_n: int = 8) -> Dict[str, Any]:
        """Search movies by title/cast/director/genre/tags; if not found, recommend similar or top picks."""
        from difflib import SequenceMatcher

        q = (query or "").strip().lower()
        movies, users, interactions = self._load_state()
        user_doc = next((u for u in users if u["user_id"] == user_id), None)
        watchlist = set(user_doc.get("watchlist", [])) if user_doc else set()
        user_ratings = {
            i["movie_id"]: i["rating"] for i in interactions if i["user_id"] == user_id
        }

        def enrich(m: Dict[str, Any], reason: str = "") -> Dict[str, Any]:
            return {
                **m,
                "user_rating": user_ratings.get(m["movie_id"]),
                "in_watchlist": m["movie_id"] in watchlist,
                "reason": reason,
            }

        if not q:
            return {"found": True, "query": query, "matches": [enrich(m) for m in movies], "alternatives": []}

        matches = [
            m
            for m in movies
            if q in m["title"].lower()
            or q in m["director"].lower()
            or q in m["language"].lower()
            or any(q in c.lower() for c in m.get("cast", []))
            or any(q in g.lower() for g in m.get("genres", []))
            or any(q in t.lower() for t in m.get("tags", []))
        ]

        if matches:
            matches.sort(key=lambda m: (m.get("trending_score", 0), m.get("rating", 0)), reverse=True)
            similar = self.get_similar_movies(matches[0]["movie_id"], top_n=4)
            match_ids = {m["movie_id"] for m in matches}
            similar = [enrich(s, s.get("reason", "")) for s in similar if s["movie_id"] not in match_ids]
            return {
                "found": True,
                "query": query,
                "matches": [enrich(m) for m in matches],
                "alternatives": similar,
            }

        # Not found: score every movie using TF-IDF query similarity + fuzzy title match + user hybrid taste
        corpus = self._build_content_corpus(movies)
        vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 4))
        mat = vectorizer.fit_transform(corpus + [q])
        q_sims = cosine_similarity(mat[-1:], mat[:-1])[0]

        # Also get user's hybrid ranking as a quality/personalization tiebreaker
        hybrid_data = self.recommend_for_user(user_id=user_id, top_n=len(movies), include_rated=True)
        hybrid_map = {r["movie_id"]: r["hybrid_score"] / 100.0 for r in hybrid_data["recommendations"]}

        scored: List[Tuple[float, Dict[str, Any], str]] = []
        for idx, m in enumerate(movies):
            title_sim = SequenceMatcher(None, q, m["title"].lower()).ratio()
            text_sim = float(q_sims[idx])
            h_score = hybrid_map.get(m["movie_id"], 0.5)
            combined = 0.45 * title_sim + 0.35 * text_sim + 0.20 * h_score
            reason = (
                f"Closest match to \"{query}\""
                if max(title_sim, text_sim) >= 0.32
                else f"Recommended {', '.join(m['genres'][:2])} pick"
            )
            scored.append((combined, m, reason))

        scored.sort(key=lambda x: x[0], reverse=True)
        alternatives = [enrich(m, reason) for _, m, reason in scored[:top_n]]
        return {
            "found": False,
            "query": query,
            "matches": [],
            "alternatives": alternatives,
        }
