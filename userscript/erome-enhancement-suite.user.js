// ==UserScript==
// @name         Erome Enhancement Suite
// @namespace    https://github.com/5dollarponyrides/eromesuite
// @version      3.12.0
// @description  Infinite scroll, content filtering, blacklists, favorites, keyboard navigation, sorting, video player enhancements, and more.
// @author       EES
// @match        https://www.erome.com/*
// @match        http://www.erome.com/*
// @icon         https://www.erome.com/favicon-32x32.png
// @grant        GM_addStyle
// @grant        GM_registerMenuCommand
// @grant        GM_getValue
// @grant        GM_setValue
// @grant        GM_setClipboard
// @run-at       document-idle
// @license      MIT
// @homepageURL  https://github.com/5dollarponyrides/eromesuite
// @supportURL   https://github.com/5dollarponyrides/eromesuite/issues
// @updateURL    https://raw.githubusercontent.com/5dollarponyrides/eromesuite/main/userscript/erome-enhancement-suite.user.js
// @downloadURL  https://raw.githubusercontent.com/5dollarponyrides/eromesuite/main/userscript/erome-enhancement-suite.user.js
// ==/UserScript==
(function () {
    'use strict';
    const EES_VERSION = '3.12.0'; // single source of truth - header comment must match
    // =========================================================================
    // STORAGE (GM storage - persists across sessions/incognito, unlike localStorage)
    // =========================================================================
    const SETTINGS_KEY = 'ees_settings';
    const VIEWED_KEY = 'ees_viewed';
    const BLOCKED_USERS_KEY = 'ees_blocked_users';
    const FAVORITE_USERS_KEY = 'ees_favorite_users';
    const SCROLL_KEY = 'ees_scroll'; // intentionally sessionStorage - scroll restore should die with the session
    const VOLUME_KEY = 'ees_volume';
    const SPEED_KEY = 'ees_speed';
    const BACKUP_KEY = 'ees_backup'; // { last: last export, asked: last reminder }
    const VIEWED_MAX_AGE_DAYS = 90; // used by the "clear old" button
    const DEFAULTS = {
        contentFilter: 'videos',
        autoLoadPages: true,
        hideViewedAlbums: false,
        minVideoDuration: 0,
        hideVerifiedUsers: true,
        blacklistKeywords: 'ai',
        sortMode: 'default',
        previewContent: 'videos', // what the mobile tap-preview cycles: videos | images | all
        previewButtons: 'auto',   // ▶ button visibility: auto (touch devices) | always | off
        backupReminderDays: 30,   // remind to export a backup this often; 0 = never
        highlightFollowing: true, // mark albums from uploaders you follow on Erome
    };
    // JSON values with one-time migration from localStorage
    function gmLoad(key, fallback) {
        try {
            const v = GM_getValue(key, null);
            if (v !== null) return JSON.parse(v);
            const legacy = localStorage.getItem(key);
            if (legacy !== null) {
                GM_setValue(key, legacy);
                return JSON.parse(legacy);
            }
        } catch {}
        return fallback;
    }
    function gmSave(key, value) { GM_setValue(key, JSON.stringify(value)); }
    // Numeric values with one-time migration from localStorage
    function gmNum(key, fallback) {
        const v = GM_getValue(key, null);
        if (v !== null) {
            const n = typeof v === 'number' ? v : parseFloat(v);
            return isNaN(n) ? fallback : n;
        }
        const legacy = parseFloat(localStorage.getItem(key));
        if (!isNaN(legacy)) { GM_setValue(key, legacy); return legacy; }
        return fallback;
    }
    function loadSettings() { return { ...DEFAULTS, ...gmLoad(SETTINGS_KEY, {}) }; }
    function saveSettings() { gmSave(SETTINGS_KEY, settings); }
    // Normalize any album link to its canonical form so viewed-tracking is
    // immune to query strings, trailing slugs, http vs https, etc.
    // Non-album URLs just get query/hash stripped.
    function canonicalAlbumUrl(href) {
        try {
            const u = new URL(href, location.origin);
            const m = u.pathname.match(/^\/a\/([^/]+)/);
            if (m) return `https://www.erome.com/a/${m[1]}`;
            return u.origin + u.pathname;
        } catch { return href; }
    }
    let viewedNeedsSave = false; // set if loadViewed had to migrate/normalize
    // Viewed: stored as {canonicalUrl: timestampMs}. Migrates from the old
    // flat array (which itself migrates from localStorage via gmLoad), and
    // normalizes legacy keys - collapsing the old dual full-URL + canonical
    // entries into one, keeping the most recent timestamp.
    function loadViewed() {
        const raw = gmLoad(VIEWED_KEY, {});
        let entries;
        if (Array.isArray(raw)) {
            const now = Date.now();
            entries = raw.map(u => [u, now]);
            viewedNeedsSave = true;
        } else {
            entries = Object.entries(raw);
        }
        const map = new Map();
        for (const [u, t] of entries) {
            const key = canonicalAlbumUrl(u);
            if (key !== u) viewedNeedsSave = true;
            const prev = map.get(key);
            if (prev === undefined || t > prev) map.set(key, t);
        }
        return map;
    }
    function saveViewed() { gmSave(VIEWED_KEY, Object.fromEntries(viewedAlbums)); }
    // Names only, whatever an imported file or an older version left there.
    function namesOnly(list) { return Array.isArray(list) ? list.filter(u => typeof u === 'string' && u) : []; }
    function loadBlockedUsers() { return namesOnly(gmLoad(BLOCKED_USERS_KEY, [])); }
    function saveBlockedUsers() { gmSave(BLOCKED_USERS_KEY, blockedUsers); }
    function loadFavoriteUsers() { return namesOnly(gmLoad(FAVORITE_USERS_KEY, [])); }
    function saveFavoriteUsers() { gmSave(FAVORITE_USERS_KEY, favoriteUsers); }
    let settings = loadSettings();
    let viewedAlbums = loadViewed(); // Map<canonicalUrl, timestamp>
    if (viewedNeedsSave) saveViewed(); // persist one-time key migration
    let blockedUsers = loadBlockedUsers();
    let favoriteUsers = loadFavoriteUsers();
    // Every tab keeps these lists in memory and saves them whole, so read them
    // again right before changing one: otherwise a tab opened earlier wipes
    // what newer tabs saved.
    function reloadLists() {
        viewedAlbums = loadViewed();
        blockedUsers = loadBlockedUsers();
        favoriteUsers = loadFavoriteUsers();
        histEntries = loadHistory();
    }
    let filteredCount = 0;
    // Album-page temporary filter bypass - RUNTIME ONLY, never persisted.
    // Dies automatically on navigation because script state resets per page load.
    let albumTempShowAll = false;
    let albumHiddenCount = 0;
    let albumEvalTimer = null;
    // Touch device = no hover, so the site's hover thumbnail rotation never
    // fires. We provide a tap-to-preview replacement (see MOBILE PREVIEW).
    const IS_TOUCH = window.matchMedia('(hover: none), (pointer: coarse)').matches;
    let activePreview = null; // { albumEl, stop } - one preview at a time
    // Every album card that has been accepted into the grid, by canonical
    // URL. Used to drop duplicates no matter which loader (ours or the
    // site's own scroll-loading) tries to add a card twice.
    const seenAlbumKeys = new Set();
    function albumKey(albumEl) {
        const link = albumEl.querySelector('a.album-link');
        if (link) return canonicalAlbumUrl(link.href);
        return albumEl.id || null;
    }
    // =========================================================================
    // STYLES
    // =========================================================================
    GM_addStyle(`
        /* ---- Overlay & Panel ---- */
        #ees-overlay {
            position: fixed; inset: 0; z-index: 999998;
            background: rgba(0,0,0,.55); backdrop-filter: blur(3px);
            display: none; align-items: center; justify-content: center;
        }
        #ees-overlay.ees-open { display: flex; }
        #ees-panel {
            background: #1a1a2e; color: #e0e0e0;
            border: 1px solid #333; border-radius: 12px;
            width: 420px; max-width: 94vw; max-height: 88vh;
            padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            box-shadow: 0 20px 60px rgba(0,0,0,.6); overflow-y: auto;
        }
        #ees-panel * { box-sizing: border-box; }
        .ees-header {
            display: flex; align-items: center; justify-content: space-between;
            padding: 16px 20px; border-bottom: 1px solid #2a2a3e;
            position: sticky; top: 0; background: #1a1a2e; z-index: 1;
        }
        .ees-header h2 { margin: 0; font-size: 16px; font-weight: 700; color: #fff; }
        .ees-close {
            background: none; border: none; color: #888; font-size: 22px;
            cursor: pointer; padding: 2px 6px; border-radius: 6px;
        }
        .ees-close:hover { color: #fff; background: #333; }
        .ees-body { padding: 16px 20px 20px; }
        .ees-section { margin-bottom: 20px; }
        .ees-section-title {
            display: block; font-size: 11px; font-weight: 600;
            text-transform: uppercase; letter-spacing: .8px; color: #6c5ce7; margin-bottom: 10px;
            padding-bottom: 6px; border-bottom: 1px solid #2a2a3e;
        }
        .ees-label {
            display: block; font-size: 11px; font-weight: 600;
            text-transform: uppercase; letter-spacing: .8px; color: #888; margin-bottom: 8px;
        }
        .ees-radio-group { display: flex; gap: 6px; flex-wrap: wrap; }
        .ees-radio-group label {
            flex: 1; min-width: 80px; text-align: center;
            padding: 7px 8px; font-size: 12px; font-weight: 500;
            border: 1px solid #333; border-radius: 8px;
            cursor: pointer; transition: all .15s; color: #aaa;
        }
        .ees-radio-group label:hover { border-color: #555; color: #ddd; }
        .ees-radio-group input { display: none; }
        .ees-radio-group label.ees-active {
            border-color: #6c5ce7; background: rgba(108,92,231,.15); color: #a29bfe;
        }
        .ees-toggle-row {
            display: flex; align-items: center; justify-content: space-between; padding: 5px 0;
        }
        .ees-toggle-row .ees-toggle-text { font-size: 13px; color: #ccc; }
        .ees-switch { position: relative; width: 42px; height: 24px; flex-shrink: 0; }
        .ees-switch input { opacity: 0; width: 0; height: 0; }
        .ees-switch .ees-slider {
            position: absolute; inset: 0; background: #333;
            border-radius: 24px; cursor: pointer; transition: .2s;
        }
        .ees-switch .ees-slider::before {
            content: ''; position: absolute; width: 18px; height: 18px;
            left: 3px; bottom: 3px; background: #888; border-radius: 50%; transition: .2s;
        }
        .ees-switch input:checked + .ees-slider { background: #6c5ce7; }
        .ees-switch input:checked + .ees-slider::before { transform: translateX(18px); background: #fff; }
        .ees-number-row {
            display: flex; align-items: center; justify-content: space-between; padding: 5px 0;
        }
        .ees-number-row .ees-toggle-text { font-size: 13px; color: #ccc; flex: 1; }
        .ees-number-input {
            width: 72px; padding: 6px 8px; font-size: 13px;
            background: #222; border: 1px solid #444; border-radius: 6px; color: #fff; text-align: center;
        }
        .ees-number-input:focus { outline: none; border-color: #6c5ce7; }
        .ees-number-unit { font-size: 12px; color: #777; margin-left: 6px; }
        .ees-text-input {
            width: 100%; padding: 8px 10px; font-size: 13px;
            background: #222; border: 1px solid #444; border-radius: 6px; color: #fff;
            margin-top: 4px;
        }
        .ees-text-input:focus { outline: none; border-color: #6c5ce7; }
        .ees-text-input::placeholder { color: #555; }
        .ees-hint { font-size: 11px; color: #555; margin-top: 4px; }
        .ees-select {
            width: 100%; padding: 8px 10px; font-size: 13px;
            background: #222; border: 1px solid #444; border-radius: 6px; color: #fff;
            margin-top: 4px; cursor: pointer;
        }
        .ees-select:focus { outline: none; border-color: #6c5ce7; }
        .ees-btn-row {
            display: flex; gap: 8px; margin-top: 16px;
            padding-top: 16px; border-top: 1px solid #2a2a3e;
        }
        .ees-btn {
            flex: 1; padding: 10px; font-size: 13px; font-weight: 600;
            border: none; border-radius: 8px; cursor: pointer; transition: all .15s;
        }
        .ees-btn-primary { background: #6c5ce7; color: #fff; }
        .ees-btn-primary:hover { background: #5a4bd1; }
        .ees-btn-danger { background: transparent; color: #e74c3c; border: 1px solid #e74c3c40; }
        .ees-btn-danger:hover { background: rgba(231,76,60,.1); }
        .ees-btn-secondary { background: #2a2a3e; color: #aaa; }
        .ees-btn-secondary:hover { background: #333; color: #ddd; }
        .ees-btn-small {
            padding: 6px 12px; font-size: 12px; border-radius: 6px;
            cursor: pointer; border: none; transition: .15s;
        }
        .ees-user-list {
            max-height: 120px; overflow-y: auto; margin-top: 6px;
            background: #1e1e30; border-radius: 6px; padding: 4px;
        }
        .ees-user-item {
            display: flex; align-items: center; justify-content: space-between;
            padding: 4px 8px; font-size: 12px; color: #ccc; border-radius: 4px;
        }
        .ees-user-item:hover { background: #2a2a3e; }
        .ees-user-item button {
            background: none; border: none; color: #e74c3c; cursor: pointer;
            font-size: 14px; padding: 0 4px;
        }
        .ees-export-row {
            display: flex; gap: 6px; margin-top: 8px;
        }
        .ees-export-row .ees-btn-small { flex: 1; text-align: center; }
        .ees-kbd-table { width: 100%; font-size: 12px; color: #ccc; border-collapse: collapse; }
        .ees-kbd-table td { padding: 3px 0; }
        .ees-kbd-table td:first-child { color: #a29bfe; font-family: monospace; white-space: nowrap; padding-right: 12px; }
        /* ---- FAB with counter badge ---- */
        #ees-fab {
            position: fixed; bottom: 20px; right: 70px; z-index: 999997;
            width: 48px; height: 48px; border-radius: 50%;
            background: #6c5ce7; color: #fff; border: none;
            font-size: 20px; cursor: pointer;
            box-shadow: 0 4px 16px rgba(108,92,231,.4);
            display: flex; align-items: center; justify-content: center;
            transition: transform .15s, box-shadow .15s;
        }
        #ees-fab:hover { transform: scale(1.1); box-shadow: 0 6px 24px rgba(108,92,231,.5); }
        #ees-fab { -webkit-user-select: none; user-select: none; -webkit-touch-callout: none; }
        #ees-fab-badge {
            position: absolute; top: -4px; right: -4px;
            background: #e74c3c; color: #fff; font-size: 10px; font-weight: 700;
            min-width: 20px; height: 20px; border-radius: 10px;
            display: flex; align-items: center; justify-content: center;
            padding: 0 5px; box-shadow: 0 2px 6px rgba(0,0,0,.4);
        }
        #ees-fab-badge:empty { display: none; }
        /* ---- Album page: temporary filter bypass pill ---- */
        #ees-album-filter-pill {
            position: fixed; bottom: 20px; left: 50%; transform: translateX(-50%);
            z-index: 999997;
            background: #1a1a2e; color: #a29bfe;
            border: 1px solid #6c5ce7; border-radius: 20px;
            padding: 8px 18px; font-size: 13px; font-weight: 600;
            cursor: pointer; box-shadow: 0 4px 16px rgba(0,0,0,.5);
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            transition: all .15s; white-space: nowrap;
        }
        #ees-album-filter-pill:hover { background: #6c5ce7; color: #fff; }
        #ees-album-filter-pill.ees-bypass { border-color: #f39c12; color: #f1c40f; }
        #ees-album-filter-pill.ees-bypass:hover { background: rgba(243,156,18,.2); color: #f1c40f; }
        /* ---- Block / favorite buttons on album cards ---- */
        .ees-block-user-btn {
            display: none; position: absolute; top: 4px; left: 4px;
            background: rgba(231,76,60,.85); color: #fff; border: none;
            border-radius: 4px; font-size: 10px; padding: 3px 6px;
            cursor: pointer; z-index: 10; font-weight: 600;
        }
        .album:hover .ees-block-user-btn { display: block; }
        .ees-block-user-btn:hover { background: #c0392b; }
        .ees-fav-user-btn {
            display: none; position: absolute; top: 4px; right: 4px;
            background: rgba(0,0,0,.6); color: #f1c40f; border: none;
            border-radius: 4px; font-size: 13px; padding: 2px 6px;
            cursor: pointer; z-index: 10; line-height: 1.2;
        }
        .album:hover .ees-fav-user-btn { display: block; }
        .album.ees-favorited .ees-fav-user-btn { display: block; background: rgba(241,196,15,.2); }
        .ees-fav-user-btn:hover { background: rgba(241,196,15,.35); }
        .album.ees-favorited { outline: 2px solid #f1c40f80; outline-offset: -2px; border-radius: 4px; }
        /* ---- Mobile tap-to-preview (thumbnail rotation without hover) ---- */
        /* Bottom-center of the thumbnail: the site's own badges occupy all
           four corners (views bottom-left, counts bottom-right, plus our
           block/fav buttons top-left/right), so center is the free spot.
           Sized as a proper 44px-wide tap target. */
        .ees-preview-btn {
            display: none; position: absolute; bottom: 6px; left: 50%;
            transform: translateX(-50%);
            background: rgba(26,26,46,.85); color: #a29bfe;
            border: 1px solid #6c5ce7; border-radius: 14px;
            font-size: 14px; padding: 5px 14px; min-width: 44px;
            cursor: pointer; z-index: 20; line-height: 1.2;
        }
        .ees-preview-btn.ees-previewing {
            background: rgba(108,92,231,.92); color: #fff; border-color: #a29bfe;
        }
        /* previewButtons: 'always' - show regardless of touch detection */
        body.ees-force-preview .ees-preview-btn { display: block !important; }
        @media (hover: none), (pointer: coarse) {
            .ees-preview-btn { display: block; }
            /* hover-only card buttons are unreachable without a mouse -
               always show them on touch screens, slightly dimmed */
            .ees-block-user-btn, .ees-fav-user-btn { display: block; opacity: .75; }
        }
        /* While our preview cycles the main img, keep the site's stacked
           rotation frames out of the way so they can't cover it */
        .album.ees-previewing-card img[data-rotate-src] { display: none !important; }
        /* ---- Keyboard nav highlight ---- */
        .album.ees-nav-active { outline: 3px solid #6c5ce7; outline-offset: 2px; border-radius: 4px; }
        .album.ees-favorited.ees-nav-active { outline: 3px solid #6c5ce7; }
        /* ---- Uploaders you follow on Erome ---- */
        /* Quiet on purpose: only the name itself changes color and gets a check. */
        .album-user.ees-following-name, a#user_name.ees-following-name { color: #00d2d3 !important; }
        .album-user.ees-following-name::before, a#user_name.ees-following-name::before { content: '✓ '; }
        /* ---- Handed to Erome Suite (desktop downloader) ---- */
        /* Top-center: the four corners and bottom-center are already taken. */
        .album.ees-sent::after {
            content: '\\2B07  queued'; position: absolute; top: 4px; left: 50%;
            transform: translateX(-50%); z-index: 15; pointer-events: none;
            background: rgba(39,174,96,.9); color: #fff; font-size: 10px; font-weight: 700;
            padding: 2px 8px; border-radius: 10px; white-space: nowrap;
        }
        /* ---- Loader / end marker ---- */
        #ees-loader { text-align: center; padding: 24px; color: #888; font-size: 14px; }
        #ees-loader .ees-spinner {
            display: inline-block; width: 24px; height: 24px;
            border: 3px solid #333; border-top-color: #6c5ce7;
            border-radius: 50%; animation: ees-spin .7s linear infinite;
            vertical-align: middle; margin-right: 8px;
        }
        @keyframes ees-spin { to { transform: rotate(360deg); } }
        /* ---- Layout fixes ---- */
        .ees-hidden { display: none !important; }
        .ees-viewed { opacity: 0.3; transition: opacity .2s; }
        .ees-viewed:hover { opacity: 0.8; }
        #albums > .album .album-thumbnail-container { overflow: hidden; position: relative; }
        #albums > .album .album-thumbnail-container img[data-rotate-src] {
            position: absolute !important; top: 0; left: 0;
        }
        #albums > .album .album-title {
            display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
        }
        #albums > .album { position: relative; }
        /* ---- Toast (with optional action button) ---- */
        #ees-toast {
            position: fixed; bottom: 80px; right: 20px; z-index: 999999;
            background: #1a1a2e; color: #e0e0e0; border: 1px solid #333;
            padding: 10px 18px; border-radius: 8px; font-size: 13px;
            box-shadow: 0 4px 16px rgba(0,0,0,.4);
            opacity: 0; transform: translateY(10px);
            transition: opacity .25s, transform .25s; pointer-events: none;
        }
        #ees-toast.ees-show { opacity: 1; transform: translateY(0); }
        .ees-toast-action {
            background: none; border: 1px solid #6c5ce7; color: #a29bfe;
            border-radius: 5px; font-size: 12px; font-weight: 600;
            padding: 2px 10px; margin-left: 12px; cursor: pointer;
        }
        .ees-toast-action:hover { background: rgba(108,92,231,.2); }
        /* ---- Album page viewed btn ---- */
        .ees-mark-viewed-btn {
            display: inline-block; padding: 4px 12px; font-size: 12px;
            background: #6c5ce740; color: #a29bfe;
            border: 1px solid #6c5ce750; border-radius: 6px;
            cursor: pointer; margin-left: 10px; transition: .15s;
        }
        .ees-mark-viewed-btn:hover { background: #6c5ce770; }
        .ees-mark-viewed-btn.ees-is-viewed { background: #27ae6040; color: #2ecc71; border-color: #27ae6050; }
        /* ---- Video player speed overlay ---- */
        .ees-speed-overlay {
            position: absolute; top: 8px; right: 8px; z-index: 100;
            background: rgba(0,0,0,.7); color: #fff; padding: 3px 8px;
            border-radius: 4px; font-size: 12px; font-weight: 600;
            pointer-events: none; transition: opacity .3s; opacity: 0;
        }
        .ees-speed-overlay.ees-show { opacity: 1; }
        /* ---- Debug HTML dump overlay ---- */
        #ees-debug-overlay {
            position: fixed; inset: 0; z-index: 9999999;
            background: rgba(0,0,0,.7); display: flex;
            align-items: center; justify-content: center; padding: 12px;
        }
        .ees-debug-box {
            background: #1a1a2e; color: #e0e0e0; border: 1px solid #333;
            border-radius: 12px; width: 640px; max-width: 96vw;
            display: flex; flex-direction: column; gap: 10px; padding: 14px;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
        }
        .ees-debug-head {
            display: flex; align-items: center; justify-content: space-between;
            font-size: 13px; font-weight: 600; color: #a29bfe;
        }
        .ees-debug-head button {
            background: none; border: none; color: #888; font-size: 22px;
            cursor: pointer; padding: 0 6px;
        }
        #ees-debug-text {
            width: 100%; height: 45vh; background: #111; color: #ccc;
            border: 1px solid #333; border-radius: 8px; padding: 8px;
            font-family: monospace; font-size: 11px; resize: none;
            -webkit-user-select: text; user-select: text;
        }
    `);
    // =========================================================================
    // UTILITIES
    // =========================================================================
    function toast(msg, actionLabel, actionFn, ms) {
        let el = document.getElementById('ees-toast');
        if (!el) { el = document.createElement('div'); el.id = 'ees-toast'; document.body.appendChild(el); }
        el.textContent = msg;
        if (actionLabel && actionFn) {
            const btn = document.createElement('button');
            btn.className = 'ees-toast-action';
            btn.textContent = actionLabel;
            btn.addEventListener('click', () => {
                el.classList.remove('ees-show');
                el.style.pointerEvents = 'none';
                actionFn();
            });
            el.appendChild(btn);
            el.style.pointerEvents = 'auto';
        } else {
            el.style.pointerEvents = 'none';
        }
        el.classList.add('ees-show');
        clearTimeout(el._t);
        el._t = setTimeout(() => {
            el.classList.remove('ees-show');
            el.style.pointerEvents = 'none';
        }, ms || (actionLabel ? 5000 : 2200));
    }
    function timeAgo(ts) {
        const s = Math.floor((Date.now() - ts) / 1000);
        if (s < 60) return 'just now';
        const m = Math.floor(s / 60); if (m < 60) return `${m}m ago`;
        const h = Math.floor(m / 60); if (h < 24) return `${h}h ago`;
        const d = Math.floor(h / 24); if (d < 30) return `${d}d ago`;
        const mo = Math.floor(d / 30); if (mo < 12) return `${mo}mo ago`;
        return `${Math.floor(mo / 12)}y ago`;
    }
    function fixLazyImages(root = document) {
        root.querySelectorAll('img').forEach(img => {
            if (img.dataset.src) img.src = img.dataset.src;
            if (img.dataset.srcset) img.srcset = img.dataset.srcset;
            img.classList.remove('lazy', 'lazyload', 'lozad');
        });
    }
    function parseDuration(str) {
        if (!str) return 0;
        const parts = str.trim().split(':').map(Number);
        if (parts.some(isNaN)) return 0;
        if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
        if (parts.length === 2) return parts[0] * 60 + parts[1];
        return parts[0] || 0;
    }
    function parseViewCount(text) {
        if (!text) return 0;
        text = text.replace(/,/g, '').trim();
        const m = text.match(/([\d.]+)\s*K/i);
        if (m) return Math.round(parseFloat(m[1]) * 1000);
        return parseInt(text, 10) || 0;
    }
    function updateBadge() {
        const badge = document.getElementById('ees-fab-badge');
        if (badge) badge.textContent = filteredCount > 0 ? filteredCount : '';
    }
    function getAlbumUsername(albumEl) {
        return albumEl.querySelector('.album-user')?.textContent?.trim() || null;
    }
    // =========================================================================
    // MOBILE PREVIEW (tap-to-rotate thumbnails - replaces hover rotation)
    // =========================================================================
    // Collects the preview frame URLs for a card: the main thumbnail plus
    // every stacked rotation frame the site ships as img[data-rotate-src].
    // Defensive fallbacks in case the mobile template stores the list as a
    // single (comma-separated) attribute instead.
    function getPreviewFrames(albumEl) {
        const container = albumEl.querySelector('.album-thumbnail-container') || albumEl;
        const mainImg = container.querySelector('img');
        if (!mainImg) return null;
        const urls = [];
        const add = u => { if (u && !urls.includes(u)) urls.push(u); };
        add(mainImg.currentSrc || mainImg.src);
        container.querySelectorAll('img[data-rotate-src]').forEach(img =>
            add(img.dataset.rotateSrc || img.dataset.src || img.currentSrc || img.src));
        const listAttr = mainImg.dataset.rotateSrc || container.dataset.rotateSrc;
        if (listAttr) listAttr.split(',').map(s => s.trim()).forEach(add);
        if (urls.length < 2) return null;
        return { mainImg, urls };
    }
    function stopActivePreview() {
        if (activePreview) activePreview.stop();
    }
    const previewFramesCache = new Map(); // canonical album URL -> frame entries
    let lastPreviewDebug = null; // what the last preview fetch harvested - shown in the debug report
    // Rewrites a full-size media URL to its small /thumbs/ variant, using the
    // album card's own thumbnail URL as the template
    // (e.g. https://s100.erome.com/9107/XZH0g6DC/thumbs/TStnJWks.jpg).
    // A wrong guess just 404s and gets dropped by the cycler's error-skip.
    function thumbifyUrl(mediaUrl, templateThumbUrl) {
        try {
            if (!mediaUrl) return null;
            if (mediaUrl.includes('/thumbs/')) return mediaUrl;
            if (!templateThumbUrl || !templateThumbUrl.includes('/thumbs/')) return mediaUrl;
            const base = templateThumbUrl.slice(0, templateThumbUrl.indexOf('/thumbs/'));
            const u = new URL(mediaUrl, location.origin);
            const file = u.pathname.split('/').pop() || '';
            let name = file.replace(/\.[a-z0-9]+$/i, '');
            // Video files often carry resolution/codec suffixes that the
            // thumb filename doesn't - strip them before mapping.
            name = name.replace(/_(\d{3,4}p|h26[45]|hevc|av1)$/i, '');
            if (!name) return mediaUrl;
            return `${base}/thumbs/${name}.jpg`;
        } catch { return mediaUrl; }
    }
    // Fetch the album's own page and harvest one thumbnail per media item.
    // HTML only - DOMParser never loads the media. Videos are found wherever
    // the template puts them: by poster attribute, data-poster, or (failing
    // both) by thumbifying the video file URL itself; wrong guesses 404 and
    // get skipped at cycle time. Entries are cached tagged with their type,
    // and the previewContent setting decides what enters the rotation -
    // falling back to everything harvested rather than failing when the
    // preferred type can't fill a rotation.
    // Erome answers 429 "Slow down" when it gets too many requests. After a
    // 429 (or any failed page fetch) nothing here fetches again until the
    // wait is over: retrying at once only keeps the block going.
    let slowDownUntil = 0, fetchFailures = 0;
    function slowedDown() { return Date.now() < slowDownUntil; }
    function noteFetchFailure(res) {
        fetchFailures++;
        let wait = Math.min(300, 5 * 2 ** (fetchFailures - 1)); // 5, 10, 20 ... 300 s
        if (res && res.status === 429) {
            const ra = parseInt(res.headers.get('retry-after') || '', 10);
            wait = Math.max(wait, Number.isFinite(ra) ? Math.min(ra, 900) : 60);
        }
        slowDownUntil = Math.max(slowDownUntil, Date.now() + wait * 1000);
        return wait;
    }
    function noteFetchSuccess() { fetchFailures = 0; }
    // What Erome said along with a refusal: how long to wait, any rate-limit
    // numbers, and which server sent it. Printed with the warning so it can
    // be copied from the console.
    function throttleDetails(res) {
        if (!res || !res.headers) return '';
        const keep = [];
        res.headers.forEach((v, k) => {
            if (/^(retry-after|x-?ratelimit-|ratelimit|server$|cf-ray$|cf-mitigated$|date$)/i.test(k))
                keep.push(`${k}: ${v}`);
        });
        if (!res.headers.get('retry-after')) keep.unshift('no retry-after');
        return keep.join('; ');
    }
    async function fetchAlbumFrames(albumUrl, templateThumbUrl) {
        const key = canonicalAlbumUrl(albumUrl);
        let entries = previewFramesCache.get(key);
        if (!entries) {
            if (slowedDown()) throw new Error('waiting: Erome asked to slow down');
            const res = await fetch(albumUrl, { credentials: 'same-origin' });
            if (!res.ok) {
                noteFetchFailure(res);
                throw new Error(`HTTP ${res.status}` + (res.status === 429 ? ` [${throttleDetails(res)}]` : ''));
            }
            noteFetchSuccess();
            const doc = new DOMParser().parseFromString(await res.text(), 'text/html');
            entries = [];
            const add = (raw, type) => {
                const t = thumbifyUrl(raw, templateThumbUrl);
                if (!t) return;
                try {
                    const abs = new URL(t, location.origin).href;
                    if (!entries.some(e => e.url === abs)) entries.push({ url: abs, type });
                } catch {}
            };
            // Videos - wherever they live in the template.
            doc.querySelectorAll('video').forEach(v => {
                const poster = v.getAttribute('poster') || v.dataset.poster;
                if (poster) { add(poster, 'video'); return; }
                const srcEl = v.querySelector('source[src]');
                const src = v.getAttribute('src') || (srcEl && srcEl.getAttribute('src'));
                if (src) add(src, 'video');
            });
            // Images - known wrappers first, then any lazy album image.
            doc.querySelectorAll('.media-group img, .img-front, .img-back, img[data-src]').forEach(i => {
                const raw = (i.dataset && i.dataset.src) || i.getAttribute('data-src') || i.getAttribute('src');
                add(raw, 'image');
            });
            lastPreviewDebug = {
                album: key,
                mediaGroups: doc.querySelectorAll('.media-group').length,
                videos: doc.querySelectorAll('video').length,
                withPoster: doc.querySelectorAll('video[poster]').length,
                lazyImgs: doc.querySelectorAll('img[data-src]').length,
                harvested: entries.length,
                sample: entries.slice(0, 6).map(e => `${e.type}:${e.url.split('/').pop()}`),
            };
            entries = entries.slice(0, 24);
            previewFramesCache.set(key, entries);
        }
        const mode = settings.previewContent || 'videos';
        let wanted = mode === 'all'
            ? entries
            : entries.filter(e => e.type === (mode === 'images' ? 'image' : 'video'));
        // A type-filtered rotation that can't even make two frames is useless
        // - fall back to everything harvested instead of failing.
        if (wanted.length < 2 && entries.length > wanted.length) wanted = entries;
        return wanted.slice(0, 12).map(e => e.url); // cap per-preview data usage
    }
    function startPreviewCycle(albumEl, btn, mainImg, urls) {
        // Warm the cache so cycling doesn't flash blank frames
        urls.forEach(u => { const im = new Image(); im.src = u; });
        const originalSrc = mainImg.src;
        const originalSrcset = mainImg.srcset;
        mainImg.srcset = ''; // srcset would override our src swaps
        albumEl.classList.add('ees-previewing-card');
        btn.classList.add('ees-previewing');
        btn.textContent = '⏸';
        let i = 0;
        // A frame that fails to load (e.g. a wrong thumb guess) is dropped
        // from the rotation and skipped immediately.
        const onErr = () => {
            urls.splice(i, 1);
            if (urls.length < 2) { stop(); return; }
            i = i % urls.length;
            mainImg.src = urls[i];
        };
        mainImg.addEventListener('error', onErr);
        const timer = setInterval(() => {
            if (!albumEl.isConnected) { stop(); return; } // card removed (e.g. block)
            i = (i + 1) % urls.length;
            mainImg.src = urls[i];
        }, 700);
        // Auto-stop when the card scrolls out of view
        const io = new IntersectionObserver(entries => {
            if (entries[0] && !entries[0].isIntersecting) stop();
        }, { threshold: 0.05 });
        io.observe(albumEl);
        function stop() {
            clearInterval(timer);
            io.disconnect();
            mainImg.removeEventListener('error', onErr);
            mainImg.src = originalSrc;
            if (originalSrcset) mainImg.srcset = originalSrcset;
            albumEl.classList.remove('ees-previewing-card');
            btn.classList.remove('ees-previewing');
            btn.textContent = '▶';
            if (activePreview && activePreview.albumEl === albumEl) activePreview = null;
        }
        activePreview = { albumEl, stop };
    }
    async function togglePreview(albumEl, btn) {
        // Tapping the already-previewing card stops it
        if (activePreview && activePreview.albumEl === albumEl) {
            activePreview.stop();
            return;
        }
        stopActivePreview(); // one at a time - keeps data use and jank down
        if (btn.dataset.eesLoading) return; // fetch already in flight
        const container = albumEl.querySelector('.album-thumbnail-container') || albumEl;
        const mainImg = container.querySelector('img');
        if (!mainImg) { toast('No preview available'); return; }
        // Route 1: frames already in the DOM (desktop hover markup)
        const domFrames = getPreviewFrames(albumEl);
        if (domFrames) {
            startPreviewCycle(albumEl, btn, domFrames.mainImg, domFrames.urls.slice());
            return;
        }
        // Route 2 (mobile): fetch the album page and harvest media thumbs
        const link = albumEl.querySelector('a.album-link');
        if (!link) { toast('No preview available'); return; }
        btn.dataset.eesLoading = '1';
        btn.textContent = '…';
        let urls = null;
        try {
            urls = await fetchAlbumFrames(link.href, mainImg.currentSrc || mainImg.src);
        } catch (err) { console.error('[EES] preview fetch:', err); }
        delete btn.dataset.eesLoading;
        btn.textContent = '▶';
        if (!urls) { toast('Couldn’t load the album page for preview'); return; }
        // Make sure the card's own thumb leads the rotation (query-less compare)
        const cur = mainImg.currentSrc || mainImg.src;
        if (cur && !urls.some(u => u.split('?')[0] === cur.split('?')[0])) urls.unshift(cur);
        if (urls.length < 2) {
            toast('No preview frames found - long-press ⚙ and send the debug report');
            return;
        }
        stopActivePreview(); // in case another preview started while fetching
        startPreviewCycle(albumEl, btn, mainImg, urls);
    }
    function addPreviewButton(albumEl) {
        const btnMode = settings.previewButtons || 'auto';
        if (btnMode === 'off') return;
        if (btnMode === 'auto' && !IS_TOUCH) return; // desktop already has hover rotation
        if (albumEl.querySelector('.ees-preview-btn')) return;
        // No item-count gate: the card badges sometimes show only one media
        // type's count, so gating on them suppressed valid cards. Even a
        // 1-video album gives a useful cover → poster rotation, and
        // togglePreview toasts gracefully when there's truly nothing.
        const container = albumEl.querySelector('.album-thumbnail-container') || albumEl;
        const btn = document.createElement('button');
        btn.className = 'ees-preview-btn';
        btn.textContent = '▶';
        btn.title = 'Preview thumbnails';
        // The button may sit inside the album link: swallow mousedown/touchstart
        // so a tap can't bubble into the mark-as-viewed handler or navigation.
        ['mousedown', 'touchstart'].forEach(t =>
            btn.addEventListener(t, ev => ev.stopPropagation()));
        btn.addEventListener('click', e => {
            e.preventDefault();
            e.stopPropagation();
            togglePreview(albumEl, btn);
        });
        container.appendChild(btn);
    }
    // =========================================================================
    // HAND-OFF TO EROME SUITE (the desktop downloader)
    // =========================================================================
    // Everything here works through the clipboard. With "Watch clipboard"
    // switched on in Erome Suite, a copied album link is queued there at once,
    // so sending an album to the downloader is one key press in the browser.
    const SUITE_COOKIE_MARKER = 'EROME-SUITE-COOKIE ';
    // Text starting with this asks Erome Suite to WATCH the album(s) that
    // follow: look at them again on every check for files added later.
    const SUITE_WATCH_MARKER = 'EROME-SUITE-WATCH ';
    let hoverAlbum = null; // last card the mouse was over, for mouse-driven use
    function copyText(text) {
        try {
            if (typeof GM_setClipboard === 'function') { GM_setClipboard(text, 'text/plain'); return true; }
        } catch {}
        try { navigator.clipboard.writeText(text); return true; } catch {}
        return false;
    }
    function albumUrlOf(albumEl) {
        const link = albumEl && albumEl.querySelector('a.album-link');
        return link ? canonicalAlbumUrl(link.href) : null;
    }
    function sendAlbumsToSuite(albumEls) {
        const urls = Array.from(new Set(albumEls.map(albumUrlOf).filter(Boolean)));
        if (!urls.length) { toast('No album to send'); return; }
        if (!copyText(urls.join('\n'))) { toast('Clipboard blocked, could not copy'); return; }
        albumEls.forEach(a => a.classList.add('ees-sent'));
        historyMarkSent(urls);
        toast(urls.length === 1
            ? 'Copied for Erome Suite (queued if Watch clipboard is on)'
            : `Copied ${urls.length} albums for Erome Suite`);
    }
    function watchInSuite(urls) {
        urls = Array.from(new Set(urls.filter(Boolean)));
        if (!urls.length) { toast('No album to watch'); return; }
        if (!copyText(SUITE_WATCH_MARKER + urls.join('\n'))) { toast('Clipboard blocked, could not copy'); return; }
        toast(urls.length === 1
            ? 'Erome Suite will watch this album for new files (if Watch clipboard is on)'
            : `Erome Suite will watch ${urls.length} albums for new files (if Watch clipboard is on)`);
    }
    function sendCurrentAlbumToSuite() {
        const url = canonicalAlbumUrl(location.href);
        if (copyText(url)) { historyMarkSent([url]); toast('Copied for Erome Suite (queued if Watch clipboard is on)'); }
        else toast('Clipboard blocked, could not copy');
    }
    // Hands this browser session to Erome Suite so it can fetch your liked
    // list. Works from a private window too. A userscript can only read
    // cookies that are not marked HttpOnly, so the app tests what it receives
    // and tells you whether it was enough.
    function sendLoginToSuite() {
        const c = document.cookie;
        if (!c) { toast('No readable cookies on this page'); return; }
        if (copyText(SUITE_COOKIE_MARKER + c)) {
            toast('Login copied for Erome Suite. Check the app: it says whether it worked.');
        } else {
            toast('Clipboard blocked, could not copy');
        }
    }
    // =========================================================================
    // BLOCK / FAVORITE ACTIONS (shared by card buttons + keyboard)
    // =========================================================================
    function blockUser(username) {
        reloadLists();
        if (!username || blockedUsers.includes(username)) return;
        blockedUsers.push(username);
        saveBlockedUsers();
        const wasFavorite = favoriteUsers.includes(username);
        if (wasFavorite) {
            favoriteUsers = favoriteUsers.filter(u => u !== username);
            saveFavoriteUsers();
        }
        // Remove the user's albums (removal keeps the grid's row-clearing CSS
        // correct - hiding leaves blank spots), remembering positions for undo.
        const removed = [];
        document.querySelectorAll('.album').forEach(a => {
            if (getAlbumUsername(a) === username) {
                removed.push({ el: a, parent: a.parentNode, next: a.nextSibling });
                a.remove();
                filteredCount++;
            }
        });
        updateBadge();
        toast(`Blocked ${username}`, 'Undo', () => {
            reloadLists();
            blockedUsers = blockedUsers.filter(u => u !== username);
            saveBlockedUsers();
            if (wasFavorite && !favoriteUsers.includes(username)) { favoriteUsers.push(username); saveFavoriteUsers(); }
            removed.forEach(({ el, parent, next }) => {
                if (!parent || !parent.isConnected) return;
                if (next && next.parentNode === parent) parent.insertBefore(el, next);
                else parent.appendChild(el);
            });
            filteredCount = Math.max(0, filteredCount - removed.length);
            updateBadge();
            toast(`Unblocked ${username}`);
        });
    }
    function toggleFavorite(username) {
        if (!username) return;
        reloadLists();
        const nowFavorite = !favoriteUsers.includes(username);
        if (nowFavorite) favoriteUsers.push(username);
        else favoriteUsers = favoriteUsers.filter(u => u !== username);
        saveFavoriteUsers();
        document.querySelectorAll('.album').forEach(a => {
            if (getAlbumUsername(a) !== username) return;
            a.classList.toggle('ees-favorited', nowFavorite);
            const b = a.querySelector('.ees-fav-user-btn');
            if (b) {
                b.textContent = nowFavorite ? '★' : '☆';
                b.title = nowFavorite ? `Unfavorite ${username}` : `Favorite ${username}`;
            }
        });
        if (nowFavorite) {
            const container = document.querySelector('#albums');
            if (container) sortAlbums(container);
        }
        toast(nowFavorite ? `★ Favorited ${username}` : `Removed ${username} from favorites`);
    }
    // =========================================================================
    // SETTINGS PANEL
    // =========================================================================
    function buildUserListHtml(users, emptyMsg) {
        return users.map(u =>
            `<div class="ees-user-item"><span>${escHtml(u)}</span><button data-user="${escHtml(u)}">&times;</button></div>`
        ).join('') || `<div style="padding:6px 8px;font-size:12px;color:#555;">${emptyMsg}</div>`;
    }
    function buildSettingsPanel() {
        const overlay = document.createElement('div');
        overlay.id = 'ees-overlay';
        overlay.innerHTML = `
        <div id="ees-panel">
            <div class="ees-header">
                <h2>⚙ Enhancement Suite</h2>
                <button class="ees-close" id="ees-close-btn">&times;</button>
            </div>
            <div class="ees-body">
                <!-- SECTION: Content Filtering -->
                <div class="ees-section">
                    <span class="ees-section-title">📂 Content Filtering</span>
                    <span class="ees-label">Show</span>
                    <div class="ees-radio-group" id="ees-content-filter">
                        <label class="${settings.contentFilter === 'all' ? 'ees-active' : ''}">
                            <input type="radio" name="ees-cf" value="all" ${settings.contentFilter === 'all' ? 'checked' : ''}><span>All</span>
                        </label>
                        <label class="${settings.contentFilter === 'videos' ? 'ees-active' : ''}">
                            <input type="radio" name="ees-cf" value="videos" ${settings.contentFilter === 'videos' ? 'checked' : ''}><span>Videos</span>
                        </label>
                        <label class="${settings.contentFilter === 'images' ? 'ees-active' : ''}">
                            <input type="radio" name="ees-cf" value="images" ${settings.contentFilter === 'images' ? 'checked' : ''}><span>Images</span>
                        </label>
                    </div>
                    <div style="margin-top:10px">
                        <span class="ees-label">Sort albums by</span>
                        <select class="ees-select" id="ees-sort">
                            <option value="default" ${settings.sortMode === 'default' ? 'selected' : ''}>Default (site order)</option>
                            <option value="views-desc" ${settings.sortMode === 'views-desc' ? 'selected' : ''}>Most viewed</option>
                            <option value="views-asc" ${settings.sortMode === 'views-asc' ? 'selected' : ''}>Least viewed</option>
                            <option value="media-desc" ${settings.sortMode === 'media-desc' ? 'selected' : ''}>Most media</option>
                            <option value="media-asc" ${settings.sortMode === 'media-asc' ? 'selected' : ''}>Least media</option>
                        </select>
                        <div class="ees-hint">Favorited users always sort to the top.</div>
                    </div>
                    <div style="margin-top:10px">
                        <span class="ees-label">Tap-preview shows (touch screens)</span>
                        <div class="ees-radio-group" id="ees-preview-filter">
                            <label class="${settings.previewContent === 'videos' ? 'ees-active' : ''}">
                                <input type="radio" name="ees-pf" value="videos" ${settings.previewContent === 'videos' ? 'checked' : ''}><span>Videos</span>
                            </label>
                            <label class="${settings.previewContent === 'images' ? 'ees-active' : ''}">
                                <input type="radio" name="ees-pf" value="images" ${settings.previewContent === 'images' ? 'checked' : ''}><span>Images</span>
                            </label>
                            <label class="${settings.previewContent === 'all' ? 'ees-active' : ''}">
                                <input type="radio" name="ees-pf" value="all" ${settings.previewContent === 'all' ? 'checked' : ''}><span>All</span>
                            </label>
                        </div>
                        <div class="ees-hint">Which thumbnails the ▶ tap-preview cycles through on mobile.</div>
                    </div>
                    <div style="margin-top:10px">
                        <span class="ees-label">▶ Preview buttons</span>
                        <div class="ees-radio-group" id="ees-preview-buttons">
                            <label class="${(settings.previewButtons || 'auto') === 'auto' ? 'ees-active' : ''}">
                                <input type="radio" name="ees-pb" value="auto" ${(settings.previewButtons || 'auto') === 'auto' ? 'checked' : ''}><span>Auto</span>
                            </label>
                            <label class="${settings.previewButtons === 'always' ? 'ees-active' : ''}">
                                <input type="radio" name="ees-pb" value="always" ${settings.previewButtons === 'always' ? 'checked' : ''}><span>Always</span>
                            </label>
                            <label class="${settings.previewButtons === 'off' ? 'ees-active' : ''}">
                                <input type="radio" name="ees-pb" value="off" ${settings.previewButtons === 'off' ? 'checked' : ''}><span>Off</span>
                            </label>
                        </div>
                        <div class="ees-hint">Auto shows them on touch screens only. If they vanish on your phone, set Always.</div>
                    </div>
                </div>
                <!-- SECTION: Browsing -->
                <div class="ees-section">
                    <span class="ees-section-title">🌐 Browsing</span>
                    <div class="ees-toggle-row">
                        <span class="ees-toggle-text">Infinite scroll</span>
                        <label class="ees-switch"><input type="checkbox" id="ees-autoload" ${settings.autoLoadPages ? 'checked' : ''}><span class="ees-slider"></span></label>
                    </div>
                    <div class="ees-toggle-row">
                        <span class="ees-toggle-text">Hide viewed albums</span>
                        <label class="ees-switch"><input type="checkbox" id="ees-hideviewed" ${settings.hideViewedAlbums ? 'checked' : ''}><span class="ees-slider"></span></label>
                    </div>
                    <div class="ees-toggle-row">
                        <span class="ees-toggle-text">Hide verified users</span>
                        <label class="ees-switch"><input type="checkbox" id="ees-hideverified" ${settings.hideVerifiedUsers ? 'checked' : ''}><span class="ees-slider"></span></label>
                    </div>
                </div>
                <!-- SECTION: Users -->
                <div class="ees-section">
                    <span class="ees-section-title">👤 Users</span>
                    <span class="ees-label">⭐ Favorites (${favoriteUsers.length})</span>
                    <div class="ees-user-list" id="ees-favorite-list">${buildUserListHtml(favoriteUsers, 'No favorites - hover a card and click ☆')}</div>
                    <div style="margin-top:12px">
                        <span class="ees-label">🚫 Blocked (${blockedUsers.length})</span>
                        <div class="ees-user-list" id="ees-blocked-list">${buildUserListHtml(blockedUsers, 'No blocked users')}</div>
                        <div class="ees-toggle-row" style="margin-top:12px">
                            <span class="ees-toggle-text">Highlight uploaders I follow on Erome</span>
                            <label class="ees-switch"><input type="checkbox" id="ees-hlfollowing" ${settings.highlightFollowing ? 'checked' : ''}><span class="ees-slider"></span></label>
                        </div>
                        <div class="ees-hint" id="ees-following-hint">${escHtml(followingLabel())}</div>
                        <div class="ees-btn-row" style="margin:6px 0 10px"><button class="ees-btn" id="ees-following-btn">Read my Following list again</button></div>
                        <div class="ees-hint">Hover album cards: ✕ blocks, ☆ favorites. Or use X / F with keyboard nav. On touch screens these buttons are always visible, and ▶ plays a thumbnail preview.</div>
                    </div>
                </div>
                <!-- SECTION: Blacklist -->
                <div class="ees-section">
                    <span class="ees-section-title">🚫 Keyword Blacklist</span>
                    <input type="text" class="ees-text-input" id="ees-keywords" value="${(settings.blacklistKeywords || '').replace(/"/g, '&quot;')}" placeholder="word1, word2, word3">
                    <div class="ees-hint">Comma-separated. Albums with these whole words in the title are hidden.</div>
                </div>
                <!-- SECTION: Album Page -->
                <div class="ees-section">
                    <span class="ees-section-title">🎬 Album Page</span>
                    <div class="ees-number-row">
                        <span class="ees-toggle-text">Min video duration</span>
                        <input type="number" class="ees-number-input" id="ees-mindur" min="0" step="1" value="${Number(settings.minVideoDuration) || 0}">
                        <span class="ees-number-unit">sec</span>
                    </div>
                    <div class="ees-hint" style="margin-top:2px">Videos shorter than this are hidden on album pages. Press T on an album page to temporarily show everything.</div>
                </div>
                <!-- SECTION: Keyboard Shortcuts -->
                <div class="ees-section">
                    <span class="ees-section-title">⌨ Keyboard Shortcuts</span>
                    <span class="ees-label">Listing pages</span>
                    <table class="ees-kbd-table">
                        <tr><td>J / K</td><td>Next / previous album</td></tr>
                        <tr><td>Enter</td><td>Open selected album</td></tr>
                        <tr><td>Shift+Enter</td><td>Open in new tab</td></tr>
                        <tr><td>V</td><td>Toggle viewed on selected</td></tr>
                        <tr><td>F</td><td>Favorite/unfavorite user</td></tr>
                        <tr><td>X</td><td>Block user (undo via toast)</td></tr>
                        <tr><td>D</td><td>Send album to Erome Suite (selected, or under the mouse)</td></tr>
                        <tr><td>Shift+D</td><td>Send every visible album to Erome Suite</td></tr>
                        <tr><td>W</td><td>Erome Suite watches the album for new files (selected, or under the mouse)</td></tr>
                        <tr><td>H</td><td>History: albums and profiles you opened</td></tr>
                    </table>
                    <span class="ees-label" style="margin-top:10px">Album pages (video)</span>
                    <table class="ees-kbd-table">
                        <tr><td>← / →</td><td>Seek ±5s (Shift: ±30s)</td></tr>
                        <tr><td>[ / ]</td><td>Playback speed ∓0.25×</td></tr>
                        <tr><td>R</td><td>Reset speed to 1×</td></tr>
                        <tr><td>T</td><td>Temporarily toggle filters (this album only)</td></tr>
                        <tr><td>D</td><td>Send this album to Erome Suite</td></tr>
                        <tr><td>W</td><td>Erome Suite watches this album for new files</td></tr>
                        <tr><td>H</td><td>History</td></tr>
                    </table>
                </div>
                <!-- SECTION: Data -->
                <div class="ees-section">
                    <span class="ees-section-title">💾 Data Management</span>
                    <div class="ees-export-row">
                        <button class="ees-btn-small ees-btn-secondary" id="ees-export-btn">Export settings</button>
                        <button class="ees-btn-small ees-btn-secondary" id="ees-import-btn">Import settings</button>
                    </div>
                    <input type="file" id="ees-import-file" accept=".json" style="display:none">
                    <div class="ees-number-row" style="margin-top:6px">
                        <span class="ees-toggle-text">Remind me to back up every</span>
                        <input type="number" class="ees-number-input" id="ees-backupdays" min="0" step="1" value="${Number(settings.backupReminderDays) || 0}">
                        <span class="ees-number-unit">days</span>
                    </div>
                    <div class="ees-hint" style="margin-top:2px">${lastBackupLabel()}. 0 turns the reminder off.</div>
                    <div class="ees-export-row" style="margin-top:6px">
                        <button class="ees-btn-small ees-btn-secondary" id="ees-clear-old-viewed-btn">Clear viewed &gt;${VIEWED_MAX_AGE_DAYS}d old</button>
                        <button class="ees-btn-small ees-btn-danger" id="ees-clear-viewed-btn">Clear all viewed (${viewedAlbums.size})</button>
                    </div>
                    <div class="ees-export-row" style="margin-top:6px">
                        <button class="ees-btn-small ees-btn-danger" id="ees-clear-blocked-btn">Clear blocked</button>
                        <button class="ees-btn-small ees-btn-danger" id="ees-reset-btn">Reset all</button>
                    </div>
                </div>
                <!-- Apply -->
                <div class="ees-btn-row">
                    <button class="ees-btn ees-btn-primary" id="ees-save-btn" style="flex:1">Apply &amp; Reload</button>
                </div>
            </div>
        </div>`;
        document.body.appendChild(overlay);
        const close = () => overlay.classList.remove('ees-open');
        document.getElementById('ees-close-btn').addEventListener('click', close);
        overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
        document.addEventListener('keydown', e => { if (e.key === 'Escape') close(); });
        // Radio buttons - wire every radio group in the panel
        overlay.querySelectorAll('.ees-radio-group').forEach(groupEl => {
            groupEl.querySelectorAll('label').forEach(label => {
                label.addEventListener('click', () => {
                    groupEl.querySelectorAll('label').forEach(l => l.classList.remove('ees-active'));
                    label.classList.add('ees-active');
                    label.querySelector('input').checked = true;
                });
            });
        });
        // Blocked user removal
        overlay.querySelectorAll('#ees-blocked-list button').forEach(btn => {
            btn.addEventListener('click', () => {
                const user = btn.dataset.user;
                reloadLists();
                blockedUsers = blockedUsers.filter(u => u !== user);
                saveBlockedUsers();
                btn.closest('.ees-user-item').remove();
                toast(`Unblocked ${user}`);
            });
        });
        document.getElementById('ees-following-btn').addEventListener('click', async () => {
            const hint = document.getElementById('ees-following-hint');
            hint.textContent = 'Reading your Following list...';
            const ok = await refreshFollowing(true);
            hint.textContent = ok ? followingLabel()
                : 'Could not read it. Log in to Erome in this browser, then try again.';
        });
        // Favorite user removal
        overlay.querySelectorAll('#ees-favorite-list button').forEach(btn => {
            btn.addEventListener('click', () => {
                const user = btn.dataset.user;
                btn.closest('.ees-user-item').remove();
                toggleFavorite(user); // currently favorited, so this removes + updates cards
            });
        });
        // Save
        document.getElementById('ees-save-btn').addEventListener('click', () => {
            const cf = overlay.querySelector('#ees-content-filter input:checked');
            settings.contentFilter = cf ? cf.value : 'all';
            settings.autoLoadPages = document.getElementById('ees-autoload').checked;
            settings.hideViewedAlbums = document.getElementById('ees-hideviewed').checked;
            settings.hideVerifiedUsers = document.getElementById('ees-hideverified').checked;
            settings.highlightFollowing = document.getElementById('ees-hlfollowing').checked;
            settings.minVideoDuration = Math.max(0, parseInt(document.getElementById('ees-mindur').value, 10) || 0);
            settings.blacklistKeywords = document.getElementById('ees-keywords').value.trim();
            settings.backupReminderDays = Math.max(0, parseInt(document.getElementById('ees-backupdays').value, 10) || 0);
            settings.sortMode = document.getElementById('ees-sort').value;
            const pf = overlay.querySelector('#ees-preview-filter input:checked');
            settings.previewContent = pf ? pf.value : 'videos';
            const pb = overlay.querySelector('#ees-preview-buttons input:checked');
            settings.previewButtons = pb ? pb.value : 'auto';
            saveSettings(); close();
            toast('Settings saved - reloading…');
            setTimeout(() => location.reload(), 500);
        });
        // Reset
        document.getElementById('ees-reset-btn').addEventListener('click', () => {
            if (!confirm('Reset ALL settings, viewed, favorites, blocked and history data?')) return;
            settings = { ...DEFAULTS }; saveSettings();
            viewedAlbums = new Map(); saveViewed();
            blockedUsers = []; saveBlockedUsers();
            favoriteUsers = []; saveFavoriteUsers();
            histEntries = []; saveHistory();
            followState = { names: [], at: 0, tried: 0 }; followSet = new Set(); gmSave(FOLLOWING_KEY, followState);
            sessionStorage.removeItem(SCROLL_KEY);
            toast('Everything reset - reloading…');
            setTimeout(() => location.reload(), 500);
        });
        // Clear old viewed
        document.getElementById('ees-clear-old-viewed-btn').addEventListener('click', () => {
            const cutoff = Date.now() - VIEWED_MAX_AGE_DAYS * 24 * 3600 * 1000;
            let n = 0;
            reloadLists();
            for (const [u, t] of viewedAlbums) {
                if (t < cutoff) { viewedAlbums.delete(u); n++; }
            }
            saveViewed();
            toast(n ? `Cleared ${n} entries older than ${VIEWED_MAX_AGE_DAYS} days` : 'Nothing that old');
        });
        // Clear all viewed
        document.getElementById('ees-clear-viewed-btn').addEventListener('click', () => {
            if (!confirm(`Clear ${viewedAlbums.size} viewed albums?`)) return;
            viewedAlbums = new Map(); saveViewed();
            toast('Viewed history cleared');
        });
        // Clear blocked
        document.getElementById('ees-clear-blocked-btn').addEventListener('click', () => {
            if (!confirm(`Unblock all ${blockedUsers.length} users?`)) return;
            blockedUsers = []; saveBlockedUsers();
            toast('All users unblocked - reloading…');
            setTimeout(() => location.reload(), 500);
        });
        // Export
        document.getElementById('ees-export-btn').addEventListener('click', exportBackup);
        // Import (handles both old array-format and new object-format viewed data)
        document.getElementById('ees-import-btn').addEventListener('click', () => {
            document.getElementById('ees-import-file').click();
        });
        document.getElementById('ees-import-file').addEventListener('change', e => {
            const file = e.target.files[0];
            if (!file) return;
            const reader = new FileReader();
            reader.onload = () => {
                try {
                    const data = JSON.parse(reader.result);
                    if (data.settings) { settings = { ...DEFAULTS, ...data.settings }; saveSettings(); }
                    if (Array.isArray(data.viewedAlbums)) {
                        const now = Date.now();
                        viewedAlbums = new Map(data.viewedAlbums.map(u => [u, now]));
                        saveViewed();
                    } else if (data.viewedAlbums && typeof data.viewedAlbums === 'object') {
                        viewedAlbums = new Map(Object.entries(data.viewedAlbums));
                        saveViewed();
                    }
                    if (Array.isArray(data.blockedUsers)) { blockedUsers = namesOnly(data.blockedUsers); saveBlockedUsers(); }
                    if (Array.isArray(data.favoriteUsers)) { favoriteUsers = namesOnly(data.favoriteUsers); saveFavoriteUsers(); }
                    if (Array.isArray(data.history)) { histEntries = data.history.filter(usableEntry); saveHistory(); }
                    toast('Imported - reloading…');
                    setTimeout(() => location.reload(), 500);
                } catch { toast('Invalid file'); }
            };
            reader.readAsText(file);
        });
        return overlay;
    }
    // =========================================================================
    // BACKUP: the export file, and a reminder to make one. Everything lives in
    // the userscript manager's storage, which is lost with the manager or the
    // browser profile, so the script asks now and then.
    // =========================================================================
    const DAY_MS = 86400000;
    const BACKUP_ASK_AGAIN_DAYS = 7; // after a reminder is ignored
    const BACKUP_WORTH = 20;         // remembered items before a backup matters
    function exportBackup() {
        reloadLists(); // other tabs may have added to them
        const data = {
            settings,
            viewedAlbums: Object.fromEntries(viewedAlbums),
            blockedUsers,
            favoriteUsers,
            history: histEntries,
            exportDate: new Date().toISOString(),
            version: EES_VERSION,
        };
        const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = `ees-backup-${new Date().toISOString().slice(0,10)}.json`;
        a.click();
        URL.revokeObjectURL(a.href);
        gmSave(BACKUP_KEY, { ...gmLoad(BACKUP_KEY, {}), last: Date.now() });
        toast('Settings exported');
    }
    function lastBackupLabel() {
        const last = gmLoad(BACKUP_KEY, {}).last;
        return last ? `Last backup: ${new Date(last).toLocaleDateString()}` : 'No backup made yet';
    }
    function maybeRemindBackup() {
        const days = settings.backupReminderDays;
        if (!(days > 0)) return;
        const kept = viewedAlbums.size + favoriteUsers.length + blockedUsers.length + histEntries.length;
        if (kept < BACKUP_WORTH) return;
        const st = gmLoad(BACKUP_KEY, {});
        const now = Date.now();
        if (st.last && now - st.last < days * DAY_MS) return;
        if (st.asked && now - st.asked < BACKUP_ASK_AGAIN_DAYS * DAY_MS) return;
        gmSave(BACKUP_KEY, { ...st, asked: now }); // saved first, so other tabs stay quiet
        const ago = st.last ? Math.floor((now - st.last) / DAY_MS) : 0;
        toast(st.last ? `Your last backup was ${ago} days ago.`
            : 'Your viewed albums, favorites and history have no backup yet.',
            'Back up now', exportBackup, 15000);
    }
    // =========================================================================
    // FOLLOWING: the uploaders you follow on Erome (www.erome.com/user/following),
    // so their albums stand out in any list. Read about once a day, and again
    // when you open that page or press a Follow button.
    // =========================================================================
    const FOLLOWING_KEY = 'ees_following'; // { names, at: last full read, tried: last attempt }
    const FOLLOWING_EVERY_MS = DAY_MS;
    const FOLLOWING_RETRY_MS = 10 * 60 * 1000;
    const FOLLOWING_PAGE_GAP_MS = 1500; // between pages of the list, to stay clear of "429 Slow Down"
    const FOLLOWING_MAX_PAGES = 40;     // 50 names a page
    const FOLLOWING_PATH = /^\/user\/following\/?$/;
    let followState = { names: [], at: 0, tried: 0, ...gmLoad(FOLLOWING_KEY, {}) };
    let followSet = new Set((followState.names || []).map(n => n.toLowerCase()));
    function isFollowed(name) {
        return !!name && settings.highlightFollowing !== false && followSet.has(String(name).toLowerCase());
    }
    function followingLabel() {
        if (!followState.at) return 'Your Following list has not been read yet. It is read when you are logged in to Erome.';
        return `${followState.names.length} followed, list read ${timeAgo(followState.at)}.`;
    }
    function followedNamesIn(doc) {
        return Array.from(doc.querySelectorAll('.user-list .user-list-name a:not(.user-list-icon):not(.user-list-avatar)'))
            .map(a => a.textContent.trim()).filter(Boolean);
    }
    function markFollowedAlbum(albumEl) {
        // A reposted album shows two names: each is judged on its own.
        let any = false;
        albumEl.querySelectorAll('.album-user').forEach(u => {
            const on = isFollowed(u.textContent.trim());
            u.classList.toggle('ees-following-name', on);
            if (on) { u.title = 'You follow this uploader'; any = true; } else u.removeAttribute('title');
        });
        albumEl.classList.toggle('ees-following', any);
    }
    function markFollowing() {
        document.querySelectorAll('.album').forEach(markFollowedAlbum);
        const up = document.querySelector('a#user_name');
        if (up) up.classList.toggle('ees-following-name', isFollowed(up.textContent.trim()));
        renderHistory();
    }
    function setFollowing(names, at) {
        const seen = new Set();
        followState.names = names.filter(n => {
            const k = n.toLowerCase();
            if (seen.has(k)) return false;
            seen.add(k); return true;
        });
        if (at) followState.at = at;
        followSet = seen;
        gmSave(FOLLOWING_KEY, followState);
        markFollowing();
    }
    // One page of the list: its names and how many pages there are, or null
    // when Erome answered with something else (logged out, it sends the login page).
    async function fetchFollowingPage(n) {
        const res = await fetch(`/user/following?page=${n}`, { credentials: 'same-origin' });
        if (!res.ok) {
            const wait = noteFetchFailure(res);
            throw new Error(`HTTP ${res.status}, waiting ${wait}s. ${throttleDetails(res)}`);
        }
        noteFetchSuccess();
        const doc = new DOMParser().parseFromString(await res.text(), 'text/html');
        const names = followedNamesIn(doc);
        const landed = res.url ? new URL(res.url, location.href).pathname : '/user/following';
        if (!names.length && (!FOLLOWING_PATH.test(landed) || doc.querySelector('input[type="password"]'))) return null;
        let pages = 1;
        doc.querySelectorAll('.pagination a[href*="page="]').forEach(a => {
            const m = (a.getAttribute('href') || '').match(/[?&]page=(\d+)/);
            if (m) pages = Math.max(pages, parseInt(m[1], 10));
        });
        return { names, pages };
    }
    // Only read the list when this page shows you are logged in (Erome's menu has
    // Settings and Notifications then). A logged-out request for the Following page
    // makes Erome remember it, and logging in then lands there instead of the home page.
    function loggedInHere() {
        return !!document.querySelector('a[href$="/user/edit"], a[href$="/user/notifications"], a[href*="logout"]');
    }
    let followBusy = false;
    async function refreshFollowing(force) {
        if (followBusy || slowedDown()) return false;
        // With many tabs open only one reads the list: the others see its attempt.
        const stored = { names: [], at: 0, tried: 0, ...gmLoad(FOLLOWING_KEY, {}) };
        if (stored.at > followState.at) {
            followState = stored;
            followSet = new Set(stored.names.map(n => n.toLowerCase()));
            markFollowing();
        }
        if (!loggedInHere()) return false;
        const now = Date.now();
        const every = FOLLOWING_PATH.test(location.pathname) ? FOLLOWING_RETRY_MS : FOLLOWING_EVERY_MS;
        if (!force && (now - stored.at < every || now - stored.tried < FOLLOWING_RETRY_MS)) return false;
        followBusy = true;
        followState.tried = now;
        gmSave(FOLLOWING_KEY, followState);
        try {
            const first = await fetchFollowingPage(1);
            if (!first) return false; // not logged in: keep what we have
            let names = first.names;
            const pages = Math.min(first.pages, FOLLOWING_MAX_PAGES);
            for (let p = 2; p <= pages; p++) {
                await new Promise(r => setTimeout(r, FOLLOWING_PAGE_GAP_MS));
                const next = await fetchFollowingPage(p);
                if (!next) return false;
                names = names.concat(next.names);
            }
            setFollowing(names, Date.now());
            return true;
        } catch (err) {
            console.warn('[EES] following list:', err);
            return false;
        } finally {
            followBusy = false;
        }
    }
    function setupFollowing() {
        if (settings.highlightFollowing === false) return;
        // The Following page itself is the freshest word on the people shown on it.
        if (FOLLOWING_PATH.test(location.pathname)) {
            const here = followedNamesIn(document);
            if (here.length) setFollowing(followState.names.concat(here));
        }
        markFollowing();
        // Follow or unfollow someone: read the list again shortly after.
        document.addEventListener('click', e => {
            const t = e.target;
            if (t && t.closest && t.closest('.user-follow, .user-unfollow'))
                setTimeout(() => refreshFollowing(true), 2500);
        }, true);
        // Wait out a "slow down" first instead of skipping the read for this page.
        const start = () => {
            if (slowedDown()) setTimeout(start, slowDownUntil - Date.now() + 1000);
            else refreshFollowing(false);
        };
        setTimeout(start, 2000 + Math.random() * 3000);
    }
    // =========================================================================
    // HISTORY: the albums, profiles and searches you opened, newest first. Kept only in
    // this browser (GM storage), capped at HISTORY_MAX entries. Opened with
    // the clock button above the gear, or H.
    // =========================================================================
    const HISTORY_KEY = 'ees_history';
    const HISTORY_MAX = 300;
    // Paths on www.erome.com that are site pages, not profiles.
    const NOT_PROFILES = new Set(['a', 'explore', 'search', 'user', 'login', 'register', 'videos',
        'faq', 'terms', 'privacy', 'dmca', 'contact', 'upload', 'settings', 'notifications', 'messages']);
    let histEntries = loadHistory(); // not `history`: that name is the browser's own
    // Its link is opened with a click, so it has to lead to Erome.
    function usableEntry(h) {
        return !!h && !!h.kind && typeof h.url === 'string' && h.url.startsWith('https://www.erome.com/');
    }
    function loadHistory() {
        const raw = gmLoad(HISTORY_KEY, []);
        return Array.isArray(raw) ? raw.filter(usableEntry) : [];
    }
    function saveHistory() { gmSave(HISTORY_KEY, histEntries.slice(0, HISTORY_MAX)); }
    function profileNameOfPage() {
        if (getPageType() === 'album') return null;
        const m = location.pathname.match(/^\/([^/?#]+)\/?$/);
        if (!m || NOT_PROFILES.has(m[1].toLowerCase())) return null;
        // A profile page shows albums; an unknown site page does not.
        return document.querySelector('#albums, .album') ? decodeURIComponent(m[1]) : null;
    }
    // The words of a search results page (every page of it is one entry).
    function searchOfPage() {
        if (!/^\/search\/?$/.test(location.pathname)) return '';
        return (new URLSearchParams(location.search).get('q') || '').replace(/\s+/g, ' ').trim();
    }
    function textOf(el) {
        if (!el) return '';
        const c = el.cloneNode(true);
        c.querySelectorAll('.ees-mark-viewed-btn').forEach(x => x.remove());
        return c.textContent.replace(/\s+/g, ' ').trim();
    }
    // Called once per page load, before anything decorates the page.
    function recordHistory() {
        let entry = null;
        if (getPageType() === 'album') {
            const url = canonicalAlbumUrl(location.href);
            const groups = Array.from(document.querySelectorAll('.media-group'));
            const videos = groups.filter(g => g.querySelector('video')).length;
            const up = document.querySelector('a#user_name');
            const og = document.querySelector('meta[property="og:image"]');
            entry = {
                kind: 'album', url,
                title: textOf(document.querySelector('h1.album-title-page') || document.querySelector('h1')) || url.split('/').pop(),
                user: up ? up.textContent.trim() : '',
                videos, photos: groups.length - videos,
                cover: og ? og.content : '',
            };
        } else if (searchOfPage()) {
            const q = searchOfPage();
            entry = { kind: 'search', url: `https://www.erome.com/search?q=${encodeURIComponent(q)}`, title: q };
        } else {
            const name = profileNameOfPage();
            if (!name) return;
            entry = { kind: 'profile', url: `https://www.erome.com/${encodeURIComponent(name)}`, title: name };
        }
        histEntries = loadHistory();
        const i = histEntries.findIndex(h => h.url === entry.url);
        const old = i >= 0 ? histEntries.splice(i, 1)[0] : null;
        histEntries.unshift({ ...(old || {}), ...entry, last: Date.now(), opens: ((old && old.opens) || 0) + 1 });
        saveHistory();
    }
    function historyMarkSent(urls) {
        const set = new Set(urls);
        let changed = false;
        histEntries = loadHistory();
        histEntries.forEach(h => { if (set.has(h.url) && !h.sent) { h.sent = true; changed = true; } });
        if (changed) saveHistory();
    }
    GM_addStyle(`
        #ees-hist-fab {
            position: fixed; bottom: 80px; right: 74px; z-index: 999997;
            width: 40px; height: 40px; border-radius: 50%;
            background: #6c5ce7; color: #fff; border: none; cursor: pointer;
            box-shadow: 0 4px 16px rgba(108,92,231,.4);
            display: flex; align-items: center; justify-content: center;
            transition: transform .15s; -webkit-user-select: none; user-select: none;
        }
        #ees-hist-fab:hover { transform: scale(1.1); }
        #ees-hist-fab svg { width: 20px; height: 20px; }
        #ees-hist {
            position: fixed; right: 20px; bottom: 132px; z-index: 999998;
            width: 440px; max-width: calc(100vw - 24px); max-height: min(70vh, 640px);
            display: none; flex-direction: column;
            background: #1a1a2e; color: #e0e0e0; border: 1px solid #333; border-radius: 12px;
            box-shadow: 0 20px 60px rgba(0,0,0,.6);
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; font-size: 13px;
        }
        #ees-hist.ees-open { display: flex; }
        #ees-hist * { box-sizing: border-box; }
        .ees-hist-head { display: flex; align-items: center; gap: 8px; padding: 12px 14px 8px; }
        .ees-hist-head b { flex: 1; font-size: 15px; }
        .ees-hist-head span { color: #777; font-size: 12px; }
        .ees-hist-bar { display: flex; gap: 6px; padding: 0 14px 10px; align-items: center; }
        .ees-hist-seg button {
            background: none; border: none; color: #aaa; padding: 5px 10px; border-radius: 6px;
            cursor: pointer; font-size: 13px;
        }
        .ees-hist-seg button.ees-on { background: #2a2a3e; color: #fff; }
        .ees-hist-bar input {
            flex: 1; min-width: 0; height: 30px; padding: 0 10px; font-size: 13px;
            background: #222; border: 1px solid #444; border-radius: 6px; color: #fff;
        }
        .ees-hist-list { overflow-y: auto; flex: 1; }
        .ees-hist-grp { color: #777; font-size: 12px; padding: 10px 14px 4px; }
        .ees-hist-row {
            display: flex; align-items: center; gap: 10px; padding: 7px 14px;
            border-top: 1px solid #24243a; color: inherit; text-decoration: none;
        }
        .ees-hist-row:hover { background: #22223a; }
        .ees-hist-pic {
            width: 56px; height: 40px; border-radius: 6px; flex: none; object-fit: cover;
            background: #2a2a3e; display: flex; align-items: center; justify-content: center; color: #888;
        }
        .ees-hist-av {
            width: 40px; height: 40px; margin: 0 8px; border-radius: 50%; flex: none;
            background: #6c5ce740; color: #a29bfe; font-weight: 600; font-size: 15px;
            display: flex; align-items: center; justify-content: center;
        }
        .ees-hist-txt { flex: 1; min-width: 0; }
        .ees-hist-t { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; color: #eee; font-size: 14px; }
        .ees-hist-s { color: #999; font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .ees-hist-s .ees-hist-sent { color: #2ecc71; }
        .ees-hist-s .ees-hist-fol { color: #00d2d3; }
        .ees-hist-when { color: #777; font-size: 12px; white-space: nowrap; }
        .ees-hist-ic {
            background: none; border: none; color: #999; cursor: pointer; padding: 4px 6px;
            border-radius: 6px; font-size: 15px; line-height: 1;
        }
        .ees-hist-ic:hover { background: #333; color: #fff; }
        .ees-hist-foot {
            display: flex; gap: 8px; align-items: center; padding: 10px 14px;
            border-top: 1px solid #2a2a3e; color: #888; font-size: 12px;
        }
        .ees-hist-foot span { flex: 1; }
        .ees-hist-empty { padding: 24px 14px; color: #888; text-align: center; }
    `);
    const CLOCK_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 8v4l2 2"/><path d="M3.05 11a9 9 0 1 1 .5 4m-.5 5v-5h5"/></svg>';
    let histPanel = null, histFilter = 'all';
    function escHtml(s) {
        return String(s == null ? '' : s).replace(/[&<>"']/g, c =>
            ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    }
    function dayLabel(ts) {
        const d = new Date(ts), today = new Date();
        const start = new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime();
        if (ts >= start) return 'Today';
        if (ts >= start - 86400000) return 'Yesterday';
        if (ts >= start - 6 * 86400000) return d.toLocaleDateString(undefined, { weekday: 'long' });
        return d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: d.getFullYear() === today.getFullYear() ? undefined : 'numeric' });
    }
    function whenLabel(ts) {
        const mins = Math.floor((Date.now() - ts) / 60000);
        if (mins < 1) return 'just now';
        if (mins < 60) return `${mins} min ago`;
        if (mins < 360) return `${Math.floor(mins / 60)} h ago`;
        return new Date(ts).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });
    }
    function countsLabel(h) {
        const p = [];
        if (h.videos) p.push(`${h.videos} video${h.videos === 1 ? '' : 's'}`);
        if (h.photos) p.push(`${h.photos} photo${h.photos === 1 ? '' : 's'}`);
        return p.join(' · ');
    }
    function renderHistory() {
        if (!histPanel) return;
        const q = histPanel.querySelector('input').value.trim().toLowerCase();
        const rows = histEntries.filter(h => (histFilter === 'all' || h.kind === histFilter) &&
            (!q || `${h.title} ${h.user || ''}`.toLowerCase().includes(q)));
        let html = '', lastDay = '';
        rows.forEach(h => {
            const day = dayLabel(h.last);
            if (day !== lastDay) { html += `<div class="ees-hist-grp">${escHtml(day)}</div>`; lastDay = day; }
            const pic = h.kind === 'album'
                ? (h.cover ? `<img class="ees-hist-pic" loading="lazy" referrerpolicy="no-referrer" src="${escHtml(h.cover)}" alt="">`
                           : '<div class="ees-hist-pic">▣</div>')
                : h.kind === 'search' ? '<div class="ees-hist-av">🔍</div>'
                : `<div class="ees-hist-av">${escHtml((h.title[0] || '?').toUpperCase())}</div>`;
            const bits = h.kind === 'album'
                ? [h.user, countsLabel(h)].filter(Boolean).map(escHtml)
                : [h.kind === 'search' ? 'Search' : 'Profile'];
            if (h.opens > 1) bits.push(`opened ${h.opens} times`);
            if (isFollowed(h.kind === 'album' ? h.user : h.kind === 'profile' ? h.title : '')) bits.push('<span class="ees-hist-fol">following</span>');
            if (h.sent) bits.push('<span class="ees-hist-sent">sent to Erome Suite</span>');
            const send = h.kind === 'album'
                ? `<button class="ees-hist-ic" data-act="send" title="Send to Erome Suite (D)">⬇</button>` : '';
            html += `<a class="ees-hist-row" href="${escHtml(h.url)}" data-url="${escHtml(h.url)}">${pic}
                <div class="ees-hist-txt"><div class="ees-hist-t">${escHtml(h.title)}</div>
                <div class="ees-hist-s">${bits.join(' · ')}</div></div>
                <span class="ees-hist-when">${escHtml(whenLabel(h.last))}</span>${send}
                <button class="ees-hist-ic" data-act="remove" title="Remove from history">✕</button></a>`;
        });
        if (!rows.length) html = `<div class="ees-hist-empty">${histEntries.length
            ? 'Nothing matches.' : 'Albums, profiles and searches you open show up here.'}</div>`;
        histPanel.querySelector('.ees-hist-list').innerHTML = html;
        histPanel.querySelector('.ees-hist-count').textContent =
            `${histEntries.length} of ${HISTORY_MAX} kept · only in this browser`;
    }
    function buildHistoryPanel() {
        const p = document.createElement('div');
        p.id = 'ees-hist';
        p.innerHTML = `
            <div class="ees-hist-head"><b>History</b><span>H to open or close</span>
                <button class="ees-hist-ic" data-act="close" title="Close (Esc)">✕</button></div>
            <div class="ees-hist-bar">
                <div class="ees-hist-seg"><button data-f="all" class="ees-on">All</button><button data-f="album">Albums</button><button data-f="profile">Profiles</button><button data-f="search">Searches</button></div>
                <input type="search" placeholder="Search titles and uploaders">
            </div>
            <div class="ees-hist-list"></div>
            <div class="ees-hist-foot"><span class="ees-hist-count"></span>
                <button class="ees-btn-small ees-btn-danger" data-act="clear">Clear history</button></div>`;
        document.body.appendChild(p);
        p.querySelector('input').addEventListener('input', renderHistory);
        p.querySelectorAll('.ees-hist-seg button').forEach(b => b.addEventListener('click', () => {
            p.querySelectorAll('.ees-hist-seg button').forEach(x => x.classList.remove('ees-on'));
            b.classList.add('ees-on'); histFilter = b.dataset.f; renderHistory();
        }));
        p.addEventListener('click', e => {
            const btn = e.target.closest('[data-act]');
            if (!btn) return;
            const act = btn.dataset.act;
            const url = btn.closest('[data-url]')?.dataset.url;
            e.preventDefault(); e.stopPropagation();
            if (act === 'close') toggleHistory(false);
            else if (act === 'clear') {
                if (!histEntries.length || !confirm(`Clear all ${histEntries.length} history entries?`)) return;
                histEntries = []; saveHistory(); renderHistory(); toast('History cleared');
            } else if (act === 'remove' && url) {
                histEntries = loadHistory().filter(h => h.url !== url); saveHistory(); renderHistory();
            } else if (act === 'send' && url) {
                if (!copyText(url)) { toast('Clipboard blocked, could not copy'); return; }
                historyMarkSent([url]); renderHistory();
                toast('Copied for Erome Suite (queued if Watch clipboard is on)');
            }
        });
        return p;
    }
    function toggleHistory(open) {
        if (!histPanel) histPanel = buildHistoryPanel();
        const show = open === undefined ? !histPanel.classList.contains('ees-open') : open;
        if (show) {
            histEntries = loadHistory(); // pick up pages opened in other tabs
            renderHistory();
        }
        histPanel.classList.toggle('ees-open', show);
        if (show && !IS_TOUCH) histPanel.querySelector('input').focus();
    }
    function addHistoryButton() {
        const b = document.createElement('button');
        b.id = 'ees-hist-fab'; b.title = 'History (H)'; b.innerHTML = CLOCK_SVG;
        b.addEventListener('click', e => { e.stopPropagation(); toggleHistory(); });
        document.body.appendChild(b);
        document.addEventListener('click', e => {
            if (histPanel && histPanel.classList.contains('ees-open') && !histPanel.contains(e.target)) toggleHistory(false);
        });
        document.addEventListener('keydown', e => {
            if (e.key === 'Escape' && histPanel && histPanel.classList.contains('ees-open')) { toggleHistory(false); return; }
            // The panel's own search box has the focus when it opens: H still closes it while empty.
            const emptyBox = histPanel && e.target === histPanel.querySelector('input') && !e.target.value;
            if (!emptyBox && (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA' || e.target.isContentEditable)) return;
            if (e.ctrlKey || e.metaKey || e.altKey) return;
            if (document.getElementById('ees-overlay')?.classList.contains('ees-open')) return;
            if (e.key === 'h' || e.key === 'H') { e.preventDefault(); toggleHistory(); }
        });
    }
    // =========================================================================
    // DEBUG: diagnostic report - loader state, duplicate counts, container
    // identity, and the first UNdecorated card's HTML. For diagnosing why
    // later-loaded cards miss decoration or repeat.
    // Trigger: long-press the ⚙ FAB (~0.8s) or the userscript manager menu.
    // =========================================================================
    function buildDebugReport() {
        const lines = [];
        const container = document.querySelector('#albums');
        const all = Array.from(document.querySelectorAll('.album'));
        const inGrid = container ? Array.from(container.querySelectorAll('.album')) : [];
        const undecorated = all.filter(a => !a.dataset.eesDecorated);
        const keyCounts = {};
        all.forEach(a => {
            const k = albumKey(a) || '?';
            keyCounts[k] = (keyCounts[k] || 0) + 1;
        });
        const dups = Object.entries(keyCounts).filter(([, n]) => n > 1);
        lines.push(`EES v${EES_VERSION} debug report`);
        lines.push(`URL: ${location.href}`);
        lines.push(`UA: ${navigator.userAgent}`);
        lines.push(`IS_TOUCH: ${IS_TOUCH}`);
        lines.push(`preview buttons in DOM: ${document.querySelectorAll('.ees-preview-btn').length}; mode=${settings.previewButtons || 'auto'}; force-class=${document.body.classList.contains('ees-force-preview')}`);
        lines.push(`EES loader: currentPage=${currentPage} loading=${loading} noMorePages=${noMorePages} dupOnlyPages=${dupOnlyPages} autoChain=${autoChain} siteLoader=${siteLoaderDetected} autoLoad=${settings.autoLoadPages}`);
        lines.push(`site infiniteScroll sniffed: ${siteScrollSniffed}; #albums containers in DOM: ${document.querySelectorAll('#albums').length}; takeover=${siteTakeover}; last site append: ${lastSiteAppend ? Math.round((Date.now() - lastSiteAppend) / 1000) + 's ago' : 'never'}`);
        lines.push(`recent fetches (fetched/shown/filtered/dupes): ${fetchStats.map(s => `p${s.page}: ${s.fetched}/${s.appended}/${s.filtered}/${s.dups}`).join('  ') || '(none yet)'}`);
        if (lastPreviewDebug) {
            const p = lastPreviewDebug;
            lines.push(`last preview harvest (${p.album}): mediaGroups=${p.mediaGroups} videos=${p.videos} withPoster=${p.withPoster} lazyImgs=${p.lazyImgs} harvested=${p.harvested}; sample: ${p.sample.join(', ') || '-'}`);
        }
        if (getPageType() === 'album') {
            lines.push(`ALBUM PAGE: minDur=${settings.minVideoDuration}s contentFilter=${settings.contentFilter} tempShowAll=${albumTempShowAll} hiddenNow=${albumHiddenCount}`);
            if (albumDurStats) {
                const s = albumDurStats;
                lines.push(`media groups: ${s.groups}${s.fallbackMode ? ' (FALLBACK - no .media-group in template)' : ''}; with video: ${s.videos}; duration sources el/meta/regex/none: ${s.durSrc.el}/${s.durSrc.meta}/${s.durSrc.regex}/${s.durSrc.none}; samples: ${s.samples.join(', ') || '-'}`);
            } else {
                lines.push('media groups: (not evaluated yet - wait a second and re-dump)');
            }
        }
        lines.push(`#albums present: ${!!container}; is the init-time grid: ${container?.dataset.eesRoot === '1'}`);
        lines.push(`.album cards - total: ${all.length}; inside #albums: ${inGrid.length}; UNdecorated: ${undecorated.length}; seen keys: ${seenAlbumKeys.size}`);
        lines.push(`hidden in place (filtered/dup/blocked): ${document.querySelectorAll('.album.ees-hidden').length}; our appended clones live: ${ourClones.length}`);
        lines.push(`duplicated cards in DOM: ${dups.length}${dups.length ? ' - e.g. ' + dups.slice(0, 5).map(([k, n]) => `${k} ×${n}`).join(', ') : ''}`);
        lines.push(`link[rel=next]: ${!!document.querySelector('link[rel="next"]')}; .pagination elements: ${document.querySelectorAll('.pagination').length}`);
        const sample = undecorated[0];
        if (sample) {
            const chain = [];
            let p = sample.parentElement;
            for (let i = 0; p && p !== document.documentElement && i < 6; i++, p = p.parentElement) {
                const cls = String(p.className || '').trim().split(/\s+/).slice(0, 3).join('.');
                chain.push(`${p.tagName.toLowerCase()}${p.id ? '#' + p.id : ''}${cls ? '.' + cls : ''}`);
            }
            lines.push(`first undecorated card's ancestors: ${chain.join(' > ') || '(detached?)'}`);
            lines.push('--- first UNdecorated card HTML (truncated) ---');
            lines.push(sample.outerHTML.slice(0, 4000));
        } else {
            lines.push('(no undecorated cards right now - scroll until new cards appear, then dump again)');
            lines.push('--- first card HTML (truncated) ---');
            lines.push(all[0] ? all[0].outerHTML.slice(0, 4000) : '(no .album on page)');
        }
        return lines.join('\n');
    }
    function showDebugDump() {
        const html = buildDebugReport();
        document.getElementById('ees-debug-overlay')?.remove();
        const overlay = document.createElement('div');
        overlay.id = 'ees-debug-overlay';
        overlay.innerHTML = `
            <div class="ees-debug-box">
                <div class="ees-debug-head">
                    <span>EES debug report: copy &amp; paste it into a bug report</span>
                    <button id="ees-debug-close">&times;</button>
                </div>
                <textarea id="ees-debug-text" readonly></textarea>
                <button class="ees-btn ees-btn-primary" id="ees-debug-copy">Copy to clipboard</button>
            </div>`;
        document.body.appendChild(overlay);
        const ta = overlay.querySelector('#ees-debug-text');
        ta.value = html;
        overlay.querySelector('#ees-debug-close').addEventListener('click', () => overlay.remove());
        overlay.addEventListener('click', e => { if (e.target === overlay) overlay.remove(); });
        overlay.querySelector('#ees-debug-copy').addEventListener('click', async () => {
            try {
                await navigator.clipboard.writeText(ta.value);
                toast('Copied. Paste it into a bug report');
            } catch {
                ta.focus(); ta.select();
                toast('Clipboard blocked - long-press the text and copy manually');
            }
        });
        ta.focus(); ta.select();
    }
    function addFAB() {
        const fab = document.createElement('button');
        fab.id = 'ees-fab'; fab.title = 'Enhancement Suite Settings (long-press: debug HTML dump)';
        fab.innerHTML = '⚙<span id="ees-fab-badge"></span>';
        document.body.appendChild(fab);
        let panel = null;
        // Long-press (~0.8s) opens the debug dump; a normal tap opens settings.
        let lpTimer = null, lpFired = false;
        fab.addEventListener('pointerdown', () => {
            lpFired = false;
            clearTimeout(lpTimer);
            lpTimer = setTimeout(() => { lpFired = true; showDebugDump(); }, 800);
        });
        ['pointerup', 'pointerleave', 'pointercancel'].forEach(t =>
            fab.addEventListener(t, () => clearTimeout(lpTimer)));
        fab.addEventListener('contextmenu', e => e.preventDefault()); // mobile long-press menu
        fab.addEventListener('click', () => {
            if (lpFired) { lpFired = false; return; } // long-press already handled
            if (!panel) panel = buildSettingsPanel();
            panel.classList.toggle('ees-open');
        });
    }
    GM_registerMenuCommand('⚙ Enhancement Suite Settings', () => document.getElementById('ees-fab')?.click());
    GM_registerMenuCommand('🐛 Copy debug report', showDebugDump);
    GM_registerMenuCommand('⬇ Send visible albums to Erome Suite', () => {
        if (getPageType() === 'album') sendCurrentAlbumToSuite();
        else sendAlbumsToSuite(getNavAlbums());
    });
    GM_registerMenuCommand('👁 Watch this album in Erome Suite', () => {
        if (getPageType() === 'album') { watchInSuite([canonicalAlbumUrl(location.href)]); return; }
        const albums = getNavAlbums();
        const target = (navIndex >= 0 && navIndex < albums.length) ? albums[navIndex] : null;
        if (target) watchInSuite([albumUrlOf(target)]);
        else toast('Open an album, or select one with J/K, then try again');
    });
    GM_registerMenuCommand('🔑 Send this login to Erome Suite', sendLoginToSuite);
    // =========================================================================
    // LISTING: FILTER, SORT, BLOCK, FAVORITE
    // =========================================================================
    function getBlacklistRegex() {
        const kw = settings.blacklistKeywords;
        if (!kw) return null;
        const words = kw.split(',').map(w => w.trim()).filter(Boolean);
        if (!words.length) return null;
        const any = words.map(w => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|');
        // Whole words: "ai" is not "hair" or "Thailand".
        return new RegExp(`(?<![\\p{L}\\p{N}])(?:${any})(?![\\p{L}\\p{N}])`, 'iu');
    }
    function albumMatchesFilter(albumEl) {
        const hasVideos = !!albumEl.querySelector('.album-videos');
        const hasImages = !!albumEl.querySelector('.album-images');
        if (settings.contentFilter === 'videos' && !hasVideos) return false;
        if (settings.contentFilter === 'images' && (hasVideos || !hasImages)) return false;
        if (settings.hideVerifiedUsers) {
            const infos = albumEl.querySelector('.album-infos');
            // Look for the icon, not the word: the album title is in there too.
            if (infos && (infos.querySelector('[class*="check-circle"], [class*="verified"]')
                || Array.from(infos.querySelectorAll('use')).some(u =>
                    Array.from(u.attributes).some(a => a.value.includes('check-circle'))))) return false;
        }
        if (settings.hideViewedAlbums) {
            const link = albumEl.querySelector('a.album-link');
            if (link && viewedAlbums.has(canonicalAlbumUrl(link.href))) return false;
        }
        // Keyword blacklist
        const kwRegex = getBlacklistRegex();
        if (kwRegex) {
            const title = albumEl.querySelector('.album-title')?.textContent || '';
            if (kwRegex.test(title)) return false;
        }
        // Blocked users
        if (blockedUsers.length) {
            const username = getAlbumUsername(albumEl);
            if (username && blockedUsers.includes(username)) return false;
        }
        return true;
    }
    function getAlbumSortValue(albumEl) {
        const viewsEl = albumEl.querySelector('.album-bottom-views');
        const views = viewsEl ? parseViewCount(viewsEl.textContent.replace(/[^\d,.kK]/g, '')) : 0;
        const vEl = albumEl.querySelector('.album-videos');
        const iEl = albumEl.querySelector('.album-images');
        const vCount = vEl ? parseInt(vEl.textContent.match(/\d+/)?.[0] || '0', 10) : 0;
        const iCount = iEl ? parseInt(iEl.textContent.match(/\d+/)?.[0] || '0', 10) : 0;
        const mediaCount = vCount + iCount;
        return { views, mediaCount };
    }
    // Favorites always float to the top; within each group, apply the chosen
    // sort mode ('default' preserves original order via index map - stable).
    function sortAlbums(container) {
        const albums = Array.from(container.querySelectorAll('.album'));
        if (albums.length < 2) return;
        if (settings.sortMode === 'default' && !favoriteUsers.length) return;
        const origIndex = new Map(albums.map((el, i) => [el, i]));
        albums.sort((a, b) => {
            const aFav = a.classList.contains('ees-favorited') ? 0 : 1;
            const bFav = b.classList.contains('ees-favorited') ? 0 : 1;
            if (aFav !== bFav) return aFav - bFav;
            if (settings.sortMode !== 'default') {
                const av = getAlbumSortValue(a);
                const bv = getAlbumSortValue(b);
                let cmp = 0;
                switch (settings.sortMode) {
                    case 'views-desc': cmp = bv.views - av.views; break;
                    case 'views-asc': cmp = av.views - bv.views; break;
                    case 'media-desc': cmp = bv.mediaCount - av.mediaCount; break;
                    case 'media-asc': cmp = av.mediaCount - bv.mediaCount; break;
                }
                if (cmp !== 0) return cmp;
            }
            return origIndex.get(a) - origIndex.get(b);
        });
        albums.forEach(el => container.appendChild(el));
    }
    function markAlbumClick(albumEl) {
        const link = albumEl.querySelector('a.album-link');
        if (!link || link.dataset.eesBound) return;
        link.dataset.eesBound = '1';
        link.addEventListener('mousedown', e => {
            // Left or middle click only - right-click (context menu) must NOT mark viewed
            if (e.button !== 0 && e.button !== 1) return;
            const key = canonicalAlbumUrl(link.href);
            reloadLists();
            if (!viewedAlbums.has(key)) {
                viewedAlbums.set(key, Date.now());
                saveViewed();
            }
        });
    }
    function addBlockButton(albumEl) {
        if (albumEl.querySelector('.ees-block-user-btn')) return;
        const username = getAlbumUsername(albumEl);
        if (!username) return;
        const btn = document.createElement('button');
        btn.className = 'ees-block-user-btn';
        btn.textContent = '✕ Block';
        btn.title = `Block ${username}`;
        btn.addEventListener('click', e => {
            e.preventDefault();
            e.stopPropagation();
            blockUser(username);
        });
        albumEl.appendChild(btn);
    }
    function addFavButton(albumEl) {
        if (albumEl.querySelector('.ees-fav-user-btn')) return;
        const username = getAlbumUsername(albumEl);
        if (!username) return;
        const isFav = favoriteUsers.includes(username);
        if (isFav) albumEl.classList.add('ees-favorited');
        const btn = document.createElement('button');
        btn.className = 'ees-fav-user-btn';
        btn.textContent = isFav ? '★' : '☆';
        btn.title = isFav ? `Unfavorite ${username}` : `Favorite ${username}`;
        btn.addEventListener('click', e => {
            e.preventDefault();
            e.stopPropagation();
            toggleFavorite(username);
        });
        albumEl.appendChild(btn);
    }
    function decorateAlbum(albumEl) {
        albumEl.dataset.eesDecorated = '1';
        const k = albumKey(albumEl);
        if (k) seenAlbumKeys.add(k);
        fixLazyImages(albumEl);
        markAlbumClick(albumEl);
        addBlockButton(albumEl);
        addFavButton(albumEl);
        addPreviewButton(albumEl);
        markFollowedAlbum(albumEl);
        const link = albumEl.querySelector('a.album-link');
        const key = link ? canonicalAlbumUrl(link.href) : null;
        if (key && viewedAlbums.has(key)) {
            albumEl.classList.add('ees-viewed');
            albumEl.title = 'Viewed ' + timeAgo(viewedAlbums.get(key));
        }
    }
    function applyListingFilter() {
        const container = document.querySelector('#albums');
        if (!container) return;
        container.dataset.eesRoot = '1'; // marker: the grid we initialized on
        filteredCount = 0;
        container.querySelectorAll('.album').forEach(album => {
            if (!albumMatchesFilter(album)) {
                // REMOVE, don't hide: the grid's row-clearing CSS counts DOM
                // children (visible or not), so a display:none card leaves a
                // blank spot where it sits in the child order. Removal
                // re-indexes the children and rows close up cleanly.
                const k = albumKey(album);
                if (k) seenAlbumKeys.add(k);
                album.remove();
                filteredCount++;
            } else {
                decorateAlbum(album);
            }
        });
        sortAlbums(container);
        updateBadge();
    }
    // Process any album that lands in the DOM. Our own clones are flagged
    // BEFORE they're appended, so an undecorated card is proof the SITE is
    // rendering cards itself (its own infinite scroll / layout engine). In
    // that case our fetch-loader yields permanently and withdraws the clones
    // it already appended - they're foreign bodies the site's layout JS will
    // never position, and their keys are forgotten so the site's own delivery
    // of that content isn't mistaken for duplicates.
    // Filtered and duplicate cards are HIDDEN in place, never removed:
    // removing nodes the site's JS owns breaks its layout.
    function setupListingObserver() {
        const mo = new MutationObserver(muts => {
            let touched = false;
            muts.forEach(m => m.addedNodes.forEach(n => {
                if (n.nodeType !== 1) return;
                const albums = n.matches?.('.album')
                    ? [n]
                    : Array.from(n.querySelectorAll?.('.album') || []);
                albums.forEach(a => {
                    if (a.dataset.eesDecorated) return; // ours / already processed
                    lastSiteAppend = Date.now(); // a card we didn't insert = site loader alive
                    if (!siteLoaderDetected) {
                        siteLoaderDetected = true;
                        hideLoader();
                        ourClones.forEach(c => {
                            const ck = albumKey(c);
                            if (ck) seenAlbumKeys.delete(ck);
                            c.remove(); // our own nodes - safe to remove
                        });
                        ourClones = [];
                    }
                    const k = albumKey(a);
                    if (k && seenAlbumKeys.has(k)) { // duplicate - remove it
                        a.remove();
                        touched = true;
                        return;
                    }
                    if (!albumMatchesFilter(a)) {
                        // REMOVE, not hide: hidden cards still count as DOM
                        // children for the grid's row-clearing CSS and leave
                        // blank spots. Card-level removal is safe - the site's
                        // loader appends pages and forgets them.
                        if (k) seenAlbumKeys.add(k);
                        a.remove();
                        filteredCount++;
                    } else {
                        decorateAlbum(a);
                    }
                    touched = true;
                });
            }));
            if (touched) updateBadge();
        });
        mo.observe(document.body, { childList: true, subtree: true });
    }
    // =========================================================================
    // INFINITE SCROLL
    // =========================================================================
    let currentPage = 1, loading = false, noMorePages = false, dupOnlyPages = 0;
    let siteTakeover = false; // we resumed loading after the site's loader died
    let lastSiteAppend = 0;   // last time the SITE's loader inserted a card
    let autoChain = 0;              // consecutive auto-fetches that showed nothing
    let siteLoaderDetected = false; // site's own scroll-loader seen → ours yields
    let ourClones = [];             // cards OUR loader appended - withdrawn if the site's loader appears
    let retryTimer = null;          // the one pending retry after a failed fetch
    const AUTO_CHAIN_MAX = 8;       // pages in a row that showed nothing before asking
    const AUTO_CHAIN_GAP_MS = 1000; // pause between pages loaded without scrolling
    const fetchStats = [];          // last 10 fetches: {page, fetched, appended, filtered, dups}
    function buildPageUrl(pageNum) {
        const path = location.pathname;
        const params = new URLSearchParams(location.search);
        params.set('page', pageNum);
        if (path.startsWith('/explore')) return `/explore?${params}`;
        if (path.startsWith('/search')) return `/search?${params}`;
        if (path.startsWith('/user/feed')) return `/user/feed?${params}`;
        if (path.startsWith('/user/liked')) return `/user/liked?${params}`;
        if (path.startsWith('/user/saved')) return `/user/saved?${params}`;
        if (/^\/[^/]+\/?$/.test(path)) return `${path}?${params}`;
        return `?${params}`;
    }
    function ensureLoader() {
        let loader = document.getElementById('ees-loader');
        if (!loader) {
            loader = document.createElement('div'); loader.id = 'ees-loader';
            const cs = document.querySelectorAll('#albums');
            const c = cs[cs.length - 1]; // after the LAST stacked container
            if (c) c.parentElement.insertBefore(loader, c.nextSibling);
            else document.body.appendChild(loader);
        }
        return loader;
    }
    function showLoader(msg) {
        const loader = ensureLoader();
        loader.innerHTML = `<span class="ees-spinner"></span> ${msg || 'Loading…'}`;
        loader.style.display = '';
    }
    function showLoadMore() {
        const loader = ensureLoader();
        loader.textContent = `Your filters hid everything on the last ${autoChain} pages. `;
        const b = document.createElement('button');
        b.className = 'ees-btn-small ees-btn-secondary';
        b.textContent = 'Load more';
        b.addEventListener('click', () => { autoChain = 0; loadNextPage(); });
        loader.appendChild(b);
        loader.style.display = '';
    }
    function showEndMarker() {
        const loader = ensureLoader();
        loader.textContent = 'End of results';
        loader.style.display = '';
    }
    function hideLoader() {
        const l = document.getElementById('ees-loader'); if (l) l.style.display = 'none';
    }
    // If filtering left the page shorter than the viewport, the scroll event
    // never fires - so proactively load until scrollable or out of pages.
    function maybeLoadMore() {
        if (!settings.autoLoadPages || !scrollArmed || loading || noMorePages || siteLoaderDetected) return;
        if (document.body.scrollHeight <= window.innerHeight + 800) loadNextPage();
    }
    async function loadNextPage() {
        if (!scrollArmed || loading || noMorePages || !settings.autoLoadPages || siteLoaderDetected) return;
        if (slowedDown() || retryTimer) return; // a retry is already scheduled
        loading = true; showLoader();
        const nextPage = currentPage + 1;
        let stat = null, failed = 0, details = '';
        try {
            const res = await fetch(buildPageUrl(nextPage));
            if (!res.ok) {
                failed = noteFetchFailure(res);
                details = throttleDetails(res);
                throw new Error(`HTTP ${res.status}`);
            }
            noteFetchSuccess();
            const doc = new DOMParser().parseFromString(await res.text(), 'text/html');
            const newAlbums = doc.querySelectorAll('.album');
            // Append to the LAST #albums container - the site stacks one per
            // page, and appending to the first would inject new cards into
            // the middle of the document.
            const allContainers = document.querySelectorAll('#albums');
            const container = allContainers[allContainers.length - 1];
            if (!newAlbums.length || !container) {
                noMorePages = true;
            } else {
                let appended = 0, filtered = 0, dups = 0, newKeys = 0;
                newAlbums.forEach(album => {
                    const clone = document.importNode(album, true);
                    const k = albumKey(clone);
                    if (k && seenAlbumKeys.has(k)) { dups++; return; } // already handled - skip duplicate
                    newKeys++;
                    if (albumMatchesFilter(clone)) {
                        decorateAlbum(clone); // registers the key
                        container.appendChild(clone);
                        ourClones.push(clone); // withdrawable if the site's loader appears
                        appended++;
                    } else {
                        if (k) seenAlbumKeys.add(k);
                        filteredCount++;
                        filtered++;
                    }
                });
                if (appended && !siteLoaderDetected) sortAlbums(container);
                stat = { page: nextPage, fetched: newAlbums.length, appended, filtered, dups };
                fetchStats.push(stat);
                if (fetchStats.length > 10) fetchStats.shift();
                updateBadge();
                currentPage = nextPage;
                // Three consecutive fetches with nothing GENUINELY new means
                // our page URLs aren't advancing (or another loader already
                // brought this content in) - stop hammering the server.
                // Filtered-but-new cards do NOT count toward this.
                if (newKeys === 0) {
                    if (++dupOnlyPages >= 3) noMorePages = true;
                } else {
                    dupOnlyPages = 0;
                }
                if (!doc.querySelector('link[rel="next"]')) {
                    let hasNext = false;
                    doc.querySelectorAll('.pagination a').forEach(a => {
                        const t = a.textContent.trim();
                        if (t === '»' || t === '›' || t.toLowerCase() === 'next') hasNext = true;
                    });
                    if (!hasNext) noMorePages = true;
                }
            }
        } catch (err) {
            if (!failed) failed = noteFetchFailure(null); // network error
            console.warn(`[EES] loadNextPage: ${err.message || err}; trying again in ${failed}s` +
                         (details ? ` [${details}]` : ''));
        }
        loading = false;
        if (noMorePages) { showEndMarker(); return; }
        if (failed) {
            // One delayed retry, never an immediate one: retrying straight
            // away turned a single 429 into hundreds of requests a minute.
            showLoader(fetchFailures && slowDownUntil
                ? `Erome asked to slow down. Trying again in ${Math.ceil((slowDownUntil - Date.now()) / 1000)}s…`
                : 'Loading failed. Trying again shortly…');
            retryTimer = setTimeout(() => { retryTimer = null; loadNextPage(); },
                                    Math.max(1000, slowDownUntil - Date.now()));
            return;
        }
        // If this page contributed nothing visible (everything filtered or
        // duplicate), keep fetching automatically - otherwise the user
        // scrolls through what feels like page after page of nothing.
        // Capped so a long filtered run can't become unbounded fetching.
        if (stat && stat.appended === 0) {
            if (autoChain >= AUTO_CHAIN_MAX) { showLoadMore(); return; }
            autoChain++;
            showLoader(`Page ${stat.page}: 0 shown (${stat.filtered} filtered, ${stat.dups} duplicates) - loading more…`);
            retryTimer = setTimeout(() => { retryTimer = null; loadNextPage(); }, AUTO_CHAIN_GAP_MS);
            return;
        }
        if (stat && stat.appended > 0) autoChain = 0;
        hideLoader();
        maybeLoadMore();
    }
    // The site's loader kills itself after page 50 BY DESIGN (next_page > 50
    // → destroy). The server may well have more pages - so when we're parked
    // near the bottom and the site's loader has been silent for a few
    // seconds, ours takes over from the page depth the site reached.
    function maybeTakeOverFromSite() {
        if (!siteLoaderDetected || siteTakeover || noMorePages || !settings.autoLoadPages) return;
        if (!lastSiteAppend || Date.now() - lastSiteAppend < 3000) return; // still (or maybe still) alive
        siteTakeover = true;
        siteLoaderDetected = false; // re-arms our loader
        const urlPage = parseInt((location.search.match(/[?&]page=(\d+)/) || [])[1] || '1', 10);
        // One #albums container per rendered page: landing page + appended ones.
        const depth = urlPage + Math.max(0, document.querySelectorAll('#albums').length - 1);
        currentPage = Math.max(currentPage, depth);
        toast(`Site loader stopped at page ${currentPage} - continuing past it`);
        loadNextPage();
    }
    let scrollArmed = false;        // only pages that show an album list scroll
    function setupInfiniteScroll() {
        if (!settings.autoLoadPages) return;
        // An error page (Erome's "429 Slow Down", a 404) has no album list:
        // loading "the next page" from it only adds requests.
        if (!document.querySelector('#albums')) return;
        scrollArmed = true;
        document.querySelectorAll('.pagination').forEach(el => el.style.display = 'none');
        const m = location.search.match(/[?&]page=(\d+)/);
        if (m) currentPage = parseInt(m[1], 10);
        window.addEventListener('scroll', () => {
            if (window.innerHeight + window.scrollY >= document.body.scrollHeight - 800) {
                if (siteLoaderDetected) maybeTakeOverFromSite();
                else loadNextPage();
            }
        }, { passive: true });
    }
    // =========================================================================
    // LISTING KEYBOARD NAVIGATION (j/k/Enter/v/f/x)
    // =========================================================================
    let navIndex = -1;
    function getNavAlbums() {
        // Document-wide: the site stacks one #albums container per page now.
        return Array.from(document.querySelectorAll('.album:not(.ees-hidden)'));
    }
    function setNavIndex(i) {
        const albums = getNavAlbums();
        if (!albums.length) { navIndex = -1; return; }
        navIndex = Math.max(0, Math.min(i, albums.length - 1));
        albums.forEach(a => a.classList.remove('ees-nav-active'));
        const el = albums[navIndex];
        el.classList.add('ees-nav-active');
        el.scrollIntoView({ block: 'center', behavior: 'smooth' });
        if (navIndex >= albums.length - 3) loadNextPage();
    }
    function setupListingKeys() {
        // Remember the card under the mouse so D works without J/K.
        document.addEventListener('mouseover', e => {
            const a = e.target.closest && e.target.closest('.album');
            if (a) hoverAlbum = a;
        }, { passive: true });
        document.addEventListener('keydown', e => {
            if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA' || e.target.isContentEditable) return;
            if (e.ctrlKey || e.metaKey || e.altKey) return;
            if (document.getElementById('ees-overlay')?.classList.contains('ees-open')) return;
            const key = e.key.toLowerCase();
            if (!['j', 'k', 'enter', 'v', 'f', 'x', 'd', 'w'].includes(key)) return;
            const albums = getNavAlbums();
            if (!albums.length) return;
            // Sorting and new pages move cards, so go by the highlight, not the number.
            const active = albums.findIndex(a => a.classList.contains('ees-nav-active'));
            if (active >= 0) navIndex = active;
            else if (key !== 'j' && key !== 'k') navIndex = -1;
            switch (key) {
                case 'j':
                    e.preventDefault();
                    setNavIndex(navIndex + 1);
                    break;
                case 'k':
                    e.preventDefault();
                    setNavIndex(navIndex - 1);
                    break;
                case 'enter': {
                    if (navIndex < 0 || navIndex >= albums.length) return;
                    const link = albums[navIndex].querySelector('a.album-link');
                    if (!link) return;
                    e.preventDefault();
                    const key = canonicalAlbumUrl(link.href);
                    reloadLists();
                    if (!viewedAlbums.has(key)) {
                        viewedAlbums.set(key, Date.now());
                        saveViewed();
                    }
                    if (e.shiftKey) window.open(link.href, '_blank');
                    else location.href = link.href;
                    break;
                }
                case 'v': {
                    if (navIndex < 0 || navIndex >= albums.length) return;
                    e.preventDefault();
                    const album = albums[navIndex];
                    const link = album.querySelector('a.album-link');
                    if (!link) return;
                    const key = canonicalAlbumUrl(link.href);
                    reloadLists();
                    if (viewedAlbums.has(key)) {
                        viewedAlbums.delete(key);
                        album.classList.remove('ees-viewed');
                        album.removeAttribute('title');
                        toast('Marked not viewed');
                    } else {
                        viewedAlbums.set(key, Date.now());
                        album.classList.add('ees-viewed');
                        album.title = 'Viewed just now';
                        toast('Marked viewed');
                    }
                    saveViewed();
                    break;
                }
                case 'f': {
                    if (navIndex < 0 || navIndex >= albums.length) return;
                    e.preventDefault();
                    toggleFavorite(getAlbumUsername(albums[navIndex]));
                    break;
                }
                case 'd': {
                    e.preventDefault();
                    if (e.shiftKey) { sendAlbumsToSuite(albums); break; }
                    // keyboard selection wins; otherwise whatever the mouse is on
                    const target = (navIndex >= 0 && navIndex < albums.length)
                        ? albums[navIndex]
                        : (hoverAlbum && hoverAlbum.isConnected ? hoverAlbum : null);
                    if (!target) { toast('Select an album with J/K, or hover one, then press D'); break; }
                    sendAlbumsToSuite([target]);
                    break;
                }
                case 'w': {
                    e.preventDefault();
                    const target = (navIndex >= 0 && navIndex < albums.length)
                        ? albums[navIndex]
                        : (hoverAlbum && hoverAlbum.isConnected ? hoverAlbum : null);
                    if (!target) { toast('Select an album with J/K, or hover one, then press W'); break; }
                    watchInSuite([albumUrlOf(target)]);
                    break;
                }
                case 'x': {
                    if (navIndex < 0 || navIndex >= albums.length) return;
                    e.preventDefault();
                    const username = getAlbumUsername(albums[navIndex]);
                    if (username) {
                        blockUser(username);
                        setNavIndex(navIndex); // re-clamp + re-highlight after removal
                    }
                    break;
                }
            }
        });
    }
    // =========================================================================
    // SCROLL POSITION MEMORY (sessionStorage on purpose - should not persist)
    // =========================================================================
    // The listing URL's page param is rewritten while you scroll (by the
    // site's loader and by deep links), so scroll memory must match the
    // listing itself, not the exact URL - same path + query MINUS page.
    function scrollUrlKey(href) {
        try {
            const u = new URL(href, location.origin);
            const p = new URLSearchParams(u.search);
            p.delete('page');
            const q = p.toString();
            return u.pathname + (q ? '?' + q : '');
        } catch { return href; }
    }
    function saveScrollPosition() {
        const data = {
            urlKey: scrollUrlKey(location.href),
            scrollY: window.scrollY,
            pagesLoaded: currentPage, // how deep OUR loader had loaded
            siteLoader: siteLoaderDetected,
            time: Date.now(),
        };
        sessionStorage.setItem(SCROLL_KEY, JSON.stringify(data));
    }
    // Restores scroll on the same listing even when the page param drifted.
    // When OUR loader produced the depth, re-fetch up to the saved page
    // first; when the SITE's loader did, we can't re-drive it - restore the
    // Y position and let its own loader fill in as it scrolls into range.
    async function restoreScrollPosition() {
        let data;
        try {
            data = JSON.parse(sessionStorage.getItem(SCROLL_KEY) || 'null');
        } catch { return; }
        sessionStorage.removeItem(SCROLL_KEY);
        if (!data || !data.urlKey) return;
        if (data.urlKey !== scrollUrlKey(location.href) || Date.now() - data.time > 600000) return;
        const targetPages = data.pagesLoaded || 1;
        if (!data.siteLoader && settings.autoLoadPages
            && targetPages > currentPage && targetPages - currentPage <= 40) {
            showLoader('Restoring position…');
            const giveUp = Date.now() + 90000; // so a site hiccup can't loop forever
            while (currentPage < targetPages && !noMorePages && !siteLoaderDetected && Date.now() < giveUp) {
                if (!loading && !retryTimer) await loadNextPage();
                await new Promise(r => setTimeout(r, 400)); // not all in one burst
            }
            if (!noMorePages) hideLoader();
        }
        // Two passes: immediate, then again after lazy images settle and
        // shift the layout heights.
        setTimeout(() => window.scrollTo(0, data.scrollY), 100);
        setTimeout(() => window.scrollTo(0, data.scrollY), 700);
    }
    function setupScrollMemory() {
        if (getPageType() !== 'listing') return;
        document.querySelectorAll('a.album-link').forEach(link => {
            link.addEventListener('click', () => saveScrollPosition());
        });
        window.addEventListener('beforeunload', () => saveScrollPosition());
        restoreScrollPosition();
    }
    // =========================================================================
    // ALBUM PAGE: FILTERS + VIDEO ENHANCEMENTS
    // =========================================================================
    function getPageType() {
        return location.pathname.match(/^\/a\/.+/) ? 'album' : 'listing';
    }
    // ---- Album media filtering (with temporary bypass) ----------------------
    // Classifies every .media-group against the current filters, remembers the
    // verdict in data-ees-filtered, and hides/shows depending on the bypass
    // flag. Re-runs on DOM changes and video metadata load, so late-arriving
    // durations are picked up (the old single 1500ms pass missed them).
    let albumDurStats = null; // duration-detection stats for the debug report
    function getGroupDuration(group) {
        const dEl = group.querySelector('.duration');
        if (dEl) { const d = parseDuration(dEl.textContent); if (d) return { dur: d, src: 'el' }; }
        const v = group.querySelector('video');
        if (v?.duration && isFinite(v.duration)) return { dur: v.duration, src: 'meta' };
        const m = group.innerHTML.match(/(\d{1,2}):(\d{2})(?::(\d{2}))?/);
        if (m) { const d = parseDuration(m[0]); if (d) return { dur: d, src: 'regex' }; }
        return { dur: 0, src: 'none' };
    }
    function evaluateAlbumMedia() {
        if (getPageType() !== 'album') return;
        albumHiddenCount = 0;
        const stats = { groups: 0, videos: 0, fallbackMode: false, durSrc: { el: 0, meta: 0, regex: 0, none: 0 }, samples: [] };
        let groups = Array.from(document.querySelectorAll('.media-group'));
        if (!groups.length) {
            // Album template without .media-group wrappers (mobile variant):
            // fall back to each <video>'s own wrapper. Only the video rules
            // apply in this mode - hiding arbitrary images without known
            // wrappers risks nuking site chrome.
            stats.fallbackMode = true;
            const seen = new Set();
            document.querySelectorAll('video').forEach(v => {
                const wrap = v.closest('.video-js') || v;
                const parent = wrap.parentElement;
                // Use the parent as the hideable unit only if it wraps just
                // this one video; otherwise stay tight.
                const g = (parent && parent.querySelectorAll('video').length === 1) ? parent : wrap;
                if (g && !seen.has(g)) { seen.add(g); groups.push(g); }
            });
        }
        stats.groups = groups.length;
        groups.forEach(group => {
            // Elements only: Erome puts the album title in every image's alt text,
            // so a title like "videollamada" made a text search call pictures videos.
            const hasVideo = !!(group.querySelector('video, .video-js, .video, .video-lg') || group.matches?.('video'));
            if (hasVideo) stats.videos++;
            let shouldHide = false;
            if (!stats.fallbackMode && settings.contentFilter === 'videos' && !hasVideo) {
                shouldHide = true;
            } else if (settings.contentFilter === 'images' && hasVideo) {
                shouldHide = true;
            } else if (hasVideo && settings.minVideoDuration > 0) {
                const { dur, src } = getGroupDuration(group);
                stats.durSrc[src]++;
                if (stats.samples.length < 6) stats.samples.push(`${src}:${Math.round(dur)}s`);
                if (dur > 0 && dur < settings.minVideoDuration) shouldHide = true;
            }
            group.dataset.eesFiltered = shouldHide ? '1' : '';
            if (shouldHide) albumHiddenCount++;
            group.classList.toggle('ees-hidden', shouldHide && !albumTempShowAll);
        });
        albumDurStats = stats;
        updateAlbumFilterPill();
    }
    function scheduleAlbumEval() {
        if (getPageType() !== 'album') return;
        clearTimeout(albumEvalTimer);
        albumEvalTimer = setTimeout(evaluateAlbumMedia, 300);
    }
    function updateAlbumFilterPill() {
        let pill = document.getElementById('ees-album-filter-pill');
        if (!albumHiddenCount) {
            if (pill) pill.remove();
            return;
        }
        if (!pill) {
            pill = document.createElement('button');
            pill.id = 'ees-album-filter-pill';
            pill.title = 'Temporary - resets when you leave this album (shortcut: T)';
            pill.addEventListener('click', toggleAlbumFilterBypass);
            document.body.appendChild(pill);
        }
        const label = albumTempShowAll
            ? `👁 Showing all - click to re-hide ${albumHiddenCount} filtered`
            : `${albumHiddenCount} hidden by filters - show all (T)`;
        // Only on a change: the page observer would see it and evaluate again, forever.
        if (pill.textContent !== label) pill.textContent = label;
        pill.classList.toggle('ees-bypass', albumTempShowAll);
    }
    function toggleAlbumFilterBypass() {
        albumTempShowAll = !albumTempShowAll;
        document.querySelectorAll('.media-group[data-ees-filtered="1"]').forEach(g =>
            g.classList.toggle('ees-hidden', !albumTempShowAll));
        updateAlbumFilterPill();
        toast(albumTempShowAll
            ? 'Filters off for this album (temporary)'
            : 'Filters re-applied');
    }
    function handleAlbumPage() {
        const match = location.pathname.match(/^\/a\/([^/]+)/);
        if (!match) return;
        // Single canonical key - no more dual full-URL + canonical entries.
        const key = canonicalAlbumUrl(location.href);
        reloadLists();
        viewedAlbums.set(key, Date.now());
        saveViewed();
        // Viewed toggle
        const h1 = document.querySelector('h1');
        if (h1) {
            const btn = document.createElement('span');
            btn.className = 'ees-mark-viewed-btn ees-is-viewed';
            btn.textContent = '✓ Viewed';
            btn.addEventListener('click', () => {
                reloadLists();
                if (viewedAlbums.has(key)) {
                    viewedAlbums.delete(key);
                    btn.classList.remove('ees-is-viewed'); btn.textContent = '○ Not viewed';
                } else {
                    viewedAlbums.set(key, Date.now());
                    btn.classList.add('ees-is-viewed'); btn.textContent = '✓ Viewed';
                }
                saveViewed();
            });
            h1.appendChild(btn);
        }
        // Content + duration filter - initial pass after the page settles;
        // re-evaluated automatically on DOM changes / video metadata load.
        setTimeout(evaluateAlbumMedia, 1200);
        setupVideoEnhancements();
    }
    function setupVideoEnhancements() {
        const savedVolume = gmNum(VOLUME_KEY, NaN);
        const savedSpeed = gmNum(SPEED_KEY, 1) || 1;
        function enhanceVideo(video) {
            if (video.dataset.eesEnhanced) return;
            video.dataset.eesEnhanced = '1';
            if (!isNaN(savedVolume)) video.volume = savedVolume;
            video.playbackRate = savedSpeed;
            video.addEventListener('volumechange', () => {
                GM_setValue(VOLUME_KEY, video.volume);
            });
            // Durations often aren't known until metadata loads - re-check the
            // duration filter when it arrives.
            video.addEventListener('loadedmetadata', scheduleAlbumEval);
            // Mobile templates often ship preload="none", so metadata (and
            // thus duration) NEVER arrives and the min-duration filter can't
            // act. Nudge it to fetch metadata - a few KB per video.
            if (settings.minVideoDuration > 0 && video.preload === 'none' && !(video.duration > 0)) {
                video.preload = 'metadata';
            }
            const wrapper = video.closest('.media-group') || video.parentElement;
            if (wrapper) {
                let overlay = wrapper.querySelector('.ees-speed-overlay');
                if (!overlay) {
                    overlay = document.createElement('div');
                    overlay.className = 'ees-speed-overlay';
                    wrapper.style.position = 'relative';
                    wrapper.appendChild(overlay);
                }
            }
        }
        document.querySelectorAll('video').forEach(enhanceVideo);
        const mo = new MutationObserver(() => {
            document.querySelectorAll('video').forEach(enhanceVideo);
            scheduleAlbumEval();
        });
        mo.observe(document.body, { childList: true, subtree: true });
        document.addEventListener('keydown', e => {
            if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA' || e.target.isContentEditable) return;
            // Never hijack browser shortcuts (Ctrl+R, Cmd+R, etc.)
            if (e.ctrlKey || e.metaKey || e.altKey) return;
            if (document.getElementById('ees-overlay')?.classList.contains('ees-open')) return;
            // T - temporary filter bypass for this album only.
            // Handled before the video check so it works even when the album
            // has zero visible (or zero video) items.
            if (e.key === 't' || e.key === 'T') {
                if (albumHiddenCount > 0 || albumTempShowAll) {
                    e.preventDefault();
                    toggleAlbumFilterBypass();
                }
                return;
            }
            // D: hand this album to Erome Suite. Also handled before the
            // video check so it works on image-only albums.
            if (e.key === 'd' || e.key === 'D') {
                e.preventDefault();
                sendCurrentAlbumToSuite();
                return;
            }
            // W: ask Erome Suite to watch this album for files added later.
            if (e.key === 'w' || e.key === 'W') {
                e.preventDefault();
                watchInSuite([canonicalAlbumUrl(location.href)]);
                return;
            }
            const videos = Array.from(document.querySelectorAll('video'));
            if (!videos.length) return;
            let bestVideo = videos[0];
            let bestVisibility = -Infinity;
            videos.forEach(v => {
                const rect = v.getBoundingClientRect();
                const visible = Math.min(rect.bottom, window.innerHeight) - Math.max(rect.top, 0);
                if (visible > bestVisibility) { bestVisibility = visible; bestVideo = v; }
            });
            const seekAmount = e.shiftKey ? 30 : 5;
            switch (e.key) {
                case 'ArrowLeft':
                    e.preventDefault();
                    bestVideo.currentTime = Math.max(0, bestVideo.currentTime - seekAmount);
                    break;
                case 'ArrowRight':
                    e.preventDefault();
                    bestVideo.currentTime = Math.min(bestVideo.duration, bestVideo.currentTime + seekAmount);
                    break;
                case '[':
                    e.preventDefault();
                    bestVideo.playbackRate = Math.max(0.25, bestVideo.playbackRate - 0.25);
                    GM_setValue(SPEED_KEY, bestVideo.playbackRate);
                    showSpeedOverlay(bestVideo, bestVideo.playbackRate);
                    break;
                case ']':
                    e.preventDefault();
                    bestVideo.playbackRate = Math.min(4, bestVideo.playbackRate + 0.25);
                    GM_setValue(SPEED_KEY, bestVideo.playbackRate);
                    showSpeedOverlay(bestVideo, bestVideo.playbackRate);
                    break;
                case 'r':
                case 'R':
                    e.preventDefault();
                    bestVideo.playbackRate = 1;
                    GM_setValue(SPEED_KEY, 1);
                    showSpeedOverlay(bestVideo, 1);
                    break;
            }
        });
    }
    function showSpeedOverlay(video, speed) {
        const wrapper = video.closest('.media-group') || video.parentElement;
        if (!wrapper) return;
        let overlay = wrapper.querySelector('.ees-speed-overlay');
        if (!overlay) {
            overlay = document.createElement('div');
            overlay.className = 'ees-speed-overlay';
            wrapper.style.position = 'relative';
            wrapper.appendChild(overlay);
        }
        overlay.textContent = `${speed.toFixed(2)}×`;
        overlay.classList.add('ees-show');
        clearTimeout(overlay._t);
        overlay._t = setTimeout(() => overlay.classList.remove('ees-show'), 1200);
    }
    // =========================================================================
    // SITE-SCRIPT COUNTERMEASURES (based on the Nov 2026 page source)
    // =========================================================================
    let siteScrollSniffed = false;
    // The site now runs its own Metafizzy infiniteScroll on listing pages
    // (it appends every .page-content block of each fetched page - including
    // a fresh copy of the #albums container, duplicate IDs and all, and
    // destroys itself after page 50).
    function sniffSiteInfiniteScroll() {
        for (const s of document.querySelectorAll('script:not([src])')) {
            if (s.textContent.includes('.infiniteScroll(')) return true;
        }
        return false;
    }
    function neutralizeSiteAnnoyances() {
        // 1) The site's infiniteScroll rewrites the URL to ?page=N while you
        //    scroll (Metafizzy's default history:'replace') - which is why
        //    Back lands on a "random" page. Flip the live instance's option
        //    off; it's checked at each append, so post-hoc works.
        const killHistory = () => {
            try {
                const el = document.querySelector('#page');
                if (!el) return false;
                const inst = (window.InfiniteScroll && window.InfiniteScroll.data)
                    ? window.InfiniteScroll.data(el)
                    : null;
                const inst2 = inst || (window.jQuery ? window.jQuery(el).data('infiniteScroll') : null);
                if (inst2 && inst2.options) { inst2.options.history = false; return true; }
            } catch {}
            return false;
        };
        if (!killHistory()) setTimeout(killHistory, 1500);
        // 2) An inline site script hijacks left-clicks/taps on album links:
        //    when its frequency cookie is stale (every few minutes) it opens
        //    the album in a NEW tab and sends THIS tab to an ad page - which
        //    also wrecks back/forward-cache scroll restoration. Keeping the
        //    cookie permanently fresh means its gate never opens.
        let cookieName = 'p_erome';
        for (const s of document.querySelectorAll('script:not([src])')) {
            const m = s.textContent.match(/_ti_c_name\s*=\s*"([^"]+)"/);
            if (m) { cookieName = m[1]; break; }
        }
        const refresh = () => {
            try {
                document.cookie = cookieName + '=' + Math.floor(Date.now() / 1000) + ';path=/';
            } catch {}
        };
        refresh();
        setInterval(refresh, 30000);
    }
    // =========================================================================
    // INIT
    // =========================================================================
    function init() {
        // 'always' mode forces ▶ buttons visible even if touch detection
        // or the hover/pointer media queries stop matching on this browser.
        document.body.classList.toggle('ees-force-preview', (settings.previewButtons || 'auto') === 'always');
        neutralizeSiteAnnoyances();
        addFAB();
        addHistoryButton();
        try { recordHistory(); } catch (err) { console.warn('[EES] history:', err); }
        try { maybeRemindBackup(); } catch (err) { console.warn('[EES] backup reminder:', err); }
        try { setupFollowing(); } catch (err) { console.warn('[EES] following:', err); }
        fixLazyImages();
        if (getPageType() === 'album') {
            handleAlbumPage();
        } else {
            // If the site ships its own scroll-loader, ours stays off from
            // the start instead of racing it and being detected later.
            siteScrollSniffed = sniffSiteInfiniteScroll();
            if (siteScrollSniffed) {
                siteLoaderDetected = true;
                lastSiteAppend = Date.now(); // grace period before any takeover
            }
            applyListingFilter();
            setupListingObserver(); // catch cards added by any later mechanism
            setupInfiniteScroll();
            setupScrollMemory();
            setupListingKeys();
            maybeLoadMore(); // starvation fix: if filters emptied the viewport, keep loading
        }
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
    else init();
})();
