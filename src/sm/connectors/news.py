"""News ingestion from Google News RSS and Business Standard.

Free, no key. Headlines only: enough for event flags and tone, not for reading
the article. Deterministic scoring lives in features/sentiment.py.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import html
import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from ..db import init_db

_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0"}
_GOOGLE = "https://news.google.com/rss/search"
_BS = "https://www.business-standard.com/rss/markets-106.rss"

# Live tracker queries for the decision-makers and macro legs in
# docs/MACRO_RESEARCH_PROMPT.md. Headlines only; not article text.
MACRO_TOPICS = {
    "fed": ('(Federal Reserve OR FOMC OR "Jerome Powell")', "en-US", "US"),
    "us_policy": (
        '(US Treasury OR "Scott Bessent" OR White House OR USTR)',
        "en-US",
        "US",
    ),
    "rbi": ('(RBI OR "Reserve Bank of India" OR "Sanjay Malhotra")', "en-IN", "IN"),
    "bonds": (
        '("US Treasury" OR "bond yields" OR "G-sec" OR "government securities")',
        "en-IN",
        "IN",
    ),
    "flows": (
        '(FII OR FPI OR DII OR "foreign portfolio investors")',
        "en-IN",
        "IN",
    ),
    "india_policy": (
        '("Nirmala Sitharaman" OR "Finance Ministry" OR PIB India)',
        "en-IN",
        "IN",
    ),
    "sebi": ('(SEBI OR "Tuhin Kanta Pandey")', "en-IN", "IN"),
    "china": ("(China export controls OR rare earths OR MOFCOM)", "en-IN", "IN"),
    "tech_policy": (
        '("India Semiconductor Mission" OR "Ministry of Electronics" OR IN-SPACe)',
        "en-IN",
        "IN",
    ),
    "crypto": (
        '(India crypto regulation OR crypto tax OR "SEC crypto")',
        "en-IN",
        "IN",
    ),
    "commodities": ("(OPEC OR Brent crude OR copper prices)", "en-IN", "IN"),
    "climate": ("(IMD monsoon OR CBAM OR India heatwave)", "en-IN", "IN"),
}


_JUNK = (
    "share price today",
    "stock price live",
    "call contracts",
    "put contracts",
    "contracts on",
    "lic portfolio",
    "live updates",
    "photo album",
    "photo gallery",
    "blog posts",
)

_STOP = {
    "ltd",
    "limited",
    "the",
    "of",
    "and",
    "co",
    "company",
    "industries",
    "india",
    "inc",
    "plc",
}


def _key_tokens(company: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", company.lower())
    return [token for token in tokens if token not in _STOP and len(token) > 2]


def _relevant(title: str, company: str | None) -> bool:
    lowered = title.lower()
    if any(phrase in lowered for phrase in _JUNK):
        return False
    if not company:
        return True
    tokens = _key_tokens(company)
    if not tokens:
        return True
    return any(token in lowered for token in tokens)


def _clean(title: str) -> str:
    title = html.unescape(re.sub(r"<[^>]+>", "", title or "")).strip()
    if " - " in title:
        head, tail = title.rsplit(" - ", 1)
        if len(tail) <= 40:
            title = head
    return title


# Topic-specific false positives. Google News happily returns baseball for "RBI".
MACRO_EXCLUDE = {
    "rbi": ("rbi triple", "rbi double", "rbi single", "runs batted", "baseball", "mlb"),
    "fed": ("canadian checks", "snowbirds"),
    "crypto": ("crypto.com arena",),
}

# A headline must mention at least one of these to count for the topic.
MACRO_REQUIRE = {
    "fed": ("fed", "fomc", "powell", "federal reserve"),
    "us_policy": ("treasury", "bessent", "white house", "ustr", "nec", "hassett", "trump"),
    "rbi": ("rbi", "reserve bank", "malhotra", "monetary policy"),
    "bonds": ("treasury", "yield", "bond", "g-sec", "gsec", "government securities"),
    "flows": ("fii", "fpi", "dii", "foreign portfolio", "flows"),
    "india_policy": ("sitharaman", "finance ministry", "pib", "modi", "budget", "government"),
    "sebi": ("sebi", "tuhin", "pandey"),
    "china": ("china", "rare earth", "mofcom", "export control"),
    "tech_policy": (
        "semiconductor",
        "electronics",
        "space",
        "isro",
        "in-space",
        "ai mission",
        "quantum",
        "6g",
        "drone",
        "robotics",
    ),
    "crypto": ("crypto", "bitcoin", "stablecoin", "sec", "etf"),
    "commodities": ("opec", "crude", "brent", "copper", "gold", "oil", "commodity"),
    "climate": ("monsoon", "cbam", "heatwave", "rain", "climate", "cyclone", "temperature"),
}


def _parse_items(content: bytes, symbol: str | None, default_source: str) -> list[dict]:
    root = ET.fromstring(content)
    items = []
    for node in root.findall(".//item"):
        title = _clean(node.findtext("title") or "")
        link = (node.findtext("link") or "").strip()
        if not title or not link:
            continue
        published = node.findtext("pubDate")
        try:
            when = parsedate_to_datetime(published) if published else dt.datetime.now()
        except (TypeError, ValueError):
            when = dt.datetime.now()
        source = node.findtext("source") or default_source
        news_id = hashlib.sha1(f"{symbol}|{link}|{title}".encode()).hexdigest()[:24]
        items.append(
            {
                "news_id": news_id,
                "symbol": symbol,
                "published_at": when.replace(tzinfo=None),
                "title": title,
                "source": source.strip(),
                "url": link,
            }
        )
    return items


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
def fetch_symbol(symbol: str, company: str | None = None, days: int = 7) -> list[dict]:
    query = f'"{company}"' if company else f"{symbol} stock"
    params = {
        "q": f"{query} when:{days}d",
        "hl": "en-IN",
        "gl": "IN",
        "ceid": "IN:en",
    }
    with httpx.Client(timeout=60, follow_redirects=True, headers=_HEADERS) as client:
        response = client.get(_GOOGLE, params=params)
        response.raise_for_status()
    items = _parse_items(response.content, symbol.upper(), "Google News")
    return [item for item in items if _relevant(item["title"], company)]


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
def fetch_market(days: int = 3) -> list[dict]:
    with httpx.Client(timeout=60, follow_redirects=True, headers=_HEADERS) as client:
        response = client.get(_BS)
        response.raise_for_status()
    items = _parse_items(response.content, None, "Business Standard")
    cutoff = dt.datetime.now() - dt.timedelta(days=days)
    return [item for item in items if item["published_at"] >= cutoff]


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8), reraise=True)
def fetch_query(
    query: str,
    days: int = 3,
    tag: str | None = None,
    hl: str = "en-IN",
    gl: str = "IN",
) -> list[dict]:
    """Generic Google News RSS search. `tag` becomes the stored symbol key."""
    params = {
        "q": f"{query} when:{days}d",
        "hl": hl,
        "gl": gl,
        "ceid": f"{gl}:en",
    }
    with httpx.Client(timeout=60, follow_redirects=True, headers=_HEADERS) as client:
        response = client.get(_GOOGLE, params=params)
        response.raise_for_status()
    items = _parse_items(response.content, tag, "Google News")
    return [item for item in items if _relevant(item["title"], None)]


def fetch_macro(topic: str, days: int = 3) -> list[dict]:
    """Headlines for a tracked macro or policy-maker topic."""
    spec = MACRO_TOPICS.get(topic.lower())
    if spec is None:
        raise ValueError(f"unknown macro topic {topic!r}; known: {', '.join(sorted(MACRO_TOPICS))}")
    query, hl, gl = spec
    items = fetch_query(query, days=days, tag=f"MACRO:{topic.upper()}", hl=hl, gl=gl)
    blocked = MACRO_EXCLUDE.get(topic.lower(), ())
    required = MACRO_REQUIRE.get(topic.lower(), ())
    return [
        item
        for item in items
        if not any(phrase in item["title"].lower() for phrase in blocked)
        and (not required or any(token in item["title"].lower() for token in required))
    ]


def store(items: list[dict]) -> int:
    if not items:
        return 0
    from ..features.sentiment import score_headline

    rows = []
    for item in items:
        score, events = score_headline(item["title"])
        rows.append(
            [
                item["news_id"],
                item["symbol"],
                item["published_at"],
                item["title"],
                item["source"],
                item["url"],
                score,
                ",".join(events),
            ]
        )
    con = init_db()
    try:
        con.executemany(
            """
            INSERT OR REPLACE INTO news_items
                (news_id, symbol, published_at, title, source, url, sentiment, events)
            VALUES (?,?,?,?,?,?,?,?)
            """,
            rows,
        )
    finally:
        con.close()
    return len(rows)
