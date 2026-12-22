#!/usr/bin/env python3
"""Fetch CMS LCD pages, parse sections, embed with Ollama, load into Postgres."""
import hashlib
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent.parent))
from src.db.connection import get_conn

POLICIES = [
    {
        "policy_id": "LCD-L34220",
        "url": "https://www.cms.gov/medicare-coverage-database/view/lcd.aspx?lcdid=34220",
    },
    {
        "policy_id": "LCD-L33718",
        "url": "https://www.cms.gov/medicare-coverage-database/view/lcd.aspx?LCDId=33718",
    },
]

DATA_DIR = Path("data/policies")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
EMBED_MODEL = os.environ.get("OLLAMA_EMBED_MODEL", "nomic-embed-text")
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; AppealDesk-research/0.1)"}

# Section headings that likely contain coverage criteria
CRITERIA_KEYWORDS = {
    "coverage", "indication", "criteria", "documentation",
    "guidance", "necessity", "limitation", "medically",
}


def _check_ollama() -> None:
    try:
        r = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=5)
        models = [m["name"] for m in r.json().get("models", [])]
        if not any(EMBED_MODEL in m for m in models):
            print(f"Model '{EMBED_MODEL}' not found. Run: ollama pull {EMBED_MODEL}")
            sys.exit(1)
    except httpx.ConnectError:
        print(f"Ollama not reachable at {OLLAMA_URL}. Is it running?")
        sys.exit(1)


def _embed(text: str) -> list[float]:
    # nomic-embed-text context window: 8192 tokens (~1500 chars is safe)
    text = text[:1500]
    r = httpx.post(
        f"{OLLAMA_URL}/api/embed",
        json={"model": EMBED_MODEL, "input": text},
        timeout=60,
    )
    r.raise_for_status()
    # Ollama 0.1.26+ returns {"embeddings": [[...]]}; older returns {"embedding": [...]}
    data = r.json()
    return data.get("embeddings", [data.get("embedding")])[0]


def _fetch_html(url: str) -> str:
    cache = DATA_DIR / (hashlib.md5(url.encode()).hexdigest() + ".html")
    if cache.exists():
        print(f"  Using cached HTML for {url}")
        return cache.read_text(encoding="utf-8")
    r = httpx.get(url, headers=HEADERS, follow_redirects=True, timeout=30)
    r.raise_for_status()
    cache.write_text(r.text, encoding="utf-8")
    return r.text


def _parse_sections(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header"]):
        tag.decompose()

    sections = []
    for heading in soup.find_all(["h2", "h3", "h4"]):
        title = heading.get_text(strip=True)
        if not any(kw in title.lower() for kw in CRITERIA_KEYWORDS):
            continue
        parts = []
        for sib in heading.find_next_siblings():
            if sib.name in ("h2", "h3", "h4"):
                break
            text = sib.get_text(separator=" ", strip=True)
            if text:
                parts.append(text)
        text = " ".join(parts).strip()
        if len(text) >= 100:
            sections.append({"title": title, "text": text})

    # Fallback: use all visible text if no structured sections found
    if not sections:
        full = soup.get_text(separator="\n", strip=True)
        # shortcut: truncates at 8000 chars; upgrade if longer policies are added
        sections = [{"title": "Full Policy Text", "text": full[:8000]}]

    return sections


def _ingest(policy: dict, conn) -> int:
    print(f"  Fetching {policy['url']}")
    html = _fetch_html(policy["url"])
    sections = _parse_sections(html)
    retrieved_at = datetime.now(timezone.utc)

    for s in sections:
        embedding = _embed(s["text"])
        vec_str = "[" + ",".join(map(str, embedding)) + "]"
        conn.execute(
            """
            INSERT INTO policy_sections
                (policy_id, section_title, section_text, source_url, retrieved_at, embedding)
            VALUES (%s, %s, %s, %s, %s, %s::vector)
            ON CONFLICT (policy_id, section_title, source_url) DO NOTHING
            """,
            (policy["policy_id"], s["title"], s["text"], policy["url"],
             retrieved_at, vec_str),
        )
        time.sleep(0.3)  # avoid hammering Ollama

    return len(sections)


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    _check_ollama()

    total = 0
    with get_conn() as conn:
        for policy in POLICIES:
            print(f"Ingesting {policy['policy_id']} ...")
            n = _ingest(policy, conn)
            conn.commit()
            print(f"  {n} sections loaded.")
            total += n

    print(f"Total sections: {total}")


if __name__ == "__main__":
    main()
