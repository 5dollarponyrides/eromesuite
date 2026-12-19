// Userscript History (3.9.0) and album media filter (3.9.1): runs the whole script in jsdom on made-up Erome pages.
// CI: npm install jsdom, then node tests/userscript_history.js userscript/erome-enhancement-suite.user.js
const { JSDOM } = require('jsdom');
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
const store = {}; let clip = '';
async function page(url, body, head = '') {
  const dom = new JSDOM(`<!doctype html><html><head>${head}</head><body>${body}</body></html>`,
    { url, runScripts: 'outside-only', pretendToBeVisual: true });
  const w = dom.window;
  w.GM_getValue = (k, d) => (k in store ? store[k] : d);
  w.GM_setValue = (k, v) => { store[k] = v; };
  w.GM_addStyle = () => {}; w.GM_registerMenuCommand = () => {};
  w.GM_setClipboard = t => { clip = t; };
  w.matchMedia = () => ({ matches: false, addEventListener() {} });
  w.confirm = () => true;
  w.fetch = async () => ({ ok: false, status: 404, headers: { get: () => null, forEach() {} } });
  w.IntersectionObserver = class { observe() {} disconnect() {} };
  w.HTMLMediaElement.prototype.pause = () => {};
  try { w.eval(src); } catch (e) { console.log("EVAL ERROR on", url, e.message, (e.stack||"").split("\n").slice(0,3).join(" | ")); }
  await new Promise(r => setTimeout(r, 60));
  return w;
}
let fails = 0; const check = (name, ok, extra) => { console.log((ok ? 'ok   ' : 'FAIL ') + name + (ok ? '' : '  ' + JSON.stringify(extra))); if (!ok) fails++; };
const album = (id, title) => page(`https://www.erome.com/a/${id}?ref=x`,
  `<h1 class="album-title-page">${title}</h1><a id="user_name" href="/someone">someone</a>
   <div class="media-group"><div class="img"><img class="img-front" src="https://s7.erome.com/1/${id}/a.jpg"></div></div>
   <div class="media-group"><div class="video"><video poster="p.jpg"><source src="https://v7.erome.com/1/${id}/v_720p.mp4" res="720"></video></div></div>
   <div class="media-group"><div class="video"><video><source src="https://v7.erome.com/1/${id}/w_720p.mp4" res="720"></video></div></div>`,
  `<meta property="og:image" content="https://s7.erome.com/1/${id}/thumbs/c.jpg">`);
const run = async () => {
  let w = await album('AAAA0001', 'First &lt;b&gt;album&lt;/b&gt;');
  await new Promise(r => setTimeout(r, 50));
  let h = JSON.parse(store.ees_history);
  check('an album page is recorded', h.length === 1 && h[0].url === 'https://www.erome.com/a/AAAA0001', h);
  check('with title, uploader, counts and cover', h[0].title === 'First <b>album</b>' && h[0].user === 'someone' && h[0].videos === 2 && h[0].photos === 1 && h[0].cover.endsWith('/thumbs/c.jpg'), h[0]);
  w = await page('https://www.erome.com/someone', '<div id="albums"><div class="album"><a class="album-link" href="/a/AAAA0001">x</a></div></div>');
  w = await page('https://www.erome.com/explore', '<div id="albums"><div class="album"><a class="album-link" href="/a/AAAA0001">x</a></div></div>');
  w = await page('https://www.erome.com/faq', '<p>help</p>');
  h = JSON.parse(store.ees_history);
  check('a profile is recorded; explore and other site pages are not', h.length === 2 && h[0].kind === 'profile' && h[0].title === 'someone', h.map(x => x.url));
  w = await album('AAAA0001', 'First &lt;b&gt;album&lt;/b&gt;');
  h = JSON.parse(store.ees_history);
  check('opening it again moves it to the top and counts it', h.length === 2 && h[0].url.endsWith('AAAA0001') && h[0].opens === 2, h);
  check('the viewed button is not part of the title', h[0].title === 'First <b>album</b>', h[0].title);
  // the panel
  const fab = w.document.getElementById('ees-hist-fab');
  check('the history button is there', !!fab);
  w.document.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'h', bubbles: true }));
  const p = w.document.getElementById('ees-hist');
  check('H opens the panel', p && p.classList.contains('ees-open'));
  const rows = p.querySelectorAll('.ees-hist-row');
  check('two rows under Today', rows.length === 2 && p.querySelector('.ees-hist-grp').textContent === 'Today', rows.length);
  check('titles are shown as text, not HTML', !p.querySelector('.ees-hist-t b') && rows[0].querySelector('.ees-hist-t').textContent === 'First <b>album</b>');
  check('album line has uploader, counts and opens', rows[0].querySelector('.ees-hist-s').textContent === 'someone · 2 videos · 1 photo · opened 2 times', rows[0].querySelector('.ees-hist-s').textContent);
  p.querySelector('.ees-hist-seg [data-f="profile"]').click();
  check('Profiles filter', p.querySelectorAll('.ees-hist-row').length === 1 && p.querySelector('.ees-hist-t').textContent === 'someone');
  p.querySelector('.ees-hist-seg [data-f="all"]').click();
  const q = p.querySelector('input'); q.value = 'first'; q.dispatchEvent(new w.Event('input'));
  check('search', p.querySelectorAll('.ees-hist-row').length === 1);
  q.value = ''; q.dispatchEvent(new w.Event('input'));
  p.querySelector('.ees-hist-row [data-act="send"]').click();
  check('send copies the album link and marks it', clip === 'https://www.erome.com/a/AAAA0001' && JSON.parse(store.ees_history)[0].sent === true, clip);
  check('...and the row says so', p.querySelector('.ees-hist-s').textContent.includes('sent to Erome Suite'));
  w.document.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
  check('Esc closes', !p.classList.contains('ees-open'));
  w.document.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'h', bubbles: true }));
  p.querySelectorAll('.ees-hist-row [data-act="remove"]')[1].click();
  check('remove one', JSON.parse(store.ees_history).length === 1 && p.querySelectorAll('.ees-hist-row').length === 1);
  w.document.body.dispatchEvent(new w.MouseEvent('click', { bubbles: true }));
  check('a click outside closes it', !p.classList.contains('ees-open'));
  // D on an album page marks it sent too
  w = await album('BBBB0002', 'Second');
  w.document.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'd', bubbles: true }));
  check('D on an album page marks the entry sent', JSON.parse(store.ees_history)[0].sent === true && clip.endsWith('BBBB0002'));
  // cap
  const many = Array.from({ length: 320 }, (_, i) => ({ kind: 'album', url: 'https://www.erome.com/a/X' + i, title: 'x', last: Date.now() - i * 1000 }));
  store.ees_history = JSON.stringify(many);
  w = await album('CCCC0003', 'Third');
  h = JSON.parse(store.ees_history);
  check('keeps at most 300, dropping the oldest', h.length === 300 && h[0].url.endsWith('CCCC0003') && h[299].url.endsWith('X298'), [h.length, h[299].url]);
  // 3.9.1: Erome puts the album title in every image's alt text; a title with
  // "video" in it must not make pictures count as videos for the Videos filter.
  w = await page('https://www.erome.com/a/DDDD0004',
    `<h1 class="album-title-page">Quien para videollamada??</h1>
     <div class="media-group" id="1"><div class="video"><video><source src="https://v7.erome.com/1/DDDD0004/v_720p.mp4" res="720"></video></div></div>
     <div class="media-group" id="2"><div class="img"><img class="img-front" alt="Quien para videollamada?? #a1" src="https://s7.erome.com/1/DDDD0004/a.jpg"></div></div>`);
  await new Promise(r => setTimeout(r, 1400)); // first filter pass runs after 1.2 s
  const g = w.document.querySelectorAll('.media-group');
  check('a picture in an album titled "videollamada" is hidden by the Videos filter', g[1].classList.contains('ees-hidden') && !g[0].classList.contains('ees-hidden'), [g[0].className, g[1].className]);
  // 3.10.0: searches in History
  store.ees_history = '[]';
  const listing = '<div id="albums"><div class="album"><a class="album-link" href="/a/AAAA0001">x</a></div></div>';
  w = await page('https://www.erome.com/search?q=beach+trip', listing);
  w = await page('https://www.erome.com/search?q=beach+trip&page=2', listing);
  w = await page('https://www.erome.com/search', listing);
  h = JSON.parse(store.ees_history);
  check('a search is recorded once, whatever the page', h.length === 1 && h[0].kind === 'search' && h[0].title === 'beach trip' && h[0].opens === 2 && h[0].url === 'https://www.erome.com/search?q=beach%20trip', h);
  w.document.getElementById('ees-hist-fab').click();
  const hp = w.document.getElementById('ees-hist');
  hp.querySelector('.ees-hist-seg [data-f="search"]').click();
  check('the Searches filter lists it', hp.querySelectorAll('.ees-hist-row').length === 1 && hp.querySelector('.ees-hist-s').textContent.startsWith('Search'), hp.querySelector('.ees-hist-list').innerHTML);
  // 3.10.0: backup reminder
  const toastOf = win => { const t = win.document.getElementById('ees-toast'); return t && t.classList.contains('ees-show') ? t.textContent : ''; };
  delete store.ees_backup;
  check('little to lose: no reminder', !toastOf(w), toastOf(w));
  store.ees_viewed = JSON.stringify(Object.fromEntries(Array.from({ length: 30 }, (_, i) => ['https://www.erome.com/a/V' + i, Date.now()])));
  w = await page('https://www.erome.com/explore', listing);
  check('with data and no backup, it reminds', toastOf(w).includes('no backup yet') && toastOf(w).includes('Back up now'), toastOf(w));
  w = await page('https://www.erome.com/explore', listing);
  check('the next page (or tab) is not asked again', !toastOf(w), toastOf(w));
  store.ees_backup = JSON.stringify({ asked: Date.now() - 8 * 86400000 });
  w = await page('https://www.erome.com/explore', listing);
  check('a week later it asks again', toastOf(w).includes('no backup yet'), toastOf(w));
  let saved = null;
  w.Blob = class { constructor(parts) { this.parts = parts; } }; // jsdom's Blob cannot be read back
  w.URL.createObjectURL = b => { saved = b; return 'blob:x'; }; w.URL.revokeObjectURL = () => {};
  w.HTMLAnchorElement.prototype.click = function () {};
  w.document.querySelector('.ees-toast-action').click();
  check('Back up now exports and notes the date', !!saved && JSON.parse(store.ees_backup).last > Date.now() - 5000, store.ees_backup);
  w = await page('https://www.erome.com/explore', listing);
  check('after a backup it stays quiet', !toastOf(w), toastOf(w));
  store.ees_backup = JSON.stringify({ last: Date.now() - 40 * 86400000 });
  w = await page('https://www.erome.com/explore', listing);
  check('an old backup is reminded with its age', toastOf(w).includes('40 days ago'), toastOf(w));
  store.ees_backup = JSON.stringify({ last: Date.now() - 40 * 86400000 });
  store.ees_settings = JSON.stringify({ backupReminderDays: 0 });
  w = await page('https://www.erome.com/explore', listing);
  check('0 days turns the reminder off', !toastOf(w), toastOf(w));
  delete store.ees_settings;
  // 3.10.0: a backup file brings history back (it did not before)
  const backup = saved.parts.join('');
  check('the backup holds the history', JSON.parse(backup).history.length === 1 && JSON.parse(backup).history[0].kind === 'search');
  store.ees_history = '[]';
  w = await page('https://www.erome.com/explore', listing);
  w.document.getElementById('ees-fab').click();
  const fileInput = w.document.getElementById('ees-import-file');
  Object.defineProperty(fileInput, 'files', { value: [new w.File([backup], 'ees-backup.json', { type: 'application/json' })] });
  fileInput.dispatchEvent(new w.Event('change'));
  await new Promise(r => setTimeout(r, 200));
  h = JSON.parse(store.ees_history);
  check('importing a backup restores the history', h.length === 1 && h[0].title === 'beach trip', h);
  console.log(fails ? `${fails} FAILED` : 'all passed'); process.exit(fails ? 1 : 0);
};
run().catch(e => { console.log('ERROR', e); process.exit(1); });
