## Performance

Measured 2026-12-11 with `tests/leistung.py` (generated trees, webtrees 2.2.6, SQLite, PHP 8.5.4 built-in server, x86_64 PC). Median of three calls in seconds; Visitor = not signed in (privacy checks per individual); size = answer for the admin.


### 10000 individuals, 2002 families – GEDCOM import 14.0 s (4.2 MB)

| Route | Parameters | Admin s | Visitor s | Size KB |
|---|---|---:|---:|---:|
| Info |  | 0.03 | 0.03 | 10 |
| Individuals |  | 0.08 | 0.09 | 70 |
| Individuals | page=50 | 0.11 | 0.12 | 70 |
| Individuals | q=Müller | 0.09 | 0.09 | 70 |
| Individuals | q=Anna Hanau scope=all | 0.21 | 0.20 | 69 |
| Individual | xref=I1 | 0.04 | 0.04 | 12 |
| Individual | xref=I9995 | 0.04 | 0.05 | 17 |
| Pedigree | xref=I9995 generations=8 siblings=1 | 0.05 | 0.06 | 42 |
| Descendants | xref=I1 generations=6 | 0.07 | 0.07 | 53 |
| Relationship | xref1=I1 xref2=I9995 (empty answer) | 0.04 | 0.03 | 0 |
| Relationship | xref1=I1 xref2=I361 | 0.04 | 0.04 | 5 |
| Relationship | xref1=I361 xref2=I2 (empty answer) | 0.04 | 0.05 | 0 |
| Relationship | xref1=I1 xref2=I361 recursion=99 | 0.05 | 0.04 | 5 |
| Relationship | xref1=I361 xref2=I2 recursion=99 (empty answer) | 0.03 | 0.03 | 0 |
| Family | xref=F1 | 0.03 | 0.04 | 12 |
| Anniversaries | days=1 | 0.10 | 0.10 | 37 |
| Anniversaries | days=14 | 0.54 | 0.67 | 54 |
| Anniversaries ⚠ | days=60 | 1.85 | 2.02 | 54 |
| Calendar | view=day year=2026 month=6 day=15 | 0.11 | 0.13 | 66 |
| Calendar | view=month year=2026 month=6 | 1.64 | 1.87 | 572 |
| Calendar | view=month year=2026 month=6 of=living (empty answer) | 0.85 | 0.82 | 0 |
| Calendar | view=year year=1900 (empty answer) | 0.03 | 0.03 | 0 |
| Statistics |  | 0.10 | 0.11 | 1 |
| Search | q=Schmidt | 1.65 | 1.70 | 1556 |
| Search | mode=phonetic lastname=Schmidt | 1.08 | 1.10 | 1399 |
| Search | mode=advanced fields[INDI:NAME:SURN]=Schmidt | 1.10 | 1.09 | 1399 |
| Statistics | part=individuals | 0.28 | 0.24 | 36 |
| Statistics | part=families | 0.12 | 0.12 | 55 |
| Statistics | part=other | 0.13 | 0.13 | 7 |
| Places | q= | 0.02 | 0.02 | 1 |
| Places | list=1 | 0.78 | 1.07 | 3 |
| Place | name=Offenbach, Offenbach, Hessen, Deutschland | 0.77 | 0.99 | 419 |
| Place | name=Hessen, Deutschland | 0.91 | 0.59 | 1 |
| Tags | type=INDI | 0.01 | 0.02 | 1 |
| MediaList |  (empty answer) | 0.01 | 0.02 | 0 |
| Pending |  (empty answer) | 0.02 | 0.02 | 0 |
| Export, all pages (Admin) | 49 pages, 10000 individuals | 31.0 s in total | | |
| Export, all pages (Visitor) | 49 pages, 10000 individuals | 29.5 s in total | | |

For comparison, the same file in Gramps 6.0.6 (free software, SQLite, command line):

| | webtrees + api4webtrees | Gramps |
|---|---:|---:|
| Read the GEDCOM file | 14.0 s | 46.2 s |
| Read everything once (API export, all pages / GEDCOM export) | 31.0 s | 13.2 s |

### 50000 individuals, 9988 families – GEDCOM import 60.7 s (21.3 MB)

| Route | Parameters | Admin s | Visitor s | Size KB |
|---|---|---:|---:|---:|
| Info |  | 0.02 | 0.02 | 13 |
| Individuals |  | 0.09 | 0.10 | 70 |
| Individuals | page=50 | 0.12 | 0.13 | 70 |
| Individuals | q=Müller | 0.13 | 0.13 | 70 |
| Individuals | q=Anna Hanau scope=all | 0.66 | 0.66 | 69 |
| Individual | xref=I1 | 0.08 | 0.08 | 12 |
| Individual | xref=I49995 | 0.08 | 0.08 | 19 |
| Pedigree | xref=I49995 generations=8 siblings=1 | 0.06 | 0.06 | 58 |
| Descendants | xref=I1 generations=6 | 0.05 | 0.06 | 53 |
| Relationship | xref1=I1 xref2=I49995 (empty answer) | 0.09 | 0.09 | 0 |
| Relationship | xref1=I1 xref2=I361 | 0.09 | 0.09 | 5 |
| Relationship | xref1=I361 xref2=I2 (empty answer) | 0.08 | 0.09 | 0 |
| Relationship | xref1=I1 xref2=I361 recursion=99 | 0.10 | 0.11 | 5 |
| Relationship | xref1=I361 xref2=I2 recursion=99 (empty answer) | 0.09 | 0.08 | 0 |
| Family | xref=F1 | 0.03 | 0.03 | 12 |
| Anniversaries | days=1 | 0.20 | 0.21 | 62 |
| Anniversaries | days=14 | 1.72 | 1.85 | 62 |
| Anniversaries ⚠ | days=60 | 6.76 | 7.31 | 62 |
| Calendar | view=day year=2026 month=6 day=15 | 0.46 | 0.49 | 337 |
| Calendar ⚠ | view=month year=2026 month=6 | 4.63 | 5.04 | 570 |
| Calendar ⚠ | view=month year=2026 month=6 of=living (empty answer) | 3.23 | 3.35 | 0 |
| Calendar | view=year year=1900 | 0.34 | 0.35 | 270 |
| Statistics |  | 0.43 | 0.42 | 1 |
| Search | q=Schmidt (empty answer) | 0.06 | 0.07 | 0 |
| Search | mode=phonetic lastname=Schmidt | 1.26 | 1.33 | 1405 |
| Search | mode=advanced fields[INDI:NAME:SURN]=Schmidt | 1.28 | 1.35 | 1405 |
| Statistics | part=individuals | 1.20 | 1.02 | 36 |
| Statistics | part=families | 0.35 | 0.36 | 55 |
| Statistics | part=other | 0.48 | 0.47 | 7 |
| Places | q= | 0.01 | 0.01 | 1 |
| Places ⚠ | list=1 | 3.60 | 4.86 | 3 |
| Place ⚠ | name=Offenbach, Offenbach, Hessen, Deutschland | 1.91 | 2.44 | 539 |
| Place ⚠ | name=Hessen, Deutschland | 2.56 | 2.39 | 1 |
| Tags | type=INDI | 0.02 | 0.01 | 1 |
| MediaList |  (empty answer) | 0.01 | 0.01 | 0 |
| Pending |  (empty answer) | 0.01 | 0.01 | 0 |
| Export, all pages (Admin) | 240 pages, 50000 individuals | 102.1 s in total | | |
| Export, all pages (Visitor) | 240 pages, 50000 individuals | 101.7 s in total | | |

For comparison, the same file in Gramps 6.0.6 (free software, SQLite, command line):

| | webtrees + api4webtrees | Gramps |
|---|---:|---:|
| Read the GEDCOM file | 60.7 s | 222.4 s |
| Read everything once (API export, all pages / GEDCOM export) | 102.1 s | 54.4 s |
