/* ============================================================
   CineVault — Simple Vanilla JS Controller (No Bootstrap)
   ============================================================ */

const state = {
  userId: "guest",
  users: [],
  allMovies: [],
  recommendations: [],
  spotlightMovies: [],
  spotlightIndex: 0,
  spotlightTimer: null,
  searchResult: null, // null or response from /api/search
  filters: {
    language: "All",
    genre: "All",
    sort: "trending",
    search: "",
    view: "all",
    trendingLang: "All",
  },
};

// ---------- Helpers ----------
async function api(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: "Request failed" }));
    throw new Error(err.error || `HTTP ${res.status}`);
  }
  return res.json();
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

let toastTimer = null;
function showToast(msg) {
  const el = document.getElementById("cvToast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 2500);
}

function openModal(id) {
  document.getElementById(id).classList.remove("hidden");
}

function closeModal(id) {
  document.getElementById(id).classList.add("hidden");
}

// ---------- Card Rendering ----------
function renderStars(movie) {
  const current = Math.round(movie.user_rating || 0);
  let html = `<div class="stars">`;
  for (let s = 1; s <= 5; s++) {
    const filled = s <= current ? "filled" : "";
    html += `<button type="button" class="star-btn ${filled}" data-action="rate" data-movie-id="${escapeHtml(movie.movie_id)}" data-rating="${s}" title="Rate ${s} stars">&#9733;</button>`;
  }
  return html + `</div>`;
}

function renderMovieCard(movie, { showMatch = false } = {}) {
  const genresHtml = (movie.genres || [])
    .slice(0, 3)
    .map((g) => `<span class="genre-chip">${escapeHtml(g)}</span>`)
    .join("");

  const topBadge = showMatch && movie.hybrid_score
    ? `<span class="match-pill">${movie.hybrid_score}% Match</span>`
    : movie.is_trending
      ? `<span class="trending-tag">TRENDING</span>`
      : "";

  const reasonHtml = movie.reason
    ? `<div class="reason-box">${escapeHtml(movie.reason)}</div>`
    : "";

  const posterImg = movie.poster_url
    ? `<img class="poster-img" src="${escapeHtml(movie.poster_url)}" alt="${escapeHtml(movie.title)} poster" referrerpolicy="no-referrer" loading="lazy" onerror="this.style.display='none'" />`
    : "";

  const savedClass = movie.in_watchlist ? "saved" : "";
  const savedLabel = movie.in_watchlist ? "Saved" : "+ Watchlist";

  return `
    <article class="movie-card">
      <div class="poster-box" data-action="open-detail" data-movie-id="${escapeHtml(movie.movie_id)}">
        ${posterImg}
        <div class="poster-top">
          <span class="lang-badge">${escapeHtml(movie.language)}</span>
          <div class="badge-group">
            ${topBadge}
            <span class="imdb-badge">&#9733; ${movie.rating}</span>
          </div>
        </div>
        <div class="poster-bottom">
          <h3 class="poster-title">${escapeHtml(movie.title)}</h3>
          <div class="poster-meta">${movie.year} &bull; ${movie.duration_min}m &bull; ${escapeHtml(movie.director)}</div>
        </div>
      </div>

      <div class="card-body">
        <div class="genre-row">${genresHtml}</div>
        ${reasonHtml}
        <p class="synopsis">${escapeHtml(movie.synopsis)}</p>
        <div class="card-actions">
          ${renderStars(movie)}
          <button type="button" class="watchlist-btn ${savedClass}" data-action="watchlist" data-movie-id="${escapeHtml(movie.movie_id)}">
            ${savedLabel}
          </button>
        </div>
      </div>
    </article>
  `;
}

// ---------- Auto-Changing Spotlight ----------
function renderSpotlight() {
  const list = state.spotlightMovies;
  if (!list.length) return;
  const pick = list[state.spotlightIndex % list.length];

  const imgHtml = pick.poster_url
    ? `<img class="spotlight-poster" src="${escapeHtml(pick.poster_url)}" alt="${escapeHtml(pick.title)} poster" referrerpolicy="no-referrer" onerror="this.style.display='none'" />`
    : "";

  const dotsHtml = list
    .map(
      (_, idx) =>
        `<button type="button" class="spot-dot ${idx === state.spotlightIndex ? "active" : ""}" data-spot-index="${idx}" aria-label="Show spotlight ${idx + 1}"></button>`
    )
    .join("");

  document.getElementById("heroSpotlightCard").innerHTML = `
    <div class="spotlight-top">
      <span class="trending-tag">TRENDING SPOTLIGHT #${state.spotlightIndex + 1}</span>
      <span class="lang-badge">${escapeHtml(pick.language)} &bull; ${pick.year}</span>
    </div>
    <div class="spotlight-body">
      ${imgHtml}
      <div>
        <h3>${escapeHtml(pick.title)}</h3>
        <div class="spotlight-meta">
          Directed by <strong>${escapeHtml(pick.director)}</strong> &bull;
          &#9733; ${pick.rating}/10 &bull; ${pick.duration_min} min
        </div>
        <p class="spotlight-synopsis">${escapeHtml(pick.synopsis)}</p>
        <div class="genre-row">
          ${(pick.genres || []).map((g) => `<span class="genre-chip">${escapeHtml(g)}</span>`).join("")}
        </div>
      </div>
    </div>
    <div class="spotlight-footer">
      <div class="badge-group">
        <button type="button" class="btn btn-sm btn-primary" data-action="open-detail" data-movie-id="${escapeHtml(pick.movie_id)}">
          Details &amp; Related
        </button>
        <button type="button" class="watchlist-btn ${pick.in_watchlist ? "saved" : ""}" data-action="watchlist" data-movie-id="${escapeHtml(pick.movie_id)}">
          ${pick.in_watchlist ? "In Watchlist" : "+ Save"}
        </button>
      </div>
      <div class="spotlight-controls">
        <button type="button" class="spot-nav-btn" data-spot-dir="-1" title="Previous poster">&#8249;</button>
        <div class="spot-dots">${dotsHtml}</div>
        <button type="button" class="spot-nav-btn" data-spot-dir="1" title="Next poster">&#8250;</button>
      </div>
    </div>
  `;
}

function startSpotlightRotation() {
  clearInterval(state.spotlightTimer);
  state.spotlightTimer = setInterval(() => {
    if (!state.spotlightMovies.length) return;
    state.spotlightIndex = (state.spotlightIndex + 1) % state.spotlightMovies.length;
    renderSpotlight();
  }, 3500);
}

// ---------- Data Loaders ----------
async function loadMetadata() {
  const meta = await api("/api/meta");
  const langEntries = Object.entries(meta.language_counts || {});

  document.getElementById("heroLangStats").innerHTML =
    `<span class="lang-stat-pill"><strong>${meta.total_movies}</strong> Movies</span>` +
    langEntries.map(([lang, count]) => `<span class="lang-stat-pill"><strong>${count}</strong> ${escapeHtml(lang)}</span>`).join("");

  document.getElementById("catalogLanguagePills").innerHTML =
    `<button type="button" class="chip ${state.filters.language === "All" ? "active" : ""}" data-catalog-lang="All">All (${meta.total_movies})</button>` +
    langEntries.map(([lang, count]) => `<button type="button" class="chip ${state.filters.language === lang ? "active" : ""}" data-catalog-lang="${escapeHtml(lang)}">${escapeHtml(lang)} (${count})</button>`).join("");

  document.getElementById("genreFilterSelect").innerHTML =
    `<option value="All">All Genres</option>` +
    (meta.genres || []).map((g) => `<option value="${escapeHtml(g)}">${escapeHtml(g)}</option>`).join("");
}

async function loadUsers() {
  const data = await api("/api/users");
  state.users = data.users || [];

  const active = state.users.find((u) => u.user_id === state.userId) || state.users[0];
  if (active) {
    state.userId = active.user_id;
    document.getElementById("activeUserName").textContent = active.name;
    document.getElementById("activeUserDot").style.backgroundColor = active.avatar_color || "#e50914";
    document.getElementById("recForUserLabel").textContent = active.name.split("(")[0].trim();
  }

  document.getElementById("userDropdownMenu").innerHTML =
    state.users
      .map(
        (u) => `
      <button type="button" class="dropdown-item ${u.user_id === state.userId ? "active" : ""}" data-switch-user="${escapeHtml(u.user_id)}">
        <span><span class="avatar-dot" style="background:${escapeHtml(u.avatar_color || "#e50914")}"></span> ${escapeHtml(u.name)}</span>
        <span>${u.rated_count}&#9733;</span>
      </button>`
      )
      .join("") +
    `<div class="dropdown-divider"></div>
     <button type="button" class="dropdown-item" id="openCreateProfileBtn">+ Create New Profile</button>`;
}

async function loadRecommendations() {
  const params = new URLSearchParams({
    user_id: state.userId,
    top_n: "8",
    language: state.filters.language,
    genre: state.filters.genre,
  });
  const data = await api(`/api/recommendations?${params.toString()}`);
  state.recommendations = data.recommendations || [];
  document.getElementById("recommendationsGrid").innerHTML = state.recommendations
    .map((m) => renderMovieCard(m, { showMatch: true }))
    .join("");
}

async function loadMovies() {
  const params = new URLSearchParams({
    user_id: state.userId,
    sort: state.filters.sort,
  });
  const data = await api(`/api/movies?${params.toString()}`);
  state.allMovies = data.movies || [];

  // Pick top trending across languages for the changing spotlight poster
  const trending = state.allMovies.filter((m) => m.is_trending);
  state.spotlightMovies = trending.slice(0, 8);
  renderSpotlight();
  renderTrendingRail();
  renderCatalog();
}

function renderTrendingRail() {
  const lang = state.filters.trendingLang;
  const items = state.allMovies
    .filter((m) => m.is_trending && (lang === "All" || m.language === lang))
    .sort((a, b) => (b.trending_score || 0) - (a.trending_score || 0));

  document.getElementById("trendingRail").innerHTML = items
    .map((m) => renderMovieCard(m, { showMatch: false }))
    .join("");
}

function renderCatalog() {
  const { language, genre, view } = state.filters;
  const watchlistCount = state.allMovies.filter((m) => m.in_watchlist).length;
  const ratedCount = state.allMovies.filter((m) => m.user_rating != null).length;

  document.getElementById("watchlistTabCount").textContent = watchlistCount;
  document.getElementById("ratedTabCount").textContent = ratedCount;

  const banner = document.getElementById("searchBanner");
  const bannerText = document.getElementById("searchBannerText");
  const extraWrap = document.getElementById("searchExtraSection");
  const extraTitle = document.getElementById("searchExtraTitle");
  const extraGrid = document.getElementById("searchExtraGrid");
  const grid = document.getElementById("catalogGrid");

  // Search mode with smart fallback recommendations
  if (state.searchResult && state.filters.search.trim()) {
    const res = state.searchResult;
    banner.classList.remove("hidden");

    if (res.found) {
      banner.classList.add("info");
      bannerText.innerHTML = `Showing <strong>${res.matches.length}</strong> movie(s) matching "<strong>${escapeHtml(res.query)}</strong>"`;
      document.getElementById("catalogHeading").innerHTML = `Search Results (<span id="catalogCountLabel">${res.matches.length}</span>)`;
      grid.innerHTML = res.matches.map((m) => renderMovieCard(m)).join("");

      if (res.alternatives && res.alternatives.length) {
        extraWrap.classList.remove("hidden");
        extraTitle.textContent = `Similar Movies to "${res.query}"`;
        extraGrid.innerHTML = res.alternatives.map((m) => renderMovieCard(m)).join("");
      } else {
        extraWrap.classList.add("hidden");
      }
    } else {
      banner.classList.remove("info");
      bannerText.innerHTML = `"<strong>${escapeHtml(res.query)}</strong>" is not in our list — here are <strong>recommended movies</strong> you might enjoy instead!`;
      document.getElementById("catalogHeading").innerHTML = `Recommended Instead (<span id="catalogCountLabel">${res.alternatives.length}</span>)`;
      grid.innerHTML = res.alternatives.map((m) => renderMovieCard(m)).join("");
      extraWrap.classList.add("hidden");
    }
    return;
  }

  // Normal browse mode
  banner.classList.add("hidden");
  extraWrap.classList.add("hidden");

  const filtered = state.allMovies.filter((m) => {
    if (view === "watchlist" && !m.in_watchlist) return false;
    if (view === "rated" && m.user_rating == null) return false;
    if (language !== "All" && m.language !== language) return false;
    if (genre !== "All" && !(m.genres || []).includes(genre)) return false;
    return true;
  });

  document.getElementById("catalogHeading").innerHTML = `Explore All Movies (<span id="catalogCountLabel">${filtered.length}</span>)`;
  grid.innerHTML = filtered.map((m) => renderMovieCard(m)).join("");
}

// ---------- Search Execution & Redirect ----------
async function executeSearch(query, { scrollToResults = true } = {}) {
  state.filters.search = query;
  if (!query.trim()) {
    state.searchResult = null;
    renderCatalog();
    return;
  }
  state.searchResult = await api(
    `/api/search?q=${encodeURIComponent(query)}&user_id=${encodeURIComponent(state.userId)}&top_n=8`
  );
  renderCatalog();
  if (scrollToResults) {
    document.getElementById("catalogSection").scrollIntoView({ behavior: "smooth" });
  }
}

// ---------- Movie Detail Modal ----------
async function openMovieDetail(movieId) {
  const data = await api(`/api/movies/${encodeURIComponent(movieId)}?user_id=${encodeURIComponent(state.userId)}`);
  const m = data.movie;
  const similar = data.similar_movies || [];

  const detailImg = m.poster_url
    ? `<img class="modal-poster" src="${escapeHtml(m.poster_url)}" alt="${escapeHtml(m.title)} poster" referrerpolicy="no-referrer" onerror="this.style.display='none'" />`
    : "";

  document.getElementById("modalMovieTitle").textContent = `${m.title} (${m.year})`;
  document.getElementById("modalMovieBody").innerHTML = `
    <div class="modal-detail-grid">
      <div>${detailImg}</div>
      <div class="detail-info">
        <div class="badge-group">
          <span class="lang-badge">${escapeHtml(m.language)}</span>
          <span class="imdb-badge">&#9733; ${m.rating}/10</span>
          <span class="poster-meta">${m.year} &bull; ${m.duration_min} mins</span>
        </div>
        <div class="genre-row">
          ${(m.genres || []).map((g) => `<span class="genre-chip">${escapeHtml(g)}</span>`).join("")}
        </div>
        <p class="detail-synopsis">${escapeHtml(m.synopsis)}</p>
        <div class="detail-meta-list">
          <div><strong>Director:</strong> ${escapeHtml(m.director)}</div>
          <div><strong>Cast:</strong> ${(m.cast || []).map(escapeHtml).join(", ")}</div>
          <div><strong>Tags:</strong> ${(m.tags || []).map(escapeHtml).join(" • ")}</div>
        </div>
        <div class="detail-actions">
          <div>
            <div class="poster-meta">Your Rating:</div>
            ${renderStars(m)}
          </div>
          <button type="button" class="watchlist-btn ${m.in_watchlist ? "saved" : ""}" data-action="watchlist" data-movie-id="${escapeHtml(m.movie_id)}">
            ${m.in_watchlist ? "Saved in Watchlist" : "+ Add to Watchlist"}
          </button>
        </div>
      </div>
    </div>

    <div class="related-search-wrap">
      <h4 class="related-search-title">Related Movies</h4>
      <div class="similar-grid">
        ${similar
          .map(
            (sim) => `
          <div class="similar-card" data-action="open-detail" data-movie-id="${escapeHtml(sim.movie_id)}">
            ${sim.poster_url ? `<img class="similar-img" src="${escapeHtml(sim.poster_url)}" alt="${escapeHtml(sim.title)} poster" referrerpolicy="no-referrer" loading="lazy" onerror="this.style.display='none'" />` : ""}
            <div class="similar-body">
              <div class="badge-group">
                <span class="lang-badge">${escapeHtml(sim.language)}</span>
                <span class="match-pill">${sim.similarity_score}% Match</span>
              </div>
              <strong>${escapeHtml(sim.title)} (${sim.year})</strong>
              <span class="poster-meta">${escapeHtml(sim.reason)}</span>
            </div>
          </div>`
          )
          .join("")}
      </div>
    </div>
  `;
  openModal("movieDetailModal");
}

// ---------- Actions ----------
async function handleRate(movieId, rating) {
  await api("/api/ratings", {
    method: "POST",
    body: JSON.stringify({ user_id: state.userId, movie_id: movieId, rating }),
  });
  showToast(`Saved ${rating}★ rating — Recommendations updated!`);
  await refreshAll();
}

async function handleWatchlist(movieId) {
  const res = await api("/api/watchlist", {
    method: "POST",
    body: JSON.stringify({ user_id: state.userId, movie_id: movieId }),
  });
  showToast(res.in_watchlist ? "Added to Watchlist" : "Removed from Watchlist");
  await refreshAll();
}

async function refreshAll() {
  await Promise.all([loadUsers(), loadMovies(), loadRecommendations()]);
  if (state.filters.search.trim()) {
    await executeSearch(state.filters.search, { scrollToResults: false });
  }
}

// ---------- Event Listeners ----------
function bindEvents() {
  // Search form submit redirects straight to movie list / recommendations
  document.getElementById("searchForm").addEventListener("submit", (e) => {
    e.preventDefault();
    executeSearch(document.getElementById("globalSearchInput").value, { scrollToResults: true });
  });

  // Live search as user types (without jarring scroll until submit, or clear when emptied)
  let searchDebounce = null;
  document.getElementById("globalSearchInput").addEventListener("input", (e) => {
    const val = e.target.value;
    clearTimeout(searchDebounce);
    searchDebounce = setTimeout(() => {
      executeSearch(val, { scrollToResults: false });
    }, 250);
  });

  document.getElementById("clearSearchBtn").addEventListener("click", () => {
    document.getElementById("globalSearchInput").value = "";
    executeSearch("", { scrollToResults: false });
  });

  // Dropdown toggle & mobile menu toggle
  document.getElementById("userDropdownBtn").addEventListener("click", (e) => {
    e.stopPropagation();
    document.getElementById("userDropdown").classList.toggle("open");
  });

  document.getElementById("mobileMenuBtn").addEventListener("click", (e) => {
    e.stopPropagation();
    document.getElementById("navLinks").classList.toggle("open");
  });

  document.querySelectorAll("#navLinks .nav-link").forEach((link) => {
    link.addEventListener("click", () => {
      document.querySelectorAll("#navLinks .nav-link").forEach((l) => l.classList.remove("active"));
      link.classList.add("active");
      document.getElementById("navLinks").classList.remove("open");
    });
  });

  document.addEventListener("click", async (e) => {
    if (!e.target.closest("#userDropdown")) {
      document.getElementById("userDropdown").classList.remove("open");
    }
    if (!e.target.closest("#navLinks") && !e.target.closest("#mobileMenuBtn")) {
      document.getElementById("navLinks").classList.remove("open");
    }

    const closeBtn = e.target.closest("[data-close-modal]");
    if (closeBtn) {
      closeModal(closeBtn.dataset.closeModal);
      return;
    }

    if (e.target.classList.contains("modal-backdrop")) {
      e.target.classList.add("hidden");
      return;
    }

    // Spotlight poster controls
    const spotDir = e.target.closest("[data-spot-dir]");
    if (spotDir && state.spotlightMovies.length) {
      const len = state.spotlightMovies.length;
      state.spotlightIndex = (state.spotlightIndex + Number(spotDir.dataset.spotDir) + len) % len;
      renderSpotlight();
      startSpotlightRotation();
      return;
    }

    const spotDot = e.target.closest("[data-spot-index]");
    if (spotDot) {
      state.spotlightIndex = Number(spotDot.dataset.spotIndex);
      renderSpotlight();
      startSpotlightRotation();
      return;
    }

    const rateBtn = e.target.closest('[data-action="rate"]');
    if (rateBtn) {
      e.stopPropagation();
      await handleRate(rateBtn.dataset.movieId, Number(rateBtn.dataset.rating));
      if (!document.getElementById("movieDetailModal").classList.contains("hidden")) {
        await openMovieDetail(rateBtn.dataset.movieId);
      }
      return;
    }

    const watchBtn = e.target.closest('[data-action="watchlist"]');
    if (watchBtn) {
      e.stopPropagation();
      await handleWatchlist(watchBtn.dataset.movieId);
      if (!document.getElementById("movieDetailModal").classList.contains("hidden")) {
        await openMovieDetail(watchBtn.dataset.movieId);
      }
      return;
    }

    const detailBtn = e.target.closest('[data-action="open-detail"]');
    if (detailBtn) {
      await openMovieDetail(detailBtn.dataset.movieId);
      return;
    }

    const switchUser = e.target.closest("[data-switch-user]");
    if (switchUser) {
      state.userId = switchUser.dataset.switchUser;
      document.getElementById("userDropdown").classList.remove("open");
      await refreshAll();
      showToast(`Switched profile to ${document.getElementById("activeUserName").textContent}`);
      return;
    }

    if (e.target.closest("#openCreateProfileBtn")) {
      document.getElementById("userDropdown").classList.remove("open");
      openModal("createProfileModal");
      return;
    }

    const catalogLangBtn = e.target.closest("[data-catalog-lang]");
    if (catalogLangBtn) {
      state.filters.language = catalogLangBtn.dataset.catalogLang;
      state.searchResult = null;
      state.filters.search = "";
      document.getElementById("globalSearchInput").value = "";
      document.querySelectorAll("[data-catalog-lang]").forEach((b) =>
        b.classList.toggle("active", b === catalogLangBtn)
      );
      renderCatalog();
      loadRecommendations();
      return;
    }

    const trendLangBtn = e.target.closest("#trendingLangFilter [data-lang]");
    if (trendLangBtn) {
      state.filters.trendingLang = trendLangBtn.dataset.lang;
      document.querySelectorAll("#trendingLangFilter [data-lang]").forEach((b) =>
        b.classList.toggle("active", b === trendLangBtn)
      );
      renderTrendingRail();
      return;
    }

    const viewTabBtn = e.target.closest("#libraryViewTabs [data-view]");
    if (viewTabBtn) {
      state.filters.view = viewTabBtn.dataset.view;
      state.searchResult = null;
      document.querySelectorAll("#libraryViewTabs .tab-btn").forEach((b) =>
        b.classList.toggle("active", b === viewTabBtn)
      );
      renderCatalog();
    }
  });

  document.getElementById("genreFilterSelect").addEventListener("change", (e) => {
    state.filters.genre = e.target.value;
    state.searchResult = null;
    renderCatalog();
    loadRecommendations();
  });

  document.getElementById("sortFilterSelect").addEventListener("change", (e) => {
    state.filters.sort = e.target.value;
    loadMovies();
  });

  document.getElementById("createProfileForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = document.getElementById("newProfileName").value.trim();
    if (!name) return;

    const preferred_languages = [...document.querySelectorAll("#newProfileLangs input:checked")].map((el) => el.value);
    const preferred_genres = [...document.querySelectorAll("#newProfileGenres input:checked")].map((el) => el.value);

    const res = await api("/api/users", {
      method: "POST",
      body: JSON.stringify({ name, preferred_languages, preferred_genres }),
    });
    state.userId = res.user.user_id;
    closeModal("createProfileModal");
    document.getElementById("createProfileForm").reset();
    await refreshAll();
    showToast(`Created & switched to ${res.user.name}`);
  });
}

// ---------- Init ----------
document.addEventListener("DOMContentLoaded", async () => {
  bindEvents();
  await loadMetadata();
  await refreshAll();
  startSpotlightRotation();
});
