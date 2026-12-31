#!/usr/bin/env python3
"""API-Manifest: erzeugt docs/openapi.json und docs/API.md.  Aufruf: python3 tests/manifest.py

Die Beschreibungen stehen hier von Hand (ROUTEN). Die Antwortschemas werden NICHT abgeschrieben, sondern aus echten
Antworten abgeleitet: Das Skript baut die Testumgebung (umgebung.py), ruft jede Route als Gast, Mitglied, Bearbeiter
und Admin auf und fasst die Antworten zu einem Schema zusammen. test_api.py prueft danach jede Antwort gegen das
Manifest - aendert sich eine Antwort, ohne dass das Manifest neu erzeugt wurde, wird ein Test rot.
"""
import base64
import datetime
import hashlib
import json
import os
import re
import sys
import urllib.request
import uuid

import test_api
import umgebung

HIER = umgebung.HIER
DOCS = os.path.join(umgebung.MODUL, "docs")
OPENAPI = os.path.join(DOCS, "openapi.json")
ROUTE = "/module/_api4webtrees_/{action}"

ROLLEN = {"visitor": "anyone (visitors see only what webtrees shows them)", "member": "signed in, member of the tree",
          "editor": "editor of the tree", "moderator": "moderator of the tree", "manager": "manager of the tree",
          "admin": "site administrator"}

P = lambda name, beschreibung, typ="string", pflicht=False: {  # noqa: E731
    "name": name, "in": "query", "required": pflicht, "description": beschreibung, "schema": {"type": typ}}
XREF = P("xref", "Record identifier, e.g. `I123`", pflicht=True)

# Routen, die ein Bild statt JSON liefern
BILDROUTEN = {"Portrait"}
DATEIROUTEN = {"Extract"}

# (Methode, Aktion, mit Baum, Stufe, Rolle, Kurzbeschreibung, Parameter, Rumpf)
ROUTEN = [
    ("get", "Info", False, 1, "visitor",
     "Entry point: versions, API level, signed-in user, the trees this user can see (with role and rights), "
     "CSRF token for POST requests and the largest accepted upload.", [], None),
    ("get", "Individuals", True, 1, "visitor",
     "List of individuals, sorted by name, 50 per page. `q` filters by name – every name of a person, including "
     "married names and the nickname (`2 NICK`); with `scope=all` the words may appear anywhere in the visible data "
     "(place, year, occupation …). From level 51 `surnames=1` answers with the surnames instead (`total` and `surnames`, "
     "each with `surname` and `count`; main name only, and only individuals whose name the user may see – for an index "
     "of names without loading everyone), and `surname` lists the individuals with exactly this surname (empty: no "
     "surname). Also from level 51, in every individual summary `birth.tag` and `death.tag` name the event the date "
     "comes from (`BIRT`, else `CHR`, `BAPM`; `DEAT`, else `BURI`, `CREM`), so a client can write “baptised” instead "
     "of “born”.",
     [P("q", "Search words"), P("page", "Page, from 1", "integer"), P("scope", "`all`: search all visible data"),
      P("surnames", "`1`: surnames with counts instead of individuals"), P("surname", "Only individuals with this surname"),
      P("parents", "`1` (level 61): each individual with `fatherXref` and `motherXref`")], None),
    ("get", "Families", True, 56, "visitor",
     "List of families like the webtrees list “Families”, 50 per page: both spouses as individual summaries, the "
     "marriage and the number of children. Without `surname` all families, sorted by the husband's name, then the "
     "wife's (families without a husband first). With `surname` the families in which the husband or the wife has "
     "this surname – the same choice of individuals as `Individuals?surname=`. A page can hold fewer than 50 "
     "entries, because families the viewer may not see are left out; `nextPage` is `null` on the last page.",
     [P("page", "Page, from 1", "integer"), P("surname", "Only families of individuals with this surname")], None),
    ("get", "Individual", True, 1, "visitor",
     "One individual with facts, parent/spouse/step families, media and – with `relativeTo` – the relationship "
     "to another individual. A further name is an ordinary `NAME` "
     "fact; its kind (birth name, married name …) is the fact's `type` (`2 TYPE`) with `typeLabel`.", [XREF, P("relativeTo", "Relationship relative to this individual (default: own individual)")], None),
    ("get", "Family", True, 1, "visitor", "One family with spouses, children and facts.",
     [P("xref", "Family identifier, e.g. `F12`", pflicht=True)], None),
    ("get", "Pedigree", True, 1, "visitor",
     "Ancestors as a list with Kekulé numbers (1 = root, 2 = father, 3 = mother …), up to 12 generations; "
     "`siblings=1` adds each ancestor's siblings.",
     [XREF, P("generations", "1–12, default 4", "integer"), P("siblings", "`1`: include siblings (level 15)", "integer")], None),
    ("get", "Descendants", True, 1, "visitor", "Descendants as a nested tree, up to 10 generations.",
     [XREF, P("generations", "1–10, default 3", "integer")], None),
    ("get", "Relationship", True, 13, "visitor",
     "How two individuals are related – shortest paths through the families like the webtrees chart "
     "“Relationships”, at most 5; each path with its name (what `xref2` is to `xref1`), the common ancestors and the "
     "steps. With `recursion` also detours, like “Find all possible relationships” in the chart: the number of "
     "families the search may avoid at the same time, limited by the tree's setting; then at most 20 paths, the "
     "shortest first.",
     [P("xref1", "From", pflicht=True), P("xref2", "To", pflicht=True), P("ancestors", "`1`: only via common ancestors", "integer"),
      P("recursion", "0–99, default 0: also detours (level 54)", "integer")], None),
    ("get", "Export", True, 17, "visitor",
     "The whole visible tree page by page (250 records): first individuals, then families, linked by identifiers "
     "only. Individuals and families that are linked but not visible come as placeholders (`private: true`).",
     [P("page", "Page, from 1", "integer")], None),
    ("get", "Sources", True, 18, "visitor",
     "All sources the viewer may see, sorted by title: title, author, publication, abbreviation, first repository "
     "with call number, and how many individuals and families cite them (`uses`).", [], None),
    ("get", "Notes", True, 57, "visitor",
     "All shared notes the viewer may see, like the webtrees list “Shared notes”, sorted by title: the first line as "
     "`title` and how many individuals, families, sources and media objects refer to each (`counts`).", [], None),
    ("get", "Note", True, 57, "visitor",
     "One shared note with its text and the individuals, families, sources and media objects that refer to it – only "
     "those the viewer may see, at most 1000 each (`moreIndividuals`, `moreFamilies`, `moreSources`, `moreMedia`).",
     [P("xref", "Note identifier, e.g. `N1`", pflicht=True)], None),
    ("get", "Gedcom", True, 60, "visitor",
     "The GEDCOM text of one record, for viewing: an individual, family, source, repository, shared note, media object "
     "or any other record of the tree. Who gets it is decided as in webtrees, which offers the GEDCOM text to "
     "administrators of the site and – when the tree preference “Allow users to see raw GEDCOM records” is on – to "
     "everyone who may edit the record; all others get `gedcom-hidden`. `Info.trees[].showGedcom` tells in advance. "
     "The text is filtered by webtrees for the viewer, as in an export: lines the viewer may not see and links to "
     "records the viewer may not see are left out. From level 66 a record with a pending change is shown in its "
     "new state (before, the old and the new version of a changed fact stood side by side), and `POST Gedcom` writes "
     "a record back.",
     [P("xref", "Record identifier, e.g. `I1`, `F1`, `S1`", pflicht=True)], None),
    ("get", "Repository", True, 55, "visitor",
     "One repository (archive): name, address, phone, e-mail, web address, notes and the sources that refer to it, "
     "sorted by title, in the form of `Sources` (at most 1000; `moreSources`).",
     [P("xref", "Repository identifier, e.g. `R1`", pflicht=True)], None),
    ("get", "Source", True, 18, "visitor",
     "One source with text, notes, media, repositories and who cites it: individuals and families with the facts "
     "that carry the citation (at most 1000 each; `moreIndividuals`, `moreFamilies`). From level 68 `data` tells what "
     "the source records (`1 DATA`): kinds of events, period, place and the responsible agency.",
     [P("xref", "Source identifier, e.g. `S12`", pflicht=True)], None),
    ("get", "Repositories", True, 18, "visitor", "All repositories (archives) the viewer may see, with address and how many sources refer to them.", [], None),
    ("get", "MediaList", True, 2, "visitor", "All media objects, newest first, 60 per page, with up to three linked names. "
     "From level 66 `q` keeps only media objects whose title or file name contains the text (case-insensitive, like the "
     "filter of the webtrees media list) – to pick an existing image for `POST Media` with `media`; the answer then "
     "repeats it as `query`.",
     [P("page", "Page, from 1", "integer"), P("q", "Only media objects whose title or file name contains this text (level 66)")], None),
    ("get", "Anniversaries", True, 4, "visitor",
     "Birthdays, weddings and deaths in the next `days` days. At most 100 entries: per day living people first, "
     "then round anniversaries (25, 50 …); `total` and `more` tell whether there were more (since 1.9.6). "
     "A fact whose date is written in another calendar (Jewish, Julian …) is found on the day it falls in that calendar; "
     "since level 43 `date.calendar` names the calendar (`gregorian`, `julian`, `jewish`, `french`, `hijri`, `jalali`, `roman`) "
     "and `date.gedcom` is the date as stored, e.g. `@#DHEBREW@ 15 TSH 5700` – so an app can tell two entries of the same "
     "event in two calendars apart.",
     [P("days", "1–60, default 14", "integer")], None),
    ("get", "Calendar", True, 58, "visitor",
     "The events of a day, a month or a year, like the calendar of webtrees and computed by the same functions. "
     "`view=day`: the anniversaries that fall on this day; `month`: the same for every day of the month; `year`: the "
     "events that took place in this year. Gregorian calendar – an event written in another calendar is found on the "
     "day it falls. Ordered by day and date of the event. Day and year view: at most 1000 entries. Month view: at "
     "most 40 per day, so the month stays complete to its last day – where a day has more, living people come "
     "first, then round anniversaries (25, 50 …), then the oldest events; `perDay` names the full number of each "
     "day, and `view=day` returns the whole day. `total` and `more` tell whether there were more. The entries have "
     "the form of `Anniversaries`, with `day` instead of `inDays`.",
     [P("view", "`day` (default), `month` or `year`"), P("year", "1–9999, default: this year", "integer"),
      P("month", "1–12, default: this month", "integer"), P("day", "Day of the month, default: today", "integer"),
      P("events", "Only these events, e.g. `BIRT MARR DEAT`; default: all except those webtrees leaves out (residence, census, notes …)"),
      P("of", "`living`: only living individuals (families: both spouses); `recent`: only the last 100 years"),
      P("sex", "`M` or `F`: only individuals of this sex")], None),
    ("get", "Statistics", True, 59, "visitor",
     "The numbers of the webtrees chart “Statistics”: individuals by sex and living/deceased, births, deaths, "
     "marriages and divorces (totals and per century), families and children, records by kind. Counted by webtrees' "
     "own counting class and therefore as there: all records of the tree, also those the viewer may not see – the "
     "answer names no individual. Only when the chart “Statistics” is available to the user (`chart-disabled` "
     "otherwise). The most common surnames come from `Individuals?surnames=1`. From level 61 `part` returns the rest "
     "of the page instead, in the three parts in which webtrees loads it: `individuals` (first and last birth and "
     "death, lifespans, the oldest individuals, common given names), `families` (first and last marriage and divorce, "
     "age at marriage, children) and `other` (events, media by type, records with sources, the "
     "most common places). Privacy as on the page of webtrees: the whole tree is counted, a record the viewer may "
     "not see is not named (`null`). Not part of it, because webtrees offers them only as finished HTML: length of "
     "the marriages, age difference between spouses, families with the most grandchildren. Also not part of it: "
     "age of the parents at the birth of a child and the greatest age difference between siblings – webtrees' queries "
     "for them take minutes on a tree of 10,000 individuals.",
     [P("part", "`individuals`, `families` or `other` (level 61): this part of the page instead of the totals")], None),
    ("get", "Search", True, 61, "visitor",
     "The three searches of webtrees, done by its own search service in the tree of the route. `mode=general` "
     "(default): the words of `q` (words in double quotes stay together) in individuals and families or in the kinds "
     "named in `in`; every kind answers with a list in the form of its list route (a family names its spouses only "
     "with `xref` and `name`) and `more` tells per kind whether "
     "there were more than 1000. A record is found only through text the viewer may see. `mode=phonetic`: "
     "individuals whose given name, surname or place sounds like `firstname`, `lastname`, `place` (Russell or "
     "Daitch-Mokotoff). `mode=advanced`: individuals by the fields of the webtrees page “Advanced search” – "
     "`fields[INDI:NAME:SURN]=…`, with `modifiers[…]` for names (`EXACT`, the default, `BEGINS`, `CONTAINS`, `SDX`) "
     "and dates (`0`, the default, `1`, `2`, `5`, `10`, `20` years before and after); a place field takes the name "
     "of the place. `mode=fields` lists these fields with label, kind (`name`, `date`, `place`, `text`) and whether "
     "the webtrees form shows them from the start, and the modifiers with their labels – for a form of one's own. "
     "Phonetic and advanced answer with `total`, `more` and `individuals` (individual summaries, sorted by name, at "
     "most 1000). Searches by visitors are written to the search log of webtrees, as its own pages do. Errors: "
     "`invalid-value` (unknown mode, kind, field or modifier), `too-many-results` (webtrees gives up on too many "
     "hits).",
     [P("mode", "`general` (default), `phonetic`, `advanced` or `fields`"),
      P("q", "General: search words"),
      P("in", "General: kinds, comma-separated – `individuals`, `families`, `sources`, `repositories`, `notes`, "
              "`locations` (`_LOC` records); default `individuals,families`"),
      P("firstname", "Phonetic: given name"), P("lastname", "Phonetic: surname"), P("place", "Phonetic: place"),
      P("soundex", "Phonetic: `Russell` (default) or `DaitchM`"),
      P("fields[…]", "Advanced: value per field, e.g. `fields[INDI:BIRT:DATE]=1850`"),
      P("modifiers[…]", "Advanced: modifier per name or date field")], None),
    ("get", "Submitters", True, 61, "visitor",
     "All submitters (`SUBM` records) the viewer may see, like the webtrees list “Submitters”, sorted by name. webtrees "
     "keeps submitters confidential by default (privacy of the tree, `SUBM`), then only managers see them.", [], None),
    ("get", "Submitter", True, 61, "visitor",
     "One submitter: name, address, phone, e-mail, web address, notes and the individuals and families that refer to "
     "it – only those the viewer may see, at most 1000 each (`moreIndividuals`, `moreFamilies`).", [XREF], None),
    ("get", "Stories", True, 61, "visitor",
     "The texts of the webtrees module “Stories”. Without `xref` the list of the tree, as the module's own list: "
     "`id`, `title`, `languages` and `person` (individual summary). With `xref` the stories of this individual, each "
     "with `body` instead of `person` – HTML as written by the manager, as shown in the tab “Stories”. Only stories of individuals "
     "the viewer may see and, when a story is limited to languages, only in the language of the request. The tab and "
     "the list are released separately in webtrees (module access for tabs and menus; by default for nobody): "
     "`stories-disabled` where the module is not available to the user.",
     [P("xref", "Individual; without it the list of the tree")], None),
    ("get", "Reports", True, 61, "visitor",
     "The reports webtrees offers this user in this tree, sorted by title, each with what it asks for – read from the "
     "report's XML template as the webtrees page “Report setup” does, for a form of one's own. `inputs[]`: `name`, "
     "`label`, `type` (`text`, `checkbox`, `select`), `lookup` (`INDI`, `FAM`, `SOUR`, `DATE` or empty: what a text "
     "field expects), `default` and for a select the `options` with `value` and `label`. webtrees itself generates "
     "the report: open `runUrl` with `vars[<name>]=…` for every input, `format` (one of `formats`) and `destination` "
     "(one of `destinations`) in the user's session.", [], None),
    ("get", "Home", True, 61, "visitor",
     "What the manager wrote on the home page of the tree: `news` – the articles of the block “News”, newest first, "
     "with `id`, `subject`, `body` and `updated` (ISO 8601) – and `htmlBlocks` – the HTML blocks in the order of the "
     "page with `id`, `location` (`main` or `side`), `title` and `html`. Only blocks that are on the home page of this "
     "tree and that webtrees shows the user; an HTML block limited to languages only in the language of the request; "
     "embedded statistics (`#totalIndividuals#` …) are filled in by webtrees. `news` is `null` when the block is not "
     "on the page. `subject`, `body` and `html` are HTML as written by the manager.", [], None),
    ("get", "Faq", True, 62, "visitor",
     "The entries of the webtrees page “FAQ”, in the order of the page: `id`, `header` and `body` (HTML as written by "
     "the manager) – those for all trees and those of this tree; an entry limited to languages only in the language "
     "of the request. `faq-disabled` where the module is switched off or its menu is not released to the user.", [], None),
    ("get", "Bookmarks", True, 11, "member", "The signed-in user's bookmarks in this tree. From level 30 they are webtrees' own favourites "
     "(table `favorite`, block “My favourites” on “My page”): `data` the user's, `treeFavorites` the tree's (set by managers), "
     "each person with `note`. Bookmarks from the old user setting (levels 11–29) are taken over once.", [], None),
    ("get", "Pending", True, 5, "moderator", "Records with pending changes.", [], None),
    ("get", "Tags", True, 1, "visitor", "Facts and events the client may offer for adding, with labels. With `all=1` (level 48) "
     "the list goes on with everything else webtrees knows for an individual or a family (adoption, first communion, will, "
     "property, marriage contract …): the entries of the short list first (`common: true`), the others sorted by label "
     "(`common: false`). Left out is what has its own way (name, sex, source citation, associates, restriction, links, media, "
     "research tasks), the LDS ordinances, identifiers of other systems (AFN, RFN, RIN, SSN) and pointers to other records. "
     "The switches with which an administrator hides entries in webtrees' own forms do not apply. For `INDI` the answer also "
     "carries `nameTypes` (values for `2 TYPE` at a name: `BIRTH`, `MARRIED`, `AKA`, `ESTATE` …) and `pedigrees` (values for "
     "`pedigree`), each as `{value, label}` from webtrees.",
     [P("type", "`INDI` or `FAM`", pflicht=True), P("all", "`1`: the full list with `common`, `nameTypes`, `pedigrees` (level 48)")], None),
    ("get", "Places", True, 8, "editor",
     "Place suggestions while typing, like webtrees' own autocomplete. `Berlin, Deu` searches per level. "
     "With `list=1` (level 21, visitor): every place at a visible fact – as written there – with the number of "
     "events, individuals and families, coordinates and their origin (`location`: the GEDCOM-L `_LOC` record, "
     "`mapData`: webtrees' geographic data, `event`: `MAP` at a fact), the `_LOC` record and its GOV identifier. From level 27 "
     "also `type` (the `_LOC` record's TYPE: farm, house, parish …; with several dated TYPE lines the last one) and, since 1.18.1, "
     "`govType` (the GOV type number from `2 _GOVTYPE`, GEDCOM-L: 24 farm, 87 mill, 55 village …) and places that exist only as a `_LOC` in the GEDCOM-L "
     "hierarchy (`1 _LOC @parent@`, e.g. a farm without recorded residents) with 0 events. From level 32 `unlinked`: events at the "
     "place without the pointer `3 _LOC` (other programs such as the Online-OFB farm list find the `_LOC` only through it).",
     [P("q", "Beginning or part of the place name"), P("list", "`1`: list of all places (level 21)", "integer")], None),
    ("get", "Place", True, 21, "visitor",
     "One place: levels, sub-places one level down, coordinates with origin, the `_LOC` record (GOV identifier, "
     "coordinates, notes, sources, media) and the individuals and families with their events at this place "
     "(at most 1000 each). The `_LOC` record is found like the Ortsregister module does: `3 _LOC` at the events, "
     "the module's binding, its GOV identifier, the leaf name if unique on both sides. From level 27 the `_LOC` record also "
     "carries `type` (TYPE, the last of several dated ones), `govType` (`2 _GOVTYPE`, since 1.18.1), `parents` (the GEDCOM-L hierarchy `1 _LOC @parent@` with pointer type and date) and `events` "
     "(`1 EVEN` at the place: fire, rebuilding, change of ownership … with type, date, notes, sources); `children` are "
     "merged from webtrees' place table and the `_LOC` hierarchy, each with `location`, `type` and `govType`. A place that exists only "
     "as a `_LOC` in the hierarchy is answered with 0 events. From level 32 `unlinked`: events here without `3 _LOC`. "
     "`not-found` if neither a visible event nor a `_LOC` names the place.",
     [P("name", "The place as written at the event, e.g. `Kortau, Allenstein`", pflicht=True)], None),
    ("post", "Place", True, 22, "editor",
     "Save a place's data in its GEDCOM-L `_LOC` record – created if there is none. Only the parts named in the body are "
     "replaced; sources, media and unknown lines of the `_LOC` stay. If the leaf name is not unique in the tree, the events "
     "at the place get the pointer `3 _LOC @L1@` (`linked`: how many); with `linkEvents: true` (level 32) every event at the "
     "place without a pointer gets it. `mapData: true` also writes the coordinates to "
     "webtrees' geographic data (site administrators only) – webtrees' own maps read only those and `MAP` at the events.",
     [], "`{name, gov?, lat?, lng?, note?, media?, mapData?, postalCode?, region?, country?, shortName?, type?, govType?, adminId?, adminIdType?, otherNames?, parent?, linkEvents?}` – `lat`/`lng` together, `null` removes the coordinates; "
     "`media` replaces the linked media objects (upload new ones with route Media and the `_LOC` identifier). `type` (level 27) sets the "
     "`_LOC` record's TYPE – only the value of the latest TYPE line changes, its `_GOVTYPE`, date and sources and older dated TYPE lines stay (1.18.1), empty removes all TYPE lines –, `govType` (level 32) sets or (`null`) removes the GOV type number `2 _GOVTYPE` of the latest TYPE; "
     "without `govType` an existing one stays. `adminId` with `adminIdType` (level 53) sets an administrative identifier `1 _AIDN` with `2 TYPE` (`AGS`, `INSEE` …): only the value of the latest identifier of this type changes, its date and sources and all other identifiers stay; without one of this type a new one is added, empty removes those of this type. `otherNames` (level 53), a list of `{value, date?, lang?, abbr?}`, replaces all `1 NAME` lines of the `_LOC` after the first (earlier names, names in other languages; `date` in GEDCOM form, e.g. `FROM 1816 TO 1945`); the first name is the one the place has in the tree and stays, a further name whose value is unchanged keeps its other sub-lines (sources, notes), an empty list removes them. `parent` the identifier of the superior `_LOC` (`1 _LOC @parent@`): from level 32 only the current political "
     "pointer changes (undated, else the latest open-ended one; its date and sources stay), earlier dated pointers and church/geographic ones stay, "
     "a new pointer gets `2 TYPE POLI`; `null` detaches only the current one (up to level 31 all pointers were replaced); "
     "with `parent` a place without events may be created (a farm without recorded residents). "
     "Answer: `{ok, xref, pending, linked, mapData}`, status 201 when the `_LOC` was created."),
    ("post", "MediaObject", True, 23, "editor",
     "Change title and type of a media object (first file: `2 TITL`, `2 FORM` / `3 TYPE`); everything else stays.",
     [XREF], "`{title?, type?}` – type one of photo, document, certificate, book, newspaper, card, map, tombstone, audio, video, "
     "electronic, film, fiche, magazine, manuscript, painting, other; empty removes it."),
    ("post", "MyAccount", False, 25, "member",
     "Change the signed-in user's own display name, as under “My account” in the browser. Username, email and password "
     "stay with the browser.", [], "`{realName}`. Answer: `{ok, realName}`."),
    ("post", "StartPerson", True, 24, "member",
     "Set the start person. Without `forTree` the signed-in user's own default individual (as under “My account”; an empty "
     "`xref` removes it), with `forTree: true` the family tree's default individual (managers only). Route Info names per "
     "tree `startXref` – the individual webtrees starts with for this user, if visible – and `treeDefaultXref`.",
     [], "`{xref, forTree?}`. Answer: `{ok, startXref, defaultXref, treeDefaultXref}`."),
    ("post", "PlaceRename", True, 23, "editor",
     "Rename a place or merge it into another. Every event at `from` gets `to`; places below move along "
     "(`Kortau, Allenstein` → `Kortau, Olsztyn`). If `to` already exists it is a merge: the two `_LOC` records become one "
     "(gaps filled, notes, sources and media appended, differing GOV identifier or coordinates reported in `conflicts`) "
     "and the `3 _LOC` pointers point to it. Events the user may not edit (locked, confidential) stay and are counted in "
     "`skipped`. With `preview: true` nothing changes. Without automatic acceptance the changes are pending as usual.",
     [], "`{from, to, preview?}`. Answer: `{ok, preview, from, to, merge, records, events, subPlaces, skipped, "
     "location: {from, to, conflicts}, pending?}`."),
    ("post", "Merge", True, 29, "manager",
     "Merge two individuals: `xref2` is absorbed into `xref1`. Everything that pointed to `xref2` (families, sources, notes, "
     "media, associations) points to `xref1` afterwards, duplicate links are dropped, `xref2` is deleted – as webtrees' own "
     "merge does. Which facts stay is up to the client (`keep1`, `keep2`, fact ids); links (FAMC, FAMS, OBJE) always stay "
     "from both. With `preview: true` nothing changes: the answer lists both persons, their facts with a suggestion "
     "(`keep`: all of the first, from the second only what the first does not have word for word; `same` marks identical "
     "facts, `link` the ones that always stay), the records that link to `xref2` and `suggestions` – further pairs that are "
     "probably the same person too (father, mother, spouses and children with the same name). Without `preview` the merge "
     "is done and remembered: `mergeId` is the handle for `MergeUndo`. Only managers of the tree, like in webtrees. Without "
     "automatic acceptance the changes are pending as usual. From level 66 also two sources or two repositories (duplicates "
     "after an import) – webtrees merges every kind of record the same way: `type` (`INDI`, `SOUR`, `REPO`) and "
     "`record1`/`record2` (`{xref, type, name}`) are in every preview, `person1`/`person2` only for individuals, "
     "`suggestions` is empty for the others. What a source or repository has only once in webtrees (title, author, "
     "publication, abbreviation, text; name, address, phone …) is not suggested from the second record when the first "
     "has it; notes and repositories of both stay. Two records of different kinds give `different-types`; families, "
     "shared notes and media objects cannot be merged here (`not-found`, as before level 66 for everything but individuals).",
     [], "`{xref1, xref2, keep1?, keep2?, preview?}`. Answer (preview): `{ok, preview, type, record1, record2, person1?, person2?, "
     "facts1, facts2, links, suggestions}`; (merge): `{ok, preview, type, xref, removed, mergeId, records, pending}`."),
    ("post", "MergeUndo", True, 29, "manager",
     "Take a merge back. webtrees keeps every change with the old and the new text; the module remembered which changes "
     "belong to the merge and replays the old texts in reverse order – the deleted individual comes back under its old "
     "identifier, links point to it again. Only if none of the records was changed since: otherwise `changed-since` with "
     "the records in `changed`, and nothing is changed. Pending changes of the merge are rejected instead. With "
     "`preview: true` only the check is done. Without automatic acceptance the undo is pending as usual.",
     [], "`{id, preview?}`. Answer: `{ok, preview, xref, removed, records, pending?}`."),
    ("get", "Merges", True, 29, "manager",
     "The merges of this tree, newest first: who merged whom into whom and when, how many records were changed, and "
     "whether the merge was undone (`undone`: time or `null`). From level 66 `type` names the kind of the records "
     "(`INDI`, `SOUR`, `REPO`).", [], None),
    ("post", "Fact", True, 1, "editor",
     "Add or change a fact or event. Unmentioned sub-lines (sources, media …) are kept when changing. From level 32 a new or "
     "changed place gets the GEDCOM-L pointer `3 _LOC @L1@` when it belongs to exactly one `_LOC` record (pointers at other events "
     "with this place, the Ortsregister binding, or the `_LOC` name along its hierarchy); the same for places in AddIndividual and Link.",
     [XREF], "`{factId?, tag, value?, date?, place?, address?, note?, type?}` or `{factId?, gedcom: \"1 BIRT\\n2 DATE …\"}`. "
     "`type` (level 20) sets the fact's TYPE; for MARR in webtrees' form (civil → CIVIL, religious → RELIGIOUS, PARTNERS, COMMON LAW). "
     "`address` (level 33) sets the address `2 ADDR` of the event (lines as `3 CONT`), empty removes it; facts return it as `address`. "
     "`date` (level 44): keywords, months and calendar escapes are written in capitals (`abt 1865` → `ABT 1865`), text in brackets "
     "stays as entered (`INT 1900 (shortly after New Year)`), a date of only bracketed text is accepted; changing the date keeps "
     "its sub-lines (`3 TIME`), an empty date removes them with it. The same for dates in AddIndividual, AddSpouse and Citation. "
     "`nameParts` (level 46, only for `NAME`): `{prefix?, given?, nickname?, surnamePrefix?, surname?, suffix?, callName?}` written as stored "
     "(NPFX, GIVN, NICK, SPFX, SURN, NSFX, _RUFNAME); a part that is sent is set, `null` or empty removes it, a part not sent stays. With "
     "`nameParts` nothing is derived from `value`; without it GIVN, SURN and NSFX come from the value as before. "
     "`cause` and `age` (level 48) set `2 CAUS` and `2 AGE`, empty removes the line; the age is written the way webtrees does "
     "(`72Y 3M` → `72y 3m`, `stillborn` → `STILLBORN`). A further name (level 48): `{tag: \"NAME\", value: \"Anna /Meier/\", type: \"BIRTH\"}` – "
     "`type` with a value from `Tags` `nameTypes`; `Reorder` (`names`) puts it first. An event of the full `Tags` list without date, "
     "place or value is written as `1 WILL Y`. `tag` with `factId` (level 65) changes the kind of event, only within "
     "BIRT ↔ CHR ↔ BAPM, DEAT ↔ BURI ↔ CREM and MARR ↔ ENGA ↔ MARB: only the first line changes, everything below it "
     "(date, place, sources, notes, media, associates) stays; other fields may be sent along. The same tag as before "
     "changes nothing, any other tag gives `invalid-tag`. The notes of a source or repository are written with this route "
     "too: `xref` of the source or repository and `{gedcom: \"1 NOTE text\"}` adds a note (`2 CONT` for further lines, "
     "`1 NOTE @N1@` attaches a shared note), with `factId` from `noteFacts` (level 66) it changes one. "
     "Errors `invalid-name`, `invalid-tag`, `invalid-value`."),
    ("post", "Association", True, 20, "editor",
     "Write godparents, witnesses and other associates of a fact. `linked` replaces the linked individuals (`2 _ASSO` + "
     "`3 RELA`, written as webtrees does: `godparent`/`witness`; `other` needs `rela`); an individual already linked keeps "
     "its sub-lines (sources) and its RELA spelling when the role matches; `note` replaces its embedded note. `free` "
     "replaces people without a record, one line each as `2 _GODP` (godparents) or `2 _WITN` (witnesses) as in "
     "GEDCOM-L – old notes \"Paten: …\"/\"Trauzeugen: …\" on the fact are converted. `convertLevel1` moves the "
     "person's `1 ASSO` for individuals named in `linked` into the baptism. Parts not named stay. Answer: new `factId`.",
     [XREF], "`{factId, linked?: [{xref, role: godparent|witness|other, rela?, note?}], free?: [{text, role: godparent|witness}], convertLevel1?}`"),
    ("post", "Source", True, 18, "editor",
     "Create a source (no `xref`, `title` required) or change one (`xref`). Only the parts named in the body are "
     "replaced; media, further repositories and unknown lines are kept. Media are added with the route Media and `xref` of the source. "
     "From level 68 `data` writes what the source records (`1 DATA`), the field `GET Source` returns: `events` replaces "
     "the `2 EVEN` lines with their period and place, `agency` the `2 AGNC` line; a part that is not sent stays, an "
     "empty list or an empty text removes it, and `1 DATA` goes when nothing is left under it. `types` are tags "
     "(`[\"BAPM\", \"MARR\"]`) or the objects as read, `date` is GEDCOM text (`FROM 1700 TO 1750`) or the date object as "
     "read. Kept: the notes under `DATA` (`2 NOTE`), unknown lines under `DATA` and under an `EVEN`, and the lines "
     "under a place (`4 _GOV`, `4 _LOC` …) as long as the text of that place is in the new list – matched by the "
     "place, first at the same position, so removing or moving an entry does not lose them; a changed place drops "
     "them. A `DATA` section the user cannot see or change (`2 RESN`) is left alone. The edit form of webtrees "
     "offers 44 kinds of events (`app/Elements/EventsRecorded.php`); other tags are stored and shown, but webtrees "
     "drops them when the line is edited there. Errors: `invalid-value`, `invalid-date`.",
     [P("xref", "Source identifier when changing, e.g. `S12`")], "`{title?, author?, publication?, abbreviation?, text?, note?, repository?: \"R1\" | \"\", callNumber?, data?: {events?: [{types: [\"BAPM\"], date?, place?}], agency?}}`"),
    ("post", "Repository", True, 18, "editor", "Create a repository (no `xref`) or change one (`xref`). From level 63 "
     "also `address` (may have several lines), `phone`, `email` and `www`, the fields `GET Repository` returns: sent = "
     "set, `\"\"` = remove the line, left out or `null` = untouched. `name` is required when creating; when changing "
     "it may be left out if one of the other fields is sent (before level 63 it was always required). Only the first "
     "line of its kind is replaced – further phone numbers, structured address lines (`CITY`, `POST` …), notes and "
     "everything else of the record stay.",
     [P("xref", "Repository identifier when changing, e.g. `R1`")], "`{name?, address?, phone?, email?, www?}`"),
    ("post", "Note", True, 66, "editor",
     "Create a shared note (no `xref`) or change its text (`xref`) – the record `0 @N1@ NOTE`, in GEDCOM 7 `SNOTE`, as "
     "webtrees' own forms do. `text` may have several lines. When changing, only the text is replaced; everything else "
     "of the record (sources, restriction, reference numbers) stays. To attach the note to an individual, family, "
     "source or repository use `Fact` with `{gedcom: \"1 NOTE @N1@\"}`, to delete it `DeleteRecord`; `GET Note` reads "
     "it and names who refers to it. Errors `text-missing`, `invalid-value` (a text that is itself a pointer `@…@`).",
     [P("xref", "Note identifier when changing, e.g. `N1`")], "`{text}`. Answer: `{ok, xref, pending}`."),
    ("post", "Gedcom", True, 66, "editor",
     "Replace the GEDCOM text of a whole record – the counterpart of `GET Gedcom` and of “Edit the raw GEDCOM” in "
     "webtrees; a single fact is written raw with `Fact` and `gedcom`. Who may: as for `GET Gedcom` – administrators "
     "of the site, and when the tree preference “Allow users to see raw GEDCOM records” is on everyone who may edit "
     "the record; all others get `gedcom-hidden` (`Info.trees[].showGedcom` tells in advance). Send the text of "
     "`GET Gedcom` with your changes. The first line must stay as it is (identifier and record type; only the text of "
     "a shared note in it may change). Every further line must be `level TAG [value]` with levels that rise by at "
     "most one, otherwise `invalid-gedcom`; empty lines are dropped. What the lines mean is not checked, as in webtrees. "
     "Facts that `GET Gedcom` does not show this user are kept (they move to the end of the record), as webtrees "
     "does. If a fact the user sees lacks a link to a record the user may not see (e.g. the family of a confidential "
     "child), nothing is written and the answer is `hidden-links` – the link would be lost. The change stamp "
     "(`1 CHAN`) is set anew; a `CHAN` in the text is replaced. Text sent back unchanged writes nothing. Without "
     "automatic acceptance the change is pending as usual.",
     [XREF], "`{gedcom}`. Answer: `{ok, xref, pending}`."),
    ("post", "MediaFromFile", True, 18, "editor",
     "Media object for a file that already lies in the tree's media folder (e.g. a scan from the archive): returns the "
     "existing object's identifier or creates one, without linking it. `type` defaults to `document`.",
     [XREF], "`{file, title?, type?}`"),
    ("post", "Citation", True, 18, "editor",
     "Add, change, delete or move a source citation on a fact – or a general citation on the record (no `factId`). "
     "Only the parts named in the body are replaced; everything else on the citation and the fact is kept.",
     [XREF], "`{factId?, index?, delete?, moveTo?, source?: \"S1\" | free text, page?, quality?: 0-3, date?, text?, note?, media?: [\"M1\"]}`"),
    ("post", "DeleteFact", True, 1, "editor", "Delete a fact or event (not links like FAMC/FAMS). From level 48 the last `NAME` of an individual "
     "is refused with `last-name`; further names are deleted like any fact. A note of a source or repository is removed "
     "the same way, with the `factId` from `noteFacts` (level 66).", [XREF], "`{factId}`"),
    ("post", "AddIndividual", True, 1, "editor", "Create an individual and link it as child, spouse, father or mother.", [],
     "`{relation: child|spouse|father|mother|none, relativeTo?, family?, given, surname, sex: M|F|U, birthDate?, "
     "birthPlace?, dead?, deathDate?, deathPlace?, marriageDate?, marriagePlace?, facts?: [...], pedigree?, nickname?}`. `nickname` (level 49): the nickname, written as `2 NICK` below "
     "the name as webtrees' own form does (not in quotes in the name; answers show it in quotes in `name`). `pedigree` (level 48, "
     "only with `relation: child`): the child's relationship to the parents, a value from `Tags` `pedigrees` (`BIRTH`, `ADOPTED`, `FOSTER` …), "
     "written as `2 PEDI` at the new `1 FAMC`; `invalid-value` for anything else."),
    ("post", "Link", True, 8, "editor", "Link two existing individuals (like AddIndividual without a new individual). From level 48 "
     "`pedigree` (with `relation: child`) sets the child's relationship to the parents (`2 PEDI`: `BIRTH`, `ADOPTED`, `FOSTER` …). If the "
     "individual already is a child of the family, a request with `pedigree` changes only this relationship (empty removes it; "
     "notes and sources at the link stay) instead of answering `link-exists`.", [],
     "`{individual, relation: child|spouse|father|mother, relativeTo, family?, marriageDate?, marriagePlace?, pedigree?}`"),
    ("post", "Unlink", True, 4, "editor", "Remove an individual from a family; the individual stays.", [],
     "`{family, individual}`"),
    ("post", "DeleteRecord", True, 4, "editor", "Delete a record with webtrees' own logic (links are removed too).", [XREF], None),
    ("post", "Media", True, 1, "editor", "Upload a file as a media object and link it. With `media` (level 23) no file "
     "is uploaded: the existing media object is linked to the record – an individual, family or source –, which needs "
     "only the right to edit, not the right to upload. From level 66 the answer then has `alreadyLinked`: `true` when "
     "the record was linked to the media object before (nothing is changed, the answer is `ok` as before). "
     "`MediaList` with `q` finds the media object. From level 67 `factId` puts the media object on an event of the "
     "record instead (`2 OBJE @M5@` under `1 BIRT`, `1 MARR` …) – with a file or with `media`; `link` is then "
     "ignored. The other lines of the event stay, the answer names its new `factId`. Errors: `fact-not-found`, "
     "`fact-locked`, `invalid-fact` for a line that is no event (`FAMS`, `CHIL`, `1 OBJE` …).", [XREF],
     "`multipart/form-data`: `file`, `title?`, `note?`, `type?`, `link?`, `factId?` – or JSON `{media: \"M5\", factId?}`"),
    ("post", "UnlinkMedia", True, 8, "editor", "Unlink a media object; object and file stay. From level 67 `factId` "
     "removes the link at that event (`2 OBJE`) and leaves a link at the record itself; the answer names the new "
     "`factId` of the event. `link-not-found` when the event has no such link.", [XREF], "`{media, factId?}`"),
    ("post", "PrimaryMedia", True, 8, "editor", "Make a linked image the main photo.", [XREF], "`{media}`"),
    ("get", "MediaObject", True, 40, "visitor",
     "One media object with its files and everyone linked to it – each visible individual with `factId` and `crop` of "
     "their link (GEDCOM 7 `2 CROP`, `{top, left, height, width}` in pixels, or `null`): who is marked where on a photo. "
     "`canEdit` tells whether the user may change the media object. From level 53 `families` (`xref`, `name`, `husband`, "
     "`wife`) and `sources` (`xref`, `title`) name the families and sources the media object is linked to, as the media "
     "page of webtrees does.",
     [P("xref", "Media object identifier, e.g. `M45`", pflicht=True)], None),
    ("get", "Portrait", True, 39, "visitor",
     "The main photo of an individual as a square thumbnail of their crop (`2 CROP` at their link to it) – the image itself, "
     "not JSON. `thumb` points here whenever that link has a crop (not when webtrees adds a watermark for the user); `crop` "
     "in the address changes with the crop. Error `no-portrait` when there is no cropped main photo. From level 66 `size` "
     "chooses the edge length: `200` (default), `400` or `800` pixels – e.g. for the head of a person page; any other "
     "value gives 200. A small crop is enlarged to the size asked for.",
     [XREF, P("crop", "Changes with the crop, so caches never show an old part"),
      P("size", "Edge length in pixels: `200`, `400` or `800` (level 66)", "integer")], None),
    ("post", "MediaRotate", True, 69, "editor",
     "Turn the image of a media object clockwise by 90°, 180° or 270° (`quarterTurns` 1–3). GEDCOM has no rotation, so the "
     "turned image is saved under a new file name (`file`) and the media object's `FILE` line points to it; the crop "
     "(`2 CROP`) of every link to it turns along, so each marked frame stays on the same face – `turnedCrops` counts them. "
     "Both go through pending changes like any edit (`pending`): rejected, the old image and its frames stay and "
     "the turned file is left over; accepted, the old file is. The administrator's “unused media files” page removes either. The image is encoded again (JPEG loses a little "
     "quality); a JPEG keeps its EXIF data, with the orientation set upright. Needs the right to upload media. Errors "
     "`invalid-turns`, `not-an-image`, `upload-not-allowed`, `crop-locked` (a link with a crop the user may not change – "
     "nothing is turned).",
     [P("xref", "Media object identifier, e.g. `M45`", pflicht=True)], "`{quarterTurns: 1 | 2 | 3}`"),
    ("post", "MediaCrop", True, 38, "editor",
     "Set the crop of a media link (GEDCOM 7 `2 CROP`, pixels): the part of the image that shows this record – each "
     "linked individual can have their own part of the same image, the file stays unchanged. Links the media object "
     "first if it is not linked yet; `crop: null` removes the crop. Errors `media-not-found`, `invalid-crop` (`top`/`left` "
     "integers ≥ 0, `height`/`width` integers ≥ 1), `fact-locked`.", [XREF],
     "`{media, crop: {top, left, height, width} | null}`"),
    ("post", "Bookmarks", True, 11, "member", "Add or remove a bookmark; answers with both lists. From level 30 `note` (text shown with the favourite) and "
     "`forTree: true` (the tree's favourites, managers only, error `not-manager`).", [], "`{xref, add: true|false, note?, forTree?}`"),
    ("get", "Tasks", True, 30, "member",
     "All research tasks of the tree – webtrees' own `_TODO` facts at individuals and families (text, date, user, note), as the "
     "module “Research tasks” writes and shows them – at records the user may see, by date. `?open=1` only the ones due (date not in "
     "the future; webtrees treats a future date as a reminder). A task is done when it is deleted (`DeleteFact` with its `factId`).",
     [P("open", "`1`: only tasks whose date is not in the future")], None),
    ("post", "Task", True, 30, "editor",
     "Add or change a research task at an individual or family: `1 _TODO text` with `2 DATE` (today when missing), `2 _WT_USER` "
     "(the signed-in user when missing) and `2 NOTE`. With `factId` the task is changed, without it created. The answer's `factId` "
     "is the new id. Delete (= done) with `DeleteFact`.", [XREF], "`{factId?, text, date?, user?, note?}`. Answer: `{ok, xref, pending, factId}`."),
    ("post", "Reorder", True, 30, "editor",
     "Reorder children (`children`, at a family), partnerships (`families`), names (`names`, at an individual) or media (`media`, "
     "both) – like the “Re-order” pages in webtrees, only the order of the lines changes. `order` lists the identifiers (for names "
     "the fact ids) in the new order; what is not listed comes after. The answer's `order` is the resulting order.",
     [XREF], "`{type: children|families|names|media, order: [...]}`. Answer: `{ok, xref, pending, order}`."),
    ("get", "Changes", True, 30, "member",
     "The change history of the tree from webtrees' change table, newest first: who created, changed or deleted which record and "
     "when, including pending changes. Only records the user may see; deleted records only for managers. `?limit=50` (at most 200), "
     "`?xref=` only that record.", [P("limit", "At most this many entries (1–200, default 50)", "integer"), P("xref", "Only this record")], None),
    ("post", "Accept", True, 5, "moderator", "Accept pending changes of one record, or of the whole tree without `xref`.",
     [P("xref", "Record, optional")], None),
    ("post", "Reject", True, 5, "moderator", "Reject pending changes of one record, or of the whole tree without `xref`.",
     [P("xref", "Record, optional")], None),
    ("post", "Pair", False, 6, "visitor",
     "Redeem the one-time code from the page “App”: afterwards this session is signed in as that user. From level 47 "
     "with `deviceName` the answer also carries a `deviceToken` (see `Device`); without it `deviceToken` is `null`.",
     [], "`{code, deviceName?}`"),
    ("post", "Device", False, 47, "visitor",
     "Device token: stay signed in when the server drops the webtrees session (PHP removes sessions after "
     "`session.gc_maxlifetime`, 24 minutes by default, wherever its clean-up runs). Signed in, with `{deviceName}`: "
     "issues a token for this device – `deviceName` (up to 32 characters) is what the user sees in the list of connected "
     "devices on the page “App”. With `{deviceToken}`, signed in or not: redeems the token – afterwards the session is "
     "signed in as the token's user, and the answer carries the **next** token; store it at once, it replaces the one "
     "sent. The token sent stays valid for another 2 minutes (lost answer, two parts of a client redeeming at the same "
     "time); an older one disconnects the device (`device-revoked`, entry in the authentication log). A token ends "
     "after 90 days without use and when the password changes (`device-expired`); unknown token or account not "
     "approved: `device-invalid`; `device-busy` (409): try again. On every error except `device-busy` the client drops the token "
     "and asks for the password. The server stores only a hash of the token, as a user setting per device. The token "
     "signs in and nothing more: what another module demands of a new session (a second factor) still applies. "
     "`csrf` in the answer is the token for the following POST requests.",
     [], "`{deviceName}` or `{deviceToken}`. Answer: `{ok, deviceToken, user}`, when redeeming also `csrf`."),
    ("post", "DeviceDelete", False, 47, "visitor",
     "Disconnect this device (sign out in a client): the token is deleted on the server. Needs no session. The answer "
     "is always `{ok: true}`, whether the token existed or not.", [], "`{deviceToken}`"),
    ("get", "Messages", True, 42, "member",
     "The signed-in user's inbox from webtrees' own messaging (table `message`, the “Messages” block on “My page”), newest "
     "first, 50 per page. webtrees stores the mail wording around the message; `text` is the message alone, `url` the page "
     "it was sent from (from the trailer), `body` the stored text. `links`: every record of this server mentioned in text "
     "or URL (pretty URLs and `index.php?route=` alike), resolved to `type` (INDI, FAM, SOUR, OBJE, REPO, NOTE, _LOC, SUBM) "
     "and `xref` – `null` when the record does not exist or the reader may not see it. `senderName`/`senderUser` when the "
     "sender's account still exists. `recipients`: the users one can write to – the list of the block (approved, may see "
     "the tree, contact not switched off), without accounts that have no contact method (webtrees would deliver nothing). "
     "No read flag exists in webtrees; a client remembers the highest `id` it has shown. `Info.user.messages` counts the inbox.",
     [P("page", "Page number, 50 messages per page", "integer")], None),
    ("post", "Messages", True, 42, "member",
     "Send a message through webtrees' MessageService as the signed-in user – internal, by e-mail or both, as the recipient "
     "chose; the e-mail names `url` as the page it was sent from, so share a record by putting its page URL there and in the "
     "text. `to` is one user name or a list (all must be in `recipients`, otherwise nothing is sent); no broadcast, that is "
     "reserved to administrators in webtrees. Errors `missing-to`, `missing-body`, `unknown-user`, `contact-none`, `send-failed`.",
     [], "`{to, subject?, body, url?}`. Answer: `{ok, delivered}` – the user names reached."),
    ("post", "MessageDelete", True, 42, "member",
     "Delete messages from the own inbox – only own ones, as the block does; foreign ids are ignored.",
     [], "`{ids}`. Answer: `{ok, deleted}`."),
    ("post", "Extract", True, 50, "member",
     "Part of the tree as a GEDCOM file – e.g. the people of a chart, to give a relative their branch. Works like webtrees' "
     "clippings cart: the individuals and families in `xrefs`, every family that links two of these individuals (couple, parent "
     "and child), and the sources, notes, media objects, repositories, locations (`_LOC`) and submitters they refer to, "
     "also over several steps. Links to records that are not included are removed with their sub-lines. `privacy` as in the "
     "clippings cart: `visitor` or `member` for members, also `manager` for managers of the tree and `none` for administrators "
     "(default `visitor`); records and facts this level may not see are left out. The answer is the file itself, not JSON: "
     "GEDCOM (UTF-8, CRLF) or, with `media: true`, GEDZIP (`gedcom.ged` with the media files). Errors `missing-xrefs`, "
     "`too-many` (more than 50000), `privacy-not-allowed`, `not-found` (nothing left to export), `zip-unavailable` (GEDZIP needs PHP's zip extension).",
     [], "`{xrefs: [I1, F1 …], privacy?: visitor|member|manager|none, media?, filename?}`"),
]

# Felder, die spaeter dazukamen oder eine Erklaerung brauchen: je Route (Pfad, Stufe, Beschreibung). Daraus entstehen die
# Feldtabelle in API.md und description/x-api-level am Feld in openapi.json - statt "From level N ..." im Fliesstext
# der Route. Der Pfad folgt der Antwort ("trees[].updated"); mit "*." davor gilt er ueberall in der Antwort, wo ein
# Pfad so endet ("*.facts[].details": bei der Person und in ihren Familien). Ein Pfad, den es in den echten Antworten
# nicht gibt, bricht den Lauf ab (felder_eintragen) - so veraltet die Tabelle nicht.
F_SORTNAME = ("*.sortName", 37, "Unknown names are `…` as in webtrees, not `@N.N.`/`@P.N.`.")
F_LIFESPAN = ("*.lifespanGedcom", 44, "`{birth, death}`: the dates behind `lifespan` as stored, e.g. `ABT 1865`, `BET 1915 "
              "AND 1918` (`null` where there is none) – `lifespan` shows only the years, so a client can mark uncertain "
              "ones; `birth.date` and `death.date` carry them as `gedcom`. A date that is only text in brackets (`(about "
              "1900)`) comes with that text, `year` 0 and `jd` 0. In every individual summary.")
F_BIRTH_TAG = ("*.birth.tag", 51, "The event the date comes from (`BIRT`, else `CHR`, `BAPM`), so a client can write "
               "“baptised” instead of “born”. In every individual summary.")
F_DEATH_TAG = ("*.death.tag", 51, "The event the date comes from (`DEAT`, else `BURI`, `CREM`). In every individual summary.")
F_PEDIGREE = ("*.children[].pedigree", 48, "The relationship of the child to this family (`2 PEDI` at its `1 FAMC`: "
              "`BIRTH`, `ADOPTED`, `FOSTER` …), `null` where there is none.")
# Die Personenkurzform (personSummary), wie sie in Tafeln und Listen steht. Stufe None: seit es die Route gibt.
PERSON = [
    ("*.call", 14, "Call name; with `chr` (christening, else baptism), `buri` (burial, else cremation) and `occupation` "
     "(the first one) for charts and lists, without fetching each individual. Empty for individuals the user may not see."),
    ("*.restricted", 36, "With `access` (who may see the individual: `visitor`, `member`, `manager`): the life data of "
     "the individual that visitors would not see – for books to hand on."),
    F_SORTNAME, F_LIFESPAN, F_BIRTH_TAG, F_DEATH_TAG,
    ("*.birth.place", 61, "`name`, `short`, `lat` and `lng`. From level 61 the coordinates are those at the event itself "
     "(`3 MAP` below `2 PLAC`) when it has them, else those of webtrees' geographic data, else `null` – as the "
     "webtrees pedigree map does; before, a summary knew only the geographic data. Likewise `death.place`, "
     "`chr.place`, `buri.place` and the `marriage.place` of a family."),
]

FELDER = {
    ("get", "Family"): [
        ("canEdit", 62, "Whether the user may edit the family, as in `Individual`."),
        ("children[].marriages", 10, "Per spouse family of the child `family`, `spouse` (the name), `date` and `place` "
         "of the marriage; `date` is `null` without a date."),
        ("uids", 34, "`1 _UID` of the family."),
        ("access", 36, "Who may see the family."),
        F_PEDIGREE,
    ] + PERSON,
    ("get", "Individuals"): [
        ("data[].fatherXref", 61, "With `parents=1`: the father from the individual's first family as a child (the one "
         "`Pedigree` follows), `null` without one or when the viewer may not see his name; `motherXref` likewise. With "
         "`surname` a client can so arrange the bearers of a name into branches itself, like the webtrees list "
         "“Branches”."),
    ] + PERSON,
    ("get", "Home"): [
        ("recentChanges", 62, "The block “Recent changes” of the home page with its settings, `null` when it is not on "
         "the page or not shown to the user: `days` (the period the manager set), `total`, `more` (more than 500) and "
         "`records` with `xref`, `type` (`INDI`, `FAM`, `SOUR` …), `name`, `url`, `time` (ISO 8601) and `user` (user "
         "name). Every record once with its latest change, in the order the manager set (newest first by default); "
         "only records the viewer may see – so a visitor gets what webtrees shows a visitor, while `Changes` needs a "
         "member. `time` and `user` are `null` where the block hides them."),
    ],
    ("get", "Stories"): [
        ("stories[].body", 61, "Only with `xref`: the text as HTML."),
        ("stories[].languages", 61, "The languages the story is limited to (`de`, `en-GB` …); empty: every language."),
    ],
    ("get", "Place"): [
        ("eventsBelow", 64, "The visible events at this place and at all places below it, on every level – a country "
         "or district often has no event of its own, then `events` is 0. `eventCountsBelow` splits the number like "
         "`eventCounts` (`birth`, `marriage`, `death`, `other`). `events` and `eventCounts` still count only the "
         "place itself."),
        ("children[].eventsBelow", 64, "The same number for each place directly below: its own events and those of "
         "all places below it; 0 for a place that exists only as a `_LOC` record."),
    ],
    ("get", "Pedigree"): [
        ("ancestors[].parentsMarriage", 64, "The marriage of the ancestor's parents (of the couple `2n` and `2n+1`) as "
         "`{date, place}`, like `families[].marriage` in `Descendants`; `null` without a marriage, without a parent "
         "family or when the viewer may not see the family."),
        ("ancestors[].siblings", 15, "With `siblings=1`: the ancestor's siblings from the same parent family (no "
         "half-siblings), as individual summaries."),
    ] + PERSON,
    ("get", "Descendants"): [
        ("tree.families", None, "Per spouse family of the person `xref`, `spouse`, `marriage` and `children`; each child "
         "again with `person` and `families`. Empty in the last generation."),
    ] + PERSON,
    ("get", "Relationship"): [
        ("ancestors", None, "`true` when only paths via common ancestors were searched (parameter or setting of the tree)."),
        ("paths[].name", None, "What `xref2` is to `xref1`, as webtrees names it."),
        ("paths[].commonAncestors", None, "Identifiers of the common ancestors at the top of the path; empty when the "
         "path goes through a spouse."),
        ("paths[].steps[].relation", None, "What the person of the step is to the one before: `father`, `mother`, "
         "`parent`, `husband`, `wife`, `spouse`, `son`, `daughter`, `child`, `brother`, `sister`, `sibling`; `null` "
         "in the first step."),
        ("paths[].steps[].family", None, "Identifier of the family that links the step to the one before; `null` in "
         "the first step."),
        ("more", None, "There are further paths, or the search stopped at its limit of 200 searches."),
        ("recursion", 54, "The `recursion` used (0: only the closest relationships)."),
        ("maxRecursion", 54, "The highest value the tree allows – a client offers the choice only when it is above 0."),
        ("paths[].steps[].birthOrder", 54, "Between siblings `older`, `younger` or `twin` – what the person of the step "
         "is compared to the one before, by the rule of the chart (birth, else baptism; twins: less than two days "
         "apart, both dates with a day); `null` for other steps, without dates or when the dates overlap."),
    ] + PERSON,
    ("get", "Families"): [
        ("data[].marriage", None, "Date and place of the marriage, `null` without one. `date.jd` and the spouses' "
         "`birth.date.jd` let a client work out the age at marriage."),
        ("data[].childrenCount", None, "The children of the family the viewer may see."),
    ] + PERSON,
    ("get", "Notes"): [
        ("notes[].counts", None, "`{individuals, families, sources, media}`: the records of the tree that refer to the "
         "note, counted as webtrees' list does – not limited to what the viewer may see (like `uses` in `Sources`)."),
    ],
    ("get", "Gedcom"): [
        ("type", None, "The record type as in GEDCOM: `INDI`, `FAM`, `SOUR`, `REPO`, `NOTE`, `OBJE`, `SUBM`, `_LOC` …"),
        ("gedcom", None, "The record as GEDCOM text, lines separated by `\\n`, starting with the line `0 @xref@ type`."),
    ],
    ("get", "Note"): [
        ("text", None, "The whole text with line breaks, as stored. `Info.trees[].formatText` tells whether webtrees "
         "shows the texts of the tree as Markdown."),
        ("individuals", None, "Short individual summaries, as in `Source`."),
    ],
    ("get", "Calendar"): [
        ("data[].day", None, "Day of the month the entry stands on; 0: no valid day in the date (“Day not set” in "
         "webtrees' month view); `null` in the year view."),
        ("data[].years", None, "The anniversary in years; 0 in the year view and for a date without a year."),
        ("data[].person", None, "The individual of the event as a short summary, `null` for a family event – then "
         "`couple` holds both spouses."),
        ("month", None, "`null` in the year view; `day` is `null` except in the day view."),
        ("perDay", None, "Month view: `{day, total}` for each day that has entries (day 0 last), `total` being all "
         "entries of the day, also those left out. Empty in the day and year view."),
    ],
    ("get", "Statistics"): [
        ("individuals.living", None, "Individuals without a death event, as webtrees counts them; `deceased` the others."),
        ("events.births", None, "Dated births, as on webtrees' statistics page; `deaths`, `marriages` and `divorces` likewise."),
        ("events.birthsByCentury", None, "`{century, label, count}` per century: `century` as a number (19 for "
         "1801–1900), `label` as webtrees names it in the language of the request. Only dates with a year in the "
         "Gregorian or Julian calendar. `deathsByCentury` and `marriagesByCentury` likewise."),
        ("families.averageChildren", None, "Children per family, rounded to two decimals."),
        ("records.total", None, "Individuals, families, media objects, notes, repositories and sources together."),
        ("records.places", None, "All place levels of the tree, as webtrees counts them (“Offenbach, Hessen” counts "
         "two) – more than `Places?list=1` shows, which lists only places with events the viewer may see."),
        ("part", 61, "With `part`: the part answered; the fields below it are those of this part only."),
        ("events.firstBirth", 61, "`part=individuals`: the earliest dated birth – `year`, `date` (the year as webtrees "
         "displays it), `tag`, `label` and the record as `person` or `family` (both `null` when the viewer may not see "
         "it); `null` without such an event. `lastBirth`, `firstDeath`, `lastDeath` likewise, with `part=families` "
         "`firstMarriage`, `lastMarriage`, `firstDivorce`, `lastDivorce`, with `part=other` `first` and `last` over "
         "births, deaths, marriages and divorces including baptisms, burials and the like."),
        ("events.divorcesByCentury", 61, "`part=families`: like `marriagesByCentury`."),
        ("events.total", 61, "`part=other`: all dated entries of the tree, as “Total events” on the page."),
        ("lifespan.average", 61, "`part=individuals`: average age at death for `all`, `males` and `females`, each with "
         "`days`, `years` (rounded down) and `age` as webtrees words it (“67 years”)."),
        ("lifespan.byCentury", 61, "Average age at death per century of death: `males`, `females` and `average` (the "
         "mean of the two, as in the chart of webtrees), in years with one decimal."),
        ("oldest", 61, "`part=individuals`: the ten `males` and `females` who lived longest, each with `person` "
         "(individual summary), `days` and `age`."),
        ("oldestLiving", 61, "The ten oldest living `males` and `females` – for members only, as in webtrees; `null` "
         "for visitors. Living means: a birth date and no death, burial or cremation."),
        ("names.commonGiven", 61, "`part=individuals`: the ten most common given names for `all`, `males` and "
         "`females` with `name` and `count`; every given name of a person counts. `names.surnames` and "
         "`names.givenNames`: how many different ones the tree has."),
        ("marriageAge", 61, "`part=families`: `youngestMale`, `youngestFemale`, `oldestMale`, `oldestFemale` – age at "
         "marriage with `days`, `years`, `age`, `person` and `family` (both `null` when the viewer may not see the "
         "family); `byCentury` the average age per century of the marriage like `lifespan.byCentury`."),
        ("children.distribution", 61, "`part=families`: how many `families` have how many `children`. `byCentury`: "
         "average number of children per century of the marriage. `largestFamilies`: up to ten families with "
         "`family` (identifier, name, both spouses) and `children`. Families the viewer may not see are left out."),
        ("mediaByType", 61, "`part=other`: media files per type with `label` and `count`."),
        ("withSources", 61, "`part=other`: how many `individuals` and `families` cite a source."),
        ("places", 61, "`part=other`: the ten most common places of `births`, `deaths` and `marriages` and the ten most "
         "common `countries` (top place level), each with `name`, `short` and `count` – counted over the whole tree, "
         "as on the page of webtrees."),
    ],
    ("get", "Sources"): [
        ("sources[].repositories", 55, "All repositories of the source as `{xref, name, callNumber}`, only those the "
         "viewer may see; `repository` and `callNumber` name only the first."),
    ],
    ("get", "Source"): [
        ("noteFacts", 66, "The notes of the source one by one, each with `factId` (for `Fact` and `DeleteFact`), "
         "`text` as stored (line breaks as `\\n`), `xref` – the identifier of a shared note, `null` for a note written "
         "as text – and `canEdit`. `notes` stays the list of texts."),
        ("data", 68, "What the source records (`1 DATA`), always present; without `DATA` the lists and `agency` are empty. "
         "Several `1 DATA` sections are put together; one the viewer may not see is left out. `POST Source` writes "
         "`events` and `agency`. Not in `Sources` and `Search`."),
        ("data.events", 68, "One entry per `2 EVEN` line: `types`, `date` and `place`."),
        ("data.events[].types", 68, "The kinds of events of the line (`2 EVEN BAPM, MARR`) as `{tag, label}`, the label "
         "from webtrees in the language of the request; a tag webtrees does not know is its own label."),
        ("data.events[].date", 68, "The period (`3 DATE FROM 1700 TO 1750`) as a date like everywhere, with `gedcom`; "
         "`null` without one. As for every period, `year` is the middle of it and `jd` its first day."),
        ("data.events[].place", 68, "The place (`3 PLAC`) as text, empty without one."),
        ("data.agency", 68, "The responsible agency (`2 AGNC`), empty without one."),
        ("data.notes", 68, "The notes under `DATA` (`2 NOTE`) as texts, the text of a shared note when the viewer may "
         "see it. Read only; they are not in `notes` and `noteFacts`, and writing keeps them."),
    ],
    ("get", "MediaList"): [
        ("query", 66, "The search text, only when `q` was sent."),
    ],
    ("get", "Merges"): [
        ("merges[].type", 66, "The kind of the merged records: `INDI`, `SOUR` or `REPO`."),
    ],
    ("post", "Merge"): [
        ("type", 66, "The kind of the two records: `INDI`, `SOUR` or `REPO`."),
        ("record1", 66, "`{xref, type, name}` of the record that stays, for every kind; `record2` the one that is absorbed. Preview only."),
    ],
    ("post", "Media"): [
        ("alreadyLinked", 66, "Only with `media`: whether the record was linked to the media object before."),
        ("factId", 67, "Only with `factId`: the new identifier of the event the media object is on now."),
    ],
    ("post", "UnlinkMedia"): [
        ("factId", 67, "Only with `factId`: the new identifier of the event."),
    ],
    ("get", "Repository"): [
        ("noteFacts", 66, "The notes of the repository one by one, as in `Source`."),
        ("address", None, "`1 ADDR` with its continuation lines, as in `Repositories`; empty without one. `phone`, "
         "`email` and `www` are the first `1 PHON`, `1 EMAIL`, `1 WWW`, empty without one."),
        ("sources[].repositories", None, "All repositories of the source – this one and any others."),
    ],
    ("get", "Info"): [
        ("loginForm", 26, "Settings of the sign-in page: `welcomeMessage`, `isSelfRegistrationAllowed` and "
         "`registrationTerms` (`null` when the site shows no terms). `welcomeMessage` and `registrationTerms` are HTML "
         "written by the site administrator, in the language of the request – show them as HTML only after sanitising."),
        ("trees[].availableModules", 31, "Names of the enabled modules this user can use in the tree (modules with an "
         "access level – menus, tabs, footers … – only when it allows the user), so a client can offer e.g. the privacy "
         "policy only when that module is on."),
        ("user.language", 41, "The language the signed-in user chose under “My account” (`de`, `en-GB` …; empty for "
         "visitors and without a choice of their own), so a client can start in it."),
        ("trees[].formatText", 48, "`markdown` when webtrees shows the notes and other texts of this tree as Markdown "
         "(webtrees' default), empty for plain text – a client can show and print them the same way."),
        ("trees[].showGedcom", 60, "Whether `GET Gedcom` answers this user for this tree."),
        ("legalLinks", 70, "The legal pages of the operator of this website – legal notice (imprint), privacy policy and "
         "the like – so a client can offer them without knowing which module or page provides them; also without "
         "signing in. One entry per page: `types` (what the page covers: `imprint`, `privacy`, `terms`; a page can cover "
         "several, and other values are possible), `title` (plain text in the language of the request – escape it) and "
         "`url` (complete `http(s)` address, possibly outside webtrees – open it in the browser). Three sources, in this "
         "order: the addresses the administrator entered in the settings of this module; what enabled modules report "
         "through a public method `legalLinks()` (format and rules of hartenthaler/hh_legal_notice#177; a module that "
         "throws and single invalid entries are skipped); webtrees' own privacy policy when neither of the first two names "
         "a page of type `privacy` and that module is available to visitors in a public tree – the address is opened in a browser that is not signed in, so it is the same for "
         "every user and missing when all trees are private. The same address appears once. Empty when the website "
         "offers none."),
        ("trees[].updated", 51, "When the tree was last changed (ISO 8601; from the header the day only), like “last "
         "updated” in webtrees' statistics – the last accepted change, else the date in the GEDCOM header; `null` if "
         "there is neither."),
    ],
    ("get", "Individual"): [
        ("historicEvents", 61, "The historic events webtrees mixes into the life of the individual – from its modules "
         "“Historic events” (British monarchs, US presidents, Austrian history …) that the site has enabled, between "
         "birth and death, sorted by date: `tag`, `label`, `value`, `type`, `date`, `place`, `note` and `source` (the "
         "text of `2 SOUR`, often a Markdown link). In the language of the request; empty when no such module is "
         "enabled or it has nothing in this language."),
        ("*.facts[].pending", 28, "`true`: a change waiting for approval, visible only to users whom webtrees shows "
         "pending changes, i.e. editors and moderators."),
        ("person.sex", 28, "The value the user sees in the facts, also while a change of sex is pending."),
        ("*.facts[].noteXrefs", 61, "For each entry of `notes` the identifier of the shared note when the note hangs at "
         "the event as a link (`2 NOTE @N1@`), else `null` – for a link to `GET Note`. Same order as `notes`."),
        ("*.facts[].details", 37, "The sub-structures without a field of their own (age, cause, phone, e-mail, pedigree, "
         "transliterations …) as rows `{tag, label, value, level}`, with label and value as webtrees shows them in the "
         "language of the request – a client can show any of them without reading GEDCOM."),
        F_SORTNAME,
        ("media[].crop", 38, "The GEDCOM 7 crop (`2 CROP`) of this link as `{top, left, height, width}` in pixels (a "
         "missing value is `null`), else `null` – the part of the image that shows this individual."),
        ("person.thumb", 39, "Shows the cropped part when the link to the main photo has a crop – see `Portrait`. The "
         "same holds for the `thumb` of every individual in the answers that carry one."),
        F_LIFESPAN,
        ("*.facts[].nameParts", 45, "For every `NAME` fact (not only the first) `{prefix, given, nickname, "
         "surnamePrefix, surname, suffix, callName}` – the lines `2 NPFX`, `GIVN`, `NICK`, `SPFX`, `SURN`, `NSFX`, "
         "`_RUFNAME` as stored, `null` where a line is missing; `null` for other facts."),
        ("*.facts[].cause", 48, "`2 CAUS` as stored, `null` where there is none – `details` still shows it the way "
         "webtrees does."),
        ("*.facts[].age", 48, "`2 AGE` as stored, e.g. `72y 3m`, `STILLBORN`; `null` where there is none – `details` "
         "still shows it the way webtrees does."),
        ("*.facts[].media", 67, "The media objects on the event itself (`2 OBJE @M1@` under `1 BIRT`, `1 MARR` …), "
         "one entry per file, built like `sources[].media`; empty without one. Media objects the viewer may not see "
         "are left out. `POST Media` and `UnlinkMedia` with `factId` add and remove them."),
        ("parentFamilies[].pedigree", 48, "The relationship of this individual to these parents (`2 PEDI` at its "
         "`1 FAMC`: `BIRTH`, `ADOPTED`, `FOSTER` …), `null` where there is none."),
        F_PEDIGREE, F_BIRTH_TAG, F_DEATH_TAG,
        ("*.facts[].associates[].age", 52, "Age of the associate at the event, `null` without both dates."),
        ("*.facts[].associates[].relationships", 52, "`xref` and `name`: the relationship to the individual or, for a "
         "family event, to both spouses; empty when the relationship chart is not available to the user."),
        ("*.facts[].sources[].event", 52, "`tag`, `label`, `role` from `3 EVEN`/`4 ROLE` of the citation, else `null`."),
        ("media[].notes", 52, "The notes of the media object."),
    ],
}

FEHLER = sorted(set(re.findall(r"error\((\d+), '([a-z-]+)'\)", "".join(
    open(os.path.join(umgebung.MODUL, f)).read() for f in
    ["Api4WebtreesModule.php", "src/ReadActions.php", "src/WriteActions.php", "src/AppPages.php", "src/MergeActions.php", "src/TaskActions.php", "src/MessageActions.php", "src/DeviceActions.php", "src/ExtractActions.php", "src/SearchActions.php", "src/SubmitterActions.php", "src/ReportActions.php", "src/HomeActions.php"]))),
    key=lambda e: (e[0], e[1]))


# ── Schema aus Beispielen ────────────────────────────────────────────────────────────────────────────────────────

def typ(v):
    return {dict: "object", list: "array", str: "string", bool: "boolean", int: "integer", float: "number",
            type(None): "null"}[type(v)]


def ableiten(werte):
    """Ein JSON-Schema, das alle Beispielwerte beschreibt: Felder, die immer da sind, werden Pflicht."""
    typen = sorted({typ(v) for v in werte})
    if typen == ["null"]:
        # Nur leer gesehen: Der Typ ist unbekannt, nicht "immer null" (bis 1.25.0 stand hier type null, und
        # jede Koordinate oder jeder Beruf in einem anderen Baum verletzte das Schema).
        return {}
    if "integer" in typen and "number" in typen:
        typen.remove("integer")
    s = {"type": typen[0] if len(typen) == 1 else typen}
    objekte = [v for v in werte if isinstance(v, dict)]
    if objekte:
        schluessel = sorted({k for o in objekte for k in o})
        s["properties"] = {k: ableiten([o[k] for o in objekte if k in o]) for k in schluessel}
        pflicht = [k for k in schluessel if all(k in o for o in objekte)]
        if pflicht:
            s["required"] = pflicht
        s["additionalProperties"] = False
    listen = [v for v in werte if isinstance(v, list)]
    if listen:
        elemente = [e for l in listen for e in l]
        s["items"] = ableiten(elemente) if elemente else {}
    return s


def pruefen(wert, schema, pfad="$"):
    """Kleiner Validator fuer die abgeleiteten Schemas. Liefert eine Liste von Abweichungen."""
    # Ohne type: nur leer gesehen (siehe ableiten) - auch wenn eine Feldbeschreibung daran haengt.
    if not schema or "type" not in schema:
        return []
    erlaubt = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    t = typ(wert)
    if t not in erlaubt and not (t == "integer" and "number" in erlaubt):
        return [f"{pfad}: {t} statt {'/'.join(erlaubt)}"]
    fehler = []
    if isinstance(wert, dict) and "properties" in schema:
        for k in schema.get("required", []):
            if k not in wert:
                fehler.append(f"{pfad}.{k} fehlt")
        for k, v in wert.items():
            if k not in schema["properties"]:
                fehler.append(f"{pfad}.{k} steht nicht im Manifest")
            else:
                fehler += pruefen(v, schema["properties"][k], f"{pfad}.{k}")
    if isinstance(wert, list) and "items" in schema:
        for i, e in enumerate(wert[:50]):
            fehler += pruefen(e, schema["items"], f"{pfad}[{i}]")
    return fehler


_API = None


def schema_fuer(methode, aktion):
    global _API
    if _API is None:
        with open(OPENAPI) as f:
            _API = json.load(f)
    api = _API
    for pfad, eintrag in api["paths"].items():
        op = eintrag.get(methode)
        if op and op["operationId"] == f"{methode}{aktion}":
            return op["responses"]["200"]["content"]["application/json"]["schema"]
    return None


# ── Beispiele sammeln ───────────────────────────────────────────────────────────────────────────────────────────

def multipart(felder, datei):
    grenze = uuid.uuid4().hex
    teile = []
    for k, v in felder.items():
        teile.append(f"--{grenze}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
    name, inhalt, art = datei
    teile.append(f"--{grenze}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
                 f"Content-Type: {art}\r\n\r\n".encode() + inhalt + b"\r\n")
    teile.append(f"--{grenze}--\r\n".encode())
    return b"".join(teile), f"multipart/form-data; boundary={grenze}"


PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


def sammeln(u):
    beispiele = {}

    def merken(methode, aktion, antwort):
        if antwort.json is not None and antwort.json.get("ok") is not False:
            beispiele.setdefault((methode, aktion), []).append(antwort.json)

    admin = u.sitzung("admin")
    # Einsender, Geschichten und historische Ereignisse gibt es im Testbaum nicht von Haus aus.
    baum_nr = umgebung.sql("SELECT gedcom_id FROM wt_gedcom WHERE gedcom_name = 'testbaum'")[0][0]
    umgebung.sql("INSERT INTO wt_other (o_id, o_file, o_type, o_gedcom) VALUES ('X1', ?, 'SUBM', ?)", baum_nr,
                 "0 @X1@ SUBM\n1 NAME Zacharias Einsender\n1 ADDR Hauptstr. 1\n1 PHON 069 123\n1 EMAIL z@example.org\n"
                 "1 WWW https://example.org\n1 NOTE Hat den Baum 1999 eingesandt")
    umgebung.sql("INSERT INTO wt_link (l_file, l_from, l_type, l_to) VALUES (?, 'I1', 'SUBM', 'X1'), (?, 'F1', 'SUBM', 'X1')", baum_nr, baum_nr)
    for komponente in ("Tab", "Menu"):
        umgebung.sql("INSERT INTO wt_module_privacy (module_name, gedcom_id, interface, access_level) VALUES ('stories', ?, ?, 2)",
                     baum_nr, f"Fisharebest\\Webtrees\\Module\\Module{komponente}Interface")
    for sprachen in ("", "de,en-GB"):
        umgebung.sql("INSERT INTO wt_block (gedcom_id, xref, block_order, module_name) VALUES (?, 'I1', 0, 'stories')", baum_nr)
        nr = umgebung.sql("SELECT MAX(block_id) FROM wt_block")[0][0]
        for name, wert in (("title", "Theodors Reise"), ("story_body", "<p>Er ging 1820 nach Bieber.</p>"), ("languages", sprachen)):
            umgebung.sql("INSERT INTO wt_block_setting (block_id, setting_name, setting_value) VALUES (?, ?, ?)", nr, name, wert)
    umgebung.sql("INSERT INTO wt_module (module_name, status) VALUES ('austrian-history', 'enabled') "
                 "ON CONFLICT (module_name) DO UPDATE SET status = 'enabled'")
    admin._senden(urllib.request.Request(admin.url("/tree/testbaum")))   # der Kern legt die Bloecke der Startseite an
    merken("get", "Home", admin.get("Home", "testbaum"))   # ohne den Block Letzte Aenderungen: recentChanges ist null
    umgebung.sql("INSERT INTO wt_news (gedcom_id, subject, body) VALUES (?, 'Neuigkeit', '<p>Text der Neuigkeit</p>')", baum_nr)
    umgebung.sql("INSERT INTO wt_block (gedcom_id, location, block_order, module_name) VALUES (?, 'main', 90, 'html')", baum_nr)
    nr = umgebung.sql("SELECT MAX(block_id) FROM wt_block")[0][0]
    umgebung.sql("INSERT INTO wt_block (gedcom_id, location, block_order, module_name) VALUES (?, 'side', 95, 'recent_changes')", baum_nr)
    umgebung.sql("INSERT INTO wt_block (gedcom_id, block_order, module_name) VALUES (?, 1, 'faq')", baum_nr)
    faq = umgebung.sql("SELECT MAX(block_id) FROM wt_block")[0][0]
    for name, wert in (("header", "Wer pflegt den Stammbaum?"), ("faqbody", "<p>Die Familie.</p>"), ("languages", "")):
        umgebung.sql("INSERT INTO wt_block_setting (block_id, setting_name, setting_value) VALUES (?, ?, ?)", faq, name, wert)
    for name, wert in (("title", "Willkommen"), ("html", "<p>Der Baum hat #totalIndividuals# Personen.</p>"), ("languages", "")):
        umgebung.sql("INSERT INTO wt_block_setting (block_id, setting_name, setting_value) VALUES (?, ?, ?)", nr, name, wert)
    for aktion, params in (("Submitters", {}), ("Submitter", {"xref": "X1"}), ("Stories", {}), ("Stories", {"xref": "I1"}), ("Home", {}), ("Faq", {})):
        merken("get", aktion, admin.get(aktion, "testbaum", **params))
    # Die Statistik nennt einzelne Personen (juengster Vater ...): einmal vor dem Foto unten abfragen, sonst gilt deren
    # thumb im Schema als immer gesetzt.
    for teil in ("individuals", "families", "other"):
        merken("get", "Statistics", admin.get("Statistics", "testbaum", part=teil))
    # Daten, damit jede Route etwas zu zeigen hat: Foto, Merkliste, Jahrestag heute, ausstehende Aenderung.
    heute = datetime.date.today()
    monat = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()[heute.month - 1]
    neu = admin.post("AddIndividual", "testbaum", {"relation": "child", "relativeTo": "I4", "family": "F2", "given": "Hanna",
                                                    "surname": "Offen", "sex": "F", "dead": True,
                                                    "birthDate": f"{heute.day} {monat} {heute.year - 150}"})
    merken("post", "AddIndividual", neu)
    kind = neu.json["xref"]
    rumpf, art = multipart({"title": "Testbild"}, ("bild.png", PNG, "image/png"))
    req = urllib.request.Request(admin.url("/module/_api4webtrees_/Media/testbaum", xref="I1"), data=rumpf, method="POST")
    req.add_header("Content-Type", art)
    req.add_header("X-CSRF-TOKEN", admin.csrf)
    medien = admin._senden(req)
    merken("post", "Media", medien)
    merken("post", "MediaObject", admin.post("MediaObject", "testbaum", {"title": "Manifestbild"}, xref=medien.json["media"]))
    m = medien.json.get("media")
    merken("post", "PrimaryMedia", admin.post("PrimaryMedia", "testbaum", {"media": m}, xref="I1"))
    os.makedirs(os.path.join(umgebung.WT, "data", "media", "archiv"), exist_ok=True)
    open(os.path.join(umgebung.WT, "data", "media", "archiv", "manifest.png"), "wb").write(PNG)
    merken("post", "MediaFromFile", admin.post("MediaFromFile", "testbaum", {"file": "archiv/manifest.png", "title": "Manifestscan"}, xref="I1"))
    merken("post", "MediaFromFile", admin.post("MediaFromFile", "testbaum", {"file": "archiv/manifest.png"}, xref="I1"))
    merken("post", "Bookmarks", admin.post("Bookmarks", "testbaum", {"xref": "I1", "add": True, "note": "Manifest"}))
    merken("post", "Bookmarks", admin.post("Bookmarks", "testbaum", {"xref": "I2", "add": True, "forTree": True}))
    aufgabe = admin.post("Task", "testbaum", {"text": "Manifestaufgabe", "note": "Taufe suchen"}, xref="I4")
    merken("post", "Task", aufgabe)
    merken("post", "Task", admin.post("Task", "testbaum", {"factId": aufgabe.json["factId"], "text": "Manifestaufgabe geaendert", "date": "1 JAN 2030"}, xref="I4"))
    merken("post", "Reorder", admin.post("Reorder", "testbaum", {"type": "children", "order": ["I5", "I4"]}, xref="F1"))
    merken("post", "Reorder", admin.post("Reorder", "testbaum", {"type": "children", "order": ["I4", "I5"]}, xref="F1"))
    merken("post", "StartPerson", admin.post("StartPerson", "testbaum", {"xref": "I1"}))
    merken("post", "MyAccount", admin.post("MyAccount", None, {"realName": admin.info()["user"]["realName"]}))
    # Info.loginForm mit Bedingungen: ohne SHOW_REGISTER_CAUTION waere registrationTerms immer null und das Schema falsch.
    umgebung.sql("INSERT OR REPLACE INTO wt_site_setting (setting_name, setting_value) VALUES ('SHOW_REGISTER_CAUTION', '1')")
    merken("get", "Info", u.sitzung().get("Info"))
    umgebung.sql("DELETE FROM wt_site_setting WHERE setting_name = 'SHOW_REGISTER_CAUTION'")
    archiv = admin.post("Repository", "testbaum", {"name": "Manifestarchiv"})
    merken("post", "Repository", archiv)
    merken("post", "Repository", admin.post("Repository", "testbaum", {"address": "Manifestweg 1\n12345 Manifeststadt", "phone": "0123", "email": "", "www": "https://example.org"}, xref=archiv.json["xref"]))
    quelle = admin.post("Source", "testbaum", {"title": "Manifestquelle", "author": "Manifest", "repository": archiv.json["xref"], "callNumber": "M 1"})
    merken("post", "Source", quelle)
    merken("post", "Source", admin.post("Source", "testbaum", {"publication": "Manifeststadt, 1900"}, xref=quelle.json["xref"]))
    # Stufe 68: was die Quelle verzeichnet (1 DATA)
    merken("post", "Source", admin.post("Source", "testbaum", {"data": {"events": [
        {"types": ["BAPM", "MARR"], "date": "FROM 1700 TO 1750", "place": "Manifeststadt"}, {"types": ["BURI"]}], "agency": "Pfarramt Manifeststadt"}},
        xref=quelle.json["xref"]))
    admin.post("Gedcom", "testbaum", {"gedcom": admin.get("Gedcom", "testbaum", xref=quelle.json["xref"]).json["gedcom"].replace(
        "\n2 AGNC", "\n2 NOTE Manifest: Lücken 1712–1714\n2 AGNC")}, xref=quelle.json["xref"])
    # Stufe 66: gemeinsame Notiz, Notizen an Quelle und Archiv mit Fakt-Kennung, Datensatz roh, vorhandenes Bild
    notiz = admin.post("Note", "testbaum", {"text": "Manifestnotiz\nzweite Zeile"})
    merken("post", "Note", notiz)
    merken("post", "Note", admin.post("Note", "testbaum", {"text": "Manifestnotiz geaendert"}, xref=notiz.json["xref"]))
    admin.post("Fact", "testbaum", {"gedcom": "1 NOTE @" + notiz.json["xref"] + "@"}, xref=quelle.json["xref"])
    admin.post("Fact", "testbaum", {"gedcom": "1 NOTE Manifest am Archiv"}, xref=archiv.json["xref"])
    merken("get", "Source", admin.get("Source", "testbaum", xref=quelle.json["xref"]))
    merken("get", "Repository", admin.get("Repository", "testbaum", xref=archiv.json["xref"]))
    merken("get", "Note", admin.get("Note", "testbaum", xref=notiz.json["xref"]))
    roh = admin.get("Gedcom", "testbaum", xref=quelle.json["xref"])
    merken("get", "Gedcom", roh)
    merken("post", "Gedcom", admin.post("Gedcom", "testbaum", {"gedcom": roh.json["gedcom"] + "\n1 ABBR Manifest"}, xref=quelle.json["xref"]))
    for _ in range(2):
        merken("post", "Media", admin.post("Media", "testbaum", {"media": m}, xref=kind))
    merken("get", "MediaList", admin.get("MediaList", "testbaum", q="manifestbild"))
    # Stufe 67: Medium am Ereignis - an der Geburt des Kindes und an der Heirat von F1; loesen, wieder anhaengen
    for aktion, xref, tag in (("Individual", kind, "BIRT"), ("Family", "F1", "MARR")):
        fid = next(f["id"] for f in admin.get(aktion, "testbaum", xref=xref).json["facts"] if f["tag"] == tag)
        for _ in range(2):
            am = admin.post("Media", "testbaum", {"media": m, "factId": fid}, xref=xref)
            merken("post", "Media", am)
            fid = am.json["factId"]
        los = admin.post("UnlinkMedia", "testbaum", {"media": m, "factId": fid}, xref=xref)
        merken("post", "UnlinkMedia", los)
        admin.post("Media", "testbaum", {"media": m, "factId": los.json["factId"]}, xref=xref)
        merken("get", aktion, admin.get(aktion, "testbaum", xref=xref))
    # Zusammenfuehren zweier Quellen: Vorschau und Zusammenfuehren (das Protokoll liest spaeter jede Rolle)
    q1 = admin.post("Source", "testbaum", {"title": "Manifestdoppel", "author": "Manifest"}).json["xref"]
    q2 = admin.post("Source", "testbaum", {"title": "Manifestdoppel", "publication": "1901", "repository": archiv.json["xref"]}).json["xref"]
    merken("post", "Merge", admin.post("Merge", "testbaum", {"xref1": q1, "xref2": q2, "preview": True}))
    merken("post", "Merge", admin.post("Merge", "testbaum", {"xref1": q1, "xref2": q2}))
    merken("post", "Place", admin.post("Place", "testbaum", {"name": "Bieber, Gelnhausen", "gov": "MANIFEST1", "lat": 50.2, "lng": 9.3, "note": "Manifestort"}))
    merken("post", "PlaceRename", admin.post("PlaceRename", "testbaum", {"from": "Bieber, Gelnhausen", "to": "Bieber, Main-Kinzig", "preview": True}))
    fakt = admin.post("Fact", "testbaum", {"tag": "OCCU", "value": "Manifestberuf", "date": "1850"}, xref="I4")
    merken("post", "Fact", fakt)
    occu = [f for f in admin.get("Individual", "testbaum", xref="I4").json["facts"] if f.get("tag") == "OCCU"]
    zitat = admin.post("Citation", "testbaum", {"factId": occu[0]["id"], "source": "S1", "page": "Manifestseite", "quality": 2}, xref="I4")
    merken("post", "Citation", zitat)
    taufe = [f for f in admin.get("Individual", "testbaum", xref="I4").json["facts"] if f.get("tag") == "CHR"]
    merken("post", "Association", admin.post("Association", "testbaum", {"factId": taufe[0]["id"], "free": [{"text": "Manifest Pate, Bauer", "role": "godparent"}]}, xref="I4"))
    occu = [f for f in admin.get("Individual", "testbaum", xref="I4").json["facts"] if f.get("tag") == "OCCU"]
    merken("post", "DeleteFact", admin.post("DeleteFact", "testbaum", {"factId": occu[0]["id"]}, xref="I4"))
    ehe = admin.post("AddIndividual", "testbaum", {"relation": "none", "given": "Ella", "surname": "Neu", "sex": "F", "dead": True})
    link = admin.post("Link", "testbaum", {"individual": ehe.json["xref"], "relation": "spouse", "relativeTo": "I4"})
    merken("post", "Link", link)
    merken("post", "Unlink", admin.post("Unlink", "testbaum", {"family": link.json["family"], "individual": ehe.json["xref"]}))
    # Zusammenfuehren: zwei Wegwerfpersonen, Vorschau, Zusammenfuehren, Protokoll, Rueckgaengig
    d1 = admin.post("AddIndividual", "testbaum", {"relation": "none", "given": "Manifest", "surname": "Doppel", "sex": "M", "dead": True, "birthDate": "1850"}).json["xref"]
    d2 = admin.post("AddIndividual", "testbaum", {"relation": "none", "given": "Manifest", "surname": "Doppel", "sex": "M", "dead": True, "deathDate": "1900"}).json["xref"]
    merken("post", "Merge", admin.post("Merge", "testbaum", {"xref1": d1, "xref2": d2, "preview": True}))
    zusammen = admin.post("Merge", "testbaum", {"xref1": d1, "xref2": d2})
    merken("post", "Merge", zusammen)
    merken("post", "MergeUndo", admin.post("MergeUndo", "testbaum", {"id": zusammen.json["mergeId"], "preview": True}))
    merken("post", "MergeUndo", admin.post("MergeUndo", "testbaum", {"id": zusammen.json["mergeId"]}))
    merken("post", "MergeUndo", admin.post("MergeUndo", "testbaum", {"id": zusammen.json["mergeId"]}))
    # Koppeln: die Seite "App" legt den Einmal-Code an, eine frische Sitzung loest ihn ein.
    seite = admin._senden(urllib.request.Request(admin.url("/module/_api4webtrees_/App")))
    code = re.findall(r"[0-9a-f]{48}", seite.text)[0]
    gekoppelt = u.sitzung()
    gekoppelt.info()
    merken("post", "Pair", gekoppelt.post("Pair", None, {"code": code}))
    geraet = admin.post("Device", None, {"deviceName": "Manifest"})
    merken("post", "Device", geraet)
    eingeloest = u.sitzung().post("Device", None, {"deviceToken": geraet.json["deviceToken"]})
    merken("post", "Device", eingeloest)
    geraet = eingeloest
    merken("post", "DeviceDelete", admin.post("DeviceDelete", None, {"deviceToken": geraet.json["deviceToken"]}))
    merken("post", "DeleteRecord", admin.post("DeleteRecord", "testbaum", {}, xref=ehe.json["xref"]))
    # Nachrichten: Kontaktart setzen (Kommandozeilen-Konten haben keine), eine Nachricht mit Links an mitglied
    for name, art in (("admin", "messaging"), ("mitglied", "messaging"), ("bearbeiter", "messaging3")):
        test_api.Nachrichten.kontakt(name, art)
    basis = admin.info()["baseUrl"].rstrip("/")
    nachricht = admin.post("Messages", "testbaum", {"to": "mitglied", "subject": "Hanna Offen", "url": f"{basis}/tree/testbaum/individual/{kind}",
                                                     "body": f"Schau dir {basis}/tree/testbaum/individual/{kind} und {basis}/tree/testbaum/individual/I5 an."})
    merken("post", "Messages", nachricht)
    bearbeiter = u.sitzung("bearbeiter")
    bearbeiter.post("Fact", "testbaum", {"tag": "OCCU", "value": "Wartet"}, xref="I2")
    bearbeiter.post("Fact", "testbaum", {"tag": "OCCU", "value": "Wartet auch"}, xref="I1")

    for benutzer in (None, "mitglied", "bearbeiter", "verwalter", "admin"):
        s = u.sitzung(benutzer)
        for aktion, b, params in test_api.leseaufrufe("testbaum") + [("Individual", "testbaum", {"xref": kind}),
                                                                      ("Individual", "testbaum", {"xref": "I1", "relativeTo": "I3"})]:
            merken("get", aktion, s.get(aktion, b, **params))

    # Gemeinsame Notizen hat nur der Baum gedcoml (N1 an der Quelle, N2 an Person und Familie).
    for benutzer in (None, "mitglied", "bearbeiter", "verwalter", "admin"):
        s = u.sitzung(benutzer)
        merken("get", "Notes", s.get("Notes", "gedcoml"))
        for n in ("N1", "N2"):
            merken("get", "Note", s.get("Note", "gedcoml", xref=n))
            merken("get", "Gedcom", s.get("Gedcom", "gedcoml", xref=n))

    falkenrath_einspielen()
    for benutzer in (None, "mitglied", "bearbeiter", "verwalter", "admin"):
        s = u.sitzung(benutzer)
        for aktion, b, params in falkenrath_aufrufe():
            merken("get", aktion, s.get(aktion, b, **params))

    for benutzer in (None, "mitglied", "bearbeiter", "admin"):
        merken("get", "MediaObject", u.sitzung(benutzer).get("MediaObject", "testbaum", xref=m))
    merken("post", "MediaRotate", admin.post("MediaRotate", "testbaum", {"quarterTurns": 2}, xref=m))
    merken("post", "MediaCrop", admin.post("MediaCrop", "testbaum", {"media": m, "crop": {"top": 0, "left": 0, "height": 1, "width": 1}}, xref="I1"))
    merken("post", "UnlinkMedia", admin.post("UnlinkMedia", "testbaum", {"media": m}, xref="I1"))
    eingang = u.sitzung("mitglied")
    merken("post", "MessageDelete", eingang.post("MessageDelete", "testbaum", {"ids": [n["id"] for n in eingang.get("Messages", "testbaum").json["messages"]]}))
    merken("post", "Reject", admin.post("Reject", "testbaum", {}, xref="I2"))
    merken("post", "Accept", admin.post("Accept", "testbaum", {}))
    return beispiele


# ── Zweiter Baum: Falkenrath ────────────────────────────────────────────────────────────────────────────────────
# Der Testbaum oben ist klein und gezielt gebaut; was dort nie vorkommt (Koordinaten an jedem Ort, Berufe, Paten,
# Bilder, Pedigree ohne Geschwister), stand bis 1.25.0 als "nur null" oder "Pflicht" im Schema. Darum kommen die
# Leserouten zusaetzlich mit dem Demo-Baum Falkenrath 1.7 (CC0, 492 Personen) in die Beispiele.

FALKENRATH_URL = ("https://raw.githubusercontent.com/thobgg/falkenrath-demo-tree/"
                  "ce1d594b144e5841a64b59bc357100f87a5beade/versionen/falkenrath-1.7.ged")
FALKENRATH_SHA256 = "dfa37b342c36f9362a6f889aac8d4a2a0fcb4f2b7722bbeacbf62a6967573595"


def falkenrath_ged():
    """Falkenrath 1.7 aus FALKENRATH_GED oder heruntergeladen nach tests/.cache (Pruefsumme wird geprueft)."""
    datei = os.environ.get("FALKENRATH_GED") or os.path.join(HIER, ".cache", "falkenrath-1.7.ged")
    if not os.path.isfile(datei):
        os.makedirs(os.path.dirname(datei), exist_ok=True)
        urllib.request.urlretrieve(FALKENRATH_URL, datei + ".tmp")
        os.replace(datei + ".tmp", datei)
    ist = hashlib.sha256(open(datei, "rb").read()).hexdigest()
    if ist != FALKENRATH_SHA256:
        raise RuntimeError(f"Pruefsumme {datei}: {ist}")
    return datei


def falkenrath_einspielen():
    umgebung.wt("tree", "falkenrath", "--create", "--title=Falkenrath")
    umgebung.wt("tree-import", "falkenrath", falkenrath_ged())
    for name, rolle in umgebung.KONTEN.items():
        umgebung.wt("user-tree-setting", name, "falkenrath", "canedit", rolle)


def falkenrath_aufrufe():
    b = "falkenrath"
    personen = ["I1", "I2", "I21", "I22", "I54", "I130", "I206"] + [f"I{n}" for n in range(3, 60, 4)]
    aufrufe = [("Relationship", b, {"xref1": "I147", "xref2": "I130", "recursion": 99}),
               ("Families", b, {}), ("Families", b, {"page": 2}), ("Families", b, {"surname": "Falkenrath"}),
               ("Individuals", b, {}), ("Individuals", b, {"page": 2}), ("Individuals", b, {"q": "Falkenrath"}),
               ("Individuals", b, {"surnames": 1}), ("Individuals", b, {"surname": "Falkenrath"}),
               ("Individuals", b, {"q": "Bienenbüttel", "scope": "all"})]
    for x in personen:
        aufrufe += [("Individual", b, {"xref": x}), ("Individual", b, {"xref": x, "relativeTo": "I21"}),
                    ("Pedigree", b, {"xref": x}), ("Pedigree", b, {"xref": x, "generations": 4, "siblings": 1}),
                    ("Descendants", b, {"xref": x, "generations": 3}),
                    ("Relationship", b, {"xref1": x, "xref2": "I130"})]
    aufrufe += [("Family", b, {"xref": f"F{n}"}) for n in range(1, 40, 3)]
    aufrufe += [("Source", b, {"xref": f"S{n}"}) for n in range(1, 30, 5)]
    aufrufe += [("Repository", b, {"xref": f"R{n}"}) for n in (1, 2, 3, 10, 20)]
    aufrufe += [("MediaObject", b, {"xref": f"M{n}"}) for n in range(1, 140, 20)]
    aufrufe += [("Place", b, {"name": o}) for o in ("Bienenbüttel, Uelzen, Niedersachsen, Deutschland",
                                                     "Celle, Niedersachsen, Deutschland", "Milwaukee, Wisconsin, USA")]
    aufrufe += [("Export", b, {"page": n}) for n in (1, 2, 3)]
    aufrufe += [("Calendar", b, {"view": "month", "year": 2026, "month": m}) for m in (1, 2, 6, 12)]
    aufrufe += [("Calendar", b, {"view": "year", "year": j}) for j in (1850, 1900, 1950)]
    aufrufe += [("Calendar", b, {"view": "day", "year": 2026, "month": 6, "day": d}) for d in (1, 15)]
    aufrufe += [("Calendar", b, {"view": "month", "year": 2026, "month": 3, "of": "living", "sex": "F", "events": "BIRT MARR"})]
    aufrufe += [("Search", b, {"q": q, "in": "individuals,families,sources,repositories,notes,locations"})
                for q in ("Falkenrath", "Bienenbüttel", "Kirchenbuch", "Pfarramt")]
    aufrufe += [("Search", b, {"mode": "phonetic", "lastname": "Falkenrat"}), ("Search", b, {"mode": "fields"}),
                ("Search", b, {"mode": "advanced", "fields[INDI:NAME:SURN]": "Falkenrath"})]
    aufrufe += [("Statistics", b, {})] + [("Statistics", b, {"part": t}) for t in ("individuals", "families", "other")]
    aufrufe += [("Gedcom", b, {"xref": x}) for x in ("I1", "I100", "F1", "F50", "S1", "R1", "M1", "M21")]
    aufrufe += [("Sources", b, {}), ("Repositories", b, {}), ("MediaList", b, {}), ("MediaList", b, {"page": 2}),
                ("Anniversaries", b, {"days": 60}), ("Places", b, {"list": 1}), ("Places", b, {"q": "Bie"}),
                ("Tasks", b, {}), ("Changes", b, {"limit": 50}), ("Tags", b, {"type": "INDI"}),
                ("Tags", b, {"type": "INDI", "all": 1}), ("Tags", b, {"type": "FAM", "all": 1})]
    return aufrufe


# ── Ausgabe ────────────────────────────────────────────────────────────────────────────────────────────────────

def modulversion():
    """Die Fassung aus Api4WebtreesModule.php (customModuleVersion) - latest-version.txt wird erst beim Release gesetzt."""
    quelle = open(os.path.join(umgebung.MODUL, "Api4WebtreesModule.php"), encoding="utf-8").read()
    return re.search(r"function customModuleVersion\(\): string\s*\{\s*return '([^']+)'", quelle).group(1)


# Fassung der Dokumentation. 1.25.1 hat denselben Modulcode wie 1.25.0 (customModuleVersion bleibt 1.25.0), nur
# openapi.json und API.md sind mit dem korrigierten Schema-Ableiten und dem Falkenrath-Baum neu erzeugt. Steht hier
# None, gilt die Modulfassung.
DOKU_FASSUNG = None


def schema_knoten(schema, pfad=""):
    """Alle Felder eines Schemas als (Pfad, Knoten): "trees[].updated", "facts[].sources[].event" ..."""
    for name, knoten in schema.get("properties", {}).items():
        hier = f"{pfad}.{name}" if pfad else name
        yield hier, knoten
        yield from schema_knoten(knoten, hier)
    if schema.get("items"):
        yield from schema_knoten(schema["items"], pfad + "[]")


def felder_eintragen(methode, aktion, schema):
    """FELDER ins Schema schreiben (description, x-api-level). Liefert die Zeilen fuer API.md."""
    knoten = list(schema_knoten(schema))
    for pfad, stufe, text in FELDER.get((methode, aktion), []):
        if pfad.startswith("*."):
            ende = pfad[2:]
            treffer = [k for p, k in knoten if p == ende or p.endswith("." + ende)]
        else:
            treffer = [k for p, k in knoten if p == pfad]
        if not treffer:
            raise RuntimeError(f"FELDER {methode} {aktion}: {pfad} kommt in keiner Antwort vor")
        for k in treffer:
            k["description"] = text
            if stufe is not None:
                k["x-api-level"] = stufe
    return [{"field": pfad[2:] if pfad.startswith("*.") else pfad, "everywhere": pfad.startswith("*."), "since": stufe, "meaning": text}
            for pfad, stufe, text in FELDER.get((methode, aktion), [])]


def openapi(beispiele):
    fehler_schema = {"type": "object", "required": ["ok", "error", "status"], "properties": {
        "ok": {"const": False}, "error": {"type": "string", "enum": sorted({c for _, c in FEHLER})},
        "status": {"type": "integer", "description": "The intended HTTP status (the response itself is 200)"}}}
    pfade = {}
    for methode, aktion, baum, stufe, rolle, text, params, rumpf in ROUTEN:
        pfad = ROUTE.format(action=aktion) + ("/{tree}" if baum else "")
        werte = beispiele.get((methode, aktion), [])
        op = {
            "operationId": f"{methode}{aktion}", "summary": text.split(". ")[0].rstrip(".") + ".", "description": text,
            "x-api-level": stufe, "x-minimum-role": rolle,
            "parameters": ([{"name": "tree", "in": "path", "required": True, "schema": {"type": "string"},
                             "description": "Tree name (`Info.trees[].name`)"}] if baum else []) + params,
            "responses": {"200": {"description": "Result – or an error object (`ok: false`, see `Error`)",
                                  "content": {"application/json": {"schema": ableiten(werte) if werte else {}}}}},
        }
        felder = felder_eintragen(methode, aktion, op["responses"]["200"]["content"]["application/json"]["schema"])
        if felder:
            op["x-fields"] = felder
        if aktion in DATEIROUTEN:
            op["responses"]["200"]["content"] = {"text/x-gedcom": {"schema": {"type": "string", "format": "binary"}},
                                                 "application/zip": {"schema": {"type": "string", "format": "binary"}},
                                                 "application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
        if aktion in BILDROUTEN:
            op["responses"]["200"]["content"] = {"image/*": {"schema": {"type": "string", "format": "binary"}},
                                                 "application/json": {"schema": {"$ref": "#/components/schemas/Error"}}}
        if methode == "post":
            op["parameters"].append({"name": "X-CSRF-TOKEN", "in": "header", "required": True,
                                     "schema": {"type": "string"}, "description": "`Info.csrf`"})
            if rumpf:
                op["x-body"] = rumpf
        pfade.setdefault(pfad, {})[methode] = op
    return {
        "openapi": "3.1.0",
        "info": {"title": "api4webtrees", "version": DOKU_FASSUNG or modulversion(), "x-module-version": modulversion(),
                 "x-api-level": int(re.search(r"API_VERSION = (\d+)", open(os.path.join(umgebung.MODUL, "Api4WebtreesModule.php")).read()).group(1)),
                 "description": "JSON API for webtrees 2.2. Generated by tests/manifest.py from real responses – do not edit by hand."},
        "servers": [{"url": "{webtrees}/index.php?route=", "variables": {"webtrees": {"default": "https://example.org/webtrees"}}}],
        "paths": pfade,
        "components": {"schemas": {"Error": fehler_schema}},
    }


def markdown(api):
    z = [f"# api4webtrees API {api['info']['version']} (level {api['info']['x-api-level']})", "",
         "JSON API for webtrees 2.2, used by wtAnd, wtWin/wtTux and nas4webtrees. Machine-readable: "
         "[openapi.json](openapi.json). Both files are generated by `tests/manifest.py` from real responses; "
         "`tests/test_api.py` checks every response against them.", "",
         "## Basics", "",
         "- **Address:** `{base}/index.php?route={path}/module/_api4webtrees_/{Action}[/{tree}]&lang={language}` – "
         "`{path}` is the path of the base URL (`/webtrees` for `https://example.org/webtrees`, empty in the web root); "
         "webtrees expects it inside `route`. Works with and without pretty URLs. `lang` sets labels and dates.",
         "- **Clients:** an answer counts only with `Content-Type: application/json` (anything else: sign in, or the "
         "server failed). Send an honest `User-Agent` and `Accept-Language` (a fake browser without cookie gets 406 "
         "from webtrees' bot blocker), and no `X-Requested-With` header.",
         "- **Session:** the webtrees session cookie. Sign in with webtrees' own form (`POST /login` with `username`, "
         "`password`, `_csrf` from `Info`) or with a one-time code (`Pair`).",
         "- **Writing:** `POST` with header `X-CSRF-TOKEN: {Info.csrf}` and a JSON body. Without a valid token webtrees "
         "redirects (302) and executes nothing – fetch `Info` again and repeat once. Changes go through webtrees "
         "(moderation, change log); `pending: true` means they wait for approval.",
         "- **Privacy:** every answer shows exactly what webtrees shows this user – checked by webtrees itself "
         "(`canShow`, RESN, living people, private trees).",
         "- **Errors** come with HTTP 200 and `{\"ok\": false, \"error\": \"…\", \"status\": 403}` – some web servers "
         "(Synology, nginx) replace real 4xx/5xx bodies with their own pages.",
         "- **API level:** `Info.api` grows with each new capability; clients switch features on by level "
         "(column “since” below). Nothing is removed.",
         "- **Pages** (HTML, not part of this API): `App` (connect a device), `Connect` (target of the QR code), "
         "`Admin` (module settings).", "",
         "## Routes", "", "| Route | since | minimum role | purpose |", "|---|---:|---|---|"]
    for pfad, eintrag in api["paths"].items():
        for methode, op in eintrag.items():
            name = pfad.replace("/module/_api4webtrees_/", "")
            z.append(f"| `{methode.upper()} {name}` | {op['x-api-level']} | {op['x-minimum-role']} | {op['summary']} |")
    z += ["", "## Details", ""]
    for pfad, eintrag in api["paths"].items():
        for methode, op in eintrag.items():
            name = pfad.replace("/module/_api4webtrees_/", "")
            z += [f"### `{methode.upper()} {name}`", "", op["description"], ""]
            params = [p for p in op["parameters"] if p["name"] not in ("tree", "X-CSRF-TOKEN")]
            if params:
                z += ["| parameter | | |", "|---|---|---|"]
                z += [f"| `{p['name']}` | {'required' if p['required'] else 'optional'} | {p['description']} |" for p in params]
                z.append("")
            if op.get("x-body"):
                z += [f"Body: {op['x-body']}", ""]
            schema = {} if op["operationId"][3:] in BILDROUTEN | DATEIROUTEN else op["responses"]["200"]["content"]["application/json"]["schema"]
            if schema.get("properties"):
                felder = ", ".join(f"`{k}`" for k in schema["properties"])
                z += [f"Answer fields: {felder} – full schema in openapi.json.", ""]
            if op.get("x-fields"):
                z += ["| field | since | meaning |", "|---|---:|---|"]
                z += [f"| `{'…' if f['everywhere'] else ''}{f['field']}` | {f['since'] or ''} | {f['meaning']} |" for f in op["x-fields"]]
                z += ["", "`…` before a field: wherever it occurs in the answer.", ""] if any(f["everywhere"] for f in op["x-fields"]) else [""]
    z += ["## Error codes", "", "| status | error |", "|---:|---|"]
    z += [f"| {s} | `{c}` |" for s, c in FEHLER]
    leistung = os.path.join(DOCS, "leistung.md")
    if os.path.isfile(leistung):
        z += ["", open(leistung).read().strip()]
    return "\n".join(z) + "\n"


def main():
    u = umgebung.Umgebung().aufbauen()
    try:
        api = openapi(sammeln(u))
    finally:
        u.abbauen()
    os.makedirs(DOCS, exist_ok=True)
    with open(OPENAPI, "w") as f:
        json.dump(api, f, indent=1, ensure_ascii=False)
        f.write("\n")
    with open(os.path.join(DOCS, "API.md"), "w") as f:
        f.write(markdown(api))
    leer = [op["operationId"] for e in api["paths"].values() for op in e.values()
            if not op["responses"]["200"]["content"]["application/json"]["schema"]]
    print(f"{OPENAPI}: {sum(len(e) for e in api['paths'].values())} Routen" + (f", OHNE Beispiel: {leer}" if leer else ""))


if __name__ == "__main__":
    sys.path.insert(0, HIER)
    main()
