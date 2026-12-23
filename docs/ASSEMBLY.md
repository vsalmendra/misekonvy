# How a Mass is assembled

This is the growing rulebook for turning a calendar day into a Mass text. Each day's own
recipe is in `src/masses/<date>.md`. Whenever a recipe repeats a pattern, move the pattern here,
so that masses can later be generated in bulk.

## The pieces

A Mass is put together from four kinds of text:

| Kind | Where it lives | Changes |
|---|---|---|
| **Fixed parts** (Order of Mass): greeting, penitential act, Kyrie, (Gloria), (Creed), preparation of the gifts, preface dialogue, Sanctus, communion rite, concluding rite | `src/library/ordo.toml`, Latin–Hungarian pairs in `src/library/ordo-latin.toml` | never (new Hungarian missal wording) |
| **Eucharistic prayers** I–IV | `src/library/eucharistic-prayers.toml` | never; the day only picks the default |
| **Prefaces** | `src/library/prefaces.toml` | the day picks the suggested ones |
| **Propers**: entrance antiphon, collect, readings, psalm, alleluia, gospel, prayer of the faithful, prayer over the offerings, communion antiphon, prayer after communion | `src/masses/<date>.toml`, or a reference into `src/library/commons/*.toml` | every day |

The build (`python3 tools/build.py`) merges them into `app/data/masses/<date>.json` and lists
every date in `app/data/calendar.json`. The app shows only those dates in its date picker.

## Mass file (`src/masses/<date>.toml`)

```toml
date = "2026-10-21"                    # file name must be the same date
title = "Boldog IV. Károly király"
day = "29. évközi hét szerdája · választható emléknap"
rank = "fehér színben"                  # liturgical colour line under the title
gloria = false                         # Sundays, solemnities, feasts: true
creed = false                          # Sundays, solemnities: true
eucharistic_prayer = 3                 # default in the dropdown (1-4)
prefaces = ["szentek-1", "szentek-2"]  # suggested, first is the default; ep2 and ep4 are always added after them
names = [["Szent N.-t", "Boldog Károlyt"], ["Szent N.", "Boldog Károly"]]  # "N." in Hungarian texts (commons, prefaces); longest first
la_names = [["beatum N.", "beatum Ioannem Paulum"], ["sancti N.", "sancti Ioánnis Pauli"]]  # the same in Latin, by case
mass_type = "Szentek általános miséje (1) · saját könyörgéssel"  # shown under the title: which Mass is used

entrance = "@szentek-altalanos/1"      # reference: common file / formula (key = the slot name)

[[collect]]                            # alternatives -> buttons "Saját | Közös", first selected
label = "Saját"
hu_only = true                         # no Latin equivalent: Latin column blank, note "Nincs latin megfelelője."
text = '''...'''
[[collect]]
label = "Közös"
ref = "@szentek-altalanos/1"
```

Text slots (`entrance`, `collect`, `offertory`, `communion`, `postcommunion`) take one of:

- a table `{ text = '''...''', cite = "...", source = "..." }`;
- a reference `"@<commons file>/<formula>"`, optionally `":<key>"` for another key of the formula;
- a **list** of the above (or `[[slot]]` tables, `ref` + `label`): alternatives for the same slot.
  The app shows them as a row of buttons, the first one selected. Used for prayers only (see rules);
  antiphons never get alternatives.

Readings with alternatives (e.g. feast or weekday): `[[readings]]` tables, each with `label` and
its own `reading1`, `psalm`, (`reading2`), `alleluia`, `gospel` subtables; buttons, first selected;
the Latin section follows the choice. A missing Hungarian text shows a placeholder (`NO_HU`).
Feasts (Ü): Gloria (`gloria = true`). On a feast on a weekday, offer the feast's readings first and
the weekday's second.

Every text can carry its Latin: `la` (same line/paragraph layout as `text`), `la_cite`; readings
`la_sub` + `la`, gospel `la_book` ("Lucam") + `la`, psalm `la_response` + `la_verses`, alleluia `la`.
Commons use `<key>_la`. Prefaces have `la_label` + `la`; Eucharistic prayers `la_label` + `la`
(one entry per Hungarian paragraph, rubrics skipped).

Plain-text conventions: prayers and antiphons are one line per verse line; readings, prefaces
and gospels are paragraphs separated by a blank line. The build adds "Könyörögjünk!", "Ámen.",
the reading acclamations, the gospel dialogue, the psalm response after every strophe and the
numbering of the petitions.

The build refuses to run if a text still contains an unreplaced `N.` (except the optional
petition for a deceased person, which is marked with a rubric). It prints how many Latin texts are
still missing; the page leaves the Latin column blank there, with a short note "Latinul még nincs
feltöltve." beside the first line of the text.

## The page

- Days without a Mass file show the Order of Mass alone (`ORDINARY` in `tools/build.py`): the day's
  prayers as rubric placeholders, prefaces of EP II (default) and EP IV, EP II default, and the
  readings of the **liturgical day** (`tools/litcal.py` → `src/cycle/<key>.json`, fetched from
  igenaptár; long forms kept, singing aids stripped; no Latin yet — in the Latin section the Hungarian
  column has them and the Latin column is blank with a note). Fixed-date feasts/solemnities (igenaptár "– Ü"/"– FÜ") are stored as `fix-MM-DD` and
  override the seasonal day (an Ü not on a Sunday). When a day gets a Mass file, its own readings are
  used; `src/cycle/<key>.json` is a good start for them.

- Header: date, title, colour, then the day ("29. évközi hét szerdája · választható emléknap") and
  **which Mass is used** (`mass_type`: proper / common (formula) / votive …). The Eucharistic prayer
  and the readings are **not** listed in the header.
- The **Latin–Hungarian section is always there**. Its preface, Eucharistic prayer, readings and the
  alternatives of each prayer (buttons) follow the choice made in the Hungarian part.
- **Text without a Latin equivalent** (prayer of the faithful; a Hungarian-only proper, marked
  `hu_only = true`): the Hungarian column has the text, the Latin column stays blank with a discreet
  note "Nincs latin megfelelője." (`latin_note = "…"` replaces the note's wording).
- **Jump list** (menu → "A mise részei", buttons "Magyar | Latin–magyar"): built from the page — parts (h2), headings (h3),
  and marked points inside long texts (`data-toc`: Köszöntés; in the Eucharistic prayer the
  consecration, "Hitünk titka", the doxology; Áldás és elbocsátás). Only structural names, nothing
  of the day (user, 2026-10-29): no citations, the preface / EP listed as "Prefáció" / "Eucharisztikus
  ima". A new heading in a text appears there by itself.

## Rules found so far

**Calendar and readings**
- Source of the day, readings and prayer of the faithful: igenaptar.katolikus.hu
  (`/nap/index.php?holnap=YYYY-MM-DD`; the month page `/` lists ranks and optional memorials).
- Weekdays, memorials and votive masses use the **ferial (continuous) readings** of the day,
  not the proper readings of the saint, unless the user asks otherwise.
- igenaptár labels Pauline readings "Szentlecke"; keep its label: it is the first word of the
  **title the reader announces** ("Szentlecke Szent Pál apostolnak a filippiekhez írt leveléből."),
  shown in black small capitals just above the text. The heading names only the place: "Olvasmány"
  (one reading), "Olvasmány" / "Szentlecke" (two; user, 2026-12-14). The lectionary's summary sentence
  (`summary`) comes between the heading and the title, in red italics (user, 2026-10-30).
- **Prayer of the faithful: from the lectionary, not from igenaptár.** The weekday lectionary has
  different sets for even and odd years, and igenaptár does not always pick the right one.
  (Source still to be found online — www.liturgia.hu? Until then igenaptár's text is used and the
  day's recipe says so.) Drop "Pap:/Lektor:/Hívek:", write the response in full, keep the optional
  petition for a deceased person with its rubric.
  Several sets: write `[[faithful]]` once per set (with `label`); they become a dropdown of the sets (user, 2026-12-12; first = default).
  **Saved sets:** `src/library/faithful.toml` holds igenaptár's numbered sets for the saints' categories
  (apostles, angels, martyrs, popes/pastors, doctors, missionaries, holy men, holy women, …) and for feasts
  (saved 2026-11-24; sets 1, 2, 11, 17, 22, 28, 35 were not on igenaptár in 2026-06 … 2027-11). Use one with
  `[[faithful]]` + `ref = "@faithful/<key>"` (+ `label`); the day's own set stays first/default unless asked.
  **Advent weekdays (user, 2026-12-07):** the Advent weekday sets are the missal's "Advent köznapjaira I–IV"
  (`advent-koznap-1..4`, from the user's photos of pp. 645-648) — NOT igenaptár's day-specific weekday set and not the
  Sunday sets; offer I–IV in the dropdown (the pope in I: "Leó pápánk"). The Advent Sunday sets are `advent-1-vas`…`advent-4-vas`.
  **Standing rule (user, 2026-11-27): whenever a prayer-of-the-faithful set is related to the saint or the
  celebration of the day (category set such as martyrs/apostles/popes/holy men or women, a feast's own set, the
  Marian set on a Mary Mass …), include it as an option (dot) next to the day's set — without being asked.** Look it
  up in `src/library/faithful.toml`; if the library lacks it, look on igenaptár (numbered sets, see above) and save it.

**Gloria, Creed**
- Sundays: Gloria + Creed. Solemnities: both. Feasts: Gloria only.
- Weekdays, memorials, votive masses: neither. (Gloria and Creed are not in `ordo.toml` yet; add
  them before the first Sunday.)

**Saints and blesseds (memorials)**
- Proper collect if the saint/blessed has one (Hungarian proper or the national calendar);
  everything else from the common.
- **From a common, always take the first formula** (e.g. "Szentek általános miséi" 1). Do not offer
  several formulas.
- **Alternatives (user, 2026-11-08): include ALL** the options the missal / igenaptár gives for a prayer
  or antiphon ("Vagy:", two communion antiphons …), as a list (`[[slot]]`), the first as printed first
  (= the default). Without `label` the app shows "1. változat", "2. változat". (Earlier days took only
  the first.) A common's `<slot>_b` is NOT added by itself (it may be for bishops, abbots …): list it
  explicitly (`"@common/N:collect_b"`) when it is a real alternative.
- **Collect with an official proper: two options** — "Saját" (first) and "Közös" (the common's),
  for celebration missals without the proper. Look for it in the CDW decrees on vatican.va (Latin)
  and in Vatican News Hungarian. If the proper is not official or its wording is uncertain
  (Boldog IV. Károly, 2026-10-21: the user removed it), use only the common's and record the proper
  in the day's recipe.
- Prefaces: the saints' prefaces (I, II), or a proper one (martyrs, pastors, virgins…) if suggested.
- Replace "N." with the name in the case the sentence needs ("Szent N.-t" → "Boldog Károlyt").
- Drop "(H. i. alleluja)" outside Eastertime.

**Commons available** (`src/library/commons/`): `szentek-altalanos` (Szentek általános miséi 1-6;
Latin only for 1), `lelkipasztorok` (`papak-puspokok-1`: collect for popes, `collect_b` for
bishops). Pastors (popes, bishops, priests) → Lelkipásztorok miséi, preface `lelkipasztorok`.
Martyrs → Vértanúk miséi (`vertanuk.toml`: so far `egy-vertanu-1`: B. one martyr, formula 1), preface
`vertanuk` (Praefatio I de sanctis Martyribus).
`elhunytak` (Megemlékező gyászmisék több vagy minden elhunytért: `tobb-c`, `tobb-d`, `tobb-e`;
`collect_b` / `postcommunion_b` = the "Vagy:"; Latin for all).

**Masses for the dead** — allowed on ferial weekdays. Propers from the missal's "Gyászmisék"
(several or all dead: formula C first); colour violet; prefaces of the dead I–V (`megholtak-1`…`-5`),
I by default; readings ferial unless the user asks for the lectionary for the dead. The names
("N.-nek és N.-nek", Latin "(N. et N.)") are optional: for all the dead drop them with `names` /
`la_names`, for named dead put the names in.

**Votive masses** — propers from the votive Mass's own first formula (e.g. "A"), not from a feast
the rubric also allows (user, 2026-10-28: Eucharist votive → formula A, not Úrnapja); readings ferial.

**Choices in the app** — every set of alternatives (greeting, prayers, antiphons, readings, preface,
Eucharistic prayer, Creed, the text for a deceased person) has its first option selected, and the
same control in the Latin section; both stay in step. The preface, the Eucharistic prayer and the prayer-of-the-faithful set (2026-12-12) are
dropdowns; every other choice is a row of small dot buttons (no text) above the text, one per alternative
(user, 2026-11-11; the earlier sideways swipe was removed). The greeting offers the three
forms, "Az Úr legyen veletek / Dóminus vobíscum" first (user, 2026-11-08). The "Elhunytért" buttons
stand just before the text that changes.

**Penitential act** — every Mass offers the three forms of the new missal (A mise rendje 4-6) as dots:
the Confiteor (default), "Könyörülj rajtunk, Urunk…" and the invocations "Jézus Krisztus, téged elküldött
az Atya…" (`penitential_forms` in `ordo.toml` / `ordo-latin.toml`; user, 2026-11-14). The Kyrie that follows
is a second block of the same group; it is hidden with the third form, whose invocations are the Kyrie.

**Silent parts** — gestures and the priest's quiet prayers are in the text, smaller and fainter, but
**hidden**: in their place a centred, slightly wide, button-like control in a very soft red (two chevrons, up
over down, like "<>" turned upright) opens them (user, 2026-11-15/16). Hidden parts that follow each other
with nothing between them are merged into ONE block with one button (`merge_sil` in `build.py`). They are defined once in `ordo-latin.toml` under `[silent.<key>]` (`rubric` /
`rubric_la` = the instruction, `text` / `la` = the words, `text_b` / `la_b` = the "Vagy / Vel:"); the
fixed parts carry `<!--sil:<key>-->` markers (penitential act silence, water and wine, "Alázatos lélekkel",
handwashing, fraction, before and at communion, purification) and `build.py` adds the Gospel ones and the
silence after "Könyörögjünk!" (`sil_hu` / `sil_bi`). Sources: new missal, A mise rendje (Szentmise néppel
4, 14, 16, 23-28, 129-137, 139); Latin MR 2002, Ordo Missae. The gestures inside the four Eucharistic prayers (hands, sign of the cross over the gifts, taking and showing the
host and chalice, bows, genuflections, the doxology) are hidden the same way (2026-11-15): each EP in
`eucharistic-prayers.toml` has `silent = [[paragraph, "b"|"a", key], ...]` (paragraph = 0-based index over the `<p>` of its
html; "b" before, "a" after; items falling into the same gap form ONE block) and the rows are `[silent.ep_*]` in
`ordo-latin.toml` (`rows` = [Hungarian, Latin] pairs; new missal pp. 480-504, MR 2002). A rubric that sits inside a
paragraph is put at the paragraph's start.

**Creed** — where `creed = true`, buttons "Hitvallás" offer the Nicene–Constantinopolitan Creed
(default) and the Apostles' Creed (`creed_apostles` in `ordo.toml` / `ordo-latin.toml`; user, 2026-11-08).

**Eucharistic prayers for a deceased person** — EP II and III carry the missal's text for Masses for
the dead (`dead_at`, `dead_replace`, `dead_rubric`, `dead_text`, `dead_la` in `eucharistic-prayers.toml`:
EP II adds a paragraph, EP III replaces "Elhunyt testvéreinket pedig…"). Every Mass gets an
"Elhunytért" choice just before the text that changes (Hungarian and Latin, in step); the default is the
ordinary text (user, 2026-11-08). EP I and IV have no such text.

**Prefaces** — the dropdown always offers, after the day's suggestions, the own prefaces of
Eucharistic prayers II and IV. Choosing EP IV switches the preface to EP IV's own (it may only be
said with it).

**Wording**
- New Hungarian missal (Pentecost 2023; Romania 29 June 2023). There is no online copy; the
  1991 edition on PPEK (ppek.hu/k335.htm, `Misekonyv_1.pdf`) is the fallback, with the new-missal
  changes listed in `CLAUDE.md`. Mark every text taken from 1991 in its `source`.
- Pope: "Leó pápánk(kal/at/ról)", Latin "Papa nostro Leóne"; bishop still N.
- Strip singing aids: capitals inside words (ATyánk), dashes at line starts, "(Mert)", "(És)",
  "(Most)", "(zengjük:)", "(énekeljük:)", psalm asterisks, tone numbers ("– 2. tónus").
- Lowercase "te" for God inside prayers, as in the missal ("a te országodba").

## Sources

**Only liturgical sources** (missal, lectionary, official liturgical decrees and their published
texts) — never a Bible translation (Nova Vulgata, SZIT/szentiras.hu, Károli …), not even for Latin.
If the liturgical text is not available, show the placeholder and say so (user's rule, 2026-10-28).

| Text | Source |
|---|---|
| Readings, psalm, alleluia, prayer of the faithful | igenaptar.katolikus.hu |
| Commons, prefaces (until the new missal is available) | PPEK 335, Római Misekönyv 1991 |
| Any text the user photographs from the **new Hungarian missal** | the best source: use it as printed (line breaks too); `source` = "Római Misekönyv (új kiadás), … o." |
| Propers that igenaptár also gives (antiphons, prayers) | **igenaptár's wording wins over 1991** where they differ (likely the new missal; user, 2026-10-31); note both in the recipe |
| Proper collects of Hungarian blesseds not in the 1991 missal | parish / Magyar Kurír copies; note both and the differences |
| Latin missal | ordo.pallotyni.pl (Missale Romanum 2008: Ordo, EPs, prefaces, temporal); clerus.org (MR 2002 scans, file names hard to find — the Commune sanctorum not located yet) |
| Latin readings, psalm, alleluia; Latin commons | **Missale Romanum cum lectionibus 1977** (4 vols., archive.org item `MissaleRomanumCumLectionibus1977Vol34`, `*_djvu.txt` OCR: fix OCR errors by hand). Vol. IV: weeks 22-34 + commons. |

**TOML pitfall (hit twice):** in a day's `.toml`, write the one-line slots (`offertory = "@…"`, `communion = …`,
`postcommunion = …`, `entrance = …`) **before** any `[[entrance]]`/`[[collect]]`/`[table]` header; written after
one, they become keys of that table and the slot silently shows "Textus proprius diei e Missali." Check the built
page for that placeholder.

**Gloria and Creed** — with `gloria = false` (`creed = false`) the build still puts the Gloria (Creed) in the page (Hungarian and Latin section): the heading stays,
the text is hidden behind the same discreet button as the silent parts (user, 2026-12-12; `hidden_gloria` in `tools/build.py`).

- **Proper "A szentek közösségében"** (EP I): `communicantes = "<key>"` in the Mass, the text in
  `eucharistic-prayers.toml` (`[1.communicantes.<key>]`); so far only `karacsony-ejjel`. On the octave days use the
  "napot" form (add its key when needed).
