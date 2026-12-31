"""Daily news fetcher from live RSS feeds with strict published_date validation."""
from __future__ import annotations

import concurrent.futures
import email.utils
import html
import json
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, timedelta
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
        ("Guardian Books", "https://www.theguardian.com/books/rss"),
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
    "sports": "cricket OR football OR tennis OR premier league",
    "entertainment": "film OR movie OR music OR album OR actor OR singer",
    "current_affairs": "politics OR economy OR business OR technology OR parliament",
    "other": "science OR climate OR weather OR health",
}

MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def _clean_text(raw: str) -> str:
    txt = html.unescape(raw or "")
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def _clean_title(raw: str) -> str:
    txt = _clean_text(raw)
    # Strip trailing publisher tags from Google News titles if present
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
            headers={"User-Agent": "Mozilla/5.0 (compatible; NewsCrosswordBot/1.0)"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_xml = resp.read()
        root = ET.fromstring(raw_xml)
    except Exception:
        return articles

    from datetime import timezone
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
        if not link.startswith("http"):
            continue
        if _url_date_mismatch(link, target_date):
            continue

        title = _clean_title(item.findtext("title", ""))
        desc = _clean_text(item.findtext("description", ""))
        if not title:
            continue
        # Remove Guardian "Continue reading..." boilerplate
        desc = re.sub(r"Continue reading\.{0,3}$", "", desc).strip()
        articles.append(
            NewsArticle(
                title=title,
                description=desc,
                url=link,
                published_date=target_date,
                topic=topic,
                source_name=source_name,
            )
        )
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
    min_per_topic: int = 8,
) -> List[NewsArticle]:
    """Fetch and deduplicate news articles strictly published on `news_date`."""
    date.fromisoformat(news_date)  # validate ISO format

    cache_file = cache_dir / f"{news_date}.json" if cache_dir else None
    if cache_file and cache_file.exists() and not refresh:
        data = json.loads(cache_file.read_text(encoding="utf-8"))
        return [NewsArticle(**row) for row in data]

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

    # Count per topic and supplement sparse topics with Google News RSS
    by_topic: Dict[str, List[NewsArticle]] = {t: [] for t in TOPICS}
    for art in all_articles:
        by_topic[art.topic].append(art)

    sparse_topics = [t for t in TOPICS if len(by_topic[t]) < min_per_topic]
    if sparse_topics:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            futs = [pool.submit(_fetch_gnews_topic, t, news_date) for t in sparse_topics]
            for fut in concurrent.futures.as_completed(futs):
                all_articles.extend(fut.result())

    # Deduplicate by normalized title and URL, preferring richer descriptions first
    all_articles.sort(key=lambda a: (len(a.description), a.source_name), reverse=True)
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
            json.dumps([art.__dict__ for art in deduped], indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    return deduped
