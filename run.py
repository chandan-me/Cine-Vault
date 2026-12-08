"""Single-file launcher for CineVault Hybrid Movie Recommendation System.

Running `python run.py` initializes the NoSQL document collections (65+ real
movies across Kannada, Hindi, Telugu, Tamil, and English) and starts a single
unified server hosting both the Python REST backend and the HTML/CSS/JS frontend.
"""

from __future__ import annotations

import argparse
import threading
import time
import webbrowser

from backend.app import create_app


def _open_browser_later(url: str, delay: float = 1.0) -> None:
    def _worker() -> None:
        time.sleep(delay)
        try:
            webbrowser.open(url)
        except Exception:
            pass

    threading.Thread(target=_worker, daemon=True).start()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run CineVault Hybrid Movie Recommendation System")
    parser.add_argument("--host", default="127.0.0.1", help="Host interface (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=5000, help="Port number (default: 5000)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open the web browser")
    parser.add_argument("--debug", action="store_true", help="Enable Flask debug reloader")
    args = parser.parse_args()

    app = create_app()
    url = f"http://{args.host}:{args.port}"

    print("=" * 64)
    print("  CineVault — Hybrid Movie Recommendation System")
    print(f"  Running Frontend + Backend + NoSQL at: {url}")
    print("  Press CTRL+C to stop.")
    print("=" * 64)

    if not args.no_browser:
        _open_browser_later(url)

    app.run(host=args.host, port=args.port, debug=args.debug, use_reloader=args.debug)


if __name__ == "__main__":
    main()
