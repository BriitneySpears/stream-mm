"""
Kino+ Metadata Vault — Full Movie & Series Metadata Harvester, Live Lookup & Chunked Exporter.

Key design goals:
- Zero extra pip dependencies (stdlib sqlite3/gzip/csv/json + aiohttp).
- Uses the already configured TMDB_API_KEY (supports both v3 API key and v4 Bearer token).
- Attaches a permanent sequential Kino+ Metadata ID (`kino_id`) in `KN000000` format:
    * e.g. KN000001, KN000002, ... (stored permanently in `kino_id_map`, never pruned)
  plus `site_id` (existing Kino+ streaming code if available on the site), `imdb_id`, and `kp_id`.
- Zero VPS disk bloat: harvests in configurable chunks (default 50,000), compresses each chunk
  to `.jsonl.gz` + Supabase-ready `.csv.gz`, uploads straight to Telegram (via user_client up
  to ~1.9 GB or bot_client if <48 MB), records the batch manifest, and immediately deletes the
  temporary local files.
- Keeps a small capped SQLite cache (`metadata_cache.db`) for instant /metadata browsing & search.
"""

from __future__ import annotations

import asyncio
import csv
import gzip
import hashlib
import io
import json
import logging
import os
import re
import sqlite3
import tempfile
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import aiohttp

logger = logging.getLogger("metadata_vault")

TMDB_API_BASE = "https://api.themoviedb.org/3"
TMDB_IMG_BASE = "https://image.tmdb.org/t/p"
TMDB_EXPORTS_BASE = "https://files.tmdb.org/p/exports"
IMDB_DATASETS_BASE = "https://datasets.imdbws.com"

VALID_SOURCE_MODES = ("tmdb_popular", "imdb_top", "site_only")
VALID_CHUNK_SIZES = (10000, 25000, 50000, 100000)

SOURCE_MODE_LABELS = {
    "tmdb_popular": "TMDB (вся база по популярности)",
    "imdb_top": "IMDb Top (по голосам IMDb)",
    "site_only": "Только наш каталог Kino+",
}

CSV_COLUMNS = [
    "kino_id",
    "site_id",
    "media_type",
    "tmdb_id",
    "imdb_id",
    "kp_id",
    "title_ru",
    "title_en",
    "original_title",
    "tagline_ru",
    "overview_ru",
    "overview_en",
    "release_date",
    "year",
    "runtime",
    "status",
    "age_rating",
    "rating_tmdb",
    "votes_tmdb",
    "rating_imdb",
    "votes_imdb",
    "popularity",
    "poster_url",
    "backdrop_url",
    "logo_url",
    "trailer_url",
    "genres",
    "countries",
    "languages",
    "production_companies",
    "cast_json",
    "crew_json",
    "keywords",
    "seasons_summary",
    "imdb_url",
    "tmdb_url",
    "updated_at",
]

BOT_UPLOAD_SAFE_LIMIT = 47 * 1024 * 1024
USER_UPLOAD_SAFE_LIMIT = 1900 * 1024 * 1024

KINO_ID_RE = re.compile(r"^KN(\d+)$", re.IGNORECASE)
IMDB_ID_RE = re.compile(r"^(tt\d{5,12})$", re.IGNORECASE)
TMDB_TYPED_RE = re.compile(r"^(?:tmdb[:_\-\s]*)?(movie|tv)[:_\-\s]+(\d+)$", re.IGNORECASE)
TMDB_PLAIN_RE = re.compile(r"^tmdb[:_\-\s]*(\d+)$", re.IGNORECASE)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def format_kino_id(seq: int) -> str:
    return f"KN{int(seq):06d}"


def parse_metadata_identifier(raw: str) -> tuple[str | None, str, int | str]:
    """
    Parse any supported metadata lookup identifier.
    Returns (media_type_hint, kind, value) where kind is:
      'kino_id' | 'tmdb' | 'imdb' | 'site' | 'unknown'
    """
    s = str(raw or "").strip()
    if not s:
        return None, "unknown", ""
    m = KINO_ID_RE.match(s)
    if m:
        return None, "kino_id", format_kino_id(int(m.group(1)))
    m = IMDB_ID_RE.match(s)
    if m:
        return None, "imdb", m.group(1).lower()
    m = TMDB_TYPED_RE.match(s)
    if m:
        return m.group(1).lower(), "tmdb", int(m.group(2))
    m = TMDB_PLAIN_RE.match(s)
    if m:
        return None, "tmdb", int(m.group(1))
    if re.fullmatch(r"\d{1,10}", s):
        return None, "tmdb", int(s)
    return None, "site", s


def _safe_year(date_str: Any) -> int | None:
    if not date_str or not isinstance(date_str, str):
        return None
    m = re.match(r"^(\d{4})", date_str.strip())
    if not m:
        return None
    try:
        y = int(m.group(1))
        return y if 1870 <= y <= 2035 else None
    except Exception:
        return None


def _pick_image_url(path: str | None, size: str) -> str:
    p = str(path or "").strip()
    if not p:
        return ""
    if p.startswith("http://") or p.startswith("https://"):
        return p
    if not p.startswith("/"):
        p = "/" + p
    return f"{TMDB_IMG_BASE}/{size}{p}"


def _extract_trailer_url(videos_obj: Any) -> str:
    if not isinstance(videos_obj, dict):
        return ""
    results = videos_obj.get("results")
    if not isinstance(results, list):
        return ""
    best_url = ""
    best_score = -1
    for v in results:
        if not isinstance(v, dict):
            continue
        site = str(v.get("site") or "").lower()
        key = str(v.get("key") or "").strip()
        if site != "youtube" or not key:
            continue
        vtype = str(v.get("type") or "").lower()
        lang = str(v.get("iso_639_1") or "").lower()
        score = 0
        if vtype == "trailer":
            score += 40
        elif vtype == "teaser":
            score += 20
        if v.get("official"):
            score += 15
        if lang == "ru":
            score += 30
        elif lang == "en":
            score += 10
        if score > best_score:
            best_score = score
            best_url = f"https://www.youtube.com/watch?v={key}"
    return best_url


def _extract_logo_url(images_obj: Any) -> str:
    if not isinstance(images_obj, dict):
        return ""
    logos = images_obj.get("logos")
    if not isinstance(logos, list):
        return ""
    best_path = ""
    best_score = -1.0
    for lg in logos:
        if not isinstance(lg, dict):
            continue
        fp = str(lg.get("file_path") or "").strip()
        if not fp or fp.lower().endswith(".svg"):
            continue
        lang = str(lg.get("iso_639_1") or "").lower()
        score = float(lg.get("vote_average") or 0.0)
        if lang == "ru":
            score += 40.0
        elif lang == "en":
            score += 20.0
        elif not lang:
            score += 5.0
        if score > best_score:
            best_score = score
            best_path = fp
    return _pick_image_url(best_path, "w500")


def _extract_age_rating(raw: dict[str, Any], media_type: str) -> str:
    if media_type == "movie":
        rel = raw.get("release_dates")
        rows = rel.get("results") if isinstance(rel, dict) else None
        if isinstance(rows, list):
            for pref_cc in ("RU", "US"):
                for entry in rows:
                    if not isinstance(entry, dict) or entry.get("iso_3166_1") != pref_cc:
                        continue
                    for d in entry.get("release_dates") or []:
                        cert = str((d or {}).get("certification") or "").strip()
                        if cert:
                            return cert
    else:
        cr = raw.get("content_ratings")
        rows = cr.get("results") if isinstance(cr, dict) else None
        if isinstance(rows, list):
            for pref_cc in ("RU", "US"):
                for entry in rows:
                    if isinstance(entry, dict) and entry.get("iso_3166_1") == pref_cc:
                        cert = str(entry.get("rating") or "").strip()
                        if cert:
                            return cert
    return ""


def _extract_english_translation(raw: dict[str, Any], media_type: str) -> tuple[str, str]:
    tr = raw.get("translations")
    rows = tr.get("translations") if isinstance(tr, dict) else None
    en_title = ""
    en_overview = ""
    if isinstance(rows, list):
        for entry in rows:
            if not isinstance(entry, dict):
                continue
            if str(entry.get("iso_639_1") or "").lower() == "en":
                data = entry.get("data") if isinstance(entry.get("data"), dict) else {}
                en_title = str(data.get("title") or data.get("name") or "").strip()
                en_overview = str(data.get("overview") or "").strip()
                if en_title or en_overview:
                    break
    if not en_title:
        orig_lang = str(raw.get("original_language") or "").lower()
        orig_t = str(raw.get("original_title") or raw.get("original_name") or "").strip()
        if orig_lang == "en" and orig_t:
            en_title = orig_t
    return en_title, en_overview


def _format_bytes(num_bytes: int) -> str:
    n = float(max(0, int(num_bytes or 0)))
    for unit in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if n < 1024.0 or unit == "ТБ":
            return f"{n:.1f} {unit}" if unit != "Б" else f"{int(n)} Б"
        n /= 1024.0
    return f"{n:.1f} ТБ"


def record_to_csv_row(rec: dict[str, Any]) -> dict[str, Any]:
    """Flatten a full metadata dict into a Supabase/PostgreSQL-ready CSV row."""
    row: dict[str, Any] = {}
    for col in CSV_COLUMNS:
        if col == "cast_json":
            val = rec.get("cast") or []
            row[col] = json.dumps(val, ensure_ascii=False, separators=(",", ":"))
        elif col == "crew_json":
            val = rec.get("crew") or {}
            row[col] = json.dumps(val, ensure_ascii=False, separators=(",", ":"))
        elif col in ("genres", "countries", "languages", "production_companies", "keywords", "seasons_summary"):
            val = rec.get(col) or []
            row[col] = json.dumps(val, ensure_ascii=False, separators=(",", ":"))
        else:
            val = rec.get(col)
            row[col] = "" if val is None else val
    return row


def build_csv_text(records: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for rec in records:
        writer.writerow(record_to_csv_row(rec))
    return buf.getvalue()


class MetadataVault:
    def __init__(
        self,
        *,
        tmdb_api_key: str,
        state_file: str = "metadata_vault_state.json",
        cache_db_file: str = "metadata_cache.db",
        work_dir: str = "metadata_tmp",
        schema_sql_path: str = "metadata_supabase.sql",
        max_cache_rows: int = 25000,
        site_lookup_cb: Callable[[int | None, str | None, str], dict[str, Any] | None] | None = None,
        site_catalog_iter_cb: Callable[[], list[dict[str, Any]]] | None = None,
    ) -> None:
        self.tmdb_api_key = (tmdb_api_key or "").strip()
        self._is_bearer = len(self.tmdb_api_key) > 40 or "." in self.tmdb_api_key
        self.state_file = state_file
        self.cache_db_file = cache_db_file
        self.work_dir = work_dir
        self.schema_sql_path = schema_sql_path
        self.max_cache_rows = max_cache_rows
        self._site_lookup_cb = site_lookup_cb
        self._site_catalog_iter_cb = site_catalog_iter_cb

        os.makedirs(self.work_dir, exist_ok=True)
        self._queue_db_file = os.path.join(self.work_dir, "queue.db")

        self.state: dict[str, Any] = self._default_state()
        self._load_state()
        self._init_cache_db()

        self._session: aiohttp.ClientSession | None = None
        self._task: asyncio.Task | None = None
        self._stop_event = asyncio.Event()
        self._pause_event = asyncio.Event()
        self._pause_event.set()
        self._flush_requested = False
        self._rate_limit_until = 0.0
        self._active_speed_rps = 0.0
        self._current_chunk_count = 0
        self._current_chunk_path_jsonl: str | None = None
        self._current_chunk_path_csv: str | None = None
        self._current_chunk_started_at = ""
        self._current_stage = "idle"
        self._last_notice = ""
        self._lock = asyncio.Lock()

    def _default_state(self) -> dict[str, Any]:
        return {
            "source_mode": "tmdb_popular",
            "chunk_size": 50000,
            "concurrency": 5,
            "min_imdb_votes": 100,
            "export_csv": True,
            "queue_ready": False,
            "queue_source": "",
            "queue_total": 0,
            "cursor": 0,
            "harvested_total": 0,
            "failed_total": 0,
            "batches_sent": 0,
            "total_uploaded_bytes": 0,
            "next_part_number": 1,
            "target_chat_id": None,
            "last_error": "",
            "started_at": "",
            "updated_at": "",
            "batches": [],
        }

    @property
    def is_configured(self) -> bool:
        return bool(self.tmdb_api_key)

    def set_api_key(self, api_key: str) -> None:
        self.tmdb_api_key = (api_key or "").strip()
        self._is_bearer = len(self.tmdb_api_key) > 40 or "." in self.tmdb_api_key

    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    def is_paused(self) -> bool:
        return self.is_running() and not self._pause_event.is_set()

    # ------------------------------------------------------------------
    # State Persistence
    # ------------------------------------------------------------------
    def _load_state(self) -> None:
        try:
            if not os.path.exists(self.state_file):
                return
            with open(self.state_file, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                merged = self._default_state()
                merged.update(raw)
                if merged.get("source_mode") not in VALID_SOURCE_MODES:
                    merged["source_mode"] = "tmdb_popular"
                if int(merged.get("chunk_size") or 0) not in VALID_CHUNK_SIZES:
                    merged["chunk_size"] = 50000
                if not isinstance(merged.get("batches"), list):
                    merged["batches"] = []
                self.state = merged
        except Exception as e:
            logger.warning(f"Failed to load metadata_vault_state.json: {e}")

    def save_state(self) -> None:
        try:
            self.state["updated_at"] = _utc_now_iso()
            tmp = f"{self.state_file}.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.state, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.state_file)
        except Exception as e:
            logger.warning(f"Failed to save metadata_vault_state.json: {e}")

    # ------------------------------------------------------------------
    # Compact Capped SQLite Cache (for fast /metadata page browsing)
    # ------------------------------------------------------------------
    def _init_cache_db(self) -> None:
        conn = sqlite3.connect(self.cache_db_file)
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS metadata_cache (
                    kino_id TEXT PRIMARY KEY,
                    site_id TEXT,
                    media_type TEXT NOT NULL,
                    tmdb_id INTEGER NOT NULL,
                    imdb_id TEXT,
                    kp_id INTEGER,
                    title_ru TEXT NOT NULL DEFAULT '',
                    title_en TEXT NOT NULL DEFAULT '',
                    original_title TEXT NOT NULL DEFAULT '',
                    year INTEGER,
                    rating_tmdb REAL,
                    rating_imdb REAL,
                    popularity REAL NOT NULL DEFAULT 0,
                    poster_url TEXT NOT NULL DEFAULT '',
                    payload_json TEXT NOT NULL,
                    updated_ts REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS kino_id_map (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    media_type TEXT NOT NULL,
                    tmdb_id INTEGER NOT NULL,
                    kino_id TEXT UNIQUE,
                    UNIQUE (media_type, tmdb_id)
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_mc_imdb ON metadata_cache (imdb_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_mc_site ON metadata_cache (site_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_mc_pop ON metadata_cache (popularity DESC)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_mc_ts ON metadata_cache (updated_ts DESC)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_kim_kino_id ON kino_id_map (kino_id)")
            conn.commit()
        finally:
            conn.close()

    def get_or_assign_kino_id(self, media_type: str, tmdb_id: int) -> str:
        """Return the permanent KN000000-format ID for (media_type, tmdb_id), creating it if missing."""
        mtype = "tv" if str(media_type).lower() == "tv" else "movie"
        tid = int(tmdb_id)
        conn = sqlite3.connect(self.cache_db_file)
        try:
            row = conn.execute(
                "SELECT kino_id FROM kino_id_map WHERE media_type = ? AND tmdb_id = ?",
                (mtype, tid),
            ).fetchone()
            if row and row[0]:
                return str(row[0])
            cur = conn.execute(
                "INSERT INTO kino_id_map (media_type, tmdb_id) VALUES (?, ?)",
                (mtype, tid),
            )
            seq = int(cur.lastrowid)
            kid = format_kino_id(seq)
            conn.execute("UPDATE kino_id_map SET kino_id = ? WHERE seq = ?", (kid, seq))
            conn.commit()
            return kid
        finally:
            conn.close()

    def lookup_kino_id(self, media_type: str, tmdb_id: int) -> str | None:
        mtype = "tv" if str(media_type).lower() == "tv" else "movie"
        tid = int(tmdb_id)
        conn = sqlite3.connect(self.cache_db_file)
        try:
            row = conn.execute(
                "SELECT kino_id FROM kino_id_map WHERE media_type = ? AND tmdb_id = ?",
                (mtype, tid),
            ).fetchone()
            return str(row[0]) if row and row[0] else None
        finally:
            conn.close()

    def resolve_kino_id(self, kino_id: str) -> tuple[str, int] | None:
        kid = str(kino_id or "").strip().upper()
        if not kid:
            return None
        conn = sqlite3.connect(self.cache_db_file)
        try:
            row = conn.execute(
                "SELECT media_type, tmdb_id FROM kino_id_map WHERE kino_id = ?",
                (kid,),
            ).fetchone()
            if row:
                return str(row[0]), int(row[1])
            return None
        finally:
            conn.close()

    def _cache_put_many(self, records: list[dict[str, Any]]) -> None:
        if not records:
            return
        now_ts = time.time()
        rows = []
        for rec in records:
            kid = str(rec.get("kino_id") or "")
            if not kid:
                continue
            rows.append(
                (
                    kid,
                    rec.get("site_id") or None,
                    str(rec.get("media_type") or "movie"),
                    int(rec.get("tmdb_id") or 0),
                    rec.get("imdb_id") or None,
                    int(rec["kp_id"]) if rec.get("kp_id") else None,
                    str(rec.get("title_ru") or ""),
                    str(rec.get("title_en") or ""),
                    str(rec.get("original_title") or ""),
                    int(rec["year"]) if rec.get("year") else None,
                    float(rec["rating_tmdb"]) if rec.get("rating_tmdb") is not None else None,
                    float(rec["rating_imdb"]) if rec.get("rating_imdb") is not None else None,
                    float(rec.get("popularity") or 0.0),
                    str(rec.get("poster_url") or ""),
                    json.dumps(rec, ensure_ascii=False, separators=(",", ":")),
                    now_ts,
                )
            )
        if not rows:
            return
        conn = sqlite3.connect(self.cache_db_file)
        try:
            conn.executemany(
                """
                INSERT INTO metadata_cache (
                    kino_id, site_id, media_type, tmdb_id, imdb_id, kp_id,
                    title_ru, title_en, original_title, year, rating_tmdb,
                    rating_imdb, popularity, poster_url, payload_json, updated_ts
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(kino_id) DO UPDATE SET
                    site_id=COALESCE(excluded.site_id, metadata_cache.site_id),
                    imdb_id=COALESCE(excluded.imdb_id, metadata_cache.imdb_id),
                    kp_id=COALESCE(excluded.kp_id, metadata_cache.kp_id),
                    title_ru=excluded.title_ru,
                    title_en=excluded.title_en,
                    original_title=excluded.original_title,
                    year=excluded.year,
                    rating_tmdb=excluded.rating_tmdb,
                    rating_imdb=COALESCE(excluded.rating_imdb, metadata_cache.rating_imdb),
                    popularity=excluded.popularity,
                    poster_url=excluded.poster_url,
                    payload_json=excluded.payload_json,
                    updated_ts=excluded.updated_ts
                """,
                rows,
            )
            cnt = conn.execute("SELECT COUNT(*) FROM metadata_cache").fetchone()[0]
            if cnt > self.max_cache_rows:
                drop_n = int(cnt - self.max_cache_rows)
                conn.execute(
                    """
                    DELETE FROM metadata_cache
                    WHERE kino_id IN (
                        SELECT kino_id FROM metadata_cache
                        ORDER BY updated_ts ASC
                        LIMIT ?
                    )
                    """,
                    (drop_n,),
                )
            conn.commit()
        finally:
            conn.close()

    def _cache_get(self, *, kino_id: str | None = None, imdb_id: str | None = None, site_id: str | None = None) -> dict[str, Any] | None:
        conn = sqlite3.connect(self.cache_db_file)
        try:
            row = None
            if kino_id:
                row = conn.execute("SELECT payload_json FROM metadata_cache WHERE kino_id = ?", (kino_id.lower(),)).fetchone()
            elif imdb_id:
                row = conn.execute("SELECT payload_json FROM metadata_cache WHERE imdb_id = ?", (imdb_id.lower(),)).fetchone()
            elif site_id:
                row = conn.execute("SELECT payload_json FROM metadata_cache WHERE site_id = ?", (str(site_id),)).fetchone()
            if not row:
                return None
            data = json.loads(row[0])
            if isinstance(data, dict):
                self._overlay_site_link(data)
                return data
            return None
        except Exception:
            return None
        finally:
            conn.close()

    def cache_count(self) -> int:
        try:
            conn = sqlite3.connect(self.cache_db_file)
            try:
                return int(conn.execute("SELECT COUNT(*) FROM metadata_cache").fetchone()[0])
            finally:
                conn.close()
        except Exception:
            return 0

    def cache_search(self, query: str, media_type: str = "all", limit: int = 24) -> list[dict[str, Any]]:
        q = str(query or "").strip()
        q_low = q.lower()
        like = f"%{q}%"
        conn = sqlite3.connect(self.cache_db_file)
        try:
            params: list[Any] = []
            clauses = []
            if media_type in ("movie", "tv"):
                clauses.append("media_type = ?")
                params.append(media_type)
            if q:
                clauses.append(
                    "(upper(kino_id) = ? OR lower(coalesce(imdb_id,'')) = ? OR site_id = ? "
                    "OR title_ru LIKE ? OR title_en LIKE ? OR original_title LIKE ?)"
                )
                params.extend([q.upper(), q_low, q, like, like, like])
            where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
            params.append(max(1, min(int(limit), 100)))
            rows = conn.execute(
                f"""
                SELECT kino_id, site_id, media_type, tmdb_id, imdb_id, kp_id,
                       title_ru, title_en, original_title, year, rating_tmdb,
                       rating_imdb, popularity, poster_url
                FROM metadata_cache
                {where_sql}
                ORDER BY popularity DESC, updated_ts DESC
                LIMIT ?
                """,
                tuple(params),
            ).fetchall()
            out = []
            for r in rows:
                item = {
                    "kino_id": r[0],
                    "site_id": r[1],
                    "media_type": r[2],
                    "tmdb_id": r[3],
                    "imdb_id": r[4],
                    "kp_id": r[5],
                    "title_ru": r[6],
                    "title_en": r[7],
                    "original_title": r[8],
                    "year": r[9],
                    "rating_tmdb": r[10],
                    "rating_imdb": r[11],
                    "popularity": r[12],
                    "poster_url": r[13],
                }
                self._overlay_site_link(item)
                out.append(item)
            return out
        except Exception:
            return []
        finally:
            conn.close()

    def _overlay_site_link(self, rec: dict[str, Any]) -> None:
        if not self._site_lookup_cb:
            return
        try:
            site_info = self._site_lookup_cb(
                int(rec["tmdb_id"]) if rec.get("tmdb_id") else None,
                rec.get("imdb_id") or None,
                str(rec.get("media_type") or "movie"),
            )
            if isinstance(site_info, dict):
                if site_info.get("site_id"):
                    rec["site_id"] = str(site_info["site_id"])
                if site_info.get("kp_id") and not rec.get("kp_id"):
                    rec["kp_id"] = int(site_info["kp_id"])
                if site_info.get("rating_imdb") and not rec.get("rating_imdb"):
                    rec["rating_imdb"] = float(site_info["rating_imdb"])
                if site_info.get("site_slug"):
                    rec["site_slug"] = str(site_info["site_slug"])
        except Exception:
            pass

    # ------------------------------------------------------------------
    # HTTP Transport (persistent session + 429 Retry-After backoff)
    # ------------------------------------------------------------------
    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            connector = aiohttp.TCPConnector(limit=32, ttl_dns_cache=300)
            self._session = aiohttp.ClientSession(
                connector=connector,
                timeout=aiohttp.ClientTimeout(total=20),
            )
        return self._session

    async def close(self) -> None:
        if self.is_running() and self._task:
            self._stop_event.set()
            self._pause_event.set()
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
        if self._session and not self._session.closed:
            await self._session.close()
        self._session = None

    async def _tmdb_get_json(self, path: str, params: dict[str, Any] | None = None) -> tuple[int, dict[str, Any] | None]:
        if not self.is_configured:
            return 0, None
        wait = self._rate_limit_until - time.monotonic()
        if wait > 0:
            await asyncio.sleep(min(wait, 10.0))

        query = dict(params or {})
        headers = {"Accept": "application/json"}
        if self._is_bearer:
            headers["Authorization"] = f"Bearer {self.tmdb_api_key}"
        else:
            query["api_key"] = self.tmdb_api_key

        url = f"{TMDB_API_BASE}{path}"
        session = await self._get_session()
        for attempt in range(3):
            try:
                async with session.get(url, headers=headers, params=query) as resp:
                    if resp.status == 429:
                        ra = float(resp.headers.get("Retry-After") or "2")
                        self._rate_limit_until = time.monotonic() + max(1.0, min(ra, 15.0))
                        await asyncio.sleep(max(1.0, min(ra, 15.0)))
                        continue
                    if resp.status == 404:
                        return 404, None
                    if resp.status == 401:
                        return 401, None
                    data = await resp.json(content_type=None)
                    return resp.status, data if isinstance(data, dict) else None
            except asyncio.CancelledError:
                raise
            except Exception as e:
                if attempt == 2:
                    logger.debug(f"TMDB request error ({path}): {e}")
                    return 0, None
                await asyncio.sleep(0.5 * (attempt + 1))
        return 0, None

    # ------------------------------------------------------------------
    # Full Record Normalization (1 HTTP call per movie/series)
    # ------------------------------------------------------------------
    def _normalize_tmdb_detail(
        self,
        raw: dict[str, Any],
        media_type: str,
        *,
        imdb_rating_hint: float | None = None,
        imdb_votes_hint: int | None = None,
    ) -> dict[str, Any] | None:
        tid = raw.get("id")
        if not tid:
            return None
        tid_int = int(tid)
        mtype = "tv" if media_type == "tv" else "movie"
        kino_id = self.get_or_assign_kino_id(mtype, tid_int)

        ext = raw.get("external_ids") if isinstance(raw.get("external_ids"), dict) else {}
        imdb_id = str(raw.get("imdb_id") or ext.get("imdb_id") or "").strip().lower() or None
        if imdb_id and not IMDB_ID_RE.match(imdb_id):
            imdb_id = None

        title_ru = str(raw.get("title") or raw.get("name") or "").strip()
        original_title = str(raw.get("original_title") or raw.get("original_name") or "").strip()
        en_title, en_overview = _extract_english_translation(raw, mtype)
        if not title_ru:
            title_ru = en_title or original_title
        title_en = en_title or (original_title if str(raw.get("original_language") or "") == "en" else "")
        overview_ru = str(raw.get("overview") or "").strip()
        release_date = str(raw.get("release_date") or raw.get("first_air_date") or "").strip() or None
        year = _safe_year(release_date or "")

        runtime: int | None = None
        if mtype == "movie":
            if raw.get("runtime"):
                try:
                    runtime = int(raw["runtime"])
                except Exception:
                    runtime = None
        else:
            ert = raw.get("episode_run_time")
            if isinstance(ert, list) and ert:
                try:
                    runtime = int(ert[0])
                except Exception:
                    runtime = None

        genres = [
            str(g.get("name")).strip()
            for g in (raw.get("genres") or [])
            if isinstance(g, dict) and g.get("name")
        ]
        countries = [
            str(c.get("name") or c.get("iso_3166_1")).strip()
            for c in (raw.get("production_countries") or [])
            if isinstance(c, dict) and (c.get("name") or c.get("iso_3166_1"))
        ]
        if not countries and isinstance(raw.get("origin_country"), list):
            countries = [str(x).strip() for x in raw["origin_country"] if x]

        languages = [
            str(l.get("iso_639_1") or l.get("english_name") or "").strip()
            for l in (raw.get("spoken_languages") or [])
            if isinstance(l, dict) and (l.get("iso_639_1") or l.get("english_name"))
        ]
        companies = [
            str(p.get("name")).strip()
            for p in (raw.get("production_companies") or [])[:8]
            if isinstance(p, dict) and p.get("name")
        ]

        credits_obj = raw.get("credits") if isinstance(raw.get("credits"), dict) else {}
        cast_list: list[dict[str, Any]] = []
        for idx, c in enumerate((credits_obj.get("cast") or [])[:20]):
            if not isinstance(c, dict) or not c.get("name"):
                continue
            cast_list.append(
                {
                    "id": int(c["id"]) if c.get("id") else None,
                    "name": str(c.get("name") or "").strip(),
                    "character": str(c.get("character") or "").strip(),
                    "photo": _pick_image_url(c.get("profile_path"), "w185"),
                    "order": idx,
                }
            )

        directors: list[str] = []
        writers: list[str] = []
        producers: list[str] = []
        for c in credits_obj.get("crew") or []:
            if not isinstance(c, dict) or not c.get("name"):
                continue
            job = str(c.get("job") or "").lower()
            name = str(c.get("name") or "").strip()
            if job == "director" and len(directors) < 4 and name not in directors:
                directors.append(name)
            elif job in ("writer", "screenplay", "story") and len(writers) < 5 and name not in writers:
                writers.append(name)
            elif job == "producer" and len(producers) < 4 and name not in producers:
                producers.append(name)
        if mtype == "tv" and not directors:
            for cr in raw.get("created_by") or []:
                if isinstance(cr, dict) and cr.get("name") and cr["name"] not in directors:
                    directors.append(str(cr["name"]).strip())

        kw_obj = raw.get("keywords") if isinstance(raw.get("keywords"), dict) else {}
        kw_rows = kw_obj.get("keywords") or kw_obj.get("results") or []
        keywords = [
            str(k.get("name")).strip()
            for k in kw_rows[:15]
            if isinstance(k, dict) and k.get("name")
        ]

        seasons_summary: list[dict[str, Any]] = []
        if mtype == "tv" and isinstance(raw.get("seasons"), list):
            for s in raw["seasons"]:
                if not isinstance(s, dict):
                    continue
                seasons_summary.append(
                    {
                        "season": int(s.get("season_number") or 0),
                        "name": str(s.get("name") or "").strip(),
                        "episodes": int(s.get("episode_count") or 0),
                        "air_date": str(s.get("air_date") or "").strip() or None,
                        "poster_url": _pick_image_url(s.get("poster_path"), "w342"),
                    }
                )

        vote_avg = raw.get("vote_average")
        rating_tmdb = round(float(vote_avg), 2) if isinstance(vote_avg, (int, float)) and vote_avg > 0 else None
        votes_tmdb = int(raw.get("vote_count") or 0)
        popularity = round(float(raw.get("popularity") or 0.0), 3)

        rec: dict[str, Any] = {
            "kino_id": kino_id,
            "site_id": None,
            "media_type": mtype,
            "tmdb_id": tid_int,
            "imdb_id": imdb_id,
            "kp_id": None,
            "title_ru": title_ru,
            "title_en": title_en,
            "original_title": original_title,
            "tagline_ru": str(raw.get("tagline") or "").strip(),
            "overview_ru": overview_ru,
            "overview_en": en_overview,
            "release_date": release_date,
            "year": year,
            "runtime": runtime,
            "status": str(raw.get("status") or "").strip(),
            "age_rating": _extract_age_rating(raw, mtype),
            "rating_tmdb": rating_tmdb,
            "votes_tmdb": votes_tmdb,
            "rating_imdb": round(float(imdb_rating_hint), 2) if imdb_rating_hint is not None else None,
            "votes_imdb": int(imdb_votes_hint) if imdb_votes_hint is not None else 0,
            "popularity": popularity,
            "poster_url": _pick_image_url(raw.get("poster_path"), "w500"),
            "backdrop_url": _pick_image_url(raw.get("backdrop_path"), "w1280"),
            "logo_url": _extract_logo_url(raw.get("images")),
            "trailer_url": _extract_trailer_url(raw.get("videos")),
            "genres": genres,
            "countries": countries,
            "languages": languages,
            "production_companies": companies,
            "cast": cast_list,
            "crew": {
                "directors": directors,
                "writers": writers,
                "producers": producers,
            },
            "keywords": keywords,
            "seasons_summary": seasons_summary,
            "imdb_url": f"https://www.imdb.com/title/{imdb_id}/" if imdb_id else "",
            "tmdb_url": f"https://www.themoviedb.org/{mtype}/{tid_int}",
            "updated_at": _utc_now_iso(),
        }
        self._overlay_site_link(rec)
        return rec

    async def fetch_full_tmdb(
        self,
        media_type: str,
        tmdb_id: int,
        *,
        imdb_rating_hint: float | None = None,
        imdb_votes_hint: int | None = None,
        cache_now: bool = True,
    ) -> dict[str, Any] | None:
        mtype = "tv" if str(media_type).lower() == "tv" else "movie"
        extra_ratings = "release_dates" if mtype == "movie" else "content_ratings"
        append = f"credits,videos,images,external_ids,{extra_ratings},translations,keywords"
        status, data = await self._tmdb_get_json(
            f"/{mtype}/{int(tmdb_id)}",
            {
                "language": "ru-RU",
                "append_to_response": append,
                "include_image_language": "ru,en,null",
            },
        )
        if status != 200 or not data:
            return None
        rec = self._normalize_tmdb_detail(
            data,
            mtype,
            imdb_rating_hint=imdb_rating_hint,
            imdb_votes_hint=imdb_votes_hint,
        )
        if rec and cache_now:
            self._cache_put_many([rec])
        return rec

    async def fetch_by_imdb_id(
        self,
        imdb_id: str,
        *,
        imdb_rating_hint: float | None = None,
        imdb_votes_hint: int | None = None,
        cache_now: bool = True,
    ) -> dict[str, Any] | None:
        clean_id = str(imdb_id or "").strip().lower()
        if not IMDB_ID_RE.match(clean_id):
            return None
        status, found = await self._tmdb_get_json(
            f"/find/{clean_id}",
            {"external_source": "imdb_id", "language": "ru-RU"},
        )
        if status != 200 or not found:
            return None
        m_hits = found.get("movie_results") or []
        t_hits = found.get("tv_results") or []
        if m_hits and isinstance(m_hits[0], dict) and m_hits[0].get("id"):
            return await self.fetch_full_tmdb(
                "movie",
                int(m_hits[0]["id"]),
                imdb_rating_hint=imdb_rating_hint,
                imdb_votes_hint=imdb_votes_hint,
                cache_now=cache_now,
            )
        if t_hits and isinstance(t_hits[0], dict) and t_hits[0].get("id"):
            return await self.fetch_full_tmdb(
                "tv",
                int(t_hits[0]["id"]),
                imdb_rating_hint=imdb_rating_hint,
                imdb_votes_hint=imdb_votes_hint,
                cache_now=cache_now,
            )
        return None

    async def get_full_record(self, identifier: str) -> dict[str, Any] | None:
        mtype_hint, kind, val = parse_metadata_identifier(identifier)
        if kind == "unknown":
            return None

        if kind == "kino_id":
            kid = str(val).upper()
            cached = self._cache_get(kino_id=kid)
            if cached:
                return cached
            resolved = self.resolve_kino_id(kid)
            if resolved:
                return await self.fetch_full_tmdb(resolved[0], resolved[1])
            return None

        if kind == "tmdb":
            tid = int(val)
            if mtype_hint:
                existing_kid = self.lookup_kino_id(mtype_hint, tid)
                if existing_kid:
                    cached = self._cache_get(kino_id=existing_kid)
                    if cached:
                        return cached
                return await self.fetch_full_tmdb(mtype_hint, tid)
            # Check cache for either movie or tv
            for cand_type in ("movie", "tv"):
                existing_kid = self.lookup_kino_id(cand_type, tid)
                if existing_kid:
                    cached = self._cache_get(kino_id=existing_kid)
                    if cached:
                        return cached
            rec = await self.fetch_full_tmdb("movie", tid)
            if rec:
                return rec
            return await self.fetch_full_tmdb("tv", tid)

        if kind == "imdb":
            cached = self._cache_get(imdb_id=str(val))
            if cached:
                return cached
            return await self.fetch_by_imdb_id(str(val))

        # Site ID lookup
        cached = self._cache_get(site_id=str(val))
        if cached:
            return cached
        if self._site_catalog_iter_cb:
            s_val = str(val).strip().lower()
            for it in self._site_catalog_iter_cb():
                code = str(it.get("code") or it.get("bot_id") or "").strip().lower()
                slug = str(it.get("seo_slug") or "").strip().lower()
                if s_val not in (code, slug):
                    continue
                if it.get("tmdb_id"):
                    mt = "tv" if str(it.get("tmdb_type") or it.get("type") or "").lower() in ("tv", "сериал", "series", "аниме") else "movie"
                    return await self.fetch_full_tmdb(mt, int(it["tmdb_id"]))
                if it.get("imdb_id"):
                    return await self.fetch_by_imdb_id(str(it["imdb_id"]))
        return None

    # ------------------------------------------------------------------
    # Live Search & Trending (for /metadata web page)
    # ------------------------------------------------------------------
    def _compact_search_hit(self, raw: dict[str, Any], forced_type: str | None = None) -> dict[str, Any] | None:
        mtype = forced_type or str(raw.get("media_type") or "").lower()
        if mtype not in ("movie", "tv"):
            return None
        tid = raw.get("id")
        if not tid:
            return None
        tid_int = int(tid)
        kino_id = self.get_or_assign_kino_id(mtype, tid_int)
        title_ru = str(raw.get("title") or raw.get("name") or "").strip()
        orig = str(raw.get("original_title") or raw.get("original_name") or "").strip()
        release_date = str(raw.get("release_date") or raw.get("first_air_date") or "").strip() or None
        vote_avg = raw.get("vote_average")
        hit = {
            "kino_id": kino_id,
            "site_id": None,
            "media_type": mtype,
            "tmdb_id": tid_int,
            "imdb_id": None,
            "kp_id": None,
            "title_ru": title_ru or orig,
            "title_en": orig if str(raw.get("original_language") or "") == "en" else "",
            "original_title": orig,
            "overview": str(raw.get("overview") or "").strip(),
            "release_date": release_date,
            "year": _safe_year(release_date or ""),
            "rating_tmdb": round(float(vote_avg), 2) if isinstance(vote_avg, (int, float)) and vote_avg > 0 else None,
            "votes_tmdb": int(raw.get("vote_count") or 0),
            "popularity": round(float(raw.get("popularity") or 0.0), 3),
            "poster_url": _pick_image_url(raw.get("poster_path"), "w342"),
            "backdrop_url": _pick_image_url(raw.get("backdrop_path"), "w780"),
        }
        self._overlay_site_link(hit)
        return hit

    async def search_live(self, query: str, media_type: str = "all", page: int = 1) -> dict[str, Any]:
        q = str(query or "").strip()
        p = max(1, min(int(page or 1), 100))
        if not q:
            return await self.trending_live(media_type=media_type, page=p)

        # Direct ID search (KN000001, tt0137523, tmdb:550, site code)
        mtype_hint, kind, val = parse_metadata_identifier(q)
        if kind in ("kino_id", "tmdb", "imdb") and (kind in ("kino_id", "imdb") or mtype_hint or q.lower().startswith("tmdb")):
            rec = await self.get_full_record(q)
            if rec:
                return {"items": [rec], "page": 1, "total_pages": 1, "total_results": 1, "source": "direct_id"}

        if media_type == "site" and self._site_catalog_iter_cb:
            q_low = q.lower()
            hits = []
            for it in self._site_catalog_iter_cb():
                if (
                    q_low in str(it.get("title") or "").lower()
                    or q_low in str(it.get("original_title") or "").lower()
                    or q_low == str(it.get("code") or it.get("bot_id") or "").lower()
                    or q_low == str(it.get("imdb_id") or "").lower()
                ):
                    tid = int(it["tmdb_id"]) if it.get("tmdb_id") else 0
                    mt = "tv" if str(it.get("tmdb_type") or it.get("type") or "").lower() in ("tv", "сериал", "series", "аниме") else "movie"
                    kid = self.get_or_assign_kino_id(mt, tid) if tid else str(it.get("code") or it.get("bot_id") or "")
                    hits.append(
                        {
                            "kino_id": kid,
                            "site_id": str(it.get("code") or it.get("bot_id") or ""),
                            "media_type": mt,
                            "tmdb_id": tid or None,
                            "imdb_id": it.get("imdb_id") or None,
                            "kp_id": it.get("kp_id") or None,
                            "title_ru": str(it.get("title") or ""),
                            "title_en": str(it.get("original_title") or ""),
                            "original_title": str(it.get("original_title") or ""),
                            "year": it.get("year"),
                            "rating_tmdb": it.get("rating_tmdb"),
                            "rating_imdb": it.get("rating_imdb"),
                            "poster_url": str(it.get("poster") or ""),
                            "site_slug": str(it.get("seo_slug") or it.get("bot_id") or ""),
                        }
                    )
            return {"items": hits[:40], "page": 1, "total_pages": 1, "total_results": len(hits), "source": "site"}

        if not self.is_configured:
            cached = self.cache_search(q, media_type=media_type, limit=24)
            return {"items": cached, "page": 1, "total_pages": 1, "total_results": len(cached), "source": "cache"}

        if media_type == "movie":
            path = "/search/movie"
            forced = "movie"
        elif media_type == "tv":
            path = "/search/tv"
            forced = "tv"
        else:
            path = "/search/multi"
            forced = None

        status, data = await self._tmdb_get_json(path, {"query": q, "language": "ru-RU", "page": p, "include_adult": "false"})
        if status != 200 or not data:
            cached = self.cache_search(q, media_type=media_type, limit=24)
            return {"items": cached, "page": 1, "total_pages": 1, "total_results": len(cached), "source": "cache"}

        items = []
        for raw in data.get("results") or []:
            if not isinstance(raw, dict):
                continue
            hit = self._compact_search_hit(raw, forced_type=forced)
            if hit:
                items.append(hit)
        return {
            "items": items,
            "page": int(data.get("page") or p),
            "total_pages": min(int(data.get("total_pages") or 1), 500),
            "total_results": int(data.get("total_results") or len(items)),
            "source": "tmdb",
        }

    async def trending_live(self, media_type: str = "all", page: int = 1) -> dict[str, Any]:
        p = max(1, min(int(page or 1), 100))
        if media_type == "site" and self._site_catalog_iter_cb:
            return self._site_browse(page=p)

        if not self.is_configured:
            cached = self.cache_search("", media_type=media_type, limit=24)
            return {"items": cached, "page": 1, "total_pages": 1, "total_results": self.cache_count(), "source": "cache"}

        if media_type == "movie":
            path = "/discover/movie"
            forced = "movie"
            params: dict[str, Any] = {"language": "ru-RU", "sort_by": "popularity.desc", "page": p, "include_adult": "false"}
        elif media_type == "tv":
            path = "/discover/tv"
            forced = "tv"
            params = {"language": "ru-RU", "sort_by": "popularity.desc", "page": p, "include_adult": "false"}
        else:
            path = "/trending/all/week"
            forced = None
            params = {"language": "ru-RU", "page": p}

        status, data = await self._tmdb_get_json(path, params)
        if status != 200 or not data:
            cached = self.cache_search("", media_type=media_type, limit=24)
            return {"items": cached, "page": 1, "total_pages": 1, "total_results": len(cached), "source": "cache"}

        items = []
        for raw in data.get("results") or []:
            if not isinstance(raw, dict):
                continue
            hit = self._compact_search_hit(raw, forced_type=forced)
            if hit:
                items.append(hit)
        return {
            "items": items,
            "page": int(data.get("page") or p),
            "total_pages": min(int(data.get("total_pages") or 1), 500),
            "total_results": int(data.get("total_results") or len(items)),
            "source": "tmdb",
        }

    def _site_browse(self, page: int = 1, page_size: int = 24) -> dict[str, Any]:
        if not self._site_catalog_iter_cb:
            return {"items": [], "page": 1, "total_pages": 1, "total_results": 0, "source": "site"}
        all_items = self._site_catalog_iter_cb()
        total = len(all_items)
        total_pages = max(1, (total + page_size - 1) // page_size)
        p = max(1, min(page, total_pages))
        start = (p - 1) * page_size
        out = []
        for it in all_items[start : start + page_size]:
            tid = int(it["tmdb_id"]) if it.get("tmdb_id") else 0
            mt = "tv" if str(it.get("tmdb_type") or it.get("type") or "").lower() in ("tv", "сериал", "series", "аниме") else "movie"
            kid = self.get_or_assign_kino_id(mt, tid) if tid else str(it.get("code") or it.get("bot_id") or "")
            out.append(
                {
                    "kino_id": kid,
                    "site_id": str(it.get("code") or it.get("bot_id") or ""),
                    "media_type": mt,
                    "tmdb_id": tid or None,
                    "imdb_id": it.get("imdb_id") or None,
                    "kp_id": it.get("kp_id") or None,
                    "title_ru": str(it.get("title") or ""),
                    "title_en": str(it.get("original_title") or ""),
                    "original_title": str(it.get("original_title") or ""),
                    "year": it.get("year"),
                    "rating_tmdb": it.get("rating_tmdb"),
                    "rating_imdb": it.get("rating_imdb"),
                    "poster_url": str(it.get("poster") or ""),
                    "site_slug": str(it.get("seo_slug") or it.get("bot_id") or ""),
                }
            )
        return {"items": out, "page": p, "total_pages": total_pages, "total_results": total, "source": "site"}

    # ------------------------------------------------------------------
    # Queue Builders (streaming download -> compact SQLite queue -> immediate delete)
    # ------------------------------------------------------------------
    def _reset_queue_db(self) -> sqlite3.Connection:
        if os.path.exists(self._queue_db_file):
            try:
                os.remove(self._queue_db_file)
            except OSError:
                pass
        conn = sqlite3.connect(self._queue_db_file)
        conn.execute("PRAGMA journal_mode=OFF;")
        conn.execute("PRAGMA synchronous=OFF;")
        conn.execute(
            """
            CREATE TABLE harvest_queue (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,
                media_type TEXT NOT NULL,
                ref_id TEXT NOT NULL,
                score REAL NOT NULL DEFAULT 0,
                imdb_rating REAL,
                imdb_votes INTEGER
            )
            """
        )
        return conn

    async def _download_to_temp(self, url: str, suffix: str) -> str:
        fd, tmp_path = tempfile.mkstemp(prefix="mdv_", suffix=suffix, dir=self.work_dir)
        os.close(fd)
        session = await self._get_session()
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=300)) as resp:
            resp.raise_for_status()
            with open(tmp_path, "wb") as out:
                async for chunk in resp.content.iter_chunked(256 * 1024):
                    if self._stop_event.is_set():
                        raise asyncio.CancelledError()
                    out.write(chunk)
        return tmp_path

    async def _build_queue_tmdb_popular(self) -> int:
        """Stream official daily TMDB ID export files (movies + TV) sorted by popularity DESC."""
        self._current_stage = "downloading_tmdb_index"
        entries: list[tuple[str, str, str, float, None, None]] = []
        session = await self._get_session()
        for prefix, mtype in (("movie_ids", "movie"), ("tv_series_ids", "tv")):
            tmp_gz = ""
            # Try today, yesterday, and 2 days ago in UTC (TMDB uploads around 08:00 UTC)
            for days_back in (0, 1, 2, 3):
                dt = datetime.now(timezone.utc) - timedelta(days=days_back)
                fname = f"{prefix}_{dt.strftime('%m_%d_%Y')}.json.gz"
                url = f"{TMDB_EXPORTS_BASE}/{fname}"
                try:
                    async with session.head(url, timeout=aiohttp.ClientTimeout(total=15)) as hr:
                        if hr.status != 200:
                            continue
                    tmp_gz = await self._download_to_temp(url, ".json.gz")
                    break
                except asyncio.CancelledError:
                    raise
                except Exception:
                    continue
            if not tmp_gz:
                raise RuntimeError(f"Не удалось скачать экспорт TMDB ({prefix})")
            try:
                with gzip.open(tmp_gz, "rt", encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            obj = json.loads(line)
                        except Exception:
                            continue
                        if obj.get("adult"):
                            continue
                        tid = obj.get("id")
                        if not tid:
                            continue
                        pop = float(obj.get("popularity") or 0.0)
                        entries.append(("tmdb", mtype, str(int(tid)), pop, None, None))
            finally:
                try:
                    os.remove(tmp_gz)
                except OSError:
                    pass

        entries.sort(key=lambda r: r[3], reverse=True)
        conn = self._reset_queue_db()
        try:
            conn.executemany(
                "INSERT INTO harvest_queue (kind, media_type, ref_id, score, imdb_rating, imdb_votes) VALUES (?, ?, ?, ?, ?, ?)",
                entries,
            )
            conn.commit()
        finally:
            conn.close()
        return len(entries)

    async def _build_queue_imdb_top(self) -> int:
        """Stream official IMDb datasets (ratings + basics) sorted by numVotes DESC."""
        self._current_stage = "downloading_imdb_index"
        min_votes = max(0, int(self.state.get("min_imdb_votes") or 0))
        ratings_map: dict[str, tuple[float, int]] = {}

        r_gz = await self._download_to_temp(f"{IMDB_DATASETS_BASE}/title.ratings.tsv.gz", ".tsv.gz")
        try:
            with gzip.open(r_gz, "rt", encoding="utf-8", errors="ignore") as f:
                next(f, None)
                for line in f:
                    parts = line.rstrip("\n").split("\t")
                    if len(parts) < 3:
                        continue
                    try:
                        votes = int(parts[2])
                        if votes < min_votes:
                            continue
                        ratings_map[parts[0]] = (float(parts[1]), votes)
                    except Exception:
                        continue
        finally:
            try:
                os.remove(r_gz)
            except OSError:
                pass

        b_gz = await self._download_to_temp(f"{IMDB_DATASETS_BASE}/title.basics.tsv.gz", ".tsv.gz")
        entries: list[tuple[str, str, str, float, float | None, int | None]] = []
        allowed_types = {"movie": "movie", "tvmovie": "movie", "tvseries": "tv", "tvminiseries": "tv"}
        try:
            with gzip.open(b_gz, "rt", encoding="utf-8", errors="ignore") as f:
                next(f, None)
                for line in f:
                    parts = line.rstrip("\n").split("\t")
                    if len(parts) < 5:
                        continue
                    tconst = parts[0]
                    ttype = parts[1].lower()
                    if ttype not in allowed_types:
                        continue
                    if parts[4] == "1":  # isAdult
                        continue
                    rv = ratings_map.get(tconst)
                    if min_votes > 0 and rv is None:
                        continue
                    rating = rv[0] if rv else None
                    votes = rv[1] if rv else 0
                    entries.append(("imdb", allowed_types[ttype], tconst, float(votes), rating, votes))
        finally:
            try:
                os.remove(b_gz)
            except OSError:
                pass

        entries.sort(key=lambda r: r[3], reverse=True)
        conn = self._reset_queue_db()
        try:
            conn.executemany(
                "INSERT INTO harvest_queue (kind, media_type, ref_id, score, imdb_rating, imdb_votes) VALUES (?, ?, ?, ?, ?, ?)",
                entries,
            )
            conn.commit()
        finally:
            conn.close()
        return len(entries)

    async def _build_queue_site_only(self) -> int:
        self._current_stage = "building_site_queue"
        seen: set[str] = set()
        entries: list[tuple[str, str, str, float, float | None, int | None]] = []
        if self._site_catalog_iter_cb:
            for it in self._site_catalog_iter_cb():
                mt = "tv" if str(it.get("tmdb_type") or it.get("type") or "").lower() in ("tv", "сериал", "series", "аниме") else "movie"
                r_imdb = float(it["rating_imdb"]) if isinstance(it.get("rating_imdb"), (int, float)) else None
                if it.get("tmdb_id"):
                    key = f"tmdb:{mt}:{int(it['tmdb_id'])}"
                    if key not in seen:
                        seen.add(key)
                        entries.append(("tmdb", mt, str(int(it["tmdb_id"])), 0.0, r_imdb, None))
                elif it.get("imdb_id"):
                    iid = str(it["imdb_id"]).strip().lower()
                    key = f"imdb:{iid}"
                    if key not in seen:
                        seen.add(key)
                        entries.append(("imdb", mt, iid, 0.0, r_imdb, None))
        conn = self._reset_queue_db()
        try:
            conn.executemany(
                "INSERT INTO harvest_queue (kind, media_type, ref_id, score, imdb_rating, imdb_votes) VALUES (?, ?, ?, ?, ?, ?)",
                entries,
            )
            conn.commit()
        finally:
            conn.close()
        return len(entries)

    def _read_queue_slice(self, offset: int, limit: int) -> list[tuple[int, str, str, str, float | None, int | None]]:
        if not os.path.exists(self._queue_db_file):
            return []
        conn = sqlite3.connect(self._queue_db_file)
        try:
            return conn.execute(
                """
                SELECT seq, kind, media_type, ref_id, imdb_rating, imdb_votes
                FROM harvest_queue
                WHERE seq > ?
                ORDER BY seq ASC
                LIMIT ?
                """,
                (int(offset), int(limit)),
            ).fetchall()
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Chunked Streaming Writer & Telegram Uploader (Zero Disk Bloat)
    # ------------------------------------------------------------------
    def _cleanup_chunk_files(self, paths: list[str | None]) -> None:
        for p in paths:
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass

    async def _send_file_to_telegram(
        self,
        *,
        file_path: str,
        caption_html: str,
        target_chat_id: int,
        bot_client: Any,
        user_client: Any,
    ) -> tuple[bool, int | None, str]:
        size_bytes = os.path.getsize(file_path)
        clients: list[tuple[str, Any, int]] = []
        if user_client is not None and getattr(user_client, "is_connected", lambda: False)():
            clients.append(("user", user_client, USER_UPLOAD_SAFE_LIMIT))
        if bot_client is not None and getattr(bot_client, "is_connected", lambda: False)():
            clients.append(("bot", bot_client, BOT_UPLOAD_SAFE_LIMIT))
        if not clients:
            return False, None, "Нет подключённого Telegram-клиента"

        last_err = ""
        for cname, cl, max_sz in clients:
            if size_bytes > max_sz:
                last_err = f"{cname}: файл {_format_bytes(size_bytes)} превышает лимит"
                continue
            try:
                sent = await cl.send_file(
                    target_chat_id,
                    file_path,
                    caption=caption_html,
                    parse_mode="html",
                    force_document=True,
                )
                msg_id = int(getattr(sent, "id", 0) or 0) or None
                return True, msg_id, f"Загружено через {cname} ({_format_bytes(size_bytes)})"
            except Exception as e:
                last_err = f"{cname}: {e}"
                logger.warning(f"Metadata chunk upload failed via {cname}: {e}")
        return False, None, last_err or "Не удалось загрузить файл"

    async def _flush_chunk(
        self,
        *,
        part_num: int,
        records_count: int,
        jsonl_gz_path: str,
        csv_gz_path: str | None,
        target_chat_id: int,
        bot_client: Any,
        user_client: Any,
        notify_cb: Callable[[str], Any] | None = None,
    ) -> bool:
        if records_count <= 0 or not os.path.exists(jsonl_gz_path):
            self._cleanup_chunk_files([jsonl_gz_path, csv_gz_path])
            return False

        self._current_stage = "uploading_chunk"
        src_mode = str(self.state.get("source_mode") or "tmdb_popular")
        total_uploaded_ok = True

        uploads: list[tuple[str, str]] = [("jsonl.gz", jsonl_gz_path)]
        if csv_gz_path and os.path.exists(csv_gz_path):
            uploads.append(("csv.gz", csv_gz_path))

        for fmt_tag, fpath in uploads:
            fname = os.path.basename(fpath)
            fsize = os.path.getsize(fpath)
            h = hashlib.sha256()
            with open(fpath, "rb") as rf:
                for blk in iter(lambda: rf.read(512 * 1024), b""):
                    h.update(blk)
            digest = h.hexdigest()[:16]

            caption = (
                f"🗄 <b>KINOPLUS_METADATA_DUMP</b> · часть <code>#{part_num:03d}</code>\n"
                f"• Файл: <code>{fname}</code>\n"
                f"• Формат: <code>{fmt_tag}</code> (готово для Supabase / PostgreSQL / SQLite)\n"
                f"• Записей: <code>{records_count:,}</code>\n"
                f"• Размер: <code>{_format_bytes(fsize)}</code>\n"
                f"• Источник: <code>{src_mode}</code>\n"
                f"• SHA256: <code>{digest}</code>"
            )
            ok, msg_id, info = await self._send_file_to_telegram(
                file_path=fpath,
                caption_html=caption,
                target_chat_id=target_chat_id,
                bot_client=bot_client,
                user_client=user_client,
            )
            if ok:
                batch_entry = {
                    "batch_id": f"p{part_num:03d}_{fmt_tag.replace('.', '_')}",
                    "part_number": part_num,
                    "source_mode": src_mode,
                    "format": fmt_tag,
                    "record_count": records_count,
                    "size_bytes": fsize,
                    "sha256": digest,
                    "telegram_chat_id": int(target_chat_id),
                    "telegram_msg_id": msg_id,
                    "filename": fname,
                    "created_at": _utc_now_iso(),
                }
                batches = self.state.setdefault("batches", [])
                batches.append(batch_entry)
                if len(batches) > 250:
                    del batches[:-250]
                self.state["batches_sent"] = int(self.state.get("batches_sent") or 0) + 1
                self.state["total_uploaded_bytes"] = int(self.state.get("total_uploaded_bytes") or 0) + fsize
                self.state["last_error"] = ""
                # Immediately free disk space!
                self._cleanup_chunk_files([fpath])
            else:
                total_uploaded_ok = False
                self.state["last_error"] = f"Ошибка отправки {fname}: {info}"
                if notify_cb:
                    await notify_cb(f"⚠️ <b>Metadata Dump:</b> не удалось отправить <code>{fname}</code>: <code>{info}</code>")
                # Keep failed file on disk? No, remove to respect disk constraint if huge,
                # or log warning and keep only last error.
                self._cleanup_chunk_files([fpath])

        if total_uploaded_ok:
            self.state["next_part_number"] = part_num + 1
            if notify_cb:
                await notify_cb(
                    f"✅ <b>Metadata часть #{part_num:03d} отправлена в Telegram</b>\n"
                    f"Записей: <code>{records_count:,}</code> · всего собрано: <code>{int(self.state.get('harvested_total') or 0):,}</code>\n"
                    f"Временные файлы с диска сервера удалены."
                )
        self.save_state()
        return total_uploaded_ok

    # ------------------------------------------------------------------
    # Harvest Controller (Start / Pause / Resume / Stop / Flush / Reset)
    # ------------------------------------------------------------------
    def start_harvest(
        self,
        *,
        target_chat_id: int,
        bot_client: Any,
        user_client: Any,
        notify_cb: Callable[[str], Any] | None = None,
    ) -> tuple[bool, str]:
        if not self.is_configured:
            return False, "Не задан TMDB_API_KEY в переменных окружения (.env)."
        if self.is_running():
            if self.is_paused():
                self._pause_event.set()
                return True, "Сбор метаданных продолжен."
            return False, "Сбор метаданных уже запущен."

        self.state["target_chat_id"] = int(target_chat_id)
        if not self.state.get("started_at"):
            self.state["started_at"] = _utc_now_iso()
        self.state["last_error"] = ""
        self.save_state()

        self._stop_event.clear()
        self._pause_event.set()
        self._flush_requested = False
        self._task = asyncio.create_task(
            self._harvest_loop(
                target_chat_id=int(target_chat_id),
                bot_client=bot_client,
                user_client=user_client,
                notify_cb=notify_cb,
            )
        )
        return True, f"Сбор запущен ({SOURCE_MODE_LABELS.get(self.state['source_mode'], self.state['source_mode'])})."

    def pause_harvest(self) -> tuple[bool, str]:
        if not self.is_running():
            return False, "Сбор не запущен."
        self._pause_event.clear()
        self._current_stage = "paused"
        return True, "Сбор поставлен на паузу."

    def stop_harvest(self) -> tuple[bool, str]:
        if not self.is_running():
            return False, "Сбор не запущен."
        self._stop_event.set()
        self._pause_event.set()
        return True, "Останавливаю сбор (текущий кусок будет отправлен в Telegram и удалён с диска)."

    def request_flush_now(self) -> tuple[bool, str]:
        if not self.is_running():
            return False, "Сбор не запущен — нечего сливать."
        self._flush_requested = True
        return True, "Текущий накопленный кусок будет отправлен в Telegram прямо сейчас."

    def reset_progress(self) -> tuple[bool, str]:
        if self.is_running():
            return False, "Сначала остановите текущий сбор."
        if os.path.exists(self._queue_db_file):
            try:
                os.remove(self._queue_db_file)
            except OSError:
                pass
        self.state["queue_ready"] = False
        self.state["queue_source"] = ""
        self.state["queue_total"] = 0
        self.state["cursor"] = 0
        self.state["harvested_total"] = 0
        self.state["failed_total"] = 0
        self.state["last_error"] = ""
        self.state["started_at"] = ""
        self.save_state()
        return True, "Прогресс очереди сброшен (история уже загруженных батчей сохранена)."

    def set_source_mode(self, mode: str) -> tuple[bool, str]:
        m = str(mode or "").strip().lower()
        if m not in VALID_SOURCE_MODES:
            return False, "Неверный режим источника."
        if self.is_running():
            return False, "Сначала остановите текущий сбор."
        if self.state.get("source_mode") != m:
            self.state["source_mode"] = m
            self.state["queue_ready"] = False
            self.state["queue_source"] = ""
            self.state["queue_total"] = 0
            self.state["cursor"] = 0
            self.save_state()
        return True, f"Источник метаданных: {SOURCE_MODE_LABELS[m]}"

    def set_chunk_size(self, size: int) -> tuple[bool, str]:
        s = int(size or 50000)
        if s not in VALID_CHUNK_SIZES:
            return False, "Допустимый размер части: 10000, 25000, 50000, 100000."
        self.state["chunk_size"] = s
        self.save_state()
        return True, f"Размер одной части: {s:,} записей."

    def _open_chunk_writers(self, part_num: int):
        ts = datetime.now(timezone.utc).strftime("%Y%m%d")
        src = str(self.state.get("source_mode") or "tmdb")
        jsonl_path = os.path.join(self.work_dir, f"kinoplus_metadata_{src}_p{part_num:03d}_{ts}.jsonl.gz")
        csv_path = (
            os.path.join(self.work_dir, f"kinoplus_metadata_{src}_p{part_num:03d}_{ts}.csv.gz")
            if self.state.get("export_csv", True)
            else None
        )
        jf = gzip.open(jsonl_path, "wt", encoding="utf-8", compresslevel=6)
        cf = gzip.open(csv_path, "wt", encoding="utf-8", compresslevel=6, newline="") if csv_path else None
        cw = csv.DictWriter(cf, fieldnames=CSV_COLUMNS, extrasaction="ignore") if cf else None
        if cw:
            cw.writeheader()
        self._current_chunk_path_jsonl = jsonl_path
        self._current_chunk_path_csv = csv_path
        self._current_chunk_count = 0
        self._current_chunk_started_at = _utc_now_iso()
        return jsonl_path, csv_path, jf, cf, cw

    async def _harvest_loop(
        self,
        *,
        target_chat_id: int,
        bot_client: Any,
        user_client: Any,
        notify_cb: Callable[[str], Any] | None = None,
    ) -> None:
        jf = None
        cf = None
        jsonl_path = None
        csv_path = None
        try:
            mode = str(self.state.get("source_mode") or "tmdb_popular")
            if not self.state.get("queue_ready") or self.state.get("queue_source") != mode or not os.path.exists(self._queue_db_file):
                if notify_cb:
                    await notify_cb(f"⏳ Подготавливаю индекс очереди: <b>{SOURCE_MODE_LABELS.get(mode, mode)}</b>...")
                if mode == "imdb_top":
                    q_total = await self._build_queue_imdb_top()
                elif mode == "site_only":
                    q_total = await self._build_queue_site_only()
                else:
                    q_total = await self._build_queue_tmdb_popular()
                self.state["queue_ready"] = True
                self.state["queue_source"] = mode
                self.state["queue_total"] = q_total
                self.state["cursor"] = 0
                self.save_state()
                if notify_cb:
                    await notify_cb(f"📋 Индекс готов: <code>{q_total:,}</code> тайтлов в очереди. Начинаю выкачку карточек...")

            if int(self.state.get("queue_total") or 0) <= 0:
                self._current_stage = "idle"
                if notify_cb:
                    await notify_cb("⚠️ Очередь пуста — нечего выгружать.")
                return

            chunk_target = int(self.state.get("chunk_size") or 50000)
            concurrency = max(1, min(int(self.state.get("concurrency") or 5), 12))
            sem = asyncio.Semaphore(concurrency)

            part_num = int(self.state.get("next_part_number") or 1)
            jsonl_path, csv_path, jf, cf, cw = self._open_chunk_writers(part_num)
            self._current_stage = "harvesting"

            t_win_start = time.monotonic()
            t_win_done = 0
            last_save_ts = time.monotonic()
            cursor = int(self.state.get("cursor") or 0)

            while not self._stop_event.is_set():
                await self._pause_event.wait()
                if self._stop_event.is_set():
                    break

                batch_rows = self._read_queue_slice(cursor, max(50, concurrency * 10))
                if not batch_rows:
                    break

                async def _fetch_one(qrow):
                    _seq, kind, mtype, ref_id, i_rat, i_votes = qrow
                    async with sem:
                        if self._stop_event.is_set():
                            return None
                        if kind == "tmdb":
                            return await self.fetch_full_tmdb(
                                mtype,
                                int(ref_id),
                                imdb_rating_hint=i_rat,
                                imdb_votes_hint=i_votes,
                                cache_now=False,
                            )
                        return await self.fetch_by_imdb_id(
                            ref_id,
                            imdb_rating_hint=i_rat,
                            imdb_votes_hint=i_votes,
                            cache_now=False,
                        )

                results = await asyncio.gather(*[_fetch_one(r) for r in batch_rows], return_exceptions=True)
                ok_recs: list[dict[str, Any]] = []
                for res in results:
                    if isinstance(res, dict):
                        ok_recs.append(res)
                        jf.write(json.dumps(res, ensure_ascii=False, separators=(",", ":")) + "\n")
                        if cw:
                            cw.writerow(record_to_csv_row(res))
                        self._current_chunk_count += 1
                        self.state["harvested_total"] = int(self.state.get("harvested_total") or 0) + 1
                    elif res is not None:
                        self.state["failed_total"] = int(self.state.get("failed_total") or 0) + 1
                    else:
                        self.state["failed_total"] = int(self.state.get("failed_total") or 0) + 1

                cursor = int(batch_rows[-1][0])
                self.state["cursor"] = cursor
                t_win_done += len(batch_rows)
                elapsed = time.monotonic() - t_win_start
                if elapsed >= 2.0:
                    self._active_speed_rps = round(t_win_done / elapsed, 1)
                    t_win_start = time.monotonic()
                    t_win_done = 0

                # Update small UI browsing cache with sample (keep capped!)
                if ok_recs and self.cache_count() < self.max_cache_rows:
                    self._cache_put_many(ok_recs[:10])
                elif ok_recs and (self.state["harvested_total"] % 250 < len(ok_recs)):
                    self._cache_put_many(ok_recs[:2])

                if time.monotonic() - last_save_ts >= 10.0:
                    self.save_state()
                    last_save_ts = time.monotonic()

                # Flush completed chunk directly to Telegram & delete local temp files
                if self._current_chunk_count >= chunk_target or self._flush_requested:
                    self._flush_requested = False
                    jf.close()
                    if cf:
                        cf.close()
                    jf = cf = None
                    sent_count = self._current_chunk_count
                    await self._flush_chunk(
                        part_num=part_num,
                        records_count=sent_count,
                        jsonl_gz_path=jsonl_path,
                        csv_gz_path=csv_path,
                        target_chat_id=target_chat_id,
                        bot_client=bot_client,
                        user_client=user_client,
                        notify_cb=notify_cb,
                    )
                    part_num = int(self.state.get("next_part_number") or (part_num + 1))
                    jsonl_path, csv_path, jf, cf, cw = self._open_chunk_writers(part_num)
                    self._current_stage = "harvesting"

            # Final partial flush
            if jf:
                jf.close()
                jf = None
            if cf:
                cf.close()
                cf = None
            if self._current_chunk_count > 0 and jsonl_path:
                await self._flush_chunk(
                    part_num=part_num,
                    records_count=self._current_chunk_count,
                    jsonl_gz_path=jsonl_path,
                    csv_gz_path=csv_path,
                    target_chat_id=target_chat_id,
                    bot_client=bot_client,
                    user_client=user_client,
                    notify_cb=notify_cb,
                )
            else:
                self._cleanup_chunk_files([jsonl_path, csv_path])

            self._current_chunk_count = 0
            self._active_speed_rps = 0.0
            self._current_stage = "stopped" if self._stop_event.is_set() else "completed"
            self.save_state()
            if notify_cb and self._current_stage == "completed":
                await notify_cb(
                    f"🎉 <b>Выгрузка метаданных полностью завершена!</b>\n"
                    f"• Всего собрано: <code>{int(self.state.get('harvested_total') or 0):,}</code>\n"
                    f"• Отправлено файлов: <code>{int(self.state.get('batches_sent') or 0)}</code>\n"
                    f"• Общий объём архива: <code>{_format_bytes(int(self.state.get('total_uploaded_bytes') or 0))}</code>"
                )
        except asyncio.CancelledError:
            self._current_stage = "stopped"
            if jf:
                try:
                    jf.close()
                except Exception:
                    pass
            if cf:
                try:
                    cf.close()
                except Exception:
                    pass
            self._cleanup_chunk_files([jsonl_path, csv_path])
            self.save_state()
            raise
        except Exception as exc:
            logger.exception("Metadata harvest failed")
            self.state["last_error"] = str(exc)[:300]
            self._current_stage = "error"
            self._active_speed_rps = 0.0
            if jf:
                try:
                    jf.close()
                except Exception:
                    pass
            if cf:
                try:
                    cf.close()
                except Exception:
                    pass
            self._cleanup_chunk_files([jsonl_path, csv_path])
            self.save_state()
            if notify_cb:
                await notify_cb(f"❌ <b>Ошибка сборщика метаданных:</b> <code>{str(exc)[:260]}</code>")

    def get_public_status(self) -> dict[str, Any]:
        q_total = int(self.state.get("queue_total") or 0)
        cursor = int(self.state.get("cursor") or 0)
        pct = round((cursor / q_total) * 100, 2) if q_total > 0 else 0.0
        eta_sec = None
        if self.is_running() and not self.is_paused() and self._active_speed_rps > 0 and q_total > cursor:
            eta_sec = int((q_total - cursor) / self._active_speed_rps)

        # Estimate current temp disk footprint
        tmp_bytes = 0
        try:
            for name in os.listdir(self.work_dir):
                fp = os.path.join(self.work_dir, name)
                if os.path.isfile(fp):
                    tmp_bytes += os.path.getsize(fp)
        except OSError:
            pass
        cache_bytes = os.path.getsize(self.cache_db_file) if os.path.exists(self.cache_db_file) else 0

        return {
            "tmdb_configured": self.is_configured,
            "running": self.is_running(),
            "paused": self.is_paused(),
            "stage": self._current_stage,
            "source_mode": self.state.get("source_mode", "tmdb_popular"),
            "source_label": SOURCE_MODE_LABELS.get(str(self.state.get("source_mode")), "TMDB"),
            "chunk_size": int(self.state.get("chunk_size") or 50000),
            "export_csv": bool(self.state.get("export_csv", True)),
            "queue_total": q_total,
            "cursor": cursor,
            "progress_pct": pct,
            "harvested_total": int(self.state.get("harvested_total") or 0),
            "failed_total": int(self.state.get("failed_total") or 0),
            "current_chunk_count": self._current_chunk_count,
            "speed_rps": self._active_speed_rps,
            "eta_seconds": eta_sec,
            "batches_sent": int(self.state.get("batches_sent") or 0),
            "total_uploaded_bytes": int(self.state.get("total_uploaded_bytes") or 0),
            "total_uploaded_label": _format_bytes(int(self.state.get("total_uploaded_bytes") or 0)),
            "cache_rows": self.cache_count(),
            "disk_temp_bytes": tmp_bytes,
            "disk_temp_label": _format_bytes(tmp_bytes),
            "disk_cache_bytes": cache_bytes,
            "disk_cache_label": _format_bytes(cache_bytes),
            "last_error": str(self.state.get("last_error") or ""),
            "updated_at": str(self.state.get("updated_at") or ""),
            "batches": list(reversed(self.state.get("batches") or []))[:100],
            "schema_available": os.path.exists(self.schema_sql_path),
        }

    def read_schema_sql(self) -> str:
        if not os.path.exists(self.schema_sql_path):
            return ""
        with open(self.schema_sql_path, "r", encoding="utf-8") as f:
            return f.read()
