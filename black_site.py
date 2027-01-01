"""
Miraculous Season 7 hero page, inline multi-season player, pure black sparkling canvas,
and reference-style footer with explicit non-affiliation disclaimer at /black.
Uses device-specific artwork for desktop (16:9), tablet (1:1), and mobile (portrait).
"""

from __future__ import annotations

import html
import json
from typing import Any
from urllib.parse import urlparse


HERO_IMG_DESKTOP = "/assets/aistudio/IMG_8439_5892e8ef.jpeg"
HERO_IMG_TABLET = "/assets/aistudio/IMG_8440_52f63eaa.jpeg"
HERO_IMG_MOBILE = "/assets/aistudio/IMG_8441_a835e2a1.jpeg"
MIRACULOUS_LOGO = (
    "/assets/aistudio/"
    "8b76f73fe75694a0eb8ff7f243c86243fb8993c2f7332484a75c903a1782b01f_7c3f4c65.png"
)
LADYBUG_KP_ID = 958607
LADYBUG_FILM_URL = "https://ikino.plus/film/ledi-bag-i-super-kot-2015-kp958607"
HERO_TEAM_IMG = "/assets/aistudio/IMG_8455_22a8c32c.webp"
NEWS_NY2027_IMG = "/assets/aistudio/IMG_8488_93c70760.jpeg"
COMMUNITY_URL = "https://t.me/TWMIRACULOUS"

NEWS_ITEMS: list[dict[str, Any]] = [
    {
        "id": "new-year-2027-season-7",
        "kicker": "Новости сериала",
        "date": "1 января 2027",
        "title": "С Новым 2027 годом и даты выхода новых серий 7 сезона",
        "image": NEWS_NY2027_IMG,
        "image_alt": "Квами и новогодние шары 2027 над Парижем — Леди Баг и Супер-Кот",
        "excerpt": (
            "Всем привет, всех с Новым годом! Желаем счастья, тепла и ярких премьер — "
            "и напоминаем даты выхода серий 7x08 «Бычий камень» и 7x09 «Тсс!» на Disney Channel CEE."
        ),
        "paragraphs": [
            "Всем привет, всех с Новым годом! 🎉",
            (
                "Желаем вам самого наилучшего: счастья, крепкого здоровья, исполнения самых заветных желаний, "
                "тёплых вечеров с близкими и многого другого. Спасибо, что остаётесь с нами и смотрите "
                "«Леди Баг и Супер-Кот» вместе с Kino+!"
            ),
            "Напоминаем актуальные даты выхода ближайших серий 7 сезона на телеканале Disney Channel CEE:",
        ],
        "schedule": [
            {"code": "7x08", "title": "«Бычий камень»", "date": "25 февраля 2027 года", "channel": "Disney Channel CEE"},
            {"code": "7x09", "title": "«Тсс!»", "date": "26 февраля 2027 года", "channel": "Disney Channel CEE"},
        ],
        "outro": (
            "Следите за разделом News — как только появятся новые анонсы, тизеры, уточнения по расписанию "
            "или сами серии, мы сразу опубликуем их здесь."
        ),
    }
]


def _safe_url(raw: Any, *, allow_relative: bool = False) -> str:
    s = str(raw or "").strip()
    if not s or len(s) > 2048:
        return ""
    if allow_relative and s.startswith("/") and not s.startswith("//"):
        return s
    try:
        parsed = urlparse(s)
    except Exception:
        return ""
    if parsed.scheme.lower() in ("http", "https") and parsed.netloc:
        return s
    return ""


def _compact_item(it: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(it, dict):
        return None
    raw_seasons = it.get("seasons") if isinstance(it.get("seasons"), list) else []
    seasons_out: list[dict[str, Any]] = []
    for s in raw_seasons[:30]:
        if not isinstance(s, dict):
            continue
        eps_out: list[dict[str, Any]] = []
        for e in (s.get("episodes") or [])[:200]:
            if not isinstance(e, dict):
                continue
            ep_url = _safe_url(e.get("url"), allow_relative=True)
            eps_out.append({
                "number": int(e.get("number") or 1),
                "url": ep_url,
            })
        seasons_out.append({
            "season": int(s.get("season") or 1),
            "episodes": eps_out,
        })
    seasons_out.sort(key=lambda x: x["season"])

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
        "title": str(it.get("title") or "Леди Баг и Супер-Кот").strip(),
        "original_title": str(it.get("original_title") or "").strip(),
        "year": it.get("year"),
        "poster": _safe_url(it.get("poster")),
        "backdrop": _safe_url(it.get("backdrop")),
        "description": str(it.get("description") or "").strip()[:1200],
        "source_only": bool(it.get("source_only")),
        "alt_player": alt_out,
        "seasons": seasons_out,
    }


def _safe_json_for_script(obj: Any) -> str:
    return (
        json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


def render_black_site_html(
    *,
    base_url: str = "https://ikino.plus",
    initial_item: dict[str, Any] | None = None,
) -> str:
    canonical = html.escape(base_url.rstrip("/") + "/black", quote=True)
    seed_item = _compact_item(initial_item) or {
        "bot_id": "",
        "kp_id": LADYBUG_KP_ID,
        "imdb_id": "",
        "title": "Леди Баг и Супер-Кот (2015)",
        "original_title": "Miraculous: Tales of Ladybug & Cat Noir",
        "year": 2015,
        "poster": "",
        "backdrop": HERO_IMG_DESKTOP,
        "description": "",
        "source_only": False,
        "alt_player": None,
        "seasons": [],
    }
    if not seed_item.get("kp_id"):
        seed_item["kp_id"] = LADYBUG_KP_ID
    seed_json = _safe_json_for_script(seed_item)
    news_json = _safe_json_for_script(NEWS_ITEMS)
    return f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover" />
<meta name="theme-color" content="#000000" />
<link rel="canonical" href="{canonical}" />
<title>Kino+ — Леди Баг и Супер-Кот · Все сезоны</title>
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@500;600;700;800;900&display=swap" rel="stylesheet" />
<link rel="stylesheet" href="/assets/kino_player.css" />
<style>
  *, *::before, *::after {{ box-sizing: border-box; }}
  html {{
    scroll-behavior: smooth;
    background: #000000;
  }}
  html, body {{
    margin: 0;
    padding: 0;
    width: 100%;
    min-height: 100%;
    background: #000000;
    color: #ffffff;
    font-family: "Montserrat", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    color-scheme: dark;
    overflow-x: hidden;
    -webkit-font-smoothing: antialiased;
    text-rendering: optimizeLegibility;
  }}

  /* Pure black star sparkles canvas behind the lower sections */
  canvas#sparkles {{
    position: fixed;
    inset: 0;
    z-index: 1;
    width: 100%;
    height: 100%;
    display: block;
    pointer-events: none;
  }}

  /* ── Hero Section ─────────────────────────────────────────────── */
  .hero {{
    position: relative;
    z-index: 2;
    width: 100%;
    height: 100svh;
    min-height: 540px;
    max-height: 1120px;
    overflow: hidden;
    background: #000000;
    display: flex;
    align-items: center;
    justify-content: flex-end;
  }}

  .hero-picture {{
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    display: block;
    z-index: 0;
  }}
  .hero-img {{
    width: 100%;
    height: 100%;
    display: block;
    object-fit: cover;
    object-position: left center;
    user-select: none;
    -webkit-user-drag: none;
  }}

  /* Measured neutral contrast scrim so white display copy stays razor sharp */
  .hero-scrim {{
    position: absolute;
    inset: 0;
    z-index: 1;
    pointer-events: none;
    background:
      linear-gradient(
        90deg,
        rgba(0, 0, 0, 0) 0%,
        rgba(0, 0, 0, 0.06) 44%,
        rgba(0, 0, 0, 0.34) 70%,
        rgba(0, 0, 0, 0.52) 100%
      ),
      linear-gradient(
        180deg,
        rgba(0, 0, 0, 0.18) 0%,
        rgba(0, 0, 0, 0) 22%,
        rgba(0, 0, 0, 0) 78%,
        rgba(0, 0, 0, 0.44) 100%
      );
  }}

  .hero-content {{
    position: relative;
    z-index: 3;
    width: min(500px, 44vw);
    margin-right: clamp(28px, 6.5vw, 110px);
    padding: 24px 0 48px;
    text-align: left;
    display: flex;
    flex-direction: column;
    align-items: flex-start;
  }}

  .hero-title {{
    margin: 0 0 12px;
    font-size: clamp(42px, 5vw, 72px);
    font-weight: 900;
    line-height: 0.98;
    letter-spacing: 0.015em;
    text-transform: uppercase;
    color: #ffffff;
    text-shadow: 0 6px 26px rgba(0, 0, 0, 0.55), 0 2px 6px rgba(0, 0, 0, 0.35);
    text-wrap: balance;
  }}

  .hero-subtitle {{
    margin: 0 0 28px;
    font-size: clamp(19px, 2.05vw, 29px);
    font-weight: 800;
    line-height: 1.16;
    letter-spacing: 0.018em;
    text-transform: uppercase;
    color: #ffffff;
    text-shadow: 0 4px 18px rgba(0, 0, 0, 0.62), 0 1px 4px rgba(0, 0, 0, 0.4);
  }}

  .hero-cta {{
    appearance: none;
    border: 0;
    outline: none;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 12px;
    padding: 15px 28px 15px 22px;
    border-radius: 9999px;
    background: linear-gradient(180deg, #ff1f3b 0%, #e40f2c 100%);
    color: #ffffff;
    font-family: inherit;
    font-size: clamp(13px, 1.05vw, 15.5px);
    font-weight: 800;
    line-height: 1;
    letter-spacing: 0.03em;
    text-transform: uppercase;
    white-space: nowrap;
    box-shadow:
      0 12px 28px rgba(230, 16, 46, 0.44),
      0 3px 10px rgba(0, 0, 0, 0.28),
      inset 0 1px 0 rgba(255, 255, 255, 0.28);
    transition: transform 180ms cubic-bezier(0.16, 1, 0.3, 1), box-shadow 180ms ease, filter 180ms ease;
    -webkit-tap-highlight-color: transparent;
  }}
  .hero-cta:hover {{
    transform: translateY(-2px);
    filter: brightness(1.06);
    box-shadow:
      0 16px 34px rgba(240, 22, 54, 0.54),
      0 4px 12px rgba(0, 0, 0, 0.32),
      inset 0 1px 0 rgba(255, 255, 255, 0.36);
  }}
  .hero-cta:active {{
    transform: translateY(0) scale(0.98);
    box-shadow:
      0 8px 18px rgba(220, 14, 42, 0.42),
      inset 0 1px 0 rgba(255, 255, 255, 0.2);
  }}
  .hero-cta:focus-visible {{
    box-shadow:
      0 0 0 3px rgba(255, 255, 255, 0.9),
      0 0 0 6px rgba(238, 16, 47, 0.55),
      0 12px 28px rgba(230, 16, 46, 0.44);
  }}

  .hero-cta-icon {{
    width: 24px;
    height: 24px;
    flex-shrink: 0;
    border-radius: 50%;
    background: #ffffff;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    box-shadow: 0 1px 4px rgba(0, 0, 0, 0.16);
  }}
  .hero-cta-icon svg {{
    width: 10px;
    height: 10px;
    margin-left: 1.5px;
    fill: #e40f2c;
    display: block;
  }}

  /* Asymmetric champagne-gold sweeping ribbon matching IMG_8446 */
  .hero-wave {{
    position: absolute;
    left: 0;
    right: 0;
    bottom: -1px;
    z-index: 4;
    width: 100%;
    height: clamp(86px, 14.5vw, 210px);
    pointer-events: none;
    overflow: visible;
  }}
  .hero-wave svg {{
    width: 100%;
    height: 100%;
    display: block;
    overflow: visible;
  }}
  canvas#goldWaveCanvas {{
    position: absolute;
    left: 0;
    top: -18%;
    width: 100%;
    height: 136%;
    display: block;
    pointer-events: none;
  }}

  /* ── New Year 2027 Greeting (plain text, no card/backdrop) ───── */
  .ny27-greeting {{
    max-width: 1120px;
    margin: 0 auto;
    padding: clamp(22px, 3.6vw, 34px) clamp(16px, 4vw, 48px) 0;
    text-align: center;
    font-size: clamp(13.5px, 1.25vw, 15px);
    line-height: 1.5;
    color: rgba(255, 246, 214, 0.86);
  }}
  .ny27-greeting strong {{
    color: #f5d76e;
    font-weight: 700;
  }}

  /* ── Inline Multi-Season Player Section ───────────────────────── */
  .player-section {{
    position: relative;
    z-index: 2;
    width: 100%;
    padding: clamp(22px, 4vw, 42px) clamp(16px, 4vw, 48px) clamp(48px, 7vw, 84px);
    background: transparent;
  }}
  .player-wrap {{
    width: 100%;
    max-width: 1120px;
    margin: 0 auto;
  }}
  .player-head {{
    text-align: center;
    margin-bottom: clamp(24px, 4vw, 36px);
  }}
  .player-title {{
    margin: 0 0 10px;
    font-size: clamp(24px, 3.6vw, 40px);
    font-weight: 900;
    line-height: 1.12;
    letter-spacing: 0.02em;
    text-transform: uppercase;
    color: #ffffff;
    text-wrap: balance;
  }}
  .player-meta {{
    margin: 0;
    font-size: clamp(13px, 1.3vw, 15px);
    font-weight: 600;
    color: rgba(255, 255, 255, 0.68);
  }}

  /* Controls above the player (mode switcher + active episode readout) */
  .player-toolbar {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 14px;
  }}
  .player-now {{
    font-size: clamp(13px, 1.4vw, 15px);
    font-weight: 700;
    color: rgba(255, 255, 255, 0.92);
    font-variant-numeric: tabular-nums;
  }}
  .player-mode-group {{
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 4px;
    border-radius: 10px;
    background: rgba(255, 255, 255, 0.07);
    border: 1px solid rgba(255, 255, 255, 0.1);
  }}
  .mode-btn {{
    appearance: none;
    border: 0;
    background: transparent;
    color: rgba(255, 255, 255, 0.72);
    font-family: inherit;
    font-size: 12px;
    font-weight: 700;
    padding: 7px 14px;
    border-radius: 7px;
    cursor: pointer;
    white-space: nowrap;
    transition: background-color 160ms ease, color 160ms ease;
  }}
  .mode-btn:hover {{
    color: #ffffff;
  }}
  .mode-btn.active {{
    background: #e40f2c;
    color: #ffffff;
  }}

  /* 16:9 Player Stage */
  .player-stage {{
    position: relative;
    width: 100%;
    aspect-ratio: 16 / 9;
    background: #080808;
    border-radius: 16px;
    overflow: hidden;
    border: 1px solid rgba(255, 255, 255, 0.12);
    box-shadow: 0 24px 64px rgba(0, 0, 0, 0.85);
  }}
  .player-stage iframe,
  .player-stage ins,
  .player-stage video {{
    width: 100%;
    height: 100%;
    border: 0;
    display: block;
    background: #000000;
  }}
  .player-empty {{
    position: relative;
    width: 100%;
    height: 100%;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    text-align: center;
    padding: 24px;
    background: #080808;
    background-size: cover;
    background-position: center;
  }}
  .player-empty::before {{
    content: "";
    position: absolute;
    inset: 0;
    background: rgba(0, 0, 0, 0.68);
  }}
  .player-empty-inner {{
    position: relative;
    z-index: 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 14px;
    max-width: 460px;
  }}
  .player-empty-play {{
    width: 68px;
    height: 68px;
    border-radius: 50%;
    background: rgba(255, 255, 255, 0.1);
    border: 1px solid rgba(255, 255, 255, 0.22);
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  .player-empty-play img {{
    width: 34px;
    height: 34px;
    object-fit: contain;
    opacity: 0.92;
  }}
  .player-empty-msg {{
    font-size: clamp(14px, 1.5vw, 16px);
    font-weight: 700;
    line-height: 1.45;
    color: #ffffff;
  }}
  .player-empty-sub {{
    font-size: 13px;
    font-weight: 500;
    line-height: 1.5;
    color: rgba(255, 255, 255, 0.68);
  }}
  .player-retry {{
    appearance: none;
    border: 1px solid rgba(255, 255, 255, 0.22);
    background: rgba(255, 255, 255, 0.1);
    color: #ffffff;
    font-family: inherit;
    font-size: 13px;
    font-weight: 700;
    padding: 9px 18px;
    border-radius: 9999px;
    cursor: pointer;
    transition: background-color 160ms ease;
  }}
  .player-retry:hover {{
    background: #e40f2c;
    border-color: #e40f2c;
  }}

  /* Prev / Next episode bar */
  .ep-nav {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-top: 14px;
  }}
  .ep-nav-btn {{
    appearance: none;
    border: 1px solid rgba(255, 255, 255, 0.14);
    background: rgba(255, 255, 255, 0.05);
    color: #ffffff;
    font-family: inherit;
    font-size: 13px;
    font-weight: 700;
    padding: 10px 18px;
    border-radius: 10px;
    cursor: pointer;
    white-space: nowrap;
    transition: background-color 160ms ease, border-color 160ms ease, opacity 160ms ease;
  }}
  .ep-nav-btn:hover:not(:disabled) {{
    background: #e40f2c;
    border-color: #e40f2c;
  }}
  .ep-nav-btn:disabled {{
    opacity: 0.32;
    cursor: not-allowed;
  }}

  /* Seasons & episodes selectors */
  .selector-block {{
    margin-top: 26px;
    padding-top: 22px;
  }}
  .selector-label {{
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: #f05a74;
    margin: 0 0 12px;
  }}
  .seasons-row {{
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }}
  .season-btn {{
    appearance: none;
    border: 1px solid rgba(255, 255, 255, 0.15);
    background: rgba(255, 255, 255, 0.04);
    color: rgba(255, 255, 255, 0.86);
    font-family: inherit;
    font-size: 13px;
    font-weight: 700;
    padding: 10px 18px;
    border-radius: 10px;
    cursor: pointer;
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
    transition: background-color 160ms ease, border-color 160ms ease, color 160ms ease;
  }}
  .season-btn:hover:not(:disabled) {{
    border-color: rgba(255, 255, 255, 0.42);
    color: #ffffff;
  }}
  .season-btn.active {{
    background: #e40f2c;
    border-color: #e40f2c;
    color: #ffffff;
  }}
  .season-btn:disabled {{
    opacity: 0.38;
    cursor: not-allowed;
  }}

  .episodes-grid {{
    margin-top: 18px;
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(108px, 1fr));
    gap: 8px;
  }}
  .ep-btn {{
    appearance: none;
    border: 1px solid rgba(255, 255, 255, 0.12);
    background: rgba(255, 255, 255, 0.04);
    color: rgba(255, 255, 255, 0.86);
    font-family: inherit;
    font-size: 13px;
    font-weight: 700;
    padding: 10px 8px;
    border-radius: 9px;
    cursor: pointer;
    text-align: center;
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
    transition: background-color 160ms ease, border-color 160ms ease, color 160ms ease;
  }}
  .ep-btn:hover {{
    border-color: rgba(255, 255, 255, 0.38);
    color: #ffffff;
  }}
  .ep-btn.active {{
    background: #e40f2c;
    border-color: #e40f2c;
    color: #ffffff;
  }}

  /* ── News section & full-screen reader overlay ───────────────── */
  .news-section {{
    position: relative;
    z-index: 2;
    width: 100%;
    padding: clamp(56px, 7vw, 96px) clamp(16px, 4vw, 48px) clamp(24px, 4vw, 48px);
    background: #000000;
  }}
  .news-wrap {{
    width: 100%;
    max-width: 1040px;
    margin: 0 auto;
  }}
  .news-head {{
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: 10px 24px;
    margin-bottom: clamp(20px, 3vw, 28px);
  }}
  .news-heading {{
    margin: 0;
    font-size: clamp(26px, 4vw, 38px);
    font-weight: 800;
    letter-spacing: -0.02em;
    line-height: 1.08;
    color: #ffffff;
  }}
  .news-sub {{
    margin: 0;
    font-size: 13.5px;
    color: rgba(255, 255, 255, 0.58);
  }}
  .news-list {{
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(210px, 240px));
    gap: clamp(18px, 2.6vw, 28px);
    align-items: start;
  }}
  .news-card {{
    display: flex;
    flex-direction: column;
    gap: 10px;
    width: 100%;
    padding: 0;
    margin: 0;
    border: 0;
    background: transparent;
    color: inherit;
    font: inherit;
    text-align: left;
    cursor: pointer;
    -webkit-tap-highlight-color: transparent;
  }}
  .news-card:focus-visible,
  .news-modal-close:focus-visible {{
    outline: 2px solid #f0cf70;
    outline-offset: 4px;
    border-radius: 14px;
  }}
  .news-media {{
    position: relative;
    width: 100%;
    aspect-ratio: 4 / 5;
    overflow: hidden;
    border-radius: 14px;
    background: #0a0a0d;
    border: 1px solid rgba(255, 255, 255, 0.14);
    transition: transform 240ms cubic-bezier(0.16, 1, 0.3, 1), border-color 200ms ease;
  }}
  .news-media img {{
    width: 100%;
    height: 100%;
    object-fit: cover;
    object-position: center 30%;
    display: block;
    transition: transform 420ms cubic-bezier(0.16, 1, 0.3, 1);
  }}
  .news-card:hover .news-media {{
    transform: translateY(-3px);
    border-color: rgba(240, 207, 112, 0.6);
  }}
  .news-card:hover .news-media img {{
    transform: scale(1.03);
  }}
  .news-body {{
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }}
  .news-meta {{
    margin: 0;
    font-size: 12px;
    font-weight: 500;
    color: rgba(240, 207, 112, 0.85);
    line-height: 1.35;
  }}
  .news-title {{
    margin: 0;
    font-size: 15px;
    font-weight: 700;
    line-height: 1.32;
    color: #ffffff;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }}
  .news-card:hover .news-title {{
    color: #f0cf70;
  }}
  .news-schedule-row {{
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: 4px 16px;
    padding: 10px 0;
    font-size: 13.5px;
    line-height: 1.45;
  }}
  .news-schedule-ep {{
    font-weight: 700;
    color: #ffffff;
  }}
  .news-schedule-date {{
    color: rgba(255, 255, 255, 0.68);
  }}

  /* Full-screen news reader modal */
  html.news-modal-open,
  body.news-modal-open {{
    overflow: hidden;
  }}
  .news-modal {{
    position: fixed;
    inset: 0;
    z-index: 100;
    background: #000000;
    color: #ffffff;
    overflow-y: auto;
    -webkit-overflow-scrolling: touch;
    opacity: 0;
    visibility: hidden;
    pointer-events: none;
    transition: opacity 220ms ease, visibility 220ms ease;
  }}
  .news-modal.is-open {{
    opacity: 1;
    visibility: visible;
    pointer-events: auto;
  }}
  .news-modal-bar {{
    position: sticky;
    top: 0;
    z-index: 10;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    padding: max(14px, env(safe-area-inset-top)) clamp(16px, 4vw, 48px) 14px;
    background: rgba(0, 0, 0, 0.88);
    backdrop-filter: blur(14px);
    -webkit-backdrop-filter: blur(14px);
  }}
  .news-modal-label {{
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: rgba(255, 255, 255, 0.65);
  }}
  .news-modal-close {{
    appearance: none;
    border: 1px solid rgba(255, 255, 255, 0.22);
    background: transparent;
    color: #ffffff;
    font-family: inherit;
    font-size: 13.5px;
    font-weight: 700;
    min-height: 40px;
    padding: 8px 18px;
    border-radius: 999px;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 8px;
    transition: background-color 160ms ease, border-color 160ms ease;
  }}
  .news-modal-close:hover {{
    background: rgba(255, 255, 255, 0.1);
    border-color: rgba(255, 255, 255, 0.44);
  }}
  .news-modal-close svg {{
    width: 15px;
    height: 15px;
    fill: none;
    stroke: currentColor;
    stroke-width: 2.2;
    stroke-linecap: round;
    stroke-linejoin: round;
  }}
  .news-article {{
    width: 100%;
    max-width: 780px;
    margin: 0 auto;
    padding: clamp(24px, 4vw, 48px) clamp(18px, 4vw, 32px) max(56px, calc(env(safe-area-inset-bottom) + 32px));
  }}
  .news-article-meta {{
    margin: 0 0 12px;
    font-size: 13.5px;
    color: #f0cf70;
  }}
  .news-article-title {{
    margin: 0 0 clamp(22px, 3vw, 30px);
    font-size: clamp(26px, 4.4vw, 44px);
    font-weight: 800;
    line-height: 1.12;
    letter-spacing: -0.025em;
    color: #ffffff;
    text-wrap: balance;
  }}
  .news-article-figure {{
    margin: 0 0 clamp(24px, 3.5vw, 34px);
    width: 100%;
    border-radius: 16px;
    overflow: hidden;
    background: #07070b;
    border: 1px solid rgba(255, 255, 255, 0.1);
    display: flex;
    justify-content: center;
  }}
  .news-article-figure img {{
    display: block;
    width: 100%;
    max-height: 78dvh;
    object-fit: contain;
    background: #05050a;
  }}
  .news-article-text p {{
    margin: 0 0 18px;
    font-size: clamp(16px, 1.5vw, 18px);
    line-height: 1.72;
    color: rgba(255, 255, 255, 0.88);
  }}
  .news-article-schedule {{
    margin: 22px 0 26px;
  }}
  .news-article-schedule .news-schedule-row {{
    padding: 12px 0;
    font-size: clamp(15px, 1.4vw, 17px);
  }}
  .news-article-schedule .news-schedule-channel {{
    display: block;
    font-size: 13px;
    color: rgba(240, 207, 112, 0.85);
    margin-top: 2px;
  }}
  .news-article-footer {{
    margin-top: 32px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
  }}
  @media (max-width: 560px) {{
    .news-list {{
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 14px;
    }}
    .news-title {{
      font-size: 13.5px;
    }}
  }}

  /* ── Slanted red community & cooperation band (IMG_8454) ──────── */
  .promo-wrap {{
    position: relative;
    z-index: 2;
    width: 100%;
    padding: clamp(34px, 5vw, 66px) 0;
    background: transparent;
    overflow-x: clip;
    overflow-y: visible;
  }}
  .promo-shell {{
    position: relative;
    width: 100%;
  }}
  .promo-band {{
    position: relative;
    width: 100%;
    min-height: clamp(460px, 42vw, 620px);
    display: flex;
    align-items: center;
    background:
      radial-gradient(circle at 20% 50%, rgba(255, 42, 78, 0.25) 0%, rgba(255, 42, 78, 0) 58%),
      linear-gradient(125deg, #df072e 0%, #ef0d36 52%, #c90427 100%);
    overflow: hidden;
    clip-path: polygon(0 5.5%, 100% 0, 100% 94.5%, 0 100%);
  }}
  /* Giant subtle darker crimson polka-dots across the left/center field */
  .promo-dots {{
    position: absolute;
    inset: 0;
    z-index: 0;
    pointer-events: none;
    background-image:
      radial-gradient(circle, rgba(162, 0, 28, 0.42) 34%, transparent 35%),
      radial-gradient(circle, rgba(162, 0, 28, 0.42) 34%, transparent 35%);
    background-size: 220px 220px;
    background-position: -30px -20px, 80px 90px;
  }}
  /* Blazing layered neon beams overlay matching IMG_8456 1-to-1 */
  .promo-beams-svg {{
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    z-index: 4;
    pointer-events: none;
    overflow: visible;
  }}
  canvas#promoBotSparkCanvas {{
    position: absolute;
    left: 0;
    bottom: -14%;
    width: 100%;
    height: 44%;
    z-index: 5;
    pointer-events: none;
    display: block;
  }}
  /* Crisp dark matte-black circle backdrop behind the 5 heroes */
  .promo-circle {{
    position: absolute;
    right: -6%;
    top: 50%;
    transform: translateY(-48%);
    width: clamp(460px, 56vw, 860px);
    height: clamp(460px, 56vw, 860px);
    border-radius: 50%;
    background:
      radial-gradient(rgba(255, 255, 255, 0.06) 1.5px, transparent 1.6px),
      #0f0f10;
    background-size: 16px 16px;
    z-index: 1;
    pointer-events: none;
    box-shadow: 0 0 0 18px rgba(0, 0, 0, 0.14);
  }}
  .promo-inner {{
    position: relative;
    z-index: 2;
    width: 100%;
    max-width: 1360px;
    margin: 0 auto;
    padding: clamp(56px, 7vw, 88px) clamp(20px, 5vw, 64px);
    display: grid;
    grid-template-columns: minmax(0, 0.92fr) minmax(0, 1.18fr);
    align-items: center;
    gap: clamp(24px, 4vw, 48px);
  }}
  .promo-copy {{
    position: relative;
    z-index: 3;
    max-width: 490px;
    text-align: left;
  }}
  .promo-title {{
    margin: 0 0 18px;
    font-size: clamp(26px, 3.2vw, 44px);
    font-weight: 900;
    line-height: 1.08;
    letter-spacing: 0.015em;
    text-transform: uppercase;
    color: #ffffff;
    text-shadow: 0 4px 18px rgba(90, 0, 18, 0.45);
    text-wrap: balance;
  }}
  .promo-desc {{
    margin: 0 0 28px;
    font-size: clamp(14.5px, 1.3vw, 17px);
    font-weight: 500;
    line-height: 1.58;
    color: rgba(255, 255, 255, 0.95);
    text-shadow: 0 2px 10px rgba(90, 0, 18, 0.3);
  }}
  .promo-btn {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 10px;
    padding: 15px 30px;
    border-radius: 9999px;
    background: #ff0d39;
    color: #ffffff;
    text-decoration: none;
    font-size: clamp(13.5px, 1.1vw, 15px);
    font-weight: 800;
    line-height: 1;
    letter-spacing: 0.02em;
    white-space: nowrap;
    box-shadow:
      0 10px 26px rgba(105, 0, 20, 0.42),
      inset 0 1px 0 rgba(255, 255, 255, 0.28);
    transition: transform 180ms cubic-bezier(0.16, 1, 0.3, 1), background-color 180ms ease, box-shadow 180ms ease;
  }}
  .promo-btn:hover {{
    background: #ff254e;
    transform: translateY(-2px);
    box-shadow:
      0 14px 32px rgba(90, 0, 16, 0.5),
      inset 0 1px 0 rgba(255, 255, 255, 0.36);
  }}
  .promo-btn:active {{
    transform: translateY(0) scale(0.98);
  }}
  .promo-btn svg {{
    width: 16px;
    height: 16px;
    stroke: currentColor;
    stroke-width: 2.6;
    fill: none;
    stroke-linecap: round;
    stroke-linejoin: round;
  }}
  .promo-art {{
    position: relative;
    z-index: 2;
    align-self: end;
    display: flex;
    justify-content: flex-end;
    align-items: flex-end;
    margin-bottom: calc(-1 * clamp(56px, 7vw, 88px));
  }}
  .promo-art img {{
    width: 100%;
    max-width: 780px;
    height: auto;
    display: block;
    object-fit: contain;
    user-select: none;
    -webkit-user-drag: none;
    filter: drop-shadow(0 18px 34px rgba(0, 0, 0, 0.45));
  }}

  /* ── Footer matching IMG_8436_a39b05c9.png on pure #000000 ────── */
  .site-footer {{
    position: relative;
    z-index: 2;
    width: 100%;
    padding: clamp(56px, 8vw, 88px) clamp(20px, 5vw, 48px) clamp(38px, 5vw, 56px);
    background: #000000;
    text-align: center;
  }}
  .footer-inner {{
    width: 100%;
    max-width: 720px;
    margin: 0 auto;
    display: flex;
    flex-direction: column;
    align-items: center;
  }}
  .footer-brand-logo {{
    width: clamp(108px, 16vw, 142px);
    height: auto;
    display: block;
    margin: 0 0 clamp(32px, 5vw, 48px);
    user-select: none;
    -webkit-user-drag: none;
  }}

  .footer-cols {{
    width: 100%;
    max-width: 560px;
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 32px clamp(24px, 6vw, 72px);
    margin-bottom: clamp(40px, 6vw, 56px);
  }}
  .footer-col {{
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 11px;
  }}
  .footer-col-title {{
    margin: 0 0 8px;
    font-size: clamp(13px, 1.4vw, 15px);
    font-weight: 800;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: #f05a74;
  }}
  .footer-link {{
    color: #ffffff;
    text-decoration: none;
    font-size: 12.5px;
    font-weight: 700;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    padding: 2px 0;
    transition: opacity 160ms ease;
  }}
  .footer-link:hover {{
    opacity: 0.7;
  }}

  .footer-logo-wrap {{
    margin: 4px 0 18px;
  }}
  .footer-logo {{
    width: clamp(148px, 24vw, 200px);
    height: auto;
    display: block;
  }}

  .footer-disclaimer {{
    max-width: 560px;
    margin: 0 0 12px;
    font-size: 12px;
    font-weight: 500;
    line-height: 1.65;
    color: rgba(255, 255, 255, 0.72);
  }}
  .footer-disclaimer strong {{
    color: #ffffff;
    font-weight: 700;
  }}
  .footer-copy {{
    margin: 0;
    font-size: 11.5px;
    font-weight: 500;
    line-height: 1.6;
    color: rgba(255, 255, 255, 0.5);
  }}
  .footer-contact {{
    margin: 0 0 10px;
    font-size: 12px;
    line-height: 1.5;
    color: rgba(255, 255, 255, 0.62);
  }}
  .footer-contact a {{
    color: #ffffff;
    text-decoration: underline;
    text-underline-offset: 2px;
  }}

  @media (prefers-reduced-motion: reduce) {{
    html {{ scroll-behavior: auto; }}
    .hero-cta, .mode-btn, .season-btn, .ep-btn, .ep-nav-btn, .footer-icon-link, .news-media img, .news-modal, .news-open-btn {{ transition: none; }}
  }}

  /* ── Tablet / iPad layout (IMG_8438) ──────────────────────────── */
  @media (max-width: 1023px), ((min-width: 601px) and (max-aspect-ratio: 119/100)) {{
    .hero {{
      height: 92svh;
      min-height: 620px;
      max-height: 1220px;
      align-items: flex-start;
      justify-content: center;
    }}
    .hero-img {{
      object-position: center bottom;
    }}
    .hero-scrim {{
      background:
        linear-gradient(
          180deg,
          rgba(0, 0, 0, 0.46) 0%,
          rgba(0, 0, 0, 0.22) 28%,
          rgba(0, 0, 0, 0) 52%,
          rgba(0, 0, 0, 0.22) 86%,
          rgba(0, 0, 0, 0.62) 100%
        );
    }}
    .hero-content {{
      width: min(640px, 90vw);
      margin-right: 0;
      margin-top: max(clamp(46px, 9svh, 112px), calc(env(safe-area-inset-top) + 28px));
      padding: 0 16px;
      align-items: center;
      text-align: center;
    }}
    .hero-title {{
      font-size: clamp(44px, 7.2vw, 68px);
      margin-bottom: 12px;
    }}
    .hero-subtitle {{
      font-size: clamp(19px, 3vw, 29px);
      margin-bottom: 26px;
      max-width: 560px;
    }}
    .hero-cta {{
      font-size: clamp(13px, 1.9vw, 16px);
      padding: 15px 30px 15px 24px;
    }}
  }}

  /* ── Phone portrait layout (IMG_8441) ─────────────────────────── */
  @media (max-width: 600px) and (orientation: portrait) {{
    .hero {{
      height: 94svh;
      min-height: 580px;
      max-height: 960px;
      align-items: flex-start;
      justify-content: center;
    }}
    .hero-img {{
      object-position: center 78%;
    }}
    .hero-scrim {{
      background:
        linear-gradient(
          180deg,
          rgba(0, 0, 0, 0.46) 0%,
          rgba(0, 0, 0, 0.18) 32%,
          rgba(0, 0, 0, 0) 54%,
          rgba(0, 0, 0, 0.28) 88%,
          rgba(0, 0, 0, 0.68) 100%
        );
    }}
    .hero-content {{
      width: 100%;
      margin-right: 0;
      margin-top: max(clamp(44px, 10svh, 96px), calc(env(safe-area-inset-top) + 28px));
      padding: 0 16px;
      align-items: center;
      text-align: center;
    }}
    .hero-title {{
      font-size: clamp(36px, 11vw, 50px);
      margin-bottom: 10px;
    }}
    .hero-subtitle {{
      font-size: clamp(15px, 4.4vw, 20px);
      line-height: 1.22;
      margin-bottom: 22px;
      max-width: 340px;
    }}
    .hero-cta {{
      gap: 9px;
      padding: 13px 20px 13px 15px;
      font-size: clamp(11px, 3.1vw, 13.5px);
      letter-spacing: 0.02em;
      max-width: calc(100vw - 28px);
    }}
    .hero-cta-icon {{
      width: 21px;
      height: 21px;
    }}
    .hero-cta-icon svg {{
      width: 9px;
      height: 9px;
    }}
    .hero-wave {{
      height: clamp(72px, 19vw, 118px);
    }}
    .player-stage {{
      border-radius: 12px;
    }}
    .episodes-grid {{
      grid-template-columns: repeat(auto-fill, minmax(88px, 1fr));
    }}
    .footer-cols {{
      grid-template-columns: 1fr;
      gap: 32px;
    }}
    .promo-band {{
      clip-path: polygon(0 5.5%, 100% 0, 100% 94.5%, 0 100%);
    }}
    .promo-inner {{
      grid-template-columns: 1fr;
      text-align: center;
      padding: 52px 20px 0;
      gap: 28px;
    }}
    .promo-copy {{
      max-width: 420px;
      margin: 0 auto;
      text-align: center;
    }}
    .promo-circle {{
      right: 50%;
      top: auto;
      bottom: -24%;
      transform: translateX(50%);
      width: 120vw;
      height: 120vw;
    }}
    .promo-art {{
      justify-content: center;
      margin-bottom: 0;
    }}
    .promo-art img {{
      max-width: 108%;
      width: 108%;
    }}
  }}

  /* ── Short landscape mobile override ──────────────────────────── */
  @media (max-height: 540px) and (orientation: landscape) {{
    .hero {{
      height: 100svh;
      min-height: 320px;
      align-items: center;
      justify-content: flex-end;
    }}
    .hero-img {{
      object-position: left center;
    }}
    .hero-scrim {{
      background:
        linear-gradient(
          90deg,
          rgba(0, 0, 0, 0) 0%,
          rgba(0, 0, 0, 0.12) 40%,
          rgba(0, 0, 0, 0.48) 72%,
          rgba(0, 0, 0, 0.66) 100%
        );
    }}
    .hero-content {{
      width: min(440px, 50vw);
      margin-top: 0;
      margin-right: max(24px, calc(env(safe-area-inset-right) + 18px));
      padding: 12px 0 28px;
      align-items: flex-start;
      text-align: left;
    }}
    .hero-title {{
      font-size: clamp(28px, 7vh, 46px);
      margin-bottom: 6px;
    }}
    .hero-subtitle {{
      font-size: clamp(13px, 3.6vh, 19px);
      margin-bottom: 16px;
    }}
    .hero-cta {{
      font-size: 11.5px;
      padding: 11px 18px 11px 14px;
      gap: 9px;
    }}
    .hero-wave {{
      height: 60px;
    }}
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
<body id="top">
<noscript><div><img src="https://mc.yandex.ru/watch/116589896" style="position:absolute; left:-9999px;" alt="" /></div></noscript>
<canvas id="sparkles" aria-hidden="true"></canvas>

<section class="hero" aria-label="Леди Баг и Супер-Кот — Сезон 7">
  <picture class="hero-picture">
    <source media="(max-width: 600px) and (orientation: portrait)" srcset="{HERO_IMG_MOBILE}" />
    <source media="(min-width: 1024px) and (min-aspect-ratio: 6/5)" srcset="{HERO_IMG_DESKTOP}" />
    <source media="(max-height: 540px) and (orientation: landscape)" srcset="{HERO_IMG_DESKTOP}" />
    <img
      class="hero-img"
      src="{HERO_IMG_TABLET}"
      alt="Леди Баг и Супер-Кот — Сезон 7"
      decoding="async"
      fetchpriority="high"
    />
  </picture>

  <div class="hero-scrim" aria-hidden="true"></div>

  <div class="hero-content">
    <h1 class="hero-title">Сезон 7</h1>
    <p class="hero-subtitle">Мир Леди Баг<br />меняется</p>
    <button class="hero-cta" type="button" id="watchSeason7Btn" aria-label="Смотреть седьмой сезон Леди Баг">
      <span class="hero-cta-icon" aria-hidden="true">
        <svg viewBox="0 0 12 12" aria-hidden="true">
          <path d="M2.2 1.2L10.4 6L2.2 10.8V1.2Z" />
        </svg>
      </span>
      <span>Смотреть 7 сезон Леди Баг</span>
    </button>
  </div>

  <div class="hero-wave" aria-hidden="true">
    <svg viewBox="0 0 1640 260" preserveAspectRatio="none" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <linearGradient id="champagneGoldV" x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stop-color="#f7e7a5" />
          <stop offset="46%" stop-color="#ebd07b" />
          <stop offset="82%" stop-color="#d8b352" />
          <stop offset="100%" stop-color="#be9536" />
        </linearGradient>
        <linearGradient id="champagneSheenH" x1="0%" y1="0%" x2="100%" y2="0%">
          <stop offset="0%" stop-color="#fff4bd" stop-opacity="0.22" />
          <stop offset="32%" stop-color="#d7b04c" stop-opacity="0.06" />
          <stop offset="68%" stop-color="#fff7cc" stop-opacity="0.26" />
          <stop offset="100%" stop-color="#ebd075" stop-opacity="0.1" />
        </linearGradient>
        <filter id="goldRimGlow" x="-2%" y="-30%" width="104%" height="180%">
          <feGaussianBlur stdDeviation="5" result="blur" />
          <feMerge>
            <feMergeNode in="blur" />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
      </defs>
      <path d="M0,78 C210,136 440,172 680,164 C940,156 1210,144 1640,168 L1640,264 L0,264 Z" fill="#000000" />
      <path d="M0,78 C210,136 440,172 680,164 C940,156 1210,144 1640,168" fill="none" stroke="#f5d46e" stroke-opacity="0.55" stroke-width="4" filter="url(#goldRimGlow)" />
      <path d="M0,73 C185,118 370,134 530,130 C760,124 1060,64 1390,56 C1490,53 1570,56 1640,63 L1640,168 C1210,144 940,156 680,164 C440,172 210,136 0,78 Z" fill="url(#champagneGoldV)" />
      <path d="M0,73 C185,118 370,134 530,130 C760,124 1060,64 1390,56 C1490,53 1570,56 1640,63 L1640,168 C1210,144 940,156 680,164 C440,172 210,136 0,78 Z" fill="url(#champagneSheenH)" />
    </svg>
    <canvas id="goldWaveCanvas" aria-hidden="true"></canvas>
  </div>
</section>

<main>
  <p class="ny27-greeting"><strong>С Новым 2027 годом!</strong> Пусть новый год принесёт яркие премьеры и уютные вечера.</p>

  <section class="player-section" id="player" aria-label="Плеер Леди Баг и Супер-Кот">
    <div class="player-wrap">
      <div class="player-head">
        <h2 class="player-title">Леди Баг и Супер-Кот</h2>
        <p class="player-meta" id="playerSubtitle">Все сезоны и серии онлайн</p>
      </div>

      <div class="player-toolbar">
        <div class="player-now" id="playerNow">Загрузка сезонов…</div>
        <div class="player-mode-group" id="modeSwitch" hidden role="tablist" aria-label="Выбор плеера">
          <button type="button" class="mode-btn active" id="modeP2Btn" role="tab" aria-selected="true">Плеер 2</button>
          <button type="button" class="mode-btn" id="modeP1Btn" role="tab" aria-selected="false">Плеер 1</button>
        </div>
      </div>

      <div class="player-stage" id="playerStage">
        <div class="player-empty" style="background-image:url('{HERO_IMG_DESKTOP}')">
          <div class="player-empty-inner">
            <div class="player-empty-play" aria-hidden="true">
              <img src="/assets/kino_play_white.png" alt="" />
            </div>
            <div class="player-empty-msg">Загрузка серий…</div>
          </div>
        </div>
      </div>

      <div class="ep-nav">
        <button type="button" class="ep-nav-btn" id="prevEpBtn" disabled>← Предыдущая</button>
        <button type="button" class="ep-nav-btn" id="nextEpBtn" disabled>Следующая →</button>
      </div>

      <div class="selector-block">
        <p class="selector-label">Сезоны</p>
        <div class="seasons-row" id="seasonsRow"></div>
        <div class="episodes-grid" id="episodesGrid"></div>
      </div>
    </div>
  </section>

  <section class="news-section" id="news" aria-label="Новости Леди Баг и Супер-Кот">
    <div class="news-wrap">
      <div class="news-head">
        <h2 class="news-heading">News</h2>
        <p class="news-sub">Объявления, поздравления и даты выхода новых серий</p>
      </div>
      <div class="news-list" id="newsList"></div>
    </div>
  </section>

  <section class="promo-wrap" id="community" aria-label="Канал, обсуждение и сотрудничество">
    <div class="promo-shell">
      <div class="promo-band">
        <div class="promo-dots" aria-hidden="true"></div>
        <div class="promo-circle" aria-hidden="true"></div>
        <div class="promo-inner">
          <div class="promo-copy">
            <h2 class="promo-title">Обсуждение и сотрудничество</h2>
            <p class="promo-desc">
              Мы сотрудничаем с Telegram-каналом, где обсуждают новые серии и теории, делятся новостями о 7 сезоне и общаются фанаты «Леди Баг и Супер-Кота».
            </p>
            <a
              class="promo-btn"
              href="{COMMUNITY_URL}"
              target="_blank"
              rel="noopener noreferrer"
            >
              <span>Перейти в Telegram</span>
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M5 12h14M13 6l6 6-6 6" />
              </svg>
            </a>
          </div>
          <div class="promo-art">
            <img
              src="{HERO_TEAM_IMG}"
              alt="Команда героев Леди Баг и Супер-Кот"
              loading="lazy"
              decoding="async"
            />
          </div>
        </div>
      </div>
      <svg class="promo-beams-svg" viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true">
        <defs>
          <filter id="beamBlurWide" filterUnits="userSpaceOnUse" x="-40" y="-14" width="1080" height="128">
            <feGaussianBlur stdDeviation="0 2.6" />
          </filter>
          <filter id="beamBlurMid" filterUnits="userSpaceOnUse" x="-40" y="-10" width="1080" height="120">
            <feGaussianBlur stdDeviation="0 1.0" />
          </filter>
          <linearGradient id="pinkTubeCore" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stop-color="#fff4fb" />
            <stop offset="50%" stop-color="#ffffff" />
            <stop offset="100%" stop-color="#ffeaf7" />
          </linearGradient>
          <linearGradient id="goldTubeCore" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stop-color="#fff8d6" />
            <stop offset="45%" stop-color="#fffef5" />
            <stop offset="100%" stop-color="#fff6cf" />
          </linearGradient>
        </defs>
        <!-- TOP blazing hot-pink / magenta neon beam (exact match to IMG_8456) -->
        <line x1="-15" y1="5.58" x2="1015" y2="-0.08" stroke="#e6007f" stroke-opacity="0.72" stroke-width="34" vector-effect="non-scaling-stroke" filter="url(#beamBlurWide)" />
        <line x1="-15" y1="5.58" x2="1015" y2="-0.08" stroke="#ff0a9c" stroke-opacity="0.95" stroke-width="20" vector-effect="non-scaling-stroke" filter="url(#beamBlurMid)" />
        <line x1="-15" y1="5.58" x2="1015" y2="-0.08" stroke="#ff5ec2" stroke-width="13.5" vector-effect="non-scaling-stroke" />
        <line x1="-15" y1="5.58" x2="1015" y2="-0.08" stroke="url(#pinkTubeCore)" stroke-width="8.5" vector-effect="non-scaling-stroke" />

        <!-- BOTTOM blazing cream-gold neon beam (exact match to IMG_8456) -->
        <line x1="-15" y1="100.08" x2="1015" y2="94.42" stroke="#d99a18" stroke-opacity="0.7" stroke-width="32" vector-effect="non-scaling-stroke" filter="url(#beamBlurWide)" />
        <line x1="-15" y1="100.08" x2="1015" y2="94.42" stroke="#f5c644" stroke-opacity="0.95" stroke-width="19" vector-effect="non-scaling-stroke" filter="url(#beamBlurMid)" />
        <line x1="-15" y1="100.08" x2="1015" y2="94.42" stroke="#ffe484" stroke-width="13" vector-effect="non-scaling-stroke" />
        <line x1="-15" y1="100.08" x2="1015" y2="94.42" stroke="url(#goldTubeCore)" stroke-width="8.2" vector-effect="non-scaling-stroke" />
      </svg>
      <canvas id="promoBotSparkCanvas" aria-hidden="true"></canvas>
    </div>
  </section>
</main>

<footer class="site-footer" id="footer">
  <div class="footer-inner">
    <img class="footer-brand-logo" src="/assets/kino_logo_white.png" alt="Kino+" loading="lazy" />

    <div class="footer-cols">
      <div class="footer-col">
        <h4 class="footer-col-title">Просмотр</h4>
        <a class="footer-link" href="#player">Плеер</a>
        <a class="footer-link" href="#player" id="footerSeason7Link">Сезон 7</a>
        <a class="footer-link" href="#news">News</a>
        <a class="footer-link" href="/new">Kino+ New</a>
        <a class="footer-link" href="/lite">Каталог</a>
      </div>
      <div class="footer-col">
        <h4 class="footer-col-title">Информация</h4>
        <a class="footer-link" href="#disclaimer">О проекте</a>
        <a class="footer-link" href="mailto:cooperation@corpkn.com">Сотрудничество и реклама</a>
        <a class="footer-link" href="/">Главная</a>
        <a class="footer-link" href="#top">Наверх</a>
      </div>
    </div>

    <div class="footer-logo-wrap">
      <img
        class="footer-logo"
        src="{MIRACULOUS_LOGO}"
        alt="Miraculous — Леди Баг и Супер-Кот"
        loading="lazy"
      />
    </div>

    <p class="footer-disclaimer" id="disclaimer">
      <strong>Мы не сотрудничаем с Miraculous.</strong> Эта страница является неофициальным фан-разделом и никак не связана, не спонсируется и не одобрена Miraculous Corp., ZAG Entertainment или Method Animation. Все права на логотипы, названия и персонажей принадлежат их законным правообладателям.
    </p>
    <p class="footer-contact">Поддержка, сотрудничество и реклама: <a href="mailto:cooperation@corpkn.com">cooperation@corpkn.com</a></p>
    <p class="footer-copy">© 2026–2027 Kino+</p>
  </div>
</footer>

<div class="news-modal" id="newsModal" role="dialog" aria-modal="true" aria-hidden="true" aria-labelledby="newsArticleTitle">
  <div class="news-modal-bar">
    <span class="news-modal-label">News · Леди Баг и Супер-Кот</span>
    <button type="button" class="news-modal-close" id="newsModalCloseBtn" aria-label="Закрыть новость">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 6L6 18M6 6l12 12"/></svg>
      <span>Закрыть</span>
    </button>
  </div>
  <article class="news-article" id="newsArticleBody"></article>
</div>

<script src="/assets/kino_player.js"></script>
<script>
window.__MIRACULOUS_INITIAL__ = {seed_json};
window.__MIRACULOUS_NEWS__ = {news_json};
(function () {{
  "use strict";

  function $(id) {{ return document.getElementById(id); }}
  function el(tag, cls, txt) {{
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (txt !== undefined && txt !== null) node.textContent = String(txt);
    return node;
  }}
  function safeUrl(raw, allowRel) {{
    var s = String(raw || "").trim();
    if (!s || s.length > 2048) return "";
    if (allowRel && s.charAt(0) === "/" && s.charAt(1) !== "/") return s;
    try {{
      var u = new URL(s, window.location.origin);
      if (u.protocol === "http:" || u.protocol === "https:") return allowRel ? s : u.href;
    }} catch (e) {{}}
    return "";
  }}
  function isLadybugItem(it) {{
    if (!it) return false;
    var t = (String(it.title || "") + " " + String(it.original_title || "")).toLowerCase();
    return t.indexOf("леди баг") >= 0 || t.indexOf("miraculous") >= 0 || t.indexOf("чудесная божья коровка") >= 0 || t.indexOf("ladybug") >= 0;
  }}
  function totalEpsCount(it) {{
    var ss = (it && Array.isArray(it.seasons)) ? it.seasons : [];
    var n = 0;
    for (var i = 0; i < ss.length; i++) {{
      n += Array.isArray(ss[i].episodes) ? ss[i].episodes.length : 0;
    }}
    return n;
  }}

  /* ── Inline Ladybug Multi-Season Player ──────────────────────── */
  var state = {{
    item: window.__MIRACULOUS_INITIAL__ || null,
    mode: "p2",
    season: 7,
    episode: 1,
    kpInst: null,
    hlsInst: null,
    sdkState: "idle",
    sdkCbs: [],
    p2MountedKey: "",
    p2Watchdog: null
  }};

  function getNativeSeasons() {{
    var ss = (state.item && !state.item.source_only && Array.isArray(state.item.seasons))
      ? state.item.seasons.slice()
      : [];
    ss.sort(function (a, b) {{ return Number(a.season || 1) - Number(b.season || 1); }});
    return ss;
  }}
  function hasAltPlayer() {{
    var a = state.item && state.item.alt_player;
    return Boolean(a && (a.iframe_url || (a.publisher_id && (a.embed_type || a.data_type) && (a.embed_id || a.data_id))));
  }}
  function getP1Url() {{
    var ss = getNativeSeasons();
    if (!ss.length) return "";
    var sObj = ss.find(function (s) {{ return Number(s.season || 1) === Number(state.season); }}) || ss[0];
    var eps = (sObj && Array.isArray(sObj.episodes)) ? sObj.episodes : [];
    var eObj = eps.find(function (e) {{ return Number(e.number || 1) === Number(state.episode); }}) || eps[0];
    return safeUrl(eObj && eObj.url, true);
  }}
  function cleanStage() {{
    if (state.p2Watchdog) {{ clearTimeout(state.p2Watchdog); state.p2Watchdog = null; }}
    if (state.kpInst && typeof state.kpInst.destroy === "function") {{
      try {{ state.kpInst.destroy(); }} catch (e) {{}}
    }}
    state.kpInst = null;
    if (state.hlsInst && typeof state.hlsInst.destroy === "function") {{
      try {{ state.hlsInst.destroy(); }} catch (e) {{}}
    }}
    state.hlsInst = null;
    state.p2MountedKey = "";
    var st = $("playerStage");
    if (st) st.innerHTML = "";
  }}
  function showStageEmpty(title, subtitle, withRetry) {{
    cleanStage();
    var box = el("div", "player-empty");
    var bg = (state.item && safeUrl(state.item.backdrop || state.item.poster)) || "{HERO_IMG_DESKTOP}";
    box.style.backgroundImage = "url('" + bg.replace(/'/g, "%27") + "')";
    var inner = el("div", "player-empty-inner");
    var playBox = el("div", "player-empty-play");
    var pImg = document.createElement("img");
    pImg.src = "/assets/kino_play_white.png";
    pImg.alt = "";
    playBox.appendChild(pImg);
    inner.appendChild(playBox);
    inner.appendChild(el("div", "player-empty-msg", title));
    if (subtitle) inner.appendChild(el("div", "player-empty-sub", subtitle));
    if (withRetry) {{
      var rb = el("button", "player-retry", "Попробовать снова");
      rb.type = "button";
      rb.addEventListener("click", function () {{
        if (state.sdkState === "failed") state.sdkState = "idle";
        loadFromCatalog(true);
      }});
      inner.appendChild(rb);
    }}
    box.appendChild(inner);
    $("playerStage").appendChild(box);
  }}

  function getSdk() {{ return window.RendexSDK || window.rendexSDK || null; }}
  function flushSdk(ok) {{
    var list = state.sdkCbs.slice();
    state.sdkCbs = [];
    for (var i = 0; i < list.length; i++) {{ try {{ list[i](ok); }} catch (e) {{}} }}
  }}
  function loadSdk(cb) {{
    if (getSdk()) return cb(true);
    state.sdkCbs.push(cb);
    if (state.sdkState === "loading") return;
    state.sdkState = "loading";
    var urls = [
      "https://graphicslab.io/sdk/v2/rendex-sdk.min.js",
      "https://alt.graphicslab.io/sdk/v2/rendex-sdk.min.js"
    ];
    var i = 0;
    function next() {{
      if (getSdk()) {{ state.sdkState = "ready"; flushSdk(true); return; }}
      if (i >= urls.length) {{ state.sdkState = "failed"; flushSdk(false); return; }}
      var sc = document.createElement("script");
      sc.src = urls[i++];
      sc.async = true;
      sc.onload = function () {{ state.sdkState = getSdk() ? "ready" : "failed"; flushSdk(Boolean(getSdk())); }};
      sc.onerror = next;
      document.head.appendChild(sc);
    }}
    next();
  }}
  function loadHls(cb) {{
    if (window.Hls) return cb();
    var sc = document.createElement("script");
    sc.src = "https://cdn.jsdelivr.net/npm/hls.min.js@1/dist/hls.min.js";
    sc.onload = cb;
    document.head.appendChild(sc);
  }}

  function mountP1(autoPlay) {{
    var url = getP1Url();
    if (!url) {{
      if (hasAltPlayer()) {{ state.mode = "p2"; updateControls(); mountP2(); return; }}
      showStageEmpty("Серия скоро появится", "Выберите другой сезон или попробуйте позже.", false);
      return;
    }}
    cleanStage();
    var bg = (state.item && safeUrl(state.item.backdrop || state.item.poster)) || "{HERO_IMG_DESKTOP}";
    var pTitle = "Леди Баг и Супер-Кот · " + state.season + " сезон, " + state.episode + " серия";
    if (window.KinoPlayer && typeof window.KinoPlayer.mount === "function") {{
      state.kpInst = window.KinoPlayer.mount($("playerStage"), {{
        src: url,
        title: pTitle,
        poster: bg,
        accent: "#e40f2c",
        autoplay: Boolean(autoPlay)
      }});
      return;
    }}
    var v = document.createElement("video");
    v.controls = true;
    v.playsInline = true;
    v.preload = "metadata";
    v.poster = bg;
    $("playerStage").appendChild(v);
    if (/\\.m3u8($|\\?)/i.test(url) && !v.canPlayType("application/vnd.apple.mpegurl")) {{
      loadHls(function () {{
        if (window.Hls && window.Hls.isSupported()) {{
          state.hlsInst = new window.Hls();
          state.hlsInst.loadSource(url);
          state.hlsInst.attachMedia(v);
        }} else v.src = url;
      }});
    }} else v.src = url;
  }}

  function mountP2(afterResolve) {{
    var it = state.item;
    var a = it && it.alt_player;
    var hasExact = Boolean(a && (a.iframe_url || (a.publisher_id && (a.embed_type || a.data_type) && (a.embed_id || a.data_id))));
    if (!hasExact && !afterResolve && it && (it.kp_id || it.imdb_id)) {{
      showStageEmpty("Загрузка Плеера 2…", "", false);
      var q = new URLSearchParams();
      if (it.kp_id) q.set("kp_id", String(it.kp_id));
      if (it.imdb_id) q.set("imdb_id", String(it.imdb_id));
      fetch("/api/ext/resolve?" + q.toString())
        .then(function (r) {{ return r.ok ? r.json() : null; }})
        .then(function (d) {{
          if (d && d.found && d.alt_player) it.alt_player = d.alt_player;
          if (state.mode === "p2") mountP2(true);
        }})
        .catch(function () {{
          if (state.mode === "p2") mountP2(true);
        }});
      return;
    }}
    if (!a) {{
      if (getP1Url()) {{ state.mode = "p1"; updateControls(); mountP1(false); return; }}
      showStageEmpty(
        "Плеер 2 (kp958607) запускается на ikino.plus",
        "Здесь показан дизайн страницы. На основном сервере Vibix сразу подгружает все сезоны Леди Баг и Супер-Кот.",
        false
      );
      var inner = $("playerStage").querySelector(".player-empty-inner");
      if (inner) {{
        var openA = el("a", "player-retry", "Открыть на ikino.plus");
        openA.href = "{LADYBUG_FILM_URL}";
        openA.target = "_blank";
        openA.rel = "noopener noreferrer";
        openA.style.textDecoration = "none";
        inner.appendChild(openA);
      }}
      return;
    }}
    var ifrUrl = safeUrl(a.iframe_url);
    var dt = a.embed_type || a.data_type || "";
    var di = a.embed_id || a.data_id || "";
    var pubId = String(a.publisher_id || "").replace(/\\D/g, "");
    var hasIns = Boolean(pubId && dt && di);
    var useIfr = Boolean(ifrUrl) && !hasIns;
    var hidePl = getNativeSeasons().length > 0 ? "1" : "0";
    var nextKey = useIfr ? ("ifr|" + ifrUrl) : ("ins|" + pubId + "|" + dt + "|" + di + "|" + hidePl + "|" + state.season + "|" + state.episode);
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
    var ins = document.createElement("ins");
    ins.setAttribute("data-publisher-id", pubId);
    ins.setAttribute("data-type", dt);
    ins.setAttribute("data-id", di);
    ins.setAttribute("data-design", "5");
    ins.setAttribute("data-color1", "#e40f2c");
    ins.setAttribute("data-width", "100%");
    ins.setAttribute("data-height", "100%");
    if (hidePl === "1") ins.setAttribute("data-hideplaylist", "1");
    ins.setAttribute("data-season", String(state.season));
    ins.setAttribute("data-episodes", String(state.episode));
    var bg = (state.item && safeUrl(state.item.backdrop || state.item.poster)) || "{HERO_IMG_DESKTOP}";
    ins.setAttribute("data-poster", bg);
    $("playerStage").appendChild(ins);

    loadSdk(function (ok) {{
      if (state.mode !== "p2" || state.p2MountedKey !== nextKey) return;
      if (!ok) {{ showStageEmpty("Не удалось загрузить Плеер 2", "Возможно, его блокирует блокировщик рекламы.", false); return; }}
      var sdk = getSdk();
      if (sdk) {{ try {{ sdk.init(); }} catch (e) {{}} }}
    }});
  }}

  function mountCurrent(autoPlay) {{
    if (!state.item) return;
    if (state.mode === "p2") mountP2(false);
    else mountP1(autoPlay);
  }}

  function getFlatEpisodes() {{
    var ss = getNativeSeasons();
    var out = [];
    for (var i = 0; i < ss.length; i++) {{
      var eps = Array.isArray(ss[i].episodes) ? ss[i].episodes : [];
      for (var j = 0; j < eps.length; j++) {{
        out.push({{ season: Number(ss[i].season || 1), episode: Number(eps[j].number || 1) }});
      }}
    }}
    return out;
  }}

  function updateControls() {{
    var ss = getNativeSeasons();
    var nowEl = $("playerNow");
    var subEl = $("playerSubtitle");
    var modeSwitch = $("modeSwitch");
    var hasP1 = Boolean(getP1Url());
    var hasP2 = hasAltPlayer();

    if (hasP1 && hasP2) {{
      modeSwitch.hidden = false;
      $("modeP1Btn").classList.toggle("active", state.mode === "p1");
      $("modeP2Btn").classList.toggle("active", state.mode === "p2");
      $("modeP1Btn").setAttribute("aria-selected", state.mode === "p1" ? "true" : "false");
      $("modeP2Btn").setAttribute("aria-selected", state.mode === "p2" ? "true" : "false");
    }} else {{
      modeSwitch.hidden = true;
    }}

    if (ss.length) {{
      var maxS = ss[ss.length - 1].season;
      var minS = ss[0].season;
      subEl.textContent = (minS === maxS ? ("Сезон " + maxS) : (minS + "–" + maxS + " сезоны")) + " · " + totalEpsCount(state.item) + " серий";
      nowEl.textContent = state.season + " сезон · " + state.episode + " серия";
    }} else if (hasP2) {{
      subEl.textContent = "Доступно через Плеер 2";
      nowEl.textContent = "Леди Баг и Супер-Кот";
    }} else {{
      subEl.textContent = "Сезоны 1–7";
      nowEl.textContent = "Ожидание подключения к каталогу";
    }}

    var sRow = $("seasonsRow");
    var eGrid = $("episodesGrid");
    sRow.innerHTML = "";
    eGrid.innerHTML = "";

    var selBlock = sRow.parentNode;
    if (!ss.length) {{
      if (hasP2) {{
        if (selBlock) selBlock.style.display = "none";
      }} else {{
        if (selBlock) selBlock.style.display = "";
        for (var d = 1; d <= 7; d++) {{
          var db = el("button", "season-btn", d + " сезон");
          db.type = "button";
          db.disabled = true;
          sRow.appendChild(db);
        }}
      }}
      $("prevEpBtn").disabled = true;
      $("nextEpBtn").disabled = true;
      return;
    }}
    if (selBlock) selBlock.style.display = "";

    ss.forEach(function (sObj) {{
      var sn = Number(sObj.season || 1);
      var btn = el("button", "season-btn" + (sn === Number(state.season) ? " active" : ""), sn + " сезон");
      btn.type = "button";
      btn.addEventListener("click", function () {{
        if (sn === Number(state.season)) return;
        state.season = sn;
        var eps = Array.isArray(sObj.episodes) ? sObj.episodes : [];
        state.episode = eps.length ? Number(eps[0].number || 1) : 1;
        updateControls();
        mountCurrent(false);
      }});
      sRow.appendChild(btn);
    }});

    var curS = ss.find(function (s) {{ return Number(s.season || 1) === Number(state.season); }}) || ss[0];
    var curEps = (curS && Array.isArray(curS.episodes)) ? curS.episodes : [];
    curEps.forEach(function (eObj) {{
      var en = Number(eObj.number || 1);
      var eb = el("button", "ep-btn" + (en === Number(state.episode) ? " active" : ""), en + " серия");
      eb.type = "button";
      eb.addEventListener("click", function () {{
        if (en === Number(state.episode)) return;
        state.episode = en;
        updateControls();
        mountCurrent(true);
      }});
      eGrid.appendChild(eb);
    }});

    var flat = getFlatEpisodes();
    var idx = -1;
    for (var fi = 0; fi < flat.length; fi++) {{
      if (flat[fi].season === Number(state.season) && flat[fi].episode === Number(state.episode)) {{
        idx = fi;
        break;
      }}
    }}
    $("prevEpBtn").disabled = idx <= 0;
    $("nextEpBtn").disabled = idx < 0 || idx >= flat.length - 1;
  }}

  function stepEpisode(delta) {{
    var flat = getFlatEpisodes();
    var idx = -1;
    for (var fi = 0; fi < flat.length; fi++) {{
      if (flat[fi].season === Number(state.season) && flat[fi].episode === Number(state.episode)) {{
        idx = fi;
        break;
      }}
    }}
    var next = flat[idx + delta];
    if (!next) return;
    state.season = next.season;
    state.episode = next.episode;
    updateControls();
    mountCurrent(true);
  }}

  function hydrateItem(item) {{
    state.item = item;
    var ss = getNativeSeasons();
    if (ss.length) {{
      var target = ss.find(function (s) {{ return Number(s.season) === 7; }}) || ss[ss.length - 1] || ss[0];
      state.season = Number(target.season || 1);
      var eps = Array.isArray(target.episodes) ? target.episodes : [];
      state.episode = eps.length ? Number(eps[0].number || 1) : 1;
    }} else {{
      state.season = 7;
      state.episode = 1;
    }}
    /* Always default to Player 2 (Vibix) when available or resolvable */
    state.mode = (hasAltPlayer() || (item && (item.kp_id || item.imdb_id))) ? "p2" : "p1";
    updateControls();
    mountCurrent(false);
  }}

  function loadFromCatalog(isRetry) {{
    showStageEmpty("Загрузка серий…", "", false);
    fetch("/api/miniapp/catalog", {{ credentials: "same-origin" }})
      .then(function (r) {{
        if (!r.ok) throw new Error("status " + r.status);
        return r.json();
      }})
      .then(function (data) {{
        var list = Array.isArray(data) ? data : (Array.isArray(data && data.items) ? data.items : []);
        var best = null;
        var bestScore = -1;
        for (var i = 0; i < list.length; i++) {{
          var it = list[i];
          if (!isLadybugItem(it)) continue;
          var score = totalEpsCount(it) * 10 + ((it.seasons && it.seasons.length) || 0) + (it.alt_player ? 50 : 0) + ((it.kp_id || it.imdb_id) ? 20 : 0);
          if (score > bestScore) {{ best = it; bestScore = score; }}
        }}
        if (best) {{
          hydrateItem(best);
        }} else {{
          updateControls();
          showStageEmpty(
            "Серии пока не добавлены в каталог",
            "Как только сезоны «Леди Баг и Супер-Кот» появятся в каталоге ikino.plus, они сразу отобразятся здесь.",
            true
          );
        }}
      }})
      .catch(function () {{
        updateControls();
        showStageEmpty(
          "Плеер со всеми сезонами доступен на ikino.plus",
          "Здесь показан дизайн страницы — в полном режиме автоматически подгружаются все сезоны и серии 1–7.",
          Boolean(isRetry)
        );
      }});
  }}

  function jumpToSeason7() {{
    var ss = getNativeSeasons();
    if (ss.length) {{
      var s7 = ss.find(function (s) {{ return Number(s.season) === 7; }}) || ss[ss.length - 1];
      if (s7) {{
        state.season = Number(s7.season || 1);
        var eps = Array.isArray(s7.episodes) ? s7.episodes : [];
        state.episode = eps.length ? Number(eps[0].number || 1) : 1;
        updateControls();
        mountCurrent(false);
      }}
    }} else if (state.mode === "p2" && state.item) {{
      state.season = 7;
      state.episode = 1;
      updateControls();
      mountCurrent(false);
    }}
    var target = $("player");
    if (target) target.scrollIntoView({{ behavior: "smooth", block: "start" }});
  }}

  $("watchSeason7Btn").addEventListener("click", function (ev) {{
    ev.preventDefault();
    jumpToSeason7();
  }});
  $("footerSeason7Link").addEventListener("click", function (ev) {{
    ev.preventDefault();
    jumpToSeason7();
  }});
  $("modeP1Btn").addEventListener("click", function () {{
    if (state.mode === "p1") return;
    state.mode = "p1";
    updateControls();
    mountCurrent(false);
  }});
  $("modeP2Btn").addEventListener("click", function () {{
    if (state.mode === "p2") return;
    state.mode = "p2";
    updateControls();
    mountCurrent(false);
  }});
  $("prevEpBtn").addEventListener("click", function () {{ stepEpisode(-1); }});
  $("nextEpBtn").addEventListener("click", function () {{ stepEpisode(1); }});

  if (state.item && (getNativeSeasons().length || hasAltPlayer() || state.item.kp_id || state.item.imdb_id)) {{
    hydrateItem(state.item);
  }} else {{
    updateControls();
    loadFromCatalog(false);
  }}

  /* ── News section & full-screen reader ───────────────────────── */
  var newsItems = Array.isArray(window.__MIRACULOUS_NEWS__) ? window.__MIRACULOUS_NEWS__ : [];
  var newsListEl = $("newsList");
  var newsModalEl = $("newsModal");
  var newsArticleBodyEl = $("newsArticleBody");
  var newsCloseBtn = $("newsModalCloseBtn");
  var lastNewsTrigger = null;

  function makeArrowSvg() {{
    var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    var path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", "M5 12h14M13 6l6 6-6 6");
    svg.appendChild(path);
    return svg;
  }}

  function buildScheduleRows(schedule, includeChannel) {{
    var wrap = el("div", includeChannel ? "news-article-schedule" : "news-schedule-preview");
    for (var i = 0; i < schedule.length; i++) {{
      var rowData = schedule[i];
      if (!rowData) continue;
      var row = el("div", "news-schedule-row");
      var left = el("div", "news-schedule-ep", (rowData.code ? rowData.code + " " : "") + (rowData.title || ""));
      if (includeChannel && rowData.channel) {{
        left.appendChild(el("span", "news-schedule-channel", rowData.channel));
      }}
      var right = el("div", "news-schedule-date", rowData.date || "");
      row.appendChild(left);
      row.appendChild(right);
      wrap.appendChild(row);
    }}
    return wrap;
  }}

  function openNewsArticle(item, triggerEl, skipHash) {{
    if (!item || !newsModalEl || !newsArticleBodyEl) return;
    lastNewsTrigger = triggerEl || document.activeElement;
    newsArticleBodyEl.innerHTML = "";

    var metaParts = [];
    if (item.date) metaParts.push(item.date);
    if (item.kicker) metaParts.push(item.kicker);
    if (metaParts.length) {{
      newsArticleBodyEl.appendChild(el("p", "news-article-meta", metaParts.join(" · ")));
    }}

    var h1 = el("h2", "news-article-title", item.title || "Новость");
    h1.id = "newsArticleTitle";
    newsArticleBodyEl.appendChild(h1);

    var imgSrc = safeUrl(item.image, true);
    if (imgSrc) {{
      var fig = el("figure", "news-article-figure");
      var img = document.createElement("img");
      img.src = imgSrc;
      img.alt = item.image_alt || item.title || "";
      img.decoding = "async";
      fig.appendChild(img);
      newsArticleBodyEl.appendChild(fig);
    }}

    var textBox = el("div", "news-article-text");
    var paras = Array.isArray(item.paragraphs) ? item.paragraphs : [];
    for (var i = 0; i < paras.length; i++) {{
      if (paras[i]) textBox.appendChild(el("p", "", paras[i]));
    }}
    if (Array.isArray(item.schedule) && item.schedule.length) {{
      textBox.appendChild(buildScheduleRows(item.schedule, true));
    }}
    if (item.outro) {{
      textBox.appendChild(el("p", "", item.outro));
    }}
    newsArticleBodyEl.appendChild(textBox);

    var ftr = el("div", "news-article-footer");
    ftr.appendChild(el("span", "news-sub", "Kino+ · Леди Баг и Супер-Кот"));
    var backBtn = el("button", "news-modal-close", "← Вернуться к странице");
    backBtn.type = "button";
    backBtn.addEventListener("click", closeNewsArticle);
    ftr.appendChild(backBtn);
    newsArticleBodyEl.appendChild(ftr);

    newsModalEl.scrollTop = 0;
    newsModalEl.classList.add("is-open");
    newsModalEl.setAttribute("aria-hidden", "false");
    document.documentElement.classList.add("news-modal-open");
    document.body.classList.add("news-modal-open");
    if (!skipHash && item.id) {{
      try {{ window.history.replaceState(null, "", "#news-" + encodeURIComponent(item.id)); }} catch (e) {{}}
    }}
    if (newsCloseBtn) newsCloseBtn.focus();
  }}

  function closeNewsArticle() {{
    if (!newsModalEl || !newsModalEl.classList.contains("is-open")) return;
    newsModalEl.classList.remove("is-open");
    newsModalEl.setAttribute("aria-hidden", "true");
    document.documentElement.classList.remove("news-modal-open");
    document.body.classList.remove("news-modal-open");
    if (window.location.hash && window.location.hash.indexOf("#news-") === 0) {{
      try {{ window.history.replaceState(null, "", "#news"); }} catch (e) {{}}
    }}
    if (lastNewsTrigger && typeof lastNewsTrigger.focus === "function") {{
      lastNewsTrigger.focus();
    }}
  }}

  function renderNewsList() {{
    if (!newsListEl) return;
    newsListEl.innerHTML = "";
    for (var i = 0; i < newsItems.length; i++) {{
      (function (item) {{
        var btn = el("button", "news-card");
        btn.type = "button";
        btn.setAttribute("aria-label", "Открыть новость: " + (item.title || ""));

        var imgSrc = safeUrl(item.image, true);
        if (imgSrc) {{
          var media = el("div", "news-media");
          var img = document.createElement("img");
          img.src = imgSrc;
          img.alt = item.image_alt || item.title || "";
          img.loading = "lazy";
          img.decoding = "async";
          media.appendChild(img);
          btn.appendChild(media);
        }}

        var body = el("div", "news-body");
        if (item.date) body.appendChild(el("p", "news-meta", item.date));
        body.appendChild(el("h3", "news-title", item.title || "Новость"));
        btn.appendChild(body);

        btn.addEventListener("click", function () {{
          openNewsArticle(item, btn, false);
        }});
        newsListEl.appendChild(btn);
      }})(newsItems[i]);
    }}
  }}

  if (newsCloseBtn) newsCloseBtn.addEventListener("click", closeNewsArticle);
  document.addEventListener("keydown", function (ev) {{
    if (ev.key === "Escape" && newsModalEl && newsModalEl.classList.contains("is-open")) {{
      closeNewsArticle();
    }}
  }});
  renderNewsList();
  if (window.location.hash && window.location.hash.indexOf("#news-") === 0) {{
    var targetId = decodeURIComponent(window.location.hash.slice(6));
    var matched = newsItems.find(function (it) {{ return it && it.id === targetId; }});
    if (matched) openNewsArticle(matched, null, true);
  }}

  /* ── Pure black razor-thin violet/magenta sparkles (matching IMG_8436) ── */
  var canvas = $("sparkles");
  if (!canvas || !canvas.getContext) return;
  var ctx = canvas.getContext("2d");

  var reduced = false;
  try {{
    reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }} catch (e) {{}}

  var W = 0, H = 0, DPR = 1;
  var PALETTES = [
    {{ glow: "194, 32, 255", mid: "230, 108, 255", core: "255, 255, 255" }},
    {{ glow: "168, 24, 240", mid: "218, 92, 255",  core: "255, 255, 255" }},
    {{ glow: "214, 38, 208", mid: "248, 128, 236", core: "255, 255, 255" }}
  ];
  var flares = [];

  function rand(min, max) {{ return min + Math.random() * (max - min); }}
  function pickPalette() {{ return PALETTES[Math.floor(Math.random() * PALETTES.length)]; }}
  function pickPosition(existing, minDist) {{
    var marginX = Math.max(40, W * 0.06);
    var marginY = Math.max(40, H * 0.08);
    var bestX = rand(marginX, Math.max(marginX + 1, W - marginX));
    var bestY = rand(marginY, Math.max(marginY + 1, H - marginY));
    for (var attempt = 0; attempt < 28; attempt++) {{
      var x = rand(marginX, Math.max(marginX + 1, W - marginX));
      var y = rand(marginY, Math.max(marginY + 1, H - marginY));
      var ok = true;
      for (var i = 0; i < existing.length; i++) {{
        var f = existing[i];
        var dx = x - f.x;
        var dy = y - f.y;
        if (dx * dx + dy * dy < minDist * minDist) {{ ok = false; break; }}
      }}
      bestX = x; bestY = y;
      if (ok) break;
    }}
    return {{ x: bestX, y: bestY }};
  }}
  function createFlare(existing, randomPhase) {{
    var minDim = Math.max(320, Math.min(W, H));
    var minDist = Math.max(180, minDim * 0.34);
    var pos = pickPosition(existing, minDist);
    var dur = rand(0.95, 1.65);
    return {{
      x: pos.x,
      y: pos.y,
      size: rand(28, 48),
      aspect: rand(0.92, 1.12),
      pal: pickPalette(),
      t: randomPhase ? rand(-0.4, dur) : rand(-1.2, -0.15),
      dur: dur,
      pause: rand(0.35, 1.35),
      maxAlpha: rand(0.88, 1.0)
    }};
  }}
  function initScene() {{
    var flareCount = W < 640 ? 3 : (W < 1200 ? 4 : 5);
    flares = [];
    for (var i = 0; i < flareCount; i++) flares.push(createFlare(flares, true));
  }}
  function resize() {{
    W = window.innerWidth || document.documentElement.clientWidth || 1280;
    H = window.innerHeight || document.documentElement.clientHeight || 720;
    DPR = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.round(W * DPR);
    canvas.height = Math.round(H * DPR);
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    initScene();
  }}
  function drawNeedleRay(len, halfW, alpha, colorMid, colorCore) {{
    ctx.beginPath();
    ctx.moveTo(-len, 0);
    ctx.lineTo(0, -halfW);
    ctx.lineTo(len, 0);
    ctx.lineTo(0, halfW);
    ctx.closePath();
    var g = ctx.createLinearGradient(-len, 0, len, 0);
    g.addColorStop(0, "rgba(" + colorMid + ", 0)");
    g.addColorStop(0.32, "rgba(" + colorMid + ", " + (alpha * 0.48).toFixed(3) + ")");
    g.addColorStop(0.5, "rgba(" + colorCore + ", " + alpha.toFixed(3) + ")");
    g.addColorStop(0.68, "rgba(" + colorMid + ", " + (alpha * 0.48).toFixed(3) + ")");
    g.addColorStop(1, "rgba(" + colorMid + ", 0)");
    ctx.fillStyle = g;
    ctx.fill();
  }}
  function drawFlare(f, alpha, scale) {{
    if (alpha <= 0.01) return;
    var s = f.size * scale;
    ctx.save();
    ctx.globalCompositeOperation = "lighter";
    ctx.translate(f.x, f.y);
    var haloR = s * 0.44;
    var halo = ctx.createRadialGradient(0, 0, 0, 0, 0, haloR);
    halo.addColorStop(0, "rgba(" + f.pal.core + ", " + (alpha * 0.7).toFixed(3) + ")");
    halo.addColorStop(0.18, "rgba(" + f.pal.mid + ", " + (alpha * 0.42).toFixed(3) + ")");
    halo.addColorStop(0.48, "rgba(" + f.pal.glow + ", " + (alpha * 0.2).toFixed(3) + ")");
    halo.addColorStop(1, "rgba(" + f.pal.glow + ", 0)");
    ctx.fillStyle = halo;
    ctx.beginPath();
    ctx.arc(0, 0, haloR, 0, Math.PI * 2);
    ctx.fill();

    var glowThick = Math.max(0.9, s * 0.028);
    drawNeedleRay(s * 0.96, glowThick, alpha * 0.58, f.pal.glow, f.pal.mid);
    ctx.save(); ctx.rotate(Math.PI / 2);
    drawNeedleRay(s * f.aspect * 0.96, glowThick, alpha * 0.58, f.pal.glow, f.pal.mid);
    ctx.restore();

    var whiteThick = Math.max(0.55, s * 0.014);
    drawNeedleRay(s, whiteThick, alpha * 0.98, f.pal.mid, f.pal.core);
    ctx.save(); ctx.rotate(Math.PI / 2);
    drawNeedleRay(s * f.aspect, whiteThick, alpha * 0.98, f.pal.mid, f.pal.core);
    ctx.restore();

    var coreR = Math.max(1.2, s * 0.048);
    var core = ctx.createRadialGradient(0, 0, 0, 0, 0, coreR * 2);
    core.addColorStop(0, "rgba(255,255,255," + alpha.toFixed(3) + ")");
    core.addColorStop(0.55, "rgba(255,235,255," + (alpha * 0.65).toFixed(3) + ")");
    core.addColorStop(1, "rgba(" + f.pal.mid + ", 0)");
    ctx.fillStyle = core;
    ctx.beginPath();
    ctx.arc(0, 0, coreR * 2, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }}
  function flareEnvelope(p) {{
    if (p <= 0 || p >= 1) return {{ a: 0, s: 0.2 }};
    var peak = 0.36;
    var k = Math.max(0, Math.min(1, p < peak ? (p / peak) : (1 - (p - peak) / (1 - peak))));
    return {{ a: Math.pow(k, 1.35), s: 0.28 + 0.72 * Math.pow(k, 0.7) }};
  }}
  function drawStatic() {{
    ctx.clearRect(0, 0, W, H);
    for (var i = 0; i < flares.length; i++) drawFlare(flares[i], flares[i].maxAlpha * 0.85, 0.92);
  }}
  var lastTs = 0;
  function tick(ts) {{
    if (!lastTs) lastTs = ts;
    var dt = Math.min(0.05, Math.max(0.001, (ts - lastTs) / 1000));
    lastTs = ts;
    ctx.clearRect(0, 0, W, H);
    for (var i = 0; i < flares.length; i++) {{
      var f = flares[i];
      f.t += dt;
      if (f.t > f.dur + f.pause) {{
        var others = [];
        for (var k = 0; k < flares.length; k++) if (k !== i) others.push(flares[k]);
        flares[i] = createFlare(others, false);
        continue;
      }}
      if (f.t > 0 && f.t < f.dur) {{
        var env = flareEnvelope(f.t / f.dur);
        drawFlare(f, env.a * f.maxAlpha, env.s);
      }}
    }}
    window.requestAnimationFrame(tick);
  }}
  var resizeTimer = null;
  window.addEventListener("resize", function () {{
    if (resizeTimer) clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () {{ resize(); if (reduced) drawStatic(); }}, 120);
  }});
  resize();
  if (reduced) drawStatic(); else window.requestAnimationFrame(tick);

  /* ── Champagne-gold ribbon bokeh & needle stars (IMG_8446) ───── */
  var waveCanvas = $("goldWaveCanvas");
  if (!waveCanvas || !waveCanvas.getContext) return;
  var wctx = waveCanvas.getContext("2d");

  function bezier1d(p0, p1, p2, p3, t) {{
    var u = 1 - t;
    return u * u * u * p0 + 3 * u * u * t * p1 + 3 * u * t * t * p2 + t * t * t * p3;
  }}
  function sampleCurveY(segs, vx) {{
    for (var i = 0; i < segs.length; i++) {{
      var s = segs[i];
      if (vx <= s.x3 || i === segs.length - 1) {{
        var lo = 0, hi = 1, t = 0.5;
        for (var it = 0; it < 10; it++) {{
          t = (lo + hi) * 0.5;
          if (bezier1d(s.x0, s.x1, s.x2, s.x3, t) < vx) lo = t; else hi = t;
        }}
        return bezier1d(s.y0, s.y1, s.y2, s.y3, t);
      }}
    }}
    return segs[segs.length - 1].y3;
  }}
  var TOP_SEGS = [
    {{ x0: 0, y0: 73, x1: 185, y1: 118, x2: 370, y2: 134, x3: 530, y3: 130 }},
    {{ x0: 530, y0: 130, x1: 760, y1: 124, x2: 1060, y2: 64, x3: 1390, y3: 56 }},
    {{ x0: 1390, y0: 56, x1: 1490, y1: 53, x2: 1570, y2: 56, x3: 1640, y3: 63 }}
  ];
  var BOT_SEGS = [
    {{ x0: 0, y0: 78, x1: 210, y1: 136, x2: 440, y2: 172, x3: 680, y3: 164 }},
    {{ x0: 680, y0: 164, x1: 940, y1: 156, x2: 1210, y2: 144, x3: 1640, y3: 168 }}
  ];
  var seed = 202607;
  function srand() {{ seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; }}
  function sr(a, b) {{ return a + srand() * (b - a); }}

  var waveBokeh = [], waveStars = [];
  (function buildWaveArt() {{
    var i, vx, topY, botY, t;
    for (i = 0; i < 42; i++) {{
      t = Math.pow(srand(), 1.35); vx = t * 360;
      topY = sampleCurveY(TOP_SEGS, vx); botY = sampleCurveY(BOT_SEGS, vx);
      waveBokeh.push({{ vx: vx, vy: sr(topY - 12, botY + 12), vr: sr(2.5, 9.5) * (0.65 + t * 0.5), a: sr(0.16, 0.52), warm: srand() < 0.55, phase: sr(0, Math.PI * 2), speed: sr(1.4, 2.8) }});
    }}
    for (i = 0; i < 84; i++) {{
      t = Math.pow(srand(), 0.62); vx = 1140 + t * 505;
      topY = sampleCurveY(TOP_SEGS, vx); botY = sampleCurveY(BOT_SEGS, vx);
      var spread = 14 + t * 38;
      waveBokeh.push({{ vx: vx, vy: sr(topY - spread, botY + spread), vr: sr(4.5, 22) * (0.55 + t * 0.68), a: sr(0.14, 0.48), warm: srand() < 0.48, phase: sr(0, Math.PI * 2), speed: sr(1.1, 2.4) }});
    }}
    for (i = 0; i < 14; i++) {{
      vx = sr(340, 1140); topY = sampleCurveY(TOP_SEGS, vx); botY = sampleCurveY(BOT_SEGS, vx);
      waveBokeh.push({{ vx: vx, vy: sr(topY - 8, botY + 10), vr: sr(3, 8.5), a: sr(0.08, 0.22), warm: true, phase: sr(0, Math.PI * 2), speed: sr(1.3, 2.5) }});
    }}
    var starCoords = [
      [26,76,15],[78,92,13],[142,110,16],[218,120,19],[292,124,14],[385,138,17],[435,158,22],[512,162,18],
      [588,172,24],[648,152,15],[722,140,13],[818,146,20],[870,118,26],[928,144,19],[1002,148,16],[1062,128,14],
      [1135,136,18],[1222,140,21],[1295,120,16],[1345,102,20],[1405,58,24],[1455,84,18],[1508,128,22],[1562,66,25],
      [1602,112,19],[1618,168,21],[1495,164,17],[1368,152,18]
    ];
    for (i = 0; i < starCoords.length; i++) {{
      waveStars.push({{ vx: starCoords[i][0], vy: starCoords[i][1], vs: starCoords[i][2], phase: sr(0, Math.PI * 2), speed: sr(2.0, 3.8), minA: sr(0.28, 0.5) }});
    }}
  }})();

  var wW = 0, wH = 0, wDPR = 1;
  function resizeWave() {{
    var rect = waveCanvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    wW = rect.width; wH = rect.height;
    wDPR = Math.min(2, window.devicePixelRatio || 1);
    waveCanvas.width = Math.round(wW * wDPR);
    waveCanvas.height = Math.round(wH * wDPR);
    wctx.setTransform(wDPR, 0, 0, wDPR, 0, 0);
  }}
  function vxToX(vx) {{ return (vx / 1640) * wW; }}
  function vyToY(vy) {{ return (((vy / 260) + 0.18) / 1.36) * wH; }}
  function drawGoldRay(len, halfW, alpha, midRgb) {{
    wctx.beginPath(); wctx.moveTo(-len, 0); wctx.lineTo(0, -halfW); wctx.lineTo(len, 0); wctx.lineTo(0, halfW); wctx.closePath();
    var g = wctx.createLinearGradient(-len, 0, len, 0);
    g.addColorStop(0, "rgba(" + midRgb + ", 0)");
    g.addColorStop(0.32, "rgba(" + midRgb + ", " + (alpha * 0.52).toFixed(3) + ")");
    g.addColorStop(0.5, "rgba(255,255,255," + alpha.toFixed(3) + ")");
    g.addColorStop(0.68, "rgba(" + midRgb + ", " + (alpha * 0.52).toFixed(3) + ")");
    g.addColorStop(1, "rgba(" + midRgb + ", 0)");
    wctx.fillStyle = g; wctx.fill();
  }}
  function drawWaveStar(x, y, size, alpha) {{
    wctx.save(); wctx.translate(x, y); wctx.globalCompositeOperation = "lighter";
    var halo = wctx.createRadialGradient(0, 0, 0, 0, 0, size * 0.42);
    halo.addColorStop(0, "rgba(255,255,255," + (alpha * 0.85).toFixed(3) + ")");
    halo.addColorStop(0.28, "rgba(255,226,120," + (alpha * 0.42).toFixed(3) + ")");
    halo.addColorStop(1, "rgba(240,192,64,0)");
    wctx.fillStyle = halo; wctx.beginPath(); wctx.arc(0, 0, size * 0.42, 0, Math.PI * 2); wctx.fill();
    drawGoldRay(size * 0.82, Math.max(0.55, size * 0.022), alpha * 0.95, "255,214,98");
    wctx.rotate(Math.PI / 2);
    drawGoldRay(size * 1.48, Math.max(0.55, size * 0.02), alpha * 0.95, "255,214,98");
    wctx.restore();
  }}
  function renderWave(tSec) {{
    if (!wW || !wH) return;
    wctx.clearRect(0, 0, wW, wH);
    var scaleX = wW / 1640;
    var scaleR = Math.max(0.45, Math.min(1.25, scaleX));
    for (var i = 0; i < waveBokeh.length; i++) {{
      var b = waveBokeh[i];
      var a = b.a * (reduced ? 0.9 : (0.72 + 0.28 * Math.sin(tSec * b.speed + b.phase)));
      wctx.fillStyle = b.warm ? "rgba(255,240,178," + a.toFixed(3) + ")" : "rgba(232,192,82," + a.toFixed(3) + ")";
      wctx.beginPath(); wctx.arc(vxToX(b.vx), vyToY(b.vy), b.vr * scaleR, 0, Math.PI * 2); wctx.fill();
    }}
    var starScale = Math.max(0.58, Math.min(1.18, scaleX * 1.05));
    for (var j = 0; j < waveStars.length; j++) {{
      var s = waveStars[j];
      var pulse = reduced ? 0.85 : (s.minA + (1 - s.minA) * Math.pow(0.5 + 0.5 * Math.sin(tSec * s.speed + s.phase), 1.6));
      drawWaveStar(vxToX(s.vx), vyToY(s.vy), s.vs * starScale * (0.8 + 0.28 * pulse), pulse);
    }}
  }}
  window.addEventListener("resize", function () {{ resizeWave(); if (reduced) renderWave(0); }});
  resizeWave();
  if (reduced) renderWave(0);
  else {{
    var waveT0 = performance.now();
    (function waveLoop(now) {{ renderWave((now - waveT0) / 1000); window.requestAnimationFrame(waveLoop); }})(waveT0);
  }}
  /* ── Golden bokeh & twinkling star burst along left edge of bottom beam (IMG_8456) ── */
  var pbCanvas = $("promoBotSparkCanvas");
  if (pbCanvas && pbCanvas.getContext) {{
    var pctx = pbCanvas.getContext("2d");
    var pseed = 845601;
    function prand() {{ pseed = (pseed * 1664525 + 1013904223) >>> 0; return pseed / 4294967296; }}
    function pr(a, b) {{ return a + prand() * (b - a); }}

    var pbBokeh = [];
    var pbStars = [];
    for (var bi = 0; bi < 62; bi++) {{
      var bt = Math.pow(prand(), 1.3);
      var px = bt * 0.34;
      /* Exact Y of bottom beam line: left 100% of band, right 94.5% of band */
      var beamBandY = 100 - (px * 5.5);
      /* Convert band Y (0..100) into promoBotSparkCanvas Y (top=70% of band, bottom=114% of band => height=44%) */
      var centerY = (beamBandY - 70) / 44;
      var spread = 0.04 + (1 - bt) * 0.24;
      pbBokeh.push({{
        nx: px,
        ny: centerY + pr(-spread, spread),
        r: pr(4, 21) * (0.45 + (1 - bt) * 0.65),
        a: pr(0.18, 0.62) * (1 - bt * 0.45),
        warm: prand() < 0.52,
        phase: pr(0, Math.PI * 2),
        speed: pr(1.4, 2.8)
      }});
    }}
    var pbStarList = [
      [0.012, 0.02, 24], [0.032, -0.05, 19], [0.052, 0.07, 26],
      [0.074, -0.02, 22], [0.098, 0.04, 18], [0.125, -0.06, 20],
      [0.148, 0.02, 16], [0.175, -0.03, 18], [0.205, 0.04, 15],
      [0.238, -0.01, 14], [0.272, 0.02, 13], [0.018, 0.14, 17],
      [0.062, 0.13, 15], [0.088, -0.11, 15]
    ];
    for (var si = 0; si < pbStarList.length; si++) {{
      var sc = pbStarList[si];
      var sby = (100 - sc[0] * 5.5 - 70) / 44;
      pbStars.push({{
        nx: sc[0],
        ny: sby + sc[1],
        s: sc[2],
        phase: pr(0, Math.PI * 2),
        speed: pr(2.2, 4.0)
      }});
    }}

    var pW = 0, pH = 0, pDPR = 1;
    function resizePb() {{
      var r = pbCanvas.getBoundingClientRect();
      if (!r.width || !r.height) return;
      pW = r.width; pH = r.height;
      pDPR = Math.min(2, window.devicePixelRatio || 1);
      pbCanvas.width = Math.round(pW * pDPR);
      pbCanvas.height = Math.round(pH * pDPR);
      pctx.setTransform(pDPR, 0, 0, pDPR, 0, 0);
    }}
    function drawPbRay(len, hw, alpha) {{
      pctx.beginPath();
      pctx.moveTo(-len, 0); pctx.lineTo(0, -hw); pctx.lineTo(len, 0); pctx.lineTo(0, hw); pctx.closePath();
      var g = pctx.createLinearGradient(-len, 0, len, 0);
      g.addColorStop(0, "rgba(255,212,92,0)");
      g.addColorStop(0.32, "rgba(255,222,120," + (alpha * 0.55).toFixed(3) + ")");
      g.addColorStop(0.5, "rgba(255,255,255," + alpha.toFixed(3) + ")");
      g.addColorStop(0.68, "rgba(255,222,120," + (alpha * 0.55).toFixed(3) + ")");
      g.addColorStop(1, "rgba(255,212,92,0)");
      pctx.fillStyle = g; pctx.fill();
    }}
    function drawPbStar(x, y, sz, alpha) {{
      pctx.save(); pctx.translate(x, y); pctx.globalCompositeOperation = "lighter";
      var halo = pctx.createRadialGradient(0, 0, 0, 0, 0, sz * 0.55);
      halo.addColorStop(0, "rgba(255,255,255," + alpha.toFixed(3) + ")");
      halo.addColorStop(0.3, "rgba(255,226,120," + (alpha * 0.5).toFixed(3) + ")");
      halo.addColorStop(1, "rgba(235,180,44,0)");
      pctx.fillStyle = halo; pctx.beginPath(); pctx.arc(0, 0, sz * 0.55, 0, Math.PI * 2); pctx.fill();
      drawPbRay(sz * 0.95, Math.max(0.6, sz * 0.025), alpha * 0.95);
      pctx.rotate(Math.PI / 2);
      drawPbRay(sz * 1.15, Math.max(0.6, sz * 0.025), alpha * 0.95);
      pctx.rotate(Math.PI / 4);
      drawPbRay(sz * 0.45, Math.max(0.5, sz * 0.02), alpha * 0.55);
      pctx.rotate(Math.PI / 2);
      drawPbRay(sz * 0.45, Math.max(0.5, sz * 0.02), alpha * 0.55);
      pctx.restore();
    }}
    function renderPb(tSec) {{
      if (!pW || !pH) return;
      pctx.clearRect(0, 0, pW, pH);
      var kR = Math.max(0.45, Math.min(1.25, pW / 1400));
      pctx.globalCompositeOperation = "lighter";
      for (var i = 0; i < pbBokeh.length; i++) {{
        var b = pbBokeh[i];
        var tw = reduced ? 0.9 : (0.68 + 0.32 * Math.sin(tSec * b.speed + b.phase));
        var a = b.a * tw;
        var br = b.r * kR;
        var bx = b.nx * pW;
        var by = b.ny * pH;
        pctx.fillStyle = b.warm ? "rgba(255,244,188," + a.toFixed(3) + ")" : "rgba(240,192,68," + a.toFixed(3) + ")";
        pctx.beginPath(); pctx.arc(bx, by, br, 0, Math.PI * 2); pctx.fill();
      }}
      for (var j = 0; j < pbStars.length; j++) {{
        var st = pbStars[j];
        var pa = reduced ? 0.9 : (0.4 + 0.6 * Math.pow(0.5 + 0.5 * Math.sin(tSec * st.speed + st.phase), 1.4));
        drawPbStar(st.nx * pW, st.ny * pH, st.s * kR * (0.78 + 0.32 * pa), pa);
      }}
      pctx.globalCompositeOperation = "source-over";
    }}
    window.addEventListener("resize", function () {{ resizePb(); if (reduced) renderPb(0); }});
    resizePb();
    if (reduced) renderPb(0);
    else {{
      var pbT0 = performance.now();
      (function pbLoop(now) {{ renderPb((now - pbT0) / 1000); window.requestAnimationFrame(pbLoop); }})(pbT0);
    }}
  }}
}})();
</script>
</body>
</html>"""
