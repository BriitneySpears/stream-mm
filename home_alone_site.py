"""
Dedicated pure-black (#000000) holiday cinema page for «Один дома» (Home Alone 1–3).
No top header/navbar; scalloped twinkling garlands, live snow & crystal snowflakes,
iconic Kevin McCallister portrait, and inline multi-part Kino+ player.
"""

from __future__ import annotations

import html
import json
from typing import Any
from urllib.parse import urlparse


KEVIN_PORTRAIT_IMG = "/assets/aistudio/IMG_8475_c501a393.jpeg"

DEFAULT_HOME_ALONE_ITEMS: list[dict[str, Any]] = [
    {
        "bot_id": "br824",
        "kp_id": 8124,
        "imdb_id": "tt0099785",
        "title": "Один дома",
        "original_title": "Home Alone",
        "year": 1990,
        "part_label": "Часть 1 · 1990",
        "meta": "США · Комедия, семейный · 103 мин · КП 8.3 · IMDb 7.7",
        "description": (
            "Восьмилетний Кевин Маккалистер случайно остаётся один дома на Рождество, "
            "пока вся семья улетает в Париж. Когда в дом пытаются залезть грабители Гарри и Марв, "
            "мальчик превращает семейный особняк в полосу остроумных ловушек."
        ),
        "poster": KEVIN_PORTRAIT_IMG,
        "backdrop": KEVIN_PORTRAIT_IMG,
        "film_url": "https://ikino.plus/film/odin-doma-1990-kp8124",
        "source_only": False,
        "alt_player": None,
        "seasons": [],
    },
    {
        "bot_id": "g610",
        "kp_id": 5928,
        "imdb_id": "tt0104431",
        "title": "Один дома 2: Затерянный в Нью-Йорке",
        "original_title": "Home Alone 2: Lost in New York",
        "year": 1992,
        "part_label": "Часть 2 · 1992",
        "meta": "США · Комедия, приключения · 120 мин · КП 8.0 · IMDb 6.9",
        "description": (
            "На этот раз Кевин путает самолёты и вместо солнечной Флориды оказывается один в зимнем "
            "Нью-Йорке с кредитной картой отца — и снова сталкивается со старыми знакомыми бандитами."
        ),
        "poster": KEVIN_PORTRAIT_IMG,
        "backdrop": KEVIN_PORTRAIT_IMG,
        "film_url": "https://ikino.plus/film/odin-doma-2-zateryannyy-v-nyu-yorke-1992-kp5928",
        "source_only": False,
        "alt_player": None,
        "seasons": [],
    },
    {
        "bot_id": "g5818",
        "kp_id": 4700,
        "imdb_id": "tt0119303",
        "title": "Один дома 3",
        "original_title": "Home Alone 3",
        "year": 1997,
        "part_label": "Часть 3 · 1997",
        "meta": "США · Комедия, семейный · 102 мин · КП 6.8 · IMDb 4.6",
        "description": (
            "Заболевший ветрянкой Алекс Прюит остаётся дома с машинкой на радиоуправлении, внутри которой "
            "спрятан секретный микрочип. Четверо шпионов ещё не знают, с кем связались."
        ),
        "poster": KEVIN_PORTRAIT_IMG,
        "backdrop": KEVIN_PORTRAIT_IMG,
        "film_url": "https://ikino.plus/film/odin-doma-3-1997-tt0119303",
        "source_only": False,
        "alt_player": None,
        "seasons": [],
    },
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


def _compact_movie_item(
    default_item: dict[str, Any],
    live_item: dict[str, Any] | None = None,
) -> dict[str, Any]:
    src = live_item if isinstance(live_item, dict) else {}
    raw_seasons = src.get("seasons") if isinstance(src.get("seasons"), list) else []
    seasons_out: list[dict[str, Any]] = []
    for s in raw_seasons[:10]:
        if not isinstance(s, dict):
            continue
        eps_out: list[dict[str, Any]] = []
        for e in (s.get("episodes") or [])[:40]:
            if not isinstance(e, dict):
                continue
            ep_url = _safe_url(e.get("url"), allow_relative=True)
            if ep_url:
                eps_out.append({
                    "number": int(e.get("number") or 1),
                    "url": ep_url,
                })
        if eps_out:
            seasons_out.append({
                "season": int(s.get("season") or 1),
                "episodes": eps_out,
            })

    alt = src.get("alt_player") if isinstance(src.get("alt_player"), dict) else None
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
        "bot_id": str(src.get("bot_id") or default_item["bot_id"] or ""),
        "kp_id": src.get("kp_id") or default_item.get("kp_id"),
        "imdb_id": str(src.get("imdb_id") or default_item.get("imdb_id") or ""),
        "title": str(src.get("title") or default_item["title"]).strip(),
        "original_title": str(src.get("original_title") or default_item["original_title"]).strip(),
        "year": src.get("year") or default_item["year"],
        "part_label": default_item["part_label"],
        "meta": default_item["meta"],
        "description": str(src.get("description") or default_item["description"]).strip()[:900],
        "poster": _safe_url(src.get("poster"), allow_relative=True) or KEVIN_PORTRAIT_IMG,
        "backdrop": _safe_url(src.get("backdrop"), allow_relative=True) or KEVIN_PORTRAIT_IMG,
        "film_url": default_item["film_url"],
        "source_only": bool(src.get("source_only")),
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


_CSS = """
  *, *::before, *::after { box-sizing: border-box; }
  html {
    scroll-behavior: smooth;
    background: #000000;
  }
  html, body {
    margin: 0;
    padding: 0;
    width: 100%;
    min-height: 100%;
    background: #000000;
    color: #ffffff;
    font-family: "Plus Jakarta Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    color-scheme: dark;
    overflow-x: hidden;
    -webkit-font-smoothing: antialiased;
    text-rendering: optimizeLegibility;
  }

  /* Falling snow + crystal snowflakes over pitch black */
  canvas#snowCanvas {
    position: fixed;
    inset: 0;
    z-index: 4;
    width: 100%;
    height: 100%;
    display: block;
    pointer-events: none;
  }

  /* Top scalloped Christmas garlands (no header/navbar) */
  .garland-top {
    position: fixed;
    top: 0;
    left: 0;
    right: 0;
    z-index: 20;
    height: 76px;
    pointer-events: none;
    overflow: hidden;
  }
  .garland-top svg {
    width: 100%;
    height: 100%;
    display: block;
  }
  .garland-wire {
    fill: none;
    stroke: rgba(255, 255, 255, 0.14);
    stroke-width: 1.5;
  }
  .bulb-cap {
    fill: #1b241d;
  }
  .bulb-halo {
    opacity: 0.45;
    transform-box: fill-box;
    transform-origin: center;
    animation: bulbTwinkle var(--tw-dur, 2.8s) ease-in-out infinite;
    animation-delay: var(--tw-delay, 0s);
  }
  .bulb-glass {
    transform-box: fill-box;
    transform-origin: center;
    animation: bulbPulse var(--tw-dur, 2.8s) ease-in-out infinite;
    animation-delay: var(--tw-delay, 0s);
  }
  .bulb-core {
    fill: #ffffff;
    opacity: 0.72;
  }

  @keyframes bulbTwinkle {
    0%, 100% { opacity: 0.22; transform: scale(0.92); }
    50% { opacity: 0.78; transform: scale(1.18); }
  }
  @keyframes bulbPulse {
    0%, 100% { filter: brightness(0.75); }
    50% { filter: brightness(1.38); }
  }

  /* Warm subtle holiday spotlight ambient on pure #000000 */
  .holiday-ambient {
    position: fixed;
    inset: 0;
    z-index: 1;
    pointer-events: none;
    background:
      radial-gradient(46% 40% at 72% 34%, rgba(217, 30, 42, 0.16) 0%, rgba(217, 30, 42, 0.04) 48%, rgba(0, 0, 0, 0) 100%),
      radial-gradient(38% 36% at 24% 26%, rgba(246, 206, 108, 0.07) 0%, rgba(0, 0, 0, 0) 100%);
  }

  .page-shell {
    position: relative;
    z-index: 2;
    width: 100%;
    max-width: 1180px;
    margin: 0 auto;
    padding: clamp(68px, 8vw, 104px) clamp(20px, 4vw, 48px) 56px;
  }

  /* Hero section — pure #000000 with Kevin McCallister portrait */
  .hero {
    display: grid;
    grid-template-columns: minmax(0, 1.15fr) minmax(260px, 400px);
    align-items: center;
    gap: clamp(28px, 5vw, 64px);
    min-height: calc(100svh - 140px);
    padding: 8px 0 clamp(36px, 6vw, 64px);
  }
  .hero-copy {
    min-width: 0;
  }
  .hero-kicker {
    margin: 0 0 14px;
    font-size: 13px;
    font-weight: 500;
    color: rgba(255, 224, 148, 0.86);
    letter-spacing: 0.015em;
  }
  .hero-title {
    margin: 0 0 16px;
    font-family: "Fraunces", Georgia, serif;
    font-weight: 700;
    font-size: clamp(2.85rem, 6.4vw, 5.2rem);
    line-height: 0.98;
    letter-spacing: -0.025em;
    color: #ffffff;
    text-wrap: balance;
  }
  .hero-desc {
    margin: 0 0 18px;
    max-width: 56ch;
    font-size: clamp(15px, 1.3vw, 17px);
    line-height: 1.62;
    color: rgba(255, 255, 255, 0.78);
  }
  .hero-meta {
    margin: 0 0 28px;
    font-size: 13px;
    line-height: 1.5;
    color: rgba(255, 255, 255, 0.56);
    letter-spacing: 0.01em;
  }
  .hero-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 18px;
  }
  .btn-watch {
    appearance: none;
    border: 0;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 10px;
    min-height: 46px;
    padding: 12px 26px;
    border-radius: 9999px;
    background: linear-gradient(180deg, #ef2b37 0%, #c91322 100%);
    color: #ffffff;
    font-family: inherit;
    font-size: 15px;
    font-weight: 700;
    box-shadow:
      0 14px 34px rgba(217, 30, 42, 0.42),
      inset 0 1px 0 rgba(255, 255, 255, 0.25);
    transition: transform 180ms cubic-bezier(0.16, 1, 0.3, 1), filter 180ms ease;
    -webkit-tap-highlight-color: transparent;
  }
  .btn-watch:hover {
    transform: translateY(-2px);
    filter: brightness(1.07);
  }
  .btn-watch:active {
    transform: translateY(0) scale(0.98);
  }
  .btn-watch:focus-visible,
  .link-parts:focus-visible,
  .part-btn:focus-visible,
  .mode-btn:focus-visible,
  .player-retry:focus-visible,
  .snow-toggle:focus-visible {
    outline: 2px solid #f7d67e;
    outline-offset: 3px;
  }
  .btn-watch svg {
    width: 14px;
    height: 14px;
    fill: currentColor;
    flex-shrink: 0;
  }
  .link-parts {
    color: rgba(255, 255, 255, 0.78);
    font-size: 14px;
    font-weight: 600;
    text-decoration: none;
    padding: 10px 4px;
    border-bottom: 1px solid rgba(255, 255, 255, 0.22);
    transition: color 160ms ease, border-color 160ms ease;
  }
  .link-parts:hover {
    color: #ffffff;
    border-color: #f7d67e;
  }

  /* Arched festive portrait showcase blending cleanly onto #000000 */
  .hero-portrait-wrap {
    position: relative;
    width: 100%;
    max-width: 390px;
    margin: 0 auto;
  }
  .hero-portrait-glow {
    position: absolute;
    inset: -14px;
    border-radius: 240px 240px 36px 36px;
    background: radial-gradient(68% 60% at 50% 42%, rgba(235, 36, 48, 0.34) 0%, rgba(247, 214, 126, 0.14) 55%, rgba(0, 0, 0, 0) 100%);
    filter: blur(22px);
    z-index: 0;
    pointer-events: none;
  }
  .hero-portrait-frame {
    position: relative;
    z-index: 1;
    overflow: hidden;
    border-radius: 220px 220px 24px 24px;
    border: 1px solid rgba(247, 214, 126, 0.26);
    background: #ffffff;
    aspect-ratio: 4 / 4.85;
    box-shadow: 0 28px 70px rgba(0, 0, 0, 0.9);
  }
  .hero-portrait-frame img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    object-position: center 18%;
    display: block;
  }
  .hero-portrait-fade {
    position: absolute;
    inset: 0;
    pointer-events: none;
    background:
      linear-gradient(to top, #000000 0%, rgba(0, 0, 0, 0.42) 16%, rgba(0, 0, 0, 0) 38%),
      radial-gradient(96% 92% at 50% 46%, rgba(0, 0, 0, 0) 64%, rgba(0, 0, 0, 0.36) 100%);
  }

  /* Subtle garland divider between Hero and Player */
  .garland-divider {
    width: 100%;
    height: 36px;
    margin: 8px 0 36px;
    opacity: 0.9;
  }
  .garland-divider svg {
    width: 100%;
    height: 100%;
    display: block;
  }

  /* Player Section */
  .player-section {
    padding: 12px 0 48px;
  }
  .player-top {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    justify-content: space-between;
    gap: 16px;
    margin-bottom: 18px;
  }
  .player-heading {
    margin: 0;
    font-family: "Fraunces", Georgia, serif;
    font-size: clamp(1.5rem, 2.8vw, 2.1rem);
    font-weight: 700;
    color: #ffffff;
    line-height: 1.15;
  }
  .player-sub {
    margin: 6px 0 0;
    font-size: 13.5px;
    color: rgba(255, 255, 255, 0.62);
  }

  /* Interactive Film Part Switcher (1 / 2 / 3) */
  .parts-tabs {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-bottom: 16px;
  }
  .part-btn {
    appearance: none;
    min-height: 40px;
    padding: 8px 16px;
    border-radius: 10px;
    border: 1px solid rgba(255, 255, 255, 0.14);
    background: #0a0a0a;
    color: rgba(255, 255, 255, 0.78);
    font-family: inherit;
    font-size: 13.5px;
    font-weight: 600;
    cursor: pointer;
    transition: background-color 150ms ease, border-color 150ms ease, color 150ms ease;
    -webkit-tap-highlight-color: transparent;
  }
  .part-btn:hover {
    color: #ffffff;
    border-color: rgba(255, 255, 255, 0.34);
  }
  .part-btn.active {
    background: #d91e2a;
    border-color: #d91e2a;
    color: #ffffff;
  }

  .player-toolbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 12px;
  }
  .player-now {
    font-size: 14px;
    font-weight: 600;
    color: rgba(255, 255, 255, 0.86);
  }
  .player-mode-group {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 3px;
    border-radius: 10px;
    background: #0d0d0d;
    border: 1px solid rgba(255, 255, 255, 0.12);
  }
  .player-mode-group[hidden] { display: none; }
  .mode-btn {
    appearance: none;
    border: 0;
    background: transparent;
    color: rgba(255, 255, 255, 0.72);
    font-family: inherit;
    font-size: 12.5px;
    font-weight: 700;
    min-height: 34px;
    padding: 6px 14px;
    border-radius: 7px;
    cursor: pointer;
    white-space: nowrap;
  }
  .mode-btn:hover { color: #ffffff; }
  .mode-btn.active {
    background: #d91e2a;
    color: #ffffff;
  }

  .player-stage {
    position: relative;
    width: 100%;
    aspect-ratio: 16 / 9;
    background: #050505;
    border-radius: 16px;
    overflow: hidden;
    border: 1px solid rgba(255, 255, 255, 0.12);
    box-shadow: 0 24px 64px rgba(0, 0, 0, 0.92);
  }
  .player-stage iframe,
  .player-stage ins,
  .player-stage video {
    width: 100%;
    height: 100%;
    border: 0;
    display: block;
    background: #000000;
  }
  .player-empty {
    position: relative;
    width: 100%;
    height: 100%;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    text-align: center;
    padding: 24px;
    background: #050505;
  }
  .player-empty-msg {
    font-size: 16px;
    font-weight: 700;
    color: #ffffff;
    margin-bottom: 6px;
  }
  .player-empty-sub {
    max-width: 44ch;
    font-size: 13.5px;
    color: rgba(255, 255, 255, 0.64);
    line-height: 1.5;
    margin-bottom: 14px;
  }
  .player-retry {
    appearance: none;
    border: 1px solid rgba(255, 255, 255, 0.22);
    background: rgba(255, 255, 255, 0.08);
    color: #ffffff;
    font-family: inherit;
    font-size: 13.5px;
    font-weight: 600;
    min-height: 40px;
    padding: 9px 18px;
    border-radius: 999px;
    cursor: pointer;
    text-decoration: none;
    display: inline-flex;
    align-items: center;
  }
  .player-retry:hover {
    background: rgba(255, 255, 255, 0.16);
  }

  /* Editorial Traps & Christmas Moments Section (clean spacing, hairline dividers, no clutter) */
  .moments-section {
    padding: 36px 0 44px;
    border-top: 1px solid rgba(255, 255, 255, 0.09);
  }
  .moments-heading {
    margin: 0 0 24px;
    font-family: "Fraunces", Georgia, serif;
    font-size: clamp(1.35rem, 2.2vw, 1.75rem);
    font-weight: 700;
    color: #ffffff;
  }
  .moments-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 28px;
  }
  .moment-item {
    padding-top: 14px;
    border-top: 1px solid rgba(247, 214, 126, 0.22);
  }
  .moment-num {
    margin: 0 0 6px;
    font-size: 12.5px;
    font-weight: 600;
    color: rgba(247, 214, 126, 0.85);
  }
  .moment-title {
    margin: 0 0 8px;
    font-size: 16.5px;
    font-weight: 700;
    color: #ffffff;
  }
  .moment-text {
    margin: 0;
    font-size: 14px;
    line-height: 1.55;
    color: rgba(255, 255, 255, 0.68);
  }

  /* Plain unboxed New Year 2027 line + minimal quiet footer */
  .ny27-greeting {
    margin: 8px 0 24px;
    font-size: 13.5px;
    line-height: 1.5;
    color: rgba(255, 246, 214, 0.78);
  }
  .ny27-greeting strong {
    color: #f5d76e;
    font-weight: 700;
  }
  .site-footer {
    padding-top: 24px;
    border-top: 1px solid rgba(255, 255, 255, 0.08);
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
    font-size: 13px;
    color: rgba(255, 255, 255, 0.48);
  }
  .footer-links {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 18px;
  }
  .footer-links a {
    color: rgba(255, 255, 255, 0.62);
    text-decoration: none;
  }
  .footer-links a:hover {
    color: #ffffff;
    text-decoration: underline;
  }
  .snow-toggle {
    appearance: none;
    border: 1px solid rgba(255, 255, 255, 0.14);
    background: transparent;
    color: rgba(255, 255, 255, 0.68);
    font-family: inherit;
    font-size: 12.5px;
    font-weight: 600;
    min-height: 36px;
    padding: 6px 14px;
    border-radius: 999px;
    cursor: pointer;
  }
  .snow-toggle:hover {
    color: #ffffff;
    border-color: rgba(255, 255, 255, 0.3);
  }

  body.fx-paused .garland-top,
  body.fx-paused canvas#snowCanvas {
    opacity: 0.25;
  }
  body.fx-paused .bulb-halo,
  body.fx-paused .bulb-glass {
    animation-play-state: paused;
  }

  @media (max-width: 860px) {
    .hero {
      grid-template-columns: 1fr;
      min-height: auto;
      gap: 30px;
      padding-top: 6px;
    }
    .hero-portrait-wrap {
      order: -1;
      max-width: 300px;
    }
    .moments-grid {
      grid-template-columns: 1fr;
      gap: 20px;
    }
  }

  @media (prefers-reduced-motion: reduce) {
    html { scroll-behavior: auto; }
    .bulb-halo, .bulb-glass { animation: none !important; }
  }
"""


def _build_garland_bulbs_svg() -> str:
    # Two graceful catenary wire curves across a 1440px wide viewBox
    # Bulbs hang naturally along y(t) of the scalloped wire
    colors = [
        ("#ffcf56", "#ffe9a6"),  # warm amber
        ("#ef233c", "#ff758a"),  # holiday crimson
        ("#2ec46a", "#8ff0b3"),  # pine green
        ("#4ea8ff", "#a8d5ff"),  # winter blue
        ("#ff9f43", "#ffd09e"),  # tangerine gold
    ]
    # Sample points along three scalloped spans [0..480], [480..960], [960..1440]
    bulbs: list[str] = []
    idx = 0
    for seg in range(3):
        x0 = seg * 480.0
        x2 = (seg + 1) * 480.0
        cx = (x0 + x2) * 0.5
        for step in range(1, 8):
            t = step / 8.0
            mt = 1.0 - t
            # Quadratic Bezier: P0=(x0, 10), P1=(cx, 54), P2=(x2, 10)
            x = (mt * mt) * x0 + 2.0 * mt * t * cx + (t * t) * x2
            y = (mt * mt) * 10.0 + 2.0 * mt * t * 54.0 + (t * t) * 10.0
            col, glow = colors[idx % len(colors)]
            dur = 2.1 + (idx % 5) * 0.42
            delay = -((idx * 0.37) % 3.0)
            bulbs.append(
                f'<g style="--tw-dur:{dur:.2f}s;--tw-delay:{delay:.2f}s">'
                f'<circle class="bulb-halo" cx="{x:.1f}" cy="{y + 11:.1f}" r="12.5" fill="{glow}" filter="url(#bulbBlur)"/>'
                f'<rect class="bulb-cap" x="{x - 2.3:.1f}" y="{y - 0.5:.1f}" width="4.6" height="4.2" rx="1"/>'
                f'<ellipse class="bulb-glass" cx="{x:.1f}" cy="{y + 9.2:.1f}" rx="4.2" ry="6.2" fill="{col}"/>'
                f'<circle class="bulb-core" cx="{x - 1.1:.1f}" cy="{y + 7.2:.1f}" r="1.2"/>'
                f"</g>"
            )
            idx += 1
    return "\n    ".join(bulbs)


def _build_inline_garland_svg() -> str:
    colors = ["#ffcf56", "#ef233c", "#2ec46a", "#4ea8ff"]
    bulbs: list[str] = []
    idx = 0
    for seg in range(2):
        x0 = seg * 600.0
        x2 = (seg + 1) * 600.0
        cx = (x0 + x2) * 0.5
        for step in range(1, 9):
            t = step / 9.0
            mt = 1.0 - t
            x = (mt * mt) * x0 + 2.0 * mt * t * cx + (t * t) * x2
            y = (mt * mt) * 6.0 + 2.0 * mt * t * 28.0 + (t * t) * 6.0
            col = colors[idx % len(colors)]
            dur = 2.2 + (idx % 4) * 0.45
            delay = -((idx * 0.41) % 2.6)
            bulbs.append(
                f'<g style="--tw-dur:{dur:.2f}s;--tw-delay:{delay:.2f}s">'
                f'<circle class="bulb-halo" cx="{x:.1f}" cy="{y + 7:.1f}" r="8" fill="{col}" filter="url(#miniGlow)"/>'
                f'<ellipse class="bulb-glass" cx="{x:.1f}" cy="{y + 6.5:.1f}" rx="3.1" ry="4.6" fill="{col}"/>'
                f"</g>"
            )
            idx += 1
    return "\n    ".join(bulbs)


_JS = r"""
(function () {
  "use strict";

  function $(id) { return document.getElementById(id); }
  function el(tag, cls, txt) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (txt !== undefined && txt !== null) node.textContent = String(txt);
    return node;
  }
  function safeUrl(raw, allowRel) {
    var s = String(raw || "").trim();
    if (!s || s.length > 2048) return "";
    if (allowRel && s.charAt(0) === "/" && s.charAt(1) !== "/") return s;
    try {
      var u = new URL(s, window.location.origin);
      if (u.protocol === "http:" || u.protocol === "https:") return allowRel ? s : u.href;
    } catch (e) {}
    return "";
  }

  /* ── Smooth Snowflakes & Soft Snow Canvas over #000000 ──────────── */
  var snowState = { active: true, raf: 0 };
  (function initSnowfall() {
    var canvas = $("snowCanvas");
    if (!canvas) return;
    var ctx = canvas.getContext("2d");
    if (!ctx) return;

    var reduceMotion = Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var vw = window.innerWidth || 1280;
    var vh = window.innerHeight || 800;

    function resize() {
      vw = window.innerWidth || 1280;
      vh = window.innerHeight || 800;
      canvas.width = Math.floor(vw * dpr);
      canvas.height = Math.floor(vh * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    resize();
    window.addEventListener("resize", resize);

    var flakeCount = vw >= 768 ? 88 : 48;
    var flakes = [];
    for (var i = 0; i < flakeCount; i++) {
      var isCrystal = i % 4 === 0;
      flakes.push({
        x: Math.random() * vw,
        y: Math.random() * vh,
        r: isCrystal ? (3.2 + Math.random() * 3.4) : (1.1 + Math.random() * 2.4),
        vy: isCrystal ? (0.45 + Math.random() * 0.7) : (0.55 + Math.random() * 1.15),
        vx: (Math.random() - 0.5) * 0.35,
        phase: Math.random() * Math.PI * 2,
        freq: 0.0008 + Math.random() * 0.0012,
        rot: Math.random() * Math.PI * 2,
        vr: (Math.random() - 0.5) * 0.012,
        alpha: isCrystal ? (0.36 + Math.random() * 0.36) : (0.28 + Math.random() * 0.5),
        crystal: isCrystal
      });
    }

    function drawCrystal(x, y, radius, rot, alpha) {
      ctx.save();
      ctx.translate(x, y);
      ctx.rotate(rot);
      ctx.strokeStyle = "rgba(255, 255, 255, " + alpha.toFixed(3) + ")";
      ctx.lineWidth = 1;
      ctx.lineCap = "round";
      for (var arm = 0; arm < 3; arm++) {
        ctx.save();
        ctx.rotate((arm * Math.PI) / 3);
        ctx.beginPath();
        ctx.moveTo(-radius, 0);
        ctx.lineTo(radius, 0);
        ctx.stroke();
        // Tiny side branches
        var bx = radius * 0.55;
        var bl = radius * 0.28;
        ctx.beginPath();
        ctx.moveTo(bx, 0);
        ctx.lineTo(bx + bl * 0.5, -bl * 0.85);
        ctx.moveTo(bx, 0);
        ctx.lineTo(bx + bl * 0.5, bl * 0.85);
        ctx.moveTo(-bx, 0);
        ctx.lineTo(-bx - bl * 0.5, -bl * 0.85);
        ctx.moveTo(-bx, 0);
        ctx.lineTo(-bx - bl * 0.5, bl * 0.85);
        ctx.stroke();
        ctx.restore();
      }
      ctx.restore();
    }

    function drawFrame(nowTs) {
      ctx.clearRect(0, 0, vw, vh);
      for (var i = 0; i < flakes.length; i++) {
        var f = flakes[i];
        if (!reduceMotion && snowState.active) {
          f.y += f.vy;
          f.x += f.vx + Math.sin(f.phase + nowTs * f.freq) * 0.36;
          f.rot += f.vr;
          if (f.y > vh + 16) {
            f.y = -14;
            f.x = Math.random() * vw;
          }
          if (f.x > vw + 16) f.x = -12;
          if (f.x < -16) f.x = vw + 12;
        }
        if (f.crystal) {
          drawCrystal(f.x, f.y, f.r, f.rot, snowState.active ? f.alpha : f.alpha * 0.35);
        } else {
          ctx.fillStyle = "rgba(255, 255, 255, " + (snowState.active ? f.alpha : f.alpha * 0.35).toFixed(3) + ")";
          ctx.beginPath();
          ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
          ctx.fill();
        }
      }
      if (!reduceMotion) {
        snowState.raf = requestAnimationFrame(drawFrame);
      }
    }
    drawFrame(performance.now());
  })();

  var snowToggle = $("snowToggleBtn");
  if (snowToggle) {
    snowToggle.addEventListener("click", function () {
      snowState.active = !snowState.active;
      document.body.classList.toggle("fx-paused", !snowState.active);
      snowToggle.textContent = snowState.active ? "Снег и гирлянда: вкл" : "Снег и гирлянда: пауза";
      snowToggle.setAttribute("aria-pressed", snowState.active ? "true" : "false");
    });
  }

  /* ── Inline Home Alone 1–3 Movie Player ────────────────────────── */
  var items = Array.isArray(window.__HOME_ALONE_ITEMS__) ? window.__HOME_ALONE_ITEMS__ : [];
  var state = {
    index: 0,
    mode: "p2",
    kpInst: null,
    hlsInst: null,
    sdkState: "idle",
    sdkCbs: [],
    p2MountedKey: ""
  };

  function currentItem() {
    return items[state.index] || items[0] || null;
  }

  function getP1Url(it) {
    if (!it || it.source_only || !Array.isArray(it.seasons) || !it.seasons.length) return "";
    var s0 = it.seasons[0];
    var eps = s0 && Array.isArray(s0.episodes) ? s0.episodes : [];
    return safeUrl(eps[0] && eps[0].url, true);
  }

  function hasAltPlayer(it) {
    var a = it && it.alt_player;
    return Boolean(a && (a.iframe_url || (a.publisher_id && (a.embed_type || a.data_type) && (a.embed_id || a.data_id))));
  }

  function cleanStage() {
    if (state.kpInst && typeof state.kpInst.destroy === "function") {
      try { state.kpInst.destroy(); } catch (e) {}
    }
    state.kpInst = null;
    if (state.hlsInst && typeof state.hlsInst.destroy === "function") {
      try { state.hlsInst.destroy(); } catch (e) {}
    }
    state.hlsInst = null;
    state.p2MountedKey = "";
    var st = $("playerStage");
    if (st) st.innerHTML = "";
  }

  function showStageEmpty(title, subtitle, filmUrl) {
    cleanStage();
    var box = el("div", "player-empty");
    box.appendChild(el("div", "player-empty-msg", title));
    if (subtitle) box.appendChild(el("div", "player-empty-sub", subtitle));
    if (filmUrl) {
      var a = el("a", "player-retry", "Открыть страницу фильма");
      a.href = filmUrl;
      box.appendChild(a);
    }
    $("playerStage").appendChild(box);
  }

  function getSdk() { return window.RendexSDK || window.rendexSDK || null; }
  function flushSdk(ok) {
    var list = state.sdkCbs.slice();
    state.sdkCbs = [];
    for (var i = 0; i < list.length; i++) { try { list[i](ok); } catch (e) {} }
  }
  function loadSdk(cb) {
    if (getSdk()) return cb(true);
    state.sdkCbs.push(cb);
    if (state.sdkState === "loading") return;
    state.sdkState = "loading";
    var urls = [
      "https://graphicslab.io/sdk/v2/rendex-sdk.min.js",
      "https://alt.graphicslab.io/sdk/v2/rendex-sdk.min.js"
    ];
    var i = 0;
    function next() {
      if (getSdk()) { state.sdkState = "ready"; flushSdk(true); return; }
      if (i >= urls.length) { state.sdkState = "failed"; flushSdk(false); return; }
      var sc = document.createElement("script");
      sc.src = urls[i++];
      sc.async = true;
      sc.onload = function () { state.sdkState = getSdk() ? "ready" : "failed"; flushSdk(Boolean(getSdk())); };
      sc.onerror = next;
      document.head.appendChild(sc);
    }
    next();
  }
  function loadHls(cb) {
    if (window.Hls) return cb();
    var sc = document.createElement("script");
    sc.src = "https://cdn.jsdelivr.net/npm/hls.min.js@1/dist/hls.min.js";
    sc.onload = cb;
    document.head.appendChild(sc);
  }

  function mountP1(autoPlay) {
    var it = currentItem();
    var url = getP1Url(it);
    if (!url) {
      if (it && (hasAltPlayer(it) || it.kp_id || it.imdb_id)) {
        state.mode = "p2";
        updateUI();
        mountP2(false);
        return;
      }
      showStageEmpty("Видео скоро появится", "Выберите другую часть фильма или попробуйте позже.", it && it.film_url);
      return;
    }
    cleanStage();
    var poster = (it && safeUrl(it.backdrop || it.poster, true)) || "";
    var title = (it && it.title) || "Один дома";
    if (window.KinoPlayer && typeof window.KinoPlayer.mount === "function") {
      state.kpInst = window.KinoPlayer.mount($("playerStage"), {
        src: url,
        title: title,
        poster: poster,
        accent: "#d91e2a",
        autoplay: Boolean(autoPlay)
      });
      return;
    }
    var v = document.createElement("video");
    v.controls = true;
    v.playsInline = true;
    v.preload = "metadata";
    v.poster = poster;
    $("playerStage").appendChild(v);
    if (/\.m3u8($|\?)/i.test(url) && !v.canPlayType("application/vnd.apple.mpegurl")) {
      loadHls(function () {
        if (window.Hls && window.Hls.isSupported()) {
          state.hlsInst = new window.Hls();
          state.hlsInst.loadSource(url);
          state.hlsInst.attachMedia(v);
        } else v.src = url;
      });
    } else v.src = url;
  }

  function mountP2(afterResolve) {
    var it = currentItem();
    if (!it) return;
    var a = it.alt_player;
    var hasExact = Boolean(a && (a.iframe_url || (a.publisher_id && (a.embed_type || a.data_type) && (a.embed_id || a.data_id))));
    if (!hasExact && !afterResolve && (it.kp_id || it.imdb_id)) {
      showStageEmpty("Загрузка плеера…", "", "");
      var q = new URLSearchParams();
      if (it.kp_id) q.set("kp_id", String(it.kp_id));
      if (it.imdb_id) q.set("imdb_id", String(it.imdb_id));
      fetch("/api/ext/resolve?" + q.toString())
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) {
          if (d && d.found && d.alt_player) it.alt_player = d.alt_player;
          if (currentItem() === it && state.mode === "p2") mountP2(true);
        })
        .catch(function () {
          if (currentItem() === it && state.mode === "p2") mountP2(true);
        });
      return;
    }
    if (!a) {
      if (getP1Url(it)) {
        state.mode = "p1";
        updateUI();
        mountP1(false);
        return;
      }
      showStageEmpty(
        "Фильм «" + it.title + "» доступен на ikino.plus",
        "На основном сервере Kino+ плеер подключается автоматически.",
        it.film_url
      );
      return;
    }

    var ifrUrl = safeUrl(a.iframe_url);
    var dt = a.embed_type || a.data_type || "";
    var di = a.embed_id || a.data_id || "";
    var pubId = String(a.publisher_id || "").replace(/\D/g, "");
    var hasIns = Boolean(pubId && dt && di);
    var useIfr = Boolean(ifrUrl) && !hasIns;
    var nextKey = useIfr ? ("ifr|" + ifrUrl) : ("ins|" + pubId + "|" + dt + "|" + di);
    if (state.p2MountedKey === nextKey && $("playerStage").querySelector("iframe,ins")) return;

    cleanStage();
    state.p2MountedKey = nextKey;
    if (useIfr) {
      var f = document.createElement("iframe");
      f.src = ifrUrl;
      f.setAttribute("allow", "autoplay; fullscreen; encrypted-media; picture-in-picture");
      f.setAttribute("allowfullscreen", "true");
      f.setAttribute("referrerpolicy", "strict-origin-when-cross-origin");
      $("playerStage").appendChild(f);
      return;
    }
    var ins = document.createElement("ins");
    ins.setAttribute("data-publisher-id", pubId);
    ins.setAttribute("data-type", dt);
    ins.setAttribute("data-id", di);
    ins.setAttribute("data-design", "5");
    ins.setAttribute("data-color1", "#d91e2a");
    ins.setAttribute("data-width", "100%");
    ins.setAttribute("data-height", "100%");
    ins.setAttribute("data-poster", safeUrl(it.backdrop || it.poster, true));
    $("playerStage").appendChild(ins);

    loadSdk(function (ok) {
      if (state.mode !== "p2" || state.p2MountedKey !== nextKey) return;
      if (!ok) {
        showStageEmpty("Не удалось загрузить плеер", "Попробуйте переключить на Плеер 1 или отключить блокировщик рекламы.", it.film_url);
        return;
      }
      var sdk = getSdk();
      if (sdk) { try { sdk.init(); } catch (e) {} }
    });
  }

  function mountCurrent(autoPlay) {
    var it = currentItem();
    if (!it) return;
    if (state.mode === "p2") mountP2(false);
    else mountP1(autoPlay);
  }

  function updateUI() {
    var it = currentItem();
    var btns = document.querySelectorAll(".part-btn");
    for (var i = 0; i < btns.length; i++) {
      var isAct = i === state.index;
      btns[i].classList.toggle("active", isAct);
      btns[i].setAttribute("aria-selected", isAct ? "true" : "false");
    }
    if (it) {
      $("playerNow").textContent = it.title + (it.year ? (" (" + it.year + ")") : "");
      $("playerSub").textContent = it.meta || "";
    }
    var hasP1 = Boolean(getP1Url(it));
    var hasP2 = Boolean(it && (hasAltPlayer(it) || it.kp_id || it.imdb_id));
    var sw = $("modeSwitch");
    if (hasP1 && hasP2) {
      sw.hidden = false;
      $("modeP1Btn").classList.toggle("active", state.mode === "p1");
      $("modeP2Btn").classList.toggle("active", state.mode === "p2");
      $("modeP1Btn").setAttribute("aria-selected", state.mode === "p1" ? "true" : "false");
      $("modeP2Btn").setAttribute("aria-selected", state.mode === "p2" ? "true" : "false");
    } else {
      sw.hidden = true;
    }
  }

  var tabsEl = $("partsTabs");
  if (tabsEl && items.length) {
    items.forEach(function (it, idx) {
      var btn = el("button", "part-btn" + (idx === 0 ? " active" : ""), it.part_label || it.title);
      btn.type = "button";
      btn.setAttribute("role", "tab");
      btn.setAttribute("aria-selected", idx === 0 ? "true" : "false");
      btn.addEventListener("click", function () {
        if (state.index === idx) return;
        state.index = idx;
        state.mode = (hasAltPlayer(it) || it.kp_id || it.imdb_id) ? "p2" : "p1";
        updateUI();
        mountCurrent(false);
      });
      tabsEl.appendChild(btn);
    });
  }

  $("modeP1Btn").addEventListener("click", function () {
    if (state.mode === "p1") return;
    state.mode = "p1";
    updateUI();
    mountP1(false);
  });
  $("modeP2Btn").addEventListener("click", function () {
    if (state.mode === "p2") return;
    state.mode = "p2";
    updateUI();
    mountP2(false);
  });

  $("watchHeroBtn").addEventListener("click", function () {
    var sec = $("player");
    if (sec) sec.scrollIntoView({ behavior: "smooth", block: "start" });
    if (state.mode === "p1") mountP1(true);
    else mountP2(false);
  });

  /* Hydrate live stream/alt_player links from server catalog if available */
  (function hydrateFromCatalog() {
    var initial = currentItem();
    if (initial) {
      state.mode = (hasAltPlayer(initial) || initial.kp_id || initial.imdb_id) ? "p2" : "p1";
      updateUI();
      mountCurrent(false);
    }
    fetch("/api/miniapp/catalog", { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data) return;
        var list = Array.isArray(data) ? data : (Array.isArray(data.items) ? data.items : []);
        if (!list.length) return;
        var changed = false;
        for (var i = 0; i < items.length; i++) {
          var target = items[i];
          var match = list.find(function (cand) {
            if (!cand) return false;
            if (target.bot_id && cand.bot_id === target.bot_id) return true;
            if (target.kp_id && Number(cand.kp_id || 0) === Number(target.kp_id)) return true;
            if (target.imdb_id && String(cand.imdb_id || "") === target.imdb_id) return true;
            return false;
          });
          if (match) {
            if (Array.isArray(match.seasons) && match.seasons.length && !target.seasons.length) {
              target.seasons = match.seasons;
              changed = true;
            }
            if (match.alt_player && !target.alt_player) {
              target.alt_player = match.alt_player;
              changed = true;
            }
          }
        }
        if (changed) {
          updateUI();
          if (state.mode === "p1") mountP1(false);
        }
      })
      .catch(function () {});
  })();
})();
"""


def render_home_alone_site_html(
    *,
    base_url: str = "https://ikino.plus",
    initial_items: list[dict[str, Any]] | None = None,
) -> str:
    clean_base = base_url.rstrip("/")
    canonical = html.escape(f"{clean_base}/home-alone" if clean_base else "/home-alone", quote=True)

    live_by_kp: dict[int, dict[str, Any]] = {}
    live_by_bot: dict[str, dict[str, Any]] = {}
    live_by_imdb: dict[str, dict[str, Any]] = {}
    for it in (initial_items or []):
        if not isinstance(it, dict):
            continue
        bid = str(it.get("bot_id") or "").strip()
        if bid:
            live_by_bot[bid] = it
        try:
            kp = int(it.get("kp_id") or 0)
            if kp > 0:
                live_by_kp[kp] = it
        except Exception:
            pass
        imdb = str(it.get("imdb_id") or "").strip()
        if imdb:
            live_by_imdb[imdb] = it

    seeded_movies: list[dict[str, Any]] = []
    for d in DEFAULT_HOME_ALONE_ITEMS:
        match = (
            live_by_bot.get(str(d["bot_id"]))
            or (live_by_kp.get(int(d["kp_id"])) if d.get("kp_id") else None)
            or (live_by_imdb.get(str(d["imdb_id"])) if d.get("imdb_id") else None)
        )
        seeded_movies.append(_compact_movie_item(d, match))

    seed_json = _safe_json_for_script(seeded_movies)
    garland_top_bulbs = _build_garland_bulbs_svg()
    garland_inline_bulbs = _build_inline_garland_svg()

    return f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover" />
<meta name="theme-color" content="#000000" />
<link rel="icon" type="image/svg+xml" href="/icon.svg" />
<link rel="icon" type="image/png" sizes="32x32" href="/favicon-32x32.png" />
<link rel="shortcut icon" href="/favicon.ico" />
<link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png" />
<link rel="canonical" href="{canonical}" />
<title>Один дома (1990) — смотреть онлайн · Kino+</title>
<meta name="description" content="Один дома (1990, 1992, 1997) смотреть онлайн в тёмном рождественском оформлении на Kino+." />
<meta property="og:type" content="video.movie" />
<meta property="og:title" content="Один дома — смотреть онлайн · Kino+" />
<meta property="og:description" content="Праздничная страница фильма «Один дома» на абсолютно чёрном фоне со снегом, гирляндами и плеером." />
<meta property="og:image" content="{KEVIN_PORTRAIT_IMG}" />
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600;9..144,700&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap" rel="stylesheet" />
<link rel="stylesheet" href="/assets/kino_player.css" />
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

<div class="holiday-ambient" aria-hidden="true"></div>
<canvas id="snowCanvas" aria-hidden="true"></canvas>

<!-- Top Christmas String Garland (no navbar/header) -->
<div class="garland-top" aria-hidden="true">
  <svg viewBox="0 0 1440 76" preserveAspectRatio="none" xmlns="http://www.w3.org/2000/svg">
    <defs>
      <filter id="bulbBlur" x="-120%" y="-120%" width="340%" height="340%">
        <feGaussianBlur stdDeviation="4.5" />
      </filter>
    </defs>
    <path class="garland-wire" d="M0,10 Q240,54 480,10 Q720,54 960,10 Q1200,54 1440,10" />
    {garland_top_bulbs}
  </svg>
</div>

<main class="page-shell">
  <section class="hero" aria-label="Один дома">
    <div class="hero-copy">
      <p class="hero-kicker">Крис Коламбус · 1990 · Рождественская классика</p>
      <h1 class="hero-title">Один дома</h1>
      <p class="hero-desc">
        Кевин Маккалистер остаётся один в большом доме, пока вся семья улетает в Париж. Впереди — пицца с сыром, огни гирлянд, хитрые ловушки для грабителей и самое тёплое Рождество.
      </p>
      <p class="hero-meta">США · Комедия, семейный · 103 мин · КП 8.3 · IMDb 7.7</p>
      <div class="hero-actions">
        <button type="button" class="btn-watch" id="watchHeroBtn">
          <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3.5 2.2L13.5 8L3.5 13.8V2.2Z"/></svg>
          <span>Смотреть фильм</span>
        </button>
        <a class="link-parts" href="#player">Выбрать часть (1–3)</a>
      </div>
    </div>

    <div class="hero-portrait-wrap">
      <div class="hero-portrait-glow" aria-hidden="true"></div>
      <div class="hero-portrait-frame">
        <img
          src="{KEVIN_PORTRAIT_IMG}"
          alt="Кевин Маккалистер — Один дома"
          decoding="async"
          fetchpriority="high"
        />
        <div class="hero-portrait-fade" aria-hidden="true"></div>
      </div>
    </div>
  </section>

  <div class="garland-divider" aria-hidden="true">
    <svg viewBox="0 0 1200 36" preserveAspectRatio="none" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <filter id="miniGlow" x="-140%" y="-140%" width="380%" height="380%">
          <feGaussianBlur stdDeviation="3.2" />
        </filter>
      </defs>
      <path class="garland-wire" d="M0,6 Q300,28 600,6 Q900,28 1200,6" />
      {garland_inline_bulbs}
    </svg>
  </div>

  <section class="player-section" id="player" aria-label="Плеер Один дома">
    <div class="player-top">
      <div>
        <h2 class="player-heading">Смотреть онлайн</h2>
        <p class="player-sub" id="playerSub">США · Комедия, семейный</p>
      </div>
      <div class="player-mode-group" id="modeSwitch" hidden role="tablist" aria-label="Выбор плеера">
        <button type="button" class="mode-btn active" id="modeP2Btn" role="tab" aria-selected="true">Плеер 2</button>
        <button type="button" class="mode-btn" id="modeP1Btn" role="tab" aria-selected="false">Плеер 1</button>
      </div>
    </div>

    <div class="parts-tabs" id="partsTabs" role="tablist" aria-label="Выбор части фильма"></div>

    <div class="player-toolbar">
      <div class="player-now" id="playerNow">Один дома (1990)</div>
    </div>

    <div class="player-stage" id="playerStage">
      <div class="player-empty">
        <div class="player-empty-msg">Загрузка плеера…</div>
      </div>
    </div>
  </section>

  <section class="moments-section" aria-label="Оборона дома и факты">
    <h2 class="moments-heading">Три причины пересмотреть на праздниках</h2>
    <div class="moments-grid">
      <article class="moment-item">
        <p class="moment-num">01 · Музыка Джона Уильямса</p>
        <h3 class="moment-title">Саундтрек настоящего Рождества</h3>
        <p class="moment-text">Композиция «Somewhere in My Memory» сразу задаёт то самое зимнее настроение с первых минут фильма.</p>
      </article>
      <article class="moment-item">
        <p class="moment-num">02 · План защиты особняка</p>
        <h3 class="moment-title">Изобретательные ловушки Кевина</h3>
        <p class="moment-text">Раскалённая дверная ручка, банки с краской на верёвке, скользкие ступеньки и ёлочные шары у окна.</p>
      </article>
      <article class="moment-item">
        <p class="moment-num">03 · Семейная история</p>
        <h3 class="moment-title">Чудо сочельника</h3>
        <p class="moment-text">За комедией и хаосом скрывается тёплая история о доме, семье и старом соседе Марли, вернувшемся к близким.</p>
      </article>
    </div>
  </section>

  <p class="ny27-greeting"><strong>С Новым 2027 годом!</strong> Пусть новый год принесёт яркие премьеры и уютные вечера.</p>

  <footer class="site-footer">
    <div class="footer-links">
      <span>© 2026–2027 Kino+</span>
      <a href="/">Каталог</a>
      <a href="/new">Kino+ New</a>
      <span>Поддержка, сотрудничество и реклама: <a href="mailto:cooperation@corpkn.com">cooperation@corpkn.com</a></span>
    </div>
    <button type="button" class="snow-toggle" id="snowToggleBtn" aria-pressed="true">Снег и гирлянда: вкл</button>
  </footer>
</main>

<script src="/assets/kino_player.js"></script>
<script>
window.__HOME_ALONE_ITEMS__ = {seed_json};
{_JS}
</script>
</body>
</html>"""
