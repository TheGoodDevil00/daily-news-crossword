"""Daily news fetcher, strict UTC date validator, topic normalizer, and daily edition selector."""
from __future__ import annotations

import concurrent.futures
import email.utils
import html
import json
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .models import NewsArticle, TOPICS

RSS_FEEDS: Dict[str, List[Tuple[str, str]]] = {
    "sports": [
        ("BBC Sport", "https://feeds.bbci.co.uk/sport/rss.xml"),
        ("BBC Cricket", "https://feeds.bbci.co.uk/sport/cricket/rss.xml"),
        ("BBC Football", "https://feeds.bbci.co.uk/sport/football/rss.xml"),
        ("Guardian Sport", "https://www.theguardian.com/sport/rss"),
        ("Guardian Football", "https://www.theguardian.com/football/rss"),
        ("Guardian Cricket", "https://www.theguardian.com/sport/cricket/rss"),
        ("ESPN", "https://www.espn.com/espn/rss/news"),
    ],
    "entertainment": [
        ("BBC Entertainment", "https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml"),
        ("Guardian Film", "https://www.theguardian.com/film/rss"),
        ("Guardian Music", "https://www.theguardian.com/music/rss"),
        ("Guardian Culture", "https://www.theguardian.com/culture/rss"),
        ("Guardian TV", "https://www.theguardian.com/tv-and-radio/rss"),
        ("Guardian Stage", "https://www.theguardian.com/stage/rss"),
        ("NYT Movies", "https://rss.nytimes.com/services/xml/rss/nyt/Movies.xml"),
        ("NYT Music", "https://rss.nytimes.com/services/xml/rss/nyt/Music.xml"),
        ("NYT Arts", "https://rss.nytimes.com/services/xml/rss/nyt/Arts.xml"),
    ],
    "current_affairs": [
        ("BBC Politics", "https://feeds.bbci.co.uk/news/politics/rss.xml"),
        ("BBC Business", "https://feeds.bbci.co.uk/news/business/rss.xml"),
        ("BBC Technology", "https://feeds.bbci.co.uk/news/technology/rss.xml"),
        ("Guardian Politics", "https://www.theguardian.com/politics/rss"),
        ("Guardian Business", "https://www.theguardian.com/business/rss"),
        ("Guardian Tech", "https://www.theguardian.com/technology/rss"),
        ("Guardian World", "https://www.theguardian.com/world/rss"),
        ("NYT Politics", "https://rss.nytimes.com/services/xml/rss/nyt/Politics.xml"),
        ("NYT Business", "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml"),
        ("NYT Tech", "https://rss.nytimes.com/services/xml/rss/nyt/Technology.xml"),
    ],
    "other": [
        ("BBC News", "https://feeds.bbci.co.uk/news/rss.xml"),
        ("Guardian Science", "https://www.theguardian.com/science/rss"),
        ("Guardian Environment", "https://www.theguardian.com/environment/rss"),
        ("Guardian UK", "https://www.theguardian.com/uk-news/rss"),
    ],
}

GNEWS_QUERIES: Dict[str, str] = {
    "sports": "cricket OR football OR tennis OR premier league OR nba OR f1",
    "entertainment": "film OR movie OR music OR album OR actor OR singer OR celebrity",
    "current_affairs": "politics OR economy OR business OR technology OR parliament OR markets",
    "other": "science OR climate OR weather OR health OR space",
}

MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

# URL path overrides to prevent cross-listed RSS items from landing in the wrong beat
URL_TOPIC_RULES: List[Tuple[str, str]] = [
    (r"/(?:sport|football|cricket|tennis|rugby|golf|nba|nfl|mlb|motorsport|f1)/", "sports"),
    (r"/(?:film|movies|music|tv-and-radio|stage|culture|entertainment|arts|celebrity|theater)/", "entertainment"),
    (r"/(?:politics|business|technology|tech|economy|finance|markets)/", "current_affairs"),
    (r"/(?:science|environment|climate|health|weather|books)/", "other"),
]

SPORTS_TITLE_RE = re.compile(
    r"\b(?:cricket|football|soccer|premier league|world cup|test match|motorsport|"
    r"formula\s*1|tennis|nba|nfl|mlb|nhl|boxing|rugby|olympics|transfer window|wimbledon|ashes)\b",
    re.IGNORECASE,
)
ENT_TITLE_RE = re.compile(
    r"\b(?:film|movie|cinema|album|singer|actor|actress|concert|netflix|oscar|grammy|"
    r"hollywood|broadway|tv show|podcast|soundtrack|rapper|pop star|director|orchestra|"
    r"mercury prize|broadcasting|tv channel|television)\b",
    re.IGNORECASE,
)
CURRENT_AFFAIRS_TITLE_RE = re.compile(
    r"\b(?:parliament|election|sanctions?|tariffs?|airstrikes?|missile|bombing|ceasefire|"
    r"central bank|inflation|antitrust|semiconductor|openai|anthropic|nvidia)\b",
    re.IGNORECASE,
)


def _is_promo_url(url: str) -> bool:
    """Return True for display-ad or cross-promoted streaming links injected into RSS feeds."""
    low = url.lower()
    return "at_medium=display_ad" in low or "/iplayer/episode/" in low


def _clean_text(raw: str) -> str:
    txt = html.unescape(raw or "")
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def _clean_title(raw: str) -> str:
    txt = _clean_text(raw)
    txt = re.sub(r"\s+-\s+[A-Z][A-Za-z0-9 .&']{2,40}$", "", txt).strip()
    return txt


def _url_date_mismatch(url: str, target_date: str) -> bool:
    """Return True if URL explicitly embeds a date that differs from target_date."""
    m = re.search(r"/(\d{4})/([a-z]{3})/(\d{1,2})/", url.lower())
    if m:
        yr, mon_s, day = int(m.group(1)), m.group(2), int(m.group(3))
        if mon_s in MONTH_MAP:
            embedded = f"{yr:04d}-{MONTH_MAP[mon_s]:02d}-{day:02d}"
            return embedded != target_date
    m2 = re.search(r"/(\d{4})/(\d{2})/(\d{2})/", url)
    if m2:
        embedded = f"{m2.group(1)}-{m2.group(2)}-{m2.group(3)}"
        return embedded != target_date
    return False


def normalize_article_topic(article: NewsArticle) -> str:
    """Ensure article topic aligns accurately with URL section and headline semantics."""
    url_low = article.url.lower()
    title_low = article.title.lower()

    # Keep video games in entertainment rather than technology/current_affairs
    if "/games/" in url_low:
        return "entertainment"

    # Cross-promoted music/film/TV/broadcast pieces injected into sports feeds
    if article.topic == "sports" and ENT_TITLE_RE.search(title_low) and not SPORTS_TITLE_RE.search(title_low):
        return "entertainment"

    # Keep consumer product reviews and lifestyle pieces in 'other', not current_affairs
    if any(seg in url_low for seg in ("/thefilter/", "/lifeandstyle/", "/food/", "/travel/")):
        return "other"

    # Correct obvious cross-beat mismatches by headline semantics
    if article.topic == "current_affairs" and SPORTS_TITLE_RE.search(title_low):
        return "sports"
    if article.topic == "current_affairs" and "/world/" in url_low and ENT_TITLE_RE.search(title_low):
        return "entertainment"
    if article.topic == "entertainment" and CURRENT_AFFAIRS_TITLE_RE.search(title_low) and not ENT_TITLE_RE.search(title_low):
        return "current_affairs"

    # Books reviews belong in 'other' unless clearly music/film/celebrity
    if "/books/" in url_low and not ENT_TITLE_RE.search(title_low):
        return "other"

    for pattern, mapped in URL_TOPIC_RULES:
        if re.search(pattern, url_low):
            # Trust explicit URL section paths when they clearly define the beat
            if article.topic == "other" or mapped in ("sports", "entertainment", "current_affairs"):
                return mapped
    return article.topic if article.topic in TOPICS else "other"


def _parse_rss_feed(
    topic: str,
    source_name: str,
    url: str,
    target_date: str,
    timeout: int = 10,
) -> List[NewsArticle]:
    articles: List[NewsArticle] = []
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; NewsCrosswordEngine/2.0)"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_xml = resp.read()
        root = ET.fromstring(raw_xml)
    except Exception:
        return articles

    for item in root.findall(".//item"):
        pub_raw = item.findtext("pubDate", "").strip()
        if not pub_raw:
            continue
        try:
            dt_utc = email.utils.parsedate_to_datetime(pub_raw).astimezone(timezone.utc)
            pub_date = dt_utc.date().isoformat()
        except Exception:
            continue
        if pub_date != target_date:
            continue

        link = (item.findtext("link") or "").strip()
        if not link.startswith("http") or _is_promo_url(link) or _url_date_mismatch(link, target_date):
            continue

        title = _clean_title(item.findtext("title", ""))
        desc = _clean_text(item.findtext("description", ""))
        if not title:
            continue
        desc = re.sub(r"Continue reading\.{0,3}$", "", desc).strip()
        art = NewsArticle(
            title=title,
            description=desc,
            url=link,
            published_date=target_date,
            topic=topic,
            source_name=source_name,
        )
        art.topic = normalize_article_topic(art)
        articles.append(art)
    return articles


def _fetch_gnews_topic(topic: str, target_date: str) -> List[NewsArticle]:
    d = date.fromisoformat(target_date)
    after_d = (d - timedelta(days=1)).isoformat()
    before_d = (d + timedelta(days=1)).isoformat()
    q = urllib.parse.quote(f"({GNEWS_QUERIES[topic]}) after:{after_d} before:{before_d}")
    url = f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"
    return _parse_rss_feed(topic, f"GoogleNews-{topic}", url, target_date, timeout=10)


def fetch_news_for_date(
    news_date: str,
    cache_dir: Optional[Path] = None,
    refresh: bool = False,
    min_per_topic: int = 10,
) -> List[NewsArticle]:
    """Fetch, normalize, and deduplicate news articles strictly published on `news_date`."""
    date.fromisoformat(news_date)

    cache_file = cache_dir / f"{news_date}.json" if cache_dir else None
    if cache_file and cache_file.exists() and not refresh:
        data = json.loads(cache_file.read_text(encoding="utf-8"))
        arts: List[NewsArticle] = []
        for row in data:
            art = NewsArticle(
                title=row["title"],
                description=row.get("description", ""),
                url=row["url"],
                published_date=row["published_date"],
                topic=row["topic"],
                source_name=row.get("source_name", ""),
            )
            if art.published_date == news_date and not _is_promo_url(art.url) and not _url_date_mismatch(art.url, news_date):
                art.topic = normalize_article_topic(art)
                arts.append(art)
        return arts

    tasks: List[Tuple[str, str, str]] = [
        (topic, name, url)
        for topic, feeds in RSS_FEEDS.items()
        for name, url in feeds
    ]

    all_articles: List[NewsArticle] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        futures = [
            pool.submit(_parse_rss_feed, topic, name, url, news_date)
            for topic, name, url in tasks
        ]
        for fut in concurrent.futures.as_completed(futures):
            all_articles.extend(fut.result())

    by_topic: Dict[str, List[NewsArticle]] = {t: [] for t in TOPICS}
    for art in all_articles:
        by_topic[art.topic].append(art)

    sparse_topics = [t for t in TOPICS if len(by_topic[t]) < min_per_topic]
    if sparse_topics:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            futs = [pool.submit(_fetch_gnews_topic, t, news_date) for t in sparse_topics]
            for fut in concurrent.futures.as_completed(futs):
                all_articles.extend(fut.result())

    # Deduplicate preferring richer descriptions and major editorial sources
    all_articles.sort(
        key=lambda a: (
            0 if a.source_name.startswith("GoogleNews") else 1,
            len(a.description),
            a.source_name,
            a.title,
        ),
        reverse=True,
    )
    seen_titles = set()
    seen_urls = set()
    deduped: List[NewsArticle] = []
    for art in all_articles:
        norm_t = re.sub(r"[^a-z0-9]+", " ", art.title.lower()).strip()
        if not norm_t or norm_t in seen_titles or art.url in seen_urls:
            continue
        seen_titles.add(norm_t)
        seen_urls.add(art.url)
        deduped.append(art)

    if cache_file:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(
            json.dumps([art.to_cache_dict() for art in deduped], indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    return deduped


def select_daily_edition(
    articles: List[NewsArticle],
    max_per_topic: int = 8,
    max_other: int = 5,
) -> List[NewsArticle]:
    """Deterministically curate a balanced daily news edition shared by Creator and Players.

    Both Creator and Personas read from this exact same daily edition (with each
    persona seeing full articles only for its beat and headlines-only for the rest).
    """
    by_topic: Dict[str, List[NewsArticle]] = {t: [] for t in TOPICS}
    for art in articles:
        if art.topic in by_topic:
            by_topic[art.topic].append(art)

    edition: List[NewsArticle] = []
    for topic in TOPICS:
        cap = max_other if topic == "other" else max_per_topic
        ranked = sorted(
            by_topic[topic],
            key=lambda a: (
                0 if a.source_name.startswith("GoogleNews") else 1,
                1 if (len(a.description) >= 120 and a.description.lower() != a.title.lower()) else 0,
                min(len(a.description), 1200),
                a.title,
            ),
            reverse=True,
        )
        edition.extend(ranked[:cap])

    # Assign stable article IDs A01, A02, ...
    for idx, art in enumerate(edition, start=1):
        art.article_id = f"A{idx:02d}"
    return edition
