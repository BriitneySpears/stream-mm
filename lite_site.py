"""Ultra-fast, minimalist, SEO-first SSR frontend for Kino+.

Design philosophy:
- Classic early-web / 90s-inspired clarity: crisp off-white paper, dark ink,
  simple underlined links, zero blur/animations/profiles/splash screens.
- Pure server-side HTML (tiny inline CSS, zero JS on listing pages).
- Full Google-friendly semantics: clean URLs, breadcrumbs, canonical links,
  OpenGraph tags, and Movie / TVSeries / BreadcrumbList JSON-LD.
- Shares the exact same catalog and Player 1 / Player 2 backends as /old.
"""

from __future__ import annotations

import html
import json
import re
from typing import Any
from urllib.parse import quote, urlencode, urlparse

PAGE_SIZE = 30
_CYR_MAP = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}
_SAFE_VO_RE = re.compile(r"^[a-zA-Z0-9_-]{1,32}$")
_SLUG_BAD_RE = re.compile(r"[^a-z0-9]+")


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else ""), quote=True)


def _safe_url(raw: Any, *, allow_relative: bool = False) -> str:
    s = str(raw or "").strip()
    if not s or len(s) > 1024:
        return ""
    if allow_relative and s.startswith("/") and not s.startswith("//"):
        return s
    if s.startswith("//"):
        s = "https:" + s
    try:
        parsed = urlparse(s)
    except Exception:
        return ""
    if parsed.scheme.lower() in ("https", "http") and parsed.netloc:
        return s if parsed.scheme.lower() == "https" else ""
    return ""


def _truncate(text: Any, limit: int = 158) -> str:
    clean = re.sub(r"\s+", " ", str(text or "").strip())
    if len(clean) <= limit:
        return clean
    cut = clean[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,.;:-")
    return f"{cut}…" if cut else clean[: limit - 1] + "…"


def slugify_genre(name: str) -> str:
    low = str(name or "").strip().lower()
    trans = "".join(_CYR_MAP.get(ch, ch) for ch in low)
    return _SLUG_BAD_RE.sub("-", trans).strip("-")[:48]


def _item_slug(item: dict[str, Any]) -> str:
    return str(item.get("seo_slug") or item.get("bot_id") or "").strip()


def _item_url(item: dict[str, Any], season: int | None = None) -> str:
    slug = quote(_item_slug(item), safe="-_.")
    if not slug:
        return "/"
    if season and int(season) > 0:
        return f"/film/{slug}/season-{int(season)}"
    return f"/film/{slug}"


def _item_type_label(item: dict[str, Any]) -> str:
    t = str(item.get("type") or "").strip()
    return t if t else "Фильм"


def _is_ext_only(item: dict[str, Any]) -> bool:
    if str(item.get("source") or "").lower() == "ext_catalog":
        return True
    if str(item.get("bot_id") or "").lower().startswith("vx"):
        return True
    return False


def _has_alt_player(item: dict[str, Any]) -> bool:
    ap = item.get("alt_player")
    if not isinstance(ap, dict):
        return False
    return bool(_safe_url(ap.get("iframe_url")) or (ap.get("publisher_id") and (ap.get("embed_id") or ap.get("data_id"))))


def _collect_facets(items: list[dict[str, Any]]) -> tuple[list[tuple[str, str, int]], list[int]]:
    """Return (top_genres [(slug, name, count)], top_years)."""
    g_counts: dict[str, tuple[str, int]] = {}
    years: set[int] = set()
    for it in items:
        yr = it.get("year")
        if isinstance(yr, int) and 1900 <= yr <= 2100:
            years.add(yr)
        for g in it.get("genres") or []:
            gn = str(g or "").strip()
            if not gn:
                continue
            gs = slugify_genre(gn)
            if not gs:
                continue
            prev_name, prev_cnt = g_counts.get(gs, (gn.capitalize(), 0))
            g_counts[gs] = (prev_name, prev_cnt + 1)
    top_genres = sorted(
        ((gs, name, cnt) for gs, (name, cnt) in g_counts.items()),
        key=lambda x: (-x[2], x[1]),
    )[:24]
    top_years = sorted(years, reverse=True)[:18]
    return top_genres, top_years


def _dedupe_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for it in items:
        bid = str(it.get("bot_id") or "")
        if not bid or bid in seen:
            continue
        seen.add(bid)
        out.append(it)
    return out


_BRAND_LOGO_URL = "https://i.postimg.cc/6pq1Zc7t/image-997d2509-Photoroom.png"

_CSS = """
*{box-sizing:border-box}
html,body{margin:0;padding:0;background:#000;color:#f2f2f2;font:14px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;color-scheme:dark}
a{color:#7eb6ff;text-decoration:underline;text-underline-offset:2px}
a:visited{color:#b69aff}
a:hover{color:#ee5087}
.page-frame{position:relative;min-height:100vh;background:#000}
.wrap{max-width:1040px;margin:0 auto;background:#000;border-left:1px solid #1c1c1c;border-right:1px solid #1c1c1c;min-height:100vh;position:relative;z-index:2}
.hdr{position:sticky;top:0;z-index:40;padding:7px 16px;border-bottom:1px solid #1c1c1c;background:rgba(0,0,0,.94);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px)}
.hdr-row{display:flex;align-items:center;gap:14px}
.logo{display:inline-flex;align-items:center;text-decoration:none;flex:none;height:32px;overflow:hidden}
.logo img{height:40px;width:auto;max-width:155px;transform:scale(1.12);transform-origin:left center;object-fit:contain;object-position:left center;display:block}
.logo-fallback{font:700 18px/1 Georgia,"Times New Roman",serif;color:#fff;letter-spacing:-0.02em}
.logo-fallback span{color:#ee5087}
.nav{display:flex;align-items:center;gap:10px;flex:none;margin-left:auto;font-size:12px}
.nav a{color:#d4d4d4;text-decoration:none;white-space:nowrap}
.nav a:visited{color:#d4d4d4}
.nav a:hover{color:#fff;text-decoration:underline}
.nav a.active{font-weight:700;color:#ee5087}
.old-link{color:#8a8a8a!important;font-size:12px;text-decoration:underline!important}
.search{display:flex;gap:5px;flex:1;min-width:0;max-width:560px;margin:0 auto}
.search input{flex:1;min-width:0;height:32px;padding:0 10px;font:13px/1 inherit;border:1px solid #262626;background:#080808;color:#f5f5f5}
.search input::placeholder{color:#6e6e6e}
.search input:focus{outline:none;border-color:#ee5087}
.search button{height:32px;padding:0 13px;font:600 12.5px/1 inherit;background:#ee5087;color:#fff;border:1px solid #ee5087;cursor:pointer;white-space:nowrap}
.search button:hover{background:#d93f76;border-color:#d93f76}
.main{padding:14px 16px 26px;background:#000}
h1{margin:0 0 8px;font-size:20px;line-height:1.25;color:#fff}
.detail-h1-logo{margin:0 0 8px;line-height:1}
.detail-logo{display:block;max-height:96px;max-width:min(380px,100%);width:auto;height:auto;object-fit:contain;object-position:left center}
h2{margin:20px 0 10px;font-size:15px;line-height:1.3;padding-bottom:5px;border-bottom:1px solid #1e1e1e;color:#fff}
.sub{margin:0 0 12px;color:#999;font-size:13px}
.crumbs{font-size:12px;color:#8a8a8a;margin:0 0 12px}
.crumbs a{color:#b8b8b8}
.facets{margin:10px 0 14px;padding:9px 11px;background:#060606;border:1px solid #1e1e1e;font-size:12px;line-height:1.8}
.facets b{color:#f0f0f0;margin-right:6px}
.facets a{margin-right:9px;white-space:nowrap;color:#8bb9ff}
.facets a:visited{color:#a896e8}
.facets a.active{font-weight:700;color:#ee5087;text-decoration:none}
.grid{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:15px 12px;margin-top:10px}
.card{display:flex;flex-direction:column;font-size:13px}
.card-poster{display:block;aspect-ratio:2/3;background:#090909;border:1px solid #1f1f1f;overflow:hidden;text-decoration:none;position:relative}
.card-poster:hover{border-color:#ee5087}
.card-poster img{width:100%;height:100%;object-fit:cover;display:block}
.card-poster .no-img{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;padding:8px;text-align:center;color:#888;font-size:12px;overflow-wrap:anywhere;word-break:break-word;overflow:hidden}
.card-title{margin:6px 0 2px;font-weight:600;line-height:1.25;color:#f0f0f0;text-decoration:none;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.card-title:visited{color:#cfcfcf}
.card-title:hover{color:#ee5087;text-decoration:underline}
.card-meta{font-size:11.5px;color:#888;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.pager{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin:20px 0 6px;padding-top:12px;border-top:1px solid #1c1c1c;font-size:13px}
.pager a,.pager span{display:inline-block;padding:4px 9px;border:1px solid #242424;text-decoration:none;background:#060606;color:#d8d8d8}
.pager a:hover{border-color:#ee5087;color:#fff}
.pager span.cur{background:#ee5087;color:#fff;border-color:#ee5087;font-weight:700}
.detail-head{display:flex;gap:18px;align-items:flex-start;margin:10px 0 14px}
.detail-poster{flex:0 0 190px;aspect-ratio:2/3;background:#090909;border:1px solid #222;overflow:hidden}
.detail-poster img{width:100%;height:100%;object-fit:cover;display:block}
.detail-info{flex:1;min-width:0}
.orig{color:#8f8f8f;font-size:13px;margin:-2px 0 9px}
table.meta{width:100%;border-collapse:collapse;font-size:13px;margin:0 0 10px}
table.meta th{text-align:left;width:115px;padding:4px 8px 4px 0;color:#8a8a8a;font-weight:600;vertical-align:top;border-bottom:1px dotted #222}
table.meta td{padding:4px 0;border-bottom:1px dotted #222;color:#ededed}
.desc{margin:10px 0 0;font-size:14px;line-height:1.55;color:#d4d4d4}
.player-box{margin:14px 0 10px;background:#000;border:1px solid #222;aspect-ratio:16/9;position:relative;overflow:hidden}
.player-box video,.player-box iframe,.player-box ins{width:100%;height:100%;display:block;border:0}
.player-msg{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:#999;font-size:13px;padding:12px;text-align:center}
.ad-layer{position:absolute;inset:0;background:#000;z-index:10;display:flex;flex-direction:column;justify-content:space-between;pointer-events:auto}
.ad-layer video{width:100%;height:100%;object-fit:contain;background:#000}
.ad-top{position:absolute;top:10px;left:10px;right:10px;display:flex;align-items:center;justify-content:space-between;gap:8px;z-index:2;pointer-events:none}
.ad-badge{background:rgba(0,0,0,.82);border:1px solid rgba(255,255,255,.2);color:#fff;font-size:11px;font-weight:700;padding:3px 9px;border-radius:999px;letter-spacing:.02em}
.ad-mute{pointer-events:auto;background:rgba(0,0,0,.82);border:1px solid rgba(255,255,255,.24);color:#fff;font-size:12px;padding:4px 10px;border-radius:999px;cursor:pointer}
.ad-bottom{position:absolute;left:0;right:0;bottom:0;padding:24px 12px 12px;background:linear-gradient(to top,rgba(0,0,0,.92),rgba(0,0,0,.4) 65%,transparent);display:flex;align-items:flex-end;justify-content:space-between;gap:10px;z-index:2;pointer-events:none}
.ad-info{min-width:0;max-width:68%;display:flex;flex-direction:column;gap:3px;pointer-events:auto}
.ad-title{color:#fff;font-weight:700;font-size:14px;line-height:1.25;text-shadow:0 1px 4px rgba(0,0,0,.8)}
.ad-desc{color:#d7d7d7;font-size:12px;line-height:1.3;text-shadow:0 1px 3px rgba(0,0,0,.8)}
.ad-cta{display:inline-flex;align-items:center;gap:4px;margin-top:4px;align-self:flex-start;background:#ee5087;color:#fff!important;text-decoration:none!important;font-weight:700;font-size:12px;padding:5px 12px;border-radius:4px}
.ad-cta:hover{background:#d93f76}
.ad-skip{pointer-events:auto;flex:none;background:rgba(0,0,0,.9);border:1px solid rgba(255,255,255,.28);color:#fff;font:600 12.5px/1.2 inherit;padding:7px 13px;border-radius:4px;cursor:pointer;white-space:nowrap}
.ad-skip:disabled{opacity:.78;cursor:default}
.ad-skip:not(:disabled):hover{background:#ee5087;border-color:#ee5087}
.ad-prog{position:absolute;left:0;right:0;bottom:0;height:3px;background:rgba(255,255,255,.16);z-index:3}
.ad-prog-fill{height:100%;width:0%;background:#ee5087;transition:width .18s linear}
.ad-slot{position:relative;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;background:#050505;border:1px dashed #252525;color:#6e6e6e;text-align:center;overflow:hidden;padding:8px 12px}
.ad-slot-label{font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:#888}
.ad-slot-size{font-size:11px;color:#575757;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.ad-slot-top{min-height:90px;margin:0 0 14px}
.ad-slot-mid{min-height:90px;margin:14px 0}
.ad-slot-bottom{min-height:90px;margin:18px 0 4px}
.ad-side{display:none;position:fixed;top:18px;width:160px;height:600px;z-index:1;padding:12px 10px}
.ad-side-left{left:calc(50% - 520px - 176px)}
.ad-side-right{right:calc(50% - 520px - 176px)}
@media(min-width:1400px){.ad-side{display:flex}}
.p-bar{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:6px 0 12px;font-size:13px}
.p-btn{padding:5px 12px;font:600 12.5px/1.2 inherit;border:1px solid #282828;background:#0a0a0a;color:#dcdcdc;cursor:pointer;text-decoration:none}
.p-btn:hover{border-color:#ee5087;color:#fff}
.p-btn.active{background:#ee5087;border-color:#ee5087;color:#fff}
.vo-sel{padding:5px 8px;font:12.5px/1.2 inherit;border:1px solid #282828;background:#0a0a0a;color:#f0f0f0;max-width:220px}
.vo-sel option{background:#050505;color:#fff}
.eps-box{margin:10px 0 14px;padding:9px 11px;background:#060606;border:1px solid #1e1e1e}
.eps-row{display:flex;align-items:center;gap:5px;flex-wrap:wrap;margin-top:6px}
.eps-row:first-child{margin-top:0}
.eps-label{font-size:12px;font-weight:700;color:#999;margin-right:4px}
.ep-link{display:inline-block;padding:3px 9px;border:1px solid #242424;background:#0c0c0c;color:#dcdcdc;text-decoration:none;font-size:12.5px;cursor:pointer}
.ep-link:hover{border-color:#ee5087;color:#fff}
.ep-link.active{background:#ee5087;color:#fff;border-color:#ee5087;font-weight:700}
.rate-wrap{display:inline-flex;align-items:center;gap:6px;margin-left:auto}
.rate-btn{display:inline-flex;align-items:center;gap:5px;padding:5px 10px;font:600 12.5px/1.2 inherit;border:1px solid #262626;background:#0a0a0a;color:#d8d8d8;cursor:pointer;white-space:nowrap}
.rate-btn:hover{border-color:#ee5087;color:#fff}
.rate-btn.active-like{background:#181016;border-color:#ee5087;color:#ff6ea1}
.rate-btn.active-dislike{background:#181212;border-color:#666;color:#fff}
.rate-btn:disabled{opacity:.6;cursor:wait}
.rate-pct{font-size:12px;color:#888;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;padding-left:2px}
.cmt-sec{margin:18px 0 8px}
.cmt-head{display:flex;align-items:baseline;justify-content:space-between;gap:10px;margin:0 0 10px;padding-bottom:5px;border-bottom:1px solid #1e1e1e}
.cmt-head h2{margin:0;padding:0;border:0;font-size:15px;color:#fff}
.cmt-count{font-size:12px;color:#7e7e7e;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.cmt-form{display:flex;flex-direction:column;gap:8px;padding:12px;background:#050505;border:1px solid #1e1e1e;margin:0 0 14px}
.cmt-row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.cmt-name{flex:1;min-width:160px;max-width:260px;padding:7px 10px;font:13px/1.3 inherit;border:1px solid #262626;background:#000;color:#f2f2f2}
.cmt-name:focus,.cmt-text:focus{outline:none;border-color:#ee5087}
.cmt-name[readonly]{color:#bbb;border-style:dashed;background:#080808}
.cmt-text{width:100%;min-height:76px;max-height:220px;resize:vertical;padding:8px 10px;font:13.5px/1.45 inherit;border:1px solid #262626;background:#000;color:#f2f2f2}
.cmt-name::placeholder,.cmt-text::placeholder{color:#666}
.cmt-foot{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
.cmt-meta-r{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.cmt-chars{font-size:11.5px;color:#777;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.cmt-msg{font-size:12px;color:#999}
.cmt-msg.err{color:#ff6e84}
.cmt-msg.ok{color:#8ce6a3}
.cmt-submit{padding:7px 16px;font:600 13px/1.2 inherit;background:#ee5087;color:#fff;border:1px solid #ee5087;cursor:pointer}
.cmt-submit:hover{background:#d93f76;border-color:#d93f76}
.cmt-submit:disabled{opacity:.55;cursor:wait}
.cmt-list{display:flex;flex-direction:column;gap:8px}
.cmt-thread{display:flex;flex-direction:column;gap:6px}
.cmt-item{display:flex;gap:10px;align-items:flex-start;padding:10px 12px;background:#050505;border:1px solid #1b1b1b}
.cmt-item.is-reply{background:#030303;border-color:#181818}
.cmt-avatar{width:32px;height:32px;border-radius:50%;flex:none;background:#141414;border:1px solid #262626;color:#ee5087;font:700 13px/1 inherit;display:flex;align-items:center;justify-content:center;overflow:hidden;text-transform:uppercase;user-select:none}
.cmt-avatar img{width:100%;height:100%;object-fit:cover;display:block}
.cmt-main{min-width:0;flex:1}
.cmt-item-top{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:0 0 4px}
.cmt-author{font-weight:700;font-size:13px;color:#f2f2f2}
.cmt-badge{font-size:10.5px;font-weight:700;color:#ee5087;border:1px solid #4a1d2d;padding:1px 5px;text-transform:uppercase;letter-spacing:.03em}
.cmt-date{font-size:11.5px;color:#707070;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.cmt-del{margin-left:auto;background:transparent;border:0;color:#777;font:12px/1.2 inherit;cursor:pointer;padding:2px 4px;text-decoration:underline}
.cmt-del:hover{color:#ff6e84}
.cmt-body{margin:0;font-size:13.5px;line-height:1.5;color:#dcdcdc;white-space:pre-wrap;overflow-wrap:anywhere;word-break:break-word}
.cmt-actions{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-top:8px}
.cmt-act-btn{display:inline-flex;align-items:center;gap:4px;padding:3px 9px;font:600 12px/1.2 inherit;border:1px solid #222;background:#0a0a0a;color:#b8b8b8;cursor:pointer;white-space:nowrap}
.cmt-act-btn:hover{border-color:#ee5087;color:#fff}
.cmt-act-btn.active-like{background:#181016;border-color:#ee5087;color:#ff6ea1}
.cmt-act-btn.active-dislike{background:#181212;border-color:#666;color:#fff}
.cmt-act-btn:disabled{opacity:.55;cursor:wait}
.cmt-replies{display:flex;flex-direction:column;gap:6px;margin-left:18px;padding-left:10px;border-left:2px solid #222}
.cmt-reply-form{display:flex;flex-direction:column;gap:6px;margin:2px 0 0 18px;padding:10px;background:#050505;border:1px solid #242424}
.cmt-reply-form .cmt-text{min-height:56px}
.cmt-reply-actions{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.cmt-reply-btns{display:flex;align-items:center;gap:6px}
.cmt-cancel{padding:6px 12px;font:600 12.5px/1.2 inherit;background:transparent;color:#999;border:1px solid #2a2a2a;cursor:pointer}
.cmt-cancel:hover{color:#fff;border-color:#555}
.cmt-empty{padding:14px 12px;border:1px dashed #1f1f1f;color:#777;font-size:13px;text-align:center}
.cmt-auth-note{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:12px;background:#050505;border:1px solid #1e1e1e;margin:0 0 14px;font-size:13px;color:#b8b8b8}
.cmt-login-btn{display:inline-flex;align-items:center;padding:6px 14px;background:#ee5087;color:#fff!important;text-decoration:none!important;font:600 12.5px/1.2 inherit;border:1px solid #ee5087;white-space:nowrap}
.cmt-login-btn:hover{background:#d93f76;border-color:#d93f76}
.cmt-as{font-size:12.5px;color:#8e8e8e}
.cmt-as b{color:#f2f2f2}
.ftr{padding:12px 16px;border-top:1px solid #1c1c1c;background:#000;font-size:12px;color:#7e7e7e;display:flex;gap:12px;flex-wrap:wrap;justify-content:space-between}
.ftr a{color:#a8a8a8}
.ny27-greeting{margin:0 0 12px;font-size:13px;line-height:1.45;color:#bcb8ad}
.ny27-greeting strong{color:#f5d76e;font-weight:700}
@media(max-width:860px){.grid{grid-template-columns:repeat(4,minmax(0,1fr))}}
@media(max-width:620px){
.grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:12px 10px}
.detail-head{flex-direction:column}
.detail-poster{width:150px;flex:none}
.detail-logo{max-height:72px}
.ad-slot-top,.ad-slot-mid,.ad-slot-bottom{min-height:72px}
.rate-wrap{margin-left:0}
.hdr{padding:6px 12px}.hdr-row{flex-wrap:wrap;gap:6px 10px}.logo{height:28px}.logo img{height:34px;max-width:130px;transform:scale(1.08)}.search{flex:1 0 100%;max-width:none;order:3;margin:0}.search input,.search button{height:30px;font-size:12.5px}.main{padding:12px}.ftr{padding:10px 12px}.ny27-greeting{font-size:12.5px}
}
"""


def _render_ad_slot(slot_id: str, label: str, size_hint: str, extra_cls: str = "") -> str:
    """Render a clean placeholder container ready for real banner/script ad embeds."""
    cls = f"ad-slot {extra_cls}".strip()
    return (
        f'<aside class="{_esc(cls)}" data-ad-slot="{_esc(slot_id)}" aria-label="{_esc(label)}">'
        f'<span class="ad-slot-label">{_esc(label)}</span>'
        f'<span class="ad-slot-size">{_esc(size_hint)}</span>'
        f'</aside>'
    )


def _render_shell(
    *,
    title: str,
    description: str,
    canonical: str,
    body_html: str,
    active_nav: str = "",
    query: str = "",
    robots: str = "index, follow, max-image-preview:large",
    og_type: str = "website",
    og_image: str = "",
    json_ld: list[dict[str, Any]] | None = None,
) -> str:
    og_img_tag = f'<meta property="og:image" content="{_esc(og_image)}" />' if og_image else ""
    ld_tags = ""
    if json_ld:
        for block in json_ld:
            ld_str = (
                json.dumps(block, ensure_ascii=False)
                .replace("<", "\\u003c")
                .replace(">", "\\u003e")
            )
            ld_tags += f'\n<script type="application/ld+json">{ld_str}</script>'

    def _nav_cls(key: str) -> str:
        return ' class="active"' if active_nav == key else ""

    return f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<meta name="theme-color" content="#000000" />
<link rel="icon" type="image/svg+xml" href="/icon.svg" />
<link rel="icon" type="image/png" sizes="32x32" href="/favicon-32x32.png" />
<link rel="shortcut icon" href="/favicon.ico" />
<link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png" />
<link rel="stylesheet" href="/assets/kino_player.css" />
<script src="/assets/kino_player.js"></script>
<title>{_esc(title)}</title>
<meta name="description" content="{_esc(_truncate(description, 158))}" />
<meta name="robots" content="{_esc(robots)}" />
<link rel="canonical" href="{_esc(canonical)}" />
<meta property="og:type" content="{_esc(og_type)}" />
<meta property="og:title" content="{_esc(title)}" />
<meta property="og:description" content="{_esc(_truncate(description, 158))}" />
<meta property="og:url" content="{_esc(canonical)}" />
<meta property="og:site_name" content="Kino+" />
{og_img_tag}{ld_tags}
<style>{_CSS}</style>
<!-- Yandex.Metrika counter -->
<script type="text/javascript">
  (function(m,e,t,r,i,k,a){{
    m[i]=m[i]||function(){{(m[i].a=m[i].a||[]).push(arguments)}};
    m[i].l=1*new Date();
    for (var j = 0; j < document.scripts.length; j++) {{if (document.scripts[j].src === r) {{ return; }}}}
    k=e.createElement(t),a=e.getElementsByTagName(t)[0],k.async=1,k.src=r,a.parentNode.insertBefore(k,a)
  }})(window, document,'script','https://mc.yandex.ru/metrika/tag.js?id=116589896', 'ym');
  ym(116589896, 'init', {{ssr:true, webvisor:true, clickmap:true, ecommerce:"dataLayer", referrer: document.referrer, url: location.href, accurateTrackBounce:true, trackLinks:true}});
</script>
<!-- /Yandex.Metrika counter -->
</head>
<body>
<noscript><div><img src="https://mc.yandex.ru/watch/116589896" style="position:absolute; left:-9999px;" alt="" /></div></noscript>
<div class="page-frame">
{_render_ad_slot("side-left", "Реклама", "160×600", "ad-side ad-side-left")}
{_render_ad_slot("side-right", "Реклама", "160×600", "ad-side ad-side-right")}
<div class="wrap">
<header class="hdr">
  <div class="hdr-row">
    <a class="logo" href="/" aria-label="Kino+">
      <img src="{_esc(_BRAND_LOGO_URL)}" alt="Kino+" referrerpolicy="no-referrer" onerror="this.style.display='none';this.nextElementSibling.style.display='inline'" /><span class="logo-fallback" style="display:none">Kino<span>+</span></span>
    </a>
    <form class="search" action="/search" method="get" role="search">
      <input type="search" name="q" value="{_esc(query)}" placeholder="Поиск по названию, году, Кинопоиск ID или IMDb..." aria-label="Поиск" />
      <button type="submit">Найти</button>
    </form>
    <nav class="nav" aria-label="Меню">
      <a href="/old" class="old-link">Старая версия</a>
    </nav>
  </div>
</header>
<main class="main">
<p class="ny27-greeting"><strong>С Новым 2027 годом!</strong> Пусть новый год принесёт яркие премьеры и уютные вечера.</p>
{_render_ad_slot("top-banner", "Рекламный баннер", "970×90 / 728×90 / адаптивный", "ad-slot-top")}
{body_html}
{_render_ad_slot("bottom-banner", "Рекламный баннер", "970×90 / 728×90 / адаптивный", "ad-slot-bottom")}
</main>
<footer class="ftr">
  <div>© 2026–2027 Kino+ — быстрый каталог фильмов, сериалов и аниме</div>
  <div>По вопросам поддержки, сотрудничества и рекламы: <a href="mailto:cooperation@corpkn.com">cooperation@corpkn.com</a></div>
  <div>
    <a href="/movies">Фильмы</a> ·
    <a href="/series">Сериалы</a> ·
    <a href="/anime">Аниме</a> ·
    <a href="/sitemap.xml">Sitemap</a> ·
    <a href="/old">Старая версия</a>
  </div>
</footer>
</div>
</div>
<script>
(function(){{
  var cap=window.Capacitor;
  var isNative=Boolean((cap&&typeof cap.isNativePlatform==='function'&&cap.isNativePlatform())||(window.KinoNative&&typeof window.KinoNative.isAvailable==='function'));
  if(!isNative)return;
  var KEY='kino_ny27_confetti_at';
  var HOUR_MS=3600000;
  function launchConfetti(){{
    if(document.hidden||document.getElementById('ny27CapCanvas'))return;
    var last=0;
    try{{last=parseInt(localStorage.getItem(KEY)||'0',10)||0;}}catch(e){{}}
    var now=Date.now();
    if(now-last<HOUR_MS)return;
    try{{localStorage.setItem(KEY,String(now));}}catch(e){{}}
    var c=document.createElement('canvas');
    c.id='ny27CapCanvas';
    c.style.cssText='position:fixed;inset:0;width:100%;height:100%;pointer-events:none;z-index:99999;';
    document.body.appendChild(c);
    var ctx=c.getContext('2d');
    if(!ctx){{c.remove();return;}}
    var dpr=Math.min(window.devicePixelRatio||1,2);
    var w=window.innerWidth||360,h=window.innerHeight||640;
    c.width=w*dpr;c.height=h*dpr;ctx.scale(dpr,dpr);
    var cols=['#f5d76e','#ee5087','#ffffff','#e40f2c','#50e3c2','#ff9f43'];
    var parts=[];
    for(var i=0;i<110;i++){{
      parts.push({{x:Math.random()*w,y:-20-Math.random()*h*0.45,vx:(Math.random()-0.5)*3.2,vy:2.4+Math.random()*3.8,w:6+Math.random()*6,h:4+Math.random()*5,rot:Math.random()*6.28,vr:(Math.random()-0.5)*0.16,col:cols[i%cols.length],ph:Math.random()*6.28}});
    }}
    var t0=performance.now();
    function tick(nowTs){{
      var el=nowTs-t0;
      if(el>4600){{c.remove();return;}}
      ctx.clearRect(0,0,w,h);
      var fade=el>3600?Math.max(0,1-(el-3600)/1000):1;
      for(var i=0;i<parts.length;i++){{
        var p=parts[i];
        p.x+=p.vx+Math.sin(p.ph+el*0.004)*0.6;
        p.y+=p.vy;
        p.rot+=p.vr;
        ctx.save();
        ctx.globalAlpha=fade*0.92;
        ctx.translate(p.x,p.y);
        ctx.rotate(p.rot);
        ctx.fillStyle=p.col;
        ctx.fillRect(-p.w/2,-p.h/2,p.w,p.h);
        ctx.restore();
      }}
      requestAnimationFrame(tick);
    }}
    requestAnimationFrame(tick);
  }}
  launchConfetti();
  document.addEventListener('visibilitychange',function(){{if(!document.hidden)launchConfetti();}});
}})();
</script>
</body>
</html>"""


def _render_card(item: dict[str, Any]) -> str:
    url = _item_url(item)
    title = str(item.get("title") or "Без названия").strip()
    year = item.get("year")
    rating = item.get("rating_kp") or item.get("rating_imdb") or item.get("rating_tmdb")
    poster = _safe_url(item.get("poster"))
    meta_parts: list[str] = []
    if year:
        meta_parts.append(str(year))
    if rating:
        meta_parts.append(f"★{rating}")
    t_lbl = _item_type_label(item)
    if t_lbl != "Фильм":
        meta_parts.append(t_lbl)
    img_html = (
        f'<img src="{_esc(poster)}" alt="{_esc(title)}" loading="lazy" decoding="async" referrerpolicy="no-referrer" />'
        if poster
        else f'<span class="no-img">{_esc(title)}</span>'
    )
    return (
        f'<article class="card">'
        f'<a class="card-poster" href="{_esc(url)}">{img_html}</a>'
        f'<a class="card-title" href="{_esc(url)}">{_esc(title)}</a>'
        f'<div class="card-meta">{_esc(" · ".join(meta_parts))}</div>'
        f'</article>'
    )


def _render_pager(base_path: str, page: int, total_pages: int, extra_qs: dict[str, str] | None = None) -> str:
    if total_pages <= 1:
        return ""

    def _href(p: int) -> str:
        qs = dict(extra_qs or {})
        if p > 1:
            qs["page"] = str(p)
        return f"{base_path}?{urlencode(qs)}" if qs else base_path

    parts: list[str] = []
    if page > 1:
        parts.append(f'<a href="{_esc(_href(page - 1))}">← Назад</a>')
    start = max(1, page - 3)
    end = min(total_pages, page + 3)
    if start > 1:
        parts.append(f'<a href="{_esc(_href(1))}">1</a>')
        if start > 2:
            parts.append("<span>…</span>")
    for p in range(start, end + 1):
        if p == page:
            parts.append(f'<span class="cur">{p}</span>')
        else:
            parts.append(f'<a href="{_esc(_href(p))}">{p}</a>')
    if end < total_pages:
        if end < total_pages - 1:
            parts.append("<span>…</span>")
        parts.append(f'<a href="{_esc(_href(total_pages))}">{total_pages}</a>')
    if page < total_pages:
        parts.append(f'<a href="{_esc(_href(page + 1))}">Вперёд →</a>')
    return '<nav class="pager" aria-label="Страницы">' + "".join(parts) + "</nav>"


def render_listing_page(
    *,
    base_url: str,
    path: str,
    all_items: list[dict[str, Any]],
    filtered_items: list[dict[str, Any]],
    heading: str,
    page_title: str,
    description: str,
    active_nav: str = "home",
    active_genre: str = "",
    active_year: int | None = None,
    query: str = "",
    page: int = 1,
    noindex: bool = False,
    page_items: list[dict[str, Any]] | None = None,
    total_count: int | None = None,
    facets: tuple[list[tuple[str, str, int]], list[int]] | None = None,
) -> str:
    if page_items is not None and total_count is not None:
        total = max(0, int(total_count))
        total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        page = max(1, min(int(page or 1), total_pages))
        slice_items = page_items
    else:
        deduped = _dedupe_items(filtered_items)
        total = len(deduped)
        total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        page = max(1, min(int(page or 1), total_pages))
        slice_items = deduped[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]

    top_genres, top_years = facets if facets is not None else _collect_facets(_dedupe_items(all_items))
    genre_links = " ".join(
        (
            f'<a href="/genre/{_esc(gs)}" class="active">{_esc(gn)}</a>'
            if gs == active_genre
            else f'<a href="/genre/{_esc(gs)}">{_esc(gn)}</a>'
        )
        for gs, gn, _ in top_genres
    )
    year_links = " ".join(
        (
            f'<a href="/year/{y}" class="active">{y}</a>'
            if y == active_year
            else f'<a href="/year/{y}">{y}</a>'
        )
        for y in top_years
    )

    facets_html = ""
    if top_genres or top_years:
        facets_html = '<div class="facets" id="genres">'
        if genre_links:
            facets_html += f'<div><b>Жанры:</b> {genre_links}</div>'
        if year_links:
            facets_html += f'<div><b>Годы:</b> {year_links}</div>'
        facets_html += "</div>"

    cards_html = (
        '<div class="grid">' + "".join(_render_card(it) for it in slice_items) + "</div>"
        if slice_items
        else '<p class="sub">По вашему запросу ничего не найдено.</p>'
    )

    extra_qs = {"q": query} if query else None
    canon_qs = ""
    if query:
        canon_qs = "?" + urlencode({"q": query})
    elif page > 1:
        canon_qs = f"?page={page}"
    canonical = f"{base_url.rstrip('/')}{path}{canon_qs}"

    title_full = f"{page_title} — стр. {page}" if page > 1 else page_title
    body = (
        f"<h1>{_esc(heading)}</h1>"
        f'<p class="sub">{_esc(description)} · Всего найдено: <b>{total:,}</b></p>'
        f"{facets_html}"
        f"{cards_html}"
        f"{_render_pager(path, page, total_pages, extra_qs)}"
    )
    ld = [
        {
            "@context": "https://schema.org",
            "@type": "WebSite",
            "name": "Kino+",
            "url": base_url.rstrip("/") + "/",
            "potentialAction": {
                "@type": "SearchAction",
                "target": base_url.rstrip("/") + "/search?q={search_term_string}",
                "query-input": "required name=search_term_string",
            },
        }
    ]
    return _render_shell(
        title=title_full,
        description=description,
        canonical=canonical,
        body_html=body,
        active_nav=active_nav,
        query=query,
        robots="noindex, follow" if noindex else "index, follow, max-image-preview:large",
        json_ld=ld,
    )


def _find_similar_items(target: dict[str, Any], all_items: list[dict[str, Any]], limit: int = 10) -> list[dict[str, Any]]:
    t_bid = str(target.get("bot_id") or "")
    t_type = str(target.get("type") or "")
    t_genres = {str(g).strip().lower() for g in (target.get("genres") or []) if g}
    scored: list[tuple[int, dict[str, Any]]] = []
    for it in all_items:
        bid = str(it.get("bot_id") or "")
        if not bid or bid == t_bid:
            continue
        score = 0
        if str(it.get("type") or "") == t_type:
            score += 2
        if t_genres:
            overlap = sum(1 for g in (it.get("genres") or []) if str(g).strip().lower() in t_genres)
            score += overlap * 3
        if score > 0:
            scored.append((score, it))
    scored.sort(key=lambda x: (-x[0], -(int(x[1].get("year") or 0))))
    return [it for _, it in scored[:limit]]


def render_detail_page(
    *,
    base_url: str,
    item: dict[str, Any],
    all_items: list[dict[str, Any]],
    season_num: int | None = None,
    episode_num: int | None = None,
    ad_config: dict[str, Any] | None = None,
) -> str:
    title = str(item.get("title") or "Без названия").strip()
    orig_title = str(item.get("original_title") or "").strip()
    year = item.get("year")
    t_lbl = _item_type_label(item)
    t_lower = t_lbl.lower()
    poster = _safe_url(item.get("poster"))
    backdrop = _safe_url(item.get("backdrop")) or poster
    logo_url = _safe_url(item.get("logo"))
    desc = str(item.get("description") or "").strip()
    genres = [str(g).strip() for g in (item.get("genres") or []) if str(g).strip()]
    countries = [str(c).strip() for c in (item.get("countries") or []) if str(c).strip()]
    director = str(item.get("director") or "").strip()
    runtime = item.get("runtime")
    r_kp = item.get("rating_kp")
    r_imdb = item.get("rating_imdb")

    seasons = item.get("seasons") or []
    is_serial = t_lbl in ("Сериал", "Аниме") or len(seasons) > 1 or sum(len(s.get("episodes") or []) for s in seasons) > 1
    active_season_num = int(season_num) if (season_num and int(season_num) > 0) else int((seasons[0].get("season") if seasons else 1) or 1)
    active_season_obj = next((s for s in seasons if int(s.get("season") or 1) == active_season_num), seasons[0] if seasons else None)
    cur_eps = (active_season_obj.get("episodes") or []) if isinstance(active_season_obj, dict) else []
    active_ep_num = int(episode_num) if (episode_num and int(episode_num) > 0) else int((cur_eps[0].get("number") if cur_eps else 1) or 1)
    active_ep_obj = next((e for e in cur_eps if int(e.get("number") or 1) == active_ep_num), cur_eps[0] if cur_eps else None)

    is_ext_only = _is_ext_only(item)
    has_alt = _has_alt_player(item)
    p1_url = "" if is_ext_only else _safe_url((active_ep_obj or {}).get("url"), allow_relative=True)
    initial_mode = "p2" if (is_ext_only or has_alt) else "p1"

    sec_path = "/series" if t_lbl == "Сериал" else ("/anime" if t_lbl == "Аниме" else "/movies")
    sec_name = "Сериалы" if t_lbl == "Сериал" else ("Аниме" if t_lbl == "Аниме" else "Фильмы")
    yr_str = f" ({year})" if year else ""
    canonical = base_url.rstrip("/") + _item_url(item, active_season_num if season_num else None)

    if season_num:
        seo_title = f"{title} {int(season_num)} сезон{yr_str} смотреть онлайн — Kino+"
        h1_text = f"{title} — {int(season_num)} сезон{yr_str} смотреть онлайн"
    else:
        seo_title = f"{title}{yr_str} смотреть онлайн бесплатно — Kino+"
        h1_text = f"{title}{yr_str} смотреть онлайн"

    seo_desc = desc or f"{title}{yr_str} — смотреть {t_lower} онлайн в хорошем качестве на Kino+."

    rows_html: list[str] = []
    if year:
        rows_html.append(f'<tr><th>Год</th><td><a href="/year/{int(year)}">{int(year)}</a></td></tr>')
    rows_html.append(f'<tr><th>Раздел</th><td><a href="{sec_path}">{_esc(sec_name)}</a></td></tr>')
    if countries:
        rows_html.append(f'<tr><th>Страна</th><td>{_esc(", ".join(countries))}</td></tr>')
    if genres:
        g_links = ", ".join(
            f'<a href="/genre/{_esc(slugify_genre(g))}">{_esc(g)}</a>' for g in genres if slugify_genre(g)
        )
        rows_html.append(f'<tr><th>Жанр</th><td>{g_links}</td></tr>')
    ratings_parts = []
    if r_kp:
        ratings_parts.append(f"КП {r_kp}")
    if r_imdb:
        ratings_parts.append(f"IMDb {r_imdb}")
    if ratings_parts:
        rows_html.append(f'<tr><th>Рейтинг</th><td>{_esc(" / ".join(ratings_parts))}</td></tr>')
    if runtime:
        rows_html.append(f'<tr><th>Время</th><td>{int(runtime)} мин</td></tr>')
    if director:
        rows_html.append(f'<tr><th>Режиссёр</th><td>{_esc(director)}</td></tr>')

    poster_html = (
        f'<img src="{_esc(poster)}" alt="{_esc(title)}" referrerpolicy="no-referrer" />'
        if poster
        else ""
    )

    # Compact inline player data (zero secrets, neutral naming!)
    alt_data = item.get("alt_player") if isinstance(item.get("alt_player"), dict) else None
    item_kind = "anime" if t_lbl == "Аниме" else ("serial" if t_lbl == "Сериал" else "movie")
    safe_ad = None
    if not is_ext_only and isinstance(ad_config, dict) and ad_config.get("enabled"):
        ad_vurl = _safe_url(ad_config.get("url"), allow_relative=True)
        if ad_vurl:
            safe_ad = {
                "enabled": True,
                "url": ad_vurl,
                "title": str(ad_config.get("title") or "").strip(),
                "description": str(ad_config.get("description") or "").strip(),
                "cta_text": str(ad_config.get("cta_text") or "Перейти").strip() or "Перейти",
                "link_url": _safe_url(ad_config.get("link_url")),
                "skip_after": max(0, min(int(ad_config.get("skip_after") or 0), 60)),
                "target": str(ad_config.get("target") or "anime"),
                "cooldown_min": max(0, min(int(ad_config.get("cooldown_min") or 0), 10080)),
            }
    raw_media_key = str(item.get("bot_id") or "").strip()
    if not raw_media_key:
        if item.get("kp_id"):
            raw_media_key = f"kp:{int(item.get('kp_id'))}"
        elif item.get("imdb_id"):
            raw_media_key = f"imdb:{str(item.get('imdb_id')).strip()}"
    media_key = re.sub(r"[^A-Za-z0-9_:\-]", "", raw_media_key)[:64]

    player_cfg = {
        "botId": str(item.get("bot_id") or ""),
        "mediaKey": media_key,
        "kpId": item.get("kp_id"),
        "imdbId": item.get("imdb_id") or "",
        "logo": logo_url,
        "h1Text": h1_text,
        "itemType": item_kind,
        "isSerial": bool(is_serial),
        "isExtOnly": bool(is_ext_only),
        "initialMode": initial_mode,
        "p1Url": p1_url,
        "season": active_season_num,
        "episode": active_ep_num,
        "poster": backdrop,
        "ad": safe_ad,
        "alt": {
            "publisher_id": str(alt_data.get("publisher_id") or "") if alt_data else "",
            "data_type": str(alt_data.get("data_type") or "") if alt_data else "",
            "data_id": str(alt_data.get("data_id") or "") if alt_data else "",
            "embed_type": str(alt_data.get("embed_type") or "") if alt_data else "",
            "embed_id": str(alt_data.get("embed_id") or "") if alt_data else "",
            "iframe_url": _safe_url(alt_data.get("iframe_url")) if alt_data else "",
        } if alt_data else None,
        "nativeSeasons": [
            {
                "season": int(s.get("season") or 1),
                "episodes": [
                    {
                        "number": int(e.get("number") or 1),
                        "url": "" if is_ext_only else _safe_url(e.get("url"), allow_relative=True),
                    }
                    for e in (s.get("episodes") or [])
                ],
            }
            for s in seasons
        ] if not is_ext_only else [],
    }
    cfg_json = (
        json.dumps(player_cfg, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )

    switcher_html = ""
    if not is_ext_only and p1_url and has_alt:
        switcher_html = (
            f'<button type="button" class="p-btn{" active" if initial_mode == "p1" else ""}" id="btnP1">Плеер 1</button>'
            f'<button type="button" class="p-btn{" active" if initial_mode == "p2" else ""}" id="btnP2">Плеер 2</button>'
        )

    eps_html = ""
    if not is_ext_only and (len(seasons) > 1 or len(cur_eps) > 1):
        rows_ep = ""
        if len(seasons) > 1:
            s_links = "".join(
                f'<a class="ep-link{" active" if int(s.get("season") or 1) == active_season_num else ""}" '
                f'href="{_esc(_item_url(item, int(s.get("season") or 1)))}">Сезон {int(s.get("season") or 1)}</a>'
                for s in seasons
            )
            rows_ep += f'<div class="eps-row"><span class="eps-label">Сезоны:</span>{s_links}</div>'
        if cur_eps:
            e_links = "".join(
                f'<a class="ep-link{" active" if int(e.get("number") or 1) == active_ep_num else ""}" '
                f'href="{_esc(_item_url(item, active_season_num) + "?ep=" + str(int(e.get("number") or 1)))}" '
                f'data-ep="{int(e.get("number") or 1)}">{int(e.get("number") or 1)}</a>'
                for e in cur_eps
            )
            rows_ep += f'<div class="eps-row"><span class="eps-label">Серии:</span>{e_links}</div>'
        eps_html = f'<div class="eps-box" id="epsBox">{rows_ep}</div>'
    elif is_serial:
        eps_html = '<div class="eps-box" id="epsBox" style="display:none"></div>'

    sim_items = _find_similar_items(item, all_items, limit=10)
    sim_html = ""
    if sim_items:
        sim_html = (
            '<h2>Похожие</h2><div class="grid">'
            + "".join(_render_card(s) for s in sim_items)
            + "</div>"
        )

    schema_obj: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "TVSeries" if is_serial else "Movie",
        "name": title,
        "url": canonical,
    }
    if orig_title:
        schema_obj["alternateName"] = orig_title
    if poster:
        schema_obj["image"] = poster
    if desc:
        schema_obj["description"] = _truncate(desc, 300)
    if year:
        schema_obj["datePublished"] = str(int(year))
    if genres:
        schema_obj["genre"] = genres
    if r_kp:
        schema_obj["aggregateRating"] = {
            "@type": "AggregateRating",
            "ratingValue": str(r_kp),
            "bestRating": "10",
            "worstRating": "1",
        }
    crumbs_ld = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Главная", "item": base_url.rstrip("/") + "/"},
            {"@type": "ListItem", "position": 2, "name": sec_name, "item": base_url.rstrip("/") + sec_path},
            {"@type": "ListItem", "position": 3, "name": title, "item": canonical},
        ],
    }

    inline_js = f"""
<script>
(function(){{
  var CFG = {cfg_json};
  var box = document.getElementById("playerBox");
  var btn1 = document.getElementById("btnP1");
  var btn2 = document.getElementById("btnP2");
  var voWrap = document.getElementById("voWrap");
  var voSel = document.getElementById("voSel");
  var epsBox = document.getElementById("epsBox");
  var mode = CFG.initialMode;
  var curS = CFG.season || 1;
  var curE = CFG.episode || 1;
  var curVo = "";
  try {{ curVo = localStorage.getItem("kino_ext_vo_" + CFG.botId) || ""; }} catch(e){{}}
  if (!/^[a-zA-Z0-9_-]{{1,32}}$/.test(curVo)) curVo = "";
  var extSeasons = [];
  var extVoList = [];
  var hlsInst = null;
  var kpInst = null;
  var sdkLoaded = false;
  var adTimer = null;
  var adWatchdog = null;
  var adShown = false;

  function sendAdEvent(evName){{
    try {{
      var body = JSON.stringify({{event: evName}});
      if (navigator.sendBeacon) {{
        navigator.sendBeacon("/api/ad/event", new Blob([body], {{type: "application/json"}}));
      }} else {{
        fetch("/api/ad/event", {{method: "POST", headers: {{"Content-Type": "application/json"}}, body: body, keepalive: true}}).catch(function(){{}});
      }}
    }} catch(e){{}}
  }}
  function clearAdTimers(){{
    if (adTimer) {{ clearInterval(adTimer); adTimer = null; }}
    if (adWatchdog) {{ clearTimeout(adWatchdog); adWatchdog = null; }}
  }}
  function shouldShowAd(){{
    if (adShown || mode !== "p1" || CFG.isExtOnly || !CFG.ad || !CFG.ad.enabled || !CFG.ad.url) return false;
    var tgt = CFG.ad.target || "anime";
    var isAnime = CFG.itemType === "anime";
    if (tgt === "anime" && !isAnime) return false;
    if (tgt === "own" && isAnime) return false;
    var cd = Number(CFG.ad.cooldown_min) || 0;
    if (cd > 0) {{
      try {{
        var last = Number(localStorage.getItem("kino_ad_last_ts") || 0);
        if (last > 0 && (Date.now() - last) < cd * 60000) return false;
      }} catch(e){{}}
    }}
    return true;
  }}
  function cleanBox(){{
    clearAdTimers();
    if (kpInst) {{ try {{ kpInst.destroy(); }} catch(e){{}} kpInst = null; }}
    if (hlsInst) {{ try {{ hlsInst.destroy(); }} catch(e){{}} hlsInst = null; }}
    box.innerHTML = "";
  }}
  function loadHls(cb){{
    if (window.Hls) return cb();
    var s = document.createElement("script");
    s.src = "https://cdn.jsdelivr.net/npm/hls.js@1/dist/hls.min.js";
    s.onload = cb;
    document.head.appendChild(s);
  }}
  function mountP1Main(url, autoPlay){{
    cleanBox();
    if (!url) {{ box.innerHTML = '<div class="player-msg">Видеопоток недоступен</div>'; return; }}
    if (window.KinoPlayer && typeof window.KinoPlayer.mount === "function") {{
      var pTitle = CFG.h1Text || "";
      if (CFG.isSerial && curS && curE) pTitle += " · " + curS + " сезон, " + curE + " серия";
      kpInst = window.KinoPlayer.mount(box, {{
        src: url,
        title: pTitle,
        poster: CFG.poster || "",
        accent: "#ee5087",
        autoplay: Boolean(autoPlay)
      }});
      return;
    }}
    var v = document.createElement("video");
    v.controls = true; v.playsInline = true; v.preload = "metadata";
    if (CFG.poster) v.poster = CFG.poster;
    box.appendChild(v);
    if (/\\.m3u8($|\\?)/i.test(url) && !v.canPlayType("application/vnd.apple.mpegurl")) {{
      loadHls(function(){{
        if (window.Hls && window.Hls.isSupported()) {{
          hlsInst = new window.Hls();
          hlsInst.loadSource(url);
          hlsInst.attachMedia(v);
        }} else {{ v.src = url; }}
      }});
    }} else {{ v.src = url; }}
  }}
  function mountP1(url){{
    if (!url) {{ mountP1Main(url); return; }}
    if (!shouldShowAd()) {{ mountP1Main(url); return; }}
    adShown = true;
    cleanBox();
    var ad = CFG.ad;
    var layer = document.createElement("div");
    layer.className = "ad-layer";
    var av = document.createElement("video");
    av.playsInline = true;
    av.preload = "auto";
    av.src = ad.url;
    layer.appendChild(av);

    var top = document.createElement("div");
    top.className = "ad-top";
    var badge = document.createElement("span");
    badge.className = "ad-badge";
    badge.textContent = "Реклама";
    var muteBtn = document.createElement("button");
    muteBtn.type = "button";
    muteBtn.className = "ad-mute";
    muteBtn.textContent = "🔊";
    top.appendChild(badge);
    top.appendChild(muteBtn);
    layer.appendChild(top);

    var btm = document.createElement("div");
    btm.className = "ad-bottom";
    var info = document.createElement("div");
    info.className = "ad-info";
    if (ad.title) {{
      var tEl = document.createElement("div");
      tEl.className = "ad-title";
      tEl.textContent = ad.title;
      info.appendChild(tEl);
    }}
    if (ad.description) {{
      var dEl = document.createElement("div");
      dEl.className = "ad-desc";
      dEl.textContent = ad.description;
      info.appendChild(dEl);
    }}
    if (ad.link_url && /^https:\\/\\//i.test(ad.link_url)) {{
      var cta = document.createElement("a");
      cta.className = "ad-cta";
      cta.href = ad.link_url;
      cta.target = "_blank";
      cta.rel = "noopener noreferrer";
      cta.textContent = (ad.cta_text || "Перейти") + " ↗";
      cta.onclick = function(){{ sendAdEvent("click"); }};
      info.appendChild(cta);
    }}
    var skipBtn = document.createElement("button");
    skipBtn.type = "button";
    skipBtn.className = "ad-skip";
    var rem = Math.max(0, Number(ad.skip_after) || 0);
    if (rem > 0) {{
      skipBtn.disabled = true;
      skipBtn.textContent = "Пропустить через " + rem + " сек.";
    }} else {{
      skipBtn.textContent = "Пропустить ›";
    }}
    btm.appendChild(info);
    btm.appendChild(skipBtn);
    layer.appendChild(btm);

    var prog = document.createElement("div");
    prog.className = "ad-prog";
    var fill = document.createElement("div");
    fill.className = "ad-prog-fill";
    prog.appendChild(fill);
    layer.appendChild(prog);
    box.appendChild(layer);

    var finished = false;
    function finish(wasSkip){{
      if (finished) return;
      finished = true;
      clearAdTimers();
      try {{ localStorage.setItem("kino_ad_last_ts", String(Date.now())); }} catch(e){{}}
      if (wasSkip) sendAdEvent("skip");
      try {{ av.pause(); av.removeAttribute("src"); av.load(); }} catch(e){{}}
      if (mode === "p1") mountP1Main(url, true);
    }}
    function startCountdown(){{
      if (adTimer || rem <= 0) return;
      adTimer = setInterval(function(){{
        rem -= 1;
        if (rem <= 0) {{
          clearInterval(adTimer); adTimer = null;
          skipBtn.disabled = false;
          skipBtn.textContent = "Пропустить ›";
        }} else {{
          skipBtn.textContent = "Пропустить через " + rem + " сек.";
        }}
      }}, 1000);
    }}
    muteBtn.onclick = function(){{
      av.muted = !av.muted;
      muteBtn.textContent = av.muted ? "🔇" : "🔊";
    }};
    skipBtn.onclick = function(){{ if (!skipBtn.disabled) finish(true); }};
    av.onended = function(){{ finish(false); }};
    av.onerror = function(){{ finish(false); }};
    av.ontimeupdate = function(){{
      if (av.duration > 0) fill.style.width = Math.min(100, (av.currentTime / av.duration) * 100) + "%";
    }};
    av.onplaying = function(){{
      if (adWatchdog) {{ clearTimeout(adWatchdog); adWatchdog = null; }}
      sendAdEvent("view");
      startCountdown();
    }};
    adWatchdog = setTimeout(function(){{ if (av.readyState < 2) finish(false); }}, 7000);
    var p = av.play();
    if (p && typeof p.catch === "function") {{
      p.catch(function(){{
        av.muted = true;
        muteBtn.textContent = "🔇";
        var p2 = av.play();
        if (p2 && typeof p2.catch === "function") p2.catch(function(){{ finish(false); }});
      }});
    }}
  }}
  var sdkState = "idle";
  var sdkCbs = [];
  var p2Watchdog = null;
  var p2MountedKey = "";
  var p2FallbackTried = false;
  var userPickedEp = false;
  function getSdk(){{
    return (window.rendexSDK && typeof window.rendexSDK.init === "function")
      ? window.rendexSDK
      : ((window.RendexSDK && typeof window.RendexSDK.init === "function") ? window.RendexSDK : null);
  }}
  function flushSdkCbs(ok){{
    var list = sdkCbs.slice();
    sdkCbs = [];
    list.forEach(function(fn){{ try {{ fn(ok); }} catch(e){{}} }});
  }}
  function loadSdk(cb){{
    if (getSdk()) return cb(true);
    sdkCbs.push(cb);
    if (sdkState === "loading") return;
    sdkState = "loading";
    var urls = [
      "https://graphicslab.io/sdk/v2/rendex-sdk.min.js",
      "https://alt.graphicslab.io/sdk/v2/rendex-sdk.min.js"
    ];
    var idx = 0;
    function tryNext(){{
      if (getSdk()) {{ sdkState = "ready"; flushSdkCbs(true); return; }}
      if (idx >= urls.length) {{ sdkState = "failed"; flushSdkCbs(false); return; }}
      var sc = document.createElement("script");
      sc.src = urls[idx++];
      sc.async = true;
      sc.dataset.extS = "1";
      sc.onload = function(){{
        if (getSdk()) {{ sdkState = "ready"; flushSdkCbs(true); }}
        else {{ setTimeout(function(){{ if (getSdk()) {{ sdkState = "ready"; flushSdkCbs(true); }} else {{ tryNext(); }} }}, 250); }}
      }};
      sc.onerror = function(){{ tryNext(); }};
      document.head.appendChild(sc);
    }}
    tryNext();
  }}
  function clearP2Watchdog(){{
    if (p2Watchdog) {{ clearTimeout(p2Watchdog); p2Watchdog = null; }}
  }}
  function showP2Fallback(msg){{
    if (mode !== "p2") return;
    clearP2Watchdog();
    if (!p2FallbackTried && !CFG.isExtOnly && CFG.p1Url) {{
      p2FallbackTried = true;
      setMode("p1");
      return;
    }}
    box.innerHTML = "";
    var wrap = document.createElement("div");
    wrap.className = "player-msg";
    wrap.style.flexDirection = "column";
    wrap.style.gap = "10px";
    var txt = document.createElement("div");
    txt.textContent = msg || "Плеер временно не загрузился";
    wrap.appendChild(txt);
    var retry = document.createElement("button");
    retry.type = "button";
    retry.className = "p-btn";
    retry.textContent = "Попробовать снова";
    retry.onclick = function(){{
      if (sdkState === "failed") sdkState = "idle";
      p2MountedKey = "";
      mountP2(false);
    }};
    wrap.appendChild(retry);
    box.appendChild(wrap);
  }}
  function mountP2(afterResolve){{
    var a = CFG.alt;
    if (!a) {{ showP2Fallback("Плеер недоступен"); return; }}
    var hasExact = Boolean(a.iframe_url || (a.embed_type && a.embed_id));
    if (!hasExact && !afterResolve && (CFG.kpId || CFG.imdbId)) {{
      cleanBox();
      p2MountedKey = "";
      box.innerHTML = '<div class="player-msg">Загрузка...</div>';
      var q = new URLSearchParams();
      if (CFG.kpId) q.set("kp_id", String(CFG.kpId));
      if (CFG.imdbId) q.set("imdb_id", CFG.imdbId);
      fetch("/api/ext/resolve?" + q.toString()).then(function(r){{ return r.ok ? r.json() : null; }}).then(function(d){{
        if (d && d.found && d.alt_player) CFG.alt = d.alt_player;
        if (mode === "p2") mountP2(true);
      }}).catch(function(){{ if (mode === "p2") mountP2(true); }});
      return;
    }}
    var dt = a.embed_type || a.data_type || "";
    var di = a.embed_id || a.data_id || "";
    var pubId = String(a.publisher_id || "").replace(/\\D/g, "");
    var hasInsCfg = Boolean(pubId && dt && di);
    var hasIframe = Boolean(a.iframe_url && /^https:\\/\\//i.test(a.iframe_url));
    var useInsForControls = hasInsCfg && Boolean(curVo || (CFG.isSerial && userPickedEp));
    var useIframe = hasIframe && !useInsForControls;
    var hidePl = (!CFG.isSerial || extSeasons.length > 0 || CFG.nativeSeasons.length > 0) ? "1" : "0";
    var nextKey = useIframe
      ? ("ifr|" + a.iframe_url)
      : ("ins|" + pubId + "|" + dt + "|" + di + "|" + hidePl + "|" + (CFG.isSerial ? (curS + "|" + curE) : "0") + "|" + curVo);
    if (p2MountedKey === nextKey && box.querySelector("iframe,ins")) return;

    cleanBox();
    clearP2Watchdog();
    p2MountedKey = nextKey;

    if (useIframe) {{
      var f = document.createElement("iframe");
      f.src = a.iframe_url;
      f.setAttribute("allow", "autoplay; fullscreen; encrypted-media; picture-in-picture");
      f.setAttribute("allowfullscreen", "true");
      f.setAttribute("referrerpolicy", "strict-origin-when-cross-origin");
      f.setAttribute("loading", "eager");
      box.appendChild(f);
      return;
    }}
    if (!hasInsCfg) {{
      showP2Fallback("Источник видео не найден");
      return;
    }}
    var ins = document.createElement("ins");
    ins.setAttribute("data-publisher-id", pubId);
    ins.setAttribute("data-type", dt);
    ins.setAttribute("data-id", di);
    ins.setAttribute("data-design", "5");
    ins.setAttribute("data-color1", "#c2255c");
    ins.setAttribute("data-width", "100%");
    ins.setAttribute("data-height", "100%");
    if (hidePl === "1") ins.setAttribute("data-hideplaylist", "1");
    if (CFG.isSerial) {{
      ins.setAttribute("data-season", String(curS));
      ins.setAttribute("data-episodes", String(curE));
    }}
    if (curVo) ins.setAttribute("data-voiceover", curVo);
    if (CFG.poster) ins.setAttribute("data-poster", CFG.poster);
    box.appendChild(ins);
    if (!sdkLoaded) {{ sdkLoaded = true; }}
    loadSdk(function(ok){{
      if (mode !== "p2" || p2MountedKey !== nextKey) return;
      if (!ok) {{ showP2Fallback("Не удалось загрузить плеер (возможно, блокировщик рекламы)"); return; }}
      var sdk = getSdk();
      if (sdk) {{
        try {{ sdk.init(); }} catch(e){{}}
      }}
    }});
    p2Watchdog = setTimeout(function(){{
      if (mode === "p2" && p2MountedKey === nextKey && !box.querySelector("iframe")) {{
        var sdk = getSdk();
        if (sdk) {{ try {{ sdk.init(); }} catch(e){{}} }}
        setTimeout(function(){{
          if (mode === "p2" && p2MountedKey === nextKey && !box.querySelector("iframe")) {{
            showP2Fallback("Плеер не отвечает");
          }}
        }}, 2500);
      }}
    }}, 3000);
  }}
  function renderExtEpisodes(){{
    if (!epsBox || !extSeasons.length || mode !== "p2") return;
    epsBox.style.display = "block";
    var html = "";
    if (extSeasons.length > 1) {{
      html += '<div class="eps-row"><span class="eps-label">Сезоны:</span>';
      extSeasons.forEach(function(s){{
        html += '<button type="button" class="ep-link' + (Number(s.season) === Number(curS) ? " active" : "") + '" data-xs="' + s.season + '">Сезон ' + s.season + '</button>';
      }});
      html += '</div>';
    }}
    var so = extSeasons.find(function(s){{ return Number(s.season) === Number(curS); }}) || extSeasons[0];
    curS = Number(so.season) || 1;
    var eps = so.episodes || [];
    if (eps.length && eps.indexOf(curE) === -1) curE = Number(eps[0]) || 1;
    html += '<div class="eps-row"><span class="eps-label">Серии:</span>';
    eps.forEach(function(e){{
      html += '<button type="button" class="ep-link' + (Number(e) === Number(curE) ? " active" : "") + '" data-xe="' + e + '">' + e + '</button>';
    }});
    html += '</div>';
    epsBox.innerHTML = html;
    epsBox.querySelectorAll("[data-xs]").forEach(function(b){{
      b.onclick = function(){{ userPickedEp = true; curS = Number(b.getAttribute("data-xs")) || 1; curE = 1; renderExtEpisodes(); mountP2(true); }};
    }});
    epsBox.querySelectorAll("[data-xe]").forEach(function(b){{
      b.onclick = function(){{ userPickedEp = true; curE = Number(b.getAttribute("data-xe")) || 1; renderExtEpisodes(); mountP2(true); }};
    }});
  }}
  function renderVo(){{
    if (!voWrap || !voSel) return;
    if (mode !== "p2" || !extVoList.length) {{ voWrap.style.display = "none"; return; }}
    voSel.innerHTML = '<option value="">Озвучка: авто</option>';
    extVoList.forEach(function(v){{
      var o = document.createElement("option");
      o.value = v.id; o.textContent = v.name;
      if (String(v.id) === curVo) o.selected = true;
      voSel.appendChild(o);
    }});
    voSel.onchange = function(){{
      curVo = voSel.value || "";
      try {{ if (curVo) localStorage.setItem("kino_ext_vo_" + CFG.botId, curVo); else localStorage.removeItem("kino_ext_vo_" + CFG.botId); }} catch(e){{}}
      mountP2(true);
    }};
    voWrap.style.display = "inline-flex";
  }}
  function fetchMeta(){{
    if (extVoList.length || extSeasons.length || (!CFG.kpId && !CFG.imdbId)) return;
    var q = new URLSearchParams();
    if (CFG.kpId) q.set("kp_id", String(CFG.kpId));
    if (CFG.imdbId) q.set("imdb_id", CFG.imdbId);
    if (CFG.isSerial) q.set("media_type", "serial");
    fetch("/api/ext/meta?" + q.toString()).then(function(r){{ return r.ok ? r.json() : null; }}).then(function(d){{
      if (!d) return;
      var hadSeasons = extSeasons.length > 0;
      if (Array.isArray(d.seasons) && d.seasons.length) extSeasons = d.seasons;
      if (Array.isArray(d.voiceovers) && d.voiceovers.length) extVoList = d.voiceovers;
      renderVo();
      if (extSeasons.length && mode === "p2") {{
        renderExtEpisodes();
        if (!hadSeasons && !box.querySelector("iframe")) mountP2(true);
      }}
    }}).catch(function(){{}});
  }}
  function setMode(next){{
    mode = next;
    clearP2Watchdog();
    if (btn1) btn1.classList.toggle("active", mode === "p1");
    if (btn2) btn2.classList.toggle("active", mode === "p2");
    renderVo();
    if (mode === "p2") {{ p2MountedKey = ""; fetchMeta(); mountP2(false); }}
    else {{ p2MountedKey = ""; mountP1(CFG.p1Url); }}
  }}
    if (btn1) btn1.onclick = function(){{ setMode("p1"); }};
  if (btn2) btn2.onclick = function(){{ setMode("p2"); }};
  if (!CFG.logo && CFG.botId && !CFG.isExtOnly) {{
    var qm = new URLSearchParams();
    qm.set("bot_id", CFG.botId);
    if (CFG.kpId) qm.set("kp_id", String(CFG.kpId));
    if (CFG.imdbId) qm.set("imdb_id", CFG.imdbId);
    fetch("/api/miniapp/tmdb?" + qm.toString()).then(function(r){{ return r.ok ? r.json() : null; }}).then(function(d){{
      var lUrl = d && (d.logo || (d.meta && d.meta.logo));
      var h1 = document.getElementById("detailTitleH1");
      if (!h1 || !lUrl || !/^https:\\/\\//i.test(String(lUrl))) return;
      var img = document.createElement("img");
      img.className = "detail-logo";
      img.src = String(lUrl);
      img.alt = CFG.h1Text || "";
      img.setAttribute("referrerpolicy", "no-referrer");
      img.onerror = function(){{ h1.className = ""; h1.textContent = CFG.h1Text || ""; }};
      h1.className = "detail-h1-logo";
      h1.innerHTML = "";
      h1.appendChild(img);
    }}).catch(function(){{}});
  }}
  setMode(mode);

  // ---- Ratings (Like/Dislike) & Comments (Supabase via /api/media/*) ----
  var mediaKey = String(CFG.mediaKey || "").trim();
  var btnLike = document.getElementById("btnLike");
  var btnDislike = document.getElementById("btnDislike");
  var likeCnt = document.getElementById("likeCnt");
  var dislikeCnt = document.getElementById("dislikeCnt");
  var ratePct = document.getElementById("ratePct");
  var cmtForm = document.getElementById("cmtForm");
  var cmtAuthNote = document.getElementById("cmtAuthNote");
  var cmtAsName = document.getElementById("cmtAsName");
  var cmtText = document.getElementById("cmtText");
  var cmtChars = document.getElementById("cmtChars");
  var cmtMsg = document.getElementById("cmtMsg");
  var cmtSubmit = document.getElementById("cmtSubmit");
  var cmtList = document.getElementById("cmtList");
  var cmtCount = document.getElementById("cmtCount");
  var curVote = 0;
  var curComments = [];
  var rateBusy = false;
  var isSignedIn = false;

  function applyAuthUi(viewer){{
    isSignedIn = Boolean(viewer && viewer.signed_in);
    if (cmtForm) cmtForm.style.display = isSignedIn ? "flex" : "none";
    if (cmtAuthNote) cmtAuthNote.style.display = isSignedIn ? "none" : "flex";
    if (cmtAsName) cmtAsName.textContent = (isSignedIn && viewer.display_name) ? String(viewer.display_name) : "";
  }}

  function setCmtMsg(text, kind){{
    if (!cmtMsg) return;
    cmtMsg.textContent = text || "";
    cmtMsg.className = "cmt-msg" + (kind ? (" " + kind) : "");
  }}
  function renderRating(likes, dislikes, userVote){{
    var l = Math.max(0, Number(likes) || 0);
    var d = Math.max(0, Number(dislikes) || 0);
    curVote = (userVote === 1 || userVote === -1) ? userVote : 0;
    if (likeCnt) likeCnt.textContent = String(l);
    if (dislikeCnt) dislikeCnt.textContent = String(d);
    if (btnLike) {{
      btnLike.classList.toggle("active-like", curVote === 1);
      btnLike.setAttribute("aria-pressed", curVote === 1 ? "true" : "false");
    }}
    if (btnDislike) {{
      btnDislike.classList.toggle("active-dislike", curVote === -1);
      btnDislike.setAttribute("aria-pressed", curVote === -1 ? "true" : "false");
    }}
    if (ratePct) {{
      var total = l + d;
      ratePct.textContent = total > 0 ? (Math.round((l / total) * 100) + "%") : "";
    }}
  }}
  function formatDateRu(raw){{
    if (!raw) return "";
    try {{
      var dt = new Date(raw);
      if (isNaN(dt.getTime())) return "";
      return dt.toLocaleString("ru-RU", {{day:"2-digit", month:"2-digit", year:"numeric", hour:"2-digit", minute:"2-digit"}});
    }} catch(e){{ return ""; }}
  }}
  var activeReplyRootId = null;
  var activeReplyMention = "";
  var cmtVoteBusy = {{}};

  function safeAvatarUrl(raw){{
    var s = String(raw || "").trim();
    if (!s) return "";
    if (/^\\/api\\/avatar\\/tg\\/\\d+$/.test(s)) return s;
    if (/^https:\\/\\//i.test(s) && s.length <= 500) return s;
    return "";
  }}
  function makeAvatarEl(name, rawUrl){{
    var wrap = document.createElement("div");
    wrap.className = "cmt-avatar";
    var ch = (String(name || "Г").trim().charAt(0) || "Г").toUpperCase();
    var u = safeAvatarUrl(rawUrl);
    if (u) {{
      var img = document.createElement("img");
      img.src = u;
      img.alt = "";
      img.loading = "lazy";
      img.setAttribute("referrerpolicy", "no-referrer");
      img.onerror = function(){{ wrap.textContent = ch; }};
      wrap.appendChild(img);
    }} else {{
      wrap.textContent = ch;
    }}
    return wrap;
  }}
  function sendCommentVote(commentId, targetVal){{
    var cid = String(commentId || "").trim();
    if (!cid || cmtVoteBusy[cid]) return;
    var found = curComments.find(function(x){{ return String(x.id) === cid; }});
    var prevVote = found ? (Number(found.user_vote) || 0) : 0;
    var nextVote = (prevVote === targetVal) ? 0 : targetVal;
    cmtVoteBusy[cid] = true;
    fetch("/api/media/comments/" + encodeURIComponent(cid) + "/rate", {{
      method: "POST",
      credentials: "same-origin",
      headers: {{"Content-Type": "application/json", "X-Requested-With": "fetch"}},
      body: JSON.stringify({{vote: nextVote}})
    }}).then(function(r){{ return r.json().then(function(d){{ return {{ok: r.ok, data: d}}; }}); }}).then(function(res){{
      if (res.ok && res.data) {{
        curComments = curComments.map(function(x){{
          if (String(x.id) !== cid) return x;
          var copy = Object.assign({{}}, x);
          copy.likes = Math.max(0, Number(res.data.likes) || 0);
          copy.dislikes = Math.max(0, Number(res.data.dislikes) || 0);
          copy.user_vote = (res.data.user_vote === 1 || res.data.user_vote === -1) ? res.data.user_vote : 0;
          return copy;
        }});
        renderComments(curComments);
      }} else {{
        setCmtMsg((res.data && res.data.error) || "Не удалось оценить комментарий", "err");
      }}
    }}).catch(function(){{
      setCmtMsg("Ошибка сети при оценке комментария", "err");
    }}).finally(function(){{
      delete cmtVoteBusy[cid];
    }});
  }}
  function buildCommentItem(c, rootId, isReply){{
    var item = document.createElement("article");
    item.className = "cmt-item" + (isReply ? " is-reply" : "");
    item.appendChild(makeAvatarEl(c.author_name, c.avatar_url));

    var main = document.createElement("div");
    main.className = "cmt-main";

    var top = document.createElement("div");
    top.className = "cmt-item-top";
    var author = document.createElement("span");
    author.className = "cmt-author";
    author.textContent = String(c.author_name || "Гость");
    top.appendChild(author);
    if (c.is_verified) {{
      var badge = document.createElement("span");
      badge.className = "cmt-badge";
      badge.textContent = "профиль";
      top.appendChild(badge);
    }}
    var dtTxt = formatDateRu(c.created_at);
    if (dtTxt) {{
      var dt = document.createElement("span");
      dt.className = "cmt-date";
      dt.textContent = dtTxt;
      top.appendChild(dt);
    }}
    if (c.is_own && c.id) {{
      var del = document.createElement("button");
      del.type = "button";
      del.className = "cmt-del";
      del.textContent = "Удалить";
      var armed = false;
      var armTimer = null;
      del.onclick = function(){{
        if (!armed) {{
          armed = true;
          del.textContent = "Точно удалить?";
          armTimer = setTimeout(function(){{ armed = false; del.textContent = "Удалить"; }}, 4000);
          return;
        }}
        if (armTimer) clearTimeout(armTimer);
        del.disabled = true;
        fetch("/api/media/comments/" + encodeURIComponent(String(c.id)), {{
          method: "DELETE",
          credentials: "same-origin",
          headers: {{"X-Requested-With": "fetch"}}
        }}).then(function(r){{ return r.json().then(function(d){{ return {{ok: r.ok, data: d}}; }}); }}).then(function(res){{
          if (res.ok) {{
            var delId = String(c.id);
            renderComments(curComments.filter(function(x){{ return String(x.id) !== delId && String(x.parent_id || "") !== delId; }}));
            setCmtMsg("Комментарий удалён", "ok");
          }} else {{
            del.disabled = false;
            armed = false;
            del.textContent = "Удалить";
            setCmtMsg((res.data && res.data.error) || "Не удалось удалить", "err");
          }}
        }}).catch(function(){{
          del.disabled = false;
          armed = false;
          del.textContent = "Удалить";
          setCmtMsg("Ошибка сети", "err");
        }});
      }};
      top.appendChild(del);
    }}
    var body = document.createElement("p");
    body.className = "cmt-body";
    body.textContent = String(c.body || "");

    var actions = document.createElement("div");
    actions.className = "cmt-actions";
    var uv = Number(c.user_vote) || 0;
    var bLike = document.createElement("button");
    bLike.type = "button";
    bLike.className = "cmt-act-btn" + (uv === 1 ? " active-like" : "");
    bLike.setAttribute("aria-pressed", uv === 1 ? "true" : "false");
    bLike.textContent = "👍 " + String(Math.max(0, Number(c.likes) || 0));
    bLike.onclick = function(){{ sendCommentVote(c.id, 1); }};
    actions.appendChild(bLike);

    var bDis = document.createElement("button");
    bDis.type = "button";
    bDis.className = "cmt-act-btn" + (uv === -1 ? " active-dislike" : "");
    bDis.setAttribute("aria-pressed", uv === -1 ? "true" : "false");
    bDis.textContent = "👎 " + String(Math.max(0, Number(c.dislikes) || 0));
    bDis.onclick = function(){{ sendCommentVote(c.id, -1); }};
    actions.appendChild(bDis);

    if (isSignedIn && rootId) {{
      var bRep = document.createElement("button");
      bRep.type = "button";
      bRep.className = "cmt-act-btn";
      bRep.textContent = "Ответить";
      bRep.onclick = function(){{
        activeReplyRootId = String(rootId);
        activeReplyMention = isReply && c.author_name ? ("@" + String(c.author_name) + ", ") : "";
        renderComments(curComments);
      }};
      actions.appendChild(bRep);
    }}

    main.appendChild(top);
    main.appendChild(body);
    main.appendChild(actions);
    item.appendChild(main);
    return item;
  }}
  function buildReplyForm(rootId){{
    var form = document.createElement("form");
    form.className = "cmt-reply-form";
    form.autocomplete = "off";
    var ta = document.createElement("textarea");
    ta.className = "cmt-text";
    ta.maxLength = 1000;
    ta.placeholder = "Напишите ответ...";
    ta.value = activeReplyMention || "";
    var foot = document.createElement("div");
    foot.className = "cmt-reply-actions";
    var rMsg = document.createElement("span");
    rMsg.className = "cmt-msg";
    var btns = document.createElement("div");
    btns.className = "cmt-reply-btns";
    var cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "cmt-cancel";
    cancelBtn.textContent = "Отмена";
    cancelBtn.onclick = function(){{
      activeReplyRootId = null;
      activeReplyMention = "";
      renderComments(curComments);
    }};
    var subBtn = document.createElement("button");
    subBtn.type = "submit";
    subBtn.className = "cmt-submit";
    subBtn.textContent = "Ответить";
    btns.appendChild(cancelBtn);
    btns.appendChild(subBtn);
    foot.appendChild(rMsg);
    foot.appendChild(btns);
    form.appendChild(ta);
    form.appendChild(foot);
    form.onsubmit = function(ev){{
      ev.preventDefault();
      var txt = ta.value.trim();
      if (txt.length < 2) {{ rMsg.className = "cmt-msg err"; rMsg.textContent = "Минимум 2 символа"; return; }}
      subBtn.disabled = true;
      rMsg.className = "cmt-msg";
      rMsg.textContent = "Отправка...";
      fetch("/api/media/comments", {{
        method: "POST",
        credentials: "same-origin",
        headers: {{"Content-Type": "application/json", "X-Requested-With": "fetch"}},
        body: JSON.stringify({{media_key: mediaKey, body: txt, parent_id: rootId}})
      }}).then(function(r){{ return r.json().then(function(d){{ return {{status: r.status, ok: r.ok, data: d}}; }}); }}).then(function(res){{
        if (res.ok && res.data && res.data.comment) {{
          activeReplyRootId = null;
          activeReplyMention = "";
          renderComments([res.data.comment].concat(curComments));
          setCmtMsg("Ответ опубликован", "ok");
        }} else if (res.status === 401) {{
          applyAuthUi(null);
          activeReplyRootId = null;
          renderComments(curComments);
          setCmtMsg("Войдите в аккаунт, чтобы ответить", "err");
        }} else {{
          rMsg.className = "cmt-msg err";
          rMsg.textContent = (res.data && res.data.error) || "Не удалось отправить ответ";
          subBtn.disabled = false;
        }}
      }}).catch(function(){{
        rMsg.className = "cmt-msg err";
        rMsg.textContent = "Ошибка сети";
        subBtn.disabled = false;
      }});
    }};
    setTimeout(function(){{
      try {{ ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length); }} catch(e){{}}
    }}, 10);
    return form;
  }}
  function renderComments(list){{
    curComments = Array.isArray(list) ? list : [];
    if (cmtCount) cmtCount.textContent = String(curComments.length);
    if (!cmtList) return;
    cmtList.innerHTML = "";
    if (!curComments.length) {{
      var empty = document.createElement("div");
      empty.className = "cmt-empty";
      empty.textContent = "Пока нет комментариев. Будьте первым!";
      cmtList.appendChild(empty);
      return;
    }}
    var byId = {{}};
    curComments.forEach(function(c){{ if (c && c.id) byId[String(c.id)] = c; }});
    var roots = [];
    var repliesByRoot = {{}};
    curComments.forEach(function(c){{
      if (!c) return;
      var pid = c.parent_id ? String(c.parent_id) : "";
      if (pid && byId[pid]) {{
        if (!repliesByRoot[pid]) repliesByRoot[pid] = [];
        repliesByRoot[pid].push(c);
      }} else {{
        roots.push(c);
      }}
    }});
    roots.forEach(function(root){{
      var rid = String(root.id || "");
      var thread = document.createElement("div");
      thread.className = "cmt-thread";
      thread.appendChild(buildCommentItem(root, rid, false));
      var reps = (repliesByRoot[rid] || []).slice().sort(function(a, b){{
        return String(a.created_at || "").localeCompare(String(b.created_at || ""));
      }});
      if (reps.length) {{
        var rBox = document.createElement("div");
        rBox.className = "cmt-replies";
        reps.forEach(function(rep){{ rBox.appendChild(buildCommentItem(rep, rid, true)); }});
        thread.appendChild(rBox);
      }}
      if (isSignedIn && activeReplyRootId && activeReplyRootId === rid) {{
        thread.appendChild(buildReplyForm(rid));
      }}
      cmtList.appendChild(thread);
    }});
  }}
  function loadFeedback(){{
    if (!mediaKey) return;
    fetch("/api/media/feedback?id=" + encodeURIComponent(mediaKey), {{
      credentials: "same-origin",
      cache: "no-store"
    }}).then(function(r){{ return r.json().then(function(d){{ return {{ok: r.ok, data: d}}; }}); }}).then(function(res){{
      if (!res.ok || !res.data) {{
        if (cmtList) {{
          cmtList.innerHTML = "";
          var er = document.createElement("div");
          er.className = "cmt-empty";
          er.textContent = (res.data && res.data.error) || "Оценки и комментарии временно недоступны";
          cmtList.appendChild(er);
        }}
        return;
      }}
      applyAuthUi(res.data.viewer || null);
      renderRating(res.data.likes, res.data.dislikes, res.data.user_vote);
      renderComments(res.data.comments || []);
    }}).catch(function(){{
      if (cmtList) {{
        cmtList.innerHTML = "";
        var er = document.createElement("div");
        er.className = "cmt-empty";
        er.textContent = "Не удалось загрузить комментарии";
        cmtList.appendChild(er);
      }}
    }});
  }}
  function sendVote(val){{
    if (!mediaKey || rateBusy) return;
    var nextVote = (curVote === val) ? 0 : val;
    rateBusy = true;
    if (btnLike) btnLike.disabled = true;
    if (btnDislike) btnDislike.disabled = true;
    fetch("/api/media/rate", {{
      method: "POST",
      credentials: "same-origin",
      headers: {{"Content-Type": "application/json", "X-Requested-With": "fetch"}},
      body: JSON.stringify({{media_key: mediaKey, vote: nextVote}})
    }}).then(function(r){{ return r.json().then(function(d){{ return {{ok: r.ok, data: d}}; }}); }}).then(function(res){{
      if (res.ok && res.data) {{
        renderRating(res.data.likes, res.data.dislikes, res.data.user_vote);
      }} else {{
        setCmtMsg((res.data && res.data.error) || "Не удалось сохранить оценку", "err");
      }}
    }}).catch(function(){{
      setCmtMsg("Ошибка сети при сохранении оценки", "err");
    }}).finally(function(){{
      rateBusy = false;
      if (btnLike) btnLike.disabled = false;
      if (btnDislike) btnDislike.disabled = false;
    }});
  }}
  if (btnLike) btnLike.onclick = function(){{ sendVote(1); }};
  if (btnDislike) btnDislike.onclick = function(){{ sendVote(-1); }};
  if (cmtText && cmtChars) {{
    var updChars = function(){{ cmtChars.textContent = cmtText.value.length + " / 1000"; }};
    cmtText.oninput = updChars;
    updChars();
  }}
  if (cmtForm) {{
    cmtForm.onsubmit = function(ev){{
      ev.preventDefault();
      if (!mediaKey || !cmtText) return;
      if (!isSignedIn) {{
        applyAuthUi(null);
        return;
      }}
      var textVal = cmtText.value.trim();
      if (textVal.length < 2) {{ setCmtMsg("Напишите минимум 2 символа", "err"); return; }}
      if (cmtSubmit) cmtSubmit.disabled = true;
      setCmtMsg("Отправка...", "");
      fetch("/api/media/comments", {{
        method: "POST",
        credentials: "same-origin",
        headers: {{"Content-Type": "application/json", "X-Requested-With": "fetch"}},
        body: JSON.stringify({{media_key: mediaKey, body: textVal}})
      }}).then(function(r){{ return r.json().then(function(d){{ return {{status: r.status, ok: r.ok, data: d}}; }}); }}).then(function(res){{
        if (res.ok && res.data && res.data.comment) {{
          cmtText.value = "";
          if (cmtChars) cmtChars.textContent = "0 / 1000";
          renderComments([res.data.comment].concat(curComments));
          setCmtMsg("Комментарий опубликован", "ok");
        }} else if (res.status === 401) {{
          applyAuthUi(null);
          setCmtMsg("Войдите в аккаунт, чтобы оставить комментарий", "err");
        }} else {{
          setCmtMsg((res.data && res.data.error) || "Не удалось отправить комментарий", "err");
        }}
      }}).catch(function(){{
        setCmtMsg("Ошибка сети при отправке", "err");
      }}).finally(function(){{
        if (cmtSubmit) cmtSubmit.disabled = false;
      }});
    }};
  }}
  loadFeedback();
}})();
</script>"""

    if logo_url:
        h1_block = (
            f'<h1 id="detailTitleH1" class="detail-h1-logo">'
            f'<img class="detail-logo" src="{_esc(logo_url)}" alt="{_esc(h1_text)}" '
            f'referrerpolicy="no-referrer" loading="eager" '
            f'onerror="var h=this.parentNode;h.className=\'\';h.textContent=this.alt" />'
            f'</h1>'
        )
    else:
        h1_block = f'<h1 id="detailTitleH1">{_esc(h1_text)}</h1>'

    body = f"""
<nav class="crumbs" aria-label="Хлебные крошки">
  <a href="/">Главная</a> → <a href="{sec_path}">{_esc(sec_name)}</a> → <span>{_esc(title)}</span>
</nav>
<div class="detail-head">
  <div class="detail-poster">{poster_html}</div>
  <div class="detail-info">
    {h1_block}
    {f'<div class="orig">{_esc(orig_title)}</div>' if orig_title else ''}
    <table class="meta">{"".join(rows_html)}</table>
    {f'<p class="desc">{_esc(desc)}</p>' if desc else ''}
  </div>
</div>
<div class="player-box" id="playerBox"><div class="player-msg">Загрузка плеера...</div></div>
<div class="p-bar">
  {switcher_html}
  <span id="voWrap" style="display:none;align-items:center;gap:6px"><select class="vo-sel" id="voSel" aria-label="Выбор озвучки"></select></span>
  <div class="rate-wrap" role="group" aria-label="Оценка видео">
    <button type="button" class="rate-btn" id="btnLike" aria-pressed="false" title="Нравится">👍 <span id="likeCnt">0</span></button>
    <button type="button" class="rate-btn" id="btnDislike" aria-pressed="false" title="Не нравится">👎 <span id="dislikeCnt">0</span></button>
    <span class="rate-pct" id="ratePct"></span>
  </div>
</div>
{eps_html}
{_render_ad_slot("below-player", "Рекламный баннер под плеером", "728×90 / адаптивный", "ad-slot-mid")}
<section class="cmt-sec" id="comments" aria-label="Комментарии">
  <div class="cmt-head">
    <h2>Комментарии</h2>
    <span class="cmt-count" id="cmtCount">0</span>
  </div>
  <div class="cmt-auth-note" id="cmtAuthNote">
    <span>Чтобы опубликовать комментарий, войдите в аккаунт.</span>
    <a class="cmt-login-btn" href="/old">Войти / Регистрация</a>
  </div>
  <form class="cmt-form" id="cmtForm" autocomplete="off" style="display:none">
    <div class="cmt-as">Комментарий от имени: <b id="cmtAsName"></b></div>
    <textarea class="cmt-text" id="cmtText" maxlength="1000" placeholder="Напишите комментарий к видео..." aria-label="Текст комментария"></textarea>
    <div class="cmt-foot">
      <span class="cmt-msg" id="cmtMsg" role="status" aria-live="polite"></span>
      <div class="cmt-meta-r">
        <span class="cmt-chars" id="cmtChars">0 / 1000</span>
        <button type="submit" class="cmt-submit" id="cmtSubmit">Отправить</button>
      </div>
    </div>
  </form>
  <div class="cmt-list" id="cmtList"><div class="cmt-empty">Загрузка комментариев...</div></div>
</section>
{sim_html}
{inline_js}"""

    return _render_shell(
        title=seo_title,
        description=seo_desc,
        canonical=canonical,
        body_html=body,
        active_nav="series" if t_lbl == "Сериал" else ("anime" if t_lbl == "Аниме" else "movies"),
        og_type="video.tv_show" if is_serial else "video.movie",
        og_image=poster,
        json_ld=[schema_obj, crumbs_ld],
    )
