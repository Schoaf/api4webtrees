# Changelog

## Unreleased
**Fix – page "App":** a QR code with a long address (the connect code) was wider than its white box and ran into the
page background – unreadable in a dark theme. The codes now scale to the width of their box.

**Fix – `legalLinks`:** an address with an invisible character beyond ASCII (no-break space, byte order mark, line
separator – typically copied from a word processor) was accepted and led nowhere. Such characters are now removed at
the ends and make the address invalid inside it. Found by the family4webtrees side.

## 1.50.1 – 2026-12-31
**Fix – `legalLinks`:** a signed-in app could be given webtrees' privacy policy with a private tree in its address; the
browser that opens it is not signed in and only got the sign-in page. The address now always uses a public tree, and
the entry is left out when all trees are private. It is also left out as soon as the administrator or a module names a
privacy policy – an app showed two entries for it otherwise.

**Fix – `Calendar`:** on the 29th to 31st, a month or a year without `day` was refused with `invalid-value` when the
month asked for is shorter (no April on the 31st): the missing `day` defaults to today's. `day` is now checked in the
day view only.

## 1.50.0 – 2026-12-30
**Level 70 – legal pages of the website.**
An app has no footer, so the legal notice and the privacy policy of the website could not be reached from it.
`GET Info` now has `legalLinks`: one entry per page with `types` (`imprint`, `privacy`, `terms` …), `title` and `url`,
also without signing in. It comes from three sources: two new, optional fields in the settings of the module, where the
administrator enters the addresses of legal notice and privacy policy (the pages may be outside webtrees, e.g. on the
website of the society); every enabled module that offers a public method `legalLinks()`; and webtrees' own privacy
policy when it is switched on. The format and the idea of modules reporting their pages are Hermann Hartenthaler's
(hartenthaler/hh_legal_notice#177), prompted by Andreas Scharf (Schoaf/webtrees-mobile#11) – a module that follows that
contract is picked up without any change here.

**Level 69 – `POST MediaRotate`:** turns the image of a media object by 90°, 180° or 270° clockwise – for a photo taken the
wrong way round. GEDCOM has no rotation, so the turned image is saved under a new file name and the media object points
to it; the crop of every link to it turns along, so each marked frame stays on the same face. Both go through pending
changes: rejected, the old image and its frames stay (the turned file is then left for “unused media files”, as the
old one is when accepted). A JPEG keeps its EXIF data, with the orientation set upright. Nothing
is turned while a link with a crop can't be changed by the user.

## 1.49.0 – 2026-12-28
**Level 68 – what a source records.**
A field. `GET Source` has `data`: the section `1 DATA` of the source record – per `2 EVEN` line the kinds of events
(`types`, tag and label), the period (`date`) and the place (`place`), the responsible agency (`agency`) and the notes
under `DATA` (`notes`, read only). For a parish register: which entries, which years, which parish, which office.
Until now the section was kept when a source was saved, but not shown.
Writing. `POST Source` takes the same field: `events` replaces the `EVEN` lines, `agency` the `AGNC` line; what is not
sent stays, and `1 DATA` goes when nothing is left under it. Notes and unknown lines under `DATA` are kept, and so are
the lines under a place (`_GOV`, `_LOC` …) as long as that place is still in the list.

## 1.48.0 – 2026-12-27
**Level 67 – media objects on an event.**
A field. Every event of an individual or a family has `media`: the media objects linked to the event itself
(`2 OBJE @M1@` under `1 BIRT`, `1 MARR` …), as other programs write them and webtrees shows them at the event. Until now
only the media objects of the record and of a citation came out. One entry per file, built like the media of a
citation; what the viewer may not see is left out.
Writing. `POST Media` with `factId` puts an uploaded file or an existing media object (`media`) on that event instead
of the record, `POST UnlinkMedia` with `factId` removes it there. Both answer the new `factId` of the event. Changing
an event with `POST Fact` keeps its media objects, as before.
Tested with webtrees 2.2.8 (SQLite and MariaDB); 2.2.8 or later is recommended, it closes security issues in webtrees.

## 1.47.1 – 2026-12-26
**Fixes, no new level.**
Fact details: a continuation line directly under a fact (`1 NOTE text` followed by `2 CONT …`) belongs to the value, which
already contains it, and no longer comes back as a separate detail labelled `INDI:NOTE:CONT`.
Associates: a RELA written by other programs with spaces, hyphens or capitals (`Registry officer`, `CIVIL-REGISTRAR`) is
matched to the webtrees value and gets its translated label and role, as webtrees does for `registry_officer`.

## 1.47.0 – 2026-12-15
**Level 66 – shared notes can be written, sources and repositories merged, a record replaced as GEDCOM text.**
Two routes. `POST Note` creates a shared note or changes its text. `POST Gedcom` replaces the GEDCOM text of a whole
record, the counterpart of `GET Gedcom`: for the same users (administrators of the site, editors when the tree shows
raw GEDCOM), first line unchanged, facts the user cannot see are kept, `hidden-links` when a link the user cannot see
would be lost.
Merging. `Merge` also takes two sources or two repositories; previews and `Merges` name the `type`, previews have
`record1` and `record2`. What a record has only once (title, author, name …) is not suggested twice.
Fields and parameters. `Source` and `Repository` have `noteFacts` – their notes with `factId`, so that `Fact` and
`DeleteFact` add, change and remove single notes. `POST Media` with `media` answers `alreadyLinked`. `MediaList` takes
`q` (title or file name). `Portrait` takes `size` (200, 400, 800).
Fix. `GET Gedcom` showed the old and the new version of a fact side by side while a change was pending.

## 1.46.0 – 2026-12-14
**Level 65 – the kind of an event can be changed.**
A field. `POST Fact` with `factId` takes `tag` and changes the kind of the event – a baptism that is really the birth
no longer has to be entered again. Allowed within BIRT, CHR and BAPM; DEAT, BURI and CREM; MARR, ENGA and MARB
(families). Only the first line changes; date, place, sources, notes, media and associates stay. Other changes give
`invalid-tag`.
Fix. A place written in the file with a comma at the start or end (`Town, Country,`) is found by `Place` instead of
`not-found`.

## 1.45.0 – 2026-12-12
**Level 64 – a place counts its places below, the pedigree names the marriage of the parents.**
Fields. `Place` has `eventsBelow` and `eventCountsBelow`: the visible events at the place and at all places below it,
on every level – a country or district often has none of its own. Each entry of `children` has `eventsBelow` too.
`events` and `eventCounts` are unchanged. In `Pedigree` every ancestor has `parentsMarriage`, date and place of the
marriage of his or her parents, as `Descendants` has it for the couples below.

## 1.44.0 – 2026-12-12
**Level 63 – address, phone, e-mail and web address of a repository can be written.**
Fields. `POST Repository` takes `address` (several lines allowed), `phone`, `email` and `www` – what `GET Repository`
has returned since level 55: sent = set, empty = remove, left out = untouched. When changing, `name` may now be left
out if one of these fields is sent. Only the first line of its kind is replaced; further phone numbers, structured
address lines, notes and everything else of the record stay as they are. A changed name now stays in its place in the record
instead of moving to the end.

## 1.43.0 – 2026-12-12
**Level 62 – recent changes for visitors, the FAQ page, `canEdit` at the family.**
A field in `Home`, a route and a field. `Home` now has `recentChanges`: the block “Recent changes” of the home page
with the manager's settings (period, order, whether user and time are shown) – every record once, only records the
viewer may see, `null` when the block is not on the page. `GET Faq` returns the entries of the webtrees page “FAQ” in
the order of the page; `faq-disabled` where the module is not available to the user. `Family` has `canEdit`, as
`Individual` always had.

## 1.42.0 – 2026-12-11
Level 61 in one release: what a client still lacked to read a tree the way webtrees shows it – six new read routes
(`Search`, `Submitters`, `Submitter`, `Stories`, `Reports`, `Home`), the rest of the statistics page, and some fields.
Everything is additive – existing answers keep their fields.

**Level 61 – a shared note at an event names its identifier.**
A field. Every fact now has `noteXrefs`, in the order of `notes`: the identifier of the shared note when the note hangs
at the event as a link (`2 NOTE @N1@`), else `null`. So far only a note at the record itself (`1 NOTE @N1@`) named it
(`noteXref`); from an event a client could not link to `GET Note`.

**Level 61 – the rest of the statistics page.**
A parameter. `GET Statistics?part=individuals|families|other` returns what the totals of level 59 left out, in the
three parts in which webtrees loads its page: first and last birth and death, lifespans (average and per century), the
oldest individuals, the oldest living ones (members only, as in webtrees) and the most common given names; first and
last marriage and divorce, youngest and oldest age at marriage and its average per century, children per family
(distribution, per century, largest families);
events in total, media by type, records with sources and the most common places and countries. Counted as on the page
of webtrees – the whole tree; a record the viewer may not see is not named. Not part of it: length of the marriages,
age difference between spouses and families with the most grandchildren, which webtrees offers only as finished HTML. Also
not part of it: age of the parents and age difference between siblings – webtrees' queries for them take minutes on
a tree of 10,000 individuals.

**Level 61 – the searches of webtrees.**
A route. `GET Search` offers the three searches of webtrees, done by its own search service: `mode=general` finds the
words of `q` in individuals and families and, named in `in`, in sources, repositories, notes and `_LOC` records;
`mode=phonetic` finds individuals whose given name, surname or place sounds alike (Russell or Daitch-Mokotoff);
`mode=advanced` searches by the fields of the page “Advanced search”, with the same modifiers for names and dates;
`mode=fields` lists these fields and modifiers with their labels for a form of one's own. A record is found only
through text the viewer may see. Searches by visitors go to the search log of webtrees, as from its own pages.
`Individuals?q=` stays as it is.

**Level 61 – submitters, stories, historic events.**
Three routes and a field. `GET Submitters` lists the submitters (`SUBM`) the viewer may see, `GET Submitter?xref=` returns
one with address, notes and the individuals and families that refer to it. `GET Stories` returns the texts of the
webtrees module “Stories” – the list of the tree or, with `xref`, the stories of an individual with their text – where
the module is available to the user (`stories-disabled` otherwise). `GET Individual` has `historicEvents`: the events
that webtrees' “Historic events” modules mix into the life of the individual, when the site has enabled one.

**Level 61 – parents in the list of individuals.**
A parameter. `Individuals?parents=1` adds `fatherXref` and `motherXref` to each individual. Together with `surname` a
client can arrange the bearers of a name into branches itself, like the webtrees list “Branches”.

**Level 61 – news and HTML blocks of the home page.**
A route. `GET Home` returns what the manager wrote on the home page of the tree: the articles of the block “News” and
the HTML blocks, as webtrees shows them to the user.

**Level 61 – the reports and what they ask for.**
A route. `GET Reports` lists the reports webtrees offers the user in the tree, each with title, description and its
inputs – name, label, type, what a text field expects (individual, family, source, date), default and the options of
a select – read from the report's template as the page “Report setup” does. webtrees itself generates the report
(`runUrl`); the route is for a form of one's own.

**Level 61 – coordinates at the event in every summary.**
`birth.place`, `death.place`, `chr.place`, `buri.place` of an individual summary and `marriage.place` of a family now
carry the coordinates written at the event itself (`3 MAP`) when it has them, and only otherwise those of webtrees'
geographic data – as the webtrees pedigree map does. Before, a summary knew only the geographic data.

## 1.41.0 – 2026-12-10
Levels 54 to 60 in one release: seven new read routes, and two fixes for trees imported from Heredis. Everything is
additive – existing answers keep their fields.

**Level 60 – the GEDCOM text of a record, for viewing.**
A route. `GET Gedcom?xref=` returns one record of the tree as GEDCOM text – an individual, family, source, repository,
shared note, media object or any other record. Who gets it is decided as in webtrees: administrators of the site
always, and – when the tree preference “Allow users to see raw GEDCOM records” is on – everyone who may edit the
record; all others get `gedcom-hidden`. `Info.trees[].showGedcom` tells a client in advance. webtrees itself filters
the text for the viewer, as it does in an export: lines and links to records the viewer may not see are left out.
Read only – writing stays with the write routes.

**Level 59 – statistics of the tree.**
A route. `GET Statistics` returns the numbers of the webtrees chart “Statistics”: individuals by sex and
living/deceased, births, deaths, marriages and divorces as totals and per century, families and children per family,
records by kind. It counts with webtrees' own counting class and so exactly as the chart does – all records of the
tree, also those the viewer may not see; no individual is named. The route answers only when the chart is available to
the user. Not part of it yet: lifespans, the lists of the oldest individuals and largest families, common given names
and places; the most common surnames come from `Individuals?surnames=1` (level 51).

**Fixed: a place whose name consists of digits only broke the place routes.** With a place such as `62513` in the tree
(a postal code as place name, e.g. after an import from Heredis), `Places?list=1`, `Place`, `POST Place`, `PlaceRename`
and every `POST Fact` with a place answered HTTP 500 – in wtWin the whole place window stayed empty. PHP turns such a
name into a number when it is used as an array key.

**Names without a space before the surname.** Some programs write `1 NAME Benoit Joseph/PRUVOST/`; webtrees only removes
the slashes and shows “Benoit JosephPRUVOST”. `name` now carries the missing space (“Benoit Joseph PRUVOST”), for
individuals and in the names of families. The data stay as they are; names in Chinese, Japanese or Korean script are
not touched.

**Level 58 – calendar: the events of a day, a month or a year.**
A route. `GET Calendar` answers like the calendar of webtrees and with its functions: `view=day` the anniversaries that
fall on a day, `view=month` the same for every day of a month (events without a valid day under `day: 0`), `view=year`
the events that took place in a year. `events` chooses the kinds of event, `of=living` or `of=recent` and `sex` narrow
it down as the filters of webtrees do. The entries have the form of `Anniversaries`, with `day` instead of `inDays`.
Day and year view return at most 1000 entries. The month view limits each day to 40 instead, so that a month in a
large tree stays complete to its last day; `perDay` names the full number of every day and `view=day` returns the
whole day. `total` and `more` tell whether there were more. `Anniversaries` itself is unchanged.

**Level 57 – shared notes.**
Two routes. `GET Notes` lists the shared notes like the webtrees list “Shared notes”: identifier, first line and how
many individuals, families, sources and media objects refer to each. `GET Note` returns one note with its whole text
and the records that refer to it, each kind limited to what the viewer may see and to 1000 entries.

**Level 56 – list of families.**
A route. `GET Families` lists the families like the webtrees list “Families”, 50 per page: both spouses as individual
summaries, the marriage and the number of children the viewer may see. `surname` limits it to the families in which
the husband or the wife has this surname, the same choice as `Individuals?surname=`. The age at marriage is not part of
the answer; a client works it out from `birth.date.jd` of a spouse and `marriage.date.jd`.

**Level 55 – a single repository; a source names all its repositories.**
A route and a field. `GET Repository` returns one repository (archive): name, address, phone, e-mail, web address,
notes and the sources that refer to it, sorted by title and in the form of `Sources` (at most 1000, `moreSources`).
In `Sources` each source now has `repositories`, as `Source` already did: all its repositories as `{xref, name,
callNumber}`. `repository` and `callNumber` still name only the first – so far a client could not tell from the
list that a source is kept in a second archive.

**Level 54 – all possible relationships between two individuals.**
A parameter and three fields, no new route. `GET Relationship` with `recursion` (0–99) also finds detours, as “Find all
possible relationships” in the webtrees chart does: the number of families the search may avoid at the same time. The
tree's setting for the relationship chart limits it; without the parameter the answer is as before (the shortest
paths, at most 5). With detours up to 20 paths come back, the shortest first, in the order of the chart; `more` tells
that there are further ones or that the search stopped at its limit (200 searches – each avoided combination of
families is a search through the whole tree). The answer names the `recursion` used and `maxRecursion`, the highest value the tree
allows – a client offers the choice only when it is above 0. The description of the route no longer promises a
`label` per step; there never was one, the step names its `relation`.
Each step also has `birthOrder`: between siblings `older`, `younger` or `twin`, as the chart writes it at the line
(“elder brother”, “younger sister”, “twin sister”) – by the same rule: birth, else baptism; twins when the dates are
less than two days apart and both name a day. `null` for all other steps, without dates or when the dates overlap.

## 1.34.0 – 2026-12-09
**Level 53 – administrative identifier and further names of a place can be written; a media object names its families and sources.**
Fields only. `POST Place` accepts `adminId` with `adminIdType` and writes the GEDCOM-L line `1 _AIDN` with `2 TYPE`
(German AGS, French INSEE code …) in the `_LOC` record. Only the value of the latest identifier of this type changes; its
date and sources and identifiers of other types stay. Without one of this type a new one is added, an empty `adminId`
removes those of this type. Reading (`adminIds`, level 34) is unchanged.
`otherNames`, a list of `{value, date?, lang?, abbr?}`, replaces the `1 NAME` lines after the first one – earlier names
with their period, names in other languages. The first name, under which the place stands in the tree, stays; a further
name whose value is unchanged keeps its sources and notes. Reading (`names`, level 34) is unchanged.
`GET MediaObject` also names the `families` (`xref`, `name`, `husband`, `wife`) and `sources` (`xref`, `title`) the media
object is linked to, as the media page of webtrees does – the page of a parish register belongs to its source, not to
an individual. Only records the user may see, at most 1000 each.

## 1.33.0 – 2026-12-08
**Level 52 – age and relationship of godparents and witnesses, the event of a citation, notes of a media object.**
Fields only. Each entry of `associates` names `age` (age at the event, as webtrees words it; null without both dates)
and `relationships` (to the individual, for a family event to both spouses: `xref` and `name`, e.g. “aunt”; empty when
the relationship chart is not available to the user or the associate is private). A citation names `event` with `tag`,
`label` and `role` (`3 EVEN`, `4 ROLE`), else null. Every media file carries `notes`, the notes of its media object.
1.32.0 was tagged but not released; its changes (level 51) are part of this version.

## 1.32.0 – 2026-12-08
**Level 51 – surnames with counts, when the tree was last changed, where birth and death dates come from.**
No new route, only fields and parameters. `GET Individuals` with `surnames=1` answers with `total` and `surnames` (each
`surname` and `count`; main name only, and only individuals whose name the user may see), with `surname` it lists the
individuals of exactly this surname. `GET Info` names per tree `updated`, the time of the last accepted change, else the
date in the GEDCOM header – what webtrees shows as “last updated”. In every individual summary `birth.tag` and
`death.tag` name the event the date comes from (`BIRT`, else `CHR`, `BAPM`; `DEAT`, else `BURI`, `CREM`). Without the
new parameters nothing changes for existing clients.

## 1.31.0 – 2026-12-07
**Level 48 to 50 – further names, every kind of event, cause and age, relationship to parents, nickname when adding, part of the tree as GEDCOM.**
Level 49: `POST AddIndividual` accepts `nickname`, written as `2 NICK` below the name like webtrees' own form does.
Level 50: new route `POST Extract` – the individuals and families in `xrefs`, the families linking them and the sources, notes, media,
repositories and locations they refer to, as a GEDCOM file or GEDZIP with the media files; privacy and removed links as in
webtrees' clippings cart, which need not be enabled.
`GET Tags` with `all=1` continues the short list with everything else webtrees knows for an individual or a family
(adoption, first communion, will, property, marriage contract …), each entry with `common`; left out are entries with
their own way (name, sex, citations, associates, links, media, tasks), LDS ordinances, identifiers of other systems and
pointers. For `INDI` it also returns `nameTypes` and `pedigrees` as `{value, label}` from webtrees. A further name is a
`NAME` fact added with `POST Fact` (`type`: `BIRTH`, `MARRIED`, `AKA`, `ESTATE` …); `POST DeleteFact` deletes further
names and refuses the last one (`last-name`). `POST Fact` accepts `cause` and `age` (`2 CAUS`, `2 AGE`), facts return
them as stored. An event of the full list without date, place or value is written as `1 WILL Y`. `pedigree` (`2 PEDI`
at `1 FAMC`: `BIRTH`, `ADOPTED`, `FOSTER` …) is returned with each entry of `parentFamilies` and each child of a family;
`POST AddIndividual` and `POST Link` accept it for a child, and `Link` with `pedigree` on an existing child changes only
this relationship. `GET Info` names per tree `formatText` (`markdown` or empty), the tree's setting for showing notes
as Markdown or plain text. Without `all=1` and without the new fields nothing changes for existing clients.

## 1.30.0 – 2026-11-24
**Level 47 – device token: apps stay signed in.** webtrees sets no session lifetime; where PHP's session clean-up runs
(e.g. Synology Web Station), a session ends after `session.gc_maxlifetime` – 24 minutes by default – and an app asked for
the password at every start. New route `POST Device`: signed in, `{deviceName}` issues a token for the device; with
`{deviceToken}` – signed in or not – the session is signed in as the token's user and the answer carries the next token.
`POST Pair` issues one too when `deviceName` is sent (`deviceToken`, otherwise `null`). `POST DeviceDelete` disconnects
a device. The token changes with every use, the one before stays valid for 2 minutes, an older one disconnects the device
and is logged; it ends after 90 days without use and when the password changes. The server stores only a hash, as a user
setting per device (no new table). The page “App” lists the connected devices with “Disconnect”. A token signs in and
nothing more – what another module demands of a new session (second factor) still applies. Errors: `device-invalid`,
`device-expired`, `device-revoked`, `device-busy`. Nothing changes for clients that do not use it.

## 1.29.0 – 2026-11-17
**Level 46 – write the parts of a name (issue #28).** `POST Fact` on a `NAME` fact also accepts `nameParts`
`{prefix, given, nickname, surnamePrefix, surname, suffix, callName}`, written as stored (`NPFX`, `GIVN`, `NICK`, `SPFX`,
`SURN`, `NSFX`, `_RUFNAME`). A part that is sent is set, one sent as `null` or empty removes its line (with sub-lines), a
part that is not sent stays as it is. With `nameParts` the server derives nothing from `value`, so a client can change the
displayed name and the parts each on their own – e.g. `Hans /Beispiel/` with `{surname: "Beispiel"}` keeps `GIVN Hans Peter
Josef`. Without `nameParts` writing works as before (`GIVN`, `SURN`, `NSFX` come from the value). Invalid `nameParts`:
`invalid-name`; a part of the form `@X@`: `invalid-value`. Also for a new `NAME` fact.

## 1.28.1 – 2026-11-16
**Fix – writing a name through `value` (route Fact).** With `2 SPFX von` a name `/von Berg/` was stored as `SURN von Berg`;
now `SURN Berg`, as GEDCOM intends (the prefix before the given names, NPFX, was already handled). A nickname in quotes –
the way the module shows `2 NICK` in names (`Johannes "Jan" de Vries`) – ended up in the name and in `GIVN` when an app
sent the shown name back; now `GIVN` never contains a quoted part, and if the stored name had no quotes, the quoted part
goes to `2 NICK` (added or replaced) instead of into the name. `_RUFNAME` stays as before, also when it is no longer
literally among the given names – a corrected spelling (Heinrich → Hinrich) must not drop it.

## 1.28.0 – 2026-11-16
**Level 45 – all parts of every name (issue #27).** Each `NAME` fact now has `nameParts` `{prefix, given, nickname,
surnamePrefix, surname, suffix, callName}`: the lines `2 NPFX`, `GIVN`, `NICK`, `SPFX`, `SURN`, `NSFX` and `_RUFNAME` as
stored, `null` where a line is missing – for every name (birth name, married name …), not only the first. Until now these
lines were left out of `details` because they were meant to have fields of their own, which never existed; only
`given`/`surname` of the primary name were available on the person. Other facts have `nameParts: null`.

**Level 44 – uncertain dates (app4webtrees#44).** Every individual (in `Individual`, lists, families and place answers)
has `lifespanGedcom` `{birth, death}`: the dates behind `lifespan` as stored, e.g. `ABT 1865` or `BET 1915 AND 1918`
(`null` where there is none; same choice and privacy as webtrees' lifespan). `lifespan` shows only the years, so a client
can now mark uncertain ones. In `Individual`, `person.birth.date` and `person.death.date` also carry `gedcom`. A date that is
only text in brackets (`(about 1900)`) is now accepted when writing and comes back with that text, `year` 0 and `jd` 0.

**Fix – text in dates was written in capitals.** Writing a date (Fact, Citation, AddIndividual, AddSpouse) capitalised
all of it, so `INT 1900 (shortly after New Year)` became `(SHORTLY AFTER NEW YEAR)`. Now only keywords, months and
calendar escapes are capitalised; text in brackets stays as entered. Lower-case input such as `abt 1865` is now accepted
in AddIndividual and AddSpouse as well.

**Fix – changing a date dropped its sub-lines.** Changing the date of a fact through `Fact` removed `3 TIME` and other
lines under `2 DATE`; they now stay. An empty date removes the date together with its sub-lines, as before. The date of a
citation keeps its sub-lines in the same way.

## 1.27.0 – 2026-11-14
**Runs on webtrees 2.2.6 and on the development state of 2.3.** Tested against webtrees main of 2026-11-04 (2.3.0-dev);
2.3 is not released and may still change. webtrees main removed or retyped several things
the module used: `Auth::PRIV_*` and `Individual::sex()` became enums (`AccessLevel`, `Sex`), `I18N::comparator()`,
`I18N::activeLocales()`, `Fact::sortFacts()`, `ImageFactory::thumbnailNeedsWatermark()` and the calendar `ESCAPE` constants
are gone, the control-panel request handlers moved, Intervention Image is no longer bundled, and the `response()` helper
takes an enum status code. All version switches live in the new `src/Compat.php`; each one checks at run time what the
installation offers, so the same ZIP works on both versions. The portrait crop uses GD directly when Intervention Image
is missing. No change to the API.

**Behaviour change, also on 2.2.6:** when webtrees itself rejects a request to the module before the module sees it
(an `HttpException`), the module now answers with JSON like all its other errors instead of letting webtrees render its
HTML error page. A tree that does not exist or that the user may not see gives `{"ok": false, "error": "not-found",
"status": 404}` (a guest cannot tell whether a private tree exists); an unknown action gives `not-found` as well, other
rejections `bad-request` 400 or `forbidden` 403 with webtrees' status. Apps that parsed the HTML page (none known) must read the JSON.

**Fix:** the notes of a source that point to a note record (`1 NOTE @N1@`) came as the raw pointer instead of the note's
text in `Source` (missing class import). Test added.

The test setup (`tests/umgebung.py`) now sends a `base_url` to the setup wizard, which webtrees main requires.

## 1.26.0 – 2026-11-11
**Level 43 – calendar of a date (issue #43).** Every `date` object now has `calendar` – the calendar the date is written in
(`gregorian`, `julian`, `jewish`, `french`, `hijri`, `jalali`, `roman`). `Anniversaries` also gives `date.gedcom`, the
date as stored (`@#DHEBREW@ 15 TSH 5700`). webtrees already finds an event on the day it falls in any calendar, so a
person with the same event in two calendars appeared twice and an app could not tell the entries apart. No new route;
older clients ignore the extra fields.

**Who sees the app note and the footer link (issue #26).** The settings have a choice *Show the note and the footer
link to*: all signed-in users (default, as before), editors and above, moderators and above, managers and above,
administrators only, or nobody. For a site where only a few people use the apps, the others no longer see app
promotion. Only the display changes: the “App” page stays reachable, and who may use the apps is still set by the
rights in webtrees. Not an API change.

## 1.25.1 – 2026-11-01
**Documentation only – the module code is the same as 1.25.0** (it still reports `1.25.0`; no new ZIP, keep using
`api4webtrees-v1.25.0.zip`). `docs/openapi.json` described several answers too narrowly: the response schemas are
derived from real answers, and the small test tree never had coordinates at most places, occupations of children,
or a pedigree without siblings – so those fields were documented as “always `null`” or as required. Answers from an
ordinary tree failed the schema although nothing was wrong. Now a field only ever seen empty has no type
restriction, and the schemas are derived from the test tree **and** the demo tree Falkenrath 1.7 (CC0, 492
individuals). The new schema is stricter elsewhere (more required fields, more closed objects). `openapi.json`
has `info.version` 1.25.1 and `info.x-module-version` 1.25.0. No change to any answer or to the API level (42).

## 1.25.0 – 2026-10-30
**Level 42 – Messages:** webtrees' own messaging as JSON, so an app has an inbox and can share a record with a fellow
researcher as a message with the link. `GET Messages` lists the signed-in user's inbox (50 per page): `text` is the
message alone (webtrees stores the mail wording around it), `url` the page it was sent from, `links` every record of
this server mentioned in text or URL, resolved to `type` and `xref` (`null` when the reader may not see it), and
`recipients` the users one can write to – the list of the “Messages” block, without accounts that have no contact
method (webtrees would deliver nothing to them). `POST Messages {to, subject?, body, url?}` sends through webtrees'
MessageService as the signed-in user (internal, e-mail or both, as the recipient chose; no broadcast). `POST
MessageDelete {ids}` deletes own messages. `Info.user.messages` counts the inbox. Errors `missing-to`, `unknown-user`,
`contact-none`, `missing-body`, `send-failed`, `missing-ids`.

## 1.24.0 – 2026-10-29
API level 41.
**“App” page:** only the first app for the visitor's device is open, the others fold to one line each – as documented
since 1.10. Before, every app for the device was open, which made the page long on Android with two apps.
**Search finds nicknames:** `GET Individuals?q=` also matches the nickname (`2 NICK`) of a name – “Piet” finds Pieter
Bakker when his nickname is only recorded as NICK, as Dutch call names usually are. webtrees' own name index does not
contain nicknames, so the module checks the GEDCOM text as well. No new field or parameter (app4webtrees #24).
**Store badges:** the Google Play badge had a transparent margin of a sixth on every side and looked smaller than the
App Store badge at the same height; it now has none, and both are equally high.
**“App” page:** the note recommending the browser now shows on every device without an app the administrator left on
(before only on Apple devices). It no longer names a computer or an Android phone, which may be switched off too, but
points to the apps for other devices – and only if there are any.
**Level 41 – `Info.user.language`:** the language the signed-in user chose under “My account” (`de`, `en-GB` …; empty for
visitors and without a choice of their own) – so an app can start in the user's webtrees language on the first sign-in.

**API levels 38 to 40.** **Level 38 – Crop of a media link** (GEDCOM 7 `2 CROP` with `TOP`, `LEFT`, `HEIGHT`, `WIDTH` in pixels): the part of
an image that shows one person – each linked person can have their own part of the same group photo, the file stays
unchanged. `Individual` gives each media entry `crop` (`{top, left, height, width}` or `null`); the new `POST MediaCrop`
sets or removes it and links the media object first if needed. webtrees itself does not use CROP yet; clients can show
the part (e.g. as the person's photo) or mark the persons on the photo. **Level 39 – `thumb` shows the crop:** when a
person's link to their main photo has a crop, every `thumb` of that person points to the new `GET Portrait` – the image
itself, a square thumbnail of the crop (cached; not when webtrees adds a watermark for the user). Clients show the right
part in lists, trees and charts without doing anything. **Level 40 – `GET MediaObject`:** one media object with its
files and everyone linked to it, each with the crop of their link – who is marked where on a photo. **CROP is a known tag:** the
module registers `INDI:OBJE:CROP` and `FAM:OBJE:CROP` with `TOP`, `LEFT`, `HEIGHT`, `WIDTH` as custom tags, as webtrees does
for other GEDCOM 7 tags – the edit form no longer marks them red as unknown. (“Check for errors” checks against standard
GEDCOM only and still lists them, as it does webtrees' own GEDCOM 7 tags.)

## 1.23.0 – 2026-10-18
API level 37. **`details` at every fact:** the sub-structures without a field of their own – age, cause, agency, phone,
e-mail, web address, pedigree, transliterations, LDS status … – as rows with label and value as webtrees shows them, in
the language of the request. A client shows them without reading GEDCOM, including ones it does not know. **Unknown
names** in `sortName` are `…` as in webtrees, no longer `@N.N.`/`@P.N.`.

## 1.22.0 – 2026-10-14
API level 36, unchanged. **webtrees mobile for Android** (Google Play), added by Andreas Scharf: the app is now listed
for Android phones as well as for iPhone and iPad, with the Google Play badge. **The “App” and “Connect” pages name the
module** with a link to the repository: all apps there talk to the server through api4webtrees. **A rule for entries in
the apps list** (README, “Apps on the “App” page”): the store description or README of an app says that it needs the
module on the server, with a link to the repository.

## 1.21.0 – 2026-10-14
**API levels 34 to 36: the GEDCOM-L addendum, read completely, three parts of it writable – and nothing of it lost when
writing; who may see each fact.** Additive.
- **Level 36 – `access`** at every fact, person (Individual, Export, all person summaries) and family: the lowest role
  that may see it – `visitor`, `member` or `manager` – decided by webtrees itself (RESN, the tree's privacy rules per fact
  type and person, the rules for living people; a family is hidden as soon as one member is). Person summaries also get
  `nameAccess` (who may see the name – for living people this follows the tree setting “show living names”) and
  `restricted`: the life events (BIRT, CHR, BAPM, DEAT, BURI, CREM, OCCU) a visitor would not see although the person
  itself is visible; linked godparents and witnesses (`associates`) carry `access` too. Clients can thus produce books for a wider audience from a manager's login (issue 21 of the apps).
- **Level 35 – `gedcomValue`** at every fact: the value as stored in GEDCOM when `value` shows it translated
  (`1 _STAT NOT MARRIED` → “not married”), else `null`. Clients need it to write the value back; the family status is
  written with the existing `POST Fact`.
- **Level 35 – `POST PrimaryMedia`** also sets the GEDCOM-L mark `2 _PRIM Y` at the chosen media link and removes `_PRIM`
  from the other links, so other programs show the same main picture as webtrees.
- **Level 35 – `POST Task`** takes the GEDCOM-L fields `description`, `category`, `priority` (0–8), `taskType` (0–2),
  `status` (open/completed/auto), `reminder`, `completed` (GEDCOM dates), `solution` and `repository` (xref). Only the
  keys sent change; an empty value removes the line.
- **`extras` at every fact** (Individual, Family, Export): the GEDCOM-L items that have no field of their own – at the
  place the GOV identifier (`PLAC:_GOV`), postal code (`PLAC:_POST`, with date) and Maidenhead locator
  (`PLAC:_MAIDENHEAD`), at the address the name of the addressee (`ADDR:_NAME`). Each as `{tag, value, date}`.
- **`uids`** at Individual and Family: the record's `1 _UID` values.
- **`highlighted`** at every media link of a person or family: `_PRIM Y` at the link or at the file – the image other
  programs show as the main picture (`primary` stays webtrees' own choice, the first image).
- **Research tasks** (`Tasks`, `tasks` at Individual/Family) with `description` (DESC), `category` (_CAT), `priority`
  (_PRTY 0–8), `taskType` (TYPE), `status` (STAT), `reminder` (_RDATE), `completed` (_CDATE), `solution` (DATA) and
  `repository` (REPO, `{xref, name}`).
- **Location record** (`Place` → `location`) with `names` (all NAME lines with date, language, abbreviation), `types`
  (all TYPE lines with date and GOV type number), `postalCodes` (with date), `adminIds` (_AIDN with type, e.g. AGS),
  `demographics` (_DMGD with type), `maidenhead`, `religion` and `uids`.
- **Fix: changing a research task** (`POST Task` with `factId`) no longer drops what the route does not set itself.
  Up to 1.20 the task was rewritten from text, date, user and note, and the GEDCOM-L items (DESC, _CAT, _PRTY, TYPE,
  STAT, _CDATE, _RDATE, DATA, REPO, _UID) and source citations were lost.
- **Test tree `gedcoml.ged`** with every item of the addendum; a test sends it through all write routes the apps use
  (event, name, godparents, citation, task, media object, source, repository, place, rename) and checks that every
  GEDCOM-L line survives.

## 1.20.0 – 2026-10-13
**API level 33: address at events.** Additive.
- **`address` at every fact** (Individual, Family, Export): the event's `2 ADDR` with its continuation lines (or `3 ADR1`
  when ADDR itself is empty), `null` without one. Many programs store a farm or house as the address of a residence
  (`2 PLAC Mengen`, `2 ADDR Klosterstraße 3`); clients can now turn it into a place of its own.
- **`POST Fact` with `address`** sets or (empty) removes the address of the event; other sub-lines stay.

## 1.19.0 – 2026-10-12
**API level 32: farms and houses for other programs.** Everything is additive; older clients keep working.
- **Pointer `3 _LOC` when writing.** A new or changed place at an event (routes Fact, AddIndividual, Link) gets the
  GEDCOM-L pointer `3 _LOC @L1@` to its location record when the place belongs to exactly one visible `_LOC`: the pointer
  other events with this place already carry, the Ortsregister binding, or the `_LOC` name along its hierarchy
  (“Hof Nr. 3” under “Bienenbüttel” fits “Hof Nr. 3, Bienenbüttel, Uelzen”; without a superior place the leaf name must
  be unique). Other programs, such as the farm list of the Online-OFB, find the location record only through this
  pointer, not by name. Unchanged places stay as they are.
- **`POST Place` with `linkEvents: true`** gives every event at the place without a pointer the pointer to this `_LOC`
  (`linked`: how many). `Places?list=1` and `Place` report `unlinked`, the events without a pointer. A request that
  changes nothing in the `_LOC` no longer writes it.
- **`POST Place` with `govType`** sets or (`null`) removes the GOV type number `2 _GOVTYPE` of the latest TYPE
  (24 farm, 87 mill …). Without `govType` an existing number stays, as before.
- **`parent` keeps the history.** `POST Place` with `parent` now changes only the current political pointer
  `1 _LOC @…@` (undated, else the latest open-ended one; its date and sources stay). Earlier dated pointers and church,
  geographic or cultural ones stay; a new pointer gets `2 TYPE POLI`; `null` detaches only the current one. Up to level 31
  all hierarchy pointers were replaced.

## 1.18.2 – 2026-10-11
- **Nicknames.** A nickname written in the name (`1 NAME Johannes "Jan" /de Vries/`) keeps its quotation marks in every
  `name` the API returns – before, they were lost when webtrees' HTML was turned into text (“Johannes Jan de Vries”). A
  nickname in `2 NICK` (as many programs write it) is put in quotation marks after the given names: `Pieter "Piet" Bakker`.
  webtrees itself shows `NICK` only as a separate line; a nickname already in the name is not added twice.
- **API level 31.** `Info.trees[].availableModules`: the names of the enabled modules the user can use in the tree – modules
  with an access level only when it allows the user (as webtrees' `ModuleService::findByComponent()`). Clients can offer
  features of optional modules (privacy policy, Sammlungen, …) only when they are there.

## 1.18.1 – 2026-10-07
- **Place type with GOV type number.** `Places?list=1`, `Place` and its `children` now carry `govType`: the GOV type number
  from `2 _GOVTYPE` under the `_LOC` record's `1 TYPE` (GEDCOM-L addendum; 24 farm, 87 mill, 55 village …, list at
  gov.genealogy.net/type/list). Clients can classify houses, farms and higher levels by the number instead of the free text.
- `type` is the last of several dated `1 TYPE` lines (the current one), not the first.
- `POST Place` with `type` changes only the value of the latest TYPE line; its `_GOVTYPE`, date and sources and older
  dated TYPE lines stay. Before, the whole TYPE block was replaced.
- API level stays 30; the field is additive.

## 1.18.0 – 2026-10-06
**API level 30: the interface is complete.** With this release every route needed for everyday genealogy work is there:
individuals, families, events, names, sources and citations, media, places and location records, godparents, merging with
undo, and now research tasks, ordering, change history and favourites. **From here on releases will be rare.** Changes
and fixes are collected and published together; pull requests are merged without an immediate release, so clients built
on this API are not served a new version every few days. Everything is additive; older clients keep working.
- **Bookmarks → webtrees favourites.** `GET/POST Bookmarks` now use webtrees' own `favorite` table, so the bookmarks appear
  in the browser under “My page › My favourites” and survive any client. `data` are the user's, `treeFavorites` the
  tree's (managers set them with `forTree: true`), each person with a `note`. Bookmarks from the old user setting are
  taken over once, automatically.
- **Research tasks.** `GET Tasks` lists webtrees' `_TODO` facts of the tree (text, date, user, note; `?open=1` only the
  ones due); `POST Task` adds or changes one (date defaults to today, user to the signed-in one); deleting with
  `DeleteFact` means done. `Individual` and `Family` answer with `tasks`. Nothing proprietary: `_TODO` is what the
  webtrees module “Research tasks” writes and shows.
- **Ordering.** `POST Reorder` sorts children, partnerships, names or media – like the “Re-order” pages in webtrees,
  only the order of the GEDCOM lines changes.
- **Change history.** `GET Changes` lists who created, changed or deleted which record and when (webtrees' change table,
  pending changes included), `?xref=` for one record; `Individual` and `Family` answer with `lastChange` (CHAN).
- Tests: `StufeDreissig` (favourites with migration, tasks, ordering, history); the documentation is generated again.

## 1.17.2 – 2026-10-06
**Merge preview: contained facts.** No API change; API level stays 29.
- A fact that is contained in a fact of the other individual – same first line, every further line present there too, but
  the other version has more lines (birth with date only next to birth with date and place) – is now reported as `same`
  and not suggested for keeping; the more complete version stays, whichever individual it belongs to. Before, both
  births would have been kept.
- Test `Zusammenfuehren` covers it.

## 1.17.1 – 2026-10-06
**Shorter “App” page.** No API change.
- Only the app for the visitor's device is open; every other app is one folded line below (before: wtWin and wtAnd
  were always open, which made the page long on every device). wtWin now comes first in the list, since most people
  open the page at a PC.

## 1.17.0 – 2026-10-06
**Logos on the “App” page, readable code.** No API change; API level stays 29.
- The “App” and “Connect” pages show an app's logo before its name (new optional field `icon` in `src/Apps.php`, file
  under `resources/img`; the tests check that the file exists). The four apps of the module author share one logo; a
  third-party app adds its own with its pull request. Under the author's apps a short note says why they come first:
  app and interface are developed together. The order of the apps is unchanged.
- The code was reworked for readability, with no change in behaviour: named constants instead of bare numbers,
  helpers instead of repeated blocks (visibility check, fact lookup with rights, pending changes, GEDCOM sub-record
  replacement), English identifiers throughout, the longest actions split into named steps, misplaced comments fixed.
  The API level history now lives in `docs/API.md` and this file only.

## 1.16.0 – 2026-10-05
**API level 29: merging individuals, with undo.** Everything is additive; older clients keep working.
- **`POST Merge`** merges two individuals the way webtrees' own merge does: `xref2` is absorbed into `xref1`, everything
  that pointed to it (families, source citations, notes, media, associations) points to `xref1` afterwards, duplicate
  links are dropped, `xref2` is deleted. Which facts stay is up to the client (`keep1`, `keep2`); links (FAMC, FAMS,
  OBJE) always stay from both. `preview: true` changes nothing and answers with both persons, their facts with a
  suggestion (`keep`: all of the first, from the second only what the first does not have word for word; a bare
  `1 DEAT Y` gives way to a dated death), the records linking to `xref2` and `suggestions` – further pairs that are
  probably duplicates too (father, mother, spouses and children with the same name). Only managers of the tree, as in
  webtrees. Without automatic acceptance the changes are pending as usual.
- **`POST MergeUndo`** takes a merge back. webtrees keeps every change with the old and the new text; the module
  remembers which changes belong to a merge (module setting per tree, last 200) and replays the old texts in reverse
  order – the deleted individual comes back under its old identifier. Only if none of the records was edited since,
  otherwise `changed-since` with the records and nothing changes. Pending changes of the merge are rejected instead.
- **`GET Merges`**: the log of the tree's merges, newest first, with `undone`.
- Tests: `Zusammenfuehren` (merge, undo, changed-since, rights, manager without automatic acceptance); the
  documentation is generated again.

## 1.15.0 – 2026-10-05
**API levels 27 and 28: houses and farms as places, pending facts.** Everything is additive; older clients keep working.
- **Level 27 – the whole GEDCOM-L `_LOC` record.** Houses and farms are location records of their own with a type and a
  superior place (`1 TYPE Hof`, `1 _LOC @L1@`), as GEDCOM-L and local heritage books with farm lists use them.
  `GET Place` now gives the `_LOC` record's `type`, its `parents` (the hierarchy pointers with their type and date) and
  its `events` (`1 EVEN` at the place – fire, rebuilding, sale … with type, date, notes and sources). `children` are
  merged from webtrees' place table and the `_LOC` hierarchy, each with `location` and `type`. A place that exists only
  as a `_LOC` in the hierarchy (a farm without recorded residents) is listed by `Places?list=1` and answered by `Place`
  with 0 events instead of `not-found`. `POST Place` takes `type` and `parent`; with `parent` a place without events can
  be created. Renaming a place takes its farms along.
- **Level 28 – pending facts.** Facts carry `pending: true` while a change waits for approval (only users who see
  pending changes get `true`). `sex` is everywhere what the facts show the user, also while a change of sex is pending.
- Tests: `test_hof`, the test tree has two farms; the documentation is generated again.

## 1.14.0 – 2026-10-05
**API levels 25 and 26, both from Andreas Scharf for his app webtrees mobile.** Everything is additive; older clients keep working.
- **Level 25 – `POST MyAccount`.** The signed-in user changes their own display name, as under “My account” in the
  browser: body `{realName}`, answer `{ok, realName}`. User name, email and password stay with the browser. Names
  longer than 64 characters (the column's limit) are refused with `real-name-too-long`; line breaks and control
  characters become spaces.
- **Level 26 – `Info.loginForm`.** The settings of webtrees' sign-in page: `welcomeMessage`,
  `isSelfRegistrationAllowed` and `registrationTerms` (`null` when the site shows no terms), in the language of the
  request, so apps can show the same welcome text and offer registration only when the site allows it. The two texts are
  HTML written by the site administrator – show them as HTML only after sanitising.
- Tests: `test_mein_konto`, `test_anmeldeseite_in_info`; the documentation is generated again, with a sample that has
  the terms switched on, so `registrationTerms` is described as text or `null`.

## 1.13.1 – 2026-10-04
API level 24, unchanged. **iPhone and iPad get an app: webtrees mobile by Andreas Scharf** (App Store, connect scheme
`webtreesmobile://`), the first app from another author in `src/Apps.php`. On iPhone and iPad the “App” page now
shows it with the App Store badge and one-tap connecting instead of the browser note; managers can untick it in the
settings like any other app.

## 1.13.0 – 2026-10-03
**API levels 21–24: places, media objects, start person.** Everything is additive; older clients keep working.
- **Level 21 – reading places.** `GET Places?list=1`: every place at visible events with counts (events, individuals,
  families), coordinates (from the GEDCOM-L `_LOC` record, else webtrees' geographic data, else `MAP` at an event, with
  `coordSource`), the `_LOC` identifier, GOV identifier and short name. `GET Place?name=`: the individuals and families
  with their events there, places below, `eventCounts` (births, marriages, deaths, other) and the `_LOC` with GOV
  identifier, coordinates, postal code, region, country, short name, notes, sources and media. A place finds its `_LOC`
  by the pointer at the event, the binding of the place-register module, the GOV identifier or a unique leaf name.
  Privacy as everywhere: only visible events count; restricted records take the exact (slower) path.
- **Level 22 – writing places.** `POST Place {name, gov?, lat?, lng?, note?, media?, postalCode?, region?, country?,
  shortName?, mapData?}` writes into the `_LOC` and creates it if missing (`_POST`/`POST`, `_STAE`, `_CTRY`,
  `2 ABBR` under the name – existing spellings stay). With an ambiguous leaf name the events get `3 _LOC @L…@`.
  `mapData: true` also writes webtrees' geographic data (site administrators only).
- **Level 23 – renaming and merging places.** `POST PlaceRename {from, to, preview?}`: every event at `from` gets `to`,
  places below move along. If `to` already has records it is a merge: the two `_LOC` become one (gaps filled, notes,
  sources and media appended, differing GOV identifier or coordinates reported). Locked or confidential events stay and
  are counted. `POST MediaObject {title?, type?}` changes title and type of a media object; media now carry
  `type`/`format`, at a `_LOC` also file size and image dimensions. `POST Media {media}` links an existing media
  object (edit rights suffice). NOTE facts name `noteXref` when they point to a shared note.
- **Level 24 – start person.** Route Info names per tree `startXref` – the individual webtrees starts with for this
  user (own default individual, “this is me”, the tree's default individual, else the first) – and
  `treeDefaultXref`. `POST StartPerson {xref, forTree?}` sets the user's own default individual (empty removes it) or,
  for managers, the family tree's.
- With SQLite (nas4webtrees, the family tree on this PC) webtrees can keep one place in two spellings that differ only
  in case (“Celle”, “celle”); places count both, renaming takes both along.
- Tests: places (reading, writing, renaming, merging, privacy), media objects, start person; performance check with
  10,000 and 50,000 individuals (`docs/leistung.md`).

## 1.12.0 – 2026-10-01
**API level 20: godparents and witnesses – writing.** New route `POST Association` and `type` for `POST Fact`.
- `POST Association` (`?xref=` individual or family): `{factId, linked?, free?, convertLevel1?}`. `linked` replaces the
  linked individuals of the fact in the given order and writes them as webtrees does (`2 _ASSO @I…@` + `3 RELA
  godparent`/`witness`; `other` with a free `rela`). An individual already linked keeps its sub-lines (`3 SOUR` …) and
  its RELA spelling (“Godfather”) when the role matches; `note` replaces only its embedded note. Links to individuals
  the writer may not even see as a reference are always kept. `free` replaces the people without a record, one line
  each as `2 _GODP` (godparents) or `2 _WITN` (witnesses) – the GEDCOM-L form; notes “Paten: …” /
  “Trauzeugen: …” on the fact are converted into it, other notes stay. `convertLevel1: true` moves the person's
  `1 ASSO` for individuals in `linked` into the baptism, with their note and source. Parts not named stay untouched.
  Answer: the new `factId`. Moderation and change log as for `POST Fact`.
- `POST Fact` takes `type` (the fact's `2 TYPE`); for `MARR` it is written in webtrees' form (civil → `CIVIL`,
  religious → `RELIGIOUS`, `PARTNERS`, `COMMON LAW`), anything else as given.
- `POST Fact` with `note` no longer overwrites a godparent list (“Paten: …”, “Trauzeugen: …”) that happens to be the
  first note of the fact; it replaces the first ordinary note.
- Tests: write godparents (order, kept sources and spelling, private links, free entries, `1 ASSO` into the baptism,
  errors) and marriage type with witnesses.

## 1.11.0 – 2026-10-01
**API level 19: godparents and witnesses – reading.** Until now the API ignored `_ASSO` entirely, so the apps saw
godparents only from notes. Everything here is additive; older clients keep working and simply do not see the new
fields (spec: `docs/spec-paten-quellen.md`, read side).
- Every fact carries `associates[]`: the people linked with `2 _ASSO` (godparents at `CHR`/`BAPM`, witnesses at
  `MARR` …) with `xref`, `name`, `sex`, `rela` (raw, as in the file), `role` (normalised regardless of case:
  `godparent` for godparent/godfather/godmother/Pate/Patin/Taufpate/Gevatter, `witness` for witness/Trauzeuge/Zeuge,
  else `other`), `label` as webtrees shows it (`RelationIsDescriptor` by the linked person's sex: “Pate”/“Patin”),
  `private`, `level1`, and the association's own `notes` and `sources` (same form as on facts).
- A `1 ASSO` on the person (GEDCOM 5.5.1, older exports) stays a fact `ASSO` as before – now with
  `associates` so that `RELA` is no longer lost – and, when it names a godparent and the person has a christening
  (`CHR`, else `BAPM`), is added to that christening's `associates` with `level1: true`. Nothing is rewritten.
- `freeAssociates[]`: people without a record. First from the GEDCOM-L tags `2 _GODP <text>` under `CHR`/`BAPM`
  (godparents) and `2 _WITN <text>` under `MARR` (witnesses; GEDCOM-L, webtrees knows both), one
  person per line (“Friedrich Plate, Anbauer zu Celle”), so each line is one entry with `name` up to the first comma
  and `detail` the rest – a line with `;` is a list like a note. Then from fact notes beginning with `Paten:`,
  `Taufpaten:`, `Gevattern:`, `Trauzeugen:` or `Zeugen:` (any case) – entries separated by `;`, `name` up to the first
  comma, `detail` the rest. A note without `;` (commas only) gives one entry with `name: null` and the whole `text` –
  no guessing. The note stays in `notes`; the new parallel `noteKinds[]` marks it as `associates` (others: `note`), so
  clients do not show it twice.
- `Individual.associatedIn[]`: where this person is a godparent, witness … – the other person's or family's event
  (`record`, `recordType`, `name`, `tag`, `label`, `factId`, `date`, `place`, `rela`, `role`, `label2`, `level1`,
  `url`, and for families `husband`/`wife` as xrefs of the visible partners, so a client can open the entry), like
  webtrees' “associated events” over the `ASSO` and `_ASSO` links, but including `1 ASSO` on the
  godchild. Only visible records and facts; sorted by date.
- `typeLabel` on every fact with a `TYPE`: the value as webtrees displays it (`FAM:MARR:TYPE`: `CIVIL` → “Civil
  marriage”, `RELIGIOUS` → “Religious marriage”), raw for unknown values, `null` without a type. `type` itself is
  unchanged (webtrees' canonical form, upper case for `MARR`).
- Notes and texts are read with `CONC` as well as `CONT` (`CONC` appends without a space). webtrees merges `CONC`
  on import and on accepting a change, so this matters for pending changes and raw GEDCOM sent by clients.
- Privacy: a linked person the user may not see comes with `xref`, `private: true` and no name or sex; one whose
  name they may not see at all (visitors, with “show names of private people” at its default) is left out.
  `associatedIn` drops hidden records and facts silently. The leak test covers the new fields for visitor, member
  and editor; the test tree carries a living, a confidential and a visible godparent, a `1 ASSO`, free entries in both
  forms, a civil marriage with a linked witness and a note with `CONC`. New tests: class `Paten`.
- Cross-checked against the demo tree Falkenrath 1.2 (all cases of spec section 7).
- `tests/manifest.py` takes the version from `Api4WebtreesModule.php`; `docs/API.md` and `docs/openapi.json` are
  regenerated (they were still at 1.9.6). Writing (`POST Association`, `FactRequest.type`, the source gaps of spec
  sections 2 and 4) is not part of this release.

## 1.10.2 – 2026-09-30
Settings: the name app4webtrees in the text is a link to the GitHub repository.

## 1.10.1 – 2026-09-30
**wtMac in the list** (test build for Macs with Apple chip or Intel, from the same code as wtWin/wtTux; connect scheme
`wtmac://`). A Mac now gets its program on the “App” page instead of the browser note, which is left for iPhone and
iPad. Settings text: the apps live on GitHub under app4webtrees in four editions; “users” instead of “family
members” – whoever works on a tree. Note and footer say “computer” instead of “PC”.

## 1.10.0 – 2026-09-30
**The apps the module shows now live in the code, not in the settings.** `src/Apps.php` lists them (wtAnd, wtWin,
wtTux) with name, devices, download, connect scheme and store badge; a further app joins by pull request with one
entry, once it is publicly installable. The settings offer a tick per app instead of the four free-text fields for
“Another app” (1.2.0), which nobody could sensibly fill in; values entered there are no longer read. The “App” page
orders the apps by the visitor's device – matching ones first, own before others, wtWin and wtAnd always open, the rest
folded – and each app gets its own heading with its devices, so two apps for different devices no longer look like one.
iPhone, iPad and Mac show the browser note only while no app in the list fits them. The footer names the app for the
device. The tests check the list (fields, https, unique schemes), so a faulty entry cannot be merged.
**Compatibility promise** written down in the README: the interface only grows, every addition raises the API level,
existing routes and fields keep their meaning; a client built for level N works with every module from level N on.
**API level 18: sources.** New routes `Sources` (all visible sources with author, publication, repository, call
number and how often they are cited) and `Source` (one source with text, notes, media, repositories and the
individuals and families citing it, with the facts that carry the citation). Citations on facts now come complete:
besides `page` also `quality` (QUAY 0–3), `date` and `text` of the entry (DATA), `notes` and `media` of the citation,
and sources without a record ("according to Martha Meier") with an empty `xref`. Sources a viewer may not see are
left out, as in webtrees. Tests: `test_quellenverweis_vollstaendig`, `test_quellen_liste_und_einzeln`; the leak test
covers the new routes.
**Writing citations:** new route `Citation` adds, changes, deletes or moves a citation on a fact, or a general
citation on the record. Only the parts named in the body are replaced (`source`, `page`, `quality`, `date`, `text`,
`note`, `media`); everything else on the citation and the fact stays. A fact's id is a hash of its content, so the
answer carries the new `factId`. Test: `test_quellenverweis_schreiben`.
**Managing sources and repositories:** `Source` (POST) creates a source or changes only the parts named (title, author,
publication, abbreviation, text, note, repository with call number); `Repositories` lists the archives, `Repository`
(POST) creates or renames one. `Media` accepts `type` (`document` for scans of records, default `photo`) and works
with a source's `xref` too. Unused sources (`uses: 0`) can be removed with `DeleteRecord`. Test:
`test_quelle_und_archiv_pflegen`.
**Documents on sources and citations:** `Media` takes `link: false` to create the media object without linking it to
the record, so a client can attach it to a citation (`Citation`, `media`) or to a source (`Source`, `media`, which
replaces the list of linked media). Unlinking keeps the media object and the file, as in webtrees.
**Files from the archive:** `MediaFromFile` (POST) turns a file that already lies in the media folder – e.g. a parish
register scan from the *Sammlungen* archive – into a media object, or returns the existing one, without linking it.
The file stays where it is; the client attaches the object to a source or citation only on the user's explicit
choice. Test: `test_medienobjekt_aus_archivdatei`.

Also: **Changing a name no longer loses its details.** Until now, editing a name through `Fact`
removed the nickname (`NICK`) and the name prefixes (`NPFX`, `SPFX`) along with the parts derived from the name. Now
only `GIVN`, `SURN` and `NSFX` are rebuilt from the new name (`NSFX` is new: the text after the surname, e.g. "jun."),
everything else under the name stays; a prefix such as "Dr." is no longer counted among the given names. Test:
`test_name_aendern_behaelt_unterangaben`.
**Source citations carry their page.** Each entry in `sources` of a fact now has `page` – the `PAGE` of the citation
("Baptisms 1833, no. 19"), multi-line with line breaks; empty if there is none. Only for sources the viewer may see,
like the title. Older clients ignore the new field. Test: `test_quellenverweis_mit_seite`; the test tree has a public
and a confidential source.

## 1.9.6 – 2026-09-27
API level 17, unchanged. **Anniversaries stay small on large trees.** A tree with 50,000 individuals has hundreds of
anniversaries of long-dead people every day; 14 days came to 5.5 MB in 4 s. Now at most 100 entries are returned –
per day living people first, then round anniversaries (25, 50, 75 …) – with short person entries (`xref`, `name`,
`sex`, `isDead`, `private`, `lifespan`, `thumb`, `url`); new fields `total` and `more`. 14 days on 50,000 individuals:
45 KB in 1.5 s. Clients read the answer as before.
**Documentation and tests:** [docs/API.md](docs/API.md) and [docs/openapi.json](docs/openapi.json) describe every route,
generated from real answers; `tests/` checks privacy (no role sees more than webtrees shows it), writing rights, CSRF
and that every answer matches the documentation, on every push. Performance figures for 10,000 and 50,000 individuals
are in the documentation.

## 1.9.5 – 2026-09-27
API level 17, unchanged. **Apple devices get an honest note.** There is no program for Mac, iPhone and iPad yet, so
the page “App” now says so and recommends the browser instead of showing the Android app first; the note after signing
in is not shown there. The footer names wtWin for everyone (“Program for the PC: wtWin · App for Android”) – wtTux is
on the page “App”, opened for Linux PCs.

## 1.9.4 – 2026-09-27
API level 17, unchanged. **wtWin and wtTux connect with one click.** On the page “App” at the PC, step 2 is now a
button “Connect with wtWin” (or wtTux): it puts the connect link with the one-time code on the clipboard and also opens
it as `wtwin://connect?…` / `wttux://connect?…`. wtWin/wtTux 1.21 take it over by themselves and ask once for
confirmation – no address, username or password to type. “Copy address” stays below as the manual way. The page reloads
by itself when you come back after the code has run out (e.g. after download and installation). The note after
signing in and the footer now also depend on the device: at the PC they point to wtWin/wtTux, and the note remembers
phone and PC separately – whoever has connected wtAnd still hears about wtWin. The page “App” shows wtWin and wtAnd
open (on a phone wtAnd first) and wtTux folded below, opened when the page is visited from a Linux PC.

## 1.9.3 – 2026-09-27
API level 17, unchanged. **The page “App” helps at the PC too.** It reads the browser's operating system and shows the
matching program first: on Windows wtWin, on Linux wtTux, on phones wtAnd as before; the others fold away under
“Other devices”. For the PC there are two steps: a download button for the newest `.exe` or `.deb` (looked up on
GitHub only when clicked; otherwise it opens the release page), with the one sentence needed for the Windows
warning, and the address of this family tree with a “Copy address” button – which also works over `http://` at home.
wtWin/wtTux 1.20 pick up the copied address by themselves.

## 1.9.2 – 2026-09-26
API level 17, unchanged. **Apps at home without HTTPS** (for nas4webtrees, where webtrees runs under
`http://<nas-ip>:8095`): the page “App” now offers the connect button and QR code also over `http://` inside the home
network – private, loopback and link-local addresses (`10/8`, `172.16/12`, `192.168/16`, `127/8`, `169.254/16`,
`::1`, `fc00::/7`, `fe80::/10`), host names without a dot and the endings `.local`, `.lan`, `.home`, `.home.arpa`,
`.internal`, `.fritz.box`, `.box`. The same rule decides in the apps (from wtAnd/wtWin/wtTux 1.19). A short note says
“Unencrypted – home network only”; the status line in the module settings shows the home network in yellow instead of
red. Public `http://` addresses stay blocked.

## 1.9.1 – 2026-09-26
API level 17, unchanged. **Bug fix:** fact values over several lines – above all notes with `CONT` lines – lost
their line breaks, so the lines ran together (“…seines Vaters.In der Familie…”). `facts[].value` now keeps line
breaks as `\n` and paragraphs as a blank line; single-line values are unchanged. Found by the desktop client's book.

## 1.9.0 – 2026-09-26
New fields and actions only; existing answers keep all their fields. Each addition raises the API level, so a client
can tell exactly which of them a server has.
- **Level 13 – `Relationship`** `?xref1=…&xref2=…`: how two people are related, the way webtrees' relationship chart
  finds it – the shortest paths through the families (at most 5), each with its steps (`person`, `relation`,
  `family`), the relationship `name` as webtrees words it and the `commonAncestors` at the top of the path. With
  pedigree collapse there are several paths of the same length. Privacy as in the chart; new error `chart-disabled`.
- **Level 14 – `call`, `chr`, `buri`, `occupation`** on every person: the call name (given name marked with `*`, or
  `_RUFNAME` as in GEDCOM-L), christening (`CHR`, else `BAPM`) and burial (`BURI`, else
  `CREM`) with date and place like `birth`/`death`, and the first occupation. For charts and lists that show more
  than birth and death without fetching each person.
- **Level 15 – `Pedigree?siblings=1`**: each ancestor carries `siblings`, the other children of the family its parents
  come from. For ancestor charts with siblings. Without the parameter the answer is unchanged.
- **Level 16 – `Pedigree` allows 12 generations** (was 7), for large ancestor charts. `generations` in the answer
  reports the depth actually delivered, so a client sees when an older module stopped at 7.
- **Level 17 – `Export?page=…`**: the whole visible tree, page by page – individuals with all facts and media, then
  families, linked by xref only. For lists and books in the desktop client. Privacy is webtrees' own: whoever
  appears in a family or chart appears here, hidden records as placeholders without facts, following the tree
  setting “show private relationships”.

## 1.8.0 – 2026-09-26
API level 12. New fields only; existing answers keep all their fields.
- **`Individual.stepFamilies`**: the families of the parents with other partners – their children are the
  half-siblings. Same form as `parentFamilies`, plus `parent` (the shared parent); `spouse` is the other partner.
  webtrees shows the same in its "Families" tab.
- **`hasParents`, `partnersCount`, `childrenCount`** for the person and everyone in its parent, spouse and step
  families (`Individual` only, not in lists or search): whether a view can expand from there without fetching each
  person. Suggested by Andreas Scharf for his own app.
- **`Descendants` allows 10 generations** (was 4), for printable descendant charts in the desktop client. The answer
  keeps its form; `generations` reports the depth actually delivered, so clients can tell an older module (4) and
  fetch the rest piece by piece.

## 1.7.0 – 2026-09-23
API level 11.
- **`Bookmarks`** (GET) and **`Bookmarks`** (POST `{ xref, add }`): a bookmark list of persons per signed-in user and
  tree. Stored as a webtrees user preference – no extra module, nothing in the GEDCOM, no pending change. The
  desktop client wtWin shows it as "Merkliste"; any client may use it. Guests get `not-logged-in`.

## 1.6.1 – 2026-09-23
**Bug fix – please update.** Since 1.5.0 the `spouse` of a family in the Individual answer could be wrong: the loop that
collects the children's marriages overwrote it, so the app showed the partner of the last child (e.g. a son-in-law)
instead of the actual spouse. `husband`/`wife` were always correct. API level 10, unchanged.

## 1.6.0 – 2026-09-23
API level 10, unchanged. Two additions for the desktop client; existing answers keep all their fields.
- **`given` and `surname`** on every person (surname including its prefix, e.g. "de' Medici"), for register-style names
  "Surname, Given" in the desktop client. Empty for private persons or unknown names.
- **`Pedigree` allows 7 generations** (was 6), for the navigator of the desktop client. API level unchanged; older clients keep asking for up to 6.

## 1.5.1 – 2026-09-23
API level 10, unchanged. Only a link has changed.
- **The app's repository is now [app4webtrees](https://github.com/thobgg/app4webtrees).** The download button on
  the “App” page points there. The Android app keeps its name wtAnd; a desktop client for Linux and Windows is in
  the works. The old address still forwards, so older versions of this module keep working.

## 1.5.0 – 2026-09-22
API level 10. One new field; existing answers keep all their fields.
- **`spouseFamilies[].children[].marriages`**: the marriages of each child – `family`, `spouse` (name, empty if
  private), `date`, `place`; `date` is `null` for an undated marriage. wtAnd 1.16 lists a son's or daughter's
  wedding in the parent's timeline, next to the births of the children.

## 1.4.0 – 2026-09-22
API level 9. One new field; existing answers keep all their fields.
- **`media[].path`**: the file's path inside the tree's media folder (`Familienfotos/hochzeit-1928.jpg`),
  `null` for media linked by URL. Lets an app name the same file to another module – wtAnd 1.13 uses it to edit
  the EXIF details of a person's photo through the [Sammlungen](https://github.com/thobgg/webtrees-sammlungen)
  module, the way it already does for archive pictures.

## 1.3.2 – 2026-09-21
- **Fix: the app could not connect after the 1.3.0 rename.** webtrees names a custom module after its folder
  (`_api4webtrees_`) and ignores what `setName()` in the module says. So the address did change with 1.3.0 after
  all – contrary to what its entry below claims – and the module's own name check (language switch, tree
  restriction) silently stopped matching. The module now uses the folder-derived name everywhere. Addresses are
  `…/module/_api4webtrees_/<Action>[/<tree>]`; wtAnd 1.7 knows both names and picks the one the server answers to.
- **Module settings survive the rename.** webtrees stores them under the module name, so after the update the
  tree restriction and a second app were gone. On first run under the new name the module copies its settings and
  access levels from `_webtreesand-api_`. The old entry stays listed under *Modules → Deleted modules* until you
  remove it there.

## 1.3.1 – 2026-09-21
- **Fix: `Anniversaries` stops working on webtrees 2.3.** In 2.2 `Registry::timestampFactory()->now()` returns a
  `Timestamp`, which has `julianDay()`. From 2.3 it returns a `CarbonImmutable`, where that call throws
  “Method julianDay does not exist.” Today's Julian day is now computed with the Gregorian calendar class that
  webtrees ships and uses itself, which works on both versions. Found and fixed by Andreas Scharf.
- **Fix: language files other than `en.php` were never loaded.** `customTranslations()` returned English for every
  language except German, so a contributed translation had no effect. It now takes `resources/lang/<tag>.php`,
  falls back to the language without the region (`nl-BE` → `nl`) and only then to English.
- **Dutch translation**, contributed by TheDutchJewel – which is how the loader bug came to light.
- `build-release.sh` now compares the keys of every language file against `en.php` and names stale and missing
  ones. A stale key falls back to German without a word of warning, and nobody notices.

## 1.3.0 – 2026-09-21
- **Renamed.** The module is now `api4webtrees`, the app `wtAnd`. Only names and texts have changed – the API level
  stays 8, every address and every answer is unchanged, and the module keeps its settings.
  **When updating, delete the old `modules_v4/webtreesand-api` folder first**; otherwise the same module lies in
  `modules_v4` twice.
- **No more “App” menu entry.** Instead, signed-in users see a note “The family tree on your phone” at the top of the
  page until their app is connected (`Pair`, or the app calling `Info`) or they click *Do not show again*. After that,
  a footer link “App for Android” leads to the “App” page. Only in enabled trees.
- The settings page explains the sign-in QR code and links to the “App” page of every enabled tree.

## 1.2.0 – 2026-09-19
API level 8. New fields and actions only; existing answers keep all their fields.
- **`Places?q=`**: place names of the tree as suggestions while typing (editors only, up to 20), searched per level
  like webtrees' own autocomplete: `Wien, Ö` finds “Wien, Österreich”.
- **Dates in GEDCOM form:** every fact date (`facts[].date`) now carries `gedcom` (`"ABT 1850"`, `"9 NOV 1957"`)
  next to the display `text`. Clients can pre-fill an edit form without translating the display back.
- **Photos:** each entry in `media[]` of `Individual` and `Family` carries `factId` and `primary`. New actions
  `UnlinkMedia` (remove a photo from a person; the media object stays) and `PrimaryMedia` (make a photo the main one,
  which webtrees takes from the first linked image).
- **`Link`**: links two existing people as child, spouse, father or mother – the counterpart to `Unlink`, with the
  same family rules as `AddIndividual`.
- **`AddIndividual` with `facts`**: further facts (occupation, residence, note …) are stored together with the new
  person in one step; if one of them is invalid, nothing is created.
- **`Individuals?scope=all`**: every search word must appear somewhere in the person's visible facts, not only in the
  name (`Huber Wien`). Facts the user may not see are not searched.
- **`Info.trees[].lastChange`**: number of the latest change in the tree, so that clients can tell whether cached data
  is still current.

## 1.1.0 – 2026-09-18
A second app next to wtAnd; the API level stays 7, the JSON answers do not change.
- **Settings: “Another app (optional)”.** A manager can enter a second app that follows the same interface – name,
  download addresses for Android and iPhone/iPad (https only) and the scheme of its connect link. With a name entered,
  the “App” page offers both downloads, and “Connect” shows one button per app; the QR code leads to the “Connect”
  page, which then lets the person choose instead of forwarding at once. The one-time code is the same for both and
  is used up by whichever app redeems it. wtAnd stays first and remains the default; with the fields empty
  nothing changes.
- The connect link is now documented as a contract for other apps: `<scheme>://connect?url=…&code=…&tree=…&user=…`,
  redeemed with `POST Pair {code}`.

## 1.0.0 – 2026-09-18
Hardening after a security review of the module; the API level stays 7, nothing changes for clients that use the
documented fields.
- The one-time code of the “Connect” QR code travels in the URL fragment (`#code=…`) instead of the query string:
  it no longer reaches the web server and therefore no access log. The “Connect” page builds the app link in
  JavaScript and removes the fragment from the browser history.
- `Fact`: the GEDCOM of one fact may contain only one level-1 line; every further line must be a sub-line (levels 2–9)
  with a valid tag (`invalid-gedcom`). This closes a gap where the raw `gedcom` field could smuggle in further
  level-1 lines (`FAMS`, `OBJE`, `RESN`, …) past the `link-tag-not-allowed` rule. Values, places and notes of the
  form `@X@` are rejected (`invalid-value`) – for GEDCOM they would be pointers, not text. A `NAME` needs its surname
  between exactly two slashes and no `@` (`invalid-name`).
- `AddIndividual`: slashes and `@` are removed from given names and surnames; places of the form `@X@` are rejected.
- `Media`: the `folder` parameter is gone – webtrees ignored it anyway (`auto=1` stores the file under its SHA-1 name
  directly in the tree's media folder). The README says so now.
- Cosmetic: the “admin only” check in the middleware compares case-insensitively, like webtrees itself.
- `Pending` no longer fails with “Invalid GEDCOM record” when a record was created and deleted again while both
  changes are still pending; the entry is listed with name and type taken from the raw GEDCOM.
- Code split by task: the module class stays the entry point, `src/` holds the pages, the read and write endpoints,
  the JSON builders and the pure GEDCOM text helpers. English texts moved to `resources/lang/en.php`.

## 0.8.0 – 2026-09-17
- **Settings page** in the control panel (wrench icon in the module list): install the app (QR code), choose **which
  family trees the app may reach**, jump to the “App” page of a tree to connect, and see the status (https, upload limit).
- Trees that are not enabled cannot be reached through this module at all – for any user, whatever their rights in
  webtrees (error `tree-disabled`, API level 7); the “App” menu entry is hidden there too. Default: all trees, as before.

## 0.7.0 – 2026-09-17
- New page **“App”** (menu entry for signed-in users): install the app (link + QR code) and **connect it to your
  account with one tap** – no address, no password to type. The QR codes are generated on the server (TCPDF /
  tc-lib-barcode, both shipped with webtrees).
- API level 6: `Pair` redeems the one-time code (valid for 10 minutes, once, only over https; only its hash is stored).

## 0.6.0 – 2026-09-17
- API level 5: moderation for moderators and managers – `Pending` (records with pending changes), `Accept`,
  `Reject` (one record, or the whole tree without `xref`); `Info.trees[]` gains `canModerate` and `pending`.
- `Info.maxUpload`: the largest upload this server accepts (PHP `upload_max_filesize` / `post_max_size`), so that
  clients can shrink photos to fit.

## 0.5.0 – 2026-09-17
- API level 4: `Anniversaries` (births, marriages and deaths of the next days), `DeleteRecord` (hands over to
  webtrees' own delete logic, including removing links and empty families), `Unlink` (remove a person from a
  family, both records stay).
- Place coordinates fall back to webtrees' location table when the fact itself carries none.

## 0.4.1 – 2026-09-17
- API level 3: `?lang=de` (or `en-GB`, …) selects the language of labels, dates and relationship names for
  that one answer. The session and the user's language preference are left alone. Without it, a client
  running in German showed “Occupation” when the webtrees account was set to English.

## 0.4.0 – 2026-09-17
- API level 2: `MediaList` (photo overview), `Individual.relationship` (“great-grandmother” relative to
  `relativeTo` or the user's own record), `Pedigree.ancestors[].hasParents` (expand a branch upwards),
  `Info.trees[].individuals`, `facts[].known` (vendor tags webtrees has no definition for).
- Family records no longer list their `HUSB`/`WIFE`/`CHIL` links as facts.
- README: recommendation to use one media folder per tree.

## 0.3.0 – 2026-09-17
- Module description is translatable (German source, English for all other languages).
- Update notice in the webtrees control panel (`latest-version.txt`).
- Friendlier labels for vendor tags such as `_INET`.

## 0.2.1 – 2026-09-17
- Domain errors are returned as HTTP 200 with `{"ok":false,"error":…,"status":…}`: many web servers
  (e.g. Synology Web Station) replace the body of 4xx/5xx answers with their own error page.

## 0.2.0 – 2026-09-17
- Write access: `Fact`, `DeleteFact`, `AddIndividual`, `Media`, plus `Tags`.
- People list sorted by primary name (married names no longer change the sort position).

## 0.1.0 – 2026-09-17
- Read access: `Info`, `Individuals`, `Individual`, `Family`, `Pedigree`, `Descendants`.
