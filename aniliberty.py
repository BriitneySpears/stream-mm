#!/usr/bin/env python3
"""
AniLiberty (ex-AniLibria) API v1 client & isolated Telegram forum sync engine.

Design guarantees:
- Two explicit playback modes (NO hybrid mode):
    * "aniliberty" — catalog episodes play directly from AniLiberty HLS (.m3u8)
    * "telegram"   — catalog episodes play strictly from our isolated ANIME_FORUM_GROUP
- 100% isolated from existing BIN_CHANNEL / FORUM_GROUP / grabber.py.
- Default download quality is 1080p (with automatic 720p -> 480p fallback if missing),
  configurable to 720p or 1080p via the admin panel.
- Persistent pause / stop / resume state across restarts (anime_sync_state.json).
- Lossless remuxing (.m3u8 -> .mp4 via ffmpeg -c copy, no re-encoding) with
  pipelined prefetch of the next episode while uploading the current one.
"""

from __future__ import annotations

import asyncio
import gzip
import io
import ipaddress
import json
import logging
import os
import re
import shutil
import socket
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional
from urllib.parse import urljoin, urlparse

import aiohttp

logger = logging.getLogger("aniliberty")

DEFAULT_ANILIBERTY_API_BASES = (
    "https://aniliberty.top/api/v1",
    "https://anilibria.top/api/v1",
)
DEFAULT_ANILIBERTY_ASSET_HOST = "https://aniliberty.top"

ANIME_DEFAULT_TOPICS = ("Аниме", "Онгоинги", "Фильмы/OVA", "Постеры")
ANIME_POSTERS_TOPIC = "Постеры"
ANIME_CLOUD_STATE_MARKER = "KINOPLUS_ANIME_CLOUD_STATE"

VALID_PLAYBACK_MODES = ("aniliberty", "telegram")
VALID_QUALITIES = ("1080", "720")
VALID_PRIORITIES = ("popular", "ongoing", "recent")

MODE_LABELS = {
    "aniliberty": "AniLiberty (их сайт / HLS)",
    "telegram": "Наш Telegram (ANIME_FORUM_GROUP)",
}
PRIORITY_LABELS = {
    "popular": "Популярные",
    "ongoing": "Онгоинги",
    "recent": "Свежие",
}
STATUS_LABELS = {
    "idle": "Ожидание",
    "running": "Скачивание идёт",
    "paused": "На паузе",
    "stopped": "Остановлен",
    "completed": "Всё загружено",
    "error": "Ошибка",
}

_ALLOWED_API_HOSTS = {
    "aniliberty.top",
    "anilibria.top",
    "anilibria.tv",
    "www.anilibria.tv",
    "www.aniliberty.top",
    "www.anilibria.top",
}

_TMP_DIR = Path("tmp_anime_sync").resolve()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _format_bytes(num_bytes: int | float) -> str:
    val = float(max(0, num_bytes or 0))
    for unit in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if val < 1024.0 or unit == "ТБ":
            return f"{val:.1f} {unit}" if unit in ("МБ", "ГБ", "ТБ") else f"{int(val)} {unit}"
        val /= 1024.0
    return f"{val:.1f} ГБ"


def _atomic_write_json(path: str, payload: Any) -> None:
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, path)


def _is_safe_http_url(raw_url: str) -> bool:
    """Validate that URL uses http/https and does not point to loopback/private/link-local hosts."""
    s = str(raw_url or "").strip()
    if not s or len(s) > 2048:
        return False
    try:
        parsed = urlparse(s)
    except Exception:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or host in ("localhost", "ip6-localhost"):
        return False
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
            return False
    except ValueError:
        pass
    if host.endswith(".local") or host.endswith(".internal"):
        return False
    return True


def _is_safe_host_resolved(raw_url: str) -> bool:
    """Best-effort check preventing DNS resolution to private/loopback addresses."""
    if not _is_safe_http_url(raw_url):
        return False
    host = (urlparse(raw_url).hostname or "").strip().lower()
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except Exception:
        # Allow transient DNS errors to be handled by aiohttp/ffmpeg itself
        return True
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
                return False
        except Exception:
            continue
    return True


def _absolutize_asset(raw_path: Any, base_origin: str = DEFAULT_ANILIBERTY_ASSET_HOST) -> str:
    val = str(raw_path or "").strip()
    if not val:
        return ""
    if val.startswith(("http://", "https://")):
        return val if _is_safe_http_url(val) else ""
    if val.startswith("//"):
        cand = f"https:{val}"
        return cand if _is_safe_http_url(cand) else ""
    if not val.startswith("/"):
        val = "/" + val
    return urljoin(base_origin.rstrip("/") + "/", val.lstrip("/"))


def _safe_filename_slug(text: str, max_len: int = 64) -> str:
    s = re.sub(r"[^A-Za-z0-9._\-]+", "_", str(text or "").strip())
    s = re.sub(r"_+", "_", s).strip("._-")
    return (s[:max_len] if s else "anime")


_ANIME_CODE_RE = re.compile(r"^an-?0*(\d+)$", re.IGNORECASE)


def format_anime_code(num: int | str) -> str:
    """Format sequential anime ID as AN-000001."""
    return f"AN-{int(num):06d}"


def parse_anime_code_num(raw: str) -> int | None:
    """Parse AN-000001 / an-1 / AN000001 into its integer number (1)."""
    s = str(raw or "").strip()
    m = _ANIME_CODE_RE.match(s)
    if m:
        val = int(m.group(1))
        return val if val > 0 else None
    return None


def parse_aniliberty_identifier(raw: str) -> str:
    """
    Parse release ID or alias from user input or URL:
      - "9824" -> "9824"
      - "al_9824" / "al9824" -> "9824"
      - "vivy-fluorite-eyes-song" -> "vivy-fluorite-eyes-song"
      - "https://www.anilibria.tv/release/vivy-fluorite-eye039s-song.html" -> "vivy-fluorite-eye039s-song"
      - "https://aniliberty.top/anime/releases/release/vivy-fluorite-eyes-song/episodes" -> "vivy-fluorite-eyes-song"
    """
    s = str(raw or "").strip()
    if not s:
        return ""
    m_url = re.search(r"/anime/releases/release/([A-Za-z0-9._\-]+)", s, re.IGNORECASE)
    if m_url:
        return m_url.group(1).strip().rstrip("/")
    m_old = re.search(r"/release/([A-Za-z0-9._\-]+?)(?:\.html)?(?:[/?#]|$)", s, re.IGNORECASE)
    if m_old:
        return m_old.group(1).strip().rstrip("/")
    m_al = re.match(r"^al_?(\d+)$", s, re.IGNORECASE)
    if m_al:
        return m_al.group(1)
    if re.match(r"^[A-Za-z0-9._\-]{1,120}$", s):
        return s
    return ""


def _extract_poster_url(poster_obj: Any, base_origin: str) -> str:
    if isinstance(poster_obj, str):
        return _absolutize_asset(poster_obj, base_origin)
    if not isinstance(poster_obj, dict):
        return ""
    opt = poster_obj.get("optimized")
    if isinstance(opt, dict):
        for k in ("src", "preview", "thumbnail"):
            u = _absolutize_asset(opt.get(k), base_origin)
            if u:
                return u
    for k in ("src", "preview", "thumbnail"):
        u = _absolutize_asset(poster_obj.get(k), base_origin)
        if u:
            return u
    return ""


def _extract_hls_map(ep_raw: dict[str, Any]) -> dict[str, str]:
    """Extract normalized HLS URLs {'1080': url, '720': url, '480': url} from an AniLiberty v1 episode."""
    out: dict[str, str] = {}
    if not isinstance(ep_raw, dict):
        return out
    candidates: list[tuple[str, Any]] = [
        ("1080", ep_raw.get("hls_1080")),
        ("720", ep_raw.get("hls_720")),
        ("480", ep_raw.get("hls_480")),
    ]
    hls_obj = ep_raw.get("hls")
    if isinstance(hls_obj, dict):
        candidates.extend([
            ("1080", hls_obj.get("fhd") or hls_obj.get("1080") or hls_obj.get("hls_1080")),
            ("720", hls_obj.get("hd") or hls_obj.get("720") or hls_obj.get("hls_720")),
            ("480", hls_obj.get("sd") or hls_obj.get("480") or hls_obj.get("hls_480")),
        ])
    for q_key, raw_u in candidates:
        if q_key in out:
            continue
        u = str(raw_u or "").strip()
        if u.startswith("//"):
            u = f"https:{u}"
        if u and _is_safe_http_url(u):
            out[q_key] = u
    return out


def _pick_best_hls(hls_map: dict[str, str], preferred: str = "1080") -> tuple[str, str]:
    order = ("1080", "720", "480") if str(preferred) == "1080" else ("720", "1080", "480")
    for q in order:
        url = str((hls_map or {}).get(q) or "").strip()
        if url:
            return q, url
    return "", ""


def _extract_release_type_value(raw: dict[str, Any]) -> str:
    t_obj = raw.get("type")
    if isinstance(t_obj, dict):
        return str(t_obj.get("value") or t_obj.get("description") or "").strip().upper()
    return str(t_obj or "").strip().upper()


def _extract_age_rating(raw: dict[str, Any]) -> str | None:
    ar = raw.get("age_rating")
    if isinstance(ar, dict):
        lbl = str(ar.get("label") or ar.get("value") or "").strip()
        return lbl or None
    if isinstance(ar, str) and ar.strip():
        return ar.strip()
    return None


def _extract_genres(raw: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for g in raw.get("genres") or []:
        if isinstance(g, dict):
            name = str(g.get("name") or g.get("title") or "").strip()
        else:
            name = str(g or "").strip()
        if name and name not in out:
            out.append(name)
    return out


def _format_ordinal(val: Any) -> tuple[float, str]:
    """Return sortable float and clean string label for episode ordinal (supports 1, 2, 12.5)."""
    try:
        f = float(val)
        if f.is_integer():
            return f, str(int(f))
        return f, str(f).rstrip("0").rstrip(".")
    except Exception:
        s = str(val or "1").strip()
        return 1.0, s or "1"


def normalize_aniliberty_release(raw: dict[str, Any], *, base_origin: str = DEFAULT_ANILIBERTY_ASSET_HOST) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    rid = raw.get("id")
    if not rid or not str(rid).isdigit():
        return None
    rid_int = int(rid)
    name_obj = raw.get("name") if isinstance(raw.get("name"), dict) else {}
    title_ru = str(name_obj.get("main") or raw.get("title") or raw.get("alias") or f"Anime #{rid_int}").strip()
    title_en = str(name_obj.get("english") or name_obj.get("alternative") or "").strip() or None
    alias = str(raw.get("alias") or "").strip() or None

    year_val = raw.get("year")
    try:
        year_int = int(year_val) if year_val else None
    except Exception:
        year_int = None

    desc = str(raw.get("description") or "").strip() or None
    poster = _extract_poster_url(raw.get("poster"), base_origin)
    rel_type = _extract_release_type_value(raw)
    is_ongoing = bool(raw.get("is_ongoing"))
    is_in_production = bool(raw.get("is_in_production"))
    eps_total = raw.get("episodes_total")
    try:
        eps_total_int = int(eps_total) if eps_total is not None else None
    except Exception:
        eps_total_int = None

    fav_count = raw.get("added_in_users_favorites")
    try:
        fav_int = int(fav_count or 0)
    except Exception:
        fav_int = 0

    avg_dur = raw.get("average_duration_of_episode")
    try:
        runtime_int = int(avg_dur) if avg_dur else None
    except Exception:
        runtime_int = None

    updated_raw = str(raw.get("fresh_at") or raw.get("updated_at") or raw.get("created_at") or "").strip()
    episodes_norm: list[dict[str, Any]] = []
    seen_ords: set[str] = set()
    for ep in raw.get("episodes") or []:
        if not isinstance(ep, dict):
            continue
        sort_ord, ord_str = _format_ordinal(ep.get("ordinal") if ep.get("ordinal") is not None else ep.get("sort_order"))
        if ord_str in seen_ords:
            continue
        hls_map = _extract_hls_map(ep)
        if not hls_map:
            continue
        seen_ords.add(ord_str)
        ep_name = str(ep.get("name") or ep.get("name_english") or "").strip() or None
        ep_dur = ep.get("duration")
        try:
            dur_int = int(ep_dur) if ep_dur else None
        except Exception:
            dur_int = None
        ep_preview = _extract_poster_url(ep.get("preview"), base_origin)
        episodes_norm.append({
            "ordinal": ord_str,
            "sort_order": sort_ord,
            "number": int(sort_ord) if float(sort_ord).is_integer() else sort_ord,
            "name": ep_name,
            "duration": dur_int,
            "preview": ep_preview or None,
            "hls": hls_map,
        })

    episodes_norm.sort(key=lambda e: float(e.get("sort_order") or 0.0))

    return {
        "id": rid_int,
        "alias": alias,
        "title": title_ru,
        "original_title": title_en,
        "year": year_int,
        "description": desc,
        "poster": poster or None,
        "genres": _extract_genres(raw),
        "age_rating": _extract_age_rating(raw),
        "runtime": runtime_int,
        "release_type": rel_type,
        "is_ongoing": is_ongoing,
        "is_in_production": is_in_production,
        "episodes_total": eps_total_int,
        "favorites": fav_int,
        "updated_at": updated_raw or _utc_now_iso(),
        "episodes": episodes_norm,
    }


def _pick_anime_topic_name(rel: dict[str, Any]) -> str:
    if rel.get("is_ongoing"):
        return "Онгоинги"
    rtype = str(rel.get("release_type") or "").upper()
    if rtype in ("MOVIE", "OVA", "OAD", "SPECIAL", "WEB_MOVIE", "FILM"):
        return "Фильмы/OVA"
    return "Аниме"


def _ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def _format_duration_clock(seconds: int | float | None) -> str:
    try:
        s = int(round(float(seconds or 0)))
    except Exception:
        s = 0
    if s <= 0:
        return ""
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h > 0:
        return f"{h}:{m:02d}:{sec:02d}"
    return f"{m}:{sec:02d}"


async def _probe_video_and_thumb(
    video_path: Path,
    *,
    fallback_quality: str = "1080",
) -> tuple[int, int, int, Path | None]:
    """
    Probe duration/width/height via ffprobe and extract a compact JPEG thumbnail (<=320px wide)
    so Telegram displays a proper player preview + duration instead of 0:00 grey box.
    """
    default_h = 1080 if str(fallback_quality) == "1080" else (720 if str(fallback_quality) == "720" else 480)
    default_w = round(default_h * 16 / 9)
    duration = 0
    width = default_w
    height = default_h

    ffprobe_bin = shutil.which("ffprobe")
    if ffprobe_bin and video_path.exists():
        try:
            proc = await asyncio.create_subprocess_exec(
                ffprobe_bin,
                "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=width,height:format=duration",
                "-of", "json",
                str(video_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            out_b, _ = await asyncio.wait_for(proc.communicate(), timeout=12.0)
            if proc.returncode == 0 and out_b:
                info = json.loads(out_b.decode("utf-8", errors="ignore") or "{}")
                streams = info.get("streams") or []
                if streams and isinstance(streams[0], dict):
                    w_val = int(streams[0].get("width") or 0)
                    h_val = int(streams[0].get("height") or 0)
                    if w_val > 0 and h_val > 0:
                        width, height = w_val, h_val
                fmt = info.get("format") or {}
                d_val = float(fmt.get("duration") or 0.0)
                if d_val > 0:
                    duration = int(round(d_val))
        except Exception:
            pass

    thumb_path: Path | None = None
    if _ffmpeg_available() and video_path.exists():
        cand_thumb = video_path.with_suffix(".thumb.jpg")
        seek_s = 12.0 if duration > 30 else (max(1.0, duration * 0.25) if duration > 4 else 0.5)
        try:
            proc = await asyncio.create_subprocess_exec(
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel", "error",
                "-ss", f"{seek_s:.1f}",
                "-i", str(video_path),
                "-frames:v", "1",
                "-vf", "scale=320:-2",
                "-q:v", "4",
                str(cand_thumb),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await asyncio.wait_for(proc.communicate(), timeout=12.0)
            if proc.returncode == 0 and cand_thumb.exists() and 100 < cand_thumb.stat().st_size <= 200_000:
                thumb_path = cand_thumb
            elif cand_thumb.exists():
                cand_thumb.unlink(missing_ok=True)
        except Exception:
            try:
                if cand_thumb.exists():
                    cand_thumb.unlink()
            except Exception:
                pass

    return duration, width, height, thumb_path


_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


def _format_ffmpeg_error(stderr_bytes: bytes | None, returncode: int | None) -> str:
    txt = (stderr_bytes or b"").decode("utf-8", errors="ignore").strip()
    if not txt:
        return f"ffmpeg код {returncode}: ошибка загрузки HLS"
    # Keep lines with actual reason (e.g. HTTP 400/403/404) instead of long URL echoes
    lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
    useful = [
        ln for ln in lines
        if not ln.lower().startswith("error opening input file http")
    ]
    summary = " | ".join(useful[-2:] if useful else lines[-2:])
    if len(summary) > 220:
        summary = summary[-220:]
    return f"ffmpeg код {returncode}: {summary}"


async def _fetch_text_safe(session: aiohttp.ClientSession, url: str) -> tuple[str, str]:
    """Fetch small text (m3u8 playlist) following validated redirects. Returns (final_url, text)."""
    cur_url = url
    for _ in range(5):
        if not _is_safe_host_resolved(cur_url):
            raise ValueError("Небезопасный URL редиректа")
        async with session.get(cur_url, allow_redirects=False) as resp:
            if resp.status in (301, 302, 303, 307, 308):
                loc = resp.headers.get("Location") or ""
                if not loc:
                    raise RuntimeError(f"Пустой redirect ({resp.status})")
                cur_url = urljoin(cur_url, loc)
                continue
            if resp.status != 200:
                raise RuntimeError(f"HTTP {resp.status} при загрузке плейлиста")
            raw = await resp.read()
            if len(raw) > 5 * 1024 * 1024:
                raise RuntimeError("Слишком большой плейлист m3u8")
            return cur_url, raw.decode("utf-8", errors="ignore")
    raise RuntimeError("Слишком много редиректов плейлиста")


async def _fetch_bytes_safe(session: aiohttp.ClientSession, url: str, dest: Path, *, max_bytes: int = 80 * 1024 * 1024) -> int:
    """Download a single HLS segment/key safely into dest with retry."""
    last_err = ""
    for attempt in range(3):
        cur_url = url
        try:
            for _ in range(5):
                if not _is_safe_host_resolved(cur_url):
                    raise ValueError("Небезопасный URL сегмента")
                async with session.get(cur_url, allow_redirects=False) as resp:
                    if resp.status in (301, 302, 303, 307, 308):
                        loc = resp.headers.get("Location") or ""
                        if not loc:
                            raise RuntimeError(f"Пустой redirect ({resp.status})")
                        cur_url = urljoin(cur_url, loc)
                        continue
                    if resp.status != 200:
                        raise RuntimeError(f"HTTP {resp.status}")
                    total = 0
                    with open(dest, "wb") as f:
                        async for chunk in resp.content.iter_chunked(65536):
                            total += len(chunk)
                            if total > max_bytes:
                                raise RuntimeError("Сегмент превышает лимит")
                            f.write(chunk)
                    if total <= 0:
                        raise RuntimeError("Пустой сегмент")
                    return total
            raise RuntimeError("Слишком много редиректов сегмента")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            last_err = str(exc)[:160]
            try:
                if dest.exists():
                    dest.unlink()
            except Exception:
                pass
            await asyncio.sleep(0.8 * (attempt + 1))
    raise RuntimeError(f"Сегмент не скачался: {last_err}")


async def _download_hls_via_aiohttp(
    hls_url: str,
    output_path: Path,
    *,
    timeout_sec: int = 900,
) -> tuple[bool, str]:
    """
    Fallback HLS downloader: fetches .m3u8 and .ts segments via aiohttp (clean HTTP stack,
    browser headers) and runs ffmpeg strictly offline to remux into MP4 (-c copy).
    """
    seg_dir = (output_path.parent / f".segs_{output_path.stem}").resolve()
    if not str(seg_dir).startswith(str(_TMP_DIR) + os.sep):
        return False, "Небезопасная временная папка сегментов"
    if seg_dir.exists():
        shutil.rmtree(seg_dir, ignore_errors=True)
    seg_dir.mkdir(parents=True, exist_ok=True)

    headers = {
        "User-Agent": _BROWSER_UA,
        "Accept": "*/*",
        "Referer": "https://aniliberty.top/",
        "Origin": "https://aniliberty.top",
    }
    timeout = aiohttp.ClientTimeout(total=120, connect=20, sock_read=60)
    proc: asyncio.subprocess.Process | None = None
    try:
        async with aiohttp.ClientSession(headers=headers, timeout=timeout) as session:
            playlist_url, playlist_text = await _fetch_text_safe(session, hls_url)

            # Handle master playlist by picking the highest bandwidth variant
            if "#EXT-X-STREAM-INF" in playlist_text:
                p_lines = [ln.strip() for ln in playlist_text.splitlines() if ln.strip()]
                variants: list[tuple[int, str]] = []
                for idx_ln, ln in enumerate(p_lines):
                    if ln.startswith("#EXT-X-STREAM-INF") and idx_ln + 1 < len(p_lines):
                        next_ln = p_lines[idx_ln + 1]
                        if not next_ln.startswith("#"):
                            m_bw = re.search(r"BANDWIDTH=(\d+)", ln)
                            bw = int(m_bw.group(1)) if m_bw else 0
                            variants.append((bw, urljoin(playlist_url, next_ln)))
                if not variants:
                    return False, "Пустой master-плейлист HLS"
                variants.sort(key=lambda kv: kv[0], reverse=True)
                playlist_url, playlist_text = await _fetch_text_safe(session, variants[0][1])

            # Parse media playlist and schedule segment / key / map downloads
            out_lines: list[str] = []
            downloads: list[tuple[str, Path]] = []
            seg_idx = 0
            key_idx = 0
            uri_re = re.compile(r'URI="([^"]+)"')

            for raw_ln in playlist_text.splitlines():
                ln = raw_ln.strip()
                if not ln:
                    continue
                if ln.startswith("#EXT-X-KEY") or ln.startswith("#EXT-X-MAP"):
                    m_u = uri_re.search(ln)
                    if m_u:
                        remote_u = urljoin(playlist_url, m_u.group(1))
                        key_idx += 1
                        ext = ".mp4" if ln.startswith("#EXT-X-MAP") else ".key"
                        local_name = f"meta_{key_idx:04d}{ext}"
                        downloads.append((remote_u, seg_dir / local_name))
                        ln = uri_re.sub(f'URI="{local_name}"', ln, count=1)
                    out_lines.append(ln)
                elif ln.startswith("#"):
                    out_lines.append(ln)
                else:
                    remote_u = urljoin(playlist_url, ln)
                    seg_idx += 1
                    local_name = f"seg_{seg_idx:05d}.ts"
                    downloads.append((remote_u, seg_dir / local_name))
                    out_lines.append(local_name)

            if seg_idx == 0:
                return False, "В плейлисте HLS не найдены сегменты"

            local_m3u8 = seg_dir / "playlist.m3u8"
            local_m3u8.write_text("\n".join(out_lines) + "\n", encoding="utf-8")

            sem = asyncio.Semaphore(6)
            deadline = time.monotonic() + max(60.0, float(timeout_sec) - 90.0)

            async def _dl_job(r_url: str, dest_p: Path) -> None:
                async with sem:
                    if time.monotonic() > deadline:
                        raise asyncio.TimeoutError("Таймаут загрузки сегментов HLS")
                    await _fetch_bytes_safe(session, r_url, dest_p)

            await asyncio.gather(*(_dl_job(u, p) for u, p in downloads))

        # Offline lossless remux via ffmpeg (zero HTTP requests inside ffmpeg)
        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel", "error",
            "-allowed_extensions", "ALL",
            "-protocol_whitelist", "file,crypto,data",
            "-i", str(local_m3u8),
            "-c", "copy",
            "-bsf:a", "aac_adtstoasc",
            "-movflags", "+faststart",
            str(output_path),
        ]
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr_bytes = await asyncio.wait_for(proc.communicate(), timeout=180.0)
        if proc.returncode != 0:
            return False, _format_ffmpeg_error(stderr_bytes, proc.returncode)
        if not output_path.exists() or output_path.stat().st_size < 100_000:
            return False, "Локально собранный файл пустой или повреждён"
        return True, ""
    except asyncio.CancelledError:
        if proc and proc.returncode is None:
            try:
                proc.terminate()
                await asyncio.wait_for(proc.wait(), timeout=5.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        raise
    except Exception as exc:
        return False, f"HLS fallback: {str(exc)[:200]}"
    finally:
        shutil.rmtree(seg_dir, ignore_errors=True)


async def remux_hls_to_mp4(hls_url: str, output_path: Path, *, timeout_sec: int = 900) -> tuple[bool, str]:
    """
    Download HLS (.m3u8) and losslessly remux to MP4 via `ffmpeg -c copy`.
    Tries direct ffmpeg with browser headers (-icy 0, -seekable 0) first; if CDN rejects
    ffmpeg's HTTP client (e.g. HTTP 400 Bad Request), falls back to aiohttp segment download
    followed by offline ffmpeg remux.
    """
    if not _ffmpeg_available():
        return False, "ffmpeg не установлен на сервере (пересоберите Docker или установите apt install ffmpeg)"
    if not _is_safe_host_resolved(hls_url):
        return False, "Небезопасный URL потока"

    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if output_path.exists():
            output_path.unlink()
    except Exception:
        pass

    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel", "error",
        "-icy", "0",
        "-seekable", "0",
        "-user_agent", _BROWSER_UA,
        "-headers", "Accept: */*\r\nReferer: https://aniliberty.top/\r\nOrigin: https://aniliberty.top\r\n",
        "-allowed_extensions", "ALL",
        "-protocol_whitelist", "file,http,https,tcp,tls,crypto",
        "-reconnect", "1",
        "-reconnect_streamed", "1",
        "-reconnect_delay_max", "5",
        "-i", hls_url,
        "-c", "copy",
        "-bsf:a", "aac_adtstoasc",
        "-movflags", "+faststart",
        str(output_path),
    ]
    proc: asyncio.subprocess.Process | None = None
    first_err = ""
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr_bytes = await asyncio.wait_for(proc.communicate(), timeout=float(timeout_sec))
        if proc.returncode == 0 and output_path.exists() and output_path.stat().st_size >= 100_000:
            return True, ""
        first_err = _format_ffmpeg_error(stderr_bytes, proc.returncode)
    except asyncio.TimeoutError:
        if proc and proc.returncode is None:
            try:
                proc.kill()
                await proc.wait()
            except Exception:
                pass
        first_err = f"Таймаут скачивания ({timeout_sec}с)"
    except asyncio.CancelledError:
        if proc and proc.returncode is None:
            try:
                proc.terminate()
                await asyncio.wait_for(proc.wait(), timeout=5.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        raise
    except Exception as exc:
        first_err = str(exc)[:220]

    # Clean partial output before aiohttp fallback
    try:
        if output_path.exists():
            output_path.unlink()
    except Exception:
        pass

    logger.warning(f"Direct ffmpeg HLS failed ({first_err}); retrying via aiohttp segments fallback")
    fb_ok, fb_err = await _download_hls_via_aiohttp(hls_url, output_path, timeout_sec=timeout_sec)
    if fb_ok:
        return True, ""
    return False, f"{first_err} | {fb_err}"[:260]


class AniLibertyManager:
    """Self-contained AniLiberty catalog + isolated ANIME_FORUM_GROUP sync controller."""

    def __init__(
        self,
        *,
        api_base: str = "",
        catalog_file: str = "aniliberty_catalog.json",
        config_file: str = "anime_config.json",
        state_file: str = "anime_sync_state.json",
        topics_file: str = "anime_forum_topics.json",
        default_mode: str = "aniliberty",
        default_quality: str = "1080",
        on_catalog_changed: Optional[Callable[[], None]] = None,
        get_base_url: Optional[Callable[[], str]] = None,
    ) -> None:
        raw_base = str(api_base or "").strip().rstrip("/")
        if raw_base and _is_safe_http_url(raw_base):
            self.api_bases = (raw_base,) + tuple(b for b in DEFAULT_ANILIBERTY_API_BASES if b != raw_base)
        else:
            self.api_bases = DEFAULT_ANILIBERTY_API_BASES
        self.active_api_base = self.api_bases[0]
        self.asset_origin = DEFAULT_ANILIBERTY_ASSET_HOST

        self.catalog_file = catalog_file
        self.config_file = config_file
        self.state_file = state_file
        self.topics_file = topics_file
        self._on_catalog_changed = on_catalog_changed
        self._get_base_url = get_base_url

        self.version = 0
        self.catalog: dict[str, dict[str, Any]] = {}  # str(release_id) -> normalized release dict
        self.config: dict[str, Any] = {
            "playback_mode": default_mode if default_mode in VALID_PLAYBACK_MODES else "aniliberty",
            "quality": default_quality if default_quality in VALID_QUALITIES else "1080",
            "priority": "popular",
            "auto_meta_refresh": True,
            "updated_at": _utc_now_iso(),
        }
        self.state: dict[str, Any] = {
            "status": "idle",  # idle | running | paused | stopped | completed | error
            "current_release_id": None,
            "current_release_name": "",
            "current_episode": "",
            "current_total_episodes": 0,
            "current_step": "",
            "target_release_id": None,
            "downloaded_episodes": {},  # "{rid}:{ord}" -> {msg_id, storage, topic_id, quality, size, size_str, title, updated_at}
            "poster_messages": {},      # "{rid}" -> msg_id in ANIME_FORUM_GROUP
            "completed_releases": [],   # [rid_int, ...]
            "failed_episodes": {},      # "{rid}:{ord}" -> {rid, ord, title, error, retries, updated_at}
            "anime_id_map": {},         # "{rid}" -> int sequential number (1 -> AN-000001)
            "next_anime_num": 1,
            "cloud_msg_id": None,       # pinned KINOPLUS_ANIME_CLOUD_STATE message ID in ANIME_FORUM_GROUP
            "cloud_backup_at": "",
            "stats": {
                "total_episodes_done": 0,
                "total_bytes_uploaded": 0,
                "started_at": "",
                "last_activity_at": "",
                "last_error": "",
                "last_meta_sync_at": "",
            },
        }
        self._anime_num_to_rid: dict[int, int] = {}
        self.topics: dict[str, int] = {}  # topic_name -> thread_id in ANIME_FORUM_GROUP
        self._topics_chat_id: int | None = None
        self._last_topic_error: dict[str, str] = {}

        self._http_session: aiohttp.ClientSession | None = None
        self._sync_task: asyncio.Task | None = None
        self._pause_event = asyncio.Event()
        self._pause_event.set()  # not paused by default
        self._stop_event = asyncio.Event()
        self._meta_sync_running = False
        self._catalog_lock = asyncio.Lock()
        self._cloud_lock = asyncio.Lock()
        self._cloud_dirty: bool = False
        self._last_upload_worker: str = ""
        self._upload_pool_size: int = 0

        self.load_all()

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    def _bump_version(self) -> None:
        self.version += 1
        if callable(self._on_catalog_changed):
            try:
                self._on_catalog_changed()
            except Exception:
                pass

    def load_all(self) -> None:
        # Config
        try:
            if os.path.exists(self.config_file):
                with open(self.config_file, "r", encoding="utf-8") as f:
                    raw_cfg = json.load(f)
                if isinstance(raw_cfg, dict):
                    mode = str(raw_cfg.get("playback_mode") or "").strip().lower()
                    if mode in VALID_PLAYBACK_MODES:
                        self.config["playback_mode"] = mode
                    qual = str(raw_cfg.get("quality") or "").strip()
                    if qual in VALID_QUALITIES:
                        self.config["quality"] = qual
                    prio = str(raw_cfg.get("priority") or "").strip().lower()
                    if prio in VALID_PRIORITIES:
                        self.config["priority"] = prio
                    if "auto_meta_refresh" in raw_cfg:
                        self.config["auto_meta_refresh"] = bool(raw_cfg["auto_meta_refresh"])
                    if raw_cfg.get("updated_at"):
                        self.config["updated_at"] = str(raw_cfg["updated_at"])
        except Exception as e:
            logger.warning(f"Failed loading {self.config_file}: {e}")

        # Sync state
        try:
            if os.path.exists(self.state_file):
                with open(self.state_file, "r", encoding="utf-8") as f:
                    raw_st = json.load(f)
                if isinstance(raw_st, dict):
                    st = str(raw_st.get("status") or "idle")
                    # After restart, a previously running job shows as paused so user can resume cleanly
                    if st == "running":
                        st = "paused"
                    self.state["status"] = st
                    self.state["downloaded_episodes"] = (
                        dict(raw_st["downloaded_episodes"])
                        if isinstance(raw_st.get("downloaded_episodes"), dict)
                        else {}
                    )
                    self.state["poster_messages"] = (
                        dict(raw_st["poster_messages"])
                        if isinstance(raw_st.get("poster_messages"), dict)
                        else {}
                    )
                    self.state["completed_releases"] = (
                        [int(x) for x in raw_st["completed_releases"] if str(x).isdigit()]
                        if isinstance(raw_st.get("completed_releases"), list)
                        else []
                    )
                    self.state["failed_episodes"] = (
                        dict(raw_st["failed_episodes"])
                        if isinstance(raw_st.get("failed_episodes"), dict)
                        else {}
                    )
                    self.state["target_release_id"] = raw_st.get("target_release_id")
                    self.state["current_release_id"] = raw_st.get("current_release_id")
                    self.state["current_release_name"] = str(raw_st.get("current_release_name") or "")
                    self.state["current_episode"] = str(raw_st.get("current_episode") or "")
                    self.state["current_total_episodes"] = int(raw_st.get("current_total_episodes") or 0)
                    raw_id_map = raw_st.get("anime_id_map")
                    if isinstance(raw_id_map, dict):
                        clean_map: dict[str, int] = {}
                        rev_map: dict[int, int] = {}
                        max_n = 0
                        for k_rid, v_num in raw_id_map.items():
                            if str(k_rid).isdigit() and str(v_num).isdigit():
                                n_val = int(v_num)
                                if n_val > 0:
                                    clean_map[str(int(k_rid))] = n_val
                                    rev_map[n_val] = int(k_rid)
                                    if n_val > max_n:
                                        max_n = n_val
                        self.state["anime_id_map"] = clean_map
                        self._anime_num_to_rid = rev_map
                        self.state["next_anime_num"] = max(int(raw_st.get("next_anime_num") or 1), max_n + 1)
                    if raw_st.get("cloud_msg_id") and str(raw_st.get("cloud_msg_id")).isdigit():
                        self.state["cloud_msg_id"] = int(raw_st["cloud_msg_id"])
                    if raw_st.get("cloud_backup_at"):
                        self.state["cloud_backup_at"] = str(raw_st["cloud_backup_at"])
                    if isinstance(raw_st.get("stats"), dict):
                        self.state["stats"].update(raw_st["stats"])
                    self.state["stats"]["total_episodes_done"] = len(self.state["downloaded_episodes"])
        except Exception as e:
            logger.warning(f"Failed loading {self.state_file}: {e}")

        # Catalog
        try:
            if os.path.exists(self.catalog_file):
                with open(self.catalog_file, "r", encoding="utf-8") as f:
                    raw_cat = json.load(f)
                if isinstance(raw_cat, dict):
                    items_src = raw_cat.get("items") if isinstance(raw_cat.get("items"), dict) else raw_cat
                    loaded: dict[str, dict[str, Any]] = {}
                    for k, v in items_src.items():
                        if isinstance(v, dict) and str(k).isdigit():
                            loaded[str(k)] = v
                    self.catalog = loaded
                    # Ensure every loaded release has a permanent AN-XXXXXX code
                    if self._ensure_codes_for_catalog():
                        self.save_state()
                    logger.info(f"Loaded {len(self.catalog)} AniLiberty releases from {self.catalog_file}")
        except Exception as e:
            logger.warning(f"Failed loading {self.catalog_file}: {e}")

    def save_config(self) -> None:
        self.config["updated_at"] = _utc_now_iso()
        self._cloud_dirty = True
        try:
            _atomic_write_json(self.config_file, self.config)
        except Exception as e:
            logger.warning(f"Failed saving {self.config_file}: {e}")

    def save_state(self) -> None:
        self.state["stats"]["total_episodes_done"] = len(self.state["downloaded_episodes"])
        self.state["stats"]["last_activity_at"] = _utc_now_iso()
        self._cloud_dirty = True
        try:
            _atomic_write_json(self.state_file, self.state)
        except Exception as e:
            logger.warning(f"Failed saving {self.state_file}: {e}")

    def save_catalog(self) -> None:
        self._cloud_dirty = True
        try:
            _atomic_write_json(
                self.catalog_file,
                {"updated_at": _utc_now_iso(), "count": len(self.catalog), "items": self.catalog},
            )
        except Exception as e:
            logger.warning(f"Failed saving {self.catalog_file}: {e}")

    def load_topics_for_chat(self, chat_id: int | None) -> dict[str, int]:
        self._topics_chat_id = chat_id
        self.topics = {}
        if not chat_id:
            return self.topics
        try:
            if os.path.exists(self.topics_file):
                with open(self.topics_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict) and data.get("chat_id") == chat_id:
                    raw_t = data.get("topics") or {}
                    if isinstance(raw_t, dict):
                        self.topics = {str(k): int(v) for k, v in raw_t.items() if str(v).isdigit()}
        except Exception as e:
            logger.warning(f"Failed loading {self.topics_file}: {e}")
        return self.topics

    def save_topics_for_chat(self, chat_id: int | None) -> None:
        if not chat_id:
            return
        self._cloud_dirty = True
        try:
            _atomic_write_json(self.topics_file, {"chat_id": int(chat_id), "topics": self.topics})
        except Exception as e:
            logger.warning(f"Failed saving {self.topics_file}: {e}")

    # ------------------------------------------------------------------
    # Telegram Cloud Snapshot & Rescan (Zero-File Migration!)
    # ------------------------------------------------------------------
    def export_cloud_snapshot_bytes(self) -> bytes:
        payload = {
            "schema": 1,
            "marker": ANIME_CLOUD_STATE_MARKER,
            "exported_at": _utc_now_iso(),
            "config": self.config,
            "state": self.state,
            "topics_chat_id": self._topics_chat_id,
            "topics": self.topics,
            "catalog": self.catalog,
        }
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return gzip.compress(raw, compresslevel=6)

    def import_cloud_snapshot_bytes(self, raw_bytes: bytes, *, source_msg_id: int | None = None) -> dict[str, int]:
        if not raw_bytes or len(raw_bytes) > 35 * 1024 * 1024:
            raise ValueError("Недопустимый размер снимка базы")
        try:
            text_bytes = gzip.decompress(raw_bytes) if raw_bytes[:2] == b"\x1f\x8b" else raw_bytes
        except Exception:
            text_bytes = raw_bytes
        data = json.loads(text_bytes.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Неверный формат снимка базы")

        # 1) Config
        raw_cfg = data.get("config")
        if isinstance(raw_cfg, dict):
            mode = str(raw_cfg.get("playback_mode") or "").strip().lower()
            if mode in VALID_PLAYBACK_MODES:
                self.config["playback_mode"] = mode
            qual = str(raw_cfg.get("quality") or "").strip()
            if qual in VALID_QUALITIES:
                self.config["quality"] = qual
            prio = str(raw_cfg.get("priority") or "").strip().lower()
            if prio in VALID_PRIORITIES:
                self.config["priority"] = prio
            if "auto_meta_refresh" in raw_cfg:
                self.config["auto_meta_refresh"] = bool(raw_cfg["auto_meta_refresh"])

        # 2) Catalog (keep/merge so fresher local catalog is never wiped)
        raw_cat = data.get("catalog")
        if isinstance(raw_cat, dict):
            for k, v in raw_cat.items():
                if isinstance(v, dict) and str(k).isdigit():
                    sk = str(k)
                    if sk not in self.catalog or len(v.get("episodes") or []) >= len(self.catalog[sk].get("episodes") or []):
                        self.catalog[sk] = v

        # 3) Topics
        raw_topics = data.get("topics")
        if isinstance(raw_topics, dict):
            for tk, tv in raw_topics.items():
                if str(tv).isdigit():
                    self.topics[str(tk)] = int(tv)
        if data.get("topics_chat_id") and not self._topics_chat_id:
            self._topics_chat_id = int(data["topics_chat_id"])

        # 4) State (merge downloaded episodes, posters, anime_id_map)
        raw_st = data.get("state")
        if isinstance(raw_st, dict):
            st_status = str(raw_st.get("status") or "idle")
            if st_status == "running":
                st_status = "paused"
            if self.state.get("status") in ("idle", "", None) or len(raw_st.get("downloaded_episodes") or {}) >= len(self.state["downloaded_episodes"]):
                self.state["status"] = st_status
                self.state["current_release_id"] = raw_st.get("current_release_id")
                self.state["current_release_name"] = str(raw_st.get("current_release_name") or "")
                self.state["current_episode"] = str(raw_st.get("current_episode") or "")
                self.state["current_total_episodes"] = int(raw_st.get("current_total_episodes") or 0)
                self.state["target_release_id"] = raw_st.get("target_release_id")

            if isinstance(raw_st.get("downloaded_episodes"), dict):
                for ek, ev in raw_st["downloaded_episodes"].items():
                    if isinstance(ev, dict) and ek not in self.state["downloaded_episodes"]:
                        self.state["downloaded_episodes"][str(ek)] = ev

            if isinstance(raw_st.get("poster_messages"), dict):
                for pk, pv in raw_st["poster_messages"].items():
                    if str(pv).isdigit() and str(pk) not in self.state["poster_messages"]:
                        self.state["poster_messages"][str(pk)] = int(pv)

            if isinstance(raw_st.get("completed_releases"), list):
                done_set = set(int(x) for x in self.state["completed_releases"] if str(x).isdigit())
                for x in raw_st["completed_releases"]:
                    if str(x).isdigit():
                        done_set.add(int(x))
                self.state["completed_releases"] = sorted(done_set)

            if isinstance(raw_st.get("failed_episodes"), dict) and not self.state["failed_episodes"]:
                self.state["failed_episodes"] = dict(raw_st["failed_episodes"])

            if isinstance(raw_st.get("anime_id_map"), dict):
                for k_rid, v_num in raw_st["anime_id_map"].items():
                    if str(k_rid).isdigit() and str(v_num).isdigit():
                        sk_rid = str(int(k_rid))
                        nv = int(v_num)
                        if nv > 0 and sk_rid not in self.state["anime_id_map"]:
                            self.state["anime_id_map"][sk_rid] = nv

            if isinstance(raw_st.get("stats"), dict):
                prev_bytes = int(self.state["stats"].get("total_bytes_uploaded") or 0)
                snap_bytes = int(raw_st["stats"].get("total_bytes_uploaded") or 0)
                if snap_bytes > prev_bytes:
                    self.state["stats"]["total_bytes_uploaded"] = snap_bytes
                for k_st in ("started_at", "last_meta_sync_at"):
                    if not self.state["stats"].get(k_st) and raw_st["stats"].get(k_st):
                        self.state["stats"][k_st] = raw_st["stats"][k_st]

            if raw_st.get("cloud_msg_id") and str(raw_st["cloud_msg_id"]).isdigit():
                self.state["cloud_msg_id"] = int(raw_st["cloud_msg_id"])
            if raw_st.get("cloud_backup_at"):
                self.state["cloud_backup_at"] = str(raw_st["cloud_backup_at"])

        if source_msg_id:
            self.state["cloud_msg_id"] = int(source_msg_id)
        if data.get("exported_at"):
            self.state["cloud_backup_at"] = str(data["exported_at"])

        # Rebuild reverse AN-code index & ensure codes for catalog
        rev_map: dict[int, int] = {}
        max_n = 0
        for k_rid, v_num in list(self.state.get("anime_id_map", {}).items()):
            if str(k_rid).isdigit() and str(v_num).isdigit():
                nv = int(v_num)
                if nv > 0:
                    rev_map[nv] = int(k_rid)
                    if nv > max_n:
                        max_n = nv
        self._anime_num_to_rid = rev_map
        self.state["next_anime_num"] = max(int(self.state.get("next_anime_num") or 1), max_n + 1)
        self._ensure_codes_for_catalog()

        # Persist restored data locally without looping dirty flag endlessly
        self.save_config()
        self.save_state()
        self.save_catalog()
        if self._topics_chat_id and self.topics:
            self.save_topics_for_chat(self._topics_chat_id)
        self._cloud_dirty = False
        self._bump_version()
        return {
            "releases": len(self.catalog),
            "episodes": len(self.state["downloaded_episodes"]),
            "codes": len(self.state["anime_id_map"]),
        }

    async def save_cloud_snapshot(
        self,
        *,
        bot_client: Any,
        anime_chat_id: int | None,
        force: bool = False,
    ) -> tuple[bool, str]:
        if not anime_chat_id or bot_client is None:
            return False, "Не задана ANIME_FORUM_GROUP"
        if not force and not self._cloud_dirty:
            return True, "Без изменений"

        async with self._cloud_lock:
            now_iso = _utc_now_iso()
            self.state["cloud_backup_at"] = now_iso
            snap_bytes = self.export_cloud_snapshot_bytes()
            bio = io.BytesIO(snap_bytes)
            bio.name = "kinoplus_anime_state.json.gz"

            cap = (
                f"☁️ <b>{ANIME_CLOUD_STATE_MARKER}</b>\n"
                f"🎬 Релизов: <code>{len(self.catalog)}</code> • Серий: <code>{len(self.state['downloaded_episodes'])}</code> • Кодов: <code>{len(self.state['anime_id_map'])}</code>\n"
                f"📦 Режим: <code>{self.playback_mode}</code> • Качество: <code>{self.quality}p</code>\n"
                f"🕒 Обновлено: <code>{now_iso[:19].replace('T', ' ')} UTC</code>\n"
                f"<i>Служебный облачный бэкап для переноса сервера — не удаляйте.</i>"
            )

            old_mid = self.state.get("cloud_msg_id")
            sent_msg = None
            if old_mid:
                try:
                    sent_msg = await bot_client.edit_message(
                        int(anime_chat_id),
                        int(old_mid),
                        cap,
                        file=bio,
                        parse_mode="html",
                        link_preview=False,
                    )
                except Exception as ee:
                    logger.debug(f"Cloud snapshot edit_message fallback for ANIME_FORUM_GROUP: {ee}")
                    sent_msg = None

            if sent_msg is None:
                bio = io.BytesIO(snap_bytes)
                bio.name = "kinoplus_anime_state.json.gz"
                sent_msg = await bot_client.send_file(
                    int(anime_chat_id),
                    bio,
                    caption=cap,
                    parse_mode="html",
                    force_document=True,
                )
                try:
                    await bot_client.pin_message(int(anime_chat_id), int(sent_msg.id), notify=False)
                except Exception:
                    pass
                if old_mid and int(old_mid) != int(sent_msg.id):
                    try:
                        await bot_client.delete_messages(int(anime_chat_id), [int(old_mid)])
                    except Exception:
                        pass

            if sent_msg:
                self.state["cloud_msg_id"] = int(sent_msg.id)
                self._save_state_quiet()
                self._cloud_dirty = False
                return True, f"☁️ Сохранено в Telegram ({_format_bytes(len(snap_bytes))})"
            return False, "Не удалось отправить снимок"

    def _save_state_quiet(self) -> None:
        self.state["stats"]["total_episodes_done"] = len(self.state["downloaded_episodes"])
        try:
            _atomic_write_json(self.state_file, self.state)
        except Exception:
            pass

    async def restore_cloud_snapshot(
        self,
        *,
        bot_client: Any,
        anime_chat_id: int | None,
        fallback_client: Any = None,
    ) -> tuple[bool, str]:
        if not anime_chat_id or (bot_client is None and fallback_client is None):
            return False, "Не задана ANIME_FORUM_GROUP"

        clients_to_try = [c for c in (bot_client, fallback_client) if c is not None]
        for cl in clients_to_try:
            cand_ids: list[int] = []
            if self.state.get("cloud_msg_id") and str(self.state["cloud_msg_id"]).isdigit():
                cand_ids.append(int(self.state["cloud_msg_id"]))
            try:
                from telethon.tl.functions.channels import GetFullChannelRequest  # type: ignore

                full = await asyncio.wait_for(cl(GetFullChannelRequest(int(anime_chat_id))), timeout=12.0)
                pin_id = getattr(getattr(full, "full_chat", None), "pinned_msg_id", None)
                if pin_id and int(pin_id) not in cand_ids:
                    cand_ids.insert(0, int(pin_id))
            except Exception:
                pass
            try:
                from telethon.tl.types import InputMessagePinned  # type: ignore

                pin_msg = await asyncio.wait_for(
                    cl.get_messages(int(anime_chat_id), ids=InputMessagePinned()),
                    timeout=12.0,
                )
                if pin_msg and getattr(pin_msg, "id", None) and int(pin_msg.id) not in cand_ids:
                    cand_ids.insert(0, int(pin_msg.id))
            except Exception:
                pass

            for mid in cand_ids:
                try:
                    msg = await asyncio.wait_for(cl.get_messages(int(anime_chat_id), ids=mid), timeout=15.0)
                    if not msg:
                        continue
                    txt = (getattr(msg, "raw_text", None) or getattr(msg, "text", None) or "")
                    if ANIME_CLOUD_STATE_MARKER not in txt or not getattr(msg, "media", None):
                        continue
                    media_target = getattr(msg, "media", None) or msg
                    raw_bytes = await asyncio.wait_for(cl.download_media(media_target, file=bytes), timeout=35.0)
                    if not raw_bytes and media_target is not msg:
                        raw_bytes = await asyncio.wait_for(cl.download_media(msg, file=bytes), timeout=35.0)
                    if raw_bytes:
                        stats = self.import_cloud_snapshot_bytes(raw_bytes, source_msg_id=int(msg.id))
                        return True, (
                            f"✅ Восстановлено из Telegram: релизов {stats['releases']}, "
                            f"серий {stats['episodes']}, кодов {stats['codes']}"
                        )
                except Exception as e:
                    logger.warning(f"Anime cloud restore check on msg {mid} failed: {e}")
        return False, "Облачный снимок не найден в закрепе ANIME_FORUM_GROUP"

    async def rescan_anime_group(
        self,
        *,
        bot_client: Any,
        anime_chat_id: int | None,
        fallback_client: Any = None,
    ) -> dict[str, Any]:
        """
        Scan ANIME_FORUM_GROUP message history to recover topics, cloud backup snapshot,
        posters, AN-codes, and downloaded episodes directly from Telegram messages.
        """
        res: dict[str, Any] = {
            "topics": 0,
            "posters": 0,
            "episodes": 0,
            "snapshot": 0,
            "scanned": 0,
            "error": "",
            "source": "bot",
        }
        if not anime_chat_id or (bot_client is None and fallback_client is None):
            res["error"] = "Не задана ANIME_FORUM_GROUP или клиент Telegram"
            return res

        chat_id = int(anime_chat_id)
        latest_snap: tuple[int, Any, Any] | None = None

        re_al = re.compile(r"#al(\d+)\b", re.IGNORECASE)
        re_ep = re.compile(r"\bs1e([0-9]+(?:\.[0-9]+)?)\b", re.IGNORECASE)
        re_an = re.compile(r"\bAN-(\d+)\b", re.IGNORECASE)
        re_q = re.compile(r"\b(1080|720|480)p\b", re.IGNORECASE)

        def _process_msg(msg: Any, owner_client: Any = None) -> None:
            nonlocal latest_snap
            if not msg:
                return
            res["scanned"] += 1

            action = getattr(msg, "action", None)
            if action is not None and type(action).__name__ == "MessageActionTopicCreate":
                t_title = (getattr(action, "title", None) or "").strip()
                if t_title:
                    self.topics[t_title] = int(msg.id)
                    res["topics"] += 1

            txt = (getattr(msg, "raw_text", None) or getattr(msg, "text", None) or "")
            if ANIME_CLOUD_STATE_MARKER in txt and getattr(msg, "media", None):
                if latest_snap is None or int(msg.id) >= latest_snap[0]:
                    latest_snap = (int(msg.id), msg, owner_client)
                return

            m_al = re_al.search(txt)
            if not m_al:
                return
            rid = int(m_al.group(1))
            rid_key = str(rid)

            m_an = re_an.search(txt)
            if m_an:
                an_num = int(m_an.group(1))
                if an_num > 0 and rid_key not in self.state["anime_id_map"]:
                    self.state["anime_id_map"][rid_key] = an_num
                    self._anime_num_to_rid[an_num] = rid
                    if an_num >= int(self.state.get("next_anime_num") or 1):
                        self.state["next_anime_num"] = an_num + 1

            m_ep = re_ep.search(txt)
            doc_obj = getattr(getattr(msg, "media", None), "document", None) or getattr(msg, "document", None)
            has_video = bool(getattr(msg, "video", None) or (doc_obj and str(getattr(doc_obj, "mime_type", "")).startswith("video/")))
            if m_ep and (has_video or getattr(msg, "media", None)):
                ord_str = m_ep.group(1)
                ep_key = f"{rid}:{ord_str}"
                if ep_key not in self.state["downloaded_episodes"]:
                    mq = re_q.search(txt)
                    q_val = mq.group(1) if mq else self.quality
                    fsize = int(getattr(doc_obj, "size", 0) or 0)
                    r_to = getattr(msg, "reply_to", None)
                    tid = getattr(r_to, "reply_to_top_id", None) or getattr(r_to, "reply_to_msg_id", None)
                    self.state["downloaded_episodes"][ep_key] = {
                        "msg_id": int(msg.id),
                        "storage": "anime",
                        "topic_id": int(tid) if tid else None,
                        "quality": q_val,
                        "size": fsize,
                        "size_str": _format_bytes(fsize) if fsize else "",
                        "title": "",
                        "updated_at": _utc_now_iso(),
                    }
                    res["episodes"] += 1
            elif getattr(msg, "photo", None) and rid_key not in self.state["poster_messages"]:
                self.state["poster_messages"][rid_key] = int(msg.id)
                res["posters"] += 1

        # 0) Check pinned snapshot first so we also discover pinned_msg_id as an upper bound
        known_ids: list[int] = [
            int(v) for v in self.topics.values() if str(v).isdigit()
        ] + [
            int(v.get("msg_id"))
            for v in (self.state.get("downloaded_episodes") or {}).values()
            if isinstance(v, dict) and str(v.get("msg_id") or "").isdigit()
        ] + [
            int(v) for v in (self.state.get("poster_messages") or {}).values() if str(v).isdigit()
        ]
        if self.state.get("cloud_msg_id") and str(self.state["cloud_msg_id"]).isdigit():
            known_ids.append(int(self.state["cloud_msg_id"]))

        active_bot = bot_client
        if active_bot is not None:
            try:
                from telethon.tl.functions.channels import GetFullChannelRequest  # type: ignore

                full = await asyncio.wait_for(active_bot(GetFullChannelRequest(chat_id)), timeout=12.0)
                pin_id = getattr(getattr(full, "full_chat", None), "pinned_msg_id", None)
                if pin_id and str(pin_id).isdigit():
                    known_ids.append(int(pin_id))
                    pin_m = await asyncio.wait_for(active_bot.get_messages(chat_id, ids=int(pin_id)), timeout=12.0)
                    if pin_m:
                        p_txt = (getattr(pin_m, "raw_text", None) or getattr(pin_m, "text", None) or "")
                        if ANIME_CLOUD_STATE_MARKER in p_txt and getattr(pin_m, "media", None):
                            latest_snap = (int(pin_m.id), pin_m, active_bot)
            except Exception as pe:
                logger.debug(f"rescan_anime_group pinned precheck: {pe}")

        max_known_id = max(known_ids, default=0)

        # 1) Try bot_client scan in 100-message batches
        bot_err = ""
        if active_bot is not None:
            target_entity: Any = chat_id
            try:
                if hasattr(active_bot, "get_input_entity"):
                    target_entity = await asyncio.wait_for(active_bot.get_input_entity(chat_id), timeout=12.0)
            except Exception as ee:
                logger.debug(f"rescan_anime_group get_input_entity note: {ee}")

            batch_size = 100
            current_start = 1
            empty_batches = 0
            while True:
                ids = list(range(current_start, current_start + batch_size))
                try:
                    msgs = await asyncio.wait_for(active_bot.get_messages(target_entity, ids=ids), timeout=25.0)
                except Exception as e:
                    wait_s = getattr(e, "seconds", None)
                    if wait_s is not None:
                        await asyncio.sleep(min(int(wait_s) + 1, 60))
                        continue
                    bot_err = f"{type(e).__name__}: {str(e)[:180]}"
                    logger.warning(f"rescan_anime_group bot batch {current_start} failed: {bot_err}")
                    break

                found_in_batch = False
                for msg in (msgs or []):
                    if not msg:
                        continue
                    found_in_batch = True
                    _process_msg(msg, active_bot)

                if found_in_batch:
                    empty_batches = 0
                else:
                    empty_batches += 1
                    if current_start > max_known_id and empty_batches >= 3:
                        break
                    if current_start >= 10000 and res["scanned"] == 0:
                        break
                current_start += batch_size

        # 2) Fallback to user_client.iter_messages if bot_client failed or saw 0 messages
        if res["scanned"] == 0 and fallback_client is not None:
            try:
                use_fb = True
                if hasattr(fallback_client, "is_connected") and not fallback_client.is_connected():
                    use_fb = False
                if use_fb and hasattr(fallback_client, "is_user_authorized"):
                    use_fb = bool(await asyncio.wait_for(fallback_client.is_user_authorized(), timeout=10.0))
                if use_fb:
                    res["source"] = "user"
                    bot_err = ""
                    if hasattr(fallback_client, "iter_messages"):
                        async for msg in fallback_client.iter_messages(chat_id, limit=None):
                            _process_msg(msg, fallback_client)
                    else:
                        msgs_fb = await asyncio.wait_for(
                            fallback_client.get_messages(chat_id, ids=list(range(1, max(max_known_id, 200) + 1))),
                            timeout=25.0,
                        )
                        for msg in (msgs_fb or []):
                            _process_msg(msg, fallback_client)
            except Exception as fbe:
                fb_err = f"{type(fbe).__name__}: {str(fbe)[:180]}"
                logger.warning(f"rescan_anime_group fallback_client failed: {fb_err}")
                if not bot_err:
                    bot_err = fb_err

        if bot_err and res["scanned"] == 0:
            res["error"] = bot_err

        if latest_snap is not None:
            snap_id, snap_msg, snap_owner = latest_snap
            snap_bytes = None
            last_snap_err = ""
            # 1) Try downloading directly via the exact client that owns snap_msg (using msg.media first to avoid PeerChannel refresh)
            if snap_owner is not None:
                try:
                    media_obj = getattr(snap_msg, "media", None) or snap_msg
                    snap_bytes = await asyncio.wait_for(snap_owner.download_media(media_obj, file=bytes), timeout=35.0)
                    if not snap_bytes and media_obj is not snap_msg:
                        snap_bytes = await asyncio.wait_for(snap_owner.download_media(snap_msg, file=bytes), timeout=35.0)
                except Exception as se1:
                    last_snap_err = f"{type(se1).__name__}: {str(se1)[:140]}"
            # 2) Fallback: re-fetch the snapshot message on another client (never mix Message objects across clients)
            if not snap_bytes:
                for alt_cl in (active_bot, fallback_client):
                    if alt_cl is None or alt_cl is snap_owner:
                        continue
                    try:
                        fresh_msg = await asyncio.wait_for(alt_cl.get_messages(chat_id, ids=snap_id), timeout=15.0)
                        if fresh_msg and getattr(fresh_msg, "media", None):
                            media_obj = getattr(fresh_msg, "media", None) or fresh_msg
                            snap_bytes = await asyncio.wait_for(alt_cl.download_media(media_obj, file=bytes), timeout=35.0)
                            if not snap_bytes and media_obj is not fresh_msg:
                                snap_bytes = await asyncio.wait_for(alt_cl.download_media(fresh_msg, file=bytes), timeout=35.0)
                            if snap_bytes:
                                break
                    except Exception as se2:
                        last_snap_err = f"{type(se2).__name__}: {str(se2)[:140]}"

            if snap_bytes:
                try:
                    self.import_cloud_snapshot_bytes(snap_bytes, source_msg_id=snap_id)
                    res["snapshot"] = 1
                except Exception as ie:
                    last_snap_err = f"{type(ie).__name__}: {str(ie)[:140]}"
            if res["snapshot"] == 0 and last_snap_err and not res["error"]:
                logger.warning(f"rescan_anime_group snapshot import error: {last_snap_err}")
                res["error"] = f"Снимок: {last_snap_err}"

        self._topics_chat_id = chat_id
        self.save_topics_for_chat(chat_id)
        self.save_state()
        self._bump_version()
        return res

    # ------------------------------------------------------------------
    # Properties & config mutators
    # ------------------------------------------------------------------
    @property
    def playback_mode(self) -> str:
        m = str(self.config.get("playback_mode") or "aniliberty").lower()
        return m if m in VALID_PLAYBACK_MODES else "aniliberty"

    @property
    def quality(self) -> str:
        q = str(self.config.get("quality") or "1080")
        return q if q in VALID_QUALITIES else "1080"

    @property
    def priority(self) -> str:
        p = str(self.config.get("priority") or "popular").lower()
        return p if p in VALID_PRIORITIES else "popular"

    def set_playback_mode(self, mode: str) -> str:
        m = str(mode or "").strip().lower()
        if m not in VALID_PLAYBACK_MODES:
            raise ValueError(f"Unsupported mode: {mode}")
        self.config["playback_mode"] = m
        self.save_config()
        self._bump_version()
        return m

    def set_quality(self, qual: str) -> str:
        q = str(qual or "").strip()
        if q not in VALID_QUALITIES:
            raise ValueError(f"Unsupported quality: {qual}")
        self.config["quality"] = q
        self.save_config()
        self._bump_version()
        return q

    def set_priority(self, prio: str) -> str:
        p = str(prio or "").strip().lower()
        if p not in VALID_PRIORITIES:
            raise ValueError(f"Unsupported priority: {prio}")
        self.config["priority"] = p
        self.save_config()
        return p

    def is_sync_running(self) -> bool:
        return self._sync_task is not None and not self._sync_task.done()

    def is_meta_sync_running(self) -> bool:
        return self._meta_sync_running

    # ------------------------------------------------------------------
    # Sequential AN-000001 ID assignment & resolution
    # ------------------------------------------------------------------
    def _ensure_codes_for_catalog(self) -> bool:
        changed = False
        for rid_s in sorted(self.catalog.keys(), key=lambda x: int(x) if x.isdigit() else 0):
            if rid_s.isdigit() and rid_s not in self.state["anime_id_map"]:
                self._assign_anime_code_no_save(int(rid_s))
                changed = True
        return changed

    def _assign_anime_code_no_save(self, rid: int | str) -> str:
        rid_key = str(int(rid))
        id_map = self.state.setdefault("anime_id_map", {})
        existing = id_map.get(rid_key)
        if existing and int(existing) > 0:
            return format_anime_code(int(existing))
        next_num = max(1, int(self.state.get("next_anime_num") or 1))
        while next_num in self._anime_num_to_rid:
            next_num += 1
        id_map[rid_key] = next_num
        self._anime_num_to_rid[next_num] = int(rid_key)
        self.state["next_anime_num"] = next_num + 1
        return format_anime_code(next_num)

    def assign_anime_code(self, rid: int | str) -> str:
        rid_key = str(int(rid))
        had = rid_key in self.state.get("anime_id_map", {})
        code = self._assign_anime_code_no_save(rid)
        if not had:
            self.save_state()
        return code

    def get_anime_code(self, rid: int | str) -> str:
        return self.assign_anime_code(rid)

    def resolve_release_id_by_code(self, raw: str) -> int | None:
        s = str(raw or "").strip()
        num = parse_anime_code_num(s)
        if num is not None:
            rid = self._anime_num_to_rid.get(num)
            if rid is not None:
                return rid
            # Rebuild reverse index just in case
            for k_rid, v_num in (self.state.get("anime_id_map") or {}).items():
                if int(v_num) == num:
                    self._anime_num_to_rid[num] = int(k_rid)
                    return int(k_rid)
            return None
        m_al = re.match(r"^al_?(\d+)$", s, re.IGNORECASE)
        if m_al:
            return int(m_al.group(1))
        return None

    # ------------------------------------------------------------------
    # HTTP API client
    # ------------------------------------------------------------------
    async def _get_session(self) -> aiohttp.ClientSession:
        if self._http_session is None or self._http_session.closed:
            timeout = aiohttp.ClientTimeout(total=30.0, connect=10.0)
            headers = {
                "User-Agent": "KinoPlus-AnimeSync/1.0 (+https://ikino.plus)",
                "Accept": "application/json",
            }
            self._http_session = aiohttp.ClientSession(timeout=timeout, headers=headers)
        return self._http_session

    async def close(self) -> None:
        if self.is_sync_running():
            self.stop()
            try:
                await asyncio.wait_for(self._sync_task, timeout=5.0)
            except Exception:
                pass
        if self._http_session and not self._http_session.closed:
            try:
                await self._http_session.close()
            except Exception:
                pass

    async def _api_get_json(self, path: str, params: dict[str, Any] | None = None) -> tuple[Any | None, str]:
        sess = await self._get_session()
        last_err = ""
        bases = (self.active_api_base,) + tuple(b for b in self.api_bases if b != self.active_api_base)
        rel_path = path if path.startswith("/") else f"/{path}"
        for base in bases:
            url = f"{base.rstrip('/')}{rel_path}"
            try:
                parsed = urlparse(url)
                if parsed.scheme != "https" or (parsed.hostname or "").lower() not in _ALLOWED_API_HOSTS:
                    if not _is_safe_http_url(url):
                        continue
                async with sess.get(url, params=params) as resp:
                    if resp.status == 429:
                        retry_after = float(resp.headers.get("Retry-After") or 3.0)
                        await asyncio.sleep(min(retry_after, 15.0))
                        last_err = "HTTP 429 (слишком частые запросы)"
                        continue
                    if resp.status == 404:
                        return None, "HTTP 404 (не найдено)"
                    if resp.status >= 400:
                        last_err = f"HTTP {resp.status} ({base})"
                        continue
                    data = await resp.json(content_type=None)
                    self.active_api_base = base
                    p_origin = urlparse(base)
                    self.asset_origin = f"{p_origin.scheme}://{p_origin.netloc}"
                    return data, ""
            except asyncio.TimeoutError:
                last_err = f"Таймаут {base}"
            except Exception as exc:
                last_err = f"{base}: {str(exc)[:120]}"
        return None, last_err or "Не удалось подключиться к AniLiberty API"

    async def fetch_release(self, id_or_alias: str | int) -> tuple[dict[str, Any] | None, str]:
        ident = parse_aniliberty_identifier(str(id_or_alias))
        if not ident:
            return None, "Некорректный ID или alias релиза"
        data, err = await self._api_get_json(f"/anime/releases/{ident}")
        if not data or not isinstance(data, dict):
            return None, err or "Релиз не найден"
        norm = normalize_aniliberty_release(data, base_origin=self.asset_origin)
        if not norm:
            return None, "Пустой ответ от AniLiberty"
        # Save/update immediately in catalog
        async with self._catalog_lock:
            self.catalog[str(norm["id"])] = norm
            self.save_catalog()
        self._bump_version()
        return norm, ""

    async def sync_metadata_catalog(
        self,
        *,
        max_pages: int = 80,
        per_page: int = 50,
        progress_cb: Optional[Callable[[int, int], Awaitable[None]]] = None,
    ) -> tuple[int, str]:
        """
        Sync AniLiberty release list + episode HLS links into aniliberty_catalog.json.
        Fast metadata-only sync (no video downloads).
        """
        if self._meta_sync_running:
            return len(self.catalog), "Обновление каталога уже идёт"
        self._meta_sync_running = True
        updated_count = 0
        try:
            page = 1
            total_pages = 1
            while page <= min(max_pages, total_pages):
                data, err = await self._api_get_json(
                    "/anime/catalog/releases",
                    params={"page": page, "limit": per_page},
                )
                if not data or not isinstance(data, dict):
                    if page == 1:
                        return len(self.catalog), err or "Не удалось получить каталог AniLiberty"
                    logger.warning(f"AniLiberty catalog page {page} stopped: {err}")
                    break

                raw_list = data.get("data") or []
                if not isinstance(raw_list, list) or not raw_list:
                    break

                meta_obj = data.get("meta") if isinstance(data.get("meta"), dict) else {}
                pag_obj = meta_obj.get("pagination") if isinstance(meta_obj.get("pagination"), dict) else {}
                if pag_obj.get("total_pages"):
                    try:
                        total_pages = max(1, int(pag_obj["total_pages"]))
                    except Exception:
                        pass
                elif pag_obj.get("total"):
                    try:
                        total_pages = max(1, (int(pag_obj["total"]) + per_page - 1) // per_page)
                    except Exception:
                        pass

                # Fetch episodes for each release in small concurrent batches when catalog omits episodes
                async def _enrich_one(raw_item: dict[str, Any]) -> dict[str, Any] | None:
                    norm = normalize_aniliberty_release(raw_item, base_origin=self.asset_origin)
                    if not norm:
                        return None
                    if not norm.get("episodes"):
                        # Catalog list endpoint may omit episodes array; fetch detail on demand
                        detail_raw, _ = await self._api_get_json(f"/anime/releases/{norm['id']}")
                        if isinstance(detail_raw, dict):
                            det_norm = normalize_aniliberty_release(detail_raw, base_origin=self.asset_origin)
                            if det_norm:
                                return det_norm
                    return norm

                # Check if catalog payload already contains episodes
                sample_has_eps = any(isinstance(r, dict) and bool(r.get("episodes")) for r in raw_list[:5])
                if sample_has_eps:
                    page_norms = [normalize_aniliberty_release(r, base_origin=self.asset_origin) for r in raw_list]
                else:
                    sem = asyncio.Semaphore(5)

                    async def _bounded(ri: dict[str, Any]):
                        async with sem:
                            return await _enrich_one(ri)

                    page_norms = await asyncio.gather(*(_bounded(r) for r in raw_list if isinstance(r, dict)))

                async with self._catalog_lock:
                    for norm in page_norms:
                        if norm and norm.get("id"):
                            # Keep existing episodes if fresh summary lacked them
                            key = str(norm["id"])
                            if not norm.get("episodes") and key in self.catalog and self.catalog[key].get("episodes"):
                                norm["episodes"] = self.catalog[key]["episodes"]
                            self.catalog[key] = norm
                            updated_count += 1
                    self.save_catalog()

                self._bump_version()
                if progress_cb:
                    try:
                        await progress_cb(page, total_pages)
                    except Exception:
                        pass
                if page >= total_pages or len(raw_list) < per_page:
                    break
                page += 1
                await asyncio.sleep(0.25)

            self.state["stats"]["last_meta_sync_at"] = _utc_now_iso()
            self.save_state()
            return updated_count, ""
        finally:
            self._meta_sync_running = False

    # ------------------------------------------------------------------
    # Catalog serialization for Kino+ (/api/miniapp/catalog, /api/v1/*)
    # ------------------------------------------------------------------
    def _count_downloaded_for_release(self, rid: int | str) -> int:
        prefix = f"{int(rid)}:"
        return sum(1 for k in self.state["downloaded_episodes"] if k.startswith(prefix))

    def get_total_known_episodes(self) -> int:
        return sum(len(r.get("episodes") or []) for r in self.catalog.values())

    def build_site_items(
        self,
        *,
        anime_id_prefix: str = "a",
        is_purged_fn: Optional[Callable[..., bool]] = None,
        type_filter: str | None = None,
        bot_id_filter: str | None = None,
        stream_id_filter: str | None = None,
        since_iso: str | None = None,
        anime_group_configured: bool = False,
    ) -> list[dict[str, Any]]:
        """
        Convert AniLiberty releases into Kino+ catalog items.
        Strictly follows self.playback_mode:
          - "aniliberty": serves AniLiberty HLS .m3u8 URLs directly.
          - "telegram":   serves ONLY episodes uploaded to ANIME_FORUM_GROUP (/stream/{prefix}{msg_id}).
        """
        if type_filter and type_filter.strip().lower() not in ("аниме", "anime"):
            return []

        mode = self.playback_mode
        if mode == "telegram" and not anime_group_configured:
            return []

        pref = (anime_id_prefix or "a").strip() or "a"
        norm_bot_filter = (bot_id_filter or "").strip().lower()
        norm_stream_filter = (stream_id_filter or "").strip().lower()
        qual_pref = self.quality

        out: list[dict[str, Any]] = []
        codes_dirty = False
        for rid_str, rel in sorted(self.catalog.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 0):
            if not isinstance(rel, dict):
                continue
            rid = rel.get("id")
            if not rid:
                continue
            rid_key = str(int(rid))
            if rid_key not in self.state.get("anime_id_map", {}):
                codes_dirty = True
            anime_code = self._assign_anime_code_no_save(rid)
            anime_num = int(self.state["anime_id_map"][rid_key])
            bot_id = anime_code
            if norm_bot_filter:
                allowed_ids = {
                    anime_code.lower(),
                    f"an-{anime_num}",
                    f"an{anime_num}",
                    f"al_{rid}",
                    f"al{rid}",
                }
                if norm_bot_filter not in allowed_ids:
                    continue
            if is_purged_fn and (
                is_purged_fn(s_key=f"al:{rid}", imdb_id=None, kp_id=None)
                or is_purged_fn(s_key=f"anime_code:{anime_code}", imdb_id=None, kp_id=None)
            ):
                continue

            raw_eps = rel.get("episodes") or []
            if not raw_eps:
                continue

            eps_out: list[dict[str, Any]] = []
            for ep in raw_eps:
                ord_str = str(ep.get("ordinal") or ep.get("number") or "1")
                ep_key = f"{rid}:{ord_str}"
                ep_num = ep.get("number")
                try:
                    ep_num_out: int | float = int(ep_num) if float(ep_num).is_integer() else float(ep_num)
                except Exception:
                    ep_num_out = len(eps_out) + 1

                if mode == "telegram":
                    dl_info = self.state["downloaded_episodes"].get(ep_key)
                    if not isinstance(dl_info, dict) or not dl_info.get("msg_id"):
                        continue
                    msg_id = int(dl_info["msg_id"])
                    stream_tok = f"{pref}{msg_id}"
                    if norm_stream_filter and stream_tok.lower() != norm_stream_filter:
                        continue
                    ep_url = f"/stream/{stream_tok}"
                    ep_item: dict[str, Any] = {
                        "number": ep_num_out,
                        "stream_id": stream_tok,
                        "code": stream_tok,
                        "size": dl_info.get("size_str") or None,
                        "url": ep_url,
                        "lang": "ru",
                        "title": ep.get("name") or None,
                        "quality": f"{dl_info.get('quality') or qual_pref}p",
                        "source": "telegram",
                        "is_hls": False,
                        "audio_tracks": [
                            {
                                "lang": "ru",
                                "label": "AniLibria",
                                "voice": "AniLibria",
                                "stream_id": stream_tok,
                                "code": stream_tok,
                                "size": dl_info.get("size_str") or None,
                                "url": ep_url,
                            }
                        ],
                    }
                    eps_out.append(ep_item)
                else:
                    hls_map = ep.get("hls") or {}
                    picked_q, picked_url = _pick_best_hls(hls_map, preferred=qual_pref)
                    if not picked_url:
                        continue
                    stream_tok = f"al{rid}e{ord_str}"
                    if norm_stream_filter and stream_tok.lower() != norm_stream_filter:
                        continue
                    qualities_out: dict[str, str] = {}
                    for qk in ("1080", "720", "480"):
                        qu = str(hls_map.get(qk) or "").strip()
                        if qu:
                            qualities_out[f"{qk}p"] = qu
                    for qk, qv in hls_map.items():
                        qu = str(qv or "").strip()
                        qkey = f"{qk}p" if not str(qk).endswith("p") else str(qk)
                        if qu and qkey not in qualities_out:
                            qualities_out[qkey] = qu
                    audio_tracks = [
                        {
                            "lang": "ru",
                            "label": "AniLibria",
                            "voice": "AniLibria",
                            "stream_id": stream_tok,
                            "code": stream_tok,
                            "url": picked_url,
                            "is_hls": True,
                        }
                    ]
                    ep_item = {
                        "number": ep_num_out,
                        "stream_id": stream_tok,
                        "code": stream_tok,
                        "size": None,
                        "url": picked_url,
                        "lang": "ru",
                        "title": ep.get("name") or None,
                        "quality": f"{picked_q}p",
                        "source": "aniliberty",
                        "is_hls": True,
                        "qualities": qualities_out,
                        "audio_tracks": audio_tracks,
                    }
                    eps_out.append(ep_item)

            if not eps_out:
                continue

            updated_at = str(rel.get("updated_at") or _utc_now_iso())
            if since_iso and updated_at < since_iso:
                continue

            dl_count = self._count_downloaded_for_release(rid)
            out.append({
                "bot_id": bot_id,
                "anime_id": anime_code,
                "al_id": int(rid),
                "source": "aniliberty" if mode == "aniliberty" else "telegram_anime",
                "kp_id": None,
                "tmdb_id": None,
                "tmdb_type": "tv" if len(eps_out) > 1 or rel.get("release_type") != "MOVIE" else "movie",
                "imdb_id": None,
                "code": anime_code,
                "size": None,
                "title": rel.get("title") or f"Аниме #{rid}",
                "original_title": rel.get("original_title"),
                "year": rel.get("year"),
                "type": "Аниме",
                "rating_kp": None,
                "rating_tmdb": None,
                "rating_imdb": None,
                "rotten_tomatoes": None,
                "metascore": None,
                "age_rating": rel.get("age_rating"),
                "runtime": rel.get("runtime"),
                "director": None,
                "tagline": ("Онгоинг" if rel.get("is_ongoing") else None),
                "countries": ["Япония"],
                "poster": rel.get("poster"),
                "backdrop": rel.get("poster"),
                "logo": None,
                "trailer_url": None,
                "description": rel.get("description"),
                "genres": list(rel.get("genres") or []),
                "cast": [],
                "collab": None,
                "discussion": None,
                "languages": ["ru"],
                "has_en": False,
                "is_ongoing": bool(rel.get("is_ongoing")),
                "aniliberty_favorites": int(rel.get("favorites") or 0),
                "anime_downloaded_count": dl_count,
                "anime_total_count": len(raw_eps),
                "seo_slug": f"{_safe_filename_slug(rel.get('alias') or rel.get('title') or anime_code, 60)}-{anime_code.lower()}",
                "updated_at": updated_at,
                "seasons": [{"season": 1, "episodes": eps_out}],
            })

        if codes_dirty:
            self.save_state()
        return out

    # ------------------------------------------------------------------
    # Forum topic helpers (STRICTLY ANIME_FORUM_GROUP only!)
    # ------------------------------------------------------------------
    async def create_forum_topic_bot_api(self, chat_id: int, bot_token: str, title: str) -> int | None:
        if not chat_id or not bot_token:
            self._last_topic_error[title] = "ANIME_FORUM_GROUP или BOT_TOKEN не задан"
            return None
        try:
            sess = await self._get_session()
            async with sess.post(
                f"https://api.telegram.org/bot{bot_token}/createForumTopic",
                json={"chat_id": int(chat_id), "name": title[:128]},
            ) as resp:
                data = await resp.json(content_type=None)
                if data.get("ok") and isinstance(data.get("result"), dict):
                    tid = int(data["result"]["message_thread_id"])
                    self.topics[title] = tid
                    self.save_topics_for_chat(chat_id)
                    self._last_topic_error.pop(title, None)
                    logger.info(f"Created anime forum topic '{title}' (thread_id={tid}) in {chat_id}")
                    return tid
                self._last_topic_error[title] = str(data.get("description") or f"HTTP {resp.status}")
        except Exception as e:
            self._last_topic_error[title] = str(e)[:160]
        return None

    async def ensure_anime_topics(
        self,
        *,
        bot_client: Any,
        chat_id: int | None,
        bot_token: str,
    ) -> dict[str, int]:
        if not chat_id:
            return {}
        if self._topics_chat_id != chat_id:
            self.load_topics_for_chat(chat_id)

        # Validate existing topic IDs aren't deleted
        for name in list(self.topics.keys()):
            tid = self.topics.get(name)
            if not tid:
                self.topics.pop(name, None)
                continue
            try:
                chk = await asyncio.wait_for(bot_client.get_messages(chat_id, ids=tid), timeout=6.0)
                if chk is None or getattr(chk, "empty", False):
                    self.topics.pop(name, None)
            except Exception:
                pass

        for name in ANIME_DEFAULT_TOPICS:
            if name not in self.topics:
                await self.create_forum_topic_bot_api(chat_id, bot_token, name)
                await asyncio.sleep(0.4)
        self.save_topics_for_chat(chat_id)
        return dict(self.topics)

    def get_topic_error(self, name: str) -> str:
        return self._last_topic_error.get(name, "")

    # ------------------------------------------------------------------
    # Ordered download queue & pause / stop / resume
    # ------------------------------------------------------------------
    def _ordered_releases_for_sync(self, *, only_target: bool = False) -> list[dict[str, Any]]:
        target_id = self.state.get("target_release_id")
        all_rels = list(self.catalog.values())

        if only_target and target_id:
            matched = [r for r in all_rels if str(r.get("id")) == str(target_id)]
            return matched

        prio = self.priority
        if prio == "ongoing":
            all_rels.sort(
                key=lambda r: (
                    1 if r.get("is_ongoing") else 0,
                    int(r.get("favorites") or 0),
                    str(r.get("updated_at") or ""),
                ),
                reverse=True,
            )
        elif prio == "recent":
            all_rels.sort(
                key=lambda r: (
                    str(r.get("updated_at") or ""),
                    int(r.get("year") or 0),
                    int(r.get("favorites") or 0),
                ),
                reverse=True,
            )
        else:  # popular
            all_rels.sort(
                key=lambda r: (
                    int(r.get("favorites") or 0),
                    1 if r.get("is_ongoing") else 0,
                    str(r.get("updated_at") or ""),
                ),
                reverse=True,
            )

        if target_id:
            head = [r for r in all_rels if str(r.get("id")) == str(target_id)]
            tail = [r for r in all_rels if str(r.get("id")) != str(target_id)]
            return head + tail
        return all_rels

    def start_sync(
        self,
        *,
        bot_client: Any,
        anime_chat_id: int | None,
        bot_token: str,
        anime_id_prefix: str = "a",
        on_episode_uploaded: Optional[Callable[[int, str, int, int, str, int], Awaitable[None]]] = None,
        notify_cb: Optional[Callable[[str], Awaitable[None]]] = None,
        pick_upload_workers: Optional[Callable[[int], list[dict[str, Any]]]] = None,
        target_release_id: int | None = None,
        retry_failed: bool = False,
    ) -> tuple[bool, str]:
        if not anime_chat_id:
            return False, "Не задана переменная ANIME_FORUM_GROUP!"
        if not _ffmpeg_available():
            return False, "На сервере не найден ffmpeg (установите ffmpeg или пересоберите Docker-образ)."
        if self.is_sync_running():
            # If paused, unpause!
            if not self._pause_event.is_set():
                self._pause_event.set()
                self.state["status"] = "running"
                self.save_state()
                return True, "▶️ Скачивание продолжено!"
            return False, "Скачивание уже запущено."

        if target_release_id is not None:
            self.state["target_release_id"] = int(target_release_id)
        if retry_failed:
            self.state["failed_episodes"].clear()

        self._stop_event.clear()
        self._pause_event.set()
        self.state["status"] = "running"
        self.state["stats"]["last_error"] = ""
        if not self.state["stats"].get("started_at"):
            self.state["stats"]["started_at"] = _utc_now_iso()
        self.save_state()

        self._sync_task = asyncio.create_task(
            self._run_sync_loop(
                bot_client=bot_client,
                anime_chat_id=int(anime_chat_id),
                bot_token=bot_token,
                anime_id_prefix=anime_id_prefix,
                on_episode_uploaded=on_episode_uploaded,
                notify_cb=notify_cb,
                pick_upload_workers=pick_upload_workers,
            )
        )
        return True, "▶️ Запущено скачивание в ANIME_FORUM_GROUP!"

    def pause(self) -> tuple[bool, str]:
        if not self.is_sync_running():
            if self.state["status"] == "running":
                self.state["status"] = "paused"
                self.save_state()
                return True, "⏸ Поставлено на паузу."
            return False, "Сейчас ничего не скачивается."
        self._pause_event.clear()
        self.state["status"] = "paused"
        self.state["current_step"] = "пауза (позиция сохранена)"
        self.save_state()
        return True, "⏸ Пауза! Текущий шаг завершится, позиция сохранена."

    def resume(
        self,
        *,
        bot_client: Any,
        anime_chat_id: int | None,
        bot_token: str,
        anime_id_prefix: str = "a",
        on_episode_uploaded: Optional[Callable[[int, str, int, int, str, int], Awaitable[None]]] = None,
        notify_cb: Optional[Callable[[str], Awaitable[None]]] = None,
        pick_upload_workers: Optional[Callable[[int], list[dict[str, Any]]]] = None,
    ) -> tuple[bool, str]:
        if self.is_sync_running() and not self._pause_event.is_set():
            self._pause_event.set()
            self.state["status"] = "running"
            self.save_state()
            return True, "▶️ Продолжаю с сохранённого места!"
        return self.start_sync(
            bot_client=bot_client,
            anime_chat_id=anime_chat_id,
            bot_token=bot_token,
            anime_id_prefix=anime_id_prefix,
            on_episode_uploaded=on_episode_uploaded,
            notify_cb=notify_cb,
            pick_upload_workers=pick_upload_workers,
        )

    def stop(self) -> tuple[bool, str]:
        self._stop_event.set()
        self._pause_event.set()
        self.state["status"] = "stopped"
        self.state["current_step"] = "остановлено (позиция сохранена)"
        self.save_state()
        return True, "⏹ Останавливаю. Весь прогресс сохранён — позже можно продолжить с того же места."

    async def _wait_if_paused_or_stopped(self) -> bool:
        """Returns True if stop was requested."""
        while not self._pause_event.is_set():
            if self._stop_event.is_set():
                return True
            await asyncio.sleep(0.5)
        return self._stop_event.is_set()

    async def _download_poster_as_jpg(self, poster_url: str, rid: int) -> io.BytesIO | None:
        if not poster_url or not _is_safe_host_resolved(poster_url):
            return None
        headers = {
            "User-Agent": _BROWSER_UA,
            "Accept": "image/jpeg,image/png,image/webp,*/*",
            "Referer": "https://aniliberty.top/",
        }
        raw = b""
        cur_url = poster_url
        try:
            async with aiohttp.ClientSession(
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=20, connect=10),
            ) as session:
                for _ in range(5):
                    if not _is_safe_host_resolved(cur_url):
                        return None
                    async with session.get(cur_url, allow_redirects=False) as resp:
                        if resp.status in (301, 302, 303, 307, 308):
                            loc = resp.headers.get("Location") or ""
                            if not loc:
                                return None
                            cur_url = urljoin(cur_url, loc)
                            continue
                        if resp.status != 200:
                            return None
                        raw = await resp.read()
                        break
        except Exception as e:
            logger.debug(f"Poster download failed for al{rid}: {e}")
            return None

        if not raw or len(raw) < 100 or len(raw) > 15 * 1024 * 1024:
            return None

        # Already JPEG or PNG -> Telegram treats these as proper photos with captions
        if raw.startswith(b"\xff\xd8\xff"):
            buf = io.BytesIO(raw)
            buf.name = f"poster_{rid}.jpg"
            return buf
        if raw.startswith(b"\x89PNG\r\n\x1a\n"):
            buf = io.BytesIO(raw)
            buf.name = f"poster_{rid}.png"
            return buf

        # WebP (or AVIF/other) -> convert to JPEG so Telegram does NOT send it as a captionless sticker!
        try:
            from PIL import Image  # type: ignore

            with Image.open(io.BytesIO(raw)) as im:
                rgb = im.convert("RGB")
                out_buf = io.BytesIO()
                rgb.save(out_buf, format="JPEG", quality=92, optimize=True)
                out_buf.seek(0)
                out_buf.name = f"poster_{rid}.jpg"
                return out_buf
        except Exception:
            pass

        if _ffmpeg_available():
            _TMP_DIR.mkdir(parents=True, exist_ok=True)
            in_p = _TMP_DIR / f".poster_{rid}.webp"
            out_p = _TMP_DIR / f".poster_{rid}.jpg"
            try:
                in_p.write_bytes(raw)
                proc = await asyncio.create_subprocess_exec(
                    "ffmpeg",
                    "-y",
                    "-hide_banner",
                    "-loglevel", "error",
                    "-i", str(in_p),
                    "-frames:v", "1",
                    "-q:v", "2",
                    str(out_p),
                )
                await asyncio.wait_for(proc.wait(), timeout=20.0)
                if proc.returncode == 0 and out_p.exists() and out_p.stat().st_size > 100:
                    jpg_bytes = out_p.read_bytes()
                    buf = io.BytesIO(jpg_bytes)
                    buf.name = f"poster_{rid}.jpg"
                    return buf
            except Exception as e:
                logger.debug(f"Poster ffmpeg convert failed for al{rid}: {e}")
            finally:
                for p in (in_p, out_p):
                    try:
                        if p.exists():
                            p.unlink()
                    except Exception:
                        pass
        return None

    def _build_release_site_url(self, rel: dict[str, Any], anime_code: str) -> str:
        base = ""
        if callable(self._get_base_url):
            try:
                base = str(self._get_base_url() or "").strip().rstrip("/")
            except Exception:
                base = ""
        if not base:
            return ""
        slug = f"{_safe_filename_slug(rel.get('alias') or rel.get('title') or anime_code, 60)}-{anime_code.lower()}"
        return f"{base}/film/{slug}"

    def _build_episode_caption(
        self,
        *,
        rel: dict[str, Any],
        ord_str: str,
        ep_name: str,
        anime_code: str,
        actual_q: str,
        size_str: str,
        duration_sec: int = 0,
        stream_tok: str = "",
    ) -> str:
        rid = int(rel["id"])
        title_s = str(rel.get("title") or f"Аниме #{rid}")[:140]
        tag_code = anime_code.replace("-", "_")
        dur_str = _format_duration_clock(duration_sec)
        site_url = self._build_release_site_url(rel, anime_code)

        base_url = ""
        if callable(self._get_base_url):
            try:
                base_url = str(self._get_base_url() or "").strip().rstrip("/")
            except Exception:
                base_url = ""
        watch_url = f"{base_url}/watch/{stream_tok}" if (base_url and stream_tok) else ""

        vid_parts = [f"<code>{actual_q}p</code>"]
        if dur_str:
            vid_parts.append(f"⏱ <code>{dur_str}</code>")
        if size_str:
            vid_parts.append(f"📦 <code>{size_str}</code>")

        lines = [
            f"🎬 <b>{html_escape(title_s)}</b> — {ord_str} серия",
        ]
        if ep_name:
            lines.append(f"<i>«{html_escape(ep_name[:120])}»</i>")
        lines.append("")
        lines.append(f"🆔 <b>Аниме:</b> <code>{anime_code}</code> • #{tag_code} • #al{rid}")
        if stream_tok:
            lines.append(f"🔑 <b>Код серии:</b> <code>{html_escape(stream_tok)}</code> • <code>s1e{ord_str}</code>")
        else:
            lines.append(f"📺 <b>Серия:</b> <code>s1e{ord_str}</code>")
        lines.append(f"🎞 <b>Видео:</b> {' • '.join(vid_parts)}")
        lines.append("🎙 <b>Озвучка:</b> AniLibria")
        if watch_url:
            esc_w = html_escape(watch_url)
            lines.append(f"▶️ <b>Плеер:</b> <a href=\"{esc_w}\">{esc_w}</a>")
        if site_url:
            esc_s = html_escape(site_url)
            lines.append(f"🌐 <b>Сайт:</b> <a href=\"{esc_s}\">{esc_s}</a>")

        caption = "\n".join(lines)
        if len(caption) > 1000:
            lines = [ln for ln in lines if not ln.startswith("<i>«")]
            caption = "\n".join(lines)
        if len(caption) > 1000:
            lines = [ln for ln in lines if not ln.startswith("🌐 ")]
            caption = "\n".join(lines)
        return caption

    async def _send_release_poster(
        self,
        *,
        bot_client: Any,
        anime_chat_id: int,
        rel: dict[str, Any],
        posters_tid: int | None,
    ) -> None:
        rid = int(rel["id"])
        if str(rid) in self.state["poster_messages"]:
            return
        anime_code = self.assign_anime_code(rid)
        poster_tag = anime_code.replace("-", "_")
        poster_url = str(rel.get("poster") or "").strip()
        site_url = self._build_release_site_url(rel, anime_code)

        title_s = str(rel.get("title") or f"Аниме #{rid}")[:160]
        orig_s = str(rel.get("original_title") or "").strip()[:140]
        genres_list = [str(g).strip() for g in (rel.get("genres") or []) if str(g).strip()][:5]

        lines = [
            f"🎬 <b>{html_escape(title_s)}</b>" + (f" ({rel['year']})" if rel.get("year") else ""),
            "",
            f"📂 <b>Категория:</b> Аниме" + (" · Онгоинг" if rel.get("is_ongoing") else ""),
            f"🆔 <b>ID:</b> <code>{anime_code}</code> • #{poster_tag} • #al{rid}",
        ]
        if orig_s:
            lines.append(f"<i>{html_escape(orig_s)}</i>")
        if genres_list:
            lines.append(f"🎭 <b>Жанры:</b> {html_escape(', '.join(genres_list))}")
        if site_url:
            esc_site = html_escape(site_url)
            lines.append(f"🌐 <b>Сайт:</b> <a href=\"{esc_site}\">{esc_site}</a>")
        if poster_url:
            lines.append(f"🔗 <b>Постер:</b> <code>{html_escape(poster_url)}</code>")

        caption = "\n".join(lines)
        # Keep caption strictly <= 1020 chars without breaking HTML tags
        if len(caption) > 1000 and poster_url:
            lines = [ln for ln in lines if not ln.startswith("🎭 ")]
            caption = "\n".join(lines)
        if len(caption) > 1000:
            lines = [ln for ln in lines if not ln.startswith("<i>")]
            caption = "\n".join(lines)
        if len(caption) > 1000:
            lines = [ln for ln in lines if not ln.startswith("🔗 ")]
            caption = "\n".join(lines)

        send_kwargs: dict[str, Any] = {"parse_mode": "html"}
        if posters_tid:
            send_kwargs["reply_to"] = posters_tid
        try:
            sent = None
            photo_buf = await self._download_poster_as_jpg(poster_url, rid) if poster_url else None
            if photo_buf is not None:
                try:
                    sent = await bot_client.send_file(
                        anime_chat_id,
                        photo_buf,
                        caption=caption,
                        force_document=False,
                        **send_kwargs,
                    )
                except Exception:
                    sent = await bot_client.send_message(anime_chat_id, caption[:4000], link_preview=False, **send_kwargs)
            else:
                sent = await bot_client.send_message(anime_chat_id, caption[:4000], link_preview=False, **send_kwargs)
            if sent:
                self.state["poster_messages"][str(rid)] = int(sent.id)
                self.save_state()
        except Exception as e:
            logger.debug(f"Anime poster send failed for al{rid}: {e}")

    async def _run_sync_loop(
        self,
        *,
        bot_client: Any,
        anime_chat_id: int,
        bot_token: str,
        anime_id_prefix: str,
        on_episode_uploaded: Optional[Callable[[int, str, int, int, str, int], Awaitable[None]]],
        notify_cb: Optional[Callable[[str], Awaitable[None]]],
        pick_upload_workers: Optional[Callable[[int], list[dict[str, Any]]]] = None,
    ) -> None:
        _TMP_DIR.mkdir(parents=True, exist_ok=True)
        try:
            # 1) Ensure catalog metadata is loaded
            if not self.catalog:
                self.state["current_step"] = "загружаю список аниме с AniLiberty..."
                self.save_state()
                _, err = await self.sync_metadata_catalog()
                if err and not self.catalog:
                    self.state["status"] = "error"
                    self.state["stats"]["last_error"] = err
                    self.save_state()
                    if notify_cb:
                        await notify_cb(f"❌ Не удалось загрузить каталог AniLiberty: {err}")
                    return

            # 2) Ensure topics exist in ANIME_FORUM_GROUP
            self.state["current_step"] = "проверяю темы в ANIME_FORUM_GROUP..."
            self.save_state()
            await self.ensure_anime_topics(bot_client=bot_client, chat_id=anime_chat_id, bot_token=bot_token)
            posters_tid = self.topics.get(ANIME_POSTERS_TOPIC)

            # 3) Build flat pending episode queue across ordered releases
            releases = self._ordered_releases_for_sync()
            if not releases:
                self.state["status"] = "completed"
                self.state["current_step"] = "нет релизов в очереди"
                self.save_state()
                return

            queue: list[tuple[dict[str, Any], dict[str, Any]]] = []
            for rel in releases:
                rid = int(rel["id"])
                for ep in rel.get("episodes") or []:
                    ord_str = str(ep.get("ordinal") or ep.get("number") or "1")
                    ep_key = f"{rid}:{ord_str}"
                    if ep_key in self.state["downloaded_episodes"]:
                        continue
                    fail_info = self.state["failed_episodes"].get(ep_key)
                    if isinstance(fail_info, dict) and int(fail_info.get("retries") or 0) >= 3:
                        continue
                    queue.append((rel, ep))

            if not queue:
                self.state["status"] = "completed"
                self.state["current_step"] = "все серии уже загружены!"
                self.state["current_release_id"] = None
                self.state["current_release_name"] = ""
                self.state["current_episode"] = ""
                self.save_state()
                if notify_cb:
                    await notify_cb("✅ Все серии AniLiberty уже загружены в вашу группу ANIME_FORUM_GROUP!")
                return

            # Pipelined download: prefetch next episode while uploading current one
            prefetch_task: asyncio.Task | None = None
            prefetch_path: Path | None = None
            prefetch_meta: tuple[dict[str, Any], dict[str, Any], str, str] | None = None
            uploaded_since_backup = 0

            def _make_ep_path(rid_v: int, ord_v: str, q_v: str) -> Path:
                fname = f"al_{rid_v}_ep_{_safe_filename_slug(ord_v, 16)}_{q_v}p.mp4"
                resolved = (_TMP_DIR / fname).resolve()
                if not str(resolved).startswith(str(_TMP_DIR) + os.sep):
                    raise ValueError("Unsafe temp path")
                return resolved

            async def _download_one(rel_v: dict[str, Any], ep_v: dict[str, Any]) -> tuple[bool, str, Path, str]:
                qual_pref = self.quality
                picked_q, hls_url = _pick_best_hls(ep_v.get("hls") or {}, preferred=qual_pref)
                if not hls_url:
                    return False, "Нет HLS ссылки", _make_ep_path(int(rel_v["id"]), "0", qual_pref), qual_pref
                out_p = _make_ep_path(int(rel_v["id"]), str(ep_v.get("ordinal") or "1"), picked_q)
                ok, err_txt = await remux_hls_to_mp4(hls_url, out_p)
                # Automatic fallback 1080p -> 720p if 1080p stream failed
                if not ok and picked_q == "1080" and (ep_v.get("hls") or {}).get("720"):
                    picked_q = "720"
                    out_p = _make_ep_path(int(rel_v["id"]), str(ep_v.get("ordinal") or "1"), picked_q)
                    ok, err_txt = await remux_hls_to_mp4(str(ep_v["hls"]["720"]), out_p)
                return ok, err_txt, out_p, picked_q

            try:
                for idx, (rel, ep) in enumerate(queue):
                    if await self._wait_if_paused_or_stopped():
                        break

                    rid = int(rel["id"])
                    ord_str = str(ep.get("ordinal") or ep.get("number") or "1")
                    ep_key = f"{rid}:{ord_str}"
                    title_ru = str(rel.get("title") or f"Аниме #{rid}")
                    ep_total = len(rel.get("episodes") or [])

                    self.state["current_release_id"] = rid
                    self.state["current_release_name"] = title_ru
                    self.state["current_episode"] = ord_str
                    self.state["current_total_episodes"] = ep_total
                    self.state["current_step"] = f"скачиваю ({self.quality}p)"
                    self.save_state()

                    # Obtain downloaded file (from prefetch if available)
                    if prefetch_task is not None and prefetch_meta and prefetch_meta[0]["id"] == rid and str(prefetch_meta[1].get("ordinal") or "1") == ord_str:
                        dl_ok, dl_err, file_path, actual_q = await prefetch_task
                        prefetch_task = None
                        prefetch_meta = None
                    else:
                        if prefetch_task is not None:
                            prefetch_task.cancel()
                            prefetch_task = None
                            prefetch_meta = None
                        dl_ok, dl_err, file_path, actual_q = await _download_one(rel, ep)

                    if not dl_ok:
                        prev_f = self.state["failed_episodes"].get(ep_key) or {}
                        retries = int(prev_f.get("retries") or 0) + 1
                        self.state["failed_episodes"][ep_key] = {
                            "rid": rid,
                            "ord": ord_str,
                            "title": title_ru,
                            "error": dl_err[:240],
                            "retries": retries,
                            "updated_at": _utc_now_iso(),
                        }
                        self.state["stats"]["last_error"] = f"{title_ru} #{ord_str}: {dl_err[:220]}"
                        self.save_state()
                        try:
                            if file_path.exists():
                                file_path.unlink()
                        except Exception:
                            pass
                        await asyncio.sleep(2.0)
                        continue

                    if await self._wait_if_paused_or_stopped():
                        try:
                            if file_path.exists():
                                file_path.unlink()
                        except Exception:
                            pass
                        break

                    # Start prefetching next episode in background while we upload this one!
                    if idx + 1 < len(queue) and not self._stop_event.is_set() and self._pause_event.is_set():
                        next_rel, next_ep = queue[idx + 1]
                        prefetch_meta = (next_rel, next_ep, "", "")
                        prefetch_task = asyncio.create_task(_download_one(next_rel, next_ep))

                    # Send release poster once into Постеры topic
                    await self._send_release_poster(
                        bot_client=bot_client,
                        anime_chat_id=anime_chat_id,
                        rel=rel,
                        posters_tid=posters_tid,
                    )

                    topic_name = _pick_anime_topic_name(rel)
                    topic_tid = self.topics.get(topic_name)
                    file_size = int(file_path.stat().st_size)
                    size_str = _format_bytes(file_size)

                    self.state["current_step"] = f"загружаю в TG ({size_str}, {actual_q}p)"
                    self.save_state()

                    anime_code = self.assign_anime_code(rid)
                    ep_name = str(ep.get("name") or "").strip()
                    vid_dur, vid_w, vid_h, thumb_path = await _probe_video_and_thumb(
                        file_path,
                        fallback_quality=actual_q,
                    )
                    caption = self._build_episode_caption(
                        rel=rel,
                        ord_str=ord_str,
                        ep_name=ep_name,
                        anime_code=anime_code,
                        actual_q=actual_q,
                        size_str=size_str,
                        duration_sec=vid_dur,
                    )
                    video_attrs = None
                    try:
                        from telethon.tl.types import DocumentAttributeVideo  # type: ignore

                        video_attrs = [
                            DocumentAttributeVideo(
                                duration=max(0, int(vid_dur)),
                                w=max(1, int(vid_w)),
                                h=max(1, int(vid_h)),
                                supports_streaming=True,
                            )
                        ]
                    except Exception:
                        video_attrs = None

                    upload_ok = False
                    sent_msg = None
                    sent_client = bot_client
                    upload_err = ""
                    uploaded_by = "main"
                    _perm_markers = (
                        "CHATADMINREQUIRED",
                        "CHATWRITEFORBIDDEN",
                        "USERNOTPARTICIPANT",
                        "CHANNELPRIVATE",
                        "PEERIDINVALID",
                        "CHAT_ADMIN_REQUIRED",
                        "CHAT_WRITE_FORBIDDEN",
                        "USER_NOT_PARTICIPANT",
                        "CHANNEL_PRIVATE",
                        "PEER_ID_INVALID",
                        "NOT_PARTICIPANT",
                    )

                    for attempt_round in range(3):
                        raw_candidates = (
                            pick_upload_workers(anime_chat_id)
                            if callable(pick_upload_workers)
                            else []
                        )
                        if not raw_candidates:
                            raw_candidates = [{"label": "main", "client": bot_client, "is_main": True}]
                        stream_cnt = sum(1 for c in raw_candidates if not c.get("is_main"))
                        self._upload_pool_size = max(self._upload_pool_size, stream_cnt)

                        min_flood_wait: int | None = None
                        for cand in raw_candidates:
                            w_client = cand.get("client")
                            w_label = str(cand.get("label") or ("main" if cand.get("is_main") else "worker"))
                            if w_client is None:
                                continue
                            on_delta = cand.get("on_active_delta")
                            on_flood = cand.get("on_flood")
                            on_denied = cand.get("on_chat_denied")
                            send_kw: dict[str, Any] = {
                                "caption": caption,
                                "parse_mode": "html",
                                "supports_streaming": True,
                            }
                            if video_attrs:
                                send_kw["attributes"] = video_attrs
                            if thumb_path is not None and thumb_path.exists():
                                send_kw["thumb"] = str(thumb_path)
                            if topic_tid:
                                send_kw["reply_to"] = topic_tid
                            self.state["current_step"] = f"загружаю через {w_label} ({size_str}, {actual_q}p)"
                            self.save_state()
                            if callable(on_delta):
                                try:
                                    on_delta(1)
                                except Exception:
                                    pass
                            try:
                                sent_msg = await w_client.send_file(anime_chat_id, str(file_path), **send_kw)
                                upload_ok = True
                                sent_client = w_client
                                uploaded_by = w_label
                                self._last_upload_worker = w_label
                                break
                            except Exception as ue:
                                wait_s = getattr(ue, "seconds", None)
                                if wait_s is not None:
                                    w_sec = max(1, int(wait_s))
                                    if callable(on_flood):
                                        try:
                                            on_flood(w_sec)
                                        except Exception:
                                            pass
                                    if min_flood_wait is None or w_sec < min_flood_wait:
                                        min_flood_wait = w_sec
                                    logger.warning(
                                        f"ANIME_FORUM_GROUP FloodWait {w_sec}s on {w_label}, switching worker"
                                    )
                                    upload_err = f"FloodWait {w_sec}s ({w_label})"
                                    continue
                                err_name_up = type(ue).__name__.upper()
                                err_txt_up = str(ue).upper()
                                if any(m in err_name_up or m in err_txt_up for m in _perm_markers):
                                    if callable(on_denied):
                                        try:
                                            on_denied()
                                        except Exception:
                                            pass
                                    logger.warning(
                                        f"ANIME_FORUM_GROUP worker {w_label} cannot post ({type(ue).__name__}), switching worker"
                                    )
                                    upload_err = f"{type(ue).__name__} ({w_label})"
                                    continue
                                upload_err = f"{w_label}: {str(ue)[:200]}"
                                logger.warning(f"ANIME_FORUM_GROUP upload error on {w_label}: {ue}")
                                continue
                            finally:
                                if callable(on_delta):
                                    try:
                                        on_delta(-1)
                                    except Exception:
                                        pass
                        if upload_ok:
                            break
                        if min_flood_wait is not None:
                            await asyncio.sleep(min(min_flood_wait + 2, 180))
                        else:
                            await asyncio.sleep(3.0 * (attempt_round + 1))

                    # Delete temp video & thumbnail immediately after upload attempt
                    for tmp_p in (file_path, thumb_path):
                        try:
                            if tmp_p is not None and tmp_p.exists():
                                tmp_p.unlink()
                        except Exception:
                            pass

                    if not upload_ok or sent_msg is None:
                        prev_f = self.state["failed_episodes"].get(ep_key) or {}
                        self.state["failed_episodes"][ep_key] = {
                            "rid": rid,
                            "ord": ord_str,
                            "title": title_ru,
                            "error": f"TG upload: {upload_err}",
                            "retries": int(prev_f.get("retries") or 0) + 1,
                            "updated_at": _utc_now_iso(),
                        }
                        self.state["stats"]["last_error"] = f"TG upload {title_ru} #{ord_str}: {upload_err[:100]}"
                        self.save_state()
                        continue

                    msg_id = int(sent_msg.id)
                    pref_str = (anime_id_prefix or "a").strip() or "a"
                    stream_tok = f"{pref_str}{msg_id}"

                    # Update video caption with exact stream code (a{msg_id}) & player link
                    final_caption = self._build_episode_caption(
                        rel=rel,
                        ord_str=ord_str,
                        ep_name=ep_name,
                        anime_code=anime_code,
                        actual_q=actual_q,
                        size_str=size_str,
                        duration_sec=vid_dur,
                        stream_tok=stream_tok,
                    )
                    try:
                        await sent_client.edit_message(
                            anime_chat_id,
                            msg_id,
                            final_caption,
                            parse_mode="html",
                            link_preview=False,
                        )
                    except Exception:
                        if sent_client is not bot_client and bot_client is not None:
                            try:
                                await bot_client.edit_message(
                                    anime_chat_id,
                                    msg_id,
                                    final_caption,
                                    parse_mode="html",
                                    link_preview=False,
                                )
                            except Exception:
                                pass

                    self.state["downloaded_episodes"][ep_key] = {
                        "msg_id": msg_id,
                        "storage": "anime",
                        "topic_id": topic_tid,
                        "quality": actual_q,
                        "size": file_size,
                        "size_str": size_str,
                        "duration": vid_dur,
                        "title": title_ru,
                        "uploaded_by": uploaded_by,
                        "updated_at": _utc_now_iso(),
                    }
                    self.state["failed_episodes"].pop(ep_key, None)
                    self.state["stats"]["total_bytes_uploaded"] = int(
                        self.state["stats"].get("total_bytes_uploaded") or 0
                    ) + file_size

                    # Mark release completed if all episodes are uploaded
                    if self._count_downloaded_for_release(rid) >= ep_total and rid not in self.state["completed_releases"]:
                        self.state["completed_releases"].append(rid)

                    self.save_state()
                    self._bump_version()
                    uploaded_since_backup += 1

                    if uploaded_since_backup >= 5:
                        uploaded_since_backup = 0
                        try:
                            await self.save_cloud_snapshot(bot_client=bot_client, anime_chat_id=anime_chat_id, force=True)
                        except Exception as bke:
                            logger.debug(f"Periodic anime cloud backup skipped: {bke}")

                    if on_episode_uploaded:
                        try:
                            await on_episode_uploaded(rid, ord_str, msg_id, file_size, size_str, ep_total)
                        except Exception:
                            pass

                    # Gentle pacing to stay friendly with Telegram upload limits
                    await asyncio.sleep(0.8)

                else:
                    # Loop completed without break
                    if not self._stop_event.is_set() and self._pause_event.is_set():
                        self.state["status"] = "completed"
                        self.state["current_step"] = "завершено!"
                        self.save_state()
                        if notify_cb:
                            done_cnt = len(self.state["downloaded_episodes"])
                            gb = _format_bytes(int(self.state["stats"].get("total_bytes_uploaded") or 0))
                            await notify_cb(
                                f"✅ <b>Загрузка аниме завершена!</b>\n"
                                f"Скачано серий: <code>{done_cnt}</code> ({gb})\n"
                                f"Ошибок осталось: <code>{len(self.state['failed_episodes'])}</code>\n"
                                f"Теперь в <code>/anime</code> можно переключить источник на <b>Наш Telegram</b>."
                            )
            finally:
                if prefetch_task is not None and not prefetch_task.done():
                    prefetch_task.cancel()
                    try:
                        await prefetch_task
                    except (asyncio.CancelledError, Exception):
                        pass
                # Clean any leftover temp mp4 files
                try:
                    for leftover in _TMP_DIR.glob("al_*.mp4"):
                        leftover.unlink(missing_ok=True)
                except Exception:
                    pass
                if self._cloud_dirty:
                    try:
                        await self.save_cloud_snapshot(bot_client=bot_client, anime_chat_id=anime_chat_id, force=False)
                    except Exception:
                        pass
        except asyncio.CancelledError:
            if self.state["status"] == "running":
                self.state["status"] = "paused"
            self.save_state()
            raise
        except Exception as exc:
            logger.exception(f"AniLiberty sync loop fatal error: {exc}")
            self.state["status"] = "error"
            self.state["stats"]["last_error"] = str(exc)[:220]
            self.save_state()
            if notify_cb:
                try:
                    await notify_cb(f"❌ Ошибка скачивания AniLiberty: {str(exc)[:200]}")
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # Admin status summary
    # ------------------------------------------------------------------
    def format_panel_text(
        self,
        *,
        anime_group: int | None,
        anime_id_prefix: str = "a",
        upload_pool_count: int | None = None,
    ) -> str:
        mode = self.playback_mode
        st = str(self.state.get("status") or "idle")
        st_lbl = STATUS_LABELS.get(st, st)
        mode_lbl = MODE_LABELS.get(mode, mode)
        prio_lbl = PRIORITY_LABELS.get(self.priority, self.priority)
        qual = self.quality

        total_rels = len(self.catalog)
        done_rels = len(self.state["completed_releases"])
        total_eps = self.get_total_known_episodes()
        done_eps = len(self.state["downloaded_episodes"])
        failed_eps = len(self.state["failed_episodes"])
        total_gb = _format_bytes(int(self.state["stats"].get("total_bytes_uploaded") or 0))
        pct = (done_eps / total_eps * 100.0) if total_eps > 0 else 0.0

        grp_line = (
            f"<code>{anime_group}</code> (префикс: <code>{anime_id_prefix}</code>)"
            if anime_group
            else "⚠️ <b>НЕ ЗАДАНА</b> (укажите <code>ANIME_FORUM_GROUP</code>)"
        )
        ff_line = "✅ установлен" if _ffmpeg_available() else "⚠️ <b>не найден!</b>"
        pool_cnt = upload_pool_count if upload_pool_count is not None else self._upload_pool_size
        pool_line = (
            f"<code>{pool_cnt}</code> stream-ботов + main"
            + (f" (посл.: <code>{html_escape(self._last_upload_worker)}</code>)" if self._last_upload_worker else "")
            if pool_cnt > 0
            else "только main-бот"
        )

        cloud_at = str(self.state.get("cloud_backup_at") or "").strip()
        cloud_line = (
            f"✅ <code>{cloud_at[:19].replace('T', ' ')} UTC</code>"
            if cloud_at
            else "ещё не сохранялся (авто при выкачке / кнопкой)"
        )

        topics_ok = len(self.topics)
        lines = [
            "🎌 <b>Панель управления AniLiberty (Аниме)</b>",
            "",
            f"📡 <b>Откуда играют серии сейчас:</b>\n→ <b>{mode_lbl}</b>",
            "",
            f"⚙️ <b>Статус скачивания:</b> <b>{st_lbl}</b>",
            f"🎞 <b>Качество скачивания:</b> <code>{qual}p</code> (авто-откат 720p если нет 1080p)",
            f"🎯 <b>Приоритет очереди:</b> <b>{prio_lbl}</b>",
            f"🗂 <b>Группа аниме:</b> {grp_line}",
            f"📁 <b>Темы в группе:</b> <code>{topics_ok}/{len(ANIME_DEFAULT_TOPICS)}</code>",
            f"🤖 <b>Пул загрузки:</b> {pool_line}",
            f"☁️ <b>Бэкап в TG:</b> {cloud_line}",
            f"🛠 <b>ffmpeg:</b> {ff_line}",
            "",
            "📊 <b>Прогресс:</b>",
            f"• Релизов в базе: <code>{total_rels}</code> (готово полностью: <code>{done_rels}</code>)",
            f"• Серий скачано: <code>{done_eps}</code> / <code>{total_eps}</code> (<b>{pct:.1f}%</b>)",
            f"• Загружено в TG: <code>{total_gb}</code>",
        ]
        if failed_eps > 0:
            lines.append(f"• Ошибок (повторить): <code>{failed_eps}</code>")

        cur_name = str(self.state.get("current_release_name") or "").strip()
        cur_rid = self.state.get("current_release_id")
        cur_ep = str(self.state.get("current_episode") or "").strip()
        cur_tot = int(self.state.get("current_total_episodes") or 0)
        cur_step = str(self.state.get("current_step") or "").strip()
        if cur_name and st in ("running", "paused"):
            lines.append("")
            cur_code = f" [<code>{self.get_anime_code(cur_rid)}</code>]" if cur_rid and str(cur_rid).isdigit() else ""
            ep_str = f" — серия {cur_ep}/{cur_tot}" if cur_ep else ""
            lines.append(f"▶️ <b>Сейчас:</b> {html_escape(cur_name)}{cur_code}{ep_str}")
            if cur_step:
                lines.append(f"   <i>{html_escape(cur_step)}</i>")

        last_err = str(self.state["stats"].get("last_error") or "").strip()
        if last_err:
            lines.append("")
            lines.append(f"⚠️ <i>Последняя ошибка: {html_escape(last_err[:180])}</i>")

        if self._meta_sync_running:
            lines.append("")
            lines.append("🔄 <i>Идёт обновление списка релизов AniLiberty...</i>")

        lines.append("")
        lines.append("<i>Изоляция: обычные фильмы/граббер идут как раньше в BIN_CHANNEL/FORUM_GROUP и НЕ попадают в группу аниме.</i>")
        return "\n".join(lines)


def html_escape(text: str) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
