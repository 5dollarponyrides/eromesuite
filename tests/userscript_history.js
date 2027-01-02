// Userscript History (3.9.0), album media filter (3.9.1) and Following highlight (3.11.0): runs the whole script in jsdom on made-up Erome pages.
// CI: npm install jsdom, then node tests/userscript_history.js userscript/erome-enhancement-suite.user.js
const { JSDOM } = require('jsdom');
const fs = require('fs');
const src = fs.readFileSync(process.argv[2], 'utf8');
const store = {}; let clip = ''; let fetchStub = null; const open = [];
// Old pages keep their timers and share the storage: close them before a test that waits.
const closeAll = () => { while (open.length) open.pop().close(); };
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
  if (fetchStub) w.fetch = fetchStub;
  w.Math.random = () => 0;
  w.IntersectionObserver = class { observe() {} disconnect() {} };
  w.HTMLMediaElement.prototype.pause = () => {};
  try { w.eval(src); } catch (e) { console.log("EVAL ERROR on", url, e.message, (e.stack||"").split("\n").slice(0,3).join(" | ")); }
  await new Promise(r => setTimeout(r, 60));
  open.push(w);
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
  // 3.11.0: uploaders followed on Erome are highlighted. Markup as on www.erome.com/user/following.
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const followRow = n => `<div class="user-list"><div class="col-md-2 user-list-name">
      <a href="https://www.erome.com/${n}" class="user-list-icon"><span class="default-avatar">${n[0]}</span></a>
      <a href="https://www.erome.com/${n}" class="ml-10" >${n}</a></div>
      <div class="col-md-2 text-right"><button data-id="1" class="btn btn-grey user-unfollow user-follow-1">FOLLOWING</button></div></div>`;
  // Erome's menu when logged in; the script reads the Following list only then.
  const NAV = '<nav><a href="https://www.erome.com/user/notifications">n</a><a href="https://www.erome.com/user/edit">s</a></nav>';
  const followPage = (names, pages) => `${NAV}<h1>Following</h1>${names.map(followRow).join('')}<ul class="pagination">${
    Array.from({ length: pages }, (_, i) => `<li class="page-item"><a class="page-link" href="http://www.erome.com/user/following?page=${i + 1}">${i + 1}</a></li>`).join('')}</ul>`;
  const card = (id, user) => `<div class="album" id="album-${id}"><a class="album-link" href="/a/${id}">x<span class="album-videos">2</span></a>
      <div class="album-infos"><div><a class="album-title" href="/a/${id}">t</a><span class="album-user" >${user}</span></div></div></div>`;
  const cards = `${NAV}<div id="albums">${card('FFFF0001', 'kj5250')}${card('FFFF0002', 'Stranger')}${card('FFFF0003', 'PageTwoUser')}${card('FFFF0004', 'Reposter').replace('Reposter</span>', 'Reposter <svg></svg></span><span class="album-user" >KJ5250</span>')}</div>`;
  const marked = w => Array.from(w.document.querySelectorAll('.album-user.ees-following-name')).map(e => e.textContent).join(',');
  let asked = [];
  const answers = pagesOf => async u => {
    if (!String(u).includes('/user/following')) return { ok: true, status: 200, url: String(u), headers: { get: () => null, forEach() {} }, text: async () => '' };
    asked.push(String(u));
    const n = parseInt((String(u).match(/page=(\d+)/) || [0, 1])[1], 10);
    const html = pagesOf(n);
    return { ok: true, status: 200, url: html.url || 'https://www.erome.com/user/following?page=' + n,
      headers: { get: () => null, forEach() {} }, text: async () => html.body || html };
  };
  closeAll();
  store.ees_following = JSON.stringify({ names: ['KJ5250'], at: Date.now(), tried: Date.now() });
  fetchStub = answers(() => followPage([], 1));
  w = await page('https://www.erome.com/explore', cards);
  check('an album from someone you follow is marked, whatever the letter case', marked(w) === 'kj5250,KJ5250', marked(w));
  await wait(2300);
  const rp = w.document.querySelector('#album-FFFF0004');
  check('on a reposted album only the followed name is marked', rp && Array.from(rp.querySelectorAll('.album-user')).map(e => e.classList.contains('ees-following-name')).join() === 'false,true', rp && rp.outerHTML);
  check('a list read today is not read again', asked.length === 0, asked);
  store.ees_history = JSON.stringify([{ kind: 'album', url: 'https://www.erome.com/a/FFFF0001', title: 'An album', user: 'KJ5250', last: Date.now(), opens: 1 },
    { kind: 'profile', url: 'https://www.erome.com/Stranger', title: 'Stranger', last: Date.now(), opens: 1 }]);
  w = await page('https://www.erome.com/a/FFFF0001', '<h1 class="album-title-page">An album</h1><a id="user_name" href="/KJ5250">KJ5250</a>');
  check('the uploader name on an album page is marked', w.document.getElementById('user_name').classList.contains('ees-following-name'));
  w.document.getElementById('ees-hist-fab').click();
  check('History says who you follow', w.document.querySelectorAll('#ees-hist .ees-hist-fol').length === 1, w.document.querySelector('#ees-hist .ees-hist-list').innerHTML);
  store.ees_history = '[]';
  store.ees_settings = JSON.stringify({ highlightFollowing: false });
  w = await page('https://www.erome.com/explore', cards);
  check('the setting turns the highlight off', marked(w) === '', marked(w));
  delete store.ees_settings;
  // Never read: it reads every page of the list, once
  closeAll();
  delete store.ees_following; asked = [];
  fetchStub = answers(n => n === 1 ? followPage(['SisterLover022', 'KJ5250'], 2) : followPage(['PageTwoUser'], 2));
  w = await page('https://www.erome.com/explore', cards);
  check('nothing is marked before the list is read', marked(w) === '', marked(w));
  const w2 = await page('https://www.erome.com/explore', cards); // a second tab opened at the same time
  await wait(4200);
  let fol = JSON.parse(store.ees_following);
  check('the whole Following list is read, page by page', fol.names.join(',') === 'SisterLover022,KJ5250,PageTwoUser' && fol.at > 0, fol);
  check('only one of two tabs reads it', asked.length === 2 && asked[0].includes('/user/following?page=1') && asked[1].includes('page=2'), asked);
  check('the cards are marked once it is read', marked(w) === 'kj5250,PageTwoUser,KJ5250', marked(w));
  // Logged out (no Settings or Notifications in the menu): nothing is asked of Erome,
  // so its login does not land on the Following page, and the list you had is kept
  closeAll();
  store.ees_following = JSON.stringify({ names: ['KJ5250'], at: 1, tried: 1 }); asked = [];
  fetchStub = answers(() => followPage(['Someone'], 1));
  w = await page('https://www.erome.com/explore', cards.replace(NAV, '<nav><a href="https://www.erome.com/user/login">Login</a></nav>'));
  await wait(2300);
  fol = JSON.parse(store.ees_following);
  check('logged out, the Following page is never asked for', asked.length === 0, asked);
  check('logged out, the list you had is kept', fol.names.join(',') === 'KJ5250' && marked(w) === 'kj5250,KJ5250', fol);
  // Logged in by the menu but Erome sends the login page anyway (session ran out): kept too
  closeAll();
  store.ees_following = JSON.stringify({ names: ['KJ5250'], at: 1, tried: 1 }); asked = [];
  fetchStub = answers(() => ({ url: 'https://www.erome.com/user/login', body: '<form><input type="password" name="password"></form>' }));
  w = await page('https://www.erome.com/explore', cards);
  await wait(2300);
  fol = JSON.parse(store.ees_following);
  check('session ran out, the list you had is kept', asked.length === 1 && fol.names.join(',') === 'KJ5250', [asked, fol]);
  // Unfollowed everyone: the page is there but empty
  closeAll();
  store.ees_following = JSON.stringify({ names: ['KJ5250'], at: 1, tried: 1 });
  fetchStub = answers(() => '<h1>Following</h1>');
  w = await page('https://www.erome.com/explore', cards);
  await wait(2300);
  check('following nobody empties the list', JSON.parse(store.ees_following).names.length === 0 && marked(w) === '', store.ees_following);
  // The Following page itself adds the people it shows, and Unfollow there reads the list again
  closeAll();
  store.ees_following = JSON.stringify({ names: ['KJ5250'], at: Date.now(), tried: Date.now() }); asked = [];
  fetchStub = answers(() => followPage(['Stranger'], 1));
  w = await page('https://www.erome.com/user/following', followPage(['Stranger', 'kj5250'], 1));
  fol = JSON.parse(store.ees_following);
  check('opening the Following page adds the people on it', fol.names.join(',') === 'KJ5250,Stranger', fol);
  w.document.querySelector('.user-unfollow').click();
  await wait(2700);
  check('pressing Unfollow reads the list again', asked.length === 1 && JSON.parse(store.ees_following).names.join(',') === 'Stranger', [asked, store.ees_following]);
  // The button in the settings panel
  closeAll();
  asked = []; fetchStub = answers(() => followPage(['Stranger', 'KJ5250'], 1));
  w = await page('https://www.erome.com/explore', cards);
  w.document.getElementById('ees-fab').click();
  check('the panel says how many you follow', /^1 followed/.test(w.document.getElementById('ees-following-hint').textContent), w.document.getElementById('ees-following-hint').textContent);
  w.document.getElementById('ees-following-btn').click();
  await wait(100);
  check('the panel button reads the list now', asked.length === 1 && marked(w) === 'kj5250,Stranger,KJ5250' && /^2 followed/.test(w.document.getElementById('ees-following-hint').textContent), [asked, marked(w)]);
  // 3.12.0: tabs opened earlier do not wipe what newer tabs saved
  closeAll(); fetchStub = null;
  for (const k of ['ees_history', 'ees_viewed', 'ees_favorite_users', 'ees_blocked_users', 'ees_settings', 'ees_following']) delete store[k];
  const J = k => JSON.parse(store[k] || 'null');
  const press = (win, key) => win.document.dispatchEvent(new win.KeyboardEvent('keydown', { key, bubbles: true }));
  const grid = (...cs) => `<div id="albums">${cs.join('')}</div>`;
  const t1 = await page('https://www.erome.com/explore', grid(card('TABB0001', 'u1'), card('TABB0002', 'u2')));
  const t2 = await page('https://www.erome.com/explore', grid(card('TABB0001', 'u1'), card('TABB0002', 'u2')));
  press(t1, 'j'); press(t1, 'f');
  press(t2, 'j'); press(t2, 'j'); press(t2, 'f');
  check('favorites made in two tabs are both kept', J('ees_favorite_users').sort().join() === 'u1,u2', store.ees_favorite_users);
  await album('TABB0003', 'Opened later');
  press(t1, 'v');
  check('marking viewed keeps what another tab marked', ['TABB0001', 'TABB0003'].every(i => J('ees_viewed')['https://www.erome.com/a/' + i]), store.ees_viewed);
  const a1 = await album('TABB0004', 'One'); await album('TABB0005', 'Two');
  press(a1, 'd');
  check('sending an album keeps the newer history', J('ees_history').length === 3 && J('ees_history').filter(x => x.sent).length <= 1, store.ees_history);
  // The keyboard follows the highlighted card after favorites move it
  closeAll(); delete store.ees_favorite_users;
  w = await page('https://www.erome.com/explore', grid(card('KEYS0001', 'k1'), card('KEYS0002', 'k2'), card('KEYS0003', 'k3')));
  press(w, 'j'); press(w, 'j'); press(w, 'j'); press(w, 'f'); press(w, 'x');
  check('F then X blocks the highlighted uploader, not another', (J('ees_blocked_users') || []).join() === 'k3', store.ees_blocked_users);
  delete store.ees_blocked_users; delete store.ees_favorite_users;
  // Filters
  const titled = (id, t, extra = '') => card(id, 'u' + id).replace('>t</a>', `>${t}</a>${extra}`);
  w = await page('https://www.erome.com/explore', grid(titled('WORD0001', 'Blonde hair in Thailand'), titled('WORD0002', 'AI girl'),
    titled('WORD0003', 'unverified check-circle'), titled('WORD0004', 'x', '<svg><use xlink:href="#fas-fa-check-circle"></use></svg>')));
  check('blacklist words match whole words; verified goes by the icon',
    Array.from(w.document.querySelectorAll('.album')).map(x => x.id).join() === 'album-WORD0001,album-WORD0003', w.document.getElementById('albums').textContent);
  // Names and links from an imported file are not run as HTML
  store.ees_favorite_users = JSON.stringify(['<img src=x class=evil>', 5]);
  store.ees_history = JSON.stringify([{ kind: 'album', url: 'javascript:alert(1)', title: 'bad', last: 1 }]);
  w = await page('https://www.erome.com/explore', listing);
  w.document.getElementById('ees-fab').click(); w.document.getElementById('ees-hist-fab').click();
  check('a name with HTML in it stays text', !w.document.querySelector('.evil') && w.document.getElementById('ees-favorite-list').textContent.includes('<img'));
  check('a history link that is not Erome is dropped', !w.document.querySelector('.ees-hist-row'));
  delete store.ees_favorite_users;
  // H closes the panel although its search box has the focus
  w = await page('https://www.erome.com/explore', listing);
  press(w, 'h');
  const box = w.document.querySelector('#ees-hist input');
  const typeH = () => box.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'h', bubbles: true }));
  box.value = 'bea'; typeH();
  check('H while searching is a letter', w.document.getElementById('ees-hist').classList.contains('ees-open'));
  box.value = ''; typeH();
  check('H with an empty search closes History', !w.document.getElementById('ees-hist').classList.contains('ees-open'));
  // An idle album page with something hidden is left alone
  closeAll();
  w = await album('IDLE0001', 'Idle'); await wait(1700);
  let rewrites = 0;
  const pill = w.document.getElementById('ees-album-filter-pill');
  new w.MutationObserver(m => { rewrites += m.length; }).observe(pill, { childList: true });
  await wait(1300);
  check('the hidden count is not rewritten over and over', rewrites === 0, rewrites);
  // Everything filtered: a pause between pages, then it stops and asks
  closeAll(); store.ees_scroll = undefined;
  let times = [];
  fetchStub = async u => { times.push(Date.now()); const n = times.length;
    return { ok: true, status: 200, url: String(u), headers: { get: () => null, forEach() {} },
      text: async () => `<link rel="next" href="x">${grid(card('IMGS' + (1000 + n), 'u').replace('album-videos', 'album-images'))}` }; };
  w = await page('https://www.erome.com/search?q=pics', grid(card('IMGS0001', 'u')));
  await wait(11500);
  const more = w.document.querySelector('#ees-loader button');
  check('nine pages at most, a second apart, then a Load more button', times.length === 9 && times[8] - times[0] > 7000 && !!more, times.length);
  if (more) more.click();
  await wait(50);
  check('Load more goes on', times.length === 10, times.length);
  fetchStub = null;
  console.log(fails ? `${fails} FAILED` : 'all passed'); process.exit(fails ? 1 : 0);
};
run().catch(e => { console.log('ERROR', e); process.exit(1); });
