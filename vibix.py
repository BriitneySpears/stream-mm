"""Server-side Vibix catalog sync, anime filtering, and player matching for Kino+.

Security & privacy rules:
- VIBIX_API_KEY is read strictly from environment / constructor and NEVER exposed
  in public API payloads, logs, error messages, or HTML.
- Only strict HTTPS URLs are stored and returned for iframe/poster/backdrop fields.
- Parameterized SQLite queries are used everywhere.
- User-facing item metadata uses neutral labels ("ext_catalog", "p2") so the
  upstream balancer name never appears in Kino+ viewer UI.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sqlite3
import time
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import urlparse

import aiohttp

logger = logging.getLogger("kino.vibix")

DEFAULT_VIBIX_API_BASE = "https://vibix.org"
DEFAULT_VIBIX_PUBLISHER_ID = "680901034"
DEFAULT_MAX_SITE_ITEMS = 5000
DEFAULT_PAGE_LIMIT = 100
DEFAULT_MAX_PAGES = 1000
RESOLVE_CACHE_TTL_SEC = 6 * 3600
MISS_CACHE_TTL_SEC = 900
VOICEOVERS_CACHE_TTL_SEC = 12 * 3600
SERIAL_INFO_CACHE_TTL_SEC = 6 * 3600
SERIAL_MISS_CACHE_TTL_SEC = 1800

_ANIME_RE = re.compile(r"(?:\bаниме\b|\banime\b|онгоинг\s+аниме)", re.IGNORECASE)
_NON_ALNUM_RE = re.compile(r"[^\w\s]+", re.UNICODE)
_SPACES_RE = re.compile(r"\s+")
_IMDB_RE = re.compile(r"^tt\d{5,12}$", re.IGNORECASE)
_DIGITS_RE = re.compile(r"^\d+$")
_SLUG_BAD_RE = re.compile(r"[^a-zA-Z0-9а-яА-ЯёЁ]+")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sanitize_https_url(raw: Any) -> str:
    s = str(raw or "").strip()
    if not s or len(s) > 1024:
        return ""
    if s.startswith("//"):
        s = "https:" + s
    try:
        parsed = urlparse(s)
    except Exception:
        return ""
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        return ""
    return s


def _normalize_title(raw: Any) -> str:
    s = str(raw or "").strip().lower().replace("ё", "е")
    if not s:
        return ""
    s = _NON_ALNUM_RE.sub(" ", s)
    s = _SPACES_RE.sub(" ", s).strip()
    return s


def _normalize_imdb(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    if _IMDB_RE.match(s):
        return s
    return ""


def _parse_int(raw: Any) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if raw > 0 else None
    s = str(raw).strip()
    if _DIGITS_RE.match(s):
        val = int(s)
        return val if val > 0 else None
    return None


def _parse_float(raw: Any) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        val = float(raw)
        if 0.0 < val <= 10.0:
            return round(val, 1)
    except (TypeError, ValueError):
        pass
    return None


def _parse_year(raw: Any) -> int | None:
    val = _parse_int(raw)
    if val is not None and 1888 <= val <= 2100:
        return val
    return None


def _normalize_media_type(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    if s in ("serial", "series", "tv", "show", "сериал"):
        return "serial"
    return "movie"


def _parse_iso_ts(raw: Any) -> int:
    s = str(raw or "").strip()
    if not s:
        return 0
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except Exception:
        return 0


def _extract_names(val: Any) -> list[str]:
    out: list[str] = []
    if not val:
        return out
    if isinstance(val, str):
        for part in val.split(","):
            t = part.strip()
            if t and t not in out:
                out.append(t)
        return out
    if isinstance(val, list):
        for elem in val:
            if isinstance(elem, str):
                t = elem.strip()
                if t and t not in out:
                    out.append(t)
            elif isinstance(elem, dict):
                t = str(elem.get("name") or elem.get("title") or "").strip()
                if t and t not in out:
                    out.append(t)
    return out


def _extract_category_ids(raw: dict[str, Any]) -> set[int]:
    ids: set[int] = set()
    for key in ("categories", "category", "category_ids", "category_id"):
        val = raw.get(key)
        if not val:
            continue
        if isinstance(val, list):
            for el in val:
                if isinstance(el, dict):
                    cid = _parse_int(el.get("id"))
                    if cid:
                        ids.add(cid)
                else:
                    cid = _parse_int(el)
                    if cid:
                        ids.add(cid)
        elif isinstance(val, dict):
            cid = _parse_int(val.get("id"))
            if cid:
                ids.add(cid)
        else:
            cid = _parse_int(val)
            if cid:
                ids.add(cid)
    return ids


def _is_anime_record(raw: dict[str, Any], anime_category_ids: set[int]) -> bool:
    if anime_category_ids:
        if _extract_category_ids(raw) & anime_category_ids:
            return True
    for key in ("type", "category", "categories", "genre", "genres", "tags"):
        val = raw.get(key)
        if not val:
            continue
        if isinstance(val, str) and _ANIME_RE.search(val):
            return True
        if isinstance(val, dict):
            for sub_k in ("name", "title", "code", "slug"):
                sv = str(val.get(sub_k) or "")
                if sv and _ANIME_RE.search(sv):
                    return True
        if isinstance(val, list):
            for el in val:
                if isinstance(el, str) and _ANIME_RE.search(el):
                    return True
                if isinstance(el, dict):
                    for sub_k in ("name", "title", "code", "slug"):
                        sv = str(el.get(sub_k) or "")
                        if sv and _ANIME_RE.search(sv):
                            return True
    return False


_EMBED_TYPE_RE = re.compile(r'data-type\s*=\s*["\'](movie|serial|series|kp|imdb)["\']', re.IGNORECASE)
_EMBED_ID_RE = re.compile(r'data-id\s*=\s*["\']([a-zA-Z0-9_-]{1,32})["\']', re.IGNORECASE)
_EMBED_PUB_RE = re.compile(r'data-publisher-id\s*=\s*["\'](\d{1,20})["\']', re.IGNORECASE)


def _parse_embed_code(raw: Any) -> tuple[str | None, str | None, str | None]:
    """Safely extract (data_type, data_id, publisher_id) from Vibix embed_code string."""
    s = str(raw or "").strip()
    if not s:
        return None, None, None
    m_type = _EMBED_TYPE_RE.search(s)
    m_id = _EMBED_ID_RE.search(s)
    m_pub = _EMBED_PUB_RE.search(s)
    e_type = m_type.group(1).lower() if m_type else None
    e_id = m_id.group(1) if m_id else None
    e_pub = m_pub.group(1) if m_pub else None
    return e_type, e_id, e_pub


_VO_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,32}$")


def _parse_voiceovers_payload(raw_data: Any) -> list[dict[str, str]]:
    """Normalize Vibix voiceovers endpoint response into [{id, name}, ...]."""
    if raw_data is None:
        return []
    src = raw_data.get("data") if isinstance(raw_data, dict) and "data" in raw_data else raw_data
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    if isinstance(src, dict):
        for k, v in src.items():
            vid = str(k or "").strip()
            name = str(v.get("name") or v.get("title") or "").strip() if isinstance(v, dict) else str(v or "").strip()
            if vid and name and _VO_ID_RE.match(vid) and vid not in seen:
                seen.add(vid)
                out.append({"id": vid, "name": name[:80]})
    elif isinstance(src, list):
        for el in src:
            if not isinstance(el, dict):
                continue
            raw_id = el.get("id") if el.get("id") is not None else el.get("voiceover_id")
            vid = str(raw_id if raw_id is not None else "").strip()
            name = str(el.get("name") or el.get("title") or el.get("label") or "").strip()
            if vid and name and _VO_ID_RE.match(vid) and vid not in seen:
                seen.add(vid)
                out.append({"id": vid, "name": name[:80]})
    return out


def _extract_voiceover_ids_from_obj(obj: Any, acc: set[str]) -> None:
    if isinstance(obj, dict):
        for k in ("voiceover_id", "translation_id"):
            val = obj.get(k)
            if val is not None:
                sv = str(val).strip()
                if sv and _VO_ID_RE.match(sv):
                    acc.add(sv)
        for k in ("voiceover_ids", "voiceovers", "translations"):
            val = obj.get(k)
            if isinstance(val, list):
                for el in val:
                    if isinstance(el, dict):
                        vid = el.get("id") if el.get("id") is not None else el.get("voiceover_id")
                        if vid is not None:
                            sv = str(vid).strip()
                            if sv and _VO_ID_RE.match(sv):
                                acc.add(sv)
                    elif el is not None:
                        sv = str(el).strip()
                        if sv and _VO_ID_RE.match(sv):
                            acc.add(sv)
        for v in obj.values():
            if isinstance(v, (dict, list)):
                _extract_voiceover_ids_from_obj(v, acc)
    elif isinstance(obj, list):
        for el in obj:
            if isinstance(el, (dict, list)):
                _extract_voiceover_ids_from_obj(el, acc)


def _normalize_episode_numbers(raw_eps: Any) -> list[int]:
    eps: set[int] = set()
    if isinstance(raw_eps, int):
        if 1 <= raw_eps <= 500:
            return list(range(1, raw_eps + 1))
        return []
    if isinstance(raw_eps, str) and raw_eps.strip().isdigit():
        cnt = int(raw_eps.strip())
        if 1 <= cnt <= 500:
            return list(range(1, cnt + 1))
        return []
    if isinstance(raw_eps, dict):
        for k, v in raw_eps.items():
            kn = _parse_int(k)
            if kn and kn <= 2000:
                eps.add(kn)
            elif isinstance(v, dict):
                vn = _parse_int(v.get("episode") or v.get("number") or v.get("ep"))
                if vn and vn <= 2000:
                    eps.add(vn)
        return sorted(eps)
    if isinstance(raw_eps, list):
        for el in raw_eps:
            if isinstance(el, dict):
                en = _parse_int(el.get("episode") or el.get("number") or el.get("ep") or el.get("episode_number"))
                if en and en <= 2000:
                    eps.add(en)
            else:
                en = _parse_int(el)
                if en and en <= 2000:
                    eps.add(en)
        return sorted(eps)
    return []


def _parse_serial_seasons_payload(raw_data: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """Parse Vibix /api/v1/serials/{kp|imdb}/{id} payload into sorted seasons + voiceover IDs.

    Returns:
        (seasons_list, voiceover_ids)
        where seasons_list = [{"season": 1, "episodes": [1, 2, ...]}, ...]
    """
    if not raw_data:
        return [], []
    vo_ids: set[str] = set()
    _extract_voiceover_ids_from_obj(raw_data, vo_ids)

    season_map: dict[int, set[int]] = {}

    def _add_season_eps(s_num: int | None, ep_nums: list[int]) -> None:
        if not s_num or s_num < 1 or s_num > 200 or not ep_nums:
            return
        bucket = season_map.setdefault(int(s_num), set())
        bucket.update(int(x) for x in ep_nums if 1 <= int(x) <= 2000)

    def _extract_first_num(raw_text: Any) -> int | None:
        m = re.search(r"(\d{1,4})", str(raw_text or ""))
        if not m:
            return None
        val = int(m.group(1))
        return val if val > 0 else None

    def _parse_series_list(raw_series: Any) -> list[int]:
        if not isinstance(raw_series, list):
            return _normalize_episode_numbers(raw_series)
        eps: set[int] = set()
        for idx, el in enumerate(raw_series, start=1):
            if isinstance(el, dict):
                en = _parse_int(el.get("episode") or el.get("number") or el.get("ep") or el.get("episode_number"))
                if not en:
                    en = _extract_first_num(el.get("name") or el.get("title"))
                if not en:
                    en = idx
                if 1 <= en <= 2000:
                    eps.add(en)
            else:
                en = _parse_int(el) or _extract_first_num(el) or idx
                if 1 <= en <= 2000:
                    eps.add(en)
        return sorted(eps)

    def _walk_seasons(obj: Any, fallback_idx: int = 1) -> None:
        if isinstance(obj, dict):
            # Case: {"seasons": ...}
            if "seasons" in obj and obj["seasons"] is not None:
                _walk_seasons(obj["seasons"])
                if season_map:
                    return
            # Case (Swagger): {"name": "Сезон 1", "series": [{"id": 100, "name": "Серия 1"}]}
            if "series" in obj and obj["series"] is not None:
                s_cand = _parse_int(obj.get("season") if obj.get("season") is not None else obj.get("number") or obj.get("season_number"))
                if not s_cand:
                    s_cand = _extract_first_num(obj.get("name") or obj.get("title")) or fallback_idx
                ep_nums = _parse_series_list(obj.get("series"))
                _add_season_eps(s_cand, ep_nums)
                return
            # Case: {"season": 1, "episodes": ...} or {"number": 1, "episodes_count": 8}
            s_cand = _parse_int(obj.get("season") if obj.get("season") is not None else obj.get("number") or obj.get("season_number"))
            if s_cand is not None:
                ep_field = (
                    obj.get("episodes")
                    if obj.get("episodes") is not None
                    else obj.get("episodes_count")
                    if obj.get("episodes_count") is not None
                    else obj.get("episode_count")
                    if obj.get("episode_count") is not None
                    else obj.get("count")
                )
                if ep_field is not None:
                    _add_season_eps(s_cand, _normalize_episode_numbers(ep_field))
                    return
                single_ep = _parse_int(obj.get("episode") or obj.get("episode_number"))
                if single_ep:
                    _add_season_eps(s_cand, [single_ep])
                    return
            # Case: {"1": 8, "2": 10} or {"1": {"episodes": [...]}} or {"1": [1,2,3]}
            numeric_keys = [k for k in obj.keys() if str(k).strip().isdigit()]
            if numeric_keys:
                for k in numeric_keys:
                    sn = _parse_int(k)
                    v = obj[k]
                    if isinstance(v, dict):
                        if "series" in v and v["series"] is not None:
                            _add_season_eps(sn, _parse_series_list(v["series"]))
                        else:
                            ep_f = v.get("episodes") if v.get("episodes") is not None else v.get("episodes_count") or v.get("count")
                            if ep_f is not None:
                                _add_season_eps(sn, _normalize_episode_numbers(ep_f))
                            else:
                                _add_season_eps(sn, _normalize_episode_numbers(v))
                    else:
                        _add_season_eps(sn, _normalize_episode_numbers(v))
                if season_map:
                    return
            # Case: {"seasons_count": 3, "episodes_count": 24}
            sc = _parse_int(obj.get("seasons_count") or obj.get("season_count"))
            ec = _parse_int(obj.get("episodes_count") or obj.get("episode_count"))
            if sc and ec and 1 <= sc <= 50 and 1 <= ec <= 1000:
                if sc == 1:
                    _add_season_eps(1, list(range(1, ec + 1)))
                    return
            # Recurse into data wrapper if present
            if "data" in obj and obj["data"] is not None:
                _walk_seasons(obj["data"])
        elif isinstance(obj, list):
            for idx, el in enumerate(obj, start=1):
                if isinstance(el, dict):
                    _walk_seasons(el, fallback_idx=idx)

    _walk_seasons(raw_data)

    seasons_out: list[dict[str, Any]] = []
    for s_num in sorted(season_map.keys()):
        eps_sorted = sorted(season_map[s_num])
        if eps_sorted:
            seasons_out.append({"season": s_num, "episodes": eps_sorted})
    return seasons_out, sorted(vo_ids)


def _safe_slug(title: str, vid: int) -> str:
    slug = _SLUG_BAD_RE.sub("-", str(title or "").strip().lower()).strip("-")
    if len(slug) > 56:
        slug = slug[:56].rstrip("-")
    return f"{slug}-vx{vid}" if slug else f"vx{vid}"


def _clean_secret_from_text(text: str, secret: str) -> str:
    if not text:
        return ""
    out = str(text)
    if secret:
        out = out.replace(secret, "***")
    return out[:300]


def _bool_from_env(raw: str | bool | None, default: bool = True) -> bool:
    if isinstance(raw, bool):
        return raw
    if raw is None:
        return default
    s = str(raw).strip().lower()
    if s in ("0", "false", "no", "off", "disabled"):
        return False
    if s in ("1", "true", "yes", "on", "enabled"):
        return True
    return default


class VibixManager:
    """Manages Vibix external catalog storage, sync, anime filtering, and matching."""

    def __init__(
        self,
        *,
        api_key: str = "",
        publisher_id: str = DEFAULT_VIBIX_PUBLISHER_ID,
        api_base: str = DEFAULT_VIBIX_API_BASE,
        enabled: bool | str | None = None,
        db_path: str = "vibix_catalog.db",
        max_site_items: int = DEFAULT_MAX_SITE_ITEMS,
        on_catalog_changed: Callable[[], None] | None = None,
    ) -> None:
        self._api_key = str(api_key or "").strip().strip("\"'`“”‘’«»")
        pub_raw = str(publisher_id or DEFAULT_VIBIX_PUBLISHER_ID).strip()
        self.publisher_id = pub_raw if _DIGITS_RE.match(pub_raw) else DEFAULT_VIBIX_PUBLISHER_ID
        base = str(api_base or DEFAULT_VIBIX_API_BASE).strip().rstrip("/")
        if not base.startswith("https://"):
            base = DEFAULT_VIBIX_API_BASE
        self.api_base = base
        self.db_path = db_path
        self.max_site_items = max(100, min(int(max_site_items or DEFAULT_MAX_SITE_ITEMS), 50000))
        self._on_catalog_changed = on_catalog_changed

        self._session: aiohttp.ClientSession | None = None
        self._sync_task: asyncio.Task[Any] | None = None
        self._stop_flag = False
        self._version = 1

        self._init_db()
        stored_enabled = self._meta_get("enabled")
        if stored_enabled is not None:
            self._enabled = _bool_from_env(stored_enabled, default=bool(self._api_key))
        elif enabled is not None:
            self._enabled = _bool_from_env(enabled, default=bool(self._api_key))
        else:
            self._enabled = bool(self._api_key)

        self._anime_category_ids: set[int] = self._load_anime_category_ids()
        self._resolve_miss_ts: dict[str, float] = {}
        self._resolve_last_api_ts: dict[str, float] = {}
        self._voiceovers_cache: list[dict[str, str]] = []
        self._voiceovers_cache_ts: float = 0.0
        self._serial_miss_ts: dict[str, float] = {}

        # In-memory lightweight lookup index for fast merging in _build_site_catalog_items
        self._index_version = -1
        self._idx_by_kp: dict[int, dict[str, Any]] = {}
        self._idx_by_imdb: dict[str, dict[str, Any]] = {}
        self._idx_by_title_year: dict[tuple[str, int], dict[str, Any]] = {}
        self._idx_recent_rows: list[dict[str, Any]] = []
        self._idx_full_summary: list[tuple[Any, ...]] = []

        self.progress: dict[str, Any] = {
            "running": False,
            "mode": "idle",
            "page": 0,
            "last_page": 0,
            "processed": 0,
            "saved": 0,
            "skipped_anime": 0,
            "last_sync_at": self._meta_get("last_sync_at") or "",
            "last_error": self._meta_get("last_error") or "",
        }

    # ------------------------------------------------------------------
    # Properties & lifecycle
    # ------------------------------------------------------------------
    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    @property
    def enabled(self) -> bool:
        return bool(self._enabled)

    @property
    def version(self) -> int:
        return self._version

    def is_sync_running(self) -> bool:
        return self._sync_task is not None and not self._sync_task.done()

    def set_enabled(self, flag: bool) -> bool:
        self._enabled = bool(flag)
        self._meta_set("enabled", "1" if self._enabled else "0")
        self._bump_version()
        return self._enabled

    def toggle_enabled(self) -> bool:
        return self.set_enabled(not self._enabled)

    def _bump_version(self) -> None:
        self._version += 1
        self._index_version = -1
        if callable(self._on_catalog_changed):
            try:
                self._on_catalog_changed()
            except Exception:
                pass

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(total=25, connect=10)
            self._session = aiohttp.ClientSession(timeout=timeout)
        return self._session

    async def close(self) -> None:
        self._stop_flag = True
        if self._sync_task and not self._sync_task.done():
            self._sync_task.cancel()
            try:
                await asyncio.wait_for(self._sync_task, timeout=3.0)
            except Exception:
                pass
        if self._session and not self._session.closed:
            try:
                await self._session.close()
            except Exception:
                pass
        self._session = None

    # ------------------------------------------------------------------
    # SQLite storage (compact, WAL, parameterized)
    # ------------------------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA busy_timeout=10000;")
        return conn

    def _init_db(self) -> None:
        parent = os.path.dirname(os.path.abspath(self.db_path))
        if parent and not os.path.exists(parent):
            os.makedirs(parent, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS vibix_videos (
                    vibix_id INTEGER PRIMARY KEY,
                    media_type TEXT NOT NULL DEFAULT 'movie',
                    kp_id INTEGER,
                    imdb_id TEXT,
                    title TEXT NOT NULL,
                    title_rus TEXT,
                    title_eng TEXT,
                    year INTEGER,
                    quality TEXT,
                    iframe_url TEXT,
                    poster_url TEXT,
                    backdrop_url TEXT,
                    description TEXT,
                    genres_json TEXT,
                    countries_json TEXT,
                    rating_kp REAL,
                    rating_imdb REAL,
                    runtime INTEGER,
                    uploaded_at TEXT,
                    updated_ts INTEGER NOT NULL DEFAULT 0,
                    is_anime INTEGER NOT NULL DEFAULT 0,
                    embed_type TEXT,
                    embed_id TEXT
                );
                """
            )
            # Safe migration for existing vibix_catalog.db files created before embed_code parsing
            existing_cols = {
                str(r["name"])
                for r in conn.execute("PRAGMA table_info(vibix_videos)").fetchall()
            }
            if "embed_type" not in existing_cols:
                conn.execute("ALTER TABLE vibix_videos ADD COLUMN embed_type TEXT;")
            if "embed_id" not in existing_cols:
                conn.execute("ALTER TABLE vibix_videos ADD COLUMN embed_id TEXT;")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_vx_kp ON vibix_videos(kp_id) WHERE kp_id IS NOT NULL;")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_vx_imdb ON vibix_videos(imdb_id) WHERE imdb_id IS NOT NULL AND imdb_id != '';")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_vx_active_ts ON vibix_videos(is_anime, updated_ts DESC, vibix_id DESC);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_vx_title ON vibix_videos(title);")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS vibix_meta (
                    k TEXT PRIMARY KEY,
                    v TEXT
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS vibix_serial_info (
                    cache_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    updated_ts INTEGER NOT NULL DEFAULT 0
                );
                """
            )
            conn.commit()

    def _meta_get(self, key: str) -> str | None:
        try:
            with self._connect() as conn:
                row = conn.execute("SELECT v FROM vibix_meta WHERE k = ?", (key,)).fetchone()
                return str(row["v"]) if row and row["v"] is not None else None
        except Exception:
            return None

    def _meta_set(self, key: str, value: str) -> None:
        try:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO vibix_meta(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v",
                    (key, str(value)),
                )
                conn.commit()
        except Exception as exc:
            logger.warning("Vibix meta write error: %s", exc)

    def _load_anime_category_ids(self) -> set[int]:
        raw = self._meta_get("anime_category_ids")
        if not raw:
            return set()
        try:
            data = json.loads(raw)
            if isinstance(data, list):
                return {int(x) for x in data if str(x).isdigit() and int(x) > 0}
        except Exception:
            pass
        return set()

    def _save_anime_category_ids(self, ids: set[int]) -> None:
        self._anime_category_ids = set(ids)
        self._meta_set("anime_category_ids", json.dumps(sorted(self._anime_category_ids)))

    # ------------------------------------------------------------------
    # HTTP API client (Bearer auth strictly server-side)
    # ------------------------------------------------------------------
    async def _api_get(self, path: str, params: dict[str, Any] | None = None, retries: int = 3) -> tuple[dict[str, Any] | None, int, str]:
        if not self._api_key:
            return None, 0, "API-ключ не задан"
        url = f"{self.api_base}{path}"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Accept": "application/json",
            "User-Agent": "KinoPlus/1.0",
        }
        sess = await self._get_session()
        last_err = ""
        last_status = 0
        for attempt in range(max(1, retries)):
            if self._stop_flag and path.endswith("/links"):
                return None, 0, "Остановлено"
            try:
                async with sess.get(url, headers=headers, params=params) as resp:
                    last_status = resp.status
                    if resp.status == 429:
                        ra_raw = resp.headers.get("Retry-After") or "3"
                        try:
                            wait_s = min(max(float(ra_raw), 1.0), 30.0)
                        except ValueError:
                            wait_s = 3.0
                        await asyncio.sleep(wait_s)
                        last_err = "HTTP 429 (превышен лимит запросов)"
                        continue
                    if resp.status == 404:
                        return None, 404, "Не найдено"
                    if resp.status in (401, 403):
                        return None, resp.status, f"HTTP {resp.status}: проверьте API-ключ или доступ"
                    if resp.status >= 500:
                        last_err = f"HTTP {resp.status}"
                        await asyncio.sleep(min(2.0 * (attempt + 1), 8.0))
                        continue
                    data = await resp.json(content_type=None)
                    if isinstance(data, dict):
                        return data, resp.status, ""
                    return {"data": data}, resp.status, ""
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                last_err = _clean_secret_from_text(str(exc), self._api_key)
                if attempt + 1 < retries:
                    await asyncio.sleep(min(1.5 * (attempt + 1), 6.0))
        return None, last_status, last_err or "Ошибка запроса"

    async def fetch_anime_category_ids(self) -> set[int]:
        data, status, err = await self._api_get("/api/v1/publisher/videos/categories")
        if not data or status != 200:
            if err:
                logger.warning("Vibix categories fetch failed (%s): %s", status, err)
            return set(self._anime_category_ids)
        rows = data.get("data")
        if not isinstance(rows, list):
            return set(self._anime_category_ids)
        found: set[int] = set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            cid = _parse_int(row.get("id"))
            name = str(row.get("name") or row.get("title") or "").strip()
            code = str(row.get("code") or row.get("slug") or "").strip()
            if cid and (_ANIME_RE.search(name) or _ANIME_RE.search(code)):
                found.add(cid)
        if found:
            self._save_anime_category_ids(found)
        return set(self._anime_category_ids)

    # ------------------------------------------------------------------
    # Record normalization & upsert
    # ------------------------------------------------------------------
    def _normalize_video_row(self, raw: dict[str, Any], anime_cat_ids: set[int]) -> dict[str, Any] | None:
        vid = _parse_int(raw.get("id"))
        if not vid:
            return None
        is_anime = 1 if _is_anime_record(raw, anime_cat_ids) else 0
        media_type = _normalize_media_type(raw.get("type"))
        kp_id = _parse_int(raw.get("kp_id") if raw.get("kp_id") is not None else raw.get("kinopoisk_id"))
        imdb_id = _normalize_imdb(raw.get("imdb_id"))
        title_rus = str(raw.get("name_rus") or "").strip() or None
        title_eng = str(raw.get("name_eng") or raw.get("name_original") or "").strip() or None
        title = title_rus or str(raw.get("name") or "").strip() or title_eng or f"Видео #{vid}"
        year = _parse_year(raw.get("year"))
        quality = str(raw.get("quality") or "").strip()[:32] or None
        iframe_url = _sanitize_https_url(raw.get("iframe_url") or raw.get("iframe")) or None
        embed_type, embed_id, _ = _parse_embed_code(raw.get("embed_code"))
        poster_url = _sanitize_https_url(raw.get("poster_url")) or None
        backdrop_url = _sanitize_https_url(raw.get("backdrop_url")) or None
        desc_raw = raw.get("description") or raw.get("description_short") or ""
        description = str(desc_raw).strip()[:2400] or None
        genres = _extract_names(raw.get("genre") or raw.get("genres"))
        countries = _extract_names(raw.get("country") or raw.get("countries"))
        rating_kp = _parse_float(raw.get("kp_rating"))
        rating_imdb = _parse_float(raw.get("imdb_rating"))
        runtime = _parse_int(raw.get("duration"))
        uploaded_at = str(raw.get("uploaded_at") or "").strip() or None
        updated_ts = _parse_iso_ts(uploaded_at) or int(time.time())

        return {
            "vibix_id": vid,
            "media_type": media_type,
            "kp_id": kp_id,
            "imdb_id": imdb_id or None,
            "title": title[:240],
            "title_rus": title_rus[:240] if title_rus else None,
            "title_eng": title_eng[:240] if title_eng else None,
            "year": year,
            "quality": quality,
            "iframe_url": iframe_url,
            "embed_type": embed_type,
            "embed_id": embed_id,
            "poster_url": poster_url,
            "backdrop_url": backdrop_url,
            "description": description,
            "genres_json": json.dumps(genres, ensure_ascii=False) if genres else None,
            "countries_json": json.dumps(countries, ensure_ascii=False) if countries else None,
            "rating_kp": rating_kp,
            "rating_imdb": rating_imdb,
            "runtime": runtime if (runtime and runtime <= 1500) else None,
            "uploaded_at": uploaded_at,
            "updated_ts": updated_ts,
            "is_anime": is_anime,
        }

    def _upsert_rows(self, rows: list[dict[str, Any]]) -> int:
        if not rows:
            return 0
        sql = """
            INSERT INTO vibix_videos (
                vibix_id, media_type, kp_id, imdb_id, title, title_rus, title_eng,
                year, quality, iframe_url, embed_type, embed_id, poster_url, backdrop_url, description,
                genres_json, countries_json, rating_kp, rating_imdb, runtime,
                uploaded_at, updated_ts, is_anime
            ) VALUES (
                :vibix_id, :media_type, :kp_id, :imdb_id, :title, :title_rus, :title_eng,
                :year, :quality, :iframe_url, :embed_type, :embed_id, :poster_url, :backdrop_url, :description,
                :genres_json, :countries_json, :rating_kp, :rating_imdb, :runtime,
                :uploaded_at, :updated_ts, :is_anime
            )
            ON CONFLICT(vibix_id) DO UPDATE SET
                media_type = excluded.media_type,
                kp_id = COALESCE(excluded.kp_id, vibix_videos.kp_id),
                imdb_id = COALESCE(excluded.imdb_id, vibix_videos.imdb_id),
                title = excluded.title,
                title_rus = COALESCE(excluded.title_rus, vibix_videos.title_rus),
                title_eng = COALESCE(excluded.title_eng, vibix_videos.title_eng),
                year = COALESCE(excluded.year, vibix_videos.year),
                quality = COALESCE(excluded.quality, vibix_videos.quality),
                iframe_url = COALESCE(excluded.iframe_url, vibix_videos.iframe_url),
                embed_type = COALESCE(excluded.embed_type, vibix_videos.embed_type),
                embed_id = COALESCE(excluded.embed_id, vibix_videos.embed_id),
                poster_url = COALESCE(excluded.poster_url, vibix_videos.poster_url),
                backdrop_url = COALESCE(excluded.backdrop_url, vibix_videos.backdrop_url),
                description = COALESCE(excluded.description, vibix_videos.description),
                genres_json = COALESCE(excluded.genres_json, vibix_videos.genres_json),
                countries_json = COALESCE(excluded.countries_json, vibix_videos.countries_json),
                rating_kp = COALESCE(excluded.rating_kp, vibix_videos.rating_kp),
                rating_imdb = COALESCE(excluded.rating_imdb, vibix_videos.rating_imdb),
                runtime = COALESCE(excluded.runtime, vibix_videos.runtime),
                uploaded_at = COALESCE(excluded.uploaded_at, vibix_videos.uploaded_at),
                updated_ts = MAX(excluded.updated_ts, vibix_videos.updated_ts),
                is_anime = MAX(excluded.is_anime, vibix_videos.is_anime)
        """
        with self._connect() as conn:
            conn.executemany(sql, rows)
            conn.commit()
        return len(rows)

    # ------------------------------------------------------------------
    # Background catalog sync
    # ------------------------------------------------------------------
    def start_sync(
        self,
        *,
        full: bool = False,
        max_pages: int = DEFAULT_MAX_PAGES,
        notify_cb: Callable[[str], Any] | None = None,
    ) -> tuple[bool, str]:
        if not self._api_key:
            return False, "Не задан VIBIX_API_KEY в .env"
        if self.is_sync_running():
            return False, "Синхронизация уже выполняется"
        self._stop_flag = False
        self._sync_task = asyncio.create_task(
            self.sync_catalog(full=full, max_pages=max_pages, notify_cb=notify_cb)
        )
        return True, "Запущена полная синхронизация каталога" if full else "Запущено обновление новинок"

    def stop_sync(self) -> tuple[bool, str]:
        if not self.is_sync_running():
            return False, "Синхронизация сейчас не запущена"
        self._stop_flag = True
        return True, "Останавливаю синхронизацию..."

    async def sync_catalog(
        self,
        *,
        full: bool = False,
        max_pages: int = DEFAULT_MAX_PAGES,
        page_limit: int = DEFAULT_PAGE_LIMIT,
        notify_cb: Callable[[str], Any] | None = None,
    ) -> dict[str, Any]:
        if not self._api_key:
            self.progress["last_error"] = "Не задан VIBIX_API_KEY"
            return dict(self.progress)

        self._stop_flag = False
        mode = "full" if full else "incremental"
        updated_from = "" if full else (self._meta_get("last_sync_at") or "")
        self.progress.update(
            {
                "running": True,
                "mode": mode,
                "page": 0,
                "last_page": 0,
                "processed": 0,
                "saved": 0,
                "skipped_anime": 0,
                "last_error": "",
            }
        )
        self._meta_set("last_error", "")
        sync_started_iso = _utc_now_iso()

        try:
            anime_cat_ids = await self.fetch_anime_category_ids()
            limit = max(10, min(int(page_limit or DEFAULT_PAGE_LIMIT), 100))
            max_p = max(1, min(int(max_pages or DEFAULT_MAX_PAGES), 5000))
            page = 1
            last_page = 1
            any_saved = False

            while page <= min(last_page, max_p) and not self._stop_flag:
                params: dict[str, Any] = {"page": page, "limit": limit}
                if updated_from:
                    params["updated_from"] = updated_from
                data, status, err = await self._api_get("/api/v1/publisher/videos/links", params=params)
                if not data or status != 200:
                    msg = _clean_secret_from_text(err or f"HTTP {status}", self._api_key)
                    self.progress["last_error"] = msg
                    self._meta_set("last_error", msg)
                    logger.warning("Vibix sync stopped on page %s: %s", page, msg)
                    break

                raw_items = data.get("data")
                if not isinstance(raw_items, list) or not raw_items:
                    break

                meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
                lp_raw = _parse_int(meta.get("last_page"))
                if lp_raw:
                    last_page = lp_raw
                self.progress["page"] = page
                self.progress["last_page"] = last_page

                batch: list[dict[str, Any]] = []
                skipped_anime = 0
                for raw in raw_items:
                    if not isinstance(raw, dict):
                        continue
                    self.progress["processed"] += 1
                    norm = self._normalize_video_row(raw, anime_cat_ids)
                    if not norm:
                        continue
                    if norm["is_anime"]:
                        skipped_anime += 1
                    batch.append(norm)

                self.progress["skipped_anime"] += skipped_anime
                if batch:
                    self._upsert_rows(batch)
                    saved_non_anime = sum(1 for r in batch if not r["is_anime"])
                    self.progress["saved"] += saved_non_anime
                    any_saved = True
                    if page == 1 or page % 5 == 0:
                        self._bump_version()

                page += 1
                await asyncio.sleep(0.25)

            if any_saved:
                self._bump_version()

            if not self._stop_flag and not self.progress["last_error"]:
                self.progress["last_sync_at"] = sync_started_iso
                self._meta_set("last_sync_at", sync_started_iso)

            if notify_cb is not None:
                stats = self.get_stats()
                summary = (
                    f"✅ Синхронизация каталога завершена ({'полная' if full else 'новинки'})\n"
                    f"• Фильмов: <code>{stats['movies']:,}</code> · Сериалов: <code>{stats['serials']:,}</code>\n"
                    f"• Отфильтровано аниме: <code>{stats['anime_filtered']:,}</code>\n"
                    f"• За проход обработано: <code>{self.progress['processed']:,}</code>"
                )
                if self._stop_flag:
                    summary = "⏹ Синхронизация каталога остановлена вручную.\n" + summary
                elif self.progress["last_error"]:
                    summary = f"⚠️ Синхронизация завершилась с ошибкой: {self.progress['last_error']}\n" + summary
                res = notify_cb(summary)
                if asyncio.iscoroutine(res):
                    await res
        except asyncio.CancelledError:
            self._stop_flag = True
            raise
        except Exception as exc:
            err_msg = _clean_secret_from_text(str(exc), self._api_key)
            self.progress["last_error"] = err_msg
            self._meta_set("last_error", err_msg)
            logger.exception("Vibix sync unexpected error")
        finally:
            self.progress["running"] = False
            self.progress["mode"] = "idle"
        return dict(self.progress)

    # ------------------------------------------------------------------
    # Lightweight in-memory index for fast catalog merging
    # ------------------------------------------------------------------
    def _ensure_index(self) -> None:
        if self._index_version == self._version:
            return
        by_kp: dict[int, dict[str, Any]] = {}
        by_imdb: dict[str, dict[str, Any]] = {}
        by_ty: dict[tuple[str, int], dict[str, Any]] = {}
        recent_with_poster: list[dict[str, Any]] = []
        recent_no_poster: list[dict[str, Any]] = []
        full_summary: list[tuple[Any, ...]] = []

        try:
            with self._connect() as conn:
                cur = conn.execute(
                    """
                    SELECT vibix_id, media_type, kp_id, imdb_id, title, title_rus, title_eng,
                           year, quality, iframe_url, embed_type, embed_id, poster_url, backdrop_url, description,
                           genres_json, countries_json, rating_kp, rating_imdb, runtime,
                           uploaded_at, updated_ts
                    FROM vibix_videos
                    WHERE is_anime = 0
                    ORDER BY updated_ts DESC, vibix_id DESC
                    """
                )
                for row in cur:
                    d = dict(row)
                    vid = int(d["vibix_id"])
                    mtype = _normalize_media_type(d.get("media_type"))
                    kp_id_raw = _parse_int(d.get("kp_id"))
                    if kp_id_raw and kp_id_raw not in by_kp:
                        by_kp[kp_id_raw] = d
                    imdb_id = _normalize_imdb(d.get("imdb_id"))
                    if imdb_id and imdb_id not in by_imdb:
                        by_imdb[imdb_id] = d
                    yr = _parse_year(d.get("year"))
                    norm_titles_list: list[str] = []
                    for tk in (d.get("title"), d.get("title_rus"), d.get("title_eng")):
                        nt = _normalize_title(tk)
                        if nt:
                            if nt not in norm_titles_list:
                                norm_titles_list.append(nt)
                            if yr and (nt, yr) not in by_ty:
                                by_ty[(nt, yr)] = d
                    has_poster = bool(_sanitize_https_url(d.get("poster_url")))
                    if has_poster:
                        if len(recent_with_poster) < self.max_site_items:
                            recent_with_poster.append(d)
                    elif len(recent_with_poster) + len(recent_no_poster) < self.max_site_items:
                        recent_no_poster.append(d)

                    genres_tuple: tuple[str, ...] = ()
                    gj = d.get("genres_json")
                    if gj:
                        try:
                            parsed_g = json.loads(gj)
                            if isinstance(parsed_g, list):
                                genres_tuple = tuple(str(x).strip() for x in parsed_g if str(x).strip())
                        except Exception:
                            pass

                    title_disp = str(d.get("title_rus") or d.get("title") or f"Видео #{vid}").strip()
                    slug = _safe_slug(title_disp, vid)
                    ts = int(d.get("updated_ts") or 0)
                    uploaded_at = str(d.get("uploaded_at") or "").strip()
                    if len(uploaded_at) >= 10 and uploaded_at[4:5] == "-":
                        lastmod_iso = uploaded_at[:10]
                    elif ts > 0:
                        lastmod_iso = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
                    else:
                        lastmod_iso = ""

                    full_summary.append((
                        vid,
                        mtype,
                        kp_id_raw,
                        imdb_id,
                        yr,
                        has_poster,
                        tuple(norm_titles_list),
                        genres_tuple,
                        slug,
                        lastmod_iso,
                        ts,
                    ))
        except Exception as exc:
            logger.warning("Vibix index build error: %s", exc)

        recent_rows = (recent_with_poster + recent_no_poster)[: self.max_site_items]
        self._idx_by_kp = by_kp
        self._idx_by_imdb = by_imdb
        self._idx_by_title_year = by_ty
        self._idx_recent_rows = recent_rows
        self._idx_full_summary = full_summary
        self._index_version = self._version

    # ------------------------------------------------------------------
    # Public payload builders (NO API key, neutral naming)
    # ------------------------------------------------------------------
    def _build_alt_player(self, row: dict[str, Any]) -> dict[str, Any]:
        vid = int(row["vibix_id"])
        mtype = _normalize_media_type(row.get("media_type"))
        kp_val = _parse_int(row.get("kp_id"))
        im_val = _normalize_imdb(row.get("imdb_id"))
        e_type = str(row.get("embed_type") or "").strip().lower() or None
        e_id = str(row.get("embed_id") or "").strip() or None
        if e_type and e_id:
            data_type = e_type
            data_id = e_id
        elif kp_val:
            data_type = "kp"
            data_id = str(kp_val)
        elif im_val:
            data_type = "imdb"
            data_id = im_val
        else:
            data_type = "serial" if mtype == "serial" else "movie"
            data_id = str(vid)
        return {
            "provider": "p2",
            "publisher_id": self.publisher_id,
            "data_type": data_type,
            "data_id": data_id,
            "embed_type": e_type,
            "embed_id": e_id,
            "vibix_id": str(vid),
            "iframe_url": _sanitize_https_url(row.get("iframe_url")),
            "quality": str(row.get("quality") or "").strip(),
            "kp_id": kp_val,
            "imdb_id": im_val or None,
        }

    def _row_to_site_item(self, row: dict[str, Any]) -> dict[str, Any]:
        vid = int(row["vibix_id"])
        mtype = _normalize_media_type(row.get("media_type"))
        is_serial = mtype == "serial"
        bot_id = f"vx{vid}"
        title = str(row.get("title_rus") or row.get("title") or f"Видео #{vid}").strip()
        orig_title = str(row.get("title_eng") or "").strip() or None
        if orig_title and orig_title.lower() == title.lower():
            orig_title = None
        genres: list[str] = []
        countries: list[str] = []
        if row.get("genres_json"):
            try:
                parsed_g = json.loads(row["genres_json"])
                if isinstance(parsed_g, list):
                    genres = [str(x) for x in parsed_g if x]
            except Exception:
                pass
        if row.get("countries_json"):
            try:
                parsed_c = json.loads(row["countries_json"])
                if isinstance(parsed_c, list):
                    countries = [str(x) for x in parsed_c if x]
            except Exception:
                pass

        poster = _sanitize_https_url(row.get("poster_url")) or None
        backdrop = _sanitize_https_url(row.get("backdrop_url")) or poster
        updated_at = str(row.get("uploaded_at") or "").strip()
        if not updated_at:
            ts = int(row.get("updated_ts") or 0)
            if ts > 0:
                updated_at = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            else:
                updated_at = _utc_now_iso()

        alt_player = self._build_alt_player(row)
        qual = alt_player["quality"] or None
        return {
            "bot_id": bot_id,
            "source": "ext_catalog",
            "kp_id": _parse_int(row.get("kp_id")),
            "tmdb_id": None,
            "tmdb_type": "tv" if is_serial else "movie",
            "imdb_id": _normalize_imdb(row.get("imdb_id")) or None,
            "code": bot_id,
            "size": None,
            "title": title,
            "original_title": orig_title,
            "year": _parse_year(row.get("year")),
            "type": "Сериал" if is_serial else "Фильм",
            "rating_kp": _parse_float(row.get("rating_kp")),
            "rating_tmdb": None,
            "rating_imdb": _parse_float(row.get("rating_imdb")),
            "rotten_tomatoes": None,
            "metascore": None,
            "age_rating": None,
            "runtime": _parse_int(row.get("runtime")),
            "director": None,
            "tagline": None,
            "countries": countries,
            "poster": poster,
            "backdrop": backdrop,
            "logo": None,
            "trailer_url": None,
            "description": row.get("description") or None,
            "genres": genres,
            "cast": [],
            "collab": None,
            "discussion": None,
            "languages": ["ru"],
            "has_en": False,
            "seo_slug": _safe_slug(title, vid),
            "updated_at": updated_at,
            "alt_player": alt_player,
            "seasons": [
                {
                    "season": 1,
                    "episodes": [
                        {
                            "number": 1,
                            "stream_id": bot_id,
                            "code": bot_id,
                            "size": None,
                            "url": "",
                            "lang": "ru",
                            "title": None,
                            "quality": qual,
                            "source": "ext_catalog",
                            "is_external": True,
                        }
                    ],
                }
            ],
        }

    def _find_match_for_item(self, item: dict[str, Any]) -> dict[str, Any] | None:
        kp_id = _parse_int(item.get("kp_id"))
        if kp_id and kp_id in self._idx_by_kp:
            return self._idx_by_kp[kp_id]
        imdb_id = _normalize_imdb(item.get("imdb_id"))
        if imdb_id and imdb_id in self._idx_by_imdb:
            return self._idx_by_imdb[imdb_id]
        yr = _parse_year(item.get("year"))
        if yr:
            for tk in (item.get("title"), item.get("original_title")):
                nt = _normalize_title(tk)
                if nt and (nt, yr) in self._idx_by_title_year:
                    return self._idx_by_title_year[(nt, yr)]
        return None

    def merge_with_site_items(
        self,
        site_items: list[dict[str, Any]],
        *,
        is_purged_fn: Callable[..., bool] | None = None,
        type_filter: str | None = None,
        bot_id_filter: str | None = None,
        stream_id_filter: str | None = None,
        kp_id_filter: int | None = None,
        imdb_id_filter: str | None = None,
        since_iso: str | None = None,
    ) -> list[dict[str, Any]]:
        """Attach alt_player to matching non-anime Kino+ items & append unmatched Vibix catalog."""
        if not self._enabled:
            return site_items
        self._ensure_index()
        if not self._idx_recent_rows and not self._idx_by_kp and not self._idx_by_imdb:
            return site_items

        matched_vibix_ids: set[int] = set()
        anime_kp_ids: set[int] = set()
        anime_imdb_ids: set[str] = set()
        anime_title_years: set[tuple[str, int]] = set()
        existing_kp_ids: set[int] = set()
        existing_imdb_ids: set[str] = set()
        existing_title_years: set[tuple[str, int]] = set()

        for it in site_items:
            t_low = str(it.get("type") or "").strip().lower()
            src_low = str(it.get("source") or "").strip().lower()
            is_anime_item = (
                t_low == "аниме"
                or src_low in ("aniliberty", "telegram_anime")
                or bool(it.get("al_id"))
            )
            kp = _parse_int(it.get("kp_id"))
            im = _normalize_imdb(it.get("imdb_id"))
            yr = _parse_year(it.get("year"))
            t_keys = [nt for nt in (_normalize_title(it.get("title")), _normalize_title(it.get("original_title"))) if nt]

            if is_anime_item:
                if kp:
                    anime_kp_ids.add(kp)
                if im:
                    anime_imdb_ids.add(im)
                if yr:
                    for nt in t_keys:
                        anime_title_years.add((nt, yr))
                continue

            if kp:
                existing_kp_ids.add(kp)
            if im:
                existing_imdb_ids.add(im)
            if yr:
                for nt in t_keys:
                    existing_title_years.add((nt, yr))

            match_row = self._find_match_for_item(it)
            if match_row:
                vid = int(match_row["vibix_id"])
                matched_vibix_ids.add(vid)
                it["alt_player"] = self._build_alt_player(match_row)

        # If caller explicitly asked for a specific bot_id / stream_id that starts with vx
        specific_vid: int | None = None
        for cand in (bot_id_filter, stream_id_filter):
            if cand and str(cand).lower().startswith("vx"):
                parsed = _parse_int(str(cand)[2:])
                if parsed:
                    specific_vid = parsed
                    break

        if specific_vid is not None:
            row = self._get_row_by_id(specific_vid)
            if row and not row.get("is_anime"):
                if not is_purged_fn or not self._is_purged_row(row, is_purged_fn):
                    site_items.append(self._row_to_site_item(row))
            return site_items

        # If caller filtered by another specific bot_id/stream_id, don't append unrelated catalog
        if bot_id_filter or stream_id_filter:
            return site_items

        tf_low = str(type_filter or "").strip().lower()
        if tf_low == "аниме":
            return site_items

        # If caller filtered by kp_id / imdb_id and existing items didn't match, check local Vibix DB
        if kp_id_filter is not None or imdb_id_filter:
            if not site_items:
                row = None
                if kp_id_filter is not None:
                    row = self._idx_by_kp.get(int(kp_id_filter))
                if not row and imdb_id_filter:
                    row = self._idx_by_imdb.get(_normalize_imdb(imdb_id_filter))
                if row and not self._is_duplicate_of_anime(row, anime_kp_ids, anime_imdb_ids, anime_title_years):
                    if not is_purged_fn or not self._is_purged_row(row, is_purged_fn):
                        item = self._row_to_site_item(row)
                        if not tf_low or item["type"].lower() == tf_low:
                            site_items.append(item)
            return site_items

        # Append unmatched Vibix catalog slice (movies & series, zero anime)
        for row in self._idx_recent_rows:
            vid = int(row["vibix_id"])
            if vid in matched_vibix_ids:
                continue
            kp = _parse_int(row.get("kp_id"))
            im = _normalize_imdb(row.get("imdb_id"))
            yr = _parse_year(row.get("year"))
            if kp and kp in existing_kp_ids:
                continue
            if im and im in existing_imdb_ids:
                continue
            if yr:
                dup_existing = False
                for tk in (row.get("title"), row.get("title_rus"), row.get("title_eng")):
                    nt = _normalize_title(tk)
                    if nt and (nt, yr) in existing_title_years:
                        dup_existing = True
                        break
                if dup_existing:
                    continue
            if self._is_duplicate_of_anime(row, anime_kp_ids, anime_imdb_ids, anime_title_years):
                continue
            if is_purged_fn and self._is_purged_row(row, is_purged_fn):
                continue

            item = self._row_to_site_item(row)
            if tf_low and item["type"].lower() != tf_low:
                continue
            if since_iso and (item.get("updated_at") or "") < since_iso:
                continue
            site_items.append(item)

        return site_items

    @staticmethod
    def _is_duplicate_of_anime(
        row: dict[str, Any],
        anime_kp_ids: set[int],
        anime_imdb_ids: set[str],
        anime_title_years: set[tuple[str, int]],
    ) -> bool:
        kp = _parse_int(row.get("kp_id"))
        if kp and kp in anime_kp_ids:
            return True
        im = _normalize_imdb(row.get("imdb_id"))
        if im and im in anime_imdb_ids:
            return True
        yr = _parse_year(row.get("year"))
        if yr:
            for tk in (row.get("title"), row.get("title_rus"), row.get("title_eng")):
                nt = _normalize_title(tk)
                if nt and (nt, yr) in anime_title_years:
                    return True
        return False

    @staticmethod
    def _is_purged_row(row: dict[str, Any], is_purged_fn: Callable[..., bool]) -> bool:
        vid = int(row["vibix_id"])
        try:
            return bool(
                is_purged_fn(
                    bot_id=f"vx{vid}",
                    kp_id=_parse_int(row.get("kp_id")),
                    imdb_id=_normalize_imdb(row.get("imdb_id")) or None,
                )
            )
        except TypeError:
            try:
                return bool(is_purged_fn(f"vx{vid}"))
            except Exception:
                return False
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Direct lookups & search (covers full DB beyond max_site_items)
    # ------------------------------------------------------------------
    def _get_row_by_id(self, vibix_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM vibix_videos WHERE vibix_id = ?", (int(vibix_id),)).fetchone()
            return dict(row) if row else None

    def get_full_summary(self) -> list[tuple[Any, ...]]:
        """Return compact tuples for ALL non-anime catalog rows (not capped by max_site_items)."""
        if not self._enabled:
            return []
        self._ensure_index()
        return self._idx_full_summary

    def get_items_by_ids(self, vibix_ids: list[int]) -> list[dict[str, Any]]:
        """Batch fetch full site item dicts for specific vibix_ids preserving requested order."""
        if not self._enabled or not vibix_ids:
            return []
        clean_ids: list[int] = []
        seen: set[int] = set()
        for raw in vibix_ids:
            try:
                vid = int(raw)
            except Exception:
                continue
            if vid > 0 and vid not in seen:
                seen.add(vid)
                clean_ids.append(vid)
        if not clean_ids:
            return []
        placeholders = ",".join("?" for _ in clean_ids)
        sql = f"SELECT * FROM vibix_videos WHERE is_anime = 0 AND vibix_id IN ({placeholders})"
        by_id: dict[int, dict[str, Any]] = {}
        with self._connect() as conn:
            for r in conn.execute(sql, clean_ids).fetchall():
                d = dict(r)
                by_id[int(d["vibix_id"])] = self._row_to_site_item(d)
        return [by_id[vid] for vid in clean_ids if vid in by_id]

    def get_item_payload(self, vibix_id: int) -> dict[str, Any] | None:
        if not self._enabled:
            return None
        row = self._get_row_by_id(int(vibix_id))
        if not row or row.get("is_anime"):
            return None
        return self._row_to_site_item(row)

    def search_local(self, query: str, limit: int = 40) -> list[dict[str, Any]]:
        if not self._enabled:
            return []
        q = str(query or "").strip()
        if not q or len(q) > 120:
            return []
        lim = max(1, min(int(limit or 40), 100))
        q_low = q.lower()

        kp_q = _parse_int(q[2:] if q_low.startswith("kp") else q)
        imdb_q = _normalize_imdb(q)

        is_explicit_kp = q_low.startswith("kp") and kp_q is not None
        is_year_only = q.isdigit() and len(q) == 4 and _parse_year(q) is not None

        if imdb_q or is_explicit_kp or (kp_q and q.isdigit() and not is_year_only):
            params: list[Any] = []
            where_parts = ["is_anime = 0"]
            if imdb_q:
                where_parts.append("imdb_id = ?")
                params.append(imdb_q)
            else:
                where_parts.append("kp_id = ?")
                params.append(kp_q)
            sql = f"""
                SELECT * FROM vibix_videos
                WHERE {' AND '.join(where_parts)}
                ORDER BY updated_ts DESC, vibix_id DESC
                LIMIT ?
            """
            params.append(lim)
            with self._connect() as conn:
                rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
            return [self._row_to_site_item(r) for r in rows]

        norm_q = _normalize_title(q)
        if not norm_q:
            return []
        tokens = [t for t in norm_q.split(" ") if t]
        if not tokens:
            return []
        year_q = _parse_year(norm_q) if len(tokens) == 1 and norm_q.isdigit() else None

        self._ensure_index()
        scored: list[tuple[int, int, int, int, int]] = []
        for row_t in self._idx_full_summary:
            vid, _mtype, row_kp, _im, yr, has_poster_b, norm_titles, genres_t, _slug, _lm, ts = row_t
            if year_q is not None:
                if yr == year_q or (kp_q is not None and row_kp == kp_q):
                    scored.append((2 if row_kp == kp_q else 1, 1 if has_poster_b else 0, int(yr or 0), int(ts or 0), int(vid)))
                continue

            best_rank = 0
            for nt in norm_titles:
                if nt == norm_q:
                    best_rank = 4
                    break
                if nt.startswith(norm_q):
                    best_rank = max(best_rank, 3)
                elif norm_q in nt:
                    best_rank = max(best_rank, 2)
                elif all(tok in nt for tok in tokens):
                    best_rank = max(best_rank, 1)

            if best_rank == 0 and len(tokens) > 1:
                hay_parts = list(norm_titles)
                if yr:
                    hay_parts.append(str(yr))
                if genres_t:
                    hay_parts.extend(_normalize_title(g) for g in genres_t)
                hay = " ".join(p for p in hay_parts if p)
                if all(tok in hay for tok in tokens):
                    best_rank = 1

            if best_rank > 0:
                scored.append((best_rank, 1 if has_poster_b else 0, int(yr or 0), int(ts or 0), int(vid)))

        if not scored:
            return []
        scored.sort(key=lambda x: (-x[0], -x[1], -x[2], -x[3]))
        top_ids = [x[4] for x in scored[:lim]]
        return self.get_items_by_ids(top_ids)

    def lookup_local_by_ids(self, *, kp_id: int | None = None, imdb_id: str | None = None) -> dict[str, Any] | None:
        if not self._enabled:
            return None
        kp_val = _parse_int(kp_id)
        im_val = _normalize_imdb(imdb_id)
        with self._connect() as conn:
            if kp_val:
                row = conn.execute(
                    "SELECT * FROM vibix_videos WHERE kp_id = ? AND is_anime = 0 LIMIT 1",
                    (kp_val,),
                ).fetchone()
                if row:
                    return dict(row)
            if im_val:
                row = conn.execute(
                    "SELECT * FROM vibix_videos WHERE imdb_id = ? AND is_anime = 0 LIMIT 1",
                    (im_val,),
                ).fetchone()
                if row:
                    return dict(row)
        return None

    async def resolve_by_ids(self, *, kp_id: int | None = None, imdb_id: str | None = None, allow_live: bool = True) -> dict[str, Any] | None:
        """Resolve alt_player for a title by kp_id/imdb_id (SQLite first, cached live API fallback)."""
        if not self._enabled:
            return None
        kp_val = _parse_int(kp_id)
        im_val = _normalize_imdb(imdb_id)
        if not kp_val and not im_val:
            return None

        local_row = self.lookup_local_by_ids(kp_id=kp_val, imdb_id=im_val)
        has_ready_embed = bool(
            local_row
            and (
                _sanitize_https_url(local_row.get("iframe_url"))
                or (local_row.get("embed_type") and local_row.get("embed_id"))
            )
        )
        if has_ready_embed:
            return self._build_alt_player(local_row)

        if not allow_live or not self._api_key:
            return self._build_alt_player(local_row) if local_row else None

        cache_key = f"kp:{kp_val}" if kp_val else f"im:{im_val}"
        now = time.monotonic()
        miss_ts = self._resolve_miss_ts.get(cache_key, 0.0)
        if miss_ts and (now - miss_ts) < MISS_CACHE_TTL_SEC:
            return None
        last_try = self._resolve_last_api_ts.get(cache_key, 0.0)
        if last_try and (now - last_try) < RESOLVE_CACHE_TTL_SEC:
            return None
        self._resolve_last_api_ts[cache_key] = now

        path = f"/api/v1/publisher/videos/kp/{kp_val}" if kp_val else f"/api/v1/publisher/videos/imdb/{im_val}"
        data, status, _ = await self._api_get(path, retries=2)
        if not data or status != 200:
            self._resolve_miss_ts[cache_key] = now
            return None

        raw_obj = data.get("data") if isinstance(data.get("data"), dict) else data
        if not isinstance(raw_obj, dict) or not _parse_int(raw_obj.get("id")):
            self._resolve_miss_ts[cache_key] = now
            return None

        norm = self._normalize_video_row(raw_obj, self._anime_category_ids)
        if not norm or norm["is_anime"]:
            self._resolve_miss_ts[cache_key] = now
            return None

        title_vos = _parse_voiceovers_payload(raw_obj.get("voiceovers"))
        if title_vos:
            self._serial_cache_set(f"vo:{cache_key}", {"voiceovers": title_vos})

        self._upsert_rows([norm])
        self._bump_version()
        return self._build_alt_player(norm)

    # ------------------------------------------------------------------
    # Voiceovers & serial seasons/episodes metadata (cached, safe JSON)
    # ------------------------------------------------------------------
    async def get_voiceovers(self, *, allow_live: bool = True) -> list[dict[str, str]]:
        """Fetch and cache Vibix voiceovers list [{id, name}, ...] for 12 hours."""
        now = time.time()
        if self._voiceovers_cache and (now - self._voiceovers_cache_ts) < VOICEOVERS_CACHE_TTL_SEC:
            return list(self._voiceovers_cache)

        raw_json = self._meta_get("voiceovers_json")
        raw_ts_s = self._meta_get("voiceovers_ts")
        raw_ts = float(raw_ts_s) if raw_ts_s and raw_ts_s.replace(".", "", 1).isdigit() else 0.0
        if raw_json:
            try:
                parsed = json.loads(raw_json)
                if isinstance(parsed, list) and parsed:
                    self._voiceovers_cache = parsed
                    self._voiceovers_cache_ts = raw_ts
                    if (now - raw_ts) < VOICEOVERS_CACHE_TTL_SEC:
                        return list(parsed)
            except Exception:
                pass

        if not allow_live or not self._api_key or not self._enabled:
            return list(self._voiceovers_cache)

        data, status, err = await self._api_get("/api/v1/publisher/videos/voiceovers", retries=2)
        if not data or status != 200:
            if err:
                logger.warning("Vibix voiceovers fetch failed (%s): %s", status, err)
            return list(self._voiceovers_cache)

        items = _parse_voiceovers_payload(data)
        if items:
            self._voiceovers_cache = items
            self._voiceovers_cache_ts = now
            self._meta_set("voiceovers_json", json.dumps(items, ensure_ascii=False))
            self._meta_set("voiceovers_ts", str(int(now)))
        return list(self._voiceovers_cache)

    def _serial_cache_get(self, cache_key: str) -> tuple[dict[str, Any] | None, int]:
        try:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT payload_json, updated_ts FROM vibix_serial_info WHERE cache_key = ?",
                    (cache_key,),
                ).fetchone()
                if not row:
                    return None, 0
                payload = json.loads(row["payload_json"])
                if isinstance(payload, dict):
                    return payload, int(row["updated_ts"] or 0)
        except Exception:
            pass
        return None, 0

    def _serial_cache_set(self, cache_key: str, payload: dict[str, Any]) -> None:
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO vibix_serial_info(cache_key, payload_json, updated_ts)
                    VALUES(?, ?, ?)
                    ON CONFLICT(cache_key) DO UPDATE SET
                        payload_json = excluded.payload_json,
                        updated_ts = excluded.updated_ts
                    """,
                    (cache_key, json.dumps(payload, ensure_ascii=False), int(time.time())),
                )
                conn.commit()
        except Exception as exc:
            logger.warning("Vibix serial info cache write error: %s", exc)

    async def get_serial_info(
        self,
        *,
        kp_id: int | None = None,
        imdb_id: str | None = None,
        allow_live: bool = True,
    ) -> dict[str, Any]:
        """Fetch and cache seasons/episodes structure from Vibix /api/v1/serials/{kp|imdb}/{id}."""
        if not self._enabled:
            return {"seasons": [], "voiceover_ids": []}
        kp_val = _parse_int(kp_id)
        im_val = _normalize_imdb(imdb_id)
        if not kp_val and not im_val:
            return {"seasons": [], "voiceover_ids": []}

        cache_key = f"kp:{kp_val}" if kp_val else f"im:{im_val}"
        cached, cached_ts = self._serial_cache_get(cache_key)
        now = time.time()
        if cached is not None and (now - cached_ts) < SERIAL_INFO_CACHE_TTL_SEC:
            return cached

        if not allow_live or not self._api_key:
            return cached if cached is not None else {"seasons": [], "voiceover_ids": []}

        miss_ts = self._serial_miss_ts.get(cache_key, 0.0)
        if miss_ts and (time.monotonic() - miss_ts) < SERIAL_MISS_CACHE_TTL_SEC:
            return cached if cached is not None else {"seasons": [], "voiceover_ids": []}

        paths: list[str] = []
        if kp_val:
            paths.append(f"/api/v1/serials/kp/{kp_val}")
        if im_val:
            paths.append(f"/api/v1/serials/imdb/{im_val}")

        seasons: list[dict[str, Any]] = []
        vo_ids: list[str] = []
        for path in paths:
            data, status, _ = await self._api_get(path, retries=2)
            if not data or status != 200:
                continue
            seasons, vo_ids = _parse_serial_seasons_payload(data)
            if seasons or vo_ids:
                break

        if not seasons and not vo_ids:
            self._serial_miss_ts[cache_key] = time.monotonic()
            return cached if cached is not None else {"seasons": [], "voiceover_ids": []}

        payload = {"seasons": seasons, "voiceover_ids": vo_ids}
        self._serial_cache_set(cache_key, payload)
        return payload

    async def get_title_voiceovers(
        self,
        *,
        kp_id: int | None = None,
        imdb_id: str | None = None,
        allow_live: bool = True,
    ) -> list[dict[str, str]]:
        """Fetch and cache exact voiceovers for one title from /videos/{kp|imdb}/{id}."""
        if not self._enabled:
            return []
        kp_val = _parse_int(kp_id)
        im_val = _normalize_imdb(imdb_id)
        if not kp_val and not im_val:
            return []
        cache_key = f"vo:kp:{kp_val}" if kp_val else f"vo:im:{im_val}"
        cached, cached_ts = self._serial_cache_get(cache_key)
        now = time.time()
        if cached is not None and (now - cached_ts) < SERIAL_INFO_CACHE_TTL_SEC:
            vos = cached.get("voiceovers")
            return list(vos) if isinstance(vos, list) else []

        if not allow_live or not self._api_key:
            vos = cached.get("voiceovers") if cached else None
            return list(vos) if isinstance(vos, list) else []

        miss_ts = self._serial_miss_ts.get(cache_key, 0.0)
        if miss_ts and (time.monotonic() - miss_ts) < SERIAL_MISS_CACHE_TTL_SEC:
            vos = cached.get("voiceovers") if cached else None
            return list(vos) if isinstance(vos, list) else []

        path = f"/api/v1/publisher/videos/kp/{kp_val}" if kp_val else f"/api/v1/publisher/videos/imdb/{im_val}"
        data, status, _ = await self._api_get(path, retries=2)
        if not data or status != 200:
            self._serial_miss_ts[cache_key] = time.monotonic()
            vos = cached.get("voiceovers") if cached else None
            return list(vos) if isinstance(vos, list) else []

        raw_obj = data.get("data") if isinstance(data.get("data"), dict) else data
        if isinstance(raw_obj, dict) and _parse_int(raw_obj.get("id")):
            norm = self._normalize_video_row(raw_obj, self._anime_category_ids)
            if norm and not norm["is_anime"]:
                self._upsert_rows([norm])
                self._bump_version()
            vos = _parse_voiceovers_payload(raw_obj.get("voiceovers"))
            if vos:
                self._serial_cache_set(cache_key, {"voiceovers": vos})
                return vos

        self._serial_miss_ts[cache_key] = time.monotonic()
        return []

    async def get_ext_meta(
        self,
        *,
        kp_id: int | None = None,
        imdb_id: str | None = None,
        media_type: str | None = None,
        allow_live: bool = True,
    ) -> dict[str, Any]:
        """Return safe public metadata (seasons, episodes, voiceovers) for Player 2 controls."""
        if not self._enabled:
            return {"found": False, "seasons": [], "voiceovers": [], "voiceovers_filtered": False}

        kp_val = _parse_int(kp_id)
        im_val = _normalize_imdb(imdb_id)
        local_row = self.lookup_local_by_ids(kp_id=kp_val, imdb_id=im_val) if (kp_val or im_val) else None
        if not kp_val and local_row:
            kp_val = _parse_int(local_row.get("kp_id"))
        if not im_val and local_row:
            im_val = _normalize_imdb(local_row.get("imdb_id"))

        mt = _normalize_media_type(media_type or (local_row.get("media_type") if local_row else None))

        title_vos: list[dict[str, str]] = []
        seasons: list[dict[str, Any]] = []
        vo_ids: list[str] = []

        if kp_val or im_val:
            title_vos = await self.get_title_voiceovers(kp_id=kp_val, imdb_id=im_val, allow_live=allow_live)
        if mt == "serial" and (kp_val or im_val):
            s_info = await self.get_serial_info(kp_id=kp_val, imdb_id=im_val, allow_live=allow_live)
            seasons = s_info.get("seasons") or []
            vo_ids = s_info.get("voiceover_ids") or []

        vo_out: list[dict[str, str]] = []
        vo_filtered = False
        if title_vos:
            vo_out = title_vos
            vo_filtered = True
        else:
            all_vo = await self.get_voiceovers(allow_live=allow_live)
            vo_out = all_vo
            if vo_ids and all_vo:
                id_set = {str(x) for x in vo_ids}
                filtered = [v for v in all_vo if str(v.get("id")) in id_set]
                if filtered:
                    vo_out = filtered
                    vo_filtered = True

        found = bool(seasons or vo_out)
        return {
            "found": found,
            "seasons": seasons,
            "voiceovers": vo_out,
            "voiceovers_filtered": vo_filtered,
        }

    # ------------------------------------------------------------------
    # Stats & Telegram admin panel formatting
    # ------------------------------------------------------------------
    def get_stats(self) -> dict[str, Any]:
        movies = 0
        serials = 0
        anime_filtered = 0
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT media_type, is_anime, COUNT(*) AS cnt FROM vibix_videos GROUP BY media_type, is_anime"
                ).fetchall()
                for r in rows:
                    cnt = int(r["cnt"] or 0)
                    if int(r["is_anime"] or 0) == 1:
                        anime_filtered += cnt
                    elif str(r["media_type"] or "") == "serial":
                        serials += cnt
                    else:
                        movies += cnt
        except Exception:
            pass

        db_size_mb = 0.0
        try:
            if os.path.exists(self.db_path):
                db_size_mb = round(os.path.getsize(self.db_path) / (1024 * 1024), 2)
        except Exception:
            pass

        return {
            "enabled": self._enabled,
            "configured": self.is_configured,
            "publisher_id": self.publisher_id,
            "movies": movies,
            "serials": serials,
            "total": movies + serials,
            "anime_filtered": anime_filtered,
            "anime_categories": sorted(self._anime_category_ids),
            "db_size_mb": db_size_mb,
            "max_site_items": self.max_site_items,
            "running": self.is_sync_running(),
            "progress": dict(self.progress),
        }

    def format_panel_text(self) -> str:
        st = self.get_stats()
        prog = st["progress"]
        status_lbl = "🟢 Включён" if st["enabled"] else "⚪️ Выключен"
        if st["running"]:
            p_mode = "Полная" if prog.get("mode") == "full" else "Новинки"
            sync_lbl = f"🔄 {p_mode}: стр. {prog.get('page', 0)}/{prog.get('last_page', '?')} (+{prog.get('saved', 0)})"
        else:
            sync_lbl = "Ожидание"
        key_lbl = "задан" if st["configured"] else "НЕ задан (добавьте VIBIX_API_KEY в .env)"
        last_sync = prog.get("last_sync_at") or "ещё не запускалась"
        err_line = f"\n• Ошибка: <code>{prog['last_error']}</code>" if prog.get("last_error") else ""
        cats_lbl = ", ".join(str(x) for x in st["anime_categories"]) if st["anime_categories"] else "авто"
        return (
            f"🎬 <b>Vibix — Дополнительный каталог и Плеер 2</b>\n"
            f"<i>В интерфейсе сайта название не показывается («Плеер 1» / «Плеер 2»).</i>\n\n"
            f"• Состояние: <b>{status_lbl}</b>\n"
            f"• API-ключ: <code>{key_lbl}</code>\n"
            f"• Publisher ID: <code>{st['publisher_id']}</code>\n"
            f"• Синхронизация: <b>{sync_lbl}</b>\n"
            f"• Фильмов: <code>{st['movies']:,}</code> · Сериалов: <code>{st['serials']:,}</code> (всего: <code>{st['total']:,}</code>)\n"
            f"• Скрыто аниме: <code>{st['anime_filtered']:,}</code> (категории: <code>{cats_lbl}</code>)\n"
            f"• На основном сайте: <b>все <code>{st['total']:,}</code></b> (архив /old: <code>{st['max_site_items']:,}</code>)\n"
            f"• База на диске: <code>{st['db_size_mb']} MB</code>\n"
            f"• Посл. обновление: <code>{last_sync}</code>{err_line}"
        )
