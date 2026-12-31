/* Kino+ Custom HTML5 / HLS Video Player (Player 1: Anime & Own Videos) */
(function () {
  "use strict";

  var PLAY_ICON_WHITE = "/assets/kino_play_white.png";
  var HLS_CDN = "https://cdn.jsdelivr.net/npm/hls.js@1.5.17/dist/hls.min.js";
  var SPEEDS = [0.5, 0.75, 1, 1.25, 1.5, 2];

  var _cssLoaded = false;
  function ensureCss() {
    if (_cssLoaded || document.getElementById("kino-player-css")) {
      _cssLoaded = true;
      return;
    }
    _cssLoaded = true;
    var link = document.createElement("link");
    link.id = "kino-player-css";
    link.rel = "stylesheet";
    link.href = "/assets/kino_player.css";
    document.head.appendChild(link);
  }

  var _hlsLoading = false;
  var _hlsWaiters = [];
  function ensureHls(cb) {
    if (window.Hls) return cb(window.Hls);
    _hlsWaiters.push(cb);
    if (_hlsLoading) return;
    _hlsLoading = true;
    var s = document.createElement("script");
    s.src = HLS_CDN;
    s.async = true;
    s.onload = function () {
      _hlsLoading = false;
      var list = _hlsWaiters.splice(0);
      list.forEach(function (fn) { try { fn(window.Hls || null); } catch (e) {} });
    };
    s.onerror = function () {
      _hlsLoading = false;
      var list = _hlsWaiters.splice(0);
      list.forEach(function (fn) { try { fn(null); } catch (e) {} });
    };
    document.head.appendChild(s);
  }

  function safeUrl(raw, allowRel) {
    var s = String(raw || "").trim();
    if (!s) return "";
    if (/^https?:\/\//i.test(s)) return s;
    if (allowRel && s.charAt(0) === "/" && s.charAt(1) !== "/") return s;
    return "";
  }

  function isHlsUrl(url) {
    return /\.m3u8(?:[?#]|$)/i.test(String(url || ""));
  }

  function fmtTime(sec) {
    var n = Math.floor(Number(sec) || 0);
    if (n < 0 || !isFinite(n)) n = 0;
    var h = Math.floor(n / 3600);
    var m = Math.floor((n % 3600) / 60);
    var s = n % 60;
    var mm = m < 10 ? "0" + m : String(m);
    var ss = s < 10 ? "0" + s : String(s);
    return h > 0 ? (h + ":" + mm + ":" + ss) : (mm + ":" + ss);
  }

  function makeSvg(paths, viewBox) {
    var ns = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", viewBox || "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    paths.forEach(function (p) {
      var node = document.createElementNS(ns, p.tag || "path");
      Object.keys(p).forEach(function (k) {
        if (k !== "tag") node.setAttribute(k, p[k]);
      });
      svg.appendChild(node);
    });
    return svg;
  }

  var ICONS = {
    pause: function () {
      return makeSvg([
        { tag: "rect", x: "6", y: "5", width: "4.2", height: "14", rx: "1.2", fill: "currentColor", stroke: "none" },
        { tag: "rect", x: "13.8", y: "5", width: "4.2", height: "14", rx: "1.2", fill: "currentColor", stroke: "none" }
      ]);
    },
    back10: function () {
      return makeSvg([
        { d: "M11 19l-7-7 7-7" },
        { d: "M19 19l-7-7 7-7" }
      ]);
    },
    fwd10: function () {
      return makeSvg([
        { d: "M13 5l7 7-7 7" },
        { d: "M5 5l7 7-7 7" }
      ]);
    },
    volHigh: function () {
      return makeSvg([
        { d: "M11 5L6 9H3v6h3l5 4V5z", fill: "currentColor", stroke: "none" },
        { d: "M15.5 8.5a5 5 0 0 1 0 7" },
        { d: "M18.8 5.2a9.5 9.5 0 0 1 0 13.6" }
      ]);
    },
    volMute: function () {
      return makeSvg([
        { d: "M11 5L6 9H3v6h3l5 4V5z", fill: "currentColor", stroke: "none" },
        { d: "M22 9l-6 6" },
        { d: "M16 9l6 6" }
      ]);
    },
    gear: function () {
      return makeSvg([
        { tag: "circle", cx: "12", cy: "12", r: "3" },
        { d: "M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.01a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51h.01a1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.01a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" }
      ]);
    },
    pip: function () {
      return makeSvg([
        { tag: "rect", x: "3", y: "5", width: "18", height: "14", rx: "2" },
        { tag: "rect", x: "11.5", y: "11", width: "7", height: "5.5", rx: "1", fill: "currentColor", stroke: "none" }
      ]);
    },
    zoom: function () {
      return makeSvg([
        { d: "M4 9V5a1 1 0 0 1 1-1h4" },
        { d: "M20 9V5a1 1 0 0 0-1-1h-4" },
        { d: "M4 15v4a1 1 0 0 0 1 1h4" },
        { d: "M20 15v4a1 1 0 0 1-1 1h-4" }
      ]);
    },
    fsEnter: function () {
      return makeSvg([
        { d: "M8 3H5a2 2 0 0 0-2 2v3" },
        { d: "M16 3h3a2 2 0 0 1 2 2v3" },
        { d: "M8 21H5a2 2 0 0 1-2-2v-3" },
        { d: "M16 21h3a2 2 0 0 0 2-2v-3" }
      ]);
    },
    fsExit: function () {
      return makeSvg([
        { d: "M8 3v3a2 2 0 0 1-2 2H3" },
        { d: "M16 3v3a2 2 0 0 0 2 2h3" },
        { d: "M8 21v-3a2 2 0 0 0-2-2H3" },
        { d: "M16 21v-3a2 2 0 0 1 2-2h3" }
      ]);
    }
  };

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function mount(container, opts) {
    if (!container) return null;
    ensureCss();
    opts = opts || {};

    var root = el("div", "kp-root kp-paused-init");
    root.tabIndex = 0;
    if (opts.accent && /^#[0-9a-fA-F]{3,8}$/.test(String(opts.accent))) {
      root.style.setProperty("--kp-accent", String(opts.accent));
    }

    var video = document.createElement("video");
    video.className = "kp-video";
    video.controls = false;
    video.playsInline = true;
    video.setAttribute("webkit-playsinline", "");
    video.setAttribute("x5-playsinline", "true");
    video.setAttribute("x5-video-player-type", "h5-page");
    video.setAttribute("x5-video-player-fullscreen", "true");
    video.preload = opts.preload || "metadata";
    if (opts.noDownload) {
      video.setAttribute("controlsList", "nodownload");
      video.addEventListener("contextmenu", function (e) { e.preventDefault(); });
    }
    var posterUrl = safeUrl(opts.poster, true);
    if (posterUrl) video.poster = posterUrl;
    root.appendChild(video);

    /* Top bar */
    var topBar = el("div", "kp-top");
    var titleEl = el("div", "kp-title", opts.title || "");
    var topRight = el("div", "kp-top-right");
    var qBadge = el("span", "kp-top-badge");
    qBadge.style.display = "none";
    topRight.appendChild(qBadge);
    if (Array.isArray(opts.topExtras)) {
      opts.topExtras.forEach(function (node) {
        if (node) topRight.appendChild(node);
      });
    }
    topBar.appendChild(titleEl);
    topBar.appendChild(topRight);
    root.appendChild(topBar);

    /* Center play button (user's scribble art) */
    var centerBtn = el("button", "kp-center-btn");
    centerBtn.type = "button";
    centerBtn.setAttribute("aria-label", "Воспроизвести");
    var cImg = document.createElement("img");
    cImg.src = PLAY_ICON_WHITE;
    cImg.alt = "";
    cImg.draggable = false;
    centerBtn.appendChild(cImg);
    root.appendChild(centerBtn);

    /* Buffering ring */
    var spinner = el("div", "kp-spinner");
    spinner.setAttribute("aria-hidden", "true");
    root.appendChild(spinner);

    /* Seek feedback pills */
    var pillLeft = el("div", "kp-seek-pill kp-left", "−10 сек");
    var pillRight = el("div", "kp-seek-pill kp-right", "+10 сек");
    root.appendChild(pillLeft);
    root.appendChild(pillRight);

    /* Optional watermark */
    if (opts.watermark) {
      var wm = el("div", "kp-wm", String(opts.watermark));
      wm.setAttribute("aria-hidden", "true");
      root.appendChild(wm);
    }

    /* Error overlay */
    var errBox = el("div", "kp-err");
    var errMsg = el("div", "kp-err-msg", "Не удалось загрузить видеопоток");
    var errBtn = el("button", "kp-err-btn", "Повторить");
    errBtn.type = "button";
    errBox.appendChild(errMsg);
    errBox.appendChild(errBtn);
    root.appendChild(errBox);

    /* Bottom controls */
    var controls = el("div", "kp-controls");
    var progWrap = el("div", "kp-progress-wrap");
    var progBg = el("div", "kp-progress-bg");
    var progBuf = el("div", "kp-progress-buf");
    var progFill = el("div", "kp-progress-fill");
    var progThumb = el("div", "kp-progress-thumb");
    var timeTip = el("div", "kp-time-tip", "00:00");
    progBg.appendChild(progBuf);
    progBg.appendChild(progFill);
    progBg.appendChild(progThumb);
    progWrap.appendChild(progBg);
    progWrap.appendChild(timeTip);
    controls.appendChild(progWrap);

    var row = el("div", "kp-row");
    var gLeft = el("div", "kp-group");
    var gRight = el("div", "kp-group");

    var playBtn = el("button", "kp-btn");
    playBtn.type = "button";
    playBtn.setAttribute("aria-label", "Воспроизвести");

    var backBtn = el("button", "kp-btn kp-skip-btn");
    backBtn.type = "button";
    backBtn.setAttribute("aria-label", "Назад 10 секунд");
    backBtn.appendChild(ICONS.back10());

    var fwdBtn = el("button", "kp-btn kp-skip-btn");
    fwdBtn.type = "button";
    fwdBtn.setAttribute("aria-label", "Вперёд 10 секунд");
    fwdBtn.appendChild(ICONS.fwd10());

    var volWrap = el("div", "kp-vol-wrap");
    var muteBtn = el("button", "kp-btn");
    muteBtn.type = "button";
    muteBtn.setAttribute("aria-label", "Звук");
    var volSlider = document.createElement("input");
    volSlider.type = "range";
    volSlider.className = "kp-vol-slider";
    volSlider.min = "0";
    volSlider.max = "1";
    volSlider.step = "0.02";
    volSlider.value = "1";
    volSlider.setAttribute("aria-label", "Громкость");
    volWrap.appendChild(muteBtn);
    volWrap.appendChild(volSlider);

    var timeEl = el("div", "kp-time");
    var curTimeSpan = el("span", "", "00:00");
    var sepSpan = el("span", "kp-dim", " / ");
    var durTimeSpan = el("span", "kp-dim", "00:00");
    timeEl.appendChild(curTimeSpan);
    timeEl.appendChild(sepSpan);
    timeEl.appendChild(durTimeSpan);

    gLeft.appendChild(playBtn);
    gLeft.appendChild(backBtn);
    gLeft.appendChild(fwdBtn);
    gLeft.appendChild(volWrap);
    gLeft.appendChild(timeEl);

    /* Right controls: settings menu, PiP, zoom, fullscreen */
    var menuWrap = el("div", "kp-menu-wrap");
    var setBtn = el("button", "kp-btn");
    setBtn.type = "button";
    setBtn.setAttribute("aria-label", "Настройки");
    setBtn.appendChild(ICONS.gear());
    var menu = el("div", "kp-menu");
    menuWrap.appendChild(setBtn);
    menuWrap.appendChild(menu);

    var pipBtn = el("button", "kp-btn");
    pipBtn.type = "button";
    pipBtn.setAttribute("aria-label", "Картинка в картинке");
    pipBtn.appendChild(ICONS.pip());
    if (!document.pictureInPictureEnabled) pipBtn.style.display = "none";

    var zoomBtn = el("button", "kp-btn");
    zoomBtn.type = "button";
    zoomBtn.setAttribute("aria-label", "Масштаб");
    zoomBtn.title = "Масштаб";
    zoomBtn.appendChild(ICONS.zoom());

    var fsBtn = el("button", "kp-btn");
    fsBtn.type = "button";
    fsBtn.setAttribute("aria-label", "На весь экран");

    gRight.appendChild(menuWrap);
    gRight.appendChild(pipBtn);
    gRight.appendChild(zoomBtn);
    gRight.appendChild(fsBtn);

    row.appendChild(gLeft);
    row.appendChild(gRight);
    controls.appendChild(row);
    root.appendChild(controls);

    container.innerHTML = "";
    container.appendChild(root);

    /* State */
    var hlsInst = null;
    var hlsLevels = [];
    var selectedLevel = -1;
    var currentUrl = "";
    var idleTimer = null;
    var pillTimerL = null;
    var pillTimerR = null;
    var dragging = false;
    var zoomed = false;
    var destroyed = false;
    var lastTapTs = 0;
    var lastTapSide = "";
    var singleTapTimer = null;

    /* Restore saved volume */
    try {
      var savedVol = localStorage.getItem("kp_vol_v1");
      if (savedVol !== null) {
        var vn = Math.max(0, Math.min(1, parseFloat(savedVol)));
        if (!isNaN(vn)) {
          video.volume = vn;
          volSlider.value = String(vn);
        }
      }
    } catch (e) {}

    function renderPlayIcon() {
      playBtn.innerHTML = "";
      if (video.paused || video.ended) {
        var mi = document.createElement("img");
        mi.className = "kp-mini-play";
        mi.src = PLAY_ICON_WHITE;
        mi.alt = "";
        mi.draggable = false;
        playBtn.appendChild(mi);
        playBtn.setAttribute("aria-label", "Воспроизвести");
      } else {
        playBtn.appendChild(ICONS.pause());
        playBtn.setAttribute("aria-label", "Пауза");
      }
    }

    function renderMuteIcon() {
      muteBtn.innerHTML = "";
      var muted = video.muted || video.volume === 0;
      muteBtn.appendChild(muted ? ICONS.volMute() : ICONS.volHigh());
      muteBtn.setAttribute("aria-label", muted ? "Включить звук" : "Выключить звук");
      volSlider.value = muted ? "0" : String(video.volume);
    }

    function isFs() {
      return Boolean(
        root.classList.contains("kp-pseudo-fs") ||
        document.fullscreenElement === root ||
        document.webkitFullscreenElement === root
      );
    }

    function renderFsIcon() {
      fsBtn.innerHTML = "";
      var active = isFs();
      fsBtn.appendChild(active ? ICONS.fsExit() : ICONS.fsEnter());
      fsBtn.setAttribute("aria-label", active ? "Выйти из полноэкранного режима" : "На весь экран");
    }

    function flashPill(side, text) {
      var p = side === "left" ? pillLeft : pillRight;
      if (text) p.textContent = text;
      p.classList.add("show");
      if (side === "left") {
        if (pillTimerL) clearTimeout(pillTimerL);
        pillTimerL = setTimeout(function () { p.classList.remove("show"); }, 520);
      } else {
        if (pillTimerR) clearTimeout(pillTimerR);
        pillTimerR = setTimeout(function () { p.classList.remove("show"); }, 520);
      }
    }

    function wake() {
      if (destroyed) return;
      root.classList.remove("kp-idle");
      if (idleTimer) clearTimeout(idleTimer);
      if (!video.paused && !menu.classList.contains("open") && !dragging) {
        idleTimer = setTimeout(function () {
          if (!video.paused && !menu.classList.contains("open") && !dragging) {
            root.classList.add("kp-idle");
          }
        }, 2800);
      }
    }

    function togglePlay() {
      errBox.classList.remove("show");
      if (video.paused || video.ended) {
        var pr = video.play();
        if (pr && typeof pr.catch === "function") {
          pr.catch(function () {});
        }
      } else {
        video.pause();
      }
      wake();
    }

    function seekBy(delta) {
      if (!isFinite(video.duration) || video.duration <= 0) return;
      var next = Math.max(0, Math.min(video.duration, video.currentTime + delta));
      video.currentTime = next;
      if (delta < 0) flashPill("left", "−" + Math.abs(Math.round(delta)) + " сек");
      else flashPill("right", "+" + Math.round(delta) + " сек");
      wake();
    }

    function updateProgress() {
      var dur = isFinite(video.duration) && video.duration > 0 ? video.duration : 0;
      var cur = isFinite(video.currentTime) ? video.currentTime : 0;
      curTimeSpan.textContent = fmtTime(cur);
      durTimeSpan.textContent = fmtTime(dur);
      if (!dragging && dur > 0) {
        var pct = Math.max(0, Math.min(100, (cur / dur) * 100));
        progFill.style.width = pct + "%";
        progThumb.style.left = pct + "%";
      }
      if (dur > 0 && video.buffered && video.buffered.length) {
        try {
          var end = video.buffered.end(video.buffered.length - 1);
          progBuf.style.width = Math.max(0, Math.min(100, (end / dur) * 100)) + "%";
        } catch (e) {}
      }
    }

    function pctFromEvent(ev) {
      var rect = progWrap.getBoundingClientRect();
      if (!rect.width) return 0;
      var clientX = ev.touches && ev.touches.length
        ? ev.touches[0].clientX
        : (ev.changedTouches && ev.changedTouches.length ? ev.changedTouches[0].clientX : ev.clientX);
      return Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
    }

    function applyScrubPreview(pct) {
      progFill.style.width = (pct * 100) + "%";
      progThumb.style.left = (pct * 100) + "%";
      timeTip.style.left = (pct * 100) + "%";
      if (isFinite(video.duration) && video.duration > 0) {
        timeTip.textContent = fmtTime(pct * video.duration);
      }
    }

    function updateQualityBadge() {
      if (!hlsInst || !hlsLevels.length) {
        qBadge.style.display = "none";
        return;
      }
      var idx = selectedLevel >= 0 ? selectedLevel : hlsInst.currentLevel;
      var lv = (idx >= 0 && hlsLevels[idx]) ? hlsLevels[idx] : null;
      if (lv && lv.height) {
        qBadge.textContent = lv.height + "p";
        qBadge.style.display = "inline-flex";
      } else {
        qBadge.style.display = "none";
      }
    }

    function buildMenu() {
      menu.innerHTML = "";
      if (hlsLevels.length > 1) {
        menu.appendChild(el("div", "kp-menu-label", "Качество"));
        var autoBtn = el("button", "kp-menu-item" + (selectedLevel === -1 ? " active" : ""), "Авто");
        autoBtn.type = "button";
        autoBtn.onclick = function () {
          selectedLevel = -1;
          if (hlsInst) hlsInst.currentLevel = -1;
          updateQualityBadge();
          buildMenu();
          menu.classList.remove("open");
          wake();
        };
        menu.appendChild(autoBtn);

        hlsLevels
          .map(function (lv, idx) { return { idx: idx, h: lv.height || 0 }; })
          .sort(function (a, b) { return b.h - a.h; })
          .forEach(function (entry) {
            if (!entry.h) return;
            var label = entry.h + "p";
            var b = el("button", "kp-menu-item" + (selectedLevel === entry.idx ? " active" : ""), label);
            b.type = "button";
            b.onclick = function () {
              selectedLevel = entry.idx;
              if (hlsInst) hlsInst.currentLevel = entry.idx;
              updateQualityBadge();
              buildMenu();
              menu.classList.remove("open");
              wake();
            };
            menu.appendChild(b);
          });
        menu.appendChild(el("div", "kp-menu-sep"));
      }

      menu.appendChild(el("div", "kp-menu-label", "Скорость"));
      SPEEDS.forEach(function (sp) {
        var lbl = sp === 1 ? "Обычная (1×)" : (sp + "×");
        var b = el("button", "kp-menu-item" + (Math.abs(video.playbackRate - sp) < 0.01 ? " active" : ""), lbl);
        b.type = "button";
        b.onclick = function () {
          video.playbackRate = sp;
          buildMenu();
          menu.classList.remove("open");
          wake();
        };
        menu.appendChild(b);
      });
    }

    function destroyHls() {
      if (hlsInst) {
        try { hlsInst.destroy(); } catch (e) {}
        hlsInst = null;
      }
      hlsLevels = [];
      selectedLevel = -1;
      updateQualityBadge();
    }

    function setSource(rawUrl, keepTime, autoPlay) {
      var clean = safeUrl(rawUrl, true);
      if (!clean) {
        errMsg.textContent = "Видеопоток недоступен";
        errBox.classList.add("show");
        return;
      }
      var resume = keepTime && isFinite(video.currentTime) ? video.currentTime : 0;
      var shouldPlay = autoPlay !== undefined ? Boolean(autoPlay) : !video.paused;
      currentUrl = clean;
      errBox.classList.remove("show");
      destroyHls();

      var onReady = function () {
        if (resume > 1) {
          var seekOnce = function () { try { video.currentTime = resume; } catch (e) {} };
          if (video.readyState >= 1) seekOnce();
          else video.addEventListener("loadedmetadata", seekOnce, { once: true });
        }
        if (shouldPlay) {
          var p = video.play();
          if (p && typeof p.catch === "function") p.catch(function () {});
        }
      };

      if (isHlsUrl(clean) && !video.canPlayType("application/vnd.apple.mpegurl")) {
        root.classList.add("kp-buffering");
        ensureHls(function (HlsLib) {
          if (destroyed || currentUrl !== clean) return;
          if (HlsLib && HlsLib.isSupported()) {
            hlsInst = new HlsLib({ enableWorker: true });
            hlsInst.on(HlsLib.Events.MANIFEST_PARSED, function (_, data) {
              hlsLevels = Array.isArray(data && data.levels) ? data.levels : (hlsInst.levels || []);
              updateQualityBadge();
              buildMenu();
              onReady();
            });
            hlsInst.on(HlsLib.Events.LEVEL_SWITCHED, updateQualityBadge);
            hlsInst.on(HlsLib.Events.ERROR, function (_, data) {
              if (data && data.fatal) {
                if (data.type === HlsLib.ErrorTypes.NETWORK_ERROR) {
                  try { hlsInst.startLoad(); } catch (e) {}
                } else if (data.type === HlsLib.ErrorTypes.MEDIA_ERROR) {
                  try { hlsInst.recoverMediaError(); } catch (e) {}
                } else {
                  errMsg.textContent = "Ошибка воспроизведения потока";
                  errBox.classList.add("show");
                }
              }
            });
            hlsInst.loadSource(clean);
            hlsInst.attachMedia(video);
          } else {
            video.src = clean;
            onReady();
          }
        });
      } else {
        video.src = clean;
        onReady();
      }
    }

    function toggleFullscreen() {
      if (isFs()) {
        root.classList.remove("kp-pseudo-fs");
        try {
          if (document.fullscreenElement && document.exitFullscreen) document.exitFullscreen().catch(function () {});
          else if (document.webkitFullscreenElement && document.webkitExitFullscreen) document.webkitExitFullscreen();
        } catch (e) {}
        renderFsIcon();
        return;
      }
      var req = root.requestFullscreen || root.webkitRequestFullscreen || root.mozRequestFullScreen || root.msRequestFullscreen;
      if (req && document.fullscreenEnabled !== false) {
        try {
          var r = req.call(root);
          if (r && typeof r.then === "function") {
            r.then(renderFsIcon).catch(function () {
              root.classList.add("kp-pseudo-fs");
              renderFsIcon();
            });
            return;
          }
          renderFsIcon();
          return;
        } catch (e) {}
      }
      if (video.webkitEnterFullscreen) {
        try { video.webkitEnterFullscreen(); return; } catch (e) {}
      }
      root.classList.add("kp-pseudo-fs");
      renderFsIcon();
    }

    /* Events */
    centerBtn.onclick = function (e) { e.stopPropagation(); togglePlay(); };
    playBtn.onclick = function (e) { e.stopPropagation(); togglePlay(); };
    backBtn.onclick = function (e) { e.stopPropagation(); seekBy(-10); };
    fwdBtn.onclick = function (e) { e.stopPropagation(); seekBy(10); };
    errBtn.onclick = function (e) { e.stopPropagation(); setSource(currentUrl, true, true); };

    muteBtn.onclick = function (e) {
      e.stopPropagation();
      if (video.muted || video.volume === 0) {
        video.muted = false;
        if (video.volume === 0) video.volume = 0.7;
      } else {
        video.muted = true;
      }
      renderMuteIcon();
      wake();
    };
    volSlider.oninput = function () {
      var val = Math.max(0, Math.min(1, parseFloat(volSlider.value) || 0));
      video.volume = val;
      video.muted = val === 0;
      try { localStorage.setItem("kp_vol_v1", String(val)); } catch (e) {}
      renderMuteIcon();
      wake();
    };

    setBtn.onclick = function (e) {
      e.stopPropagation();
      buildMenu();
      menu.classList.toggle("open");
      wake();
    };

    pipBtn.onclick = function (e) {
      e.stopPropagation();
      try {
        if (document.pictureInPictureElement) document.exitPictureInPicture();
        else if (video.requestPictureInPicture) video.requestPictureInPicture();
      } catch (err) {}
    };

    zoomBtn.onclick = function (e) {
      e.stopPropagation();
      zoomed = !zoomed;
      root.classList.toggle("kp-zoomed", zoomed);
      zoomBtn.classList.toggle("kp-active", zoomed);
      wake();
    };

    fsBtn.onclick = function (e) {
      e.stopPropagation();
      toggleFullscreen();
      wake();
    };

    /* Single / double tap on video */
    video.addEventListener("click", function (ev) {
      if (menu.classList.contains("open")) {
        menu.classList.remove("open");
        return;
      }
      var rect = video.getBoundingClientRect();
      var relX = rect.width ? (ev.clientX - rect.left) / rect.width : 0.5;
      var side = relX < 0.36 ? "left" : (relX > 0.64 ? "right" : "mid");
      var now = Date.now();
      if (side !== "mid" && now - lastTapTs < 280 && lastTapSide === side) {
        if (singleTapTimer) { clearTimeout(singleTapTimer); singleTapTimer = null; }
        lastTapTs = 0;
        seekBy(side === "left" ? -10 : 10);
        return;
      }
      lastTapTs = now;
      lastTapSide = side;
      if (singleTapTimer) clearTimeout(singleTapTimer);
      singleTapTimer = setTimeout(function () {
        if (root.classList.contains("kp-idle") && !video.paused) wake();
        else togglePlay();
      }, side === "mid" ? 0 : 210);
    });

    /* Scrubbing */
    function startDrag(ev) {
      dragging = true;
      progWrap.classList.add("kp-dragging");
      var pct = pctFromEvent(ev);
      applyScrubPreview(pct);
      wake();
    }
    function moveDrag(ev) {
      var pct = pctFromEvent(ev);
      if (dragging) {
        applyScrubPreview(pct);
      } else {
        timeTip.style.left = (pct * 100) + "%";
        if (isFinite(video.duration) && video.duration > 0) {
          timeTip.textContent = fmtTime(pct * video.duration);
        }
      }
    }
    function endDrag(ev) {
      if (!dragging) return;
      dragging = false;
      progWrap.classList.remove("kp-dragging");
      var pct = pctFromEvent(ev);
      if (isFinite(video.duration) && video.duration > 0) {
        video.currentTime = pct * video.duration;
      }
      updateProgress();
      wake();
    }

    progWrap.addEventListener("pointerdown", function (ev) {
      try { progWrap.setPointerCapture(ev.pointerId); } catch (e) {}
      startDrag(ev);
    });
    progWrap.addEventListener("pointermove", function (ev) {
      progWrap.classList.add("kp-hovering");
      moveDrag(ev);
    });
    progWrap.addEventListener("pointerup", endDrag);
    progWrap.addEventListener("pointercancel", endDrag);
    progWrap.addEventListener("pointerleave", function () {
      progWrap.classList.remove("kp-hovering");
    });

    /* Video lifecycle events */
    video.addEventListener("play", function () {
      root.classList.add("kp-playing");
      root.classList.remove("kp-paused-init", "kp-ended");
      renderPlayIcon();
      wake();
    });
    video.addEventListener("playing", function () {
      root.classList.remove("kp-buffering", "kp-paused-init");
      errBox.classList.remove("show");
      wake();
    });
    video.addEventListener("pause", function () {
      root.classList.remove("kp-playing");
      renderPlayIcon();
      root.classList.remove("kp-idle");
      if (idleTimer) clearTimeout(idleTimer);
    });
    video.addEventListener("ended", function () {
      root.classList.remove("kp-playing", "kp-buffering");
      root.classList.add("kp-ended");
      renderPlayIcon();
      root.classList.remove("kp-idle");
    });
    video.addEventListener("waiting", function () { root.classList.add("kp-buffering"); });
    video.addEventListener("canplay", function () { root.classList.remove("kp-buffering"); });
    video.addEventListener("timeupdate", updateProgress);
    video.addEventListener("progress", updateProgress);
    video.addEventListener("loadedmetadata", updateProgress);
    video.addEventListener("durationchange", updateProgress);
    video.addEventListener("volumechange", renderMuteIcon);
    video.addEventListener("error", function () {
      if (!video.getAttribute("src") && !hlsInst) return;
      errMsg.textContent = "Не удалось воспроизвести видео";
      errBox.classList.add("show");
      root.classList.remove("kp-buffering");
    });

    /* Wake & keyboard */
    var onMove = function () { wake(); };
    var onDocClick = function (ev) {
      if (!menuWrap.contains(ev.target)) menu.classList.remove("open");
    };
    var onFsChange = function () { renderFsIcon(); wake(); };
    var onKey = function (ev) {
      if (destroyed) return;
      var tag = ev.target && ev.target.tagName ? ev.target.tagName.toLowerCase() : "";
      if (tag === "input" || tag === "textarea" || tag === "select") return;
      if (ev.key === " " || ev.key === "k" || ev.key === "K") { ev.preventDefault(); togglePlay(); }
      else if (ev.key === "ArrowLeft") { ev.preventDefault(); seekBy(-5); }
      else if (ev.key === "ArrowRight") { ev.preventDefault(); seekBy(5); }
      else if (ev.key === "j" || ev.key === "J") { ev.preventDefault(); seekBy(-10); }
      else if (ev.key === "l" || ev.key === "L") { ev.preventDefault(); seekBy(10); }
      else if (ev.key === "m" || ev.key === "M") { ev.preventDefault(); muteBtn.click(); }
      else if (ev.key === "f" || ev.key === "F") { ev.preventDefault(); toggleFullscreen(); }
      else if (ev.key === "Escape" && root.classList.contains("kp-pseudo-fs")) {
        root.classList.remove("kp-pseudo-fs");
        renderFsIcon();
      }
    };

    root.addEventListener("mousemove", onMove, { passive: true });
    root.addEventListener("touchstart", onMove, { passive: true });
    root.addEventListener("keydown", onKey);
    document.addEventListener("click", onDocClick);
    document.addEventListener("fullscreenchange", onFsChange);
    document.addEventListener("webkitfullscreenchange", onFsChange);

    /* Initial paint */
    renderPlayIcon();
    renderMuteIcon();
    renderFsIcon();
    buildMenu();

    if (opts.src) {
      setSource(opts.src, false, Boolean(opts.autoplay));
    }

    return {
      root: root,
      video: video,
      setSource: setSource,
      setTitle: function (t) { titleEl.textContent = String(t || ""); },
      play: function () { return video.play(); },
      pause: function () { video.pause(); },
      getHls: function () { return hlsInst; },
      destroy: function () {
        destroyed = true;
        if (idleTimer) clearTimeout(idleTimer);
        if (pillTimerL) clearTimeout(pillTimerL);
        if (pillTimerR) clearTimeout(pillTimerR);
        if (singleTapTimer) clearTimeout(singleTapTimer);
        destroyHls();
        try { video.pause(); video.removeAttribute("src"); video.load(); } catch (e) {}
        document.removeEventListener("click", onDocClick);
        document.removeEventListener("fullscreenchange", onFsChange);
        document.removeEventListener("webkitfullscreenchange", onFsChange);
        if (root.parentNode) root.parentNode.removeChild(root);
      }
    };
  }

  window.KinoPlayer = {
    mount: mount,
    playIconWhite: PLAY_ICON_WHITE
  };
})();
