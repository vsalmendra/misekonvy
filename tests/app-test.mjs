// Browser test of the app's day selection and automatic update (reload) behaviour. Runs before every deploy.
//
//   npm i --no-save playwright@1.56.1 && npx playwright install chromium   (once)
//   python3 tools/build.py && node tests/app-test.mjs
//
// CHROMIUM_PATH may point to an existing Chromium. Dates come from app/data/calendar.json, so the
// test keeps working as masses are added. "Today" is faked inside the page.
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { extname, join, normalize } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const APP = fileURLToPath(new URL('../app/', import.meta.url));
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.json': 'application/json', '.png': 'image/png', '.webmanifest': 'application/manifest+json' };

const server = createServer(async (req, res) => {
  const path = normalize(decodeURIComponent(new URL(req.url, 'http://x').pathname)).replace(/^(\.\.[/\\])+/, '');
  try {
    const body = await readFile(join(APP, path.endsWith('/') ? path + 'index.html' : path));
    res.writeHead(200, { 'content-type': TYPES[extname(path)] || 'text/html' }).end(body);
  } catch { res.writeHead(404).end(); }
}).listen(0);
const BASE = `http://localhost:${server.address().port}/`;

const cal = JSON.parse(await readFile(join(APP, 'data/calendar.json'), 'utf8')).masses;
const dates = cal.map(m => m.date).sort();
const first = dates[0], last = dates.at(-1);
const shift = (d, n) => { const x = new Date(d + 'T12:00:00Z'); x.setUTCDate(x.getUTCDate() + n); return x.toISOString().slice(0, 10); };
const gap = (() => { for (let d = shift(first, 1); d < last; d = shift(d, 1)) if (!dates.includes(d)) return d; return null; })();

const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
let failures = 0;
function check(ok, what) { console.log(`${ok ? 'ok  ' : 'FAIL'} ${what}`); if (!ok) failures++; }

// A page whose clock says `day` 08:00 local time; ctx.clock.setSystemTime moves it (app resumed next day).
async function open(day, path = '', { blockCalendar = false, blockOrdinary = false, version, time = '08:00' } = {}) {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, serviceWorkers: 'block' });
  // Playwright's clock: the faked date survives reloads, like a real phone's date.
  await ctx.clock.install({ time: new Date(`${day}T${time}:00`) });
  if (blockCalendar) await ctx.route('**/data/calendar.json', r => r.abort());
  if (blockOrdinary) await ctx.route('**/data/ordinary.json', r => r.abort());
  // version.json as the server would answer it: the real file, or a newer build ("new"), or offline (null)
  let served = version;
  await ctx.route('**/version.json?*', r => served === undefined ? r.continue() : served === null ? r.abort() : r.fulfill({ json: { build: served } }));
  const page = await ctx.newPage();
  const loads = [], errors = [];
  page.on('request', r => { if (r.resourceType() === 'document') loads.push(r.url().replace(BASE, '/')); });
  page.on('pageerror', e => errors.push(e.message));
  await page.goto(BASE + path);
  await page.waitForTimeout(1500);
  const state = async () => ({
    // no Mass of the day: the Order of Mass alone ("ordinary") or, if that fails too, the logo ("empty")
    empty: await page.evaluate(() => ['ordinary', 'empty'].some(c => document.body.classList.contains(c))),
    ordinary: await page.evaluate(() => document.body.classList.contains('ordinary')),
    logo: await page.evaluate(() => document.body.classList.contains('empty')),
    title: await page.textContent('#m-title'),
  });
  const setDay = (d, t = '08:00') => ctx.clock.setSystemTime(new Date(`${d}T${t}:00`));
  const resume = async (ms = 1500) => { await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange'))); await page.waitForTimeout(ms); };
  const serve = v => { served = v; };
  return { ctx, page, loads, errors, state, setDay, resume, serve };
}

// 1. A day with a Mass opens it, without any reload. (A day without Gloria: its hidden text is checked too.)
{
  let plain;
  for (const d of [...dates].reverse()) {
    const { html } = JSON.parse(await readFile(join(APP, `data/masses/${d}.json`), 'utf8'));
    if (html.split('id="r2"')[0].includes('gloria-sil')) { plain = d; break; }  // in r1: the Creed uses the class too
  }
  const t = await open(plain);
  const s = await t.state();
  check(!s.empty && s.title === cal.find(m => m.date === plain).title, `${plain}: opens "${s.title}"`);
  check(t.loads.length === 1, `${plain}: no reload (${t.loads.length} page load)`);
  check(t.errors.length === 0, `${plain}: no script errors ${t.errors.join(' ')}`);
  // The Eucharistic prayer can be chosen in the Latin section too; both dropdowns stay in step.
  await t.page.selectOption('#sel-ep-la', '2');
  const shown = await t.page.$$eval('#latin .variants[data-group="ep"] > .variant:not([hidden])', v => v.map(x => x.dataset.opt));
  check(await t.page.$eval('#sel-ep', s => s.value) === '2' && shown.join() === '2', 'Latin EP dropdown switches the prayer and the Hungarian dropdown');
  // EP II/III: the text for a deceased person, chosen with "Elhunytért" (default: the ordinary text);
  // the Hungarian and Latin dropdowns stay in step.
  await t.page.selectOption('#sel-ep', '3');
  const deadVisible = () => t.page.$$eval('.variants[data-group="ep"] > .variant[data-opt="3"] p', ps =>
    ps.filter(p => !p.closest('[hidden]')).map(p => p.textContent).join(' '));
  const before = await deadVisible();
  check(before.includes('Elhunyt testvéreinket pedig') && !before.includes('N. szolgádról'), 'EP III: the ordinary text by default');
  await t.page.click('#sel-dead-3 button[value="dead"]');
  const after = await deadVisible();
  const laSync = await t.page.$eval('#sel-dead-3-la button[aria-pressed="true"]', b => b.value);
  const laText = await t.page.$$eval('#latin .variants[data-group="ep"] > .variant[data-opt="3"] p', ps =>
    ps.filter(p => !p.closest('[hidden]')).map(p => p.textContent).join(' '));
  check(after.includes('Emlékezzél meg N. szolgádról') && !after.includes('Elhunyt testvéreinket pedig') && laSync === 'dead' && laText.includes('Meménto fámuli tui'),
    'EP III "Elhunytért": the text for the deceased replaces the paragraph, Latin section follows');
  await t.page.click('#sel-dead-3 button[value="normal"]');
  // The "Elhunytért" dropdown stands just before the text that changes, not at the top of the prayer.
  const deadPlace = await t.page.$eval('#sel-dead-3', s => s.nextElementSibling?.matches('.variants[data-group="dead"]'));
  check(deadPlace, '"Elhunytért" buttons just before the text that changes');
  // Greeting: three forms, "Az Úr legyen veletek" by default; the Latin section follows.
  const greet = await t.page.$$eval('#r1 .variants[data-group="greet"] > .variant:not([hidden]) p', ps => ps.map(p => p.textContent).join(' '));
  const greetLa = await t.page.$$eval('#latin .variants[data-group="greet"] > .variant:not([hidden]) p', ps => ps.map(p => p.textContent).join(' '));
  const greetN = await t.page.$$eval('#sel-greet button', o => o.length);
  check(greet.startsWith('Az Úr legyen veletek.') && greetLa.includes('Dóminus vobíscum.') && greetN === 3, `greeting: "Az Úr legyen veletek" by default, ${greetN} forms`);
  // Alternatives other than preface / EP: a row of buttons, the first pressed; a tap switches the text in
  // both languages and the other row follows. No dropdown for them; no swipe.
  const pressed = sel => t.page.$eval(sel + ' button[aria-pressed="true"]', b => b.value);
  const g0 = await pressed('#sel-greet');
  await t.page.click('#sel-greet button[value="pax"]');
  const gHu = await t.page.$eval('#r1 .variants[data-group="greet"] > .variant:not([hidden])', v => v.dataset.opt);
  const gLa = await t.page.$eval('#latin .variants[data-group="greet"] > .variant:not([hidden])', v => v.dataset.opt);
  const gBtnLa = await pressed('#sel-greet-la');
  await t.page.click('#sel-greet-la button[value="dv"]');
  const gBack = await t.page.$eval('#r1 .variants[data-group="greet"] > .variant:not([hidden])', v => v.dataset.opt);
  const selects = await t.page.$$eval('#mass select[data-sel]', ss => [...new Set(ss.map(s => s.dataset.sel))].sort().join());
  check(g0 === 'dv' && gHu === 'pax' && gLa === 'pax' && gBtnLa === 'pax' && gBack === 'dv' && (selects === 'ep,pref' || selects === 'alt-faithful,ep,pref'),
    `buttons switch alternatives in both languages (${g0}→${gHu}/${gLa}, back ${gBack}); dropdowns only for ${selects}`);
  // Penitential act: three forms, the Confiteor by default, followed by the Kyrie; the third form (the
  // invocations) contains the Kyrie, so the separate Kyrie is hidden then. Latin section in step.
  const shownText = (root, g) => t.page.$$eval(`${root} .variants[data-group="${g}"] > .variant:not([hidden]) p`, ps => ps.map(p => p.textContent).join(' '));
  const kyrieShown = () => t.page.$$eval('#r1 h3', hs => hs.filter(h => h.textContent === 'Kyrie' && h.getClientRects().length).length);
  const penN = await t.page.$$eval('#sel-pen button', b => b.length);
  const pen0 = await pressed('#sel-pen');
  const kyr0 = await kyrieShown();
  await t.page.click('#sel-pen button[value="invokaciok"]');
  const penHu = await shownText('#r1', 'pen'), penLa = await shownText('#latin', 'pen');
  const kyr1 = await kyrieShown();
  const penBtnLa = await pressed('#sel-pen-la');
  await t.page.click('#sel-pen-la button[value="konyorules"]');
  const penMid = await shownText('#r1', 'pen');
  const kyr2 = await kyrieShown();
  await t.page.click('#sel-pen button[value="confiteor"]');
  check(penN === 3 && pen0 === 'confiteor' && kyr0 === 1 && penHu.includes('téged elküldött az Atya') && penLa.includes('Qui missus es') && kyr1 === 0 &&
    penBtnLa === 'invokaciok' && penMid.includes('Mert vétkeztünk ellened') && kyr2 === 1,
    `penitential act: ${penN} forms, Confiteor + Kyrie by default; invocations hide the Kyrie (${kyr1}); Latin row follows, back (${kyr2})`);
  // Silent parts: hidden by default behind a small button; it opens / closes them (Hungarian and Latin section).
  const silState = async (root) => t.page.$eval(`${root} .sil:not(.sil-sm)`, d => ({ hidden: d.querySelector('.sil-body').hidden, expanded: d.querySelector('.sil-btn').getAttribute('aria-expanded'), text: d.querySelector('.sil-body').textContent }));
  const silN = await t.page.$$eval('#r3 .sil, #latin .sil:not(.sil-sm)', d => d.length);
  const s0 = await silState('#r3');
  await t.page.$eval('#r3 .sil:not(.sil-sm) .sil-btn', b => b.click());
  const s1 = await silState('#r3');
  await t.page.$eval('#r3 .sil:not(.sil-sm) .sil-btn', b => b.click());
  const s2 = await silState('#r3');
  await t.page.$eval('#latin .sil:not(.sil-sm) .sil-btn', b => b.click());
  const l1 = await silState('#latin');
  check(silN > 4 && s0.hidden && s0.expanded === 'false' && !s1.hidden && s1.expanded === 'true' && s1.text.length > 20 && s2.hidden && !l1.hidden,
    `silent parts: ${silN} blocks, hidden by default, the button opens (${s1.expanded}) and closes (${s2.expanded}) them, in the Latin section too`);
  // Hidden parts that follow each other are one block (one button); the button is centred.
  const adj = await t.page.$$eval('.sil + .sil', d => d.length);
  const centred = await t.page.$eval('#r3 .sil:not(.sil-sm) .sil-btn', b => { const r = b.getBoundingClientRect(), q = b.closest('.sil').getBoundingClientRect(); return Math.abs((r.left + r.width / 2) - (q.left + q.width / 2)) < 2; });
  check(adj === 0 && centred, `hidden parts: sequential ones merged (${adj} adjacent blocks left), button centred`);
  // A day without Gloria keeps the text, hidden behind the same button (heading stays); the button opens it.
  const glo = await t.page.$eval('#r1 .gloria-sil', d => ({ hidden: d.querySelector('.sil-body').hidden, text: d.querySelector('.sil-body').textContent.trim().slice(0, 30), head: d.previousElementSibling.textContent }));
  await t.page.$eval('#r1 .gloria-sil .sil-btn', b => b.click());
  const gloOpen = await t.page.$eval('#r1 .gloria-sil .sil-body', b => !b.hidden);
  await t.page.$eval('#r1 .gloria-sil .sil-btn', b => b.click());
  check(glo.hidden && glo.text.startsWith('Dicsőség a magasságban') && glo.head === 'Dicsőség' && gloOpen,
    `Gloria on a day without it: text kept, hidden behind the button, heading shown, button opens it`);
  // Same for the Creed on a day without it (if the test day has none).
  const cre = await t.page.$eval('#r2 .gloria-sil', d => ({ hidden: d.querySelector('.sil-body').hidden, n: d.querySelectorAll('[data-sel="creed"]').length })).catch(() => null);
  if (cre) check(cre.hidden && cre.n > 0, `Creed on a day without it: kept (${cre.n} control), hidden behind the button`);
  // The Eucharistic prayers carry their gestures too (hidden): each of the four, Hungarian and Latin.
  const epSil = await t.page.$$eval('#r3 .variants[data-group="ep"] > .variant', vs => vs.map(v => v.querySelectorAll('.sil').length));
  const epSilLa = await t.page.$$eval('#latin .variants[data-group="ep"] > .variant', vs => vs.map(v => v.querySelectorAll('.sil').length));
  const consecr = await t.page.$eval('#r3 .sil:not(.sil-sm) .sil-body', b => b.hidden);
  const smOpen = await t.page.$$eval('.sil-sm .sil-body', d => d.length > 20 && d.every(b => !b.hidden && !b.parentElement.querySelector('.sil-btn')));
  check(epSil.length === 4 && epSil.every(n => n >= 6) && epSilLa.every(n => n >= 6) && consecr && smOpen,
    `Eucharistic prayers: gesture blocks in all four, short ones shown inline, long ones hidden (${epSil.join('/')} Hungarian, ${epSilLa.join('/')} Latin)`);
  await t.page.evaluate(() => window.scrollTo(0, 0));
  // Creed (days with it): the Nicene by default, the Apostles' to choose; the Latin section follows.
  if (await t.page.$eval('#sel-creed', e => !e.closest('.gloria-sil')).catch(() => false)) {
    const creedText = sel => t.page.$$eval(sel + ' .variants[data-group="creed"] > .variant:not([hidden]) p', ps => ps.map(p => p.textContent).join(' '));
    const nic = await creedText('#r2');
    await t.page.click('#sel-creed button[value="apostoli"]');
    const apo = await creedText('#r2'), apoLa = await creedText('#latin');
    check(nic.includes('Hiszek az egy Istenben') && apo.includes('Hiszek egy Istenben') && !apo.includes('egylényegű') &&
      apoLa.includes('Credo in Deum Patrem') && await pressed('#sel-creed-la') === 'apostoli',
      'Creed: Nicene by default, the Apostles\' Creed selectable, Latin section follows');
    await t.page.click('#sel-creed button[value="nicea"]');
  }
  // The date picker offers exactly the days in the calendar.
  await t.page.click('#menu-fab'); await t.page.click('#pick-date');
  const months = new Set(dates.map(d => d.slice(0, 7)));
  let offered = await t.page.$$eval('#cal-grid button.has', b => b.length);
  for (let i = 1; i < months.size; i++) { await t.page.click('#cal-prev'); offered += await t.page.$$eval('#cal-grid button.has', b => b.length); }
  check(offered === dates.length, `date picker offers ${offered} of ${dates.length} days`);
  await t.page.click('#cal-close');
  // Jump lists: "Magyar" lists the Hungarian parts and jumps to the gospel; "Latin–magyar" the bilingual ones.
  await t.page.click('#menu-fab'); await t.page.click('#toc-open');
  check(await t.page.$eval('#toc-mode-hu', b => b.getAttribute('aria-pressed')) === 'true', 'jump list opens on "Magyar" at the top of the page');
  const hu = await t.page.$$eval('#toc-list button .t', b => b.map(x => x.firstChild.textContent));
  check(hu.length > 20 && ['Bevezető szertartás', 'Evangélium', 'Hitünk titka', 'Áldozás'].every(x => hu.includes(x)), `"Magyar" jump list: ${hu.length} entries`);
  await t.page.click('#toc-list button:has-text("Evangélium")');
  const top = await t.page.evaluate(() => [...document.querySelectorAll('#r2 h3')].find(h => h.textContent === 'Evangélium').getBoundingClientRect().top);
  check(!(await t.page.$eval('#toc', d => d.open)) && Math.abs(top - 12) < 3, `jump to the gospel (heading at ${Math.round(top)}px)`);
  await t.page.click('#menu-fab'); await t.page.click('#toc-open'); await t.page.click('#toc-mode-la');
  const la = await t.page.$$eval('#toc-list button .la', b => b.map(x => x.textContent));
  check(la.includes('Collecta') && la.includes('Oratio universalis'), `"Latin–magyar" jump list: ${la.length} entries with Latin names`);
  // Home: back to the top
  await t.page.click('#toc-top');
  check(!(await t.page.$eval('#toc', d => d.open)) && await t.page.evaluate(() => window.scrollY) === 0, '"Az elejére" goes back to the top');
  // No Latin equivalent: blank Latin column with a short note, the Hungarian text is there.
  const note = await t.page.$$eval('#latin .la-note', n => n.map(x => x.textContent));
  const hupet = await t.page.$$eval('#latin h3.bi-r', h => h.some(x => x.textContent === 'Egyetemes könyörgések' && x.nextElementSibling.nextElementSibling?.textContent.length > 20));
  check(note.includes('Nincs latin megfelelője.') && hupet, 'prayer of the faithful in the bilingual section: Hungarian text, Latin blank with a note');
  // Portrait: one column per screen; the arrow at the middle of the edge slides to the other column.
  check(!(await t.page.isVisible('#bi-switch')), 'column arrow hidden outside the Latin–magyar section');
  await t.page.evaluate(() => { const h = [...document.querySelectorAll('#latin h3.bi-r')].find(x => x.textContent === 'Könyörgés'); window.scrollTo(0, h.getBoundingClientRect().top + scrollY - 100); });
  await t.page.waitForTimeout(300);
  const colw = await t.page.$eval('#latin .bi-grid', g => [g.clientWidth, g.querySelector('.bi-l:not(.bi-full)').getBoundingClientRect().width]);
  check(await t.page.isVisible('#bi-switch') && Math.abs(colw[0] - colw[1]) < 2, `portrait: one column per screen (${colw.join(' / ')}px), arrow shown`);
  await t.page.click('#bi-switch'); await t.page.waitForTimeout(900);
  const atHu = await t.page.$eval('#latin .bi-grid', g => g.scrollLeft >= g.scrollWidth - g.clientWidth - 2);
  const sw = await t.page.$eval('#bi-switch', b => [b.textContent, Math.round(innerWidth - b.getBoundingClientRect().right)]);
  check(atHu && sw[0] === '‹' && sw[1] < 20, `arrow slides to the Hungarian column, stays on the right edge, points back (${sw.join(', ')})`);
  // "Next paragraph": half a screen down per tap, animated
  await t.page.evaluate(() => window.scrollTo(0, 0));
  await t.page.click('#next-para');
  const mid = await t.page.evaluate(() => window.scrollY);
  await t.page.waitForTimeout(600);
  const half = await t.page.evaluate(() => [window.scrollY, Math.round(innerHeight / 2)]);
  await t.page.click('#next-para'); await t.page.waitForTimeout(600);
  const twice = await t.page.evaluate(() => window.scrollY);
  const right = await t.page.$eval('#next-para', b => Math.round(innerWidth - b.getBoundingClientRect().right));
  check(Math.abs(half[0] - half[1]) < 2 && Math.abs(twice - 2 * half[1]) < 2 && mid < half[1] && right < 20,
    `next paragraph (right edge, ${right}px): half a screen per tap (${half[0]}, ${twice}), animated (${Math.round(mid)} right after the tap)`);
  await t.ctx.close();
}

// 2. After the last Mass: the Order of Mass, no automatic reload (the version is the same); the button reloads once.
{
  const day = shift(last, 3);
  const t = await open(day);
  await t.page.waitForTimeout(2000);
  const s = await t.state();
  check(s.ordinary, `${day} (after last): Order of Mass shown`);
  const prefs = await t.page.$$eval('#sel-pref option', o => o.map(x => x.value));
  const eps = await t.page.$$eval('#sel-ep option', o => o.map(x => x.value));
  check(prefs.join() === 'ep2,ep4' && eps.length === 4, `${day}: prefaces ${prefs.join(', ')}; ${eps.length} Eucharistic prayers`);
  check(await t.page.isVisible('#empty-reload') && await t.page.isVisible('#latin'), `${day}: reload button and Latin section present`);
  check(t.loads.length === 1, `${day}: no automatic reload (${t.loads.join(' → ')})`);
  check(t.loads.every(u => u === '/') && t.page.url() === BASE, `${day}: the address never changes`);
  await t.page.click('#empty-reload');
  await t.page.waitForTimeout(2500);
  check(t.loads.length === 2, `${day}: "Újratöltés" reloads exactly once (${t.loads.length} page loads)`);
  check((await t.state()).ordinary, `${day}: still the Order of Mass after the manual reload`);
  check(t.errors.length === 0, `${day}: no script errors ${t.errors.join(' ')}`);
  await t.ctx.close();
}

// 3. Before the first Mass, and a gap between masses: logo, no automatic reload.
for (const day of [shift(first, -1), gap].filter(Boolean)) {
  const t = await open(day);
  check((await t.state()).empty && t.loads.length === 1, `${day} (no Mass, not after the last): Order of Mass, no reload`);
  await t.ctx.close();
}

// 4. No URL tricks: a ?d= in the address is ignored; the device date decides.
{
  const t = await open(last, `?d=${first}`);
  const s = await t.state();
  check(s.title === cal.find(m => m.date === last).title && t.loads.length === 1, `?d=${first} ignored: today's Mass opens ("${s.title}")`);
  await t.ctx.close();
}

// 4b. Days without a Mass: the Order of Mass with the readings of the liturgical day (days.json ->
//     cycle/<key>.json) — a day of this year, and one of a later year reusing them.
{
  const days = JSON.parse(await readFile(join(APP, 'data/days.json'), 'utf8'));
  const candidates = Object.keys(days).filter(d => d > last && days[d][1] && !dates.includes(d));
  const later = candidates.find(d => d.slice(0, 4) > last.slice(0, 4)) || candidates.at(-1);
  for (const day of [candidates[0], later].filter(Boolean)) {
    const t = await open(day);
    await t.page.waitForTimeout(800);
    const text = await t.page.innerText('#r2');
    const meta = await t.page.textContent('#m-meta');
    check((await t.state()).ordinary && !text.includes('lekcionáriumból') && text.includes('Ez az Isten igéje') && meta === days[day][0],
      `${day}: Order of Mass with the readings of "${meta}" (${days[day][1]})`);
    const laText = await t.page.innerText('#latin');
    check(laText.includes('Latinul még nincs feltöltve.') && laText.includes('Ez az Isten igéje'), `${day}: bilingual readings in Hungarian, Latin blank with a note`);
    await t.ctx.close();
  }
}

// 5. Calendar cannot be loaded (offline, no copy): logo, no automatic reload.
{
  const t = await open(last, '', { blockCalendar: true });
  check((await t.state()).empty && t.loads.length === 1, 'calendar unreachable: Order of Mass, no reload');
  await t.ctx.close();
}

// 5b. Neither the calendar nor the Order of Mass can be loaded: the logo with the reload button.
{
  const t = await open(last, '', { blockCalendar: true, blockOrdinary: true });
  const s = await t.state();
  check(s.logo && await t.page.isVisible('#empty-reload') && t.loads.length === 1, 'nothing loadable: logo with reload, no automatic reload');
  await t.ctx.close();
}

// 6. Installed app resumed on a new day: follows the date, without reloading (same version).
{
  const t = await open(last);
  const next = shift(last, 1);
  await t.setDay(next);
  await t.page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await t.page.waitForTimeout(2500);
  check((await t.state()).empty, `resumed on ${next}: Order of Mass`);
  check(t.loads.length === 1, `resumed on ${next}: no reload (${t.loads.join(' → ')})`);
  await t.ctx.close();
}
if (dates.length > 1) {
  const [a, b] = dates.slice(-2);
  const t = await open(a);
  await t.setDay(b);
  await t.page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await t.page.waitForTimeout(1500);
  const s = await t.state();
  check(s.title === cal.find(m => m.date === b).title && t.loads.length === 1, `resumed from ${a} on ${b}: shows ${b}, no reload`);
  await t.ctx.close();
}

// 7. Automatic update: a newer version on the server reloads the page once; if the old page is still
//    served after the reload (CDN), no further reload for 15 minutes, then one more try. No loop.
{
  const t = await open(last, '', { version: 'new' });
  await t.page.waitForTimeout(1500);
  check(t.loads.length === 2, `new version: exactly one automatic reload (${t.loads.length} page loads)`);
  await t.resume();
  check(t.loads.length === 2, 'new version, old page still served: resumed, no further reload');
  // a clock that went back a little after the reload must not count as "no recent reload"
  const nowMs = await t.page.evaluate(() => Date.now());
  await t.ctx.clock.setSystemTime(new Date(nowMs - 10000));
  await t.resume();
  check(t.loads.length === 2, 'clock 10 s back after the reload: no further reload');
  await t.ctx.clock.setSystemTime(new Date(nowMs + 1500));
  await t.ctx.clock.setSystemTime(new Date(Date.parse(last + 'T08:00:00') + 16 * 60 * 1000));
  await t.resume(2500);
  check(t.loads.length === 3, `16 minutes later, resumed: one more try (${t.loads.length} page loads)`);
  await t.resume();
  check(t.loads.length === 3, 'resumed again at once: no further reload');
  check(t.errors.length === 0, `update: no script errors ${t.errors.join(' ')}`);
  await t.ctx.close();
}

// 7b. Offline (version.json not loadable): never reloads.
{
  const t = await open(last, '', { version: null });
  await t.resume();
  check(t.loads.length === 1 && !(await t.state()).empty, 'version unreachable: today\'s Mass, no reload');
  await t.ctx.close();
}

// 7c. Published while the app is open: nothing happens while reading; on resume it reloads, keeping the
//     day that was open (another day chosen in the picker) and the scroll position.
if (dates.length > 1) {
  const other = dates[0];
  const t = await open(last);
  await t.page.click('#menu-fab'); await t.page.click('#pick-date');
  while (!(await t.page.$(`#cal-grid button[data-date="${other}"]`))) await t.page.click('#cal-prev');
  await t.page.click(`#cal-grid button[data-date="${other}"]`);
  await t.page.waitForTimeout(800);
  await t.page.evaluate(() => window.scrollTo(0, 1500));
  t.serve('new');
  await t.page.mouse.wheel(0, 10);          // reading: the version is not checked while the page is in use
  await t.page.waitForTimeout(1000);
  check(t.loads.length === 1, 'new version while reading: no reload');
  const y = await t.page.evaluate(() => window.scrollY);
  await t.resume(2500);
  const s = await t.state();
  const y2 = await t.page.evaluate(() => window.scrollY);
  check(t.loads.length === 2, `new version, resumed: one reload (${t.loads.length} page loads)`);
  check(s.title === cal.find(m => m.date === other).title && Math.abs(y2 - y) < 2, `after the update: ${other} kept ("${s.title}"), scroll ${y2} (was ${y})`);
  await t.ctx.close();
}

// 7d. A slow answer arriving after the reader touched the page: no reload, a button instead; it reloads once.
{
  const t = await open(last, '', { version: undefined });
  await t.ctx.unroute('**/version.json?*');
  await t.ctx.route('**/version.json?*', async r => { await new Promise(s => setTimeout(s, 1000)); await r.fulfill({ json: { build: 'new' } }); });
  await t.resume(100);
  await t.page.mouse.wheel(0, 10);
  await t.page.waitForTimeout(2000);
  check(t.loads.length === 1 && await t.page.isVisible('#update-btn'), 'slow version answer after the reader scrolled: no reload, "Új változat" button');
  await t.page.click('#update-btn');
  await t.page.waitForTimeout(2000);
  check(t.loads.length === 2, `the button reloads once (${t.loads.length} page loads)`);
  // the update log on the device lists what happened
  await t.page.click('#menu-fab'); await t.page.click('#show-log');
  const logText = await t.page.textContent('#log-text');
  check(/indulás \S+ \(/.test(logText) && /olvasás közben → gomb/.test(logText) && /frissítés gombbal/.test(logText), 'update log: launch, check, button');
  await t.ctx.close();
}

// 8. From 19:30 local time the app opens on the next day's Mass; before, on today's.
if (dates.length > 1) {
  const [a, b] = dates.slice(-2);
  const eve = shift(b, -1), title = d => cal.find(m => m.date === d).title;
  const late = await open(eve, '', { time: '19:30' });
  const s1 = await late.state();
  check(s1.title === title(b) && late.loads.length === 1 && !(await late.page.isVisible('#notice')), `${eve} 19:30: opens the next day's Mass ("${s1.title}"), no note`);
  await late.ctx.close();
  const early = await open(eve, '', { time: '19:29' });
  const s2 = await early.state();
  check(eve === a ? s2.title === title(a) : s2.empty, `${eve} 19:29: still today's (${eve === a ? s2.title : 'Order of Mass'})`);
  // resumed in the evening: moves on to tomorrow
  await early.setDay(eve, '20:15');
  await early.resume();
  const s3 = await early.state();
  check(s3.title === title(b) && early.loads.length === 1, `${eve} resumed at 20:15: moves on to ${b} ("${s3.title}")`);
  await early.ctx.close();
}
{
  const day = shift(last, 1);   // evening before a day without a Mass: tomorrow's Order of Mass, tomorrow's date
  const t = await open(last, '', { time: '21:00' });
  const s = await t.state();
  const date = await t.page.textContent('#m-date');
  const [y, m, d] = day.split('-').map(Number);
  check(s.ordinary && date.startsWith(`${y}. `) && date.includes(` ${d}. ·`), `${last} 21:00: Order of Mass of ${day} (${date})`);
  await t.ctx.close();
}

await browser.close();
server.close();
console.log(failures ? `\n${failures} check(s) failed` : '\nall checks passed');
process.exit(failures ? 1 : 0);
