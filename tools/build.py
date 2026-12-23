#!/usr/bin/env python3
"""Build the app's Mass database from src/ into app/data/.

    python3 tools/build.py

Reads   src/masses/<date>.toml   (one file per Mass, see docs/ASSEMBLY.md)
        src/library/*.toml        (Order of Mass in Hungarian and Latin, Eucharistic prayers, prefaces)
        src/library/commons/*.toml (common Masses, referenced as "@<file>/<formula>[:<key>]")
Writes  app/data/calendar.json    (date -> title list, used by the date picker)
        app/data/masses/<date>.json (header fields + the rendered HTML of the Mass)
and stamps the build (hash of app/) into app/sw.js, app/index.html and app/version.json.
"""
import hashlib, html, json, re, sys, tomllib
from datetime import date as Date, timedelta
from itertools import zip_longest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))
import litcal  # noqa: E402
SRC, APP = ROOT / 'src', ROOT / 'app'
MONTHS = 'január február március április május június július augusztus szeptember október november december'.split()
DAYS = 'hétfő kedd szerda csütörtök péntek szombat vasárnap'.split()


def load(p):
    with open(p, 'rb') as f:
        return tomllib.load(f)


ORDO = load(SRC / 'library/ordo.toml')
ORDO_LA = load(SRC / 'library/ordo-latin.toml')
EPS = load(SRC / 'library/eucharistic-prayers.toml')
PREFACES = load(SRC / 'library/prefaces.toml')
FAITHFUL = load(SRC / 'library/faithful.toml')   # numbered sets for saints' categories and feasts (igenaptár)
COMMONS = {p.stem: load(p) for p in (SRC / 'library/commons').glob('*.toml')}
ALWAYS_PREFACES = ['ep2', 'ep4']
NO_LATIN = 'Latinul még nincs feltöltve.'      # the Latin text exists, but is not in the database yet
LA_NONE = 'Nincs latin megfelelője.'           # no Latin text at all (prayer of the faithful, Hungarian-only proper)
NO_HU = '(A magyar szöveg itt még nem érhető el – a lekcionáriumból.)'


class BuildError(Exception):
    pass


def esc(s):
    return html.escape(s.strip(), quote=False)


def lines(s):
    """Prayer / antiphon: one line per verse line."""
    return '<br>'.join(esc(l) for l in s.strip().split('\n'))


def split_paras(s):
    return [x for x in re.split(r'\n\s*\n', (s or '').strip()) if x.strip()]


def paras(s, cls=''):
    """Reading / preface: paragraphs separated by blank lines; single newlines become <br>."""
    c = f' class="{cls}"' if cls else ''
    return '\n'.join(f'<p{c}>{lines(x)}</p>' for x in split_paras(s))


def p(text, cls=''):
    c = f' class="{cls}"' if cls else ''
    return f'<p{c}>{text}</p>'


def resp(text):
    return p(esc(text), 'resp')


def cite(c):
    return p(esc(c), 'cite') if c else ''


# ---------- Latin–Hungarian grid ----------

BLANK = '<p class="bi-l la-blank"></p>'


def bi(la, hu, cls=''):
    """One row: Latin (left) and Hungarian (right); both already HTML. Missing Latin leaves the left cell blank."""
    la_html = f'<p class="bi-l {cls}" lang="la">{la}</p>' if la else BLANK
    return la_html + f'<p class="bi-r {cls}">{hu}</p>'


def noted(block, note):
    """A block (one prayer, reading …) whose Latin is missing: the first blank Latin cell gets a short,
    discreet note (NO_LATIN or LA_NONE), the rest stay blank. The Hungarian text is always there."""
    return block.replace(BLANK, f'<p class="bi-l la-blank la-note">{esc(note)}</p>', 1)


def bi_h3(la, hu):
    return f'<h3 class="bi-l">{la}</h3><h3 class="bi-r">{hu}</h3>'


def bi_h2(text):
    return f'<h2 class="part bi-full">{text}</h2>'


def bi_cite(c):
    return f'<p class="cite bi-full">{esc(c)}</p>' if c else ''


def bi_paras(la, hu, cls=''):
    return ''.join(bi(lines(a) if a else '', lines(h) if h else '', cls)
                   for a, h in zip_longest(split_paras(la), split_paras(hu)))


# ---------- silent parts: hidden behind a small "expand" button ----------
# Gestures and the priest's prayers said quietly (src/library/ordo-latin.toml [silent.*]) are in the text,
# smaller and fainter, but hidden: a discreet button (two chevrons, up over down, like "<>" turned
# upright) opens them (user, 2026-11-15). The button's name is its accessible label.

SIL_ICON = ('<svg class="ic-closed" viewBox="0 0 12 18" aria-hidden="true"><path d="M2 6.5 6 2.5 10 6.5M2 11.5 6 15.5 10 11.5"/></svg>'
            '<svg class="ic-open" viewBox="0 0 12 18" aria-hidden="true"><path d="M2 2.5 6 6.5 10 2.5M2 15.5 6 11.5 10 15.5"/></svg>')


def _sil_button(extra='', label='Csendben mondott rész vagy szertartási mozdulat – megnyitás', title='Csendben mondott rész'):
    return (f'<div class="sil-bar{extra}"><button type="button" class="sil-btn" aria-expanded="false" '
            f'aria-label="{label}" title="{title}">{SIL_ICON}</button></div>')


def _sil_rows(keys):
    """keys: one name or a list of names (their rows one after the other)."""
    rows = []
    for key in ([keys] if isinstance(keys, str) else keys):
        rows += _sil_rows_one(ORDO_LA['silent'][key])
    return rows


def _sil_rows_one(e):
    rows = [(esc(la), esc(hu), 'sil-r') for hu, la in e.get('rows', [])]      # rubric-only blocks (Eucharistic prayers)
    if e.get('rubric'):
        rows.append((esc(e.get('rubric_la', '')), esc(e['rubric']), 'sil-r'))
    for tk, lk, lead in (('text', 'la', None), ('text_b', 'la_b', ('Vel:', 'Vagy:'))):
        if tk not in e:
            continue
        if lead:
            rows.append((lead[0], lead[1], 'sil-r'))
        hu, lat = split_paras(e[tk]), split_paras(e.get(lk, ''))
        for i, h in enumerate(hu):
            rows.append((lines(lat[i]) if i < len(lat) else '', lines(h), 'sil-t'))
    return rows


def _sil_len(rows):
    return sum(len(re.sub(r'<[^>]+>', '', hu)) for _, hu, _ in rows)


def sil_hu(key):
    rows = _sil_rows(key)
    body = ''.join(p(hu, cls) for _, hu, cls in rows)
    return f'<div class="sil" data-n="{_sil_len(rows)}">{_sil_button()}<div class="sil-body" hidden>{body}</div></div>'


def sil_bi(key):
    rows = _sil_rows(key)
    body = ''.join(bi(la, hu, cls) for la, hu, cls in rows)
    return f'<div class="sil bi-sil" data-n="{_sil_len(rows)}">{_sil_button(" bi-full")}<div class="sil-body" hidden>{body}</div></div>'


def hide_after(head, rest, la, name):
    """The heading stays; the rest sits behind the discreet button of the silent parts (a day without the Gloria /
    the Creed, user, 2026-12-12). The block has its own class, so merge_sil leaves it alone."""
    bar = _sil_button(' bi-full' if la else '', f'{name} (ezen a napon nem mondjuk) – megnyitás', f'{name} – ezen a napon nem mondjuk')
    return f'{head}<div class="sil{" bi-sil" if la else ""} gloria-sil">{bar}<div class="sil-body" hidden>{rest}</div></div>'


def hidden_gloria(html, la):
    cut = html.rindex('</h3>', 0, html.index('<p')) + len('</h3>')
    return hide_after(html[:cut], html[cut:], la, 'Dicsőség')


def _expand_sil(html, la):
    return re.sub(r'<!--sil:(\w+)-->', lambda m: (sil_bi if la else sil_hu)(m.group(1)), html)


for _d, _la in ((ORDO, False), (ORDO_LA, True)):          # the fixed parts carry <!--sil:KEY--> markers
    for _k, _v in list(_d.items()):
        if isinstance(_v, str) and '<!--sil:' in _v:
            _d[_k] = _expand_sil(_v, _la)


_SIL_RE = re.compile(r'<div class="sil( bi-sil)?" data-n="(\d+)">(<div class="sil-bar[^"]*">.*?</div>)<div class="sil-body" hidden>(.*?)</div></div>', re.S)
SIL_SMALL = 230      # Hungarian characters: up to about three or four lines stay in the text (user, 2026-11-17)
_PARA_RE = re.compile(r'(<p[^>]*>)(.*?)(</p>)', re.S)


def _norm(t):
    return re.sub(r'\W+', ' ', re.sub(r'<[^>]+>', '', t)).strip().lower()


def _dedupe_sil(body):
    """Clear repetitions inside one block: a gesture row that only repeats the start of the row after it
    ("Kezét összeteszi." before "Kezét összeteszi, majd …"), and identical neighbours. Hungarian rows and
    Latin rows are compared on their own."""
    cells = [(m.group(0), m.group(1), _norm(m.group(2))) for m in _PARA_RE.finditer(body)]
    keep = []
    for i, (raw, op, n) in enumerate(cells):
        lang_la = 'lang="la"' in op
        nxt = next((c for c in cells[i + 1:] if ('lang="la"' in c[1]) == lang_la), None)
        if nxt and n and (nxt[2] == n or (len(n) < 40 and nxt[2].startswith(n + ' ')) and 'sil-r' in op):
            continue
        keep.append(raw)
    return ''.join(keep)


def merge_sil(html):
    """Hidden parts that follow one another (nothing but white space between them) become ONE block
    (user, 2026-11-16). A short block (up to SIL_SMALL characters) is not hidden any more: its text stands in
    the page, small, faded and set towards the right; a longer one keeps its button (grey, no border;
    user, 2026-11-17)."""
    def block(c):
        body = _dedupe_sil(c['body'])
        bi_cls = c['bi'] or ''
        if c['n'] <= SIL_SMALL:
            return f'<div class="sil sil-sm{bi_cls}"><div class="sil-body">{body}</div></div>'
        return f'<div class="sil{bi_cls}">{c["bar"]}<div class="sil-body" hidden>{body}</div></div>'
    out, cur = [], None
    for m in _SIL_RE.finditer(html):
        if cur and not html[cur['end']:m.start()].strip():
            cur['end'], cur['body'], cur['n'] = m.end(), cur['body'] + m.group(4), cur['n'] + int(m.group(2))
            continue
        out.append(html[0:m.start()] if cur is None else block(cur) + html[cur['end']:m.start()])
        cur = {'end': m.end(), 'bi': m.group(1), 'n': int(m.group(2)), 'bar': m.group(3), 'body': m.group(4)}
    out.append(html if cur is None else block(cur) + html[cur['end']:])
    return ''.join(out)


# ---------- options (alternatives inside one slot: buttons, first selected) ----------

def resolve(opt, slot, names):
    """An option is plain text, a table {text, la, cite, label, source, latin_note},
    "@common/N[:key]", or a table with ref = "@common/N[:key]" plus its own label/notes."""
    extra = {}
    if isinstance(opt, dict) and 'ref' in opt:
        extra = {k: v for k, v in opt.items() if k != 'ref'}
        opt = opt['ref']
    if isinstance(opt, str) and opt.startswith('@'):
        m = re.fullmatch(r'@([\w-]+)/([\w-]+)(?::(\w+))?', opt)
        if not m:
            raise BuildError(f'bad reference {opt!r}')
        common, formula, key = m.group(1), m.group(2), m.group(3) or slot
        try:
            f = COMMONS[common][formula]
            opt = {'text': f[key], 'cite': f.get(key + '_cite', ''), 'la': f.get(key + '_la', '')}
        except KeyError:
            raise BuildError(f'{opt!r}: no {key} in {common}/{formula}')
    elif isinstance(opt, str):
        opt = {'text': opt}
    opt = {**opt, **extra}
    opt['text'] = subst(opt['text'], names[0], slot, 'names')
    if opt.get('la'):
        opt['la'] = subst(opt['la'], names[1], slot, 'la_names')
    return opt


def subst(text, pairs, where, key):
    """Put the saint's name in place of "N." (mass file: names = Hungarian, la_names = Latin pairs)."""
    for a, b in pairs:
        text = text.replace(a, b)
    if re.search(r'\bN\.', text):
        raise BuildError(f'{where}: unreplaced "N." in {text[:70]!r} - add it to {key}')
    return text


def opts_of(value, slot, names):
    """The options of a slot: one value, or a list of alternatives (the first is the default). A common's
    "<slot>_b" is not added by itself: it may be meant for another kind of saint (bishops, abbots …);
    a Mass that wants it lists it ("@common/N:<slot>_b")."""
    return [resolve(o, slot, names) for o in (value if isinstance(value, list) else [value])]


# Alternatives of one slot (several prayers or antiphons, two sets of readings …): buttons (see picker), the first
# option selected, one per alternative. The Latin section has the same
# buttons (group "<group>", ids sel-<group> / sel-<group>-la); both and the texts of both languages
# follow each other. Swiping a text sideways in the app also moves to the next / previous option.

def opt_label(o, i):
    return o.get('label') or f'{i + 1}. változat'


# ---------- choice controls ----------
# The preface, the Eucharistic prayer and the prayer-of-the-faithful set (user, 2026-12-12) are chosen from a dropdown; every other set of alternatives
# (greeting, prayers, antiphons, readings, Creed, the text for a deceased person) from a row of small
# buttons above the text, one per alternative, without text (dots; user, 2026-11-11). Both carry data-sel=<group>; the app
# keeps all controls of a group (Hungarian part, Latin section) in step.
DROPDOWN = ('pref', 'ep', 'alt-faithful')


def picker(group, sid, label, items, default, la=False):
    """items: (value, label) pairs."""
    cls = 'choice' + (' bi-full' if la else '')
    if group in DROPDOWN:
        sel = ''.join(f'<option value="{k}"{" selected" if k == default else ""}>{esc(lab)}</option>' for k, lab in items)
        return f'<div class="{cls}"><label for="{sid}">{label}</label><select id="{sid}" data-sel="{group}">{sel}</select></div>'
    # No visible text (user, 2026-11-11): small dots; the variant's name is the button's accessible name.
    btn = ''.join(f'<button type="button" value="{k}" aria-pressed="{"true" if k == default else "false"}" '
                  f'aria-label="{esc(lab)}" title="{esc(lab)}"></button>' for k, lab in items)
    return f'<div class="{cls} vbtns" id="{sid}" data-sel="{group}" role="group" aria-label="{esc(label)}">{btn}</div>'


def alt_select(group, opts, la=False, label='Változat'):
    sid = f'sel-{group}' + ('-la' if la else '')
    return picker(group, sid, label, [(str(i), opt_label(o, i)) for i, o in enumerate(opts)], '0', la)


def options(opts, render, group, label='Változat'):
    """Render one slot (Hungarian): one option as it is; several with buttons, the first selected."""
    if len(opts) == 1:
        return render(opts[0])
    return alt_select(group, opts, label=label) + variants(group, [(str(i), render(o)) for i, o in enumerate(opts)], '0')


def la_missing(o):
    """Note for an option without Latin: its own `latin_note`, LA_NONE for a Hungarian-only text
    (`hu_only = true`), else NO_LATIN (exists, not uploaded yet)."""
    return o.get('latin_note') or (LA_NONE if o.get('hu_only') else NO_LATIN)


def bi_options(group, opts, render):
    """Latin section of a slot: the same buttons and one block per alternative."""
    if len(opts) == 1:
        return render(opts[0])
    return alt_select(group, opts, la=True) + variants(group, [(str(i), render(o)) for i, o in enumerate(opts)], '0')


def antiphon(o):
    if o.get('placeholder'):
        return p(PROPER, 'rub')
    return p(lines(o['text']), 'verse') + cite(o.get('cite', ''))


def prayer(intro):
    def r(o):
        lead = (p('Könyörögjünk!') + sil_hu('collect_silence')) if intro else ''
        if o.get('placeholder'):
            return lead + p(PROPER, 'rub') + resp('Ámen.')
        return lead + p(lines(o['text']), 'verse') + resp('Ámen.')
    return r


def bi_antiphon(la_title, hu_title, opts, group):
    def r(o):
        if o.get('placeholder'):
            return bi(PROPER_LA, PROPER, 'rub')
        return noted(bi(lines(o.get('la', '')), lines(o['text']), 'verse'), la_missing(o)) + \
            bi_cite(o.get('la_cite') or o.get('cite', ''))
    return bi_h3(la_title, hu_title) + bi_options(group, opts, r)


def bi_prayer(la_title, hu_title, opts, intro, group):
    def r(o):
        if o.get('placeholder'):
            body = bi(PROPER_LA, PROPER, 'rub')
        else:
            body = noted(bi(lines(o.get('la', '')), lines(o['text']), 'verse'), la_missing(o))
        return ((bi('Orémus.', 'Könyörögjünk!') + sil_bi('collect_silence')) if intro else '') + body + bi('Amen.', 'Ámen.', 'resp')
    return bi_h3(la_title, hu_title) + bi_options(group, opts, r)


# ---------- readings ----------

# Headings (user, 2026-12-14): the first reading is "Olvasmány", the second (if any) "Szentlecke".
# The summary sentence of the lectionary comes before the title, in red italics.
HEADS = {1: [('Olvasmány', 'Lectio')], 2: [('Olvasmány', 'Lectio prior'), ('Szentlecke', 'Lectio altera')]}


def heads(r):
    return HEADS[2 if 'reading2' in r else 1]


def title(r):
    """What the reader announces: "Olvasmány Izajás próféta könyvéből." / "Szentlecke Szent Pál …"."""
    t = f'{r.get("label", "Olvasmány")} {r["sub"]}'.strip()
    return esc(t if t.endswith('.') else t + '.')


def reading(r, head='Olvasmány'):
    out = [f'<h3>{head}</h3>']
    if r.get('summary'):
        out.append(p(esc(r['summary']), 'sub'))
    out += [p(title(r), 'rtitle'), paras(r['text']) if r.get('text') else p(NO_HU, 'rub'),
            p('Ez az Isten igéje.'), resp('Istennek legyen hála.'), cite(r['cite'])]
    return '\n'.join(out)


def bi_reading(r, head=('Olvasmány', 'Lectio')):
    summary = f'<p class="bi-l"></p><p class="bi-r sub">{esc(r["summary"])}</p>' if r.get('summary') else ''
    la_title = esc(r.get('la_sub', ''))
    return (bi_h3(head[1], head[0]) + summary +
            noted(bi(la_title, title(r), 'rtitle') + bi_paras(r.get('la'), r.get('text', '')), NO_LATIN) +
            bi('Verbum Dómini.', 'Ez az Isten igéje.') + bi('Deo grátias.', 'Istennek legyen hála.', 'resp') + bi_cite(r['cite']))


def psalm(s):
    if not s.get('response'):
        return '\n'.join([f'<h3>Válaszos zsoltár</h3>', cite(s['cite']), p(NO_HU, 'rub')])
    out = [f'<h3>Válaszos zsoltár</h3>', cite(s['cite']), resp(s['response'])]
    for v in s['verses']:
        out += [p(lines(v), 'verse'), resp(s['response'])]
    return '\n'.join(out)


def bi_psalm(s):
    la_r = esc(s.get('la_response', ''))
    hu_r = esc(s.get('response', ''))
    out = bi(la_r, hu_r, 'resp')
    for la, hu in zip_longest(s.get('la_verses', []), s.get('verses', [])):
        out += bi(lines(la) if la else '', lines(hu) if hu else '', 'verse') + bi(la_r, hu_r, 'resp')
    return bi_h3('Psalmus responsorius', 'Válaszos zsoltár') + bi_cite(s['cite']) + noted(out, NO_LATIN)


def alleluia(a):
    if a.get('lent'):   # Lent: verse before the gospel, no alleluia
        return '\n'.join(['<h3>Evangélium előtti vers</h3>', p(lines(a['text'])), cite(a['cite'])])
    text = p(lines(a['text'])) if a.get('text') else p(NO_HU, 'rub')
    return '\n'.join(['<h3>Alleluja</h3>', resp('Alleluja, alleluja!'), text, cite(a['cite']), resp('Alleluja!')])


def bi_alleluia(a):
    if a.get('lent'):
        return (bi_h3('Versus ante Evangelium', 'Evangélium előtti vers') +
                noted(bi(lines(a.get('la', '')), lines(a['text'])), NO_LATIN) + bi_cite(a['cite']))
    return (bi_h3('Alleluia', 'Alleluja') + bi('Allelúia, allelúia.', 'Alleluja, alleluja!', 'resp') +
            noted(bi(lines(a.get('la', '')), lines(a.get('text', ''))), NO_LATIN) + bi_cite(a['cite']) + bi('Allelúia.', 'Alleluja!', 'resp'))


def gospel(g):
    out = [f'<h3>Evangélium</h3>', sil_hu('gospel_before'), p('Az Úr legyen veletek.'), resp('És a te lelkeddel.'),
           p(f'Evangélium {esc(g["book"])} könyvéből.'), resp('Dicsőség neked, Istenünk.')]
    if g.get('summary'):
        out.append(p(esc(g['summary']), 'rub'))
    out += [paras(g['text']) if g.get('text') else p(NO_HU, 'rub'),
            p('Ezek az evangélium igéi.'), resp('Áldunk téged, Krisztus.'), sil_hu('gospel_after'), cite(g['cite'])]
    return '\n'.join(out)


def bi_gospel(g):
    book = f'Léctio sancti Evangélii secúndum {esc(g["la_book"])}.' if g.get('la_book') else ''
    return (bi_h3('Evangelium', 'Evangélium') + sil_bi('gospel_before') + bi('Dóminus vobíscum.', 'Az Úr legyen veletek.') +
            bi('Et cum spíritu tuo.', 'És a te lelkeddel.', 'resp') +
            noted(bi(book, f'Evangélium {esc(g["book"])} könyvéből.') + bi('Glória tibi, Dómine.', 'Dicsőség neked, Istenünk.', 'resp') +
                  bi_paras(g.get('la'), g.get('text', '')), NO_LATIN) + bi('Verbum Dómini.', 'Ezek az evangélium igéi.') +
            bi('Laus tibi, Christe.', 'Áldunk téged, Krisztus.', 'resp') + sil_bi('gospel_after') + bi_cite(g['cite']))


def word(r):
    """The readings of the Liturgy of the Word (one set)."""
    h = heads(r)
    out = [reading(r['reading1'], h[0][0]), psalm(r['psalm'])] + ([reading(r['reading2'], h[1][0])] if 'reading2' in r else [])
    return '\n'.join(out + [alleluia(r['alleluia']), gospel(r['gospel'])])


def bi_word(r):
    h = heads(r)
    out = [bi_reading(r['reading1'], h[0]), bi_psalm(r['psalm'])] + ([bi_reading(r['reading2'], h[1])] if 'reading2' in r else [])
    return ''.join(out + [bi_alleluia(r['alleluia']), bi_gospel(r['gospel'])])


def placeholder_readings():
    """Order of Mass alone: the fixed dialogues of the Liturgy of the Word, the readings left to the book."""
    return '\n'.join([
        '<h3>Olvasmány</h3>', p(READING, 'rub'), p('Ez az Isten igéje.'), resp('Istennek legyen hála.'),
        '<h3>Válaszos zsoltár</h3>', p(READING, 'rub'),
        '<h3>Alleluja</h3>', resp('Alleluja, alleluja!'), p(READING, 'rub'), resp('Alleluja!'),
        '<h3>Evangélium</h3>', p('Az Úr legyen veletek.'), resp('És a te lelkeddel.'),
        p('Evangélium Szent N. könyvéből.'), resp('Dicsőség neked, Istenünk.'), p(READING, 'rub'),
        p('Ezek az evangélium igéi.'), resp('Áldunk téged, Krisztus.')])


def bi_placeholder_readings():
    return (bi_h3('Lectio', 'Olvasmány') + bi(READING_LA, READING, 'rub') + bi('Verbum Dómini.', 'Ez az Isten igéje.') +
            bi('Deo grátias.', 'Istennek legyen hála.', 'resp') +
            bi_h3('Psalmus responsorius', 'Válaszos zsoltár') + bi(READING_LA, READING, 'rub') +
            bi_h3('Alleluia', 'Alleluja') + bi('Allelúia, allelúia.', 'Alleluja, alleluja!', 'resp') +
            bi(READING_LA, READING, 'rub') + bi('Allelúia.', 'Alleluja!', 'resp') +
            bi_h3('Evangelium', 'Evangélium') + bi('Dóminus vobíscum.', 'Az Úr legyen veletek.') +
            bi('Et cum spíritu tuo.', 'És a te lelkeddel.', 'resp') +
            bi('Léctio sancti Evangélii secúndum N.', 'Evangélium Szent N. könyvéből.') +
            bi('Glória tibi, Dómine.', 'Dicsőség neked, Istenünk.', 'resp') + bi(READING_LA, READING, 'rub') +
            bi('Verbum Dómini.', 'Ezek az evangélium igéi.') + bi('Laus tibi, Christe.', 'Áldunk téged, Krisztus.', 'resp'))


def faithful_sets(raw):
    """A Mass's prayer(s) of the faithful: one table, or a list of tables; a table with `ref = "@faithful/<key>"`
    takes the saved set from src/library/faithful.toml (its own keys, e.g. `label`, win)."""
    out = []
    for f in (raw if isinstance(raw, list) else [raw]):
        if 'ref' in f:
            key = f['ref'].removeprefix('@faithful/')
            if key not in FAITHFUL:
                raise BuildError(f'faithful: unknown set {f["ref"]}')
            lib = {k: v for k, v in FAITHFUL[key].items() if k in ('intro', 'response', 'petitions', 'conclusion')}
            f = {**lib, **{k: v for k, v in f.items() if k != 'ref'}}
        out.append(f)
    return out


def faithful(f):
    out = [p(esc(f['intro']))]
    for i, pet in enumerate(f['petitions'], 1):
        if isinstance(pet, dict):
            out.append(p(esc(pet['note']), 'rub'))
            pet = pet['text']
        out += [p(f'{i}. {esc(pet)}'), resp(f['response'])]
    out += [p(esc(f['conclusion'])), resp('Ámen.')]
    return '\n'.join(out)


def bi_faithful(f):
    """Prayer of the faithful: only in Hungarian; the Latin column stays blank with a short note."""
    out = bi('', esc(f['intro']))
    for i, pet in enumerate(f['petitions'], 1):
        if isinstance(pet, dict):
            out += bi('', esc(pet['note']), 'rub')
            pet = pet['text']
        out += bi('', f'{i}. {esc(pet)}') + bi('', esc(f['response']), 'resp')
    out += bi('', esc(f['conclusion'])) + bi('', 'Ámen.', 'resp')
    return noted(out, LA_NONE)


# ---------- jump marks inside the Eucharistic prayer ----------
# Points of the prayer listed in the jump list (data-toc on the paragraph; data-toc-la in the Latin section).

def ep_marks(paras):
    """paras: [(class, text)] of a Eucharistic prayer -> {index: (Hungarian label, Latin label)}"""
    marks = {}
    cons = [i for i, (c, _) in enumerate(paras) if 'cons' in (c or '')]
    if cons:
        marks[cons[0] - 1] = ('Alapítási elbeszélés, átváltoztatás', 'Narratio institutionis et consecratio')
    for i, (c, t) in enumerate(paras):
        if t.lstrip().startswith('Íme, hitünk szent titka'):
            marks[i] = ('Hitünk titka', 'Mysterium fidei')
        elif t.lstrip().startswith('Őáltala'):
            marks[i] = ('Záródoxológia', 'Doxologia')
    return marks


def toc_attr(mark):
    return f' data-toc="{mark[0]}" data-toc-la="{mark[1]}"' if mark else ''


def mark_ep_html(h):
    """The Hungarian EP html with jump marks on its paragraphs."""
    paras = re.findall(r'<p(?: class="([^"]*)")?>(.*?)</p>', h, re.S)
    marks, it = ep_marks(paras), iter(range(len(paras)))
    return re.sub(r'<p(?= class="[^"]*">|>)', lambda m: '<p' + toc_attr(marks.get(next(it))), h)


# ---------- Eucharistic prayers in Masses for the dead ----------
# EP II and III have a text for a deceased person (eucharistic-prayers.toml: dead_at, dead_replace,
# dead_rubric, dead_text, dead_la). Buttons "Elhunytért" just before the text that changes chooses it; the
# default is the ordinary text. All these button rows (EP II and III, Hungarian and Latin section) are
# one group ("dead"), so they stay in step, like the other choices.

DEAD_OPTS = [('normal', 'Szokásos szöveg'), ('dead', 'Gyászmisében, elhunytért')]


def dead_chooser(k, la=False):
    sid = f'sel-dead-{k}' + ('-la' if la else '')
    return picker('dead', sid, 'Pro defunctis · Elhunytért' if la else 'Elhunytért', DEAD_OPTS, 'normal', la)


def ep_silent(ep, blocks, make):
    """Gestures of the Eucharistic prayer: `silent = [[paragraph, "b"|"a", key], ...]` (eucharistic-prayers.toml).
    A block (make = sil_hu / sil_bi) stands before / after the paragraph; everything that falls into the same gap
    (after one paragraph, before the next) is ONE block, in the order listed (after-items first)."""
    gaps = {}
    for i, w, key in ep.get('silent', []):
        gaps.setdefault(i if w == 'b' else i + 1, []).append((w != 'a', key))
    out = []
    for g in range(len(blocks) + 1):
        keys = [k for _, k in sorted(gaps.get(g, []), key=lambda x: x[0])]
        blk = make(keys) if keys else ''
        if g < len(blocks):
            out.append(blk + blocks[g])
        elif blk:
            out[-1] += blk
    return out


def with_dead(ep, blocks, dead, chooser_html):
    """blocks: one HTML block per paragraph of the prayer; puts the buttons and the dead variant at the
    place where the text changes (just before it)."""
    i = ep['dead_at']
    normal = blocks[i] if ep['dead_replace'] else ''
    blocks[i:i + 1 if ep['dead_replace'] else i] = [chooser_html + variants('dead', [('normal', normal), ('dead', dead)], 'normal')]
    return blocks


def ep_data(k, com=None):
    """Eucharistic prayer k; with `com`, its proper "Communicantes" (`[k.communicantes.<com>]`) put in."""
    ep = EPS[k]
    if not com or com not in ep.get('communicantes', {}):
        return ep
    c = ep['communicantes'][com]
    start = '<p>A szentek közösségében'
    i = ep['html'].index(start)
    j = ep['html'].index(c['until'], i) + len(c['until'])
    n = next(n for n, t in enumerate(ep['la']) if t.startswith('Communicántes'))
    la = list(ep['la'])
    la[n] = c['la'] + la[n][la[n].index(c['la_until']) + len(c['la_until']):]
    return {**ep, 'html': ep['html'][:i] + '<p>' + c['text'] + ep['html'][j:], 'la': la}


def ep_html(k, com=None):
    """The Hungarian text of Eucharistic prayer k (jump marks; the dead variant where it has one)."""
    ep = ep_data(k, com)
    h = mark_ep_html(ep['html'])
    if 'dead_at' not in ep and 'silent' not in ep:
        return h
    blocks = ep_silent(ep, re.findall(r'<p[ >].*?</p>', h, re.S), sil_hu)
    if 'dead_at' not in ep:
        return '\n'.join(blocks)
    dead = p(esc(ep['dead_rubric']), 'rub') + p(esc(ep['dead_text']))
    return '\n'.join(with_dead(ep, blocks, dead, dead_chooser(k)))


# ---------- Greeting: three forms in a dropdown, "Az Úr legyen veletek" first (the default) ----------

def greeting_hu():
    forms = ORDO['greeting_forms']
    return ORDO['greeting'] + chooser('greet', 'Köszöntés', [(f['key'], f['label'], f['html']) for f in forms], forms[0]['key'])


def greeting_la():
    forms = ORDO_LA['greeting_forms']
    return (mark_first(ORDO_LA['greeting'], 'Köszöntés', 'Salutatio') +
            la_chooser('greet', 'Salutatio · Köszöntés', [(f['key'], f['label']) for f in forms], forms[0]['key']) +
            variants('greet', [(f['key'], f['html']) for f in forms], forms[0]['key']))


# ---------- Penitential act: three forms (dots), the Confiteor first (the default) ----------
# The Kyrie after it is a second block of the same group ("pen"): shown with forms 1 and 2, empty with form 3
# (whose invocations are the Kyrie).

def _kyrie_variants(forms, kyrie):
    return variants('pen', [(f['key'], kyrie if f.get('kyrie', True) else '') for f in forms], forms[0]['key'])


def penitential_hu():
    forms = ORDO['penitential_forms']
    return (ORDO['penitential'] + chooser('pen', 'Bűnbánati cselekmény', [(f['key'], f['label'], f['html']) for f in forms], forms[0]['key'])
            + _kyrie_variants(forms, ORDO['kyrie']))


def penitential_la():
    forms = ORDO_LA['penitential_forms']
    hu = ORDO['penitential_forms']                      # which forms are followed by the Kyrie
    keyed = [dict(f, kyrie=next(h for h in hu if h['key'] == f['key'])['kyrie']) for f in forms]
    return (ORDO_LA['penitential'] + la_chooser('pen', 'Actus paenitentialis · Bűnbánati cselekmény', [(f['key'], f['label']) for f in forms], forms[0]['key'])
            + variants('pen', [(f['key'], f['html']) for f in forms], forms[0]['key'])
            + _kyrie_variants(keyed, ORDO_LA['kyrie']))


# ---------- Creed: the Nicene–Constantinopolitan (default) or the Apostles' (dropdown "Hitvallás") ----------

CREEDS = [('nicea', 'Niceai–konstantinápolyi hitvallás', 'Symbolum Nicænum-Constantinopolitanum'),
          ('apostoli', 'Apostoli hitvallás', 'Symbolum Apostolorum')]


def split_head(h):
    """The library text starts with its heading(s); the rest is the body."""
    m = re.match(r'\s*((?:<h3[^>]*>.*?</h3>)+)(.*)', h, re.S)
    return m.group(1), m.group(2)


def creed_hu(hidden=False):
    head, body = split_head(ORDO['creed'])
    bodies = {'nicea': body, 'apostoli': ORDO['creed_apostles']}
    rest = chooser('creed', 'Hitvallás', [(k, lab, bodies[k]) for k, lab, _ in CREEDS], 'nicea')
    return hide_after(head, rest, False, 'Hitvallás') if hidden else head + rest


def creed_la(hidden=False):
    head, body = split_head(ORDO_LA['creed'])
    bodies = {'nicea': body, 'apostoli': ORDO_LA['creed_apostles']}
    rest = (la_chooser('creed', 'Symbolum · Hitvallás', [(k, la) for k, _, la in CREEDS], 'nicea') +
            variants('creed', [(k, bodies[k]) for k, _, _ in CREEDS], 'nicea'))
    return hide_after(head, rest, True, 'Hitvallás') if hidden else head + rest


def mark_first(h, hu, la):
    """Jump mark on the first paragraph of a fixed part that has no heading of its own."""
    return re.sub(r'<p(?=[ >])', f'<p data-toc="{hu}" data-toc-la="{la}"', h, count=1)


# ---------- preface / Eucharistic prayer choosers ----------

def chooser(group, label, items, default):
    return (picker(group, f'sel-{group}', label, [(k, lab) for k, lab, _ in items], default)
            + variants(group, [(k, body) for k, _, body in items], default))


def la_chooser(group, label, items, default):
    """The same choice inside the Latin section (kept in step with the Hungarian one)."""
    return picker(group, f'sel-{group}-la', label, items, default, la=True)


def variants(group, items, default):
    """Blocks shown one at a time; the dropdown of the same group (Hungarian part) drives both languages."""
    var = '\n'.join(f'<div class="variant" data-opt="{k}"{"" if k == default else " hidden"}>\n{body}\n</div>' for k, body in items)
    return f'<div class="variants" data-group="{group}" data-default="{default}">\n{var}\n</div>'


def preface_body(k, names):
    pr = PREFACES[k]
    return (p(esc(pr['sub']), 'sub') + '\n' if pr.get('sub') else '') + paras(subst(pr['text'], names[0], k, 'names'))


def bi_preface(k, names):
    pr = PREFACES[k]
    la = subst(pr['la'], names[1], k, 'la_names') if pr.get('la') else ''
    return (bi_h3(esc(pr.get('la_label', '')), esc(pr['label'])) + ORDO_LA['preface_dialogue'] +
            noted(bi_paras(la, subst(pr['text'], names[0], k, 'names')), NO_LATIN))


def bi_ep(k, com=None):
    ep = ep_data(k, com)
    hu = re.findall(r'<p(?: class="([^"]*)")?>(.*?)</p>', ep['html'], re.S)
    la = iter(ep.get('la', []))
    marks = ep_marks(hu)
    rows = []
    for i, (cls, body) in enumerate(hu):
        if cls == 'rub':
            rows.append(f'<p class="bi-full rub">{body}</p>')
        else:
            row = bi(esc(next(la, '')), body, cls or '')
            rows.append(row.replace('<p class="bi-r', '<p' + toc_attr(marks.get(i)) + ' class="bi-r', 1))
    head = bi_h3(esc(ep.get('la_label', '')), esc(ep['label']))
    rows = ep_silent(ep, rows, sil_bi)
    if 'dead_at' in ep:
        dead = f'<p class="bi-full rub">{esc(ep["dead_rubric"])}</p>' + bi(esc(ep['dead_la']), esc(ep['dead_text']))
        rows = with_dead(ep, rows, dead, dead_chooser(k, la=True))
    return head + noted(''.join(rows), NO_LATIN)


# ---------- one Mass ----------

def build_mass(path):
    m = load(path)
    d = Date.fromisoformat(m['date'])
    if path.stem != m['date']:
        raise BuildError(f'{path.name}: file name must be the date ({m["date"]})')
    html_out = render(m)
    return {
        'date': m['date'],
        'dateLabel': f'{d.year}. {MONTHS[d.month - 1]} {d.day}. · {DAYS[d.weekday()]}',
        'title': m['title'],
        'rank': m.get('rank', ''),
        'meta': [m.get('day', ''), m.get('mass_type', '')],
        'html': html_out,
    }, html_out.count(NO_LATIN)


# ---------- the Order of Mass alone (shown when a day has no Mass yet) ----------

ORDINARY = {'eucharistic_prayer': 2, 'prefaces': ['ep2']}
PROPER = '(A napi szöveg a misekönyvből.)'
PROPER_LA = '(Textus proprius diei e Missali.)'
READING = '(A napi olvasmány a lekcionáriumból.)'
READING_LA = '(Lectio diei e Lectionario.)'


def proper_slot(m, slot, names):
    """The day's options for a slot, or a placeholder when the Order of Mass is shown alone."""
    if slot in m:
        return opts_of(m[slot], slot, names)
    return [{'text': '', 'la': '', 'placeholder': True}]


def build_ordinary():
    return {'html': render(ORDINARY)}


def build_cycle(first=Date(2026, 10, 1), last=Date(2029, 12, 31)):
    """src/cycle/<key>.json (tools/fetch_readings.py) -> app/data/cycle/<key>.json, and
    app/data/days.json: for every date, the liturgical day's name and the key of its readings.
    The app puts them into the Order of Mass on days without a Mass file."""
    out = APP / 'data' / 'cycle'
    out.mkdir(parents=True, exist_ok=True)
    have, written = {}, set()
    for path in sorted((SRC / 'cycle').glob('*.json')):
        r = json.loads(path.read_text(encoding='utf-8'))
        hu = [word(r)]
        # No Latin lectionary text for these days yet: the Hungarian column only, the Latin one blank with a note.
        (out / f'{path.stem}.json').write_text(json.dumps({'html': '\n'.join(hu), 'la_html': bi_word(r)},
                                                          ensure_ascii=False), encoding='utf-8')
        have[path.stem] = r
        written.add(f'{path.stem}.json')
    for stale in out.glob('*.json'):
        if stale.name not in written:
            stale.unlink()
    days, found, d = {}, 0, first
    while d <= last:
        k, lab = litcal.key(d), litcal.label(d)
        fix = have.get(f'fix-{d.month:02d}-{d.day:02d}')
        if fix and not k.startswith('fix-') and (fix.get('rank') == 'FÜ' or (fix.get('rank') == 'Ü' and d.weekday() != 6)):
            k, lab = f'fix-{d.month:02d}-{d.day:02d}', re.sub(r'\s*[–-]\s*F?Ü\s*$', '', fix['day'])
        if k.startswith('fix-') and k in have and lab.startswith('Karácsonyi idő'):
            lab = re.sub(r'\s*[–-]\s*F?Ü\s*$', '', ' '.join(have[k]['day'].split()))
        days[d.isoformat()] = [lab, k if k in have else '']
        found += k in have
        d += timedelta(days=1)
    (APP / 'data' / 'days.json').write_text(json.dumps(days, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(f'{len(written)} liturgical days of readings; {found} of {len(days)} dates covered ({first} - {last})')


def render(m):
    """HTML of a Mass. Without propers (ORDINARY) the day's texts are replaced by rubric placeholders."""
    names = (m.get('names', []), m.get('la_names', []))
    ep = str(m.get('eucharistic_prayer', 2))
    prefs = m.get('prefaces', [])
    if not prefs:
        raise BuildError('no prefaces')
    com = m.get('communicantes')
    if com and not any(com in v.get('communicantes', {}) for v in EPS.values()):
        raise BuildError(f'unknown communicantes {com!r}')
    pref_keys = prefs + [k for k in ALWAYS_PREFACES if k not in prefs]
    for k in pref_keys:
        if k not in PREFACES:
            raise BuildError(f'unknown preface {k!r}')
    for flag in ('gloria', 'creed'):
        if m.get(flag) and flag not in ORDO:
            raise BuildError(f'{flag} = true, but src/library/ordo.toml has no {flag} yet')
    o = {s: proper_slot(m, s, names) for s in ('entrance', 'collect', 'offertory', 'communion', 'postcommunion')}

    h = []
    h.append('<section id="r1"><h2 class="part">Bevezető szertartás</h2>')
    h.append('<h3>Bevezető ének</h3>' + options(o['entrance'], antiphon, 'alt-entrance'))
    h += [greeting_hu(), penitential_hu()]
    if 'gloria' in ORDO:
        h.append(ORDO['gloria'] if m.get('gloria') else hidden_gloria(ORDO['gloria'], False))
    h.append('<h3>Könyörgés</h3>' + options(o['collect'], prayer(True), 'alt-collect'))
    h.append('</section>')

    h.append('<section id="r2"><h2 class="part">Az Ige liturgiája</h2>')
    sets = m.get('readings') or ([m] if 'reading1' in m else [])
    if sets:
        h.append(options(sets, word, 'lect', 'Olvasmányok'))
    else:
        h.append('<div class="day-readings">' + placeholder_readings() + '</div>')
    h.append('<h3>Homília</h3>')
    h.append(creed_hu(hidden=not m.get('creed')))
    if 'faithful' in m:
        fs = faithful_sets(m['faithful'])
        h.append('<h3>Egyetemes könyörgések</h3>' + options(fs, faithful, 'alt-faithful', 'Egyetemes könyörgések'))
    else:
        h.append('<h3>Egyetemes könyörgések</h3>' + p('(A napi egyetemes könyörgések.)', 'rub'))
    h.append('</section>')

    h.append('<section id="r3"><h2 class="part">Az Eucharisztia liturgiája</h2>')
    h.append(ORDO['gifts'])
    h.append('<h3>Felajánló könyörgés</h3>' + options(o['offertory'], prayer(False), 'alt-offertory'))
    h.append('<h3>Prefáció</h3>' + ORDO['preface_dialogue'])
    h.append(chooser('pref', 'Prefáció', [(k, PREFACES[k]['label'], preface_body(k, names)) for k in pref_keys], pref_keys[0]))
    h.append(ORDO['sanctus'])
    h.append('<h3>Eucharisztikus ima</h3>')
    h.append(chooser('ep', 'Eucharisztikus ima', [(k, v['label'], ep_html(k, com)) for k, v in EPS.items()], ep))
    h.append('</section>')

    h.append('<section id="r4"><h2 class="part">A szentáldozás szertartása</h2>')
    h.append(ORDO['communion_rite'])
    h.append('<h3>Áldozási ének</h3>' + options(o['communion'], antiphon, 'alt-communion'))
    h.append(sil_hu('purification'))
    h.append('<h3>Áldozás utáni könyörgés</h3>' + options(o['postcommunion'], prayer(True), 'alt-postcommunion'))
    h.append('</section>')
    h.append('<section id="r5"><h2 class="part">Befejező szertartás</h2>\n' +
             mark_first(ORDO['concluding'], 'Áldás és elbocsátás', 'Benedictio et dimissio') + '\n</section>')

    # Latin–Hungarian section (always)
    g = ['<p class="bi-l bi-lab">Latine</p><p class="bi-r bi-lab">Magyarul</p>',
         bi_h2('Ritus initiales · Bevezető szertartás'),
         bi_antiphon('Antiphona ad introitum', 'Bevezető ének', o['entrance'], 'alt-entrance'),
         greeting_la(), penitential_la()]
    if 'gloria' in ORDO_LA:
        g.append(ORDO_LA['gloria'] if m.get('gloria') else hidden_gloria(ORDO_LA['gloria'], True))
    g.append(bi_prayer('Collecta', 'Könyörgés', o['collect'], True, 'alt-collect'))
    g.append(bi_h2('Liturgia verbi · Az Ige liturgiája'))
    if len(sets) == 1:
        g.append(bi_word(sets[0]))
    elif sets:   # follows the readings buttons of the Hungarian part
        g.append(alt_select('lect', sets, la=True, label='Lectiones · Olvasmányok') +
                 variants('lect', [(str(i), bi_word(r)) for i, r in enumerate(sets)], '0'))
    else:
        g.append('<div class="day-readings-la">' + bi_placeholder_readings() + '</div>')
    g.append(creed_la(hidden=not m.get('creed')))
    if 'faithful' in m:
        fs = faithful_sets(m['faithful'])
        g.append(bi_h3('Oratio universalis', 'Egyetemes könyörgések') + bi_options('alt-faithful', fs, bi_faithful))
    else:
        g.append(bi_h3('Oratio universalis', 'Egyetemes könyörgések') + noted(bi('', '(A napi egyetemes könyörgések.)', 'rub'), LA_NONE))
    g.append(bi_h2('Liturgia eucharistica · Az Eucharisztia liturgiája'))
    g.append(ORDO_LA['gifts'])
    g.append(bi_prayer('Super oblata', 'Felajánló könyörgés', o['offertory'], False, 'alt-offertory'))
    g.append(la_chooser('pref', 'Praefatio · Prefáció', [(k, PREFACES[k].get('la_label') or PREFACES[k]['label']) for k in pref_keys], pref_keys[0]))
    g.append(variants('pref', [(k, bi_preface(k, names)) for k in pref_keys], pref_keys[0]))
    g.append(ORDO_LA['sanctus'])
    g.append(la_chooser('ep', 'Prex eucharistica · Eucharisztikus ima', [(k, v.get('la_label') or v['label']) for k, v in EPS.items()], ep))
    g.append(variants('ep', [(k, bi_ep(k, com)) for k in EPS], ep))
    g.append(bi_h2('Ritus communionis · A szentáldozás szertartása'))
    g.append(ORDO_LA['communion_rite'])
    g.append(bi_antiphon('Antiphona ad communionem', 'Áldozási ének', o['communion'], 'alt-communion'))
    g.append(sil_bi('purification'))
    g.append(bi_prayer('Post communionem', 'Áldozás utáni könyörgés', o['postcommunion'], True, 'alt-postcommunion'))
    g.append(bi_h2('Ritus conclusionis · Befejező szertartás'))
    g.append(mark_first(ORDO_LA['concluding'], 'Áldás és elbocsátás', 'Benedictio et dimissio'))
    back = '<p class="jump"><a class="btn" href="#top">↑ Vissza a magyar szöveghez</a></p>'
    h.append(f'<section id="latin" class="bilingual"><h2 class="part">Latin–magyar szöveg</h2>{back}'
             f'<div class="bi-grid">{"".join(g)}</div>{back}</section>')
    return merge_sil('\n'.join(h))


def main():
    out = APP / 'data' / 'masses'
    out.mkdir(parents=True, exist_ok=True)
    cal, errors, written = [], [], set()
    for path in sorted((SRC / 'masses').glob('*.toml')):
        try:
            mass, missing = build_mass(path)
        except (BuildError, KeyError) as e:
            errors.append(f'{path.name}: {e!r}')
            continue
        if missing:
            print(f'  {path.name}: {missing} Latin text(s) missing')
        (out / f'{mass["date"]}.json').write_text(json.dumps(mass, ensure_ascii=False), encoding='utf-8')
        written.add(f'{mass["date"]}.json')
        cal.append({'date': mass['date'], 'title': mass['title']})
    if errors:
        sys.exit('Build failed:\n  ' + '\n  '.join(errors))
    for stale in out.glob('*.json'):
        if stale.name not in written:
            stale.unlink()
    (APP / 'data' / 'ordinary.json').write_text(json.dumps(build_ordinary(), ensure_ascii=False), encoding='utf-8')
    build_cycle()
    (APP / 'data' / 'calendar.json').write_text(json.dumps({'masses': cal}, ensure_ascii=False, indent=1), encoding='utf-8')

    # Build stamp: a hash of every published file. It becomes the service-worker cache name (so installed
    # apps drop their old copy), the <meta name="build"> of index.html (the version the page runs) and
    # app/version.json (the version on the server). The page compares the two and reloads when they differ.
    stamp_re = re.compile(r'<meta name="build" content="[^"]*">')
    digest = hashlib.sha256()
    for f in sorted(APP.rglob('*')):
        if f.is_file() and f.name not in ('sw.js', 'version.json'):
            data = f.read_bytes()
            if f.name == 'index.html':
                data = stamp_re.sub('', data.decode('utf-8')).encode('utf-8')
            digest.update(f.relative_to(APP).as_posix().encode() + data)
    build = digest.hexdigest()[:10]
    index = APP / 'index.html'
    page = index.read_text(encoding='utf-8')
    if not stamp_re.search(page):
        sys.exit('Build failed: app/index.html has no <meta name="build" content="...">')
    index.write_text(stamp_re.sub(f'<meta name="build" content="{build}">', page), encoding='utf-8')
    (APP / 'version.json').write_text(json.dumps({'build': build}) + '\n', encoding='utf-8')
    sw = APP / 'sw.js'
    sw.write_text(re.sub(r"const CACHE = '[^']*';", f"const CACHE = 'szentmise-{build}';",
                         sw.read_text(encoding='utf-8')), encoding='utf-8')
    print(f'{len(cal)} masses: ' + ', '.join(c['date'] for c in cal))


if __name__ == '__main__':
    main()
