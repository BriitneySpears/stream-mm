"""
Clean, light, touch-first cinema web app served at /new (ikino.plus/new).
Shares the exact same catalog, Player 1 / Player 2, auth, ratings, and comments APIs.
"""

from __future__ import annotations

import html
import json
import re
from typing import Any


def _esc(val: object) -> str:
    return html.escape(str(val or ""), quote=True)


def _safe_url(raw: Any, allow_relative: bool = False) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    if s.lower().startswith(("http://", "https://")):
        return s
    if allow_relative and s.startswith("/") and not s.startswith("//"):
        return s
    return ""


def _type_label(it: dict[str, Any]) -> str:
    t = str(it.get("type") or "").strip().lower()
    if t in ("serial", "series", "tv"):
        return "Сериал"
    if t == "anime":
        return "Аниме"
    if t in ("movie", "film"):
        return "Фильм"
    seasons = it.get("seasons") or []
    if isinstance(seasons, list) and len(seasons) > 1:
        return "Сериал"
    return "Фильм"


def _compact_initial_item(it: dict[str, Any]) -> dict[str, Any]:
    raw_seasons = it.get("seasons") if isinstance(it.get("seasons"), list) else []
    seasons_out: list[dict[str, Any]] = []
    for s in raw_seasons[:30]:
        if not isinstance(s, dict):
            continue
        eps_out = []
        for e in (s.get("episodes") or [])[:200]:
            if not isinstance(e, dict):
                continue
            eps_out.append({
                "number": int(e.get("number") or 1),
                "url": _safe_url(e.get("url"), allow_relative=True),
            })
        seasons_out.append({"season": int(s.get("season") or 1), "episodes": eps_out})

    alt = it.get("alt_player") if isinstance(it.get("alt_player"), dict) else None
    alt_out = None
    if alt:
        alt_out = {
            "publisher_id": str(alt.get("publisher_id") or ""),
            "data_type": str(alt.get("data_type") or ""),
            "data_id": str(alt.get("data_id") or ""),
            "embed_type": str(alt.get("embed_type") or ""),
            "embed_id": str(alt.get("embed_id") or ""),
            "iframe_url": _safe_url(alt.get("iframe_url")),
        }

    return {
        "bot_id": str(it.get("bot_id") or ""),
        "kp_id": it.get("kp_id"),
        "imdb_id": str(it.get("imdb_id") or ""),
        "title": str(it.get("title") or "Без названия").strip(),
        "original_title": str(it.get("original_title") or "").strip(),
        "type": str(it.get("type") or "").strip(),
        "year": it.get("year"),
        "rating_kp": it.get("rating_kp"),
        "rating_imdb": it.get("rating_imdb"),
        "countries": [str(c).strip() for c in (it.get("countries") or []) if str(c).strip()][:4],
        "genres": [str(g).strip() for g in (it.get("genres") or []) if str(g).strip()][:5],
        "poster": _safe_url(it.get("poster")),
        "backdrop": _safe_url(it.get("backdrop")),
        "description": str(it.get("description") or "").strip()[:1200],
        "source_only": bool(it.get("source_only")),
        "alt_player": alt_out,
        "seasons": seasons_out,
    }


def _render_initial_row_html(it: dict[str, Any], idx: int) -> str:
    title = str(it.get("title") or "Без названия")
    orig = str(it.get("original_title") or "")
    norm_t = re.sub(r"[^a-zа-я0-9]+", " ", title.lower().replace("ё", "е")).strip()
    norm_o = re.sub(r"[^a-zа-я0-9]+", " ", orig.lower().replace("ё", "е")).strip()
    display_title = f"{title} ({orig})" if (orig and norm_o != norm_t) else title
    poster = _safe_url(it.get("poster"))
    initial_ch = (title.strip()[:1] or "К").upper()
    if poster:
        thumb = (
            f'<img src="{_esc(poster)}" alt="{_esc(title)}" loading="lazy" '
            f'referrerpolicy="no-referrer" '
            f'onerror="var s=document.createElement(\'span\');s.className=\'thumb-fallback\';s.textContent={_esc(json.dumps(initial_ch, ensure_ascii=False))};this.parentNode.replaceChild(s,this)" />'
        )
    else:
        thumb = f'<span class="thumb-fallback">{_esc(initial_ch)}</span>'

    meta_parts = [_type_label(it)]
    if it.get("year"):
        meta_parts.append(str(it["year"]))
    if it.get("rating_kp"):
        meta_parts.append(f'kp: {it["rating_kp"]}')
    if it.get("rating_imdb"):
        meta_parts.append(f'imdb: {it["rating_imdb"]}')

    sub_parts = []
    if it.get("countries"):
        sub_parts.append(", ".join(it["countries"][:2]))
    if it.get("genres"):
        sub_parts.append(", ".join(it["genres"][:4]))
    sub_html = f'<div class="row-sub">{_esc(" | ".join(sub_parts))}</div>' if sub_parts else ""

    return (
        f'<button type="button" class="media-row" data-init-idx="{idx}">'
        f'<div class="thumb-wrap">{thumb}</div>'
        f'<div class="row-body">'
        f'<div class="row-title">{_esc(display_title)}</div>'
        f'<div class="row-meta">{_esc(" | ".join(meta_parts))}</div>'
        f'{sub_html}'
        f'</div></button>'
    )


def render_new_site_html(
    *,
    base_url: str = "https://ikino.plus",
    initial_items: list[dict[str, Any]] | None = None,
) -> str:
    canonical = base_url.rstrip("/") + "/new"
    safe_canonical = _esc(canonical)
    compact_init = [_compact_initial_item(x) for x in (initial_items or []) if isinstance(x, dict)][:60]
    ssr_rows = "".join(_render_initial_row_html(it, i) for i, it in enumerate(compact_init))
    seed_json = (
        json.dumps(compact_init, ensure_ascii=False, separators=(",", ":"))
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    ld_json = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "WebApplication",
            "name": "Kino+",
            "url": canonical,
            "applicationCategory": "EntertainmentApplication",
            "operatingSystem": "Web",
        },
        ensure_ascii=False,
    ).replace("<", "\\u003c").replace(">", "\\u003e")

    return f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover" />
<meta name="theme-color" content="#fafafa" />
<link rel="icon" type="image/svg+xml" href="/icon.svg" />
<link rel="icon" type="image/png" sizes="32x32" href="/favicon-32x32.png" />
<link rel="shortcut icon" href="/favicon.ico" />
<link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png" />
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Manrope:wght@400;600;700&display=swap" rel="stylesheet" />
<title>Kino+ — Популярные фильмы и плеер</title>
<meta name="description" content="Минималистичный каталог фильмов, сериалов и аниме с быстрым плеером, историей просмотров и избранным." />
<link rel="canonical" href="{safe_canonical}" />
<meta property="og:type" content="website" />
<meta property="og:title" content="Kino+ — Популярные фильмы и плеер" />
<meta property="og:description" content="Минималистичный каталог фильмов, сериалов и аниме с быстрым плеером." />
<meta property="og:url" content="{safe_canonical}" />
<link rel="stylesheet" href="/assets/kino_player.css" />
<script src="/assets/kino_player.js"></script>
<script type="application/ld+json">{ld_json}</script>
<style>
:root {{
  --bg: #fafafa;
  --surface: #ffffff;
  --surface-soft: #efefef;
  --surface-active: #e6e1dc;
  --glass: rgba(244, 244, 242, 0.82);
  --glass-border: rgba(20, 20, 24, 0.08);
  --ink: #16161a;
  --ink-muted: #5f6069;
  --ink-soft: #858691;
  --line: #eaeae7;
  --brand: #2997ff;
  --accent: #1d2eb8;
  --danger: #c62828;
  --ok: #1b7f46;
  --radius-btn: 999px;
  --radius-thumb: 14px;
  --radius-card: 18px;
  --shadow-glass: 0 10px 30px rgba(0, 0, 0, 0.09), 0 1px 3px rgba(0, 0, 0, 0.05);
  --ease: cubic-bezier(0.16, 1, 0.3, 1);
  --spring: cubic-bezier(0.32, 1.38, 0.46, 1);
  --spring-soft: cubic-bezier(0.22, 1.08, 0.36, 1);
}}
* {{ box-sizing: border-box; -webkit-tap-highlight-color: transparent; }}
html, body {{
  margin: 0;
  padding: 0;
  background: var(--bg);
  color: var(--ink);
  font-family: "Manrope", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  font-size: 15px;
  line-height: 1.45;
  -webkit-font-smoothing: antialiased;
  color-scheme: light;
  overflow-x: clip;
}}
a {{ color: var(--accent); text-decoration: none; }}
a:hover {{ text-decoration: underline; }}
button, input, textarea {{ font: inherit; color: inherit; }}
button:focus-visible, a:focus-visible, input:focus-visible, textarea:focus-visible {{
  outline: 2px solid var(--brand);
  outline-offset: 2px;
}}

.app-shell {{
  min-height: 100vh;
  max-width: 960px;
  margin: 0 auto;
  padding: 0 18px calc(156px + env(safe-area-inset-bottom, 0px));
}}
.app-shell.in-player {{
  padding-bottom: calc(108px + env(safe-area-inset-bottom, 0px));
}}

/* Top bar with transparent Kino+ logo */
.topbar {{
  position: sticky;
  top: 0;
  z-index: 30;
  display: grid;
  grid-template-columns: 96px 1fr 96px;
  align-items: center;
  gap: 8px;
  min-height: 58px;
  padding: 8px 0;
  background: rgba(250, 250, 250, 0.88);
  backdrop-filter: blur(18px);
  -webkit-backdrop-filter: blur(18px);
}}
.brand-btn {{
  display: inline-flex;
  align-items: center;
  justify-content: flex-start;
  height: 44px;
  padding: 0 4px 0 0;
  border: 0;
  background: transparent;
  cursor: pointer;
  border-radius: 10px;
  transition: transform 0.22s var(--spring);
}}
.brand-btn:hover {{ transform: scale(1.04); }}
.brand-btn:active {{ transform: scale(0.95); }}
.brand-logo {{
  height: 30px;
  width: auto;
  max-width: 92px;
  object-fit: contain;
  display: block;
}}
.brand-fallback {{
  font-size: 19px;
  font-weight: 700;
  color: var(--ink);
  letter-spacing: -0.03em;
}}
.topbar-title {{
  margin: 0;
  text-align: center;
  font-size: 19px;
  font-weight: 600;
  letter-spacing: -0.02em;
  color: var(--ink);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}}
.topbar-right {{ display: flex; justify-content: flex-end; }}
.topbar-link {{
  font-size: 13px;
  font-weight: 600;
  color: var(--ink-muted);
  white-space: nowrap;
  padding: 8px 10px;
  border-radius: 10px;
  transition: color 0.15s var(--ease), background 0.15s var(--ease);
}}
.topbar-link:hover {{ color: var(--ink); background: var(--surface-soft); text-decoration: none; }}

/* New Year 2027 Greeting (plain text, no card) */
.ny27-greeting {{
  margin: 4px 0 10px;
  font-size: 13.5px;
  line-height: 1.45;
  color: var(--ink-muted);
}}
.ny27-greeting strong {{
  color: var(--ink);
  font-weight: 700;
}}

/* Smooth view transitions */
@keyframes viewEnter {{
  0% {{ opacity: 0; transform: translate3d(0, 18px, 0) scale(0.992); }}
  100% {{ opacity: 1; transform: translate3d(0, 0, 0) scale(1); }}
}}
.view {{ display: none; }}
.view.active {{
  display: block;
  animation: viewEnter 0.36s var(--spring-soft) both;
}}

/* Single centered column feed */
.section-head {{
  max-width: 720px;
  margin: 8px auto 4px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}}
.section-sub {{ font-size: 13px; color: var(--ink-soft); font-variant-numeric: tabular-nums; }}
.media-list {{
  max-width: 720px;
  margin: 4px auto 0;
  display: flex;
  flex-direction: column;
}}
.media-row {{
  display: flex;
  align-items: center;
  gap: 14px;
  width: 100%;
  padding: 12px 8px;
  border: 0;
  border-bottom: 1px solid var(--line);
  background: transparent;
  text-align: left;
  cursor: pointer;
  min-height: 86px;
  border-radius: 12px;
  transition: background 0.16s var(--ease), transform 0.2s var(--spring);
}}
.media-row:hover {{ background: rgba(0, 0, 0, 0.032); }}
.media-row:active {{ transform: scale(0.985); background: rgba(0, 0, 0, 0.055); }}
.thumb-wrap {{
  position: relative;
  flex: 0 0 64px;
  width: 64px;
  height: 64px;
  border-radius: var(--radius-thumb);
  overflow: hidden;
  background: #ecece9;
  display: flex;
  align-items: center;
  justify-content: center;
}}
.thumb-wrap img {{ width: 100%; height: 100%; object-fit: cover; display: block; }}
.thumb-fallback {{
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
  font-size: 20px;
  font-weight: 700;
  color: #6b6d76;
  background: linear-gradient(135deg, #f0f0ed 0%, #e4e4df 100%);
  user-select: none;
}}
.row-body {{ min-width: 0; flex: 1; display: flex; flex-direction: column; gap: 3px; }}
.row-title {{
  font-size: 16px;
  font-weight: 700;
  line-height: 1.28;
  color: var(--ink);
  display: -webkit-box;
  -webkit-line-clamp: 1;
  -webkit-box-orient: vertical;
  overflow: hidden;
}}
.row-meta {{
  font-size: 13.5px;
  line-height: 1.3;
  color: var(--ink-muted);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}}
.row-sub {{
  font-size: 13px;
  line-height: 1.3;
  color: var(--ink-soft);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}}
.list-hint {{
  max-width: 720px;
  margin: 0 auto;
  padding: 28px 16px;
  text-align: center;
  color: var(--ink-muted);
  font-size: 14.5px;
}}
.text-btn {{
  border: 0;
  background: transparent;
  color: var(--accent);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  padding: 8px 10px;
  border-radius: 10px;
  min-height: 40px;
  transition: background 0.15s var(--ease);
}}
.text-btn:hover {{ background: rgba(29, 46, 184, 0.06); }}

/* Player view */
.player-layout {{
  max-width: 780px;
  margin: 6px auto 0;
}}
.player-heading {{
  margin: 6px 0 12px;
  font-size: 18px;
  line-height: 1.35;
  color: var(--ink);
  text-wrap: balance;
}}
.player-heading strong {{ font-weight: 700; }}
.player-heading span {{ font-weight: 400; color: var(--ink-muted); margin-left: 4px; font-variant-numeric: tabular-nums; }}
.player-stage {{
  position: relative;
  width: 100%;
  aspect-ratio: 16 / 9;
  background: #000;
  border-radius: 8px;
  overflow: hidden;
}}
.player-stage video,
.player-stage iframe,
.player-stage ins {{
  width: 100%;
  height: 100%;
  border: 0;
  display: block;
}}
.player-empty {{
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  color: #fff;
  background: #000;
  padding: 16px;
  text-align: center;
}}
.player-empty-msg {{ font-size: 13.5px; color: #b8b8c0; }}
.player-retry {{
  border: 1px solid rgba(255,255,255,0.28);
  background: rgba(255,255,255,0.1);
  color: #fff;
  font-size: 13px;
  font-weight: 600;
  padding: 9px 18px;
  border-radius: var(--radius-btn);
  cursor: pointer;
  min-height: 40px;
}}

/* Tactile control strip */
.ctrl-grid-3 {{
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin-top: 14px;
}}
.ctrl-grid-2 {{
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin-top: 10px;
}}
.ctrl-row-full {{
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-top: 10px;
}}
@media (max-width: 560px) {{
  .ctrl-row-full {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
}}
.ctrl-btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 46px;
  padding: 10px 14px;
  border: 0;
  border-radius: var(--radius-btn);
  background: var(--surface-soft);
  color: var(--ink);
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  transition: background 0.16s var(--ease), transform 0.22s var(--spring), color 0.16s var(--ease);
}}
.ctrl-btn:hover {{ background: #e6e6e3; }}
.ctrl-btn:active {{ transform: scale(0.95); }}
.ctrl-btn:disabled {{ opacity: 0.42; cursor: not-allowed; transform: none; }}
.ctrl-btn.active {{ background: var(--surface-active); color: var(--accent); }}
.ctrl-btn svg {{ width: 19px; height: 19px; flex: none; }}
.ctrl-btn span {{ overflow: hidden; text-overflow: ellipsis; font-variant-numeric: tabular-nums; }}

/* Description & comments */
.block-sec {{
  margin-top: 24px;
  padding-top: 16px;
  border-top: 1px solid var(--line);
}}
.block-sec h2 {{
  margin: 0 0 10px;
  font-size: 17px;
  font-weight: 700;
  letter-spacing: -0.015em;
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}}
.block-sec h2 small {{ font-size: 13px; font-weight: 600; color: var(--ink-soft); font-variant-numeric: tabular-nums; }}
.desc-text {{ margin: 0; font-size: 15px; line-height: 1.62; color: #2b2c33; max-width: 72ch; }}
.meta-line {{ margin-top: 10px; font-size: 13.5px; color: var(--ink-muted); font-variant-numeric: tabular-nums; }}

.cmt-auth {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 12px 14px;
  background: var(--surface-soft);
  border-radius: 16px;
  font-size: 13.5px;
  color: var(--ink-muted);
  margin-bottom: 14px;
}}
.cmt-login {{
  display: inline-flex;
  align-items: center;
  min-height: 40px;
  padding: 8px 16px;
  border-radius: var(--radius-btn);
  background: var(--ink);
  color: #fff;
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
}}
.cmt-login:hover {{ background: #2c2c34; text-decoration: none; }}
.cmt-form {{
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 14px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-card);
  margin-bottom: 14px;
}}
.cmt-as {{ font-size: 13px; color: var(--ink-muted); }}
.cmt-as b {{ color: var(--ink); }}
.cmt-input {{
  width: 100%;
  min-height: 82px;
  max-height: 220px;
  resize: vertical;
  padding: 10px 12px;
  border: 1px solid #deded9;
  border-radius: 12px;
  background: var(--bg);
  font-size: 14.5px;
  line-height: 1.5;
}}
.cmt-input:focus {{ outline: none; border-color: var(--brand); background: #fff; }}
.cmt-foot {{ display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }}
.cmt-msg {{ font-size: 13px; color: var(--ink-muted); }}
.cmt-msg.err {{ color: var(--danger); }}
.cmt-msg.ok {{ color: var(--ok); }}
.cmt-submit {{
  min-height: 42px;
  padding: 8px 20px;
  border: 0;
  border-radius: var(--radius-btn);
  background: var(--accent);
  color: #fff;
  font-size: 13.5px;
  font-weight: 600;
  cursor: pointer;
}}
.cmt-submit:disabled {{ opacity: 0.55; cursor: wait; }}
.cmt-list {{ display: flex; flex-direction: column; }}
.cmt-thread {{ border-bottom: 1px solid var(--line); padding: 12px 2px; }}
.cmt-item {{ display: flex; gap: 11px; align-items: flex-start; }}
.cmt-item.is-reply {{ padding-top: 10px; }}
.cmt-avatar {{
  width: 34px;
  height: 34px;
  border-radius: 50%;
  flex: none;
  background: var(--surface-soft);
  color: var(--accent);
  font-size: 13.5px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  text-transform: uppercase;
  user-select: none;
}}
.cmt-avatar img {{ width: 100%; height: 100%; object-fit: cover; display: block; }}
.cmt-main {{ min-width: 0; flex: 1; }}
.cmt-top {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 3px; }}
.cmt-author {{ font-size: 14px; font-weight: 700; color: var(--ink); }}
.cmt-date {{ font-size: 12.5px; color: var(--ink-soft); font-variant-numeric: tabular-nums; }}
.cmt-del {{
  margin-left: auto;
  border: 0;
  background: transparent;
  color: var(--ink-soft);
  font-size: 12.5px;
  cursor: pointer;
  padding: 4px 8px;
  min-height: 30px;
}}
.cmt-del:hover {{ color: var(--danger); }}
.cmt-body {{ margin: 0; font-size: 14.5px; line-height: 1.52; color: #26272e; white-space: pre-wrap; overflow-wrap: anywhere; }}
.cmt-actions {{ display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin-top: 8px; }}
.cmt-act-btn {{
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-height: 32px;
  padding: 4px 11px;
  border: 0;
  border-radius: 999px;
  background: var(--surface-soft);
  color: var(--ink-muted);
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
  font-variant-numeric: tabular-nums;
  transition: background 0.15s var(--ease), color 0.15s var(--ease), transform 0.18s var(--spring);
}}
.cmt-act-btn:hover {{ background: #e6e6e3; color: var(--ink); }}
.cmt-act-btn:active {{ transform: scale(0.94); }}
.cmt-act-btn.active {{ background: var(--surface-active); color: var(--accent); }}
.cmt-act-btn:disabled {{ opacity: 0.55; cursor: wait; transform: none; }}
.cmt-replies {{
  margin: 8px 0 0 20px;
  padding-left: 12px;
  border-left: 2px solid var(--line);
  display: flex;
  flex-direction: column;
  gap: 4px;
}}
.cmt-reply-form {{
  margin: 10px 0 0 20px;
  padding: 12px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}}
.cmt-reply-form .cmt-input {{ min-height: 60px; }}
.cmt-reply-btns {{ display: flex; align-items: center; gap: 8px; }}
.cmt-cancel {{
  min-height: 40px;
  padding: 8px 14px;
  border: 0;
  border-radius: var(--radius-btn);
  background: var(--surface-soft);
  color: var(--ink-muted);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}}
.cmt-cancel:hover {{ background: #e5e5e1; color: var(--ink); }}

/* Profile view */
.profile-card {{
  max-width: 560px;
  margin: 14px auto 0;
  padding: 20px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-card);
  display: flex;
  flex-direction: column;
  gap: 14px;
}}
.profile-head {{ display: flex; align-items: center; gap: 14px; }}
.avatar-circle {{
  width: 52px;
  height: 52px;
  border-radius: 50%;
  background: var(--surface-soft);
  color: var(--accent);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 20px;
  font-weight: 700;
  flex: none;
  overflow: hidden;
}}
.avatar-circle img {{ width: 100%; height: 100%; object-fit: cover; }}
.profile-name {{ font-size: 18px; font-weight: 700; margin: 0; }}
.profile-sub {{ font-size: 13.5px; color: var(--ink-muted); margin: 2px 0 0; }}
.profile-actions {{ display: flex; gap: 10px; flex-wrap: wrap; }}
.btn-primary {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  padding: 10px 20px;
  border: 0;
  border-radius: var(--radius-btn);
  background: var(--accent);
  color: #fff;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  text-decoration: none;
}}
.btn-primary:hover {{ opacity: 0.92; text-decoration: none; }}
.btn-soft {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  padding: 10px 20px;
  border: 0;
  border-radius: var(--radius-btn);
  background: var(--surface-soft);
  color: var(--ink);
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  text-decoration: none;
}}
.btn-soft:hover {{ background: #e5e5e1; text-decoration: none; }}

/* Floating glass navigation with SPRING sliding pill */
.float-stack {{
  position: fixed;
  left: 50%;
  bottom: max(12px, env(safe-area-inset-bottom, 0px));
  transform: translate3d(-50%, 0, 0);
  z-index: 40;
  width: min(560px, calc(100% - 24px));
  display: flex;
  flex-direction: column;
  gap: 8px;
  align-items: center;
  pointer-events: none;
  transition: transform 0.36s var(--spring-soft), opacity 0.24s ease;
}}
.float-stack.is-away {{
  opacity: 0;
  transform: translate3d(-50%, 34px, 0);
  pointer-events: none;
}}
.float-stack > * {{ pointer-events: auto; }}
.seg-glass {{
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 4px;
  border-radius: 999px;
  background: var(--glass);
  border: 1px solid var(--glass-border);
  backdrop-filter: blur(22px);
  -webkit-backdrop-filter: blur(22px);
  box-shadow: var(--shadow-glass);
  max-width: 100%;
  overflow-x: auto;
  scrollbar-width: none;
}}
.seg-glass::-webkit-scrollbar {{ display: none; }}
.seg-thumb {{
  position: absolute;
  top: 4px;
  left: 0;
  height: calc(100% - 8px);
  border-radius: 999px;
  background: var(--surface-active);
  z-index: 0;
  pointer-events: none;
  will-change: transform, width;
  transition: transform 0.44s var(--spring), width 0.36s var(--spring-soft), opacity 0.18s ease;
  opacity: 0;
}}
.seg-tab {{
  position: relative;
  z-index: 1;
  border: 0;
  background: transparent;
  color: var(--ink-muted);
  font-size: 13.5px;
  font-weight: 600;
  padding: 8px 14px;
  min-height: 36px;
  border-radius: 999px;
  cursor: pointer;
  white-space: nowrap;
  flex: none;
  transition: color 0.2s var(--ease), transform 0.2s var(--spring);
}}
.seg-tab:active {{ transform: scale(0.94); }}
.seg-tab.active {{ color: var(--ink); }}

.search-bar-row {{
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
}}
.search-glass {{
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  height: 46px;
  padding: 0 16px;
  border-radius: 999px;
  background: var(--glass);
  border: 1px solid var(--glass-border);
  backdrop-filter: blur(22px);
  -webkit-backdrop-filter: blur(22px);
  box-shadow: var(--shadow-glass);
}}
.search-glass svg {{ width: 18px; height: 18px; color: var(--ink); flex: none; }}
.search-glass input {{
  flex: 1;
  min-width: 0;
  border: 0;
  background: transparent;
  font-size: 15px;
  color: var(--ink);
  outline: none;
}}
.search-glass input::placeholder {{ color: #676873; }}
.circle-glass {{
  flex: 0 0 46px;
  width: 46px;
  height: 46px;
  border-radius: 50%;
  border: 1px solid var(--glass-border);
  background: var(--glass);
  backdrop-filter: blur(22px);
  -webkit-backdrop-filter: blur(22px);
  box-shadow: var(--shadow-glass);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--accent);
  cursor: pointer;
  transition: transform 0.22s var(--spring);
}}
.circle-glass:hover {{ transform: scale(1.06); }}
.circle-glass:active {{ transform: scale(0.92); }}
.circle-glass svg {{ width: 20px; height: 20px; }}

/* Floating dock (Player / Profile) with SPRING sliding pill */
.player-dock {{
  position: fixed;
  left: 50%;
  bottom: max(14px, env(safe-area-inset-bottom, 0px));
  transform: translate3d(-50%, 0, 0);
  z-index: 40;
  display: flex;
  align-items: center;
  gap: 10px;
  pointer-events: none;
  transition: transform 0.36s var(--spring-soft), opacity 0.24s ease;
}}
.player-dock.is-away {{
  opacity: 0;
  transform: translate3d(-50%, 34px, 0);
  pointer-events: none;
}}
.player-dock > * {{ pointer-events: auto; }}
.dock-pill {{
  position: relative;
  display: flex;
  align-items: center;
  gap: 2px;
  padding: 5px;
  border-radius: 999px;
  background: var(--glass);
  border: 1px solid var(--glass-border);
  backdrop-filter: blur(22px);
  -webkit-backdrop-filter: blur(22px);
  box-shadow: var(--shadow-glass);
}}
.dock-thumb {{
  position: absolute;
  top: 5px;
  left: 0;
  height: calc(100% - 10px);
  border-radius: 999px;
  background: var(--surface-active);
  z-index: 0;
  pointer-events: none;
  will-change: transform, width;
  transition: transform 0.44s var(--spring), width 0.36s var(--spring-soft), opacity 0.18s ease;
  opacity: 0;
}}
.dock-tab {{
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  min-width: 78px;
  height: 50px;
  padding: 4px 12px;
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: var(--accent);
  font-size: 11px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  transition: transform 0.22s var(--spring);
}}
.dock-tab:active {{ transform: scale(0.93); }}
.dock-tab svg {{ width: 20px; height: 20px; }}

.is-hidden {{ display: none !important; }}

/* Smooth off-screen slide-up bottom sheet */
.sheet-backdrop {{
  position: fixed;
  inset: 0;
  z-index: 60;
  background: rgba(0, 0, 0, 0);
  backdrop-filter: blur(0px);
  -webkit-backdrop-filter: blur(0px);
  display: flex;
  align-items: flex-end;
  justify-content: center;
  transition: background 0.28s ease, backdrop-filter 0.28s ease;
  pointer-events: none;
}}
.sheet-backdrop.open {{
  background: rgba(0, 0, 0, 0.36);
  backdrop-filter: blur(5px);
  -webkit-backdrop-filter: blur(5px);
  pointer-events: auto;
}}
.sheet {{
  width: min(640px, 100%);
  max-height: 76vh;
  background: #fff;
  border-radius: 26px 26px 0 0;
  padding: 10px 18px calc(24px + env(safe-area-inset-bottom, 0px));
  display: flex;
  flex-direction: column;
  box-shadow: 0 -10px 40px rgba(0, 0, 0, 0.16);
  transform: translate3d(0, 105%, 0);
  will-change: transform;
  transition: transform 0.42s var(--spring-soft);
}}
.sheet-backdrop.open .sheet {{
  transform: translate3d(0, 0, 0);
}}
.sheet-backdrop.closing .sheet {{
  transform: translate3d(0, 105%, 0);
  transition: transform 0.26s cubic-bezier(0.4, 0, 1, 1);
}}
.sheet-handle {{
  width: 40px;
  height: 5px;
  border-radius: 999px;
  background: #d5d5d0;
  margin: 0 auto 12px;
  flex: none;
}}
.sheet-head {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}}
.sheet-title {{ margin: 0; font-size: 17px; font-weight: 700; }}
.sheet-body {{ overflow-y: auto; display: flex; flex-direction: column; gap: 6px; padding-right: 4px; }}
.sheet-seasons {{ display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 10px; }}
.ep-chip {{
  border: 0;
  background: var(--surface-soft);
  color: var(--ink);
  font-size: 13.5px;
  font-weight: 600;
  min-height: 40px;
  padding: 8px 14px;
  border-radius: 999px;
  cursor: pointer;
  font-variant-numeric: tabular-nums;
  transition: transform 0.18s var(--spring), background 0.15s ease;
}}
.ep-chip:active {{ transform: scale(0.95); }}
.ep-chip.active {{ background: var(--accent); color: #fff; }}
.ep-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(76px, 1fr));
  gap: 8px;
}}
.sheet-item {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  min-height: 46px;
  padding: 10px 14px;
  border: 0;
  border-radius: 14px;
  background: var(--bg);
  color: var(--ink);
  font-size: 14.5px;
  font-weight: 600;
  cursor: pointer;
  text-align: left;
  transition: background 0.15s ease, transform 0.18s var(--spring);
}}
.sheet-item:hover {{ background: var(--surface-soft); }}
.sheet-item:active {{ transform: scale(0.985); }}
.sheet-item.active {{ background: var(--surface-active); color: var(--accent); }}

/* Toast */
.toast {{
  position: fixed;
  left: 50%;
  top: 66px;
  transform: translateX(-50%);
  z-index: 70;
  padding: 9px 16px;
  border-radius: 999px;
  background: rgba(22, 22, 26, 0.9);
  color: #fff;
  font-size: 13px;
  font-weight: 600;
  pointer-events: none;
}}

@media (max-width: 480px) {{
  .app-shell {{ padding: 0 12px calc(148px + env(safe-area-inset-bottom, 0px)); }}
  .topbar {{ grid-template-columns: 76px 1fr 76px; }}
  .brand-logo {{ height: 26px; max-width: 74px; }}
  .topbar-title {{ font-size: 17px; }}
  .seg-tab {{ padding: 7px 11px; font-size: 13px; }}
  .dock-tab {{ min-width: 68px; padding: 4px 10px; }}
  .thumb-wrap {{ flex: 0 0 58px; width: 58px; height: 58px; }}
}}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{ transition: none !important; animation: none !important; }}
}}
</style>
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
<div class="app-shell" id="appShell">
  <header class="topbar">
    <button type="button" class="brand-btn" id="brandBtn" aria-label="На главную Kino+">
      <img class="brand-logo" src="/assets/kino_logo_light.png" alt="Kino+" onerror="this.style.display='none';this.nextElementSibling.style.display='inline'" /><span class="brand-fallback" style="display:none">Kino+</span>
    </button>
    <h1 class="topbar-title" id="topTitle">Популярные кино</h1>
    <div class="topbar-right">
      <a class="topbar-link" href="/">К сайту</a>
    </div>
  </header>

  <p class="ny27-greeting"><strong>С Новым 2027 годом!</strong> Пусть новый год принесёт яркие премьеры и уютные вечера.</p>

  <main>
    <section class="view active" id="viewList" aria-label="Каталог">
      <div class="section-head is-hidden" id="listHead">
        <span class="section-sub" id="listCount"></span>
        <button type="button" class="text-btn is-hidden" id="clearHistoryBtn">Очистить историю</button>
      </div>
      <div class="media-list" id="mediaList">{ssr_rows}</div>
      <div class="list-hint is-hidden" id="listHint"></div>
    </section>

    <section class="view" id="viewPlayer" aria-label="Плеер">
      <div class="player-layout">
        <div class="player-heading" id="playerHeading"></div>
        <div class="player-stage" id="playerStage">
          <div class="player-empty">
            <div class="player-empty-msg">Выберите фильм из каталога</div>
          </div>
        </div>

        <div class="ctrl-grid-3">
          <button type="button" class="ctrl-btn" id="btnPrevEp" aria-label="Предыдущая серия">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 6v12"/><path d="M18 6l-8 6 8 6V6z"/></svg>
          </button>
          <button type="button" class="ctrl-btn" id="btnEpisodes" aria-label="Сезоны и серии">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M10 6h10M10 12h10M10 18h10"/><path d="M4 6h1v2M4 12h2l-2 2h2M4 18h2"/></svg>
          </button>
          <button type="button" class="ctrl-btn" id="btnNextEp" aria-label="Следующая серия">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6v12"/><path d="M6 6l8 6-8 6V6z"/></svg>
          </button>
        </div>

        <div class="ctrl-grid-2">
          <button type="button" class="ctrl-btn" id="btnVo">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 14a3 3 0 0 0 3-3V6a3 3 0 0 0-6 0v5a3 3 0 0 0 3 3z"/><path d="M19 11a7 7 0 0 1-14 0"/><path d="M12 18v3"/></svg>
            <span id="voLabel">Озвучка: авто</span>
          </button>
          <button type="button" class="ctrl-btn" id="btnSource">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M8 10h2v4H8zM14 10h2v4h-2z"/></svg>
            <span id="sourceLabel">Плеер 2</span>
          </button>
        </div>

        <div class="ctrl-row-full">
          <button type="button" class="ctrl-btn" id="btnLike" aria-pressed="false">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M7 11v9H4v-9h3zM7 11l4-7a2 2 0 0 1 3 1.8V10h5a2 2 0 0 1 2 2.3l-1 6A2 2 0 0 1 18 20H7"/></svg>
            <span id="likeCount">0</span>
          </button>
          <button type="button" class="ctrl-btn" id="btnDislike" aria-pressed="false">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17 13V4h3v9h-3zM17 13l-4 7a2 2 0 0 1-3-1.8V14H5a2 2 0 0 1-2-2.3l1-6A2 2 0 0 1 6 4h11"/></svg>
            <span id="dislikeCount">0</span>
          </button>
          <button type="button" class="ctrl-btn" id="btnFav" aria-pressed="false">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 4h12v16l-6-4-6 4V4z"/></svg>
            <span id="favLabel">Сохранить</span>
          </button>
          <button type="button" class="ctrl-btn" id="btnJumpComments">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H8l-5 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>
            <span id="cmtBtnCount">0</span>
          </button>
        </div>

        <section class="block-sec">
          <h2>Описание</h2>
          <p class="desc-text" id="playerDesc"></p>
          <div class="meta-line" id="playerMeta"></div>
        </section>

        <section class="block-sec" id="commentsSection">
          <h2>Комментарии <small id="cmtTotal">0</small></h2>
          <div class="cmt-auth" id="cmtAuthBox">
            <span>Чтобы опубликовать комментарий, войдите в аккаунт.</span>
            <a class="cmt-login" href="/old">Войти / Регистрация</a>
          </div>
          <form class="cmt-form is-hidden" id="cmtForm" autocomplete="off">
            <div class="cmt-as">Вы пишете как <b id="cmtAsName"></b></div>
            <textarea class="cmt-input" id="cmtInput" maxlength="1000" placeholder="Поделитесь впечатлением о фильме..." aria-label="Комментарий"></textarea>
            <div class="cmt-foot">
              <span class="cmt-msg" id="cmtMsg"></span>
              <button type="submit" class="cmt-submit" id="cmtSubmit">Отправить</button>
            </div>
          </form>
          <div class="cmt-list" id="cmtList"></div>
        </section>
      </div>
    </section>

    <section class="view" id="viewProfile" aria-label="Профиль">
      <div class="profile-card" id="profileCard"></div>
    </section>
  </main>
</div>

<!-- Floating navigation for list tabs with spring sliding indicator -->
<nav class="float-stack" id="listFloat" aria-label="Навигация каталога">
  <div class="seg-glass" id="segGlass" role="tablist">
    <span class="seg-thumb" id="segThumb" aria-hidden="true"></span>
    <button type="button" class="seg-tab" data-tab="search" role="tab">Поиск</button>
    <button type="button" class="seg-tab" data-tab="history" role="tab">История</button>
    <button type="button" class="seg-tab active" data-tab="popular" role="tab">Популярные</button>
    <button type="button" class="seg-tab" data-tab="saved" role="tab">Избранное</button>
  </div>
  <div class="search-bar-row">
    <form class="search-glass" id="searchForm" role="search">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>
      <input type="search" id="searchInput" placeholder="Введите название кино" aria-label="Введите название кино" autocomplete="off" />
    </form>
    <button type="button" class="circle-glass" id="searchClearBtn" aria-label="Очистить поиск">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>
    </button>
  </div>
</nav>

<!-- Floating dock for Player / Profile with spring sliding indicator -->
<nav class="player-dock is-hidden is-away" id="playerDock" aria-label="Навигация плеера">
  <div class="dock-pill" id="dockPill">
    <span class="dock-thumb" id="dockThumb" aria-hidden="true"></span>
    <button type="button" class="dock-tab active" id="dockPlayerBtn">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linejoin="round"><path d="M6 4.8L19.5 12L6 19.2V4.8Z"/><path d="M6 12H14" stroke-linecap="round"/></svg>
      <span>Плеер</span>
    </button>
    <button type="button" class="dock-tab" id="dockCatalogBtn">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M4 12h16M4 17h10"/></svg>
      <span>Каталог</span>
    </button>
    <button type="button" class="dock-tab" id="dockProfileBtn">
      <svg viewBox="0 0 24 24" fill="currentColor"><circle cx="12" cy="8" r="3.8"/><path d="M4.5 19.5c0-3.4 3.4-5.5 7.5-5.5s7.5 2.1 7.5 5.5v.5h-15v-.5z"/></svg>
      <span>Профиль</span>
    </button>
  </div>
  <button type="button" class="circle-glass" id="dockSearchBtn" aria-label="Поиск">
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>
  </button>
</nav>

<div class="sheet-backdrop is-hidden" id="sheetBackdrop" role="dialog" aria-modal="true">
  <div class="sheet" id="sheetPanel">
    <div class="sheet-handle"></div>
    <div class="sheet-head">
      <h3 class="sheet-title" id="sheetTitle"></h3>
      <button type="button" class="text-btn" id="sheetCloseBtn">Закрыть</button>
    </div>
    <div class="sheet-body" id="sheetBody"></div>
  </div>
</div>

<div class="toast is-hidden" id="toast" role="status" aria-live="polite"></div>

<script>
window.__KINO_NEW_INIT__ = {seed_json};
(function(){{
  var LS_HIST = "kino_new_history_v1";
  var LS_FAVS = "kino_new_favs_v1";
  var LS_VO_PFX = "kino_ext_vo_";
  var initSeed = Array.isArray(window.__KINO_NEW_INIT__) ? window.__KINO_NEW_INIT__ : [];

  var state = {{
    view: "list",
    tab: "popular",
    query: "",
    catalog: initSeed,
    catalogLoaded: initSeed.length > 0,
    catalogRequiresAuth: false,
    searchResults: [],
    searchLoading: false,
    searchTimer: null,
    viewer: null,
    item: null,
    mode: "p2",
    season: 1,
    episode: 1,
    vo: "",
    extSeasons: [],
    extVoiceovers: [],
    userPickedEp: false,
    userVote: 0,
    comments: [],
    replyRootId: null,
    replyMention: "",
    cmtVoteBusy: {{}},
    hlsInst: null,
    kpInst: null,
    sdkState: "idle",
    sdkCbs: [],
    p2MountedKey: "",
    p2Watchdog: null,
    sheetCloseTimer: null
  }};

  function $(id){{ return document.getElementById(id); }}
  function el(tag, cls, text){{
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }}
  function safeUrl(raw, allowRel){{
    var s = String(raw || "").trim();
    if (!s) return "";
    if (/^https?:\\/\\//i.test(s)) return s;
    if (allowRel && s.charAt(0) === "/" && s.charAt(1) !== "/") return s;
    return "";
  }}
  function norm(s){{
    return String(s || "").toLowerCase().replace(/ё/g, "е").replace(/[^a-zа-я0-9]+/gi, " ").trim();
  }}
  function itemKey(it){{
    if (!it) return "";
    var bid = String(it.bot_id || it.id || "").trim();
    if (bid) return bid.replace(/[^A-Za-z0-9_:\\-]/g, "").slice(0, 64);
    if (it.kp_id) return "kp:" + String(it.kp_id).replace(/\\D/g, "");
    if (it.imdb_id) return "imdb:" + String(it.imdb_id).replace(/[^A-Za-z0-9]/g, "");
    return "";
  }}
  function typeLabel(it){{
    var t = String((it && it.type) || "").toLowerCase();
    if (t === "serial" || t === "series" || t === "tv") return "Сериал";
    if (t === "anime") return "Аниме";
    if (t === "movie" || t === "film") return "Фильм";
    var seasons = (it && Array.isArray(it.seasons)) ? it.seasons : [];
    if (seasons.length > 1) return "Сериал";
    return "Фильм";
  }}
  function isSerialItem(it){{
    if (!it) return false;
    var t = typeLabel(it);
    if (t === "Сериал" || t === "Аниме") return true;
    var seasons = Array.isArray(it.seasons) ? it.seasons : [];
    if (seasons.length > 1) return true;
    if (seasons.length === 1 && Array.isArray(seasons[0].episodes) && seasons[0].episodes.length > 1) return true;
    return false;
  }}

  /* ---- Spring sliding pill indicators ---- */
  function moveThumb(container, thumb, activeBtn, instant){{
    if (!container || !thumb || !activeBtn) return;
    var w = activeBtn.offsetWidth;
    var x = activeBtn.offsetLeft;
    if (!w) return;
    if (instant) {{
      var prev = thumb.style.transition;
      thumb.style.transition = "none";
      thumb.style.width = w + "px";
      thumb.style.transform = "translate3d(" + x + "px,0,0)";
      thumb.style.opacity = "1";
      void thumb.offsetWidth;
      thumb.style.transition = prev || "";
    }} else {{
      thumb.style.width = w + "px";
      thumb.style.transform = "translate3d(" + x + "px,0,0)";
      thumb.style.opacity = "1";
    }}
  }}
  function syncSegThumb(instant){{
    var active = document.querySelector(".seg-tab.active");
    moveThumb($("segGlass"), $("segThumb"), active, instant);
  }}
  function syncDockThumb(instant){{
    var active = document.querySelector(".dock-tab.active");
    moveThumb($("dockPill"), $("dockThumb"), active, instant);
  }}

  function loadLsArr(key){{
    try {{
      var raw = localStorage.getItem(key);
      var parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    }} catch(e){{ return []; }}
  }}
  function saveLsArr(key, arr){{
    try {{ localStorage.setItem(key, JSON.stringify(arr.slice(0, 80))); }} catch(e){{}}
  }}
  function compactItem(it){{
    return {{
      bot_id: String(it.bot_id || ""),
      kp_id: it.kp_id || null,
      imdb_id: it.imdb_id || "",
      title: String(it.title || "Без названия"),
      original_title: String(it.original_title || ""),
      type: String(it.type || ""),
      year: it.year || null,
      rating_kp: it.rating_kp || null,
      rating_imdb: it.rating_imdb || null,
      countries: Array.isArray(it.countries) ? it.countries.slice(0, 4) : [],
      genres: Array.isArray(it.genres) ? it.genres.slice(0, 5) : [],
      poster: safeUrl(it.poster),
      backdrop: safeUrl(it.backdrop),
      description: String(it.description || "").slice(0, 1200),
      source_only: Boolean(it.source_only),
      alt_player: it.alt_player || null,
      seasons: Array.isArray(it.seasons) ? it.seasons.slice(0, 30) : []
    }};
  }}
  function pushHistory(it, s, e){{
    var k = itemKey(it);
    if (!k) return;
    var list = loadLsArr(LS_HIST).filter(function(x){{ return itemKey(x) !== k; }});
    var entry = compactItem(it);
    entry._s = s || 1;
    entry._e = e || 1;
    entry._ts = Date.now();
    list.unshift(entry);
    saveLsArr(LS_HIST, list);
  }}
  function isFav(it){{
    var k = itemKey(it);
    return Boolean(k && loadLsArr(LS_FAVS).some(function(x){{ return itemKey(x) === k; }}));
  }}
  function toggleFav(it){{
    var k = itemKey(it);
    if (!k) return false;
    var list = loadLsArr(LS_FAVS);
    var idx = list.findIndex(function(x){{ return itemKey(x) === k; }});
    if (idx >= 0) {{ list.splice(idx, 1); saveLsArr(LS_FAVS, list); return false; }}
    list.unshift(compactItem(it));
    saveLsArr(LS_FAVS, list);
    return true;
  }}

  var toastTimer = null;
  function showToast(msg){{
    var t = $("toast");
    if (!t) return;
    t.textContent = msg;
    t.classList.remove("is-hidden");
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function(){{ t.classList.add("is-hidden"); }}, 2200);
  }}

  function fmtDate(raw){{
    if (!raw) return "";
    try {{
      var d = new Date(raw);
      if (isNaN(d.getTime())) return "";
      return d.toLocaleString("ru-RU", {{day:"2-digit", month:"2-digit", year:"numeric", hour:"2-digit", minute:"2-digit"}});
    }} catch(e){{ return ""; }}
  }}

  function makeThumb(it){{
    var wrap = el("div", "thumb-wrap");
    var pUrl = safeUrl(it.poster);
    var fallback = el("span", "thumb-fallback", (String(it.title || "К").trim().charAt(0) || "К").toUpperCase());
    if (pUrl) {{
      var img = document.createElement("img");
      img.src = pUrl;
      img.alt = String(it.title || "");
      img.loading = "lazy";
      img.setAttribute("referrerpolicy", "no-referrer");
      img.onerror = function(){{
        if (img.parentNode) img.parentNode.replaceChild(fallback, img);
      }};
      wrap.appendChild(img);
    }} else {{
      wrap.appendChild(fallback);
    }}
    return wrap;
  }}

  function renderMediaRow(it){{
    var btn = el("button", "media-row");
    btn.type = "button";
    btn.appendChild(makeThumb(it));
    var body = el("div", "row-body");
    var titleText = String(it.title || "Без названия");
    if (it.original_title && norm(it.original_title) !== norm(it.title)) {{
      titleText += " (" + String(it.original_title) + ")";
    }}
    body.appendChild(el("div", "row-title", titleText));

    var metaParts = [typeLabel(it)];
    if (it.year) metaParts.push(String(it.year));
    if (it.rating_kp) metaParts.push("kp: " + String(it.rating_kp));
    if (it.rating_imdb) metaParts.push("imdb: " + String(it.rating_imdb));
    body.appendChild(el("div", "row-meta", metaParts.join(" | ")));

    var cStr = Array.isArray(it.countries) ? it.countries.filter(Boolean).slice(0, 2).join(", ") : "";
    var gStr = Array.isArray(it.genres) ? it.genres.filter(Boolean).slice(0, 4).join(", ") : "";
    var subParts = [];
    if (cStr) subParts.push(cStr);
    if (gStr) subParts.push(gStr);
    if (it._s && isSerialItem(it) && state.tab === "history") {{
      subParts.unshift(String(it._s) + " сезон, " + String(it._e || 1) + " серия");
    }}
    if (subParts.length) body.appendChild(el("div", "row-sub", subParts.join(" | ")));
    btn.appendChild(body);
    btn.onclick = function(){{ openPlayer(it, it._s || 1, it._e || 1); }};
    return btn;
  }}

  function sortedPopular(){{
    return state.catalog.slice().sort(function(a, b){{
      var rA = Number(a.rating_kp || a.rating_imdb || 0);
      var rB = Number(b.rating_kp || b.rating_imdb || 0);
      var yA = Number(a.year || 0);
      var yB = Number(b.year || 0);
      if (Boolean(a.poster) !== Boolean(b.poster)) return a.poster ? -1 : 1;
      if (yB !== yA) return yB - yA;
      return rB - rA;
    }});
  }}

  function renderList(){{
    var listEl = $("mediaList");
    var hintEl = $("listHint");
    var headEl = $("listHead");
    var cntEl = $("listCount");
    var clrHist = $("clearHistoryBtn");
    listEl.innerHTML = "";
    hintEl.classList.add("is-hidden");
    headEl.classList.add("is-hidden");
    clrHist.classList.add("is-hidden");

    document.querySelectorAll(".seg-tab").forEach(function(b){{
      b.classList.toggle("active", b.getAttribute("data-tab") === state.tab);
    }});
    syncSegThumb(false);

    var titleMap = {{
      search: "Поиск",
      history: "История",
      popular: "Популярные кино",
      saved: "Избранное"
    }};
    if (state.view === "list") $("topTitle").textContent = titleMap[state.tab] || "Популярные кино";

    if (state.catalogRequiresAuth && state.tab === "popular") {{
      var box = el("div", "list-hint");
      box.appendChild(el("div", "", "Чтобы смотреть каталог, войдите в аккаунт."));
      var a = el("a", "btn-primary", "Войти / Регистрация");
      a.href = "/old";
      a.style.marginTop = "12px";
      box.appendChild(a);
      listEl.appendChild(box);
      return;
    }}

    var items = [];
    if (state.tab === "popular") {{
      if (!state.catalogLoaded) {{
        hintEl.textContent = "Загрузка каталога...";
        hintEl.classList.remove("is-hidden");
        return;
      }}
      items = sortedPopular().slice(0, 60);
    }} else if (state.tab === "history") {{
      items = loadLsArr(LS_HIST);
      if (items.length) {{
        headEl.classList.remove("is-hidden");
        cntEl.textContent = "Просмотрено: " + items.length;
        clrHist.classList.remove("is-hidden");
      }} else {{
        hintEl.textContent = "История просмотров пока пуста.";
        hintEl.classList.remove("is-hidden");
      }}
    }} else if (state.tab === "saved") {{
      items = loadLsArr(LS_FAVS);
      if (items.length) {{
        headEl.classList.remove("is-hidden");
        cntEl.textContent = "Сохранено: " + items.length;
      }} else {{
        hintEl.textContent = "Сохраняйте фильмы кнопкой «Сохранить» в плеере.";
        hintEl.classList.remove("is-hidden");
      }}
    }} else if (state.tab === "search") {{
      if (state.searchLoading) {{
        hintEl.textContent = "Ищем...";
        hintEl.classList.remove("is-hidden");
        return;
      }}
      if (state.query.trim().length < 2) {{
        items = sortedPopular().slice(0, 60);
        if (items.length) {{
          headEl.classList.remove("is-hidden");
          cntEl.textContent = "Популярные фильмы и сериалы";
        }} else {{
          hintEl.textContent = "Введите название фильма в поиске ниже.";
          hintEl.classList.remove("is-hidden");
        }}
      }} else {{
        items = state.searchResults;
        if (items.length) {{
          headEl.classList.remove("is-hidden");
          cntEl.textContent = "Найдено: " + items.length;
        }} else {{
          hintEl.textContent = "Ничего не найдено по запросу «" + state.query.trim() + "».";
          hintEl.classList.remove("is-hidden");
        }}
      }}
    }}

    items.forEach(function(it){{ listEl.appendChild(renderMediaRow(it)); }});
  }}

  function runSearch(q){{
    state.query = q;
    var clean = q.trim();
    if (clean.length < 2) {{
      state.searchResults = [];
      state.searchLoading = false;
      if (state.tab === "search") renderList();
      return;
    }}
    state.tab = "search";
    state.searchLoading = true;
    renderList();

    var nq = norm(clean);
    var tokens = nq.split(" ").filter(Boolean);
    var local = state.catalog.filter(function(it){{
      var hay = norm([
        it.title,
        it.original_title,
        it.year,
        it.kp_id,
        it.imdb_id,
        Array.isArray(it.genres) ? it.genres.join(" ") : "",
        Array.isArray(it.countries) ? it.countries.join(" ") : ""
      ].join(" "));
      return tokens.every(function(t){{ return hay.indexOf(t) !== -1; }});
    }});
    var seen = {{}};
    var merged = [];
    function add(arr){{
      arr.forEach(function(it){{
        var k = norm(it.title) + "|" + String(it.year || "");
        if (!it || !it.title || seen[k]) return;
        seen[k] = 1;
        merged.push(it);
      }});
    }}
    add(local);
    state.searchResults = merged.slice(0, 60);
    fetch("/api/ext/search?q=" + encodeURIComponent(clean) + "&limit=40")
      .then(function(r){{ return r.ok ? r.json() : {{items: []}}; }})
      .then(function(d){{
        if (state.query.trim() !== clean) return;
        if (d && Array.isArray(d.items)) add(d.items);
        state.searchResults = merged.slice(0, 60);
        state.searchLoading = false;
        renderList();
      }})
      .catch(function(){{
        if (state.query.trim() !== clean) return;
        state.searchLoading = false;
        renderList();
      }});
  }}

  function setView(v){{
    state.view = v;
    ["viewList", "viewPlayer", "viewProfile"].forEach(function(id){{
      var elV = $(id);
      var isTarget = (id === "viewList" && v === "list") || (id === "viewPlayer" && v === "player") || (id === "viewProfile" && v === "profile");
      if (isTarget) {{
        elV.classList.remove("active");
        void elV.offsetWidth;
        elV.classList.add("active");
      }} else {{
        elV.classList.remove("active");
      }}
    }});

    var listFloat = $("listFloat");
    var playerDock = $("playerDock");
    if (v === "list") {{
      listFloat.classList.remove("is-hidden");
      requestAnimationFrame(function(){{ listFloat.classList.remove("is-away"); syncSegThumb(true); }});
      playerDock.classList.add("is-away");
      playerDock.classList.add("is-hidden");
    }} else {{
      listFloat.classList.add("is-away");
      listFloat.classList.add("is-hidden");
      playerDock.classList.remove("is-hidden");
      requestAnimationFrame(function(){{ playerDock.classList.remove("is-away"); syncDockThumb(false); }});
    }}

    $("appShell").classList.toggle("in-player", v !== "list");
    $("dockPlayerBtn").classList.toggle("active", v === "player");
    $("dockProfileBtn").classList.toggle("active", v === "profile");
    $("dockCatalogBtn").classList.remove("active");

    if (v === "list") renderList();
    else if (v === "player") $("topTitle").textContent = "Плеер";
    else if (v === "profile") {{
      $("topTitle").textContent = "Профиль";
      renderProfile();
    }}
    if (v !== "list") requestAnimationFrame(function(){{ syncDockThumb(false); }});
    window.scrollTo({{top: 0, behavior: "auto"}});
  }}

  /* ---- Player engine (Player 1 HLS/native + Player 2 Vibix SDK/iframe) ---- */
  function clearP2Watchdog(){{
    if (state.p2Watchdog) {{ clearTimeout(state.p2Watchdog); state.p2Watchdog = null; }}
  }}
  function cleanStage(){{
    clearP2Watchdog();
    if (state.kpInst) {{ try {{ state.kpInst.destroy(); }} catch(e){{}} state.kpInst = null; }}
    if (state.hlsInst) {{ try {{ state.hlsInst.destroy(); }} catch(e){{}} state.hlsInst = null; }}
    $("playerStage").innerHTML = "";
  }}
  function getSdk(){{
    return (window.rendexSDK && typeof window.rendexSDK.init === "function")
      ? window.rendexSDK
      : ((window.RendexSDK && typeof window.RendexSDK.init === "function") ? window.RendexSDK : null);
  }}
  function flushSdk(ok){{
    var list = state.sdkCbs.slice();
    state.sdkCbs = [];
    list.forEach(function(fn){{ try {{ fn(ok); }} catch(e){{}} }});
  }}
  function loadSdk(cb){{
    if (getSdk()) return cb(true);
    state.sdkCbs.push(cb);
    if (state.sdkState === "loading") return;
    state.sdkState = "loading";
    var urls = [
      "https://graphicslab.io/sdk/v2/rendex-sdk.min.js",
      "https://alt.graphicslab.io/sdk/v2/rendex-sdk.min.js"
    ];
    var i = 0;
    function next(){{
      if (getSdk()) {{ state.sdkState = "ready"; flushSdk(true); return; }}
      if (i >= urls.length) {{ state.sdkState = "failed"; flushSdk(false); return; }}
      var sc = document.createElement("script");
      sc.src = urls[i++];
      sc.async = true;
      sc.onload = function(){{
        if (getSdk()) {{ state.sdkState = "ready"; flushSdk(true); }}
        else setTimeout(function(){{ if (getSdk()) {{ state.sdkState = "ready"; flushSdk(true); }} else next(); }}, 250);
      }};
      sc.onerror = next;
      document.head.appendChild(sc);
    }}
    next();
  }}
  function loadHls(cb){{
    if (window.Hls) return cb();
    var sc = document.createElement("script");
    sc.src = "https://cdn.jsdelivr.net/npm/hls.js@1/dist/hls.min.js";
    sc.onload = cb;
    document.head.appendChild(sc);
  }}
  function getNativeSeasons(){{
    return (state.item && !state.item.source_only && Array.isArray(state.item.seasons)) ? state.item.seasons : [];
  }}
  function getP1Url(){{
    var ns = getNativeSeasons();
    if (!ns.length) return "";
    var sObj = ns.find(function(s){{ return Number(s.season || 1) === Number(state.season); }}) || ns[0];
    var eps = (sObj && Array.isArray(sObj.episodes)) ? sObj.episodes : [];
    var eObj = eps.find(function(e){{ return Number(e.number || 1) === Number(state.episode); }}) || eps[0];
    return safeUrl(eObj && eObj.url, true);
  }}
  function showStageMsg(text, withRetry){{
    cleanStage();
    var box = el("div", "player-empty");
    box.appendChild(el("div", "player-empty-msg", text));
    if (withRetry) {{
      var rb = el("button", "player-retry", "Попробовать снова");
      rb.type = "button";
      rb.onclick = function(){{
        if (state.sdkState === "failed") state.sdkState = "idle";
        state.p2MountedKey = "";
        mountPlayer(false);
      }};
      box.appendChild(rb);
    }}
    $("playerStage").appendChild(box);
  }}
  function mountP1(){{
    var url = getP1Url();
    if (!url) {{ showStageMsg("Плеер 1 недоступен для этого видео", false); return; }}
    cleanStage();
    var bg = safeUrl(state.item && (state.item.backdrop || state.item.poster));
    if (window.KinoPlayer && typeof window.KinoPlayer.mount === "function") {{
      var pTitle = String((state.item && state.item.title) || "");
      if (isSerialItem(state.item)) pTitle += " · " + state.season + " сезон, " + state.episode + " серия";
      state.kpInst = window.KinoPlayer.mount($("playerStage"), {{
        src: url,
        title: pTitle,
        poster: bg || "",
        accent: "#2997ff",
        autoplay: false
      }});
      return;
    }}
    var v = document.createElement("video");
    v.controls = true;
    v.playsInline = true;
    v.preload = "metadata";
    if (bg) v.poster = bg;
    $("playerStage").appendChild(v);
    if (/\\.m3u8($|\\?)/i.test(url) && !v.canPlayType("application/vnd.apple.mpegurl")) {{
      loadHls(function(){{
        if (window.Hls && window.Hls.isSupported()) {{
          state.hlsInst = new window.Hls();
          state.hlsInst.loadSource(url);
          state.hlsInst.attachMedia(v);
        }} else v.src = url;
      }});
    }} else v.src = url;
  }}
  function mountP2(afterResolve){{
    var it = state.item;
    if (!it) return;
    var a = it.alt_player;
    var hasExact = Boolean(a && (a.iframe_url || (a.embed_type && a.embed_id)));
    if (!hasExact && !afterResolve && (it.kp_id || it.imdb_id)) {{
      showStageMsg("Загрузка плеера...", false);
      var q = new URLSearchParams();
      if (it.kp_id) q.set("kp_id", String(it.kp_id));
      if (it.imdb_id) q.set("imdb_id", String(it.imdb_id));
      fetch("/api/ext/resolve?" + q.toString())
        .then(function(r){{ return r.ok ? r.json() : null; }})
        .then(function(d){{
          if (d && d.found && d.alt_player) it.alt_player = d.alt_player;
          if (state.view === "player" && state.mode === "p2") mountP2(true);
        }})
        .catch(function(){{
          if (state.view === "player" && state.mode === "p2") mountP2(true);
        }});
      return;
    }}
    if (!a) {{
      if (getP1Url()) {{ state.mode = "p1"; updatePlayerControls(); mountP1(); return; }}
      showStageMsg("Источник видео временно недоступен", true);
      return;
    }}
    var dt = a.embed_type || a.data_type || "";
    var di = a.embed_id || a.data_id || "";
    var pubId = String(a.publisher_id || "").replace(/\\D/g, "");
    var hasIns = Boolean(pubId && dt && di);
    var ifrUrl = safeUrl(a.iframe_url);
    var isSer = isSerialItem(it);
    var useIns = hasIns && Boolean(state.vo || (isSer && state.userPickedEp));
    var useIfr = Boolean(ifrUrl) && !useIns;
    var hidePl = (!isSer || state.extSeasons.length > 0 || getNativeSeasons().length > 0) ? "1" : "0";
    var nextKey = useIfr
      ? ("ifr|" + ifrUrl)
      : ("ins|" + pubId + "|" + dt + "|" + di + "|" + hidePl + "|" + state.season + "|" + state.episode + "|" + state.vo);
    if (state.p2MountedKey === nextKey && $("playerStage").querySelector("iframe,ins")) return;

    cleanStage();
    state.p2MountedKey = nextKey;
    if (useIfr) {{
      var f = document.createElement("iframe");
      f.src = ifrUrl;
      f.setAttribute("allow", "autoplay; fullscreen; encrypted-media; picture-in-picture");
      f.setAttribute("allowfullscreen", "true");
      f.setAttribute("referrerpolicy", "strict-origin-when-cross-origin");
      $("playerStage").appendChild(f);
      return;
    }}
    if (!hasIns) {{
      if (getP1Url()) {{ state.mode = "p1"; updatePlayerControls(); mountP1(); return; }}
      showStageMsg("Источник видео не найден", true);
      return;
    }}
    var ins = document.createElement("ins");
    ins.setAttribute("data-publisher-id", pubId);
    ins.setAttribute("data-type", dt);
    ins.setAttribute("data-id", di);
    ins.setAttribute("data-design", "5");
    ins.setAttribute("data-color1", "#2997ff");
    ins.setAttribute("data-width", "100%");
    ins.setAttribute("data-height", "100%");
    if (hidePl === "1") ins.setAttribute("data-hideplaylist", "1");
    if (isSer) {{
      ins.setAttribute("data-season", String(state.season));
      ins.setAttribute("data-episodes", String(state.episode));
    }}
    if (state.vo) ins.setAttribute("data-voiceover", state.vo);
    var bg = safeUrl(it.backdrop || it.poster);
    if (bg) ins.setAttribute("data-poster", bg);
    $("playerStage").appendChild(ins);

    loadSdk(function(ok){{
      if (state.mode !== "p2" || state.p2MountedKey !== nextKey) return;
      if (!ok) {{ showStageMsg("Не удалось загрузить плеер (возможно, блокировщик рекламы)", true); return; }}
      var sdk = getSdk();
      if (sdk) {{ try {{ sdk.init(); }} catch(e){{}} }}
    }});
    state.p2Watchdog = setTimeout(function(){{
      if (state.mode === "p2" && state.p2MountedKey === nextKey && !$("playerStage").querySelector("iframe")) {{
        var sdk = getSdk();
        if (sdk) {{ try {{ sdk.init(); }} catch(e){{}} }}
        setTimeout(function(){{
          if (state.mode === "p2" && state.p2MountedKey === nextKey && !$("playerStage").querySelector("iframe")) {{
            showStageMsg("Плеер не отвечает", true);
          }}
        }}, 2500);
      }}
    }}, 3000);
  }}
  function mountPlayer(afterResolve){{
    if (!state.item) return;
    if (state.mode === "p1") mountP1();
    else mountP2(Boolean(afterResolve));
  }}

  function activeSeasonsList(){{
    if (state.mode === "p2" && state.extSeasons.length) return state.extSeasons;
    var ns = getNativeSeasons();
    return ns.map(function(s){{
      return {{
        season: Number(s.season || 1),
        episodes: (Array.isArray(s.episodes) ? s.episodes : []).map(function(e){{ return Number(e.number || 1); }})
      }};
    }});
  }}
  function updatePlayerHeading(){{
    var h = $("playerHeading");
    h.innerHTML = "";
    if (!state.item) return;
    var t = String(state.item.title || "Без названия");
    if (state.item.original_title && norm(state.item.original_title) !== norm(state.item.title)) {{
      t += " (" + String(state.item.original_title) + ")";
    }}
    h.appendChild(el("strong", "", t));
    if (isSerialItem(state.item)) {{
      h.appendChild(el("span", "", " " + state.season + " сезон, " + state.episode + " серия"));
    }}
  }}
  function updatePlayerControls(){{
    var seasons = activeSeasonsList();
    var isSer = isSerialItem(state.item) && seasons.length > 0;
    var sObj = seasons.find(function(s){{ return Number(s.season) === Number(state.season); }}) || seasons[0];
    var eps = (sObj && Array.isArray(sObj.episodes)) ? sObj.episodes : [];
    var idx = eps.indexOf(Number(state.episode));
    $("btnPrevEp").disabled = !isSer || idx <= 0;
    $("btnNextEp").disabled = !isSer || idx === -1 || idx >= eps.length - 1;
    $("btnEpisodes").disabled = !isSer;

    var curVoObj = state.extVoiceovers.find(function(v){{ return String(v.id) === String(state.vo); }});
    $("voLabel").textContent = curVoObj ? String(curVoObj.name) : "Озвучка: авто";
    $("btnVo").disabled = (state.mode !== "p2" || !state.extVoiceovers.length);

    var hasP1 = Boolean(getP1Url());
    var hasP2 = Boolean(state.item && (state.item.alt_player || state.item.kp_id || state.item.imdb_id));
    $("sourceLabel").textContent = state.mode === "p1" ? "Плеер 1" : "Плеер 2";
    $("btnSource").disabled = !(hasP1 && hasP2);

    var fav = isFav(state.item);
    $("favLabel").textContent = fav ? "Сохранено" : "Сохранить";
    $("btnFav").classList.toggle("active", fav);
    $("btnFav").setAttribute("aria-pressed", fav ? "true" : "false");
  }}

  function openPlayer(it, seasonNum, epNum){{
    state.item = it;
    state.season = Number(seasonNum || 1);
    state.episode = Number(epNum || 1);
    state.userPickedEp = false;
    state.extSeasons = [];
    state.extVoiceovers = [];
    state.p2MountedKey = "";
    try {{
      state.vo = localStorage.getItem(LS_VO_PFX + itemKey(it)) || "";
      if (!/^[a-zA-Z0-9_-]{{1,32}}$/.test(state.vo)) state.vo = "";
    }} catch(e){{ state.vo = ""; }}

    var hasP1 = Boolean(getP1Url());
    state.mode = (it.alt_player || it.source_only || !hasP1) ? "p2" : "p1";

    pushHistory(it, state.season, state.episode);
    setView("player");
    updatePlayerHeading();
    updatePlayerControls();

    $("playerDesc").textContent = String(it.description || "Описание скоро появится.");
    var metaParts = [typeLabel(it)];
    if (it.year) metaParts.push(String(it.year));
    if (it.rating_kp) metaParts.push("КП " + it.rating_kp);
    if (it.rating_imdb) metaParts.push("IMDb " + it.rating_imdb);
    if (Array.isArray(it.countries) && it.countries.length) metaParts.push(it.countries.join(", "));
    if (Array.isArray(it.genres) && it.genres.length) metaParts.push(it.genres.join(", "));
    $("playerMeta").textContent = metaParts.join(" · ");

    mountPlayer(false);
    fetchExtMeta(it);
    loadFeedback();
    try {{
      var u = new URL(window.location.href);
      u.pathname = "/new/watch/" + encodeURIComponent(itemKey(it));
      window.history.replaceState(null, "", u.pathname);
    }} catch(e){{}}
  }}

  function fetchExtMeta(it){{
    if (!it || (!it.kp_id && !it.imdb_id)) return;
    var q = new URLSearchParams();
    if (it.kp_id) q.set("kp_id", String(it.kp_id));
    if (it.imdb_id) q.set("imdb_id", String(it.imdb_id));
    if (isSerialItem(it)) q.set("media_type", "serial");
    fetch("/api/ext/meta?" + q.toString())
      .then(function(r){{ return r.ok ? r.json() : null; }})
      .then(function(d){{
        if (!d || state.item !== it) return;
        if (Array.isArray(d.seasons) && d.seasons.length) state.extSeasons = d.seasons;
        if (Array.isArray(d.voiceovers) && d.voiceovers.length) state.extVoiceovers = d.voiceovers;
        updatePlayerControls();
      }})
      .catch(function(){{}});
  }}

  /* ---- Ratings & Comments ---- */
  function applyViewerUi(){{
    var signedIn = Boolean(state.viewer && state.viewer.authenticated && state.viewer.user);
    $("cmtAuthBox").classList.toggle("is-hidden", signedIn);
    $("cmtForm").classList.toggle("is-hidden", !signedIn);
    $("cmtAsName").textContent = signedIn ? String(state.viewer.user.display_name || "Пользователь") : "";
  }}
  function renderRating(likes, dislikes, uv){{
    state.userVote = (uv === 1 || uv === -1) ? uv : 0;
    $("likeCount").textContent = String(Math.max(0, Number(likes) || 0));
    $("dislikeCount").textContent = String(Math.max(0, Number(dislikes) || 0));
    $("btnLike").classList.toggle("active", state.userVote === 1);
    $("btnLike").setAttribute("aria-pressed", state.userVote === 1 ? "true" : "false");
    $("btnDislike").classList.toggle("active", state.userVote === -1);
    $("btnDislike").setAttribute("aria-pressed", state.userVote === -1 ? "true" : "false");
  }}
  function safeAvatarUrl(raw){{
    var s = String(raw || "").trim();
    if (!s) return "";
    if (/^\\/api\\/avatar\\/tg\\/\\d+$/.test(s)) return s;
    if (/^https:\\/\\//i.test(s) && s.length <= 500) return s;
    return "";
  }}
  function makeCmtAvatar(name, rawUrl){{
    var av = el("div", "cmt-avatar");
    var ch = (String(name || "П").trim().charAt(0) || "П").toUpperCase();
    var u = safeAvatarUrl(rawUrl);
    if (u) {{
      var img = document.createElement("img");
      img.src = u;
      img.alt = "";
      img.loading = "lazy";
      img.setAttribute("referrerpolicy", "no-referrer");
      img.onerror = function(){{ av.textContent = ch; }};
      av.appendChild(img);
    }} else {{
      av.textContent = ch;
    }}
    return av;
  }}
  function sendCommentVote(commentId, targetVal){{
    var cid = String(commentId || "").trim();
    if (!cid || state.cmtVoteBusy[cid]) return;
    var found = state.comments.find(function(x){{ return String(x.id) === cid; }});
    var prevVote = found ? (Number(found.user_vote) || 0) : 0;
    var nextVote = (prevVote === targetVal) ? 0 : targetVal;
    state.cmtVoteBusy[cid] = true;
    fetch("/api/media/comments/" + encodeURIComponent(cid) + "/rate", {{
      method: "POST",
      credentials: "same-origin",
      headers: {{"Content-Type": "application/json", "X-Requested-With": "fetch"}},
      body: JSON.stringify({{vote: nextVote}})
    }}).then(function(r){{ return r.json().then(function(d){{ return {{ok: r.ok, d: d}}; }}); }})
      .then(function(res){{
        if (res.ok && res.d) {{
          state.comments = state.comments.map(function(x){{
            if (String(x.id) !== cid) return x;
            var copy = Object.assign({{}}, x);
            copy.likes = Math.max(0, Number(res.d.likes) || 0);
            copy.dislikes = Math.max(0, Number(res.d.dislikes) || 0);
            copy.user_vote = (res.d.user_vote === 1 || res.d.user_vote === -1) ? res.d.user_vote : 0;
            return copy;
          }});
          renderComments(state.comments);
        }} else {{
          showToast((res.d && res.d.error) || "Не удалось оценить");
        }}
      }}).catch(function(){{ showToast("Ошибка сети"); }})
      .finally(function(){{ delete state.cmtVoteBusy[cid]; }});
  }}
  function buildCommentItem(c, rootId, isReply, signedIn){{
    var row = el("article", "cmt-item" + (isReply ? " is-reply" : ""));
    row.appendChild(makeCmtAvatar(c.author_name, c.avatar_url));
    var main = el("div", "cmt-main");
    var top = el("div", "cmt-top");
    top.appendChild(el("span", "cmt-author", c.author_name || "Пользователь"));
    var dt = fmtDate(c.created_at);
    if (dt) top.appendChild(el("span", "cmt-date", dt));
    if (c.is_own && c.id) {{
      var del = el("button", "cmt-del", "Удалить");
      del.type = "button";
      var armed = false;
      var armT = null;
      del.onclick = function(){{
        if (!armed) {{
          armed = true;
          del.textContent = "Точно?";
          armT = setTimeout(function(){{ armed = false; del.textContent = "Удалить"; }}, 3500);
          return;
        }}
        if (armT) clearTimeout(armT);
        fetch("/api/media/comments/" + encodeURIComponent(String(c.id)), {{
          method: "DELETE",
          credentials: "same-origin",
          headers: {{"X-Requested-With": "fetch"}}
        }}).then(function(r){{ return r.json().then(function(d){{ return {{ok: r.ok, d: d}}; }}); }})
          .then(function(res){{
            if (res.ok) {{
              var delId = String(c.id);
              renderComments(state.comments.filter(function(x){{ return String(x.id) !== delId && String(x.parent_id || "") !== delId; }}));
              showToast("Комментарий удалён");
            }} else showToast((res.d && res.d.error) || "Не удалось удалить");
          }}).catch(function(){{ showToast("Ошибка сети"); }});
      }};
      top.appendChild(del);
    }}
    main.appendChild(top);
    main.appendChild(el("p", "cmt-body", c.body || ""));

    var actions = el("div", "cmt-actions");
    var uv = Number(c.user_vote) || 0;
    var bLike = el("button", "cmt-act-btn" + (uv === 1 ? " active" : ""), "👍 " + String(Math.max(0, Number(c.likes) || 0)));
    bLike.type = "button";
    bLike.setAttribute("aria-pressed", uv === 1 ? "true" : "false");
    bLike.onclick = function(){{ sendCommentVote(c.id, 1); }};
    actions.appendChild(bLike);

    var bDis = el("button", "cmt-act-btn" + (uv === -1 ? " active" : ""), "👎 " + String(Math.max(0, Number(c.dislikes) || 0)));
    bDis.type = "button";
    bDis.setAttribute("aria-pressed", uv === -1 ? "true" : "false");
    bDis.onclick = function(){{ sendCommentVote(c.id, -1); }};
    actions.appendChild(bDis);

    if (signedIn && rootId) {{
      var bRep = el("button", "cmt-act-btn", "Ответить");
      bRep.type = "button";
      bRep.onclick = function(){{
        state.replyRootId = String(rootId);
        state.replyMention = isReply && c.author_name ? ("@" + String(c.author_name) + ", ") : "";
        renderComments(state.comments);
      }};
      actions.appendChild(bRep);
    }}
    main.appendChild(actions);
    row.appendChild(main);
    return row;
  }}
  function buildReplyForm(rootId){{
    var form = el("form", "cmt-reply-form");
    form.autocomplete = "off";
    var ta = el("textarea", "cmt-input");
    ta.maxLength = 1000;
    ta.placeholder = "Напишите ответ...";
    ta.value = state.replyMention || "";
    var foot = el("div", "cmt-foot");
    var rMsg = el("span", "cmt-msg", "");
    var btns = el("div", "cmt-reply-btns");
    var cancelBtn = el("button", "cmt-cancel", "Отмена");
    cancelBtn.type = "button";
    cancelBtn.onclick = function(){{
      state.replyRootId = null;
      state.replyMention = "";
      renderComments(state.comments);
    }};
    var subBtn = el("button", "cmt-submit", "Ответить");
    subBtn.type = "submit";
    btns.appendChild(cancelBtn);
    btns.appendChild(subBtn);
    foot.appendChild(rMsg);
    foot.appendChild(btns);
    form.appendChild(ta);
    form.appendChild(foot);
    form.onsubmit = function(ev){{
      ev.preventDefault();
      var mk = itemKey(state.item);
      var txt = (ta.value || "").trim();
      if (!mk) return;
      if (txt.length < 2) {{ rMsg.className = "cmt-msg err"; rMsg.textContent = "Минимум 2 символа"; return; }}
      subBtn.disabled = true;
      rMsg.className = "cmt-msg";
      rMsg.textContent = "Отправка...";
      fetch("/api/media/comments", {{
        method: "POST",
        credentials: "same-origin",
        headers: {{"Content-Type": "application/json", "X-Requested-With": "fetch"}},
        body: JSON.stringify({{media_key: mk, body: txt, parent_id: rootId}})
      }}).then(function(r){{ return r.json().then(function(d){{ return {{status: r.status, ok: r.ok, d: d}}; }}); }})
        .then(function(res){{
          if (res.ok && res.d && res.d.comment) {{
            state.replyRootId = null;
            state.replyMention = "";
            renderComments([res.d.comment].concat(state.comments));
            showToast("Ответ опубликован");
          }} else if (res.status === 401) {{
            state.viewer = {{authenticated: false, user: null}};
            state.replyRootId = null;
            applyViewerUi();
            renderComments(state.comments);
            showToast("Войдите в аккаунт");
          }} else {{
            rMsg.className = "cmt-msg err";
            rMsg.textContent = (res.d && res.d.error) || "Ошибка отправки";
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
    state.comments = Array.isArray(list) ? list : [];
    $("cmtTotal").textContent = String(state.comments.length);
    $("cmtBtnCount").textContent = String(state.comments.length);
    var box = $("cmtList");
    box.innerHTML = "";
    if (!state.comments.length) {{
      box.appendChild(el("div", "list-hint", "Комментариев пока нет."));
      return;
    }}
    var signedIn = Boolean(state.viewer && state.viewer.authenticated && state.viewer.user);
    var byId = {{}};
    state.comments.forEach(function(c){{ if (c && c.id) byId[String(c.id)] = c; }});
    var roots = [];
    var repliesByRoot = {{}};
    state.comments.forEach(function(c){{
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
      var thread = el("div", "cmt-thread");
      thread.appendChild(buildCommentItem(root, rid, false, signedIn));
      var reps = (repliesByRoot[rid] || []).slice().sort(function(a, b){{
        return String(a.created_at || "").localeCompare(String(b.created_at || ""));
      }});
      if (reps.length) {{
        var rBox = el("div", "cmt-replies");
        reps.forEach(function(rep){{ rBox.appendChild(buildCommentItem(rep, rid, true, signedIn)); }});
        thread.appendChild(rBox);
      }}
      if (signedIn && state.replyRootId && state.replyRootId === rid) {{
        thread.appendChild(buildReplyForm(rid));
      }}
      box.appendChild(thread);
    }});
  }}
  function loadFeedback(){{
    var mk = itemKey(state.item);
    if (!mk) return;
    fetch("/api/media/feedback?id=" + encodeURIComponent(mk), {{
      credentials: "same-origin",
      cache: "no-store"
    }}).then(function(r){{ return r.json().then(function(d){{ return {{ok: r.ok, d: d}}; }}); }})
      .then(function(res){{
        if (!res.ok || !res.d) return;
        renderRating(res.d.likes, res.d.dislikes, res.d.user_vote);
        renderComments(res.d.comments || []);
      }}).catch(function(){{}});
  }}
  function sendVote(val){{
    var mk = itemKey(state.item);
    if (!mk) return;
    var nextVote = (state.userVote === val) ? 0 : val;
    fetch("/api/media/rate", {{
      method: "POST",
      credentials: "same-origin",
      headers: {{"Content-Type": "application/json", "X-Requested-With": "fetch"}},
      body: JSON.stringify({{media_key: mk, vote: nextVote}})
    }}).then(function(r){{ return r.json().then(function(d){{ return {{ok: r.ok, d: d}}; }}); }})
      .then(function(res){{
        if (res.ok && res.d) renderRating(res.d.likes, res.d.dislikes, res.d.user_vote);
        else showToast((res.d && res.d.error) || "Не удалось сохранить оценку");
      }}).catch(function(){{ showToast("Ошибка сети"); }});
  }}

  /* ---- Smooth off-screen Bottom Sheet ---- */
  function openSheet(title, buildFn){{
    var bd = $("sheetBackdrop");
    if (state.sheetCloseTimer) {{ clearTimeout(state.sheetCloseTimer); state.sheetCloseTimer = null; }}
    $("sheetTitle").textContent = title;
    var body = $("sheetBody");
    body.innerHTML = "";
    buildFn(body);
    bd.classList.remove("closing");
    bd.classList.remove("is-hidden");
    void bd.offsetWidth;
    requestAnimationFrame(function(){{
      bd.classList.add("open");
    }});
  }}
  function closeSheet(){{
    var bd = $("sheetBackdrop");
    if (bd.classList.contains("is-hidden")) return;
    bd.classList.remove("open");
    bd.classList.add("closing");
    if (state.sheetCloseTimer) clearTimeout(state.sheetCloseTimer);
    state.sheetCloseTimer = setTimeout(function(){{
      bd.classList.add("is-hidden");
      bd.classList.remove("closing");
    }}, 280);
  }}

  /* ---- Profile ---- */
  function renderProfile(){{
    var card = $("profileCard");
    card.innerHTML = "";
    var histCnt = loadLsArr(LS_HIST).length;
    var favCnt = loadLsArr(LS_FAVS).length;
    var signedIn = Boolean(state.viewer && state.viewer.authenticated && state.viewer.user);
    var head = el("div", "profile-head");
    var av = el("div", "avatar-circle");
    if (signedIn && state.viewer.user.avatar_url && safeUrl(state.viewer.user.avatar_url, true)) {{
      var img = document.createElement("img");
      img.src = safeUrl(state.viewer.user.avatar_url, true);
      img.alt = "";
      img.setAttribute("referrerpolicy", "no-referrer");
      av.appendChild(img);
    }} else {{
      av.textContent = signedIn ? String(state.viewer.user.display_name || "П").charAt(0).toUpperCase() : "К";
    }}
    head.appendChild(av);
    var meta = el("div");
    meta.appendChild(el("h2", "profile-name", signedIn ? (state.viewer.user.display_name || "Пользователь") : "Гость"));
    var subText = signedIn
      ? (state.viewer.user.email || (state.viewer.user.telegram_username ? "@" + state.viewer.user.telegram_username : "Аккаунт Kino+"))
      : "Войдите, чтобы публиковать комментарии";
    meta.appendChild(el("p", "profile-sub", subText));
    head.appendChild(meta);
    card.appendChild(head);

    card.appendChild(el("div", "meta-line", "История: " + histCnt + " · Избранное: " + favCnt));

    var actions = el("div", "profile-actions");
    if (signedIn) {{
      var outBtn = el("button", "btn-soft", "Выйти");
      outBtn.type = "button";
      outBtn.onclick = function(){{
        fetch("/api/auth/logout", {{
          method: "POST",
          credentials: "same-origin",
          headers: {{"X-Requested-With": "fetch"}}
        }}).then(function(){{
          state.viewer = {{authenticated: false, user: null}};
          applyViewerUi();
          renderProfile();
          loadFeedback();
          showToast("Вы вышли из аккаунта");
        }}).catch(function(){{ showToast("Ошибка сети"); }});
      }};
      actions.appendChild(outBtn);
    }} else {{
      var loginA = el("a", "btn-primary", "Войти / Регистрация");
      loginA.href = "/old";
      actions.appendChild(loginA);
    }}
    var backOld = el("a", "btn-soft", "Обычный сайт");
    backOld.href = "/";
    actions.appendChild(backOld);
    card.appendChild(actions);

    var contactNote = el("p", "profile-sub");
    contactNote.style.marginTop = "16px";
    contactNote.appendChild(document.createTextNode("По вопросам поддержки, сотрудничества и рекламы: "));
    var mailA = el("a", "", "cooperation@corpkn.com");
    mailA.href = "mailto:cooperation@corpkn.com";
    mailA.style.color = "inherit";
    mailA.style.textDecoration = "underline";
    contactNote.appendChild(mailA);
    card.appendChild(contactNote);

    var copyNote = el("p", "profile-sub", "© 2026–2027 Kino+");
    copyNote.style.marginTop = "8px";
    copyNote.style.opacity = "0.65";
    card.appendChild(copyNote);
  }}

  /* ---- Bind events ---- */
  // Make SSR initial rows immediately interactive
  document.querySelectorAll("#mediaList .media-row[data-init-idx]").forEach(function(b){{
    b.onclick = function(){{
      var idx = Number(b.getAttribute("data-init-idx"));
      if (state.catalog[idx]) openPlayer(state.catalog[idx], 1, 1);
    }};
  }});

  $("brandBtn").onclick = function(){{
    setView("list");
    state.tab = "popular";
    renderList();
    try {{ window.history.replaceState(null, "", "/new"); }} catch(e){{}}
  }};
  document.querySelectorAll(".seg-tab").forEach(function(b){{
    b.onclick = function(){{
      state.tab = b.getAttribute("data-tab") || "popular";
      renderList();
      if (state.tab === "search") $("searchInput").focus();
    }};
  }});
  $("searchInput").oninput = function(){{
    var val = $("searchInput").value || "";
    if (state.searchTimer) clearTimeout(state.searchTimer);
    state.searchTimer = setTimeout(function(){{ runSearch(val); }}, 220);
  }};
  $("searchForm").onsubmit = function(ev){{
    ev.preventDefault();
    runSearch($("searchInput").value || "");
  }};
  $("searchClearBtn").onclick = function(){{
    $("searchInput").value = "";
    state.query = "";
    state.searchResults = [];
    if (state.tab === "search") state.tab = "popular";
    renderList();
  }};
  $("clearHistoryBtn").onclick = function(){{
    saveLsArr(LS_HIST, []);
    renderList();
    showToast("История очищена");
  }};
  $("dockPlayerBtn").onclick = function(){{
    if (state.item) setView("player");
    else setView("list");
  }};
  $("dockCatalogBtn").onclick = function(){{
    setView("list");
    try {{ window.history.replaceState(null, "", "/new"); }} catch(e){{}}
  }};
  $("dockProfileBtn").onclick = function(){{ setView("profile"); }};
  $("dockSearchBtn").onclick = function(){{
    setView("list");
    state.tab = "search";
    renderList();
    setTimeout(function(){{ $("searchInput").focus(); }}, 80);
  }};

  $("btnPrevEp").onclick = function(){{
    var seasons = activeSeasonsList();
    var sObj = seasons.find(function(s){{ return Number(s.season) === Number(state.season); }});
    var eps = (sObj && sObj.episodes) || [];
    var idx = eps.indexOf(Number(state.episode));
    if (idx > 0) {{
      state.userPickedEp = true;
      state.episode = eps[idx - 1];
      pushHistory(state.item, state.season, state.episode);
      updatePlayerHeading();
      updatePlayerControls();
      mountPlayer(true);
    }}
  }};
  $("btnNextEp").onclick = function(){{
    var seasons = activeSeasonsList();
    var sObj = seasons.find(function(s){{ return Number(s.season) === Number(state.season); }});
    var eps = (sObj && sObj.episodes) || [];
    var idx = eps.indexOf(Number(state.episode));
    if (idx >= 0 && idx < eps.length - 1) {{
      state.userPickedEp = true;
      state.episode = eps[idx + 1];
      pushHistory(state.item, state.season, state.episode);
      updatePlayerHeading();
      updatePlayerControls();
      mountPlayer(true);
    }}
  }};
  $("btnEpisodes").onclick = function(){{
    var seasons = activeSeasonsList();
    if (!seasons.length) return;
    openSheet("Сезоны и серии", function(body){{
      var sWrap = el("div", "sheet-seasons");
      var epGrid = el("div", "ep-grid");
      function drawEps(selS){{
        sWrap.querySelectorAll(".ep-chip").forEach(function(b){{
          b.classList.toggle("active", Number(b.dataset.s) === Number(selS));
        }});
        epGrid.innerHTML = "";
        var so = seasons.find(function(x){{ return Number(x.season) === Number(selS); }}) || seasons[0];
        (so.episodes || []).forEach(function(ep){{
          var eb = el("button", "ep-chip" + (Number(selS) === Number(state.season) && Number(ep) === Number(state.episode) ? " active" : ""), ep + " сер.");
          eb.type = "button";
          eb.onclick = function(){{
            state.userPickedEp = true;
            state.season = Number(selS);
            state.episode = Number(ep);
            pushHistory(state.item, state.season, state.episode);
            updatePlayerHeading();
            updatePlayerControls();
            closeSheet();
            mountPlayer(true);
          }};
          epGrid.appendChild(eb);
        }});
      }}
      seasons.forEach(function(s){{
        var sb = el("button", "ep-chip", "Сезон " + s.season);
        sb.type = "button";
        sb.dataset.s = String(s.season);
        sb.onclick = function(){{ drawEps(s.season); }};
        sWrap.appendChild(sb);
      }});
      body.appendChild(sWrap);
      body.appendChild(epGrid);
      drawEps(state.season);
    }});
  }};
  $("btnVo").onclick = function(){{
    if (!state.extVoiceovers.length) return;
    openSheet("Озвучка", function(body){{
      var autoBtn = el("button", "sheet-item" + (!state.vo ? " active" : ""), "Авто (по умолчанию)");
      autoBtn.type = "button";
      autoBtn.onclick = function(){{
        state.vo = "";
        try {{ localStorage.removeItem(LS_VO_PFX + itemKey(state.item)); }} catch(e){{}}
        updatePlayerControls();
        closeSheet();
        mountPlayer(true);
      }};
      body.appendChild(autoBtn);
      state.extVoiceovers.forEach(function(v){{
        var vb = el("button", "sheet-item" + (String(v.id) === String(state.vo) ? " active" : ""), String(v.name || "Озвучка"));
        vb.type = "button";
        vb.onclick = function(){{
          state.vo = String(v.id);
          try {{ localStorage.setItem(LS_VO_PFX + itemKey(state.item), state.vo); }} catch(e){{}}
          updatePlayerControls();
          closeSheet();
          mountPlayer(true);
        }};
        body.appendChild(vb);
      }});
    }});
  }};
  $("btnSource").onclick = function(){{
    state.mode = state.mode === "p1" ? "p2" : "p1";
    state.p2MountedKey = "";
    updatePlayerControls();
    mountPlayer(true);
    showToast(state.mode === "p1" ? "Включён Плеер 1" : "Включён Плеер 2");
  }};
  $("btnLike").onclick = function(){{ sendVote(1); }};
  $("btnDislike").onclick = function(){{ sendVote(-1); }};
  $("btnFav").onclick = function(){{
    if (!state.item) return;
    var saved = toggleFav(state.item);
    updatePlayerControls();
    showToast(saved ? "Добавлено в избранное" : "Удалено из избранного");
  }};
  $("btnJumpComments").onclick = function(){{
    $("commentsSection").scrollIntoView({{behavior: "smooth", block: "start"}});
  }};
  $("sheetCloseBtn").onclick = closeSheet;
  $("sheetBackdrop").onclick = function(ev){{
    if (ev.target === $("sheetBackdrop")) closeSheet();
  }};
  document.addEventListener("keydown", function(ev){{
    if (ev.key === "Escape") closeSheet();
  }});
  $("cmtForm").onsubmit = function(ev){{
    ev.preventDefault();
    var mk = itemKey(state.item);
    var txt = ($("cmtInput").value || "").trim();
    if (!mk) return;
    if (txt.length < 2) {{
      $("cmtMsg").className = "cmt-msg err";
      $("cmtMsg").textContent = "Минимум 2 символа";
      return;
    }}
    $("cmtSubmit").disabled = true;
    $("cmtMsg").className = "cmt-msg";
    $("cmtMsg").textContent = "Отправка...";
    fetch("/api/media/comments", {{
      method: "POST",
      credentials: "same-origin",
      headers: {{"Content-Type": "application/json", "X-Requested-With": "fetch"}},
      body: JSON.stringify({{media_key: mk, body: txt}})
    }}).then(function(r){{ return r.json().then(function(d){{ return {{status: r.status, ok: r.ok, d: d}}; }}); }})
      .then(function(res){{
        if (res.ok && res.d && res.d.comment) {{
          $("cmtInput").value = "";
          $("cmtMsg").className = "cmt-msg ok";
          $("cmtMsg").textContent = "Опубликовано";
          renderComments([res.d.comment].concat(state.comments));
        }} else if (res.status === 401) {{
          state.viewer = {{authenticated: false, user: null}};
          applyViewerUi();
          showToast("Войдите в аккаунт");
        }} else {{
          $("cmtMsg").className = "cmt-msg err";
          $("cmtMsg").textContent = (res.d && res.d.error) || "Ошибка отправки";
        }}
      }}).catch(function(){{
        $("cmtMsg").className = "cmt-msg err";
        $("cmtMsg").textContent = "Ошибка сети";
      }}).finally(function(){{
        $("cmtSubmit").disabled = false;
      }});
  }};

  /* ---- Keep spring pill indicators aligned ---- */
  window.addEventListener("resize", function(){{
    if (state.view === "list") syncSegThumb(true);
    else syncDockThumb(true);
  }});
  if (document.fonts && document.fonts.ready) {{
    document.fonts.ready.then(function(){{
      if (state.view === "list") syncSegThumb(true);
      else syncDockThumb(true);
    }});
  }}
  requestAnimationFrame(function(){{ syncSegThumb(true); }});

  /* ---- Bootstrap ---- */
  function openInitialFromPath(){{
    var m = window.location.pathname.match(/^\\/new\\/watch\\/([^/]+)$/);
    if (!m) return;
    var targetId = decodeURIComponent(m[1]);
    var found = state.catalog.find(function(x){{ return itemKey(x) === targetId; }});
    if (found) {{ openPlayer(found, 1, 1); return; }}
    if (/^(vx)?\\d+$/i.test(targetId)) {{
      fetch("/api/ext/item/" + encodeURIComponent(targetId))
        .then(function(r){{ return r.ok ? r.json() : null; }})
        .then(function(d){{ if (d && d.item) openPlayer(d.item, 1, 1); }})
        .catch(function(){{}});
    }}
  }}

  if (initSeed.length) {{
    openInitialFromPath();
  }}

  fetch("/api/auth/me", {{credentials: "same-origin", cache: "no-store"}})
    .then(function(r){{ return r.ok ? r.json() : null; }})
    .then(function(d){{ state.viewer = d; applyViewerUi(); if (state.comments.length) renderComments(state.comments); }})
    .catch(function(){{}});

  fetch("/api/miniapp/catalog", {{credentials: "same-origin"}})
    .then(function(r){{ return r.ok ? r.json() : null; }})
    .then(function(d){{
      if (d && d.requires_auth) {{
        state.catalogRequiresAuth = true;
        state.catalogLoaded = true;
        renderList();
        return;
      }}
      state.catalog = (d && Array.isArray(d.items)) ? d.items : state.catalog;
      state.catalogLoaded = true;
      if (state.view === "list" && (state.tab === "popular" || (state.tab === "search" && state.query.trim().length < 2))) {{
        renderList();
      }}
      if (!initSeed.length) openInitialFromPath();
    }})
    .catch(function(){{
      if (!state.catalog.length) {{
        state.catalogLoaded = true;
        $("listHint").textContent = "Не удалось загрузить каталог. Попробуйте обновить страницу.";
        $("listHint").classList.remove("is-hidden");
      }}
    }});
}})();
</script>
</body>
</html>"""
