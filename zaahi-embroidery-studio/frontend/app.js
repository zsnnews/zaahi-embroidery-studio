/*!
 * Zaahi Embroidery Studio — frontend v1.4.0
 * Mounts into <div id="zaahi-embroidery-studio" data-api="https://YOUR-API"></div>
 * Everything renders inside a Shadow DOM: no global CSS, no global variables
 * except window.ZaahiEmbroideryStudio.
 */
(function () {
  'use strict';
  if (window.ZaahiEmbroideryStudio) return;

  var SCRIPT = document.currentScript;
  var BASE = SCRIPT && SCRIPT.src ? SCRIPT.src.replace(/[^\/?#]*([?#].*)?$/, '') : '';
  var VERSION = '1.4.0';
  var FIELD_MM = 100;
  var STORE_KEY = 'zes.projects.v1';
  var ACCESS_KEY = 'zes.access.v1';
  var SESSION_KEY = 'zes.session.v1';

  var FABRICS = {
    polo: { label: 'Polo', swatch: '#e9ecf1' },
    tee: { label: 'T-shirt', swatch: '#dfe3ea' },
    sweatshirt: { label: 'Sweatshirt', swatch: '#b9bec7' },
    denim: { label: 'Denim', swatch: '#3d5a86' },
    hat: { label: 'Hat', swatch: '#2b2f36' }
  };
  var GARMENT_COLORS = ['#f4f5f7', '#16181d', '#1f2b4a', '#9aa0a8', '#a3262c', '#2f5d3a'];
  var KIND_LABEL = { auto: 'Auto', fill: 'Tatami fill', satin: 'Satin', running: 'Running', zigzag: 'Zigzag', applique: 'Applique' };

  // ---------- small utils ----------
  function h(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function $(root, sel) { return root.querySelector(sel); }
  function $$(root, sel) { return Array.prototype.slice.call(root.querySelectorAll(sel)); }
  function fmt(n, d) { return Number(n).toLocaleString(undefined, { maximumFractionDigits: d == null ? 0 : d, minimumFractionDigits: d == null ? 0 : d }); }
  function mmToIn(mm) { return mm / 25.4; }
  function lsGet(k, d) { try { var v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch (e) { return d; } }
  function lsSet(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* storage blocked */ } }
  function ssGet(k) { try { var v = sessionStorage.getItem(k); return v ? JSON.parse(v) : null; } catch (e) { return null; } }
  function ssSet(k, v) { try { if (v) sessionStorage.setItem(k, JSON.stringify(v)); else sessionStorage.removeItem(k); } catch (e) { /* ignore */ } }
  function debounce(fn, ms) { var t; return function () { var a = arguments, s = this; clearTimeout(t); t = setTimeout(function () { fn.apply(s, a); }, ms); }; }
  function shade(hex, f) {
    var r = parseInt(hex.substr(1, 2), 16), g = parseInt(hex.substr(3, 2), 16), b = parseInt(hex.substr(5, 2), 16);
    if (f >= 1) { r += (255 - r) * (f - 1); g += (255 - g) * (f - 1); b += (255 - b) * (f - 1); } else { r *= f; g *= f; b *= f; }
    return 'rgb(' + Math.round(r) + ',' + Math.round(g) + ',' + Math.round(b) + ')';
  }
  function luminance(hex) {
    var r = parseInt(hex.substr(1, 2), 16), g = parseInt(hex.substr(3, 2), 16), b = parseInt(hex.substr(5, 2), 16);
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  }
  var ICON = {
    upload: '<svg class="zes-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/></svg>',
    eye: '<svg class="zes-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>',
    eyeoff: '<svg class="zes-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 3l18 18M10.6 5.1A9.7 9.7 0 0 1 12 5c6.5 0 10 7 10 7a17 17 0 0 1-3.2 4M6.6 6.6C3.8 8.4 2 12 2 12s3.5 7 10 7c1.6 0 3-.4 4.3-1"/></svg>',
    up: '<svg class="zes-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 15l6-6 6 6"/></svg>',
    down: '<svg class="zes-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 9l6 6 6-6"/></svg>',
    file: '<svg class="zes-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8z"/><path d="M14 3v5h5"/></svg>',
    dl: '<svg class="zes-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 4v12M7 11l5 5 5-5M5 20h14"/></svg>',
    stitch: '<svg class="zes-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M3 17l4-10 4 10 4-10 4 10"/></svg>',
    save: '<svg class="zes-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 3h11l3 3v14a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1z"/><path d="M8 3v6h8"/></svg>'
  };

  // ---------- markup ----------
  function shell() {
    return '' +
    '<div class="zes-app" data-mtab="design">' +
      '<header class="zes-top">' +
        '<div class="zes-brand"><div class="zes-logo" aria-hidden="true">ZS</div><div><b>Embroidery Studio</b><small>by Zaahi Studios</small></div></div>' +
        '<ol class="zes-steps" data-ref="steps">' +
          ['Upload', 'Analyze', 'Size', 'Stitches', 'Preview', 'Validate', 'Download'].map(function (s, i) { return '<li data-step="' + i + '"><i>' + (i + 1) + '</i><span>' + s + '</span></li>'; }).join('') +
        '</ol>' +
        '<div class="zes-machine"><button class="zes-btn sm ghost zes-hidden" data-act="newProject" data-ref="newBtn">New design</button><span class="zes-chip">Brother <b>SE600</b> · 4 × 4 in</span><span class="zes-chip" data-ref="tier">Customer</span><button class="zes-link" data-act="access">Access code</button></div>' +
      '</header>' +
      '<div class="zes-body">' +
        '<aside class="zes-left" aria-label="Objects and threads">' +
          '<div class="zes-tabs" role="tablist"><button class="zes-tab on" data-ltab="objects">Objects</button><button class="zes-tab" data-ltab="sequence">Sequence</button><button class="zes-tab" data-ltab="threads">Threads</button></div>' +
          '<div data-ref="left"></div>' +
        '</aside>' +
        '<main class="zes-center">' +
          '<div class="zes-toolbar">' +
            '<div class="zes-seg" data-ref="views" role="tablist">' +
              '<button data-view="artwork">Artwork</button><button data-view="objects" class="on">Objects</button><button data-view="stitches">Stitch data</button><button data-view="sim">Simulation</button>' +
            '</div>' +
            '<div class="zes-grow"></div>' +
            '<div data-ref="simtools" class="zes-row zes-hidden" style="gap:10px;flex-wrap:wrap">' +
              '<div class="zes-seg" data-ref="simmode"><button data-sim="swatch" class="on">Fabric</button><button data-sim="garment">On garment</button></div>' +
            '</div>' +
            '<label class="zes-row zes-label" data-ref="jumpsToggle" style="gap:6px"><input type="checkbox" data-ref="showJumps" checked> Jumps</label>' +
          '</div>' +
          '<div class="zes-toolbar zes-hidden" data-ref="fabricbar">' +
            '<div class="zes-fabrics" data-ref="fabrics">' +
              Object.keys(FABRICS).map(function (k) { return '<button class="zes-fabric' + (k === 'polo' ? ' on' : '') + '" data-fabric="' + k + '"><span style="background:' + FABRICS[k].swatch + '"></span>' + FABRICS[k].label + '</button>'; }).join('') +
            '</div><div class="zes-grow"></div>' +
            '<div class="zes-gcolors" data-ref="gcolors" title="Garment color">' + GARMENT_COLORS.map(function (c, i) { return '<button data-gcolor="' + c + '" style="background:' + c + '"' + (i === 0 ? ' class="on"' : '') + ' aria-label="Garment color ' + c + '"></button>'; }).join('') + '</div>' +
          '</div>' +
          '<div class="zes-stage" data-ref="stage">' +
            '<canvas data-ref="canvas" aria-label="Design workspace"></canvas>' +
            '<div class="zes-badge art" data-ref="badge">Objects · from artwork analysis</div>' +
            '<div class="zes-badge stale zes-hidden" data-ref="staleBadge">Settings changed · regenerate</div>' +
            '<div class="zes-zoom"><button data-zoom="in" aria-label="Zoom in">+</button><button data-zoom="out" aria-label="Zoom out">−</button><button data-zoom="fit" aria-label="Fit" style="font-size:11px">Fit</button></div>' +
            '<div class="zes-drop" data-ref="drop">' +
              '<div class="zes-drop-card">' +
                '<div class="zes-drop-zone" data-ref="dropzone" tabindex="0" role="button" aria-label="Upload artwork">' +
                  '<div class="zes-drop-ico">' + ICON.upload.replace('zes-icon', 'zes-icon" style="width:26px;height:26px') + '</div>' +
                  '<h2>Turn your logo into an embroidery file</h2>' +
                  '<p>Drop your artwork here or <span style="color:var(--accent)">browse</span>. We separate it into thread colors, generate real stitches and check the file for your Brother SE600.</p>' +
                  '<div class="zes-types"><span class="zes-chip">PNG</span><span class="zes-chip">JPG</span><span class="zes-chip">SVG</span><span class="zes-chip">PDF</span><span class="zes-chip" data-ref="maxmb">up to 15 MB</span></div>' +
                  '<button class="zes-btn primary" data-act="browse">' + ICON.upload + ' Choose artwork</button>' +
                '</div>' +
                '<div class="zes-drop-opts">Thread colors <select class="zes-select" data-ref="upColors">' + [2, 3, 4, 5, 6, 8].map(function (n) { return '<option' + (n === 6 ? ' selected' : '') + '>' + n + '</option>'; }).join('') + '</select>' +
                  'Detail <select class="zes-select" data-ref="upDetail"><option value="simple">Simple</option><option value="standard" selected>Standard</option><option value="fine">Fine</option></select></div>' +
                '<div class="zes-recent zes-hidden" data-ref="recent"></div>' +
                '<p class="zes-privacy" data-ref="privacy">Your artwork is private to this browser. Unsaved projects are deleted from our server after 24 hours.</p>' +
              '</div>' +
              '<input type="file" class="zes-hidden" data-ref="file" accept=".png,.jpg,.jpeg,.svg,.pdf,image/png,image/jpeg,image/svg+xml,application/pdf">' +
            '</div>' +
          '</div>' +
          '<div class="zes-sewbar zes-hidden" data-ref="sewbar">' +
            '<button class="zes-btn sm" data-act="play">▶ Sew-out</button>' +
            '<input type="range" class="zes-range" data-ref="sew" min="0" max="1000" value="1000" aria-label="Stitch progress">' +
            '<output data-ref="sewOut"></output>' +
          '</div>' +
        '</main>' +
        '<nav class="zes-mobile-tabs" aria-label="Panels"><button data-mtab="objects">Objects</button><button data-mtab="design" class="on">Settings</button><button data-mtab="download">Download</button></nav>' +
        '<aside class="zes-right" aria-label="Settings" data-ref="right"></aside>' +
      '</div>' +
      '<div class="zes-busy" data-ref="busy"><div class="zes-busy-card"><div class="zes-spinner"></div><b data-ref="busyMsg">Working…</b><small data-ref="busySub"></small></div></div>' +
      '<div class="zes-modal" data-ref="modal"><div class="zes-modal-card">' +
        '<h3>Enter access code</h3><p>Personal and Professional access unlock applique, advanced stitch controls and higher limits.</p>' +
        '<input class="zes-input" data-ref="code" type="text" autocomplete="off" placeholder="Access code">' +
        '<div class="zes-row" style="margin-top:14px;justify-content:flex-end"><button class="zes-btn ghost" data-act="closeModal">Cancel</button><button class="zes-btn primary" data-act="submitCode">Unlock</button></div>' +
      '</div></div>' +
      '<div class="zes-toast" data-ref="toast" role="status" aria-live="polite"></div>' +
    '</div>';
  }

  // ---------- the app ----------
  function Studio(host, opts) {
    var apiBase = (opts.api || host.getAttribute('data-api') || '').replace(/\/+$/, '');
    var root = host.attachShadow ? host.attachShadow({ mode: 'open' }) : host;
    var css = document.createElement('link');
    css.rel = 'stylesheet';
    css.href = opts.css || host.getAttribute('data-css') || (BASE + 'styles.css');
    root.appendChild(css);
    var wrap = document.createElement('div');
    wrap.innerHTML = shell();
    root.appendChild(wrap.firstChild);
    var app = $(root, '.zes-app');
    var R = {};
    $$(app, '[data-ref]').forEach(function (el) { R[el.getAttribute('data-ref')] = el; });

    var S = {
      cfg: null, access: lsGet(ACCESS_KEY, null), tier: 'customer', pid: null, token: null, project: null, result: null,
      selected: null, view: 'objects', ltab: 'objects', simMode: 'swatch', fabric: 'polo', gcolor: GARMENT_COLORS[0],
      zoom: 1, panX: 0, panY: 0, artImg: null, sepImg: null, sew: 1, paths: {}, playing: false, openPalette: null,
      units: 'mm', lockAspect: true
    };

    // ----- API -----
    function api(path, o) {
      o = o || {};
      var headers = {};
      if (S.token && o.auth !== false) headers.Authorization = 'Bearer ' + S.token;
      if (S.access && S.access.token) headers['X-ZES-Access'] = S.access.token;
      var body = o.body;
      if (body && !(body instanceof FormData)) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(body); }
      if (!apiBase) return Promise.reject(new Error('The studio is not connected to its server yet (data-api is missing).'));
      return fetch(apiBase + path, { method: o.method || 'GET', headers: headers, body: body, mode: 'cors', credentials: 'omit' })
        .then(function (r) {
          if (!r.ok) {
            return r.text().then(function (t) {
              var msg; try { msg = JSON.parse(t).detail; } catch (e) { /* not json */ }
              if (Array.isArray(msg)) msg = msg.map(function (m) { return m.msg; }).join('; ');
              var err = new Error(msg || ('Request failed (' + r.status + ')'));
              err.status = r.status; throw err;
            });
          }
          if (o.blob) return r.blob().then(function (b) { return { blob: b, name: (/filename="([^"]+)"/.exec(r.headers.get('Content-Disposition') || '') || [])[1] }; });
          return r.status === 204 ? null : r.json();
        });
    }

    // ----- feedback -----
    var toastTimer;
    function toast(msg, kind) {
      R.toast.textContent = msg;
      R.toast.className = 'zes-toast on ' + (kind || '');
      clearTimeout(toastTimer);
      toastTimer = setTimeout(function () { R.toast.className = 'zes-toast'; }, kind === 'err' ? 6500 : 3200);
    }
    function busy(msg, sub) {
      if (!msg) { R.busy.classList.remove('on'); return; }
      R.busyMsg.textContent = msg; R.busySub.textContent = sub || ''; R.busy.classList.add('on');
    }
    function fail(e) { busy(); toast(e && e.message ? e.message : 'Something went wrong.', 'err'); }

    // ----- steps -----
    function stepIndex() {
      if (!S.project) return 0;
      var r = S.result;
      if (!r) return 3;
      if (r.stale) return 3;
      if (!r.validation.valid) return 5;
      return 6;
    }
    function renderSteps() {
      var cur = stepIndex();
      if (S.project && S.result && !S.result.stale && (S.view === 'sim')) cur = Math.max(cur, 4);
      $$(R.steps, 'li').forEach(function (li, i) {
        li.className = i < cur ? 'done' : (i === cur ? 'on' : '');
        if (i < cur) li.querySelector('i').textContent = '✓'; else li.querySelector('i').textContent = String(i + 1);
      });
    }

    // ----- geometry helpers -----
    function design() { return S.project.design; }
    function artToMm(x, y) {
      var bx = S.project.analysis.art_bbox, sc = design().scale_mm_per_px;
      return [(x - (bx[0] + bx[2]) / 2) * sc, (y - (bx[1] + bx[3]) / 2) * sc];
    }
    function objById(id) { for (var i = 0; i < S.project.objects.length; i++) if (S.project.objects[i].id === id) return S.project.objects[i]; return null; }
    function buildPaths() {
      S.paths = {};
      if (!S.project) return;
      S.project.objects.forEach(function (o) {
        var p = new Path2D();
        o.polygons.forEach(function (rings) {
          rings.forEach(function (ring) {
            ring.forEach(function (pt, i) { var m = artToMm(pt[0], pt[1]); if (i) p.lineTo(m[0], m[1]); else p.moveTo(m[0], m[1]); });
            p.closePath();
          });
        });
        S.paths[o.id] = p;
      });
    }

    // ----- canvas -----
    var cv = R.canvas, ctx = cv.getContext('2d'), dpr = 1, vw = 0, vh = 0;
    function resize() {
      var r = R.stage.getBoundingClientRect();
      dpr = Math.min(2.5, window.devicePixelRatio || 1);
      vw = Math.max(50, r.width); vh = Math.max(50, r.height);
      cv.width = Math.round(vw * dpr); cv.height = Math.round(vh * dpr);
      draw();
    }
    function baseScale() {
      var span = (S.view === 'sim' && S.simMode === 'garment') ? 1 : 124;
      return Math.min(vw, vh) / span;
    }
    function viewXform() {
      var s = baseScale() * S.zoom;
      return { s: s, ox: vw / 2 + S.panX, oy: vh / 2 + S.panY };
    }
    function setWorld(c, t) { c.setTransform(dpr * t.s, 0, 0, dpr * t.s, dpr * t.ox, dpr * t.oy); }

    var fabricCache = {};
    function fabricPattern(kind, color) {
      var key = kind + color;
      if (fabricCache[key]) return fabricCache[key];
      var t = document.createElement('canvas'); t.width = t.height = 64;
      var c = t.getContext('2d');
      var base = kind === 'denim' ? '#3a5784' : color;
      c.fillStyle = base; c.fillRect(0, 0, 64, 64);
      var dark = luminance(base) > 0.5;
      var ink = dark ? 'rgba(0,0,0,' : 'rgba(255,255,255,';
      var rnd = mulberry(kind.length * 99 + color.charCodeAt(1));
      if (kind === 'polo') {
        for (var y = 0; y < 64; y += 2) for (var x = (y / 2) % 2; x < 64; x += 2) { c.fillStyle = ink + (0.035 + rnd() * 0.04) + ')'; c.beginPath(); c.arc(x + 0.5, y + 0.5, 0.6, 0, 7); c.fill(); }
      } else if (kind === 'tee') {
        for (var xx = 0; xx < 64; xx += 2) { c.fillStyle = ink + (0.05 + rnd() * 0.05) + ')'; c.fillRect(xx, 0, 1, 64); }
        for (var yy = 0; yy < 64; yy += 3) { c.fillStyle = ink + '0.03)'; c.fillRect(0, yy, 64, 1); }
      } else if (kind === 'sweatshirt') {
        for (var i = 0; i < 900; i++) { c.fillStyle = ink + (rnd() * 0.08) + ')'; c.fillRect(rnd() * 64, rnd() * 64, 1.5, 1.5); }
      } else if (kind === 'denim') {
        for (var d = -64; d < 128; d += 3) { c.strokeStyle = 'rgba(255,255,255,' + (0.10 + rnd() * 0.12) + ')'; c.lineWidth = 1; c.beginPath(); c.moveTo(d, 0); c.lineTo(d + 64, 64); c.stroke(); }
        for (var k = 0; k < 300; k++) { c.fillStyle = 'rgba(10,20,40,' + rnd() * 0.15 + ')'; c.fillRect(rnd() * 64, rnd() * 64, 2, 1); }
      } else if (kind === 'hat') {
        for (var e = -64; e < 128; e += 2.5) { c.strokeStyle = ink + (0.06 + rnd() * 0.05) + ')'; c.beginPath(); c.moveTo(e, 64); c.lineTo(e + 64, 0); c.stroke(); }
      }
      fabricCache[key] = ctx.createPattern(t, 'repeat');
      return fabricCache[key];
    }
    function mulberry(a) { return function () { a |= 0; a = a + 0x6D2B79F5 | 0; var t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }

    function drawHoop(t) {
      var c = ctx;
      setWorld(c, t);
      var px = 1 / t.s;
      c.save();
      // outer hoop ring (visual)
      c.strokeStyle = 'rgba(255,255,255,0.06)'; c.lineWidth = 5;
      roundRect(c, -FIELD_MM / 2 - 8, -FIELD_MM / 2 - 8, FIELD_MM + 16, FIELD_MM + 16, 12); c.stroke();
      // sewing field
      c.setLineDash([5 * px, 4 * px]); c.lineWidth = 1.2 * px; c.strokeStyle = 'rgba(233,185,73,0.75)';
      c.strokeRect(-FIELD_MM / 2, -FIELD_MM / 2, FIELD_MM, FIELD_MM);
      c.setLineDash([]);
      // center cross
      c.strokeStyle = 'rgba(255,255,255,0.18)'; c.lineWidth = px;
      c.beginPath(); c.moveTo(-4, 0); c.lineTo(4, 0); c.moveTo(0, -4); c.lineTo(0, 4); c.stroke();
      // ticks every 10 mm
      c.fillStyle = 'rgba(255,255,255,0.35)';
      for (var m = -50; m <= 50; m += 10) {
        c.fillRect(m - 0.5 * px, -FIELD_MM / 2 - 3, px, 3);
        c.fillRect(-FIELD_MM / 2 - 3, m - 0.5 * px, 3, px);
      }
      c.font = (11 * px) + 'px -apple-system, Segoe UI, sans-serif';
      c.fillStyle = 'rgba(233,185,73,0.85)';
      c.fillText('4 × 4 in sewing field (100 × 100 mm)', -FIELD_MM / 2, FIELD_MM / 2 + 14 * px);
      c.restore();
    }
    function roundRect(c, x, y, w, hh, r) { c.beginPath(); c.moveTo(x + r, y); c.arcTo(x + w, y, x + w, y + hh, r); c.arcTo(x + w, y + hh, x, y + hh, r); c.arcTo(x, y + hh, x, y, r); c.arcTo(x, y, x + w, y, r); c.closePath(); }

    function drawDesignBox(t) {
      var d = design(), px = 1 / t.s, c = ctx;
      setWorld(c, t);
      var over = d.width_mm > FIELD_MM + 0.05 || d.height_mm > FIELD_MM + 0.05;
      c.strokeStyle = over ? 'rgba(239,91,91,0.9)' : 'rgba(90,162,255,0.55)';
      c.lineWidth = px; c.setLineDash([3 * px, 3 * px]);
      c.strokeRect(-d.width_mm / 2, -d.height_mm / 2, d.width_mm, d.height_mm);
      c.setLineDash([]);
      c.font = (11 * px) + 'px -apple-system, Segoe UI, sans-serif';
      c.fillStyle = over ? '#ff8a8a' : 'rgba(156,198,255,0.9)';
      c.fillText(fmt(d.width_mm, 1) + ' × ' + fmt(d.height_mm, 1) + ' mm', -d.width_mm / 2, -d.height_mm / 2 - 5 * px);
    }

    function totalStitches() {
      if (!S.result) return 0;
      var n = 0;
      S.result.preview.forEach(function (b) { b.runs.forEach(function (r) { n += r.length / 2; }); });
      return n;
    }

    function drawStitches(c, t, mode, limit) {
      var px = 1 / t.s, drawn = 0, prevEnd = null;
      var blocks = S.result.preview;
      var wThread = Math.max(0.36, 0.9 * px);
      for (var bi = 0; bi < blocks.length; bi++) {
        var b = blocks[bi];
        for (var ri = 0; ri < b.runs.length; ri++) {
          var run = b.runs[ri];
          if (drawn >= limit) return;
          if (mode === 'exact' && prevEnd && R.showJumps.checked) {
            c.strokeStyle = 'rgba(239,91,91,0.55)'; c.lineWidth = 0.8 * px; c.setLineDash([2 * px, 2 * px]);
            c.beginPath(); c.moveTo(prevEnd[0], prevEnd[1]); c.lineTo(run[0], run[1]); c.stroke(); c.setLineDash([]);
          }
          var n = Math.min(run.length / 2, limit - drawn);
          if (mode === 'exact') {
            c.strokeStyle = b.hex; c.lineWidth = Math.max(0.6 * px, 0.12);
            c.beginPath(); c.moveTo(run[0], run[1]);
            for (var i = 1; i < n; i++) c.lineTo(run[2 * i], run[2 * i + 1]);
            c.stroke();
            if (t.s > 9) {
              c.fillStyle = 'rgba(255,255,255,0.55)';
              for (var j = 0; j < n; j++) c.fillRect(run[2 * j] - px, run[2 * j + 1] - px, 2 * px, 2 * px);
            }
          } else {
            // Simulated thread: shadow, body, sheen.
            var passes = [[shade(b.hex, 0.45), wThread * 1.25, 0.55], [shade(b.hex, 0.92), wThread, 1], [shade(b.hex, 1.35), wThread * 0.32, 0.65]];
            for (var p = 0; p < passes.length; p++) {
              c.strokeStyle = passes[p][0]; c.lineWidth = passes[p][1]; c.globalAlpha = passes[p][2]; c.lineCap = 'round';
              var off = p === 0 ? 0.08 : (p === 2 ? -0.06 : 0);
              c.beginPath(); c.moveTo(run[0] + off, run[1] + off);
              for (var k = 1; k < n; k++) c.lineTo(run[2 * k] + off, run[2 * k + 1] + off);
              c.stroke();
            }
            c.globalAlpha = 1;
          }
          drawn += n;
          prevEnd = [run[2 * (n - 1)], run[2 * (n - 1) + 1]];
        }
      }
    }

    function garmentPath(kind, W) {
      // Simple garment silhouettes in mm, design centered on placement point (0,0).
      var p = new Path2D(), y0;
      if (kind === 'hat') {
        p.moveTo(-170, 70); p.bezierCurveTo(-170, -60, -90, -140, 0, -140); p.bezierCurveTo(90, -140, 170, -60, 170, 70); p.closePath();
        return { body: p, extra: function (c) { c.beginPath(); c.ellipse(0, 88, 210, 38, 0, Math.PI, 0, true); c.closePath(); c.fill(); c.stroke(); c.beginPath(); c.moveTo(0, -140); c.lineTo(0, 70); c.stroke(); c.beginPath(); c.arc(0, -136, 8, 0, 7); c.fill(); }, view: 420, cy: -10 };
      }
      // shirts: placement is wearer's left chest -> viewer's right
      var cx = -95, top = -170;
      p.moveTo(cx - 90, top); p.lineTo(cx - 260, top + 60); p.lineTo(cx - 330, top + 260); p.lineTo(cx - 240, top + 300);
      p.lineTo(cx - 205, top + 190); p.lineTo(cx - 205, top + 560); p.lineTo(cx + 205, top + 560); p.lineTo(cx + 205, top + 190);
      p.lineTo(cx + 240, top + 300); p.lineTo(cx + 330, top + 260); p.lineTo(cx + 260, top + 60); p.lineTo(cx + 90, top);
      if (kind === 'polo') { p.lineTo(cx + 40, top + 40); p.lineTo(cx - 40, top + 40); }
      else { p.quadraticCurveTo(cx, top + 70, cx - 90, top); }
      p.closePath();
      return { body: p, extra: function (c) {
        if (kind === 'polo') { c.beginPath(); c.moveTo(cx - 90, top); c.lineTo(cx - 20, top + 70); c.lineTo(cx, top + 40); c.lineTo(cx + 20, top + 70); c.lineTo(cx + 90, top); c.stroke(); c.strokeRect(cx - 14, top + 40, 28, 120); }
        else if (kind === 'sweatshirt') { c.lineWidth *= 3; c.beginPath(); c.moveTo(cx - 90, top + 4); c.quadraticCurveTo(cx, top + 78, cx + 90, top + 4); c.stroke(); c.beginPath(); c.moveTo(cx - 205, top + 520); c.lineTo(cx + 205, top + 520); c.stroke(); }
        else if (kind === 'denim') { c.beginPath(); c.moveTo(cx, top + 40); c.lineTo(cx, top + 560); c.stroke(); c.strokeRect(cx + 50, top + 120, 110, 110); c.strokeRect(cx - 160, top + 120, 110, 110); }
        else { c.beginPath(); c.moveTo(cx - 90, top + 6); c.quadraticCurveTo(cx, top + 76, cx + 90, top + 6); c.stroke(); }
      }, view: 760, cy: 110 };
    }

    function draw() {
      var c = ctx;
      c.setTransform(1, 0, 0, 1, 0, 0);
      c.clearRect(0, 0, cv.width, cv.height);
      if (!S.project) return;
      var t = viewXform();
      var mode = S.view;

      if (mode === 'sim') {
        if (S.simMode === 'garment') {
          var g = garmentPath(S.fabric);
          var s = Math.min(vw, vh) / g.view * S.zoom;
          var tg = { s: s, ox: vw / 2 + S.panX, oy: vh / 2 + S.panY - g.cy * s };
          setWorld(c, tg);
          c.fillStyle = '#0a0b0d'; c.fillRect(-2000, -2000, 4000, 4000);
          c.save();
          c.fillStyle = fabricPattern(S.fabric, S.fabric === 'denim' ? '#3a5784' : S.gcolor);
          c.strokeStyle = luminance(S.gcolor) > 0.5 && S.fabric !== 'denim' ? 'rgba(0,0,0,0.25)' : 'rgba(255,255,255,0.18)';
          c.lineWidth = 2;
          c.fill(g.body); c.stroke(g.body);
          c.save(); c.clip(g.body);
          var grad = c.createLinearGradient(-400, 0, 300, 0);
          grad.addColorStop(0, 'rgba(0,0,0,0.25)'); grad.addColorStop(0.5, 'rgba(255,255,255,0.05)'); grad.addColorStop(1, 'rgba(0,0,0,0.3)');
          c.fillStyle = grad; c.fillRect(-600, -400, 1200, 1200);
          c.restore();
          c.fillStyle = fabricPattern(S.fabric, S.fabric === 'denim' ? '#3a5784' : S.gcolor);
          g.extra(c);
          c.restore();
          if (S.result) drawStitches(c, tg, 'sim', Infinity);
          return;
        }
        // flat fabric swatch filling the view
        setWorld(c, t);
        c.save();
        c.fillStyle = fabricPattern(S.fabric, S.fabric === 'denim' ? '#3a5784' : S.gcolor);
        var span = 2000 / t.s;
        c.fillRect(-span, -span, 2 * span, 2 * span);
        var vg = c.createRadialGradient(0, 0, 20, 0, 0, 160);
        vg.addColorStop(0, 'rgba(255,255,255,0.04)'); vg.addColorStop(1, 'rgba(0,0,0,0.35)');
        c.fillStyle = vg; c.fillRect(-span, -span, 2 * span, 2 * span);
        c.restore();
        if (S.result) drawStitches(c, t, 'sim', Math.round(totalStitches() * S.sew));
        return;
      }

      drawHoop(t);
      setWorld(c, t);
      if (mode === 'artwork' && S.artImg) {
        var bx = S.project.analysis.art_bbox, sc = design().scale_mm_per_px;
        var o0 = artToMm(0, 0);
        c.imageSmoothingQuality = 'high';
        c.drawImage(S.artImg, o0[0], o0[1], S.artImg.naturalWidth * sc, S.artImg.naturalHeight * sc);
        void bx;
      }
      if (mode === 'objects') {
        S.project.objects.forEach(function (o) {
          if (!S.paths[o.id]) return;
          c.globalAlpha = o.enabled === false ? 0.15 : (S.selected && S.selected !== o.id ? 0.55 : 1);
          c.fillStyle = (o.thread && o.thread.hex) || '#888';
          c.fill(S.paths[o.id], 'evenodd');
        });
        c.globalAlpha = 1;
        if (S.selected && S.paths[S.selected]) {
          c.lineWidth = 2 / t.s; c.strokeStyle = '#e9b949'; c.stroke(S.paths[S.selected]);
          c.lineWidth = 5 / t.s; c.strokeStyle = 'rgba(233,185,73,0.25)'; c.stroke(S.paths[S.selected]);
        }
      }
      if (mode === 'stitches' && S.result) {
        drawStitches(c, t, 'exact', Math.round(totalStitches() * S.sew));
      }
      drawDesignBox(t);
    }

    // ----- pan / zoom / pick -----
    var drag = null;
    cv.addEventListener('pointerdown', function (e) {
      cv.setPointerCapture(e.pointerId);
      drag = { x: e.clientX, y: e.clientY, px: S.panX, py: S.panY, moved: false };
      cv.classList.add('panning');
    });
    cv.addEventListener('pointermove', function (e) {
      if (!drag) return;
      var dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
      S.panX = drag.px + dx; S.panY = drag.py + dy; draw();
    });
    cv.addEventListener('pointerup', function (e) {
      cv.classList.remove('panning');
      if (drag && !drag.moved && S.project && (S.view === 'objects' || S.view === 'artwork')) pick(e);
      drag = null;
    });
    cv.addEventListener('wheel', function (e) {
      if (!S.project) return;
      e.preventDefault();
      var r = cv.getBoundingClientRect(), mx = e.clientX - r.left - vw / 2 - S.panX, my = e.clientY - r.top - vh / 2 - S.panY;
      var f = Math.exp(-e.deltaY * 0.0015), nz = Math.max(0.3, Math.min(14, S.zoom * f)); f = nz / S.zoom;
      S.panX -= mx * (f - 1); S.panY -= my * (f - 1); S.zoom = nz; draw();
    }, { passive: false });
    function pick(e) {
      var r = cv.getBoundingClientRect(), t = viewXform();
      setWorld(ctx, t);
      var x = (e.clientX - r.left) * dpr, y = (e.clientY - r.top) * dpr, hit = null;
      for (var i = S.project.objects.length - 1; i >= 0; i--) {
        var o = S.project.objects[i];
        if (S.paths[o.id] && ctx.isPointInPath(S.paths[o.id], x, y, 'evenodd')) { hit = o.id; break; }
      }
      select(hit);
    }
    $$(app, '[data-zoom]').forEach(function (b) {
      b.addEventListener('click', function () {
        var z = b.getAttribute('data-zoom');
        if (z === 'fit') { S.zoom = 1; S.panX = S.panY = 0; } else S.zoom = Math.max(0.3, Math.min(14, S.zoom * (z === 'in' ? 1.25 : 0.8)));
        draw();
      });
    });

    // ----- left panel -----
    function renderLeft() {
      $$(app, '[data-ltab]').forEach(function (b) { b.classList.toggle('on', b.getAttribute('data-ltab') === S.ltab); });
      if (!S.project) { R.left.innerHTML = '<div class="zes-sec"><p class="zes-hint">Upload artwork to see its objects, sewing sequence and thread colors here.</p></div>'; return; }
      var html = '';
      if (S.ltab === 'objects') {
        html += '<ul class="zes-list" data-ref="objlist">' + S.project.objects.map(function (o) {
          return '<li class="zes-obj' + (o.id === S.selected ? ' sel' : '') + (o.enabled === false ? ' off' : '') + '" data-obj="' + o.id + '">' +
            '<span></span><span class="zes-sw" style="background:' + h(o.thread.hex) + '"></span>' +
            '<span class="zes-obj-name">' + h(o.name) + '<small>' + fmt(o.area_mm2, 0) + ' mm² · ' + (o.width_mm < 15 ? fmt(o.width_mm, 1) + ' mm wide' : 'large area') + '</small></span>' +
            '<span class="zes-kind">' + h(o.kind === 'auto' ? 'Auto · ' + o.resolved_kind : o.resolved_kind) + '</span>' +
            '<button class="zes-iconbtn" data-toggle="' + o.id + '" aria-label="' + (o.enabled === false ? 'Include' : 'Exclude') + ' object">' + (o.enabled === false ? ICON.eyeoff : ICON.eye) + '</button></li>';
        }).join('') + '</ul>';
        html += '<div class="zes-sec" style="border:0"><p class="zes-note">Click an object here or on the canvas to edit its stitches. Hidden objects are not sewn.</p></div>';
      } else if (S.ltab === 'sequence') {
        var steps = [], last = null;
        S.project.order.forEach(function (id) {
          var o = objById(id); if (!o) return;
          if (!last || last.hex !== o.thread.hex) { last = { hex: o.thread.hex, name: o.thread.name, items: [] }; steps.push(last); }
          last.items.push(o);
        });
        html += '<div class="zes-list">' + steps.map(function (s, si) {
          return '<div class="zes-seq-step"><span class="zes-sw" style="width:12px;height:12px;border-radius:3px;background:' + h(s.hex) + '"></span>Color ' + (si + 1) + ' · ' + h(s.name) + '</div>' +
            s.items.map(function (o) {
              return '<div class="zes-obj' + (o.id === S.selected ? ' sel' : '') + (o.enabled === false ? ' off' : '') + '" draggable="true" data-seq="' + o.id + '" data-obj="' + o.id + '">' +
                '<span class="zes-grip" aria-hidden="true">⋮⋮</span><span class="zes-sw" style="background:' + h(o.thread.hex) + '"></span>' +
                '<span class="zes-obj-name">' + h(o.name) + '</span><button class="zes-iconbtn" data-move="up" data-id="' + o.id + '" aria-label="Sew earlier">' + ICON.up + '</button>' +
                '<button class="zes-iconbtn" data-move="down" data-id="' + o.id + '" aria-label="Sew later">' + ICON.down + '</button></div>';
            }).join('');
        }).join('') + '</div>';
        html += '<div class="zes-sec" style="border:0"><p class="zes-note">Drag to change sewing order. Objects next to each other with the same thread are sewn without a color change. ' + steps.length + ' color step' + (steps.length === 1 ? '' : 's') + '.</p></div>';
      } else {
        html += '<div class="zes-list">' + S.project.analysis.colors.map(function (c) {
          var th = c.thread_override || c.thread;
          var open = S.openPalette === c.index;
          return '<div class="zes-thread"><span class="zes-sw" style="background:' + h(th.hex) + '"></span>' +
            '<div><b style="font-weight:550">' + h(th.name) + '</b><small>Brother #' + h(th.catalog) + ' · artwork ' + h(c.source_hex) + '</small></div>' +
            '<button class="zes-btn sm" data-palette="' + c.index + '">' + (open ? 'Close' : 'Change') + '</button></div>' +
            (open ? '<div class="zes-palette">' + S.cfg.palette.map(function (p) { return '<button title="' + h(p.name + ' #' + p.catalog) + '" data-setcolor="' + c.index + '" data-hex="' + p.hex + '" class="' + (p.hex === th.hex ? 'on' : '') + '" style="background:' + p.hex + '"></button>'; }).join('') + '</div>' : '');
        }).join('') + '</div>';
        html += '<div class="zes-sec" style="border:0"><p class="zes-note">Colors are matched to the Brother embroidery thread chart your SE600 displays. Change one to recolor every object that uses it.</p></div>';
      }
      R.left.innerHTML = html;
    }

    // ----- right panel -----
    function rangeField(key, label, min, max, step, val, unit) {
      return '<div class="zes-field"><div class="zes-field-head"><span>' + label + '</span><output data-out="' + key + '">' + fmt(val, step < 1 ? (step < 0.1 ? 2 : 1) : 0) + (unit || '') + '</output></div>' +
        '<input type="range" class="zes-range" data-set="' + key + '" min="' + min + '" max="' + max + '" step="' + step + '" value="' + val + '" data-unit="' + (unit || '') + '"></div>';
    }
    function renderRight() {
      if (!S.project) { R.right.innerHTML = '<div class="zes-sec"><h3>How it works</h3><ol class="zes-note" style="padding-left:18px;margin:0;line-height:1.9;color:var(--muted)"><li>Upload your logo</li><li>We separate it into thread colors and shapes</li><li>Choose the size (max 4 × 4 in)</li><li>Real stitches are generated by the embroidery engine</li><li>Fine-tune stitch types and settings</li><li>Preview on fabric</li><li>Download a validated PES for your Brother SE600</li></ol></div>'; return; }
      var d = design(), tf = S.cfg.tier_features || {};
      var unitIn = S.units === 'in';
      var wv = unitIn ? mmToIn(d.width_mm) : d.width_mm, hv = unitIn ? mmToIn(d.height_mm) : d.height_mm;
      var over = d.width_mm > FIELD_MM + 0.05 || d.height_mm > FIELD_MM + 0.05;
      var html = '<div class="zes-sec"><h3>Design size <div class="zes-seg" style="text-transform:none;letter-spacing:0"><button data-units="mm" class="' + (unitIn ? '' : 'on') + '">mm</button><button data-units="in" class="' + (unitIn ? 'on' : '') + '">in</button></div></h3>' +
        '<div class="zes-row"><label class="zes-grow"><span class="zes-label">Width</span><div class="zes-unit"><input class="zes-input" type="number" data-size="w" step="' + (unitIn ? 0.05 : 0.5) + '" min="0" value="' + (unitIn ? wv.toFixed(2) : wv.toFixed(1)) + '"><span>' + S.units + '</span></div></label>' +
        '<label class="zes-grow"><span class="zes-label">Height</span><div class="zes-unit"><input class="zes-input" type="number" data-size="h" step="' + (unitIn ? 0.05 : 0.5) + '" min="0" value="' + (unitIn ? hv.toFixed(2) : hv.toFixed(1)) + '"><span>' + S.units + '</span></div></label></div>' +
        '<div class="zes-row"><button class="zes-btn sm" data-act="fit">Fit 4 × 4 in field</button><span class="zes-note" style="margin:0">Proportions locked</span></div>' +
        (over ? '<p class="zes-verdict bad" style="margin-top:10px">Larger than the SE600 field (100 × 100 mm). Reduce the size.</p>' : '') +
        '</div>';

      var o = S.selected && objById(S.selected);
      if (o) {
        var s = o.settings, k = o.resolved_kind, adv = !!tf.advanced;
        html += '<div class="zes-sec"><h3>Object · ' + h(o.name) + '<button class="zes-link" data-act="deselect">Done</button></h3>' +
          '<div class="zes-field"><span class="zes-label">Stitch type</span><select class="zes-select" data-kind>' +
          ['auto', 'fill', 'satin', 'running', 'zigzag', 'applique'].map(function (kk) {
            var dis = kk === 'applique' && !tf.applique;
            return '<option value="' + kk + '"' + (o.kind === kk ? ' selected' : '') + (dis ? ' disabled' : '') + '>' + KIND_LABEL[kk] + (kk === 'auto' ? ' (' + KIND_LABEL[o.resolved_kind] + ')' : '') + (dis ? ' · Pro' : '') + '</option>';
          }).join('') + '</select></div>';
        if (k === 'fill') {
          var fullOn = Math.abs(s.angle) < 0.5 && Math.abs(s.density_mm - 0.20) < 0.01 && Math.abs(s.stitch_length_mm - 4) < 0.05;
          html += '<div class="zes-field"><span class="zes-label">Preset</span><div class="zes-seg"><button data-preset="full" class="' + (fullOn ? 'on' : '') + '">Full coverage (fleece)</button><button data-preset="standard" class="' + (fullOn ? '' : 'on') + '">Standard</button></div>' +
            '<span class="zes-note" style="margin-top:4px">Full coverage: 0° rows, 0.20 mm spacing, 4.0 mm stitches (matches a commercial Brother fill). Use cut-away stabilizer and water-soluble topping on fleece and knits.</span></div>';
          html += rangeField('angle', 'Fill angle', -90, 90, 1, s.angle, '°') + rangeField('density_mm', 'Row spacing (density)', 0.2, 1.0, 0.05, s.density_mm, ' mm') +
            rangeField('stitch_length_mm', 'Stitch length', 2, 5, 0.1, s.stitch_length_mm, ' mm');
          if (adv) html += '<div class="zes-field"><span class="zes-label">Underlay</span><select class="zes-select" data-setsel="underlay">' + [['edge+tatami', 'Edge run + tatami'], ['edge', 'Edge run'], ['tatami', 'Tatami'], ['none', 'None']].map(function (u) { return '<option value="' + u[0] + '"' + (s.underlay === u[0] ? ' selected' : '') + '>' + u[1] + '</option>'; }).join('') + '</select></div>' +
            rangeField('pull_comp_mm', 'Pull compensation', 0, 0.8, 0.05, s.pull_comp_mm, ' mm');
        } else if (k === 'satin') {
          html += rangeField('density_mm', 'Satin spacing (density)', 0.3, 1.0, 0.05, s.density_mm, ' mm');
          if (adv) html += '<div class="zes-field"><span class="zes-label">Underlay</span><select class="zes-select" data-setsel="underlay">' + [['auto', 'Automatic'], ['center+edge', 'Center + edge walk'], ['edge', 'Edge walk'], ['center', 'Center walk'], ['none', 'None']].map(function (u) { return '<option value="' + u[0] + '"' + (s.underlay === u[0] ? ' selected' : '') + '>' + u[1] + '</option>'; }).join('') + '</select></div>' +
            rangeField('pull_comp_mm', 'Pull compensation', 0, 0.8, 0.05, s.pull_comp_mm, ' mm');
        } else if (k === 'running') {
          html += rangeField('stitch_length_mm', 'Stitch length', 1.5, 4, 0.1, s.stitch_length_mm, ' mm') +
            '<div class="zes-field"><span class="zes-label">Style</span><div class="zes-seg"><button data-rep="1" class="' + (s.repeats >= 3 ? '' : 'on') + '">Single run</button><button data-rep="3" class="' + (s.repeats >= 3 ? 'on' : '') + '">Bean (triple)</button></div></div>';
        } else if (k === 'zigzag') {
          html += rangeField('density_mm', 'Zigzag spacing', 0.6, 3, 0.1, s.density_mm, ' mm') + rangeField('width_mm', 'Width (wide shapes)', 1, 5, 0.1, s.width_mm, ' mm');
        } else if (k === 'applique') {
          html += rangeField('border_width_mm', 'Cover satin width', 2, 5, 0.1, s.border_width_mm, ' mm') + rangeField('density_mm', 'Cover density', 0.3, 0.8, 0.05, s.density_mm, ' mm') +
            '<p class="zes-note">Sews a placement line, stops for you to lay the fabric, sews a tack-down, stops for trimming, then covers the edge with satin.</p>';
        }
        html += '<div class="zes-field"><span class="zes-label">Thread for this object</span><div class="zes-row"><span class="zes-sw" style="background:' + h(o.thread.hex) + '"></span><span class="zes-grow">' + h(o.thread.name) + ' <small style="color:var(--dim)">#' + h(o.thread.catalog) + '</small></span><button class="zes-btn sm" data-act="objPalette">Change</button></div>' +
          (S.openPalette === 'obj' ? '<div class="zes-palette" style="margin:8px 0 0">' + S.cfg.palette.map(function (p) { return '<button title="' + h(p.name + ' #' + p.catalog) + '" data-objhex="' + p.hex + '" style="background:' + p.hex + '"></button>'; }).join('') + '</div>' : '') + '</div>' +
          (adv ? '' : '<p class="zes-note">Underlay, pull compensation and applique are available with Personal or Professional access.</p>') +
          '</div>';
      } else {
        html += '<div class="zes-sec"><h3>Artwork analysis</h3>' +
          '<div class="zes-field"><span class="zes-label">Thread colors (max)</span><select class="zes-select" data-ana="max_colors">' + [1, 2, 3, 4, 5, 6, 8, 10, 12, 15].filter(function (n) { return n <= (tf.max_colors || 8); }).map(function (n) { return '<option' + ((S.project.analysis.options.max_colors || 6) === n ? ' selected' : '') + '>' + n + '</option>'; }).join('') + '</select></div>' +
          '<div class="zes-field"><span class="zes-label">Detail</span><select class="zes-select" data-ana="detail">' + [['simple', 'Simple (drops small specks)'], ['standard', 'Standard'], ['fine', 'Fine (keeps small details)']].map(function (o2) { return '<option value="' + o2[0] + '"' + ((S.project.analysis.options.detail || 'standard') === o2[0] ? ' selected' : '') + '>' + o2[1] + '</option>'; }).join('') + '</select></div>' +
          '<div class="zes-row" style="margin-top:12px"><button class="zes-btn sm" data-act="reanalyze">Re-analyze artwork</button></div>' +
          '<p class="zes-note">' + S.project.objects.length + ' objects in ' + S.project.analysis.colors.length + ' colors. Background: ' + h({ transparent: 'transparent (from file)', 'border-color': 'removed (solid color around the edge)', none: 'none detected' }[S.project.analysis.background_mode]) + '. Re-analyzing resets object edits.</p></div>';
      }

      var r = S.result, stale = r && r.stale;
      html += '<div class="zes-sec"><button class="zes-btn primary block' + (!r || stale ? ' pulse' : '') + '" data-act="digitize">' + ICON.stitch + (r ? ' Regenerate stitches' : ' Generate stitches') + '</button>' +
        '<p class="zes-note">Stitches are produced by the server-side embroidery engine, then the PES is written and checked against the SE600 profile.</p></div>';

      html += '<div class="zes-sec zes-download"><h3>Validation &amp; download</h3>';
      if (!r) {
        html += '<p class="zes-hint">Generate stitches to validate the file and unlock downloads.</p>';
      } else {
        var st = r.stats, v = r.validation;
        html += stale ? '<div class="zes-verdict stale">Settings changed since the last generation. Regenerate to update the file.</div>'
          : (v.valid ? '<div class="zes-verdict ok">✓ Valid Brother SE600 PES file</div>' : '<div class="zes-verdict bad">✕ Not ready: ' + h(v.errors[0] || 'validation failed') + '</div>');
        html += '<div class="zes-stats" style="margin-top:10px">' +
          '<div class="zes-stat"><small>Stitches</small><b>' + fmt(st.stitch_count) + '</b></div>' +
          '<div class="zes-stat"><small>Size</small><b>' + fmt(st.width_mm, 1) + ' × ' + fmt(st.height_mm, 1) + '</b><small>mm · ' + fmt(st.width_in, 2) + ' × ' + fmt(st.height_in, 2) + ' in</small></div>' +
          '<div class="zes-stat"><small>Thread colors</small><b>' + st.threads.length + '</b><small>' + st.color_changes + ' color change' + (st.color_changes === 1 ? '' : 's') + '</small></div>' +
          '<div class="zes-stat"><small>Est. run time</small><b>' + fmt(st.time_estimate_min, 0) + ' min</b><small>' + st.jump_count + ' jumps</small></div></div>';
        var sc = v.size_check;
        if (sc) {
          var pass = sc.status === 'PASS' && !stale;
          html += '<div class="zes-verify' + (pass ? ' ok' : ' bad') + '"><div class="zes-verify-head"><b>Export size verification</b><span>' + (stale ? 'STALE' : sc.status) + '</span></div>' +
            '<table><tr><th></th><th>Width</th><th>Height</th></tr>' +
            '<tr><td>Requested</td><td>' + fmt(sc.requested_width_mm, 1) + ' mm</td><td>' + fmt(sc.requested_height_mm, 1) + ' mm</td></tr>' +
            '<tr><td>Actual PES</td><td>' + fmt(sc.actual_width_mm, 1) + ' mm</td><td>' + fmt(sc.actual_height_mm, 1) + ' mm</td></tr>' +
            '<tr><td>Difference</td><td>' + (sc.width_diff_mm > 0 ? '+' : '') + fmt(sc.width_diff_mm, 1) + ' mm</td><td>' + (sc.height_diff_mm > 0 ? '+' : '') + fmt(sc.height_diff_mm, 1) + ' mm</td></tr></table>' +
            '<small>Actual size is read from the downloaded PES stitch data, the same data the SE600 reads. Allowed: ±' + fmt(sc.tolerance_mm[sc.controlling], 1) + ' mm on the ' + sc.controlling + ' you set, ±' + fmt(sc.tolerance_mm[sc.controlling === 'width' ? 'height' : 'width'], 1) + ' mm on the other.' +
            (v.machine_view ? ' Center offset ' + fmt(v.machine_view.center_mm[0], 1) + ', ' + fmt(v.machine_view.center_mm[1], 1) + ' mm.' : '') + '</small></div>';
        }
        html += '<ul class="zes-seqlist">' + st.threads.map(function (t) { return '<li><span>' + t.step + '</span><span class="zes-sw" style="background:' + h(t.hex) + '"></span><span>' + h(t.name) + (t.label ? ' <small>· stop</small>' : '') + '</span><small>' + fmt(t.stitches) + '</small></li>'; }).join('') + '</ul>';
        html += '<ul class="zes-checks">' + v.checks.map(function (c) { var cls = c.ok ? 'ok' : (c.level === 'warning' ? 'warn' : 'err'); return '<li><span class="' + cls + '">' + (c.ok ? '✓' : (c.level === 'warning' ? '!' : '✕')) + '</span><span><b>' + h(c.label) + '</b>' + (c.detail ? ' · ' + h(c.detail) : '') + '</span></li>'; }).join('') + '</ul>';
        var ok = v.valid && !stale;
        html += '<div class="zes-dl">' +
          '<button class="zes-btn primary block" data-act="dlPes"' + (ok ? '' : ' disabled') + '>' + ICON.dl + ' Download PES file</button>' +
          '<div class="zes-row"><button class="zes-btn block" data-act="dlPreview"' + (ok ? '' : ' disabled') + '>' + ICON.dl + ' Preview image</button><button class="zes-btn block" data-act="dlSpec"' + (ok ? '' : ' disabled') + '>' + ICON.file + ' Spec sheet</button></div>' +
          '<button class="zes-btn block ghost" data-act="saveProject">' + ICON.save + (S.project.saved ? ' Saved · keep up to date' : ' Save project') + '</button></div>';
        html += '<p class="zes-note">Engine: ' + (r.engine === 'inkstitch' ? 'Ink/Stitch' : 'Zaahi native') + '. ' + h(st.time_basis) + '.' + (r.notes && r.notes.length ? ' ' + h(r.notes.join(' ')) : '') + ' Always test-sew on scrap fabric first.</p>';
      }
      html += '</div>';
      R.right.innerHTML = html;
    }

    function renderViewChrome() {
      $$(R.views, 'button').forEach(function (b) { b.classList.toggle('on', b.getAttribute('data-view') === S.view); });
      var hasRes = !!S.result;
      R.simtools.classList.toggle('zes-hidden', S.view !== 'sim');
      R.fabricbar.classList.toggle('zes-hidden', S.view !== 'sim');
      R.jumpsToggle.classList.toggle('zes-hidden', S.view !== 'stitches');
      R.sewbar.classList.toggle('zes-hidden', !(hasRes && (S.view === 'stitches' || (S.view === 'sim' && S.simMode === 'swatch'))));
      $$(R.simmode, 'button').forEach(function (b) { b.classList.toggle('on', b.getAttribute('data-sim') === S.simMode); });
      $$(R.fabrics, 'button').forEach(function (b) { b.classList.toggle('on', b.getAttribute('data-fabric') === S.fabric); });
      $$(R.gcolors, 'button').forEach(function (b) { b.classList.toggle('on', b.getAttribute('data-gcolor') === S.gcolor); });
      R.gcolors.classList.toggle('zes-hidden', S.fabric === 'denim');
      var b = R.badge;
      if (S.view === 'stitches') { b.className = 'zes-badge exact'; b.textContent = hasRes ? 'Exact stitch data · read from the PES file' : 'No stitches yet · generate stitches'; }
      else if (S.view === 'sim') { b.className = 'zes-badge sim'; b.textContent = hasRes ? 'Simulated preview · appearance approximation' : 'Simulation · generate stitches first'; }
      else if (S.view === 'artwork') { b.className = 'zes-badge art'; b.textContent = 'Original artwork'; }
      else { b.className = 'zes-badge art'; b.textContent = 'Objects · from artwork analysis'; }
      R.staleBadge.classList.toggle('zes-hidden', !(S.result && S.result.stale && (S.view === 'stitches' || S.view === 'sim')));
      updateSewOut();
    }
    function updateSewOut() {
      if (!S.result) return;
      var tot = totalStitches();
      R.sewOut.textContent = fmt(Math.round(tot * S.sew)) + ' / ' + fmt(tot) + ' stitches';
    }
    function renderAll() {
      R.drop.classList.toggle('zes-hidden', !!S.project);
      app.querySelector('.zes-zoom').classList.toggle('zes-hidden', !S.project);
      R.badge.classList.toggle('zes-hidden', !S.project);
      R.newBtn.classList.toggle('zes-hidden', !S.project);
      app.querySelector('.zes-toolbar').classList.toggle('zes-hidden', !S.project);
      app.querySelector('.zes-mobile-tabs').style.display = S.project ? '' : 'none';
      R.tier.textContent = (S.cfg && S.cfg.tier_features && S.cfg.tier_features.label) || 'Customer';
      renderSteps(); renderLeft(); renderRight(); renderViewChrome(); draw();
    }

    // ----- actions -----
    function setProject(p, keepResult) {
      var hadSel = S.selected;
      S.project = p;
      S.result = p.result || (keepResult ? S.result : null);
      if (S.result && p.result) S.result.stale = p.result.stale;
      S.selected = hadSel && objById(hadSel) ? hadSel : null;
      buildPaths();
      ssSet(SESSION_KEY, { pid: S.pid, token: S.token });
      renderAll();
    }
    function loadImages() {
      ['original', 'separation'].forEach(function (w) {
        api('/api/v1/projects/' + S.pid + '/artwork/' + w, { blob: true }).then(function (res) {
          var img = new Image();
          img.onload = function () { if (w === 'original') S.artImg = img; else S.sepImg = img; draw(); };
          img.src = URL.createObjectURL(res.blob);
        }).catch(function () { /* optional */ });
      });
    }
    function upload(file) {
      if (!file) return;
      var max = (S.cfg ? S.cfg.max_upload_mb : 15) * 1024 * 1024;
      if (!/\.(png|jpe?g|svg|pdf)$/i.test(file.name)) { toast('Please upload a PNG, JPG, SVG or PDF file.', 'err'); return; }
      if (file.size > max) { toast('That file is larger than ' + (S.cfg ? S.cfg.max_upload_mb : 15) + ' MB.', 'err'); return; }
      var fd = new FormData();
      fd.append('file', file, file.name);
      fd.append('max_colors', R.upColors.value);
      fd.append('detail', R.upDetail.value);
      busy('Analyzing artwork…', 'Separating colors and finding stitchable shapes');
      S.token = null;
      api('/api/v1/projects', { method: 'POST', body: fd, auth: false }).then(function (p) {
        S.pid = p.project_id; S.token = p.token; S.view = 'objects'; S.zoom = 1; S.panX = S.panY = 0; S.artImg = S.sepImg = null;
        setProject(p);
        loadImages();
        return digitize(true);
      }).catch(fail);
    }
    function digitize(first) {
      busy(first ? 'Generating stitches…' : 'Regenerating stitches…', 'Running the embroidery engine and validating the PES');
      return api('/api/v1/projects/' + S.pid + '/digitize', { method: 'POST' }).then(function (r) {
        S.result = r; S.sew = 1; R.sew.value = 1000;
        if (S.view === 'objects' || S.view === 'artwork') S.view = 'stitches';
        busy(); renderAll();
        toast(r.validation.valid ? 'Stitches generated and the PES passed SE600 validation.' : 'Stitches generated, but the file is not valid yet: ' + (r.validation.errors[0] || ''), r.validation.valid ? 'ok' : 'err');
      }).catch(fail);
    }
    var patchObj = debounce(function (id, body) {
      api('/api/v1/projects/' + S.pid + '/objects/' + id, { method: 'PATCH', body: body }).then(function (p) { setProject(p, true); }).catch(fail);
    }, 250);
    var pendingSettings = {};
    var flushSettings = debounce(function (id) {
      var body = { settings: pendingSettings }; pendingSettings = {};
      api('/api/v1/projects/' + S.pid + '/objects/' + id, { method: 'PATCH', body: body }).then(function (p) { setProject(p, true); }).catch(fail);
    }, 350);
    function select(id) {
      S.selected = id; S.openPalette = null;
      renderLeft(); renderRight(); draw();
      if (id && app.getAttribute('data-mtab') === 'objects' && app.offsetWidth < 940) setMtab('design');
    }
    function setMtab(t) {
      app.setAttribute('data-mtab', t);
      $$(app, '.zes-mobile-tabs button').forEach(function (b) { b.classList.toggle('on', b.getAttribute('data-mtab') === t); });
    }
    function setSize(which, value) {
      var v = parseFloat(value); if (!(v > 0)) return;
      var mm = S.units === 'in' ? v * 25.4 : v;
      var body = which === 'w' ? { width_mm: mm } : { height_mm: mm };
      api('/api/v1/projects/' + S.pid + '/design', { method: 'PATCH', body: body }).then(function (p) { setProject(p, true); }).catch(fail);
    }
    function download(path, fallbackName) {
      busy('Preparing download…');
      api('/api/v1/projects/' + S.pid + path, { blob: true }).then(function (res) {
        busy(); saveBlob(res.blob, res.name || fallbackName);
      }).catch(fail);
    }
    function saveBlob(blob, name) {
      var a = document.createElement('a');
      a.href = URL.createObjectURL(blob); a.download = name;
      document.body.appendChild(a); a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1500);
    }
    function downloadPreview() {
      // High-resolution simulated preview from the current view settings.
      var prevView = S.view, size = 1600;
      var off = document.createElement('canvas'); off.width = off.height = size;
      var saved = { cv: cv, ctx: ctx, dpr: dpr, vw: vw, vh: vh, zoom: S.zoom, px: S.panX, py: S.panY };
      cv = off; ctx = off.getContext('2d'); dpr = 1; vw = vh = size; S.zoom = 1; S.panX = S.panY = 0;
      if (S.view !== 'sim') S.view = 'sim';
      var sew = S.sew; S.sew = 1;
      draw();
      S.sew = sew;
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.fillStyle = 'rgba(0,0,0,0.55)'; ctx.fillRect(0, size - 44, size, 44);
      ctx.fillStyle = '#fff'; ctx.font = '20px -apple-system, Segoe UI, sans-serif';
      ctx.fillText('Simulated preview · ' + fmt(S.result.stats.width_mm, 1) + ' × ' + fmt(S.result.stats.height_mm, 1) + ' mm · ' + fmt(S.result.stats.stitch_count) + ' stitches · Zaahi Embroidery Studio', 18, size - 16);
      off.toBlob(function (b) { saveBlob(b, ((S.project.filename || 'design').replace(/\.[^.]+$/, '')) + '-preview.png'); });
      cv = saved.cv; ctx = saved.ctx; dpr = saved.dpr; vw = saved.vw; vh = saved.vh; S.zoom = saved.zoom; S.panX = saved.px; S.panY = saved.py; S.view = prevView;
      draw();
    }
    function saveProject() {
      api('/api/v1/projects/' + S.pid + '/save', { method: 'POST' }).then(function (r) {
        S.project.saved = true;
        var list = lsGet(STORE_KEY, []).filter(function (p) { return p.pid !== S.pid; });
        list.unshift({ pid: S.pid, token: S.token, name: S.project.filename, at: Date.now() });
        lsSet(STORE_KEY, list.slice(0, 12));
        renderRight();
        toast('Project saved in this browser for ' + Math.round(r.kept_days) + ' days.', 'ok');
      }).catch(fail);
    }
    function openProject(pid, token) {
      S.pid = pid; S.token = token;
      busy('Opening project…');
      return api('/api/v1/projects/' + pid).then(function (p) {
        busy(); S.view = p.result ? 'stitches' : 'objects'; setProject(p); loadImages();
      }).catch(function (e) {
        busy(); S.pid = S.token = null; ssSet(SESSION_KEY, null);
        if (e.status === 404 || e.status === 401) {
          lsSet(STORE_KEY, lsGet(STORE_KEY, []).filter(function (p) { return p.pid !== pid; }));
          renderRecent(); toast('That project is no longer available on the server.', 'err');
        } else fail(e);
      });
    }
    function renderRecent() {
      var list = lsGet(STORE_KEY, []);
      R.recent.classList.toggle('zes-hidden', !list.length);
      R.recent.innerHTML = '<h4>Saved projects</h4>' + list.map(function (p) {
        return '<button data-open="' + h(p.pid) + '"><span>' + h(p.name || 'Design') + '</span><small>' + new Date(p.at).toLocaleDateString() + '</small></button>';
      }).join('');
    }

    // ----- sew-out player -----
    var raf;
    function play() {
      if (S.playing) { S.playing = false; cancelAnimationFrame(raf); app.querySelector('[data-act=play]').textContent = '▶ Sew-out'; return; }
      S.playing = true; app.querySelector('[data-act=play]').textContent = '❚❚ Pause';
      if (S.sew >= 1) S.sew = 0;
      var last = performance.now();
      (function step(now) {
        if (!S.playing) return;
        S.sew = Math.min(1, S.sew + (now - last) / 9000); last = now;
        R.sew.value = Math.round(S.sew * 1000); updateSewOut(); draw();
        if (S.sew < 1) raf = requestAnimationFrame(step); else play();
      })(last);
    }

    // ----- events -----
    app.addEventListener('click', function (e) {
      var t = e.target.closest('button, [data-obj], [data-open], .zes-drop-zone');
      if (!t || !app.contains(t)) return;
      var act = t.getAttribute('data-act');
      if (t.classList.contains('zes-drop-zone') || act === 'browse') { e.stopPropagation(); R.file.click(); return; }
      if (t.hasAttribute('data-open')) { var it = lsGet(STORE_KEY, []).filter(function (p) { return p.pid === t.getAttribute('data-open'); })[0]; if (it) openProject(it.pid, it.token); return; }
      if (t.hasAttribute('data-toggle')) { e.stopPropagation(); var o = objById(t.getAttribute('data-toggle')); patchObj(o.id, { enabled: o.enabled === false }); return; }
      if (t.hasAttribute('data-move')) { e.stopPropagation(); moveObj(t.getAttribute('data-id'), t.getAttribute('data-move') === 'up' ? -1 : 1); return; }
      if (t.hasAttribute('data-ltab')) { S.ltab = t.getAttribute('data-ltab'); S.openPalette = null; renderLeft(); return; }
      if (t.hasAttribute('data-mtab')) { setMtab(t.getAttribute('data-mtab')); return; }
      if (t.hasAttribute('data-view')) { S.view = t.getAttribute('data-view'); S.zoom = 1; S.panX = S.panY = 0; renderViewChrome(); renderSteps(); draw(); return; }
      if (t.hasAttribute('data-sim')) { S.simMode = t.getAttribute('data-sim'); S.zoom = 1; S.panX = S.panY = 0; renderViewChrome(); draw(); return; }
      if (t.hasAttribute('data-fabric')) { S.fabric = t.getAttribute('data-fabric'); if (S.fabric === 'hat' && S.gcolor === GARMENT_COLORS[0]) S.gcolor = GARMENT_COLORS[1]; renderViewChrome(); draw(); return; }
      if (t.hasAttribute('data-gcolor')) { S.gcolor = t.getAttribute('data-gcolor'); renderViewChrome(); draw(); return; }
      if (t.hasAttribute('data-units')) { S.units = t.getAttribute('data-units'); renderRight(); return; }
      if (t.hasAttribute('data-palette')) { var idx = +t.getAttribute('data-palette'); S.openPalette = S.openPalette === idx ? null : idx; renderLeft(); return; }
      if (t.hasAttribute('data-setcolor')) {
        api('/api/v1/projects/' + S.pid + '/colors/' + t.getAttribute('data-setcolor'), { method: 'PATCH', body: { thread_hex: t.getAttribute('data-hex') } })
          .then(function (p) { S.openPalette = null; setProject(p, true); }).catch(fail); return;
      }
      if (t.hasAttribute('data-objhex')) { S.openPalette = null; patchObj(S.selected, { thread_hex: t.getAttribute('data-objhex') }); return; }
      if (t.hasAttribute('data-preset')) {
        var full = t.getAttribute('data-preset') === 'full';
        pendingSettings.angle = full ? 0 : 45; pendingSettings.density_mm = full ? 0.20 : 0.40; pendingSettings.stitch_length_mm = full ? 4.0 : 3.0;
        flushSettings(S.selected); return;
      }
      if (t.hasAttribute('data-rep')) { pendingSettings.repeats = +t.getAttribute('data-rep'); flushSettings(S.selected); return; }
      if (t.hasAttribute('data-obj') && !act) { select(t.getAttribute('data-obj') === S.selected ? null : t.getAttribute('data-obj')); return; }
      switch (act) {
        case 'digitize': digitize(false); break;
        case 'fit': fitField(); break;
        case 'deselect': select(null); break;
        case 'objPalette': S.openPalette = S.openPalette === 'obj' ? null : 'obj'; renderRight(); break;
        case 'reanalyze': reanalyze(); break;
        case 'dlPes': download('/export/pes', 'design.pes'); break;
        case 'dlSpec': download('/export/spec-sheet.pdf', 'spec-sheet.pdf'); break;
        case 'dlPreview': downloadPreview(); break;
        case 'saveProject': saveProject(); break;
        case 'play': play(); break;
        case 'access': R.modal.classList.add('on'); R.code.value = ''; R.code.focus(); break;
        case 'closeModal': R.modal.classList.remove('on'); break;
        case 'submitCode': submitCode(); break;
        case 'newProject':
          S.project = S.result = S.pid = S.token = S.selected = null; S.artImg = S.sepImg = null; S.view = 'objects';
          ssSet(SESSION_KEY, null); renderRecent(); renderAll(); break;
      }
    });
    app.addEventListener('input', function (e) {
      var t = e.target;
      if (t.hasAttribute('data-set')) {
        var key = t.getAttribute('data-set'), v = parseFloat(t.value), out = app.querySelector('[data-out="' + key + '"]');
        if (out) out.textContent = fmt(v, +t.step < 1 ? (+t.step < 0.1 ? 2 : 1) : 0) + t.getAttribute('data-unit');
        pendingSettings[key] = v; flushSettings(S.selected);
      } else if (t === R.sew) { S.sew = +t.value / 1000; updateSewOut(); draw(); }
    });
    app.addEventListener('change', function (e) {
      var t = e.target;
      if (t.hasAttribute('data-kind')) patchObj(S.selected, { kind: t.value });
      else if (t.hasAttribute('data-setsel')) { pendingSettings[t.getAttribute('data-setsel')] = t.value; flushSettings(S.selected); }
      else if (t.hasAttribute('data-size')) setSize(t.getAttribute('data-size'), t.value);
      else if (t === R.showJumps) draw();
      else if (t === R.file) { upload(t.files[0]); t.value = ''; }
    });
    R.code.addEventListener('keydown', function (e) { if (e.key === 'Enter') submitCode(); });
    R.dropzone.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); R.file.click(); } });
    ['dragenter', 'dragover'].forEach(function (ev) { R.drop.addEventListener(ev, function (e) { e.preventDefault(); R.dropzone.classList.add('over'); }); });
    ['dragleave', 'drop'].forEach(function (ev) { R.drop.addEventListener(ev, function (e) { e.preventDefault(); R.dropzone.classList.remove('over'); }); });
    R.drop.addEventListener('drop', function (e) { if (e.dataTransfer && e.dataTransfer.files[0]) upload(e.dataTransfer.files[0]); });

    // sequence drag & drop
    var dragId = null;
    R.left.addEventListener('dragstart', function (e) { var el = e.target.closest('[data-seq]'); if (!el) return; dragId = el.getAttribute('data-seq'); e.dataTransfer.effectAllowed = 'move'; try { e.dataTransfer.setData('text/plain', dragId); } catch (x) { /* IE */ } });
    R.left.addEventListener('dragover', function (e) { var el = e.target.closest('[data-seq]'); if (!el || !dragId) return; e.preventDefault(); $$(R.left, '.drag-over').forEach(function (x) { x.classList.remove('drag-over'); }); el.classList.add('drag-over'); });
    R.left.addEventListener('drop', function (e) {
      var el = e.target.closest('[data-seq]'); if (!el || !dragId) return; e.preventDefault();
      var target = el.getAttribute('data-seq'), order = S.project.order.filter(function (x) { return x !== dragId; });
      order.splice(order.indexOf(target), 0, dragId); dragId = null; setOrder(order);
    });
    R.left.addEventListener('dragend', function () { dragId = null; $$(R.left, '.drag-over').forEach(function (x) { x.classList.remove('drag-over'); }); });

    function moveObj(id, dir) {
      var order = S.project.order.slice(), i = order.indexOf(id), j = i + dir;
      if (j < 0 || j >= order.length) return;
      order[i] = order[j]; order[j] = id; setOrder(order);
    }
    function setOrder(order) {
      api('/api/v1/projects/' + S.pid + '/order', { method: 'PUT', body: { order: order } }).then(function (p) { setProject(p, true); }).catch(fail);
    }
    function fitField() {
      var d = design(), a = d.aspect, margin = 92;
      var body = a >= 1 ? { width_mm: margin } : { height_mm: margin };
      api('/api/v1/projects/' + S.pid + '/design', { method: 'PATCH', body: body }).then(function (p) { setProject(p, true); }).catch(fail);
    }
    function reanalyze() {
      var mc = +app.querySelector('[data-ana=max_colors]').value, det = app.querySelector('[data-ana=detail]').value;
      busy('Re-analyzing artwork…');
      api('/api/v1/projects/' + S.pid + '/analyze', { method: 'POST', body: { max_colors: mc, detail: det } }).then(function (p) {
        S.result = null; S.selected = null; setProject(p); loadImages(); return digitize(true);
      }).catch(fail);
    }
    function submitCode() {
      var code = R.code.value.trim(); if (!code) return;
      api('/api/v1/access', { method: 'POST', body: { code: code }, auth: false }).then(function (r) {
        S.access = { token: r.access_token, tier: r.tier }; lsSet(ACCESS_KEY, S.access);
        R.modal.classList.remove('on');
        return loadConfig().then(function () { toast('Unlocked ' + r.tier + ' access. It applies to new uploads.', 'ok'); renderAll(); });
      }).catch(fail);
    }
    function loadConfig() {
      return api('/api/v1/config', { auth: false }).then(function (c) {
        S.cfg = c; S.tier = c.tier;
        R.maxmb.textContent = 'up to ' + c.max_upload_mb + ' MB';
        R.privacy.textContent = 'Your artwork is private to this browser. Unsaved projects are deleted from our server after ' + Math.round(c.retention_hours) + ' hours; saved projects after ' + Math.round(c.saved_retention_days) + ' days.';
      });
    }

    // ----- start -----
    if (window.ResizeObserver) new ResizeObserver(function () { resize(); }).observe(R.stage);
    window.addEventListener('resize', resize);
    renderRecent();
    renderAll();
    resize();
    loadConfig().then(function () {
      renderAll();
      var sess = ssGet(SESSION_KEY);
      if (sess && sess.pid && sess.token) openProject(sess.pid, sess.token);
    }).catch(function (e) {
      toast(apiBase ? 'Cannot reach the embroidery server right now. Please try again shortly.' : e.message, 'err');
    });

    return { version: VERSION, upload: upload, open: openProject };
  }

  function mount(el, opts) {
    if (typeof el === 'string') el = document.querySelector(el);
    if (!el || el.__zes) return el && el.__zes;
    el.__zes = Studio(el, opts || {});
    return el.__zes;
  }
  window.ZaahiEmbroideryStudio = { version: VERSION, mount: mount };
  function auto() {
    var els = document.querySelectorAll('#zaahi-embroidery-studio, [data-zaahi-embroidery-studio]');
    for (var i = 0; i < els.length; i++) mount(els[i]);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', auto); else auto();
})();


This is the Plan.py:

"""Design plan: turns an analysed project + visitor settings into a list of
stitch objects in millimetres, in sewing order, with resolved stitch types.

Both engines (native and Ink/Stitch) work from this same plan.
"""
from __future__ import annotations

import copy

import numpy as np
from shapely.geometry import LineString, MultiPolygon, Polygon
from shapely.ops import unary_union

from .threads import thread_by_hex

KINDS = ("fill", "satin", "running", "zigzag", "applique")

DEFAULTS = {
    "fill": {"angle": 45.0, "density_mm": 0.40, "stitch_length_mm": 3.0, "underlay": "edge+tatami",
             "pull_comp_mm": 0.20},
    "satin": {"density_mm": 0.40, "underlay": "auto", "pull_comp_mm": 0.20},
    "running": {"stitch_length_mm": 2.5, "repeats": 1},
    "zigzag": {"density_mm": 1.20, "width_mm": 2.0},
    "applique": {"border_width_mm": 3.0, "density_mm": 0.45, "tackdown_inset_mm": 0.6},
}

LIMITS = {
    "angle": (-180, 180), "density_mm": (0.20, 3.0), "stitch_length_mm": (1.0, 7.0),
    "pull_comp_mm": (0.0, 1.0), "repeats": (1, 3), "width_mm": (0.8, 6.0),
    "border_width_mm": (1.5, 6.0), "tackdown_inset_mm": (0.2, 2.0),
}


def clamp_settings(s: dict) -> dict:
    out = {}
    for k, v in (s or {}).items():
        if k in LIMITS and v is not None:
            lo, hi = LIMITS[k]
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            out[k] = int(round(min(hi, max(lo, v)))) if k == "repeats" else min(hi, max(lo, v))
        elif k in ("underlay", "kind") and isinstance(v, str):
            out[k] = v[:24]
    return out


def auto_kind(obj: dict, scale: float) -> str:
    m = obj["metrics"]
    med = m["width_median_px"] * scale
    p90 = m["width_p90_px"] * scale
    band = m.get("band_ratio", 1.0)
    if med < 0.9:
        return "running"
    if p90 <= 7.0 and 0.55 <= band <= 1.7:
        return "satin"
    return "fill"


def satin_fits(region, branches, pull_comp: float = 0.2) -> bool:
    """Would satin columns along the skeleton stay inside the shape and cover it?

    Satin uses one width per column (Ink/Stitch). On shapes with serifs,
    flares or blocky corners the skeleton branches point into the corners and
    the columns spill outside the outline or leave gaps. Those shapes are
    sewn better, and at their true size, as tatami fill.
    """
    if region.is_empty or region.area <= 0 or not branches:
        return False
    cols = []
    for b in branches:
        if len(b["points"]) < 2:
            continue
        w = float(np.median(b["widths"])) if b["widths"] else 1.0
        cols.append(LineString(b["points"]).buffer(w / 2 + pull_comp / 2, cap_style=2, join_style=2))
    if not cols:
        return False
    fp = unary_union(cols)
    overflow = fp.difference(region.buffer(0.3)).area / region.area
    gaps = region.difference(fp.buffer(0.2)).area / region.area
    return overflow <= 0.06 and gaps <= 0.12


def design_transform(project: dict):
    """px -> mm. Returns (scale, cx, cy, width_mm, height_mm)."""
    bx = project["analysis"]["art_bbox"]
    w_px, h_px = max(1e-6, bx[2] - bx[0]), max(1e-6, bx[3] - bx[1])
    size = project.get("design", {})
    width_mm = float(size.get("width_mm") or 0)
    height_mm = float(size.get("height_mm") or 0)
    if width_mm > 0:
        scale = width_mm / w_px
    elif height_mm > 0:
        scale = height_mm / h_px
    else:
        scale = 90.0 / max(w_px, h_px)
    return scale, (bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2, w_px * scale, h_px * scale


def _poly_mm(poly_json, scale, cx, cy):
    polys = []
    for rings in poly_json:
        ext = [((x - cx) * scale, (y - cy) * scale) for x, y in rings[0]]
        holes = [[((x - cx) * scale, (y - cy) * scale) for x, y in r] for r in rings[1:]]
        p = Polygon(ext, holes)
        if not p.is_valid:
            p = p.buffer(0)
        if not p.is_empty:
            polys.append(p)
    if not polys:
        return Polygon()
    return polys[0] if len(polys) == 1 else MultiPolygon([g for p in polys for g in (p.geoms if hasattr(p, "geoms") else [p])])


def thread_for(project: dict, obj: dict) -> dict:
    edits = project.get("edits", {}).get(obj["id"], {})
    if edits.get("thread_hex"):
        return thread_by_hex(edits["thread_hex"])
    for c in project["analysis"]["colors"]:
        if c["index"] == obj["color_index"]:
            return c.get("thread_override") or c["thread"]
    return thread_by_hex(obj["source_hex"])


def build_plan(project: dict) -> dict:
    scale, cx, cy, wmm, hmm = design_transform(project)
    objs = {o["id"]: o for o in project["analysis"]["objects"]}
    order = project.get("order") or [o["id"] for o in project["analysis"]["objects"]]
    plan_objects = []
    for oid in order:
        o = objs.get(oid)
        if not o:
            continue
        edits = project.get("edits", {}).get(oid, {})
        if edits.get("enabled") is False:
            continue
        kind = edits.get("kind") or "auto"
        resolved = auto_kind(o, scale) if kind == "auto" else kind
        if resolved not in KINDS:
            resolved = "fill"
        settings = copy.deepcopy(DEFAULTS[resolved])
        settings.update({k: v for k, v in clamp_settings(edits.get("settings", {})).items() if k in settings})
        branches = []
        for b in o["branches"]:
            branches.append({
                "points": [((x - cx) * scale, (y - cy) * scale) for x, y in b["points"]],
                "widths": [w * scale for w in b["widths"]],
                "closed": b["closed"],
            })
        region = _poly_mm(o["polygons"], scale, cx, cy)
        if kind == "auto" and resolved == "satin" and not satin_fits(region, branches):
            resolved = "fill"
            settings = copy.deepcopy(DEFAULTS["fill"])
            settings.update({k: v for k, v in clamp_settings(edits.get("settings", {})).items() if k in settings})
        plan_objects.append({
            "id": oid, "name": edits.get("name") or o["name"], "kind": resolved, "auto": kind == "auto",
            "settings": settings, "thread": thread_for(project, o),
            "region": region, "branches": branches,
            "width_median_mm": o["metrics"]["width_median_px"] * scale,
        })
    return {"scale": scale, "width_mm": wmm, "height_mm": hmm, "objects": plan_objects}
