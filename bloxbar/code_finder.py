"""Multi-source Roblox game code finder (official description + WordPress/guide APIs)."""

from __future__ import annotations

import html as html_lib
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

import requests
from bs4 import BeautifulSoup, Tag

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

TRUSTED_DOMAINS = (
    "tryhardguides.com",
    "beebom.com",
    "pockettactics.com",
    "pcgamesn.com",
    "progameguides.com",
    "destructoid.com",
    "dexerto.com",
    "ign.com",
    "eurogamer.net",
    "gamerant.com",
    "robloxden.com",
    "bloxinformer.com",
    "fandom.com",
    "sportskeeda.com",
    "vg247.com",
    "dotesports.com",
)

STOPWORDS = {
    "CODES", "CODE", "ACTIVE", "WORKING", "EXPIRED", "NEW", "FREE", "ROBLOX",
    "REWARD", "REWARDS", "REDEEM", "CLICK", "HERE", "COPY", "UPDATE", "GAME",
    "GAMES", "GUIDE", "LIST", "HOW", "THE", "AND", "FOR", "WITH", "FROM",
    "THIS", "THAT", "NOTE", "TIP", "NONE", "TBA", "TBD", "SOON", "DISCORD",
    "TWITTER", "YOUTUBE", "FOLLOW", "LIKE", "LIKES", "GROUP", "JOIN", "SERVER",
    "HOME", "MENU", "SETTINGS", "SHOP", "PLAY", "START", "STOP", "ENTER",
    "SUBMIT", "CLAIM", "GIFT", "GIFTS", "BONUS", "COINS", "GEMS", "CASH",
    "BOOST", "BOOSTS", "SPINS", "XP", "EXP", "MONEY", "ITEMS", "ALL", "MORE",
    "HTTP", "HTTPS", "WWW", "COM", "NET", "ORG", "HTML", "PHP", "JAN", "FEB",
    "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC",
    "JANUARY", "FEBRUARY", "MARCH", "APRIL", "JUNE", "JULY", "AUGUST",
    "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER", "TODAY", "LATEST", "CHECK",
}

CODE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_!@#$-]{3,32}$")
DESC_CODE_RE = re.compile(
    r"""(?ix)
    (?:use\s+code|new\s+code|free\s+code|code\s*[:=-])\s*
    ["'`“”]?([A-Za-z0-9_!@#$-]{3,28})["'`“”]?
    """
)
LIST_ITEM_SPLIT_RE = re.compile(
    r"""^["'`“”]?([A-Za-z0-9_!@#$-]{3,32})["'`“”]?\s*(?:[-–—:|]|->|=>)\s*(.+)$"""
)


@dataclass
class GameCode:
    code: str
    reward: str = ""
    source: str = ""
    source_url: str = ""
    is_new: bool = False
    confidence: int = 1


@dataclass
class CodeSearchResult:
    game_name: str
    codes: list[GameCode] = field(default_factory=list)
    sources: list[tuple[str, str]] = field(default_factory=list)  # (title, url)
    error: str = ""
    fetched_at: float = field(default_factory=time.time)


def clean_game_name(raw_name: str) -> str:
    """Strip emoji, brackets like [UPDATE 5] or (2x XP), and extra symbols for better search."""
    name = raw_name.strip()
    name = re.sub(r"\[[^\]]*\]", " ", name)
    name = re.sub(r"\([^)]*\)", " ", name)
    name = re.sub(r"\{[^}]*\}", " ", name)
    name = re.sub(r"[^\x20-\x7E]+", " ", name)
    name = re.split(r"\s*[|•★☆]\s*", name)[0]
    name = re.sub(r"\s+", " ", name).strip(" -_!:")
    return name or raw_name.strip()


def slugify_game_name(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s


def _title_matches_game(title: str, game_name: str) -> bool:
    t_low = html_lib.unescape(title).lower()
    if "code" not in t_low:
        return False
    words = [w for w in re.findall(r"[a-z0-9]+", game_name.lower()) if len(w) >= 2]
    if not words:
        return False
    hits = sum(1 for w in words if w in t_low)
    needed = len(words) if len(words) <= 2 else max(2, int(len(words) * 0.7))
    return hits >= needed


def _looks_like_code(token: str) -> bool:
    t = token.strip().strip("\"'`“”()[].,;:")
    if not CODE_TOKEN_RE.match(t):
        return False
    upper = t.upper()
    if upper in STOPWORDS:
        return False
    if t.isdigit() and len(t) < 4:
        return False
    if not any(ch.isalpha() for ch in t):
        return False
    if t.islower() and t.isalpha() and len(t) <= 6:
        return False
    return True


def extract_codes_from_description(description: str) -> list[GameCode]:
    """Pull developer-listed codes straight from the official Roblox game description."""
    if not description:
        return []
    found: dict[str, GameCode] = {}
    for match in DESC_CODE_RE.finditer(description):
        raw = match.group(1).strip()
        if _looks_like_code(raw):
            key = raw.lower()
            if key not in found:
                found[key] = GameCode(
                    code=raw,
                    reward="Official game description",
                    source="Roblox Description",
                    confidence=3,
                )
    return list(found.values())


def _is_expired_heading(text: str) -> bool:
    low = text.lower()
    return any(w in low for w in ("expired", "inactive", "old codes", "outdated", "no longer"))


def _is_active_heading(text: str) -> bool:
    low = text.lower()
    return any(w in low for w in ("working", "active", "all ", "new ", "codes list", "current")) and "code" in low


def _is_stop_heading(text: str) -> bool:
    low = text.lower()
    return any(
        w in low
        for w in (
            "how to redeem",
            "how to get more",
            "where to find",
            "what are",
            "why aren't",
            "why are my",
            "frequently asked",
            "faq",
            "related",
            "more roblox",
        )
    )


def extract_codes_from_html(html: str, source_name: str, source_url: str) -> list[GameCode]:
    """Parse an article's HTML (full page or WP fragment) and extract active Roblox codes."""
    soup = BeautifulSoup(html, "html.parser")
    article = soup.find("article") or soup.find("main") or soup.body or soup

    results: dict[str, GameCode] = {}
    in_active_zone = False
    stopped = False

    def _add(code_str: str, reward: str, is_new: bool = False) -> None:
        cleaned = code_str.strip().strip("\"'`“”()[]")
        if not _looks_like_code(cleaned):
            return
        reward_clean = re.sub(r"\s+", " ", reward).strip(" -–—:|")
        reward_clean = re.sub(r"\s*\bCopy\b\s*$", "", reward_clean, flags=re.IGNORECASE).strip(" -–—:|")
        if len(reward_clean) > 140:
            reward_clean = reward_clean[:137] + "..."
        key = cleaned.lower()
        if key not in results:
            results[key] = GameCode(
                code=cleaned,
                reward=reward_clean or "In-game reward",
                source=source_name,
                source_url=source_url,
                is_new=is_new,
                confidence=2,
            )

    for el in article.find_all(["h2", "h3", "h4", "ul", "ol", "table"]):
        if not isinstance(el, Tag):
            continue
        tag_name = el.name.lower()

        if tag_name in ("h2", "h3", "h4"):
            heading = el.get_text(" ", strip=True)
            if _is_expired_heading(heading):
                in_active_zone = False
                stopped = True
                continue
            if _is_stop_heading(heading):
                in_active_zone = False
                continue
            if _is_active_heading(heading):
                in_active_zone = True
                stopped = False
            continue

        if stopped:
            continue

        if tag_name in ("ul", "ol"):
            if not in_active_zone and results:
                continue
            for li in el.find_all("li", recursive=False):
                text = li.get_text(" ", strip=True)
                if not text or len(text) > 260:
                    continue
                if "expired" in text.lower() and not in_active_zone:
                    continue

                is_new = "(new)" in text.lower() or "new!" in text.lower()
                text_clean = re.sub(r"\(new\)|\[new\]|new!", "", text, flags=re.IGNORECASE).strip()

                strong = li.find(["strong", "b", "code"])
                if strong:
                    cand = strong.get_text(" ", strip=True)
                    cand_token = cand.split()[0] if cand else ""
                    if _looks_like_code(cand_token) and len(cand.split()) <= 2:
                        rest = text_clean.replace(cand, "", 1).strip(" -–—:|")
                        if rest or in_active_zone:
                            _add(cand_token, rest, is_new)
                            continue

                m = LIST_ITEM_SPLIT_RE.match(text_clean)
                if m:
                    _add(m.group(1), m.group(2), is_new)

        elif tag_name == "table":
            if not in_active_zone and results:
                continue
            for row in el.find_all("tr"):
                cells = [c.get_text(" ", strip=True) for c in row.find_all(["td", "th"])]
                if len(cells) >= 2:
                    c0 = cells[0].strip()
                    if c0.lower() in ("code", "codes", "active code", "working code"):
                        continue
                    c0_tok = c0.split()[0] if c0 else ""
                    if _looks_like_code(c0_tok):
                        reward = cells[1]
                        is_new = "(new)" in c0.lower() or "(new)" in reward.lower()
                        _add(c0_tok, reward, is_new)

    return list(results.values())


def _fetch_wp_guide(
    base_url: str,
    domain: str,
    game_name: str,
    slug: str,
) -> tuple[list[GameCode], tuple[str, str] | None]:
    """Query a WordPress REST API by slug first, then relevance search."""
    api = f"{base_url}/wp-json/wp/v2/posts"
    post = None

    # Fast exact slug attempts
    for candidate_slug in (f"{slug}-codes", f"roblox-{slug}-codes"):
        try:
            r = requests.get(
                api,
                params={"slug": candidate_slug, "_fields": "title,link,content"},
                headers=HEADERS,
                timeout=6,
            )
            if r.ok and "json" in r.headers.get("Content-Type", ""):
                items = r.json()
                if items:
                    post = items[0]
                    break
        except Exception:
            pass

    # Fallback: WP relevance search
    if post is None:
        try:
            r = requests.get(
                api,
                params={
                    "search": f"{game_name} codes",
                    "orderby": "relevance",
                    "per_page": 8,
                    "_fields": "title,link,content",
                },
                headers=HEADERS,
                timeout=6,
            )
            if r.ok and "json" in r.headers.get("Content-Type", ""):
                for item in r.json():
                    title = html_lib.unescape(item.get("title", {}).get("rendered", ""))
                    if _title_matches_game(title, game_name):
                        post = item
                        break
        except Exception:
            pass

    if not post:
        return [], None

    title = html_lib.unescape(post.get("title", {}).get("rendered", "")) or f"{game_name} Codes"
    link = post.get("link", "")
    rendered_html = post.get("content", {}).get("rendered", "")
    codes = extract_codes_from_html(rendered_html, source_name=domain, source_url=link)
    return codes, (title, link) if link else None


def _fetch_direct_page(url: str, domain: str, game_name: str) -> tuple[list[GameCode], tuple[str, str] | None]:
    try:
        r = requests.get(url, headers=HEADERS, timeout=6)
        if not r.ok or "text/html" not in r.headers.get("Content-Type", ""):
            return [], None
        soup = BeautifulSoup(r.text, "html.parser")
        title_tag = soup.find("title")
        title = title_tag.get_text(" ", strip=True) if title_tag else f"{game_name} Codes"
        if not _title_matches_game(title, game_name):
            return [], None
        codes = extract_codes_from_html(r.text, source_name=domain, source_url=r.url)
        return codes, (title, r.url)
    except Exception:
        return [], None


def _search_bing_rss_links(game_name: str) -> list[tuple[str, str]]:
    try:
        r = requests.get(
            "https://www.bing.com/search",
            params={"q": f'"{game_name}" roblox codes', "format": "rss"},
            headers=HEADERS,
            timeout=6,
        )
        if not r.ok:
            return []
        root = ET.fromstring(r.text)
        links: list[tuple[str, str]] = []
        for item in root.findall(".//item"):
            title = item.findtext("title") or ""
            link = item.findtext("link") or ""
            if link.startswith("http") and _title_matches_game(title, game_name):
                links.append((title, link))
        return links[:3]
    except Exception:
        return []


class CodeFinder:
    """Finds and caches active Roblox promo codes for a given game."""

    def __init__(self, cache_ttl_sec: int = 600) -> None:
        self.cache_ttl_sec = cache_ttl_sec
        self._cache: dict[str, CodeSearchResult] = {}

    def search(
        self,
        game_name: str,
        description: str = "",
        force_refresh: bool = False,
    ) -> CodeSearchResult:
        cleaned = clean_game_name(game_name)
        cache_key = cleaned.lower()
        if not force_refresh and cache_key in self._cache:
            cached = self._cache[cache_key]
            if (time.time() - cached.fetched_at) < self.cache_ttl_sec:
                return cached

        slug = slugify_game_name(cleaned)
        merged: dict[str, GameCode] = {}
        sources: list[tuple[str, str]] = []
        seen_urls: set[str] = set()

        def _merge(codes: list[GameCode], src: tuple[str, str] | None = None) -> None:
            if src and src[1] not in seen_urls:
                seen_urls.add(src[1])
                sources.append(src)
            for c in codes:
                k = c.code.lower()
                if k in merged:
                    merged[k].confidence += 1
                    if c.is_new:
                        merged[k].is_new = True
                    if len(c.reward) > len(merged[k].reward):
                        merged[k].reward = c.reward
                else:
                    merged[k] = c

        # 1. Official Roblox game description codes
        _merge(extract_codes_from_description(description))

        # 2. Query high-reliability guides in parallel
        tasks = [
            lambda: _fetch_wp_guide("https://tryhardguides.com", "tryhardguides.com", cleaned, slug),
            lambda: _fetch_wp_guide("https://beebom.com", "beebom.com", cleaned, slug),
            lambda: _fetch_direct_page(f"https://www.pockettactics.com/{slug}/codes", "pockettactics.com", cleaned),
            lambda: _fetch_direct_page(f"https://www.pcgamesn.com/{slug}/codes", "pcgamesn.com", cleaned),
        ]

        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(fn) for fn in tasks]
            for fut in as_completed(futures):
                try:
                    page_codes, src = fut.result()
                    if page_codes or src:
                        _merge(page_codes, src)
                except Exception:
                    pass

        # 3. If primary guides had no match (e.g. brand-new or niche game), try Bing RSS fallback
        if not merged:
            extra_links = _search_bing_rss_links(cleaned)
            if extra_links:
                with ThreadPoolExecutor(max_workers=3) as pool:
                    futs = [
                        pool.submit(
                            _fetch_direct_page,
                            u,
                            urllib.parse.urlparse(u).netloc.replace("www.", ""),
                            cleaned,
                        )
                        for _t, u in extra_links
                        if u not in seen_urls
                    ]
                    for fut in as_completed(futs):
                        try:
                            page_codes, src = fut.result()
                            if page_codes or src:
                                _merge(page_codes, src)
                        except Exception:
                            pass

        sorted_codes = sorted(
            merged.values(),
            key=lambda c: (c.is_new, c.confidence),
            reverse=True,
        )

        result = CodeSearchResult(
            game_name=cleaned,
            codes=sorted_codes[:40],
            sources=sources,
        )
        self._cache[cache_key] = result
        return result
