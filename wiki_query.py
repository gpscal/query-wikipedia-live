#!/usr/bin/env python3
"""
Query Wikipedia Live - A CLI tool that answers questions using Wikipedia content and Llama 3.1:8B
Features local SQLite caching for faster repeated queries.
"""

import requests
import json
import sys
import sqlite3
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

# Configuration
WIKIPEDIA_API_URL = "https://en.wikipedia.org/w/api.php"
OLLAMA_API_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "llama3.1:8b"
USER_AGENT = "query-wikipedia-live/1.0 (gps.caleb.8@gmail.com)"

# How many Wikipedia articles to fetch for context
MAX_SEARCH_RESULTS = 3
# Maximum characters per article to avoid overwhelming the LLM
MAX_CONTENT_LENGTH = 4000

# Cache configuration
CACHE_DIR = Path(__file__).parent / "cache"
CACHE_DB_PATH = CACHE_DIR / "wikipedia_cache.db"
CACHE_EXPIRY_DAYS = 7  # Articles older than this will be refreshed


class WikipediaCache:
    """SQLite-based cache for Wikipedia articles."""

    def __init__(self, db_path: Path = CACHE_DB_PATH):
        self.db_path = db_path
        self._ensure_cache_dir()
        self._init_db()

    def _ensure_cache_dir(self):
        """Create cache directory if it doesn't exist."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def _init_db(self):
        """Initialize the database schema."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS articles (
                    title TEXT PRIMARY KEY,
                    content TEXT NOT NULL,
                    fetched_at TIMESTAMP NOT NULL,
                    access_count INTEGER DEFAULT 1
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_fetched_at ON articles(fetched_at)
            """)
            conn.commit()

    def get(self, title: str) -> Optional[str]:
        """Get an article from cache if it exists and isn't expired."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(
                "SELECT content, fetched_at FROM articles WHERE title = ?",
                (title,)
            )
            row = cursor.fetchone()

            if row is None:
                return None

            # Check if expired
            fetched_at = datetime.fromisoformat(row["fetched_at"])
            if datetime.now() - fetched_at > timedelta(days=CACHE_EXPIRY_DAYS):
                return None  # Expired, will be refreshed

            # Update access count
            conn.execute(
                "UPDATE articles SET access_count = access_count + 1 WHERE title = ?",
                (title,)
            )
            conn.commit()

            return row["content"]

    def set(self, title: str, content: str):
        """Store an article in the cache."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT OR REPLACE INTO articles (title, content, fetched_at, access_count)
                VALUES (?, ?, ?, COALESCE(
                    (SELECT access_count FROM articles WHERE title = ?), 0
                ) + 1)
            """, (title, content, datetime.now().isoformat(), title))
            conn.commit()

    def get_stats(self) -> dict:
        """Get cache statistics."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row

            # Total articles
            total = conn.execute("SELECT COUNT(*) as count FROM articles").fetchone()["count"]

            # Cache size
            db_size = self.db_path.stat().st_size if self.db_path.exists() else 0

            # Expired articles
            expiry_date = (datetime.now() - timedelta(days=CACHE_EXPIRY_DAYS)).isoformat()
            expired = conn.execute(
                "SELECT COUNT(*) as count FROM articles WHERE fetched_at < ?",
                (expiry_date,)
            ).fetchone()["count"]

            # Most accessed
            top_articles = conn.execute(
                "SELECT title, access_count FROM articles ORDER BY access_count DESC LIMIT 5"
            ).fetchall()

            return {
                "total_articles": total,
                "expired_articles": expired,
                "valid_articles": total - expired,
                "cache_size_kb": round(db_size / 1024, 2),
                "top_articles": [(row["title"], row["access_count"]) for row in top_articles]
            }

    def clear_expired(self) -> int:
        """Remove expired articles from cache."""
        expiry_date = (datetime.now() - timedelta(days=CACHE_EXPIRY_DAYS)).isoformat()
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute(
                "DELETE FROM articles WHERE fetched_at < ?",
                (expiry_date,)
            )
            conn.commit()
            return cursor.rowcount

    def clear_all(self) -> int:
        """Clear all cached articles."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("DELETE FROM articles")
            conn.commit()
            return cursor.rowcount


# Global cache instance
cache = WikipediaCache()


def search_wikipedia(query: str) -> list[str]:
    """Search Wikipedia and return a list of relevant page titles."""
    headers = {"User-Agent": USER_AGENT}
    params = {
        "action": "query",
        "format": "json",
        "list": "search",
        "srsearch": query,
        "srlimit": MAX_SEARCH_RESULTS,
    }

    try:
        response = requests.get(WIKIPEDIA_API_URL, headers=headers, params=params, timeout=10)
        response.raise_for_status()
        data = response.json()

        titles = [result["title"] for result in data.get("query", {}).get("search", [])]
        return titles
    except requests.RequestException as e:
        print(f"Error searching Wikipedia: {e}")
        return []


def fetch_wikipedia_page(title: str) -> Optional[str]:
    """Fetch the content of a specific Wikipedia page, using cache when available."""
    
    # Check cache first
    cached_content = cache.get(title)
    if cached_content is not None:
        return cached_content  # Cache hit!

    # Cache miss - fetch from Wikipedia
    headers = {"User-Agent": USER_AGENT}
    params = {
        "action": "query",
        "format": "json",
        "titles": title,
        "prop": "extracts",
        "explaintext": True,  # Returns plain text instead of HTML
        "exintro": False,  # Get full content, not just intro
    }

    try:
        response = requests.get(WIKIPEDIA_API_URL, headers=headers, params=params, timeout=10)
        response.raise_for_status()
        data = response.json()

        page = next(iter(data["query"]["pages"].values()))
        content = page.get("extract", "")

        # Truncate if too long
        if len(content) > MAX_CONTENT_LENGTH:
            content = content[:MAX_CONTENT_LENGTH] + "...[truncated]"

        # Store in cache
        if content:
            cache.set(title, content)

        return content
    except requests.RequestException as e:
        print(f"Error fetching page '{title}': {e}")
        return None


def gather_wikipedia_context(query: str) -> str:
    """Search Wikipedia and gather context from relevant articles."""
    print(f"\n🔍 Searching Wikipedia for: {query}")

    titles = search_wikipedia(query)

    if not titles:
        return ""

    print(f"📚 Found {len(titles)} relevant article(s): {', '.join(titles)}")

    context_parts = []
    for title in titles:
        # Check if we'll use cache
        cached = cache.get(title)
        if cached is not None:
            print(f"   📄 Fetching: {title} [cached ⚡]")
            context_parts.append(f"=== {title} ===\n{cached}")
        else:
            print(f"   📄 Fetching: {title} [from web 🌐]")
            content = fetch_wikipedia_page(title)
            if content:
                context_parts.append(f"=== {title} ===\n{content}")

    return "\n\n".join(context_parts)


def query_ollama(prompt: str, context: str) -> str:
    """Send the query to Ollama with Wikipedia context."""
    system_prompt = """You are a helpful assistant that answers questions based on Wikipedia content. 
Use the provided Wikipedia context to answer the user's question accurately and concisely.
If the context doesn't contain enough information to fully answer the question, say so.
Always base your answers on the provided context rather than your general knowledge."""

    full_prompt = f"""Context from Wikipedia:
{context}

---

User Question: {prompt}

Please provide a helpful answer based on the Wikipedia context above."""

    payload = {
        "model": MODEL_NAME,
        "prompt": full_prompt,
        "system": system_prompt,
        "stream": True,
    }

    try:
        print(f"\n🤖 Asking {MODEL_NAME}...\n")
        print("-" * 60)

        response = requests.post(OLLAMA_API_URL, json=payload, stream=True, timeout=120)
        response.raise_for_status()

        full_response = []
        for line in response.iter_lines():
            if line:
                chunk = json.loads(line)
                token = chunk.get("response", "")
                print(token, end="", flush=True)
                full_response.append(token)

                if chunk.get("done", False):
                    break

        print("\n" + "-" * 60)
        return "".join(full_response)

    except requests.ConnectionError:
        return "Error: Could not connect to Ollama. Make sure Ollama is running (ollama serve)."
    except requests.RequestException as e:
        return f"Error communicating with Ollama: {e}"


def show_cache_stats():
    """Display cache statistics."""
    stats = cache.get_stats()
    print("\n📊 Cache Statistics")
    print("-" * 40)
    print(f"   Total articles cached: {stats['total_articles']}")
    print(f"   Valid (not expired):   {stats['valid_articles']}")
    print(f"   Expired:               {stats['expired_articles']}")
    print(f"   Cache size:            {stats['cache_size_kb']} KB")
    print(f"   Cache expiry:          {CACHE_EXPIRY_DAYS} days")
    
    if stats['top_articles']:
        print("\n   🔝 Most accessed articles:")
        for title, count in stats['top_articles']:
            print(f"      - {title} ({count} accesses)")
    print()


def handle_cache_command(cmd: str) -> bool:
    """Handle cache-related commands. Returns True if command was handled."""
    cmd = cmd.lower().strip()
    
    if cmd == "cache":
        show_cache_stats()
        return True
    elif cmd == "cache clear":
        count = cache.clear_all()
        print(f"\n🗑️  Cleared {count} article(s) from cache.\n")
        return True
    elif cmd == "cache clean":
        count = cache.clear_expired()
        print(f"\n🧹 Removed {count} expired article(s) from cache.\n")
        return True
    
    return False


def interactive_mode():
    """Run the app in interactive mode."""
    print("=" * 60)
    print("  📖 Query Wikipedia Live")
    print("  Powered by Llama 3.1:8B via Ollama")
    print("=" * 60)
    print("\nAsk any question and I'll search Wikipedia to find the answer.")
    print("Type 'quit' or 'exit' to stop.")
    print("\nCache commands:")
    print("  'cache'       - Show cache statistics")
    print("  'cache clear' - Clear all cached articles")
    print("  'cache clean' - Remove only expired articles\n")

    while True:
        try:
            query = input("\n❓ Your question: ").strip()

            if not query:
                continue

            if query.lower() in ("quit", "exit", "q"):
                print("\nGoodbye! 👋")
                break

            # Check for cache commands
            if handle_cache_command(query):
                continue

            # Gather Wikipedia context
            context = gather_wikipedia_context(query)

            if not context:
                print("\n⚠️  No Wikipedia articles found for your query. Try rephrasing.")
                continue

            # Query the LLM
            query_ollama(query, context)

        except KeyboardInterrupt:
            print("\n\nGoodbye! 👋")
            break


def single_query_mode(query: str):
    """Handle a single query from command line arguments."""
    # Check for cache commands
    if handle_cache_command(query):
        return

    context = gather_wikipedia_context(query)

    if not context:
        print("\n⚠️  No Wikipedia articles found for your query.")
        sys.exit(1)

    query_ollama(query, context)


def main():
    """Main entry point."""
    if len(sys.argv) > 1:
        # Single query mode from command line
        query = " ".join(sys.argv[1:])
        single_query_mode(query)
    else:
        # Interactive mode
        interactive_mode()


if __name__ == "__main__":
    main()
