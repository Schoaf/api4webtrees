# api4webtrees

[English](README.md) · **Deutsch**

<p align="center">
  <img src="https://raw.githubusercontent.com/thobgg/app4webtrees/main/docs/icon/icon-512.png" alt="wtAnd-Logo" width="112">
</p>

<p align="center">
  <a href="https://github.com/thobgg/api4webtrees/releases/latest"><img src="https://img.shields.io/badge/webtrees-Modul%20ZIP-1F5F99?style=for-the-badge" alt="webtrees-Modul api4webtrees (ZIP)"></a>
  <a href="https://github.com/thobgg/app4webtrees/releases/latest"><img src="https://img.shields.io/badge/Windows-wtWin%20.exe-0078D4?style=for-the-badge&logo=windows&logoColor=white" alt="Windows: wtWin (.exe)"></a>
  <a href="https://github.com/thobgg/app4webtrees/releases/latest"><img src="https://img.shields.io/badge/Android-wtAnd%20APK-3DDC84?style=for-the-badge&logo=android&logoColor=white" alt="Android: wtAnd (APK)"></a>
  <a href="https://github.com/thobgg/app4webtrees/releases/latest"><img src="https://img.shields.io/badge/Linux-wtTux%20.deb-FCC624?style=for-the-badge&logo=linux&logoColor=black" alt="Linux: wtTux (.deb)"></a>
</p>

Ein Modul für [webtrees](https://webtrees.net/), das den Apps **[wtAnd, wtWin und wtTux](https://github.com/thobgg/app4webtrees)**
(Android, Windows, Linux) eine JSON-Schnittstelle zum Lesen **und** Schreiben gibt. Es ist ein gewöhnliches Zusatzmodul: Es liegt
in `modules_v4/`, der webtrees-Kern wird nicht verändert.

**Wozu:** Wer den Stammbaum pflegt, arbeitet weiter in webtrees wie bisher – oder in wtWin, einem klassischen
Genealogie-Programm auf denselben Daten. Die übrige Familie, die bisher nur eine am Handy mühsam bedienbare Webseite
hatte, bekommt den Stammbaum mit wtAnd auf Handy und Tablet: Baum, Verwandtschaft, Jahrestage und Fotos. Änderungen
aus einer App, etwa ein Foto vom Grabstein oder ein korrigiertes Datum, landen als ausstehende Änderung in derselben
webtrees-Installation.

| | |
| - | - |
| webtrees | 2.2.x (mit 2.2.8 getestet; 2.2.8 oder neuer empfohlen, es schließt Sicherheitslücken in webtrees); läuft auch mit dem Entwicklungsstand von 2.3 (main vom 04.11.2026) – 2.3 kann sich noch ändern |
| PHP | 8.3 oder neuer (wie von webtrees 2.2 verlangt) |
| Zugriff | lesen und schreiben, immer mit den Rechten des angemeldeten webtrees-Benutzers |
| Lizenz | GPL-3.0 |

## Die Apps: wtAnd, wtWin und wtTux

Das Modul ist die Server-Seite der Apps in **[app4webtrees](https://github.com/thobgg/app4webtrees)**: **wtAnd**, eine
native Android-App (Kotlin, kein WebView) für Handy und Tablet, und **wtWin** und **wtTux**, dasselbe Programm für
Windows und Linux (wtMac als Testfassung). [Downloads](https://github.com/thobgg/app4webtrees/releases/latest): APK,
Windows-Installer, Linux-`.deb`, alle signiert. Außerhalb des Play Store fragt Android einmalig, ob der Browser Apps
installieren darf.

| Handy: der Baum | Das Profil als Zeitleiste | Wo die Person gelebt hat |
| - | - | - |
| <img src="docs/app-handy-baum.png" alt="Baum am Handy" width="260"> | <img src="docs/app-handy.png" alt="Profil als Zeitleiste" width="260"> | <img src="docs/app-handy-karte.png" alt="Karte der Lebensstationen" width="260"> |

| PC: wtWin und wtTux | Tablet: Baum und Profil nebeneinander |
| - | - |
| <img src="docs/app-pc.png" alt="wtWin: Navigator mit vier Generationen" width="560"> | <img src="docs/app-tablet.png" alt="Baum und Profil nebeneinander" width="400"> |

- **Baum als Mittelpunkt:** Sanduhr-Ansicht mit Ahnen, Partnern, Kindern und Enkeln, auf Wunsch mit Geschwistern;
  frei verschieben und zoomen, Zweige nach oben aufklappen, jede Person zur Mittelperson machen.
- **Profil:** Lebenslauf als Zeitleiste (mit Heirat und Geburten der Kinder), Verwandtschaft zur eigenen Person
  („Großvater väterlicherseits“), Fotos, Familie, Karte der Lebensstationen.
- **Bearbeiten:** Ereignisse anlegen, ändern, löschen, Verwandte über das „+“ an jeder Karte anlegen, Fotos aufnehmen
  oder auswählen und einer Person zuordnen; sie werden passend zum Upload-Limit des Servers verkleinert.
- **Jahrestage** der nächsten Tage, auf Wunsch mit täglicher Erinnerung; Moderatoren nehmen ausstehende Änderungen in der App an oder verwerfen sie.
- **Am PC:** wtWin und wtTux arbeiten wie ein klassisches Genealogie-Programm auf demselben Stammbaum – Navigator und
  Personenblatt, Listen, Tafeln und Drucken, Bücher für die Familie (Familienbuch, Ortsfamilienbuch), Werkzeuge wie
  der Datumsrechner, und die GEDCOM-L-Angaben, die deutsche Programme erwarten.
- **Verbinden mit einem Tipp:** Die Seite „App“ in webtrees übergibt Server, Baum und einen Einmal-Code an die App.

Deutsch und Englisch; die Beschriftungen des Servers kommen in der Sprache der App. Was noch nicht nativ geht, öffnet
die App als webtrees-Seite in derselben Sitzung. Alle Bilder zeigen den frei erfundenen Demo-Stammbaum „Familie Falkenrath“.

## Installation

1. Das ZIP aus dem [neuesten Release](../../releases/latest) laden.
2. Nach `modules_v4/` der webtrees-Installation entpacken, sodass `modules_v4/api4webtrees/module.php` entsteht.
3. Fertig. Das Modul ist aktiv und steht unter *Verwaltung → Module → Alle Module*.

Wer von Version 1.2.0 oder älter kommt: **den alten Ordner `modules_v4/webtreesand-api` löschen**, er heißt seit 1.3.0 anders.
Damit ändert sich auch die Adresse des Moduls (`_api4webtrees_` statt `_webtreesand-api_`); wtAnd ab 1.7 kennt beide,
und das Modul übernimmt beim ersten Aufruf seine Einstellungen vom alten Namen (1.3.2).

Aktualisieren: Ordner ersetzen. Entfernen: Ordner löschen. Das Modul legt keine Datenbanktabellen an. Es
speichert eine Moduleinstellung (welche Bäume die App erreichen darf) und je Benutzer nur den Hash eines Einmal-Codes, solange er gilt,
sowie – für Apps, die angemeldet bleiben – je verbundenem Gerät einen Eintrag: Name, zwei Daten und der Hash seines Tokens.

## Einstellungen

*Verwaltung → Module → Alle Module → api4webtrees → Schraubenschlüssel* (Tipp: im Suchfeld der Modulliste „API“
eintippen). Die Seite bietet den App-Download, den Status (https, Upload-Limit) und den wichtigsten Schalter:
**welche Stammbäume die App erreichen darf.** Nicht angekreuzte Bäume sind über dieses Modul gar nicht erreichbar,
für keinen Benutzer und unabhängig von seinen Rechten in webtrees. Standard: alle Bäume.

**Apps:** die Apps, die das Modul kennt (wtAnd, wtWin, wtTux, wtMac, webtrees mobile für iPhone und iPad und per Pull Request hinzugekommene), je mit Häkchen.
Abgehakte verschwinden von der Seite „App“, aus dem Hinweis und der Fußzeile. Standard: alle an. Siehe
[Apps auf der Seite „App“](#apps-auf-der-seite-app).

**Links in der App öffnen:** die Bereiche (Personen, Familien, Medien, Diagramme), deren Seiten einer App angeboten
werden, wenn sie von außen geöffnet werden. Abgehakte bleiben immer im Browser. Standard: alle an. Siehe
[Links in der App öffnen](#links-in-der-app-öffnen).

**Hinweis und Fußzeilen-Link:** *Hinweis und Fußzeilen-Link zeigen für* legt fest, wer den Hinweis (siehe unten) und den
Link zur Seite „App“ in der Fußzeile sieht: alle angemeldeten Benutzer (Standard), eine Mindestrolle im Stammbaum
(Bearbeiter, Moderatoren, Verwalter), nur Administratoren oder niemand. Das ändert nur die Anzeige – die Seite „App“
bleibt erreichbar (die Einstellungen verlinken sie je Stammbaum), wer die Apps nutzen darf, regeln die Rechte in webtrees.

**Impressum und Datenschutzerklärung:** In einer App gibt es die Fußzeile der Website nicht, ihre rechtlichen Seiten
sind von dort also nicht erreichbar. Zwei freiwillige Felder nehmen die Adressen von Impressum und
Datenschutzerklärung auf – die Seiten dürfen auch außerhalb von webtrees liegen, etwa auf der Website des Vereins. Die
Schnittstelle gibt sie an die Apps weiter (`Info.legalLinks`, Stufe 70), zusammen mit der Datenschutzseite von webtrees
und den Seiten von Modulen, die ihre über `legalLinks()` melden (Vertrag: hartenthaler/hh_legal_notice#177). Ob und wo
eine App sie zeigt, entscheidet die App.

![Einstellungsseite: App installieren, Stammbäume für die App, Apps, Status](docs/einstellungen.png)

## Für Benutzer: die Seite „App“

Angemeldete Benutzer sehen oben auf der Seite einen Hinweis mit einem Knopf zur Seite „App“ – am Windows- oder Linux-PC
**„Den Stammbaum als Programm auf dem PC“** (wtWin/wtTux), am Handy **„Den Stammbaum aufs Handy“** (wtAnd). Handy und PC
werden getrennt gemerkt: Der Hinweis verschwindet für diese Geräteart, sobald ihre App verbunden ist (oder nach *Nicht
mehr anzeigen*); danach führen die Links in der Fußzeile dorthin. Die Seite zeigt die Apps für das Gerät des Besuchers
zuerst (eigene vor fremden); nur diese App ist aufgeklappt, die übrigen stehen als je eine Zeile eingeklappt darunter, die Seite bleibt kurz. Auf iPhone und iPad
zeigt sie webtrees mobile von Andreas Scharf (App Store); ein Gerät ohne passende App (keine dafür, oder in den Einstellungen
abgeschaltet) bekommt einen Hinweis auf den Browser. Je App zwei Schritte:

![Die Seite „App“ am Linux-PC: wtTux aufgeklappt mit Herunterladen und Verbinden, die anderen Apps eingeklappt darunter](docs/app-seite.png)

1. **Installieren:** ein Knopf zur neuesten Datei (`.exe`, `.deb` oder APK), fürs Handy auch als QR-Code.
2. **Mit dem eigenen Konto verbinden – nichts eintippen, das Passwort erreicht das Gerät nie:**
   - **PC:** Der Knopf *Mit wtWin verbinden* legt den Verbinden-Link mit einem Einmal-Code in die Zwischenablage und
     öffnet ihn als `wtwin://connect?…` (unter Linux `wttux://`). wtWin/wtTux (ab 1.21) übernehmen ihn aus der
     Zwischenablage, solange sie auf eine Verbindung warten, oder bekommen ihn vom Browser – sie melden sich beim ersten
     Start selbst für ihr Schema an, ohne Administratorrechte. Sie fragen einmal nach, dann ist der Baum offen. Ist die
     Seite älter als der Code, lädt sie sich beim Zurückkommen selbst neu (etwa nach Download und Installation).
   - **Handy:** ein Tipp, oder am Computer ein QR-Code für die Handy-Kamera.
   - Von Hand bleibt *Adresse kopieren*: Die Programme setzen sie selbst ein, danach mit Benutzername und Passwort anmelden.

Der Einmal-Code wird nur dem angemeldeten Benutzer gezeigt, gilt 10 Minuten und genau einmal und wird nur über https
angeboten – oder über http im Heimnetz (private Adressen, `.local`, `.lan`, `.fritz.box` …), nach derselben Regel, nach
der die Apps http zulassen. Gespeichert wird nur sein Hash. Das Modul nicht unter *Verwaltung → Module → Fußzeilen*
abschalten: Das schaltet in webtrees das ganze Modul ab, samt Schnittstelle.

### Links in der App öffnen

Wird eine Seite, die eine App zeigen kann, von außen geöffnet – aus einer E-Mail, einem Chat, einem Lesezeichen –,
bietet unten ein Kasten an, sie in der App zu öffnen oder im Browser zu bleiben, mit *Entscheidung merken*. Beim
Weiterklicken in webtrees fragt er nie. Auf Android öffnet sich die App per `intent://`: Ohne App geht Chrome in den Store statt
einer Fehlermeldung. Anderswo zeigt der Kasten, wo es die App gibt, wenn die Seite nach 2 Sekunden noch da ist (die
eigene Fehlermeldung von Safari für eine unbekannte Adresse lässt sich nicht unterdrücken). Safari fragt außerdem
selbst, bevor es eine App öffnet.

Auf der Seite „App“ stellt jeder Benutzer das für seinen Browser ein: an oder aus, und unter *Weitere Optionen* je
Bereich *Nachfragen* (Standard), *Immer* oder *Nie*. Die Wahl ist ein Cookie, das der Server setzt; gespeichert wird auf
dem Server nichts. Mit *Immer* geht Android gleich in die App; fehlt sie, bleibt der Browser auf der Seite.

## Datenschutz und Rechte

Das Modul hat bewusst keine eigene Anmeldung und keine eigene Rechteverwaltung:

- Die App meldet sich mit dem normalen webtrees-Login an; jede Anfrage läuft als dieser Benutzer.
- Gelesen wird ausschließlich über die webtrees-Objekte (`canShow()`, `facts()`, `children()` …). Es
  gelten dieselben Datenschutzregeln wie auf den Webseiten: Lebende Personen erscheinen für Besucher
  als „Privat“, gesperrte Ereignisse fehlen, Bäume mit Anmeldepflicht bleiben unsichtbar.
- Geschrieben wird ausschließlich über die webtrees-eigenen Funktionen (`createFact`, `updateFact`,
  `createIndividual`, `createFamily`, `MediaFileService`). Bearbeiterrechte, `RESN locked`,
  Änderungsprotokoll und Moderation („ausstehende Änderungen“) wirken damit genau wie in der
  Weboberfläche. Jeder POST läuft durch die CSRF-Prüfung von webtrees.

Änderungen aus der App stehen **sofort in der webtrees-Datenbank**; die App hält keine eigene Kopie
der Daten. Hat der Benutzer „Änderungen automatisch annehmen“, sind sie sofort gültig; sonst warten
sie wie jede andere Bearbeitung auf die Freigabe durch einen Moderator.

## Hinter SSO oder Passwortschutz

Sitzt vor webtrees eine eigene Anmeldung (Authelia, Authentik, oauth2-proxy, Cloudflare Access, Basic-Auth), kommt die
App nicht durch und meldet das. Zwei Wege, ohne dass an diesem Modul etwas zu ändern wäre – es läuft vor dieser
Anmeldung gar nicht erst:

- **Passwortschutz des Webservers** (Basic-Auth, `.htaccess`/`.htpasswd`, der Browser zeigt ein kleines Anmeldefenster):
  wtAnd, wtWin und wtTux ab 1.38 nehmen Benutzername und Passwort auf dem Adressbildschirm unter „Verzeichnisschutz“
  entgegen und schicken sie mit jeder Anfrage an diesen Server mit.
- **SSO-Dienste:** im Anmeldedienst nur die Anfragen freigeben, deren `route` `_api4webtrees_`, `media-thumbnail` oder
  `media-download` enthält, nicht die ganze Seite. Dahinter schützt weiter der webtrees-Login. Die App dann über die
  Seite „App“ verbinden: Die Anmeldung läuft im Browser über das SSO, die App braucht kein Passwort.

## Ein Medienordner je Stammbaum

Nutzen verschiedene Personengruppen verschiedene Bäume, sollte jeder Baum einen **eigenen Medienordner**
haben (*Verwaltung → Stammbäume → Einstellungen → Medienordner*, z. B. `media/mueller/`). Das ist eine
Eigenheit von webtrees, nicht dieses Moduls: webtrees bietet Bearbeitern alle Dateien des Medienordners an,
die der Baum noch nicht verwendet („unbenutzte Dateien“). Bei einem gemeinsamen Ordner sehen Bearbeiter des
einen Baums die Dateien des anderen und können sie verknüpfen.

## Für Entwickler

Vollständige Beschreibung aller Routen, Antwortschemas und Leistungszahlen (englisch): **[docs/API.md](docs/API.md)** (maschinenlesbar: [docs/openapi.json](docs/openapi.json), aus echten Antworten erzeugt und von den Tests geprüft).

Die vollständige Beschreibung der Schnittstelle (Adressen, Anmeldung, alle Aktionen, Fehlercodes)
steht in der [englischen README](README.md#for-developers). Was je Fassung dazukam, steht im [CHANGELOG](CHANGELOG.md);
zuletzt (1.13.0, Stufen 21–24): Orte lesen, schreiben, umbenennen und zusammenführen (Ortsdatensatz `_LOC` nach
GEDCOM-L mit GOV-Kennung, Koordinaten, Postleitzahl, Region, Land, Kurzname, Notizen, Quellen, Medien), Titel und Art
von Medienobjekten, Startperson festlegen.

**Vollständig:** Seit Stufe 30 (1.18) ist die Schnittstelle vollständig – alle Routen für die tägliche Arbeit sind da. Releases
bleiben ab jetzt selten; Änderungen und Fehlerbehebungen werden gesammelt, Pull Requests ohne sofortiges Release gemergt.

**Kompatibilität:** Die Schnittstelle wächst nur. Jedes Release mit neuen Routen oder Feldern erhöht die **API-Stufe**
(`apiVersion` in `Info`, heute 43); bestehende Routen, Parameter und Felder behalten Name, Typ und Bedeutung. Ein Client
für Stufe N läuft mit jedem Modul ab Stufe N, und ein älterer Client läuft mit einem neueren Modul weiter, er sieht die
neuen Felder nur nicht. Die Tests prüfen jede Antwort gegen das dokumentierte Schema, ein Feld kann also nicht unbemerkt
verschwinden. Müsste sich je etwas unverträglich ändern, wäre es eine neue Route, nie eine geänderte.

Die Schnittstelle ist auch unabhängig davon, welche GEDCOM-Fassung der Server speichert: Daten, Tags und Verweise kommen
in derselben Form, ob der Baum GEDCOM 5.5.1 (webtrees 2.2/2.3) oder GEDCOM 7.0 ist. Der Beweis ist die 2.x-Linie
[api4webtrees-gedcom7-lab](https://github.com/thobgg/api4webtrees-gedcom7-lab) für
[webtrees-gedcom7-lab](https://github.com/thobgg/webtrees-gedcom7-lab), einen Versuch, webtrees GEDCOM 7.0 nativ speichern
zu lassen: dieselben Routen, dieselben Felder, gemeinsame API-Stufen, und wtAnd läuft gegen beide ohne Änderung.

**Apps auf der Seite „App“:** Jeder Client kann die Schnittstelle mit der normalen Anmeldung benutzen, nichts an den
JSON-Endpunkten, Rechten oder dem Datenschutz ist an eine App gebunden. Die Seiten „App“ und „Verbinden“, der Hinweis
und die Fußzeile zeigen die Apps aus `src/Apps.php`. Eine App kommt per Pull Request mit einem Eintrag dazu: Name,
Autor, Art (Handy oder PC), Geräte, Download-Adressen (https), das URL-Schema fürs Verbinden per Tipp, bei einem
Store-Link das Badge unter `resources/img` und wahlweise das Logo der App unter `resources/img` (`icon`, quadratisches PNG
oder SVG, steht auf den Seiten „App“ und „Verbinden“ vor dem Namen). Bedingungen: Die App ist öffentlich installierbar (Store oder Release), nimmt den Koppel-Link an und nennt in ihrer
Store-Beschreibung oder ihrem README, dass sie das Modul api4webtrees auf dem Server braucht, mit Link auf dieses Repository. Die Tests weisen Einträge mit fehlenden Feldern, Links ohne https oder schon vergebenem Schema
ab. Verwalter können jede App in den Einstellungen abhaken. Der Vertrag fürs Koppeln ist der von wtAnd: Die Seiten
„App“ und „Verbinden“ öffnen `<schema>://connect?url=<Basisadresse>&code=<48 Hex>&tree=<Baumname>&user=<Benutzername>`
in der App. Die App holt sich mit `GET …/Info` Sitzungs-Cookie und `csrf`, dann `POST …/Pair` mit Header `X-CSRF-TOKEN`
und Rumpf `{"code": "…"}`; Antwort `{"ok":true,"tree":"…","user":"…"}`, die Sitzung ist jetzt als dieser Benutzer
angemeldet. Für den Code gelten die Regeln [oben](#für-benutzer-die-seite-app), egal welche App ihn einlöst.

Um Seiten zu öffnen (siehe [Links in der App öffnen](#links-in-der-app-öffnen)), nennt eine App in `open` die Bereiche,
die sie zeigen kann (`individual`, `family`, `media`, `chart`), und auf Android in `package` ihr Paket. Sie nimmt dann
`<schema>://open?url=<Adresse der Seite>` an – die volle webtrees-Adresse, die sie auf ihre eigene Ansicht abbildet.
Einrichten aus der App: `…/App/{baum}?open-in=<App-Kennung>` im Browser öffnen; die Seite zeigt, ob es eingeschaltet
ist, bietet Ein- und Ausschalten und danach einen Knopf zurück zu `<schema>://open-in?result=on` (bzw. `off`).
Angemeldet bleiben (Stufe 47): webtrees legt keine Sitzungsdauer fest; wo PHP Sitzungen aufräumt, endet die Sitzung nach
`session.gc_maxlifetime` (Standard 24 Minuten), und die App müsste wieder nach dem Passwort fragen. Eine App kann bei
`Pair` `"deviceName"` mitschicken (oder nach der Anmeldung mit Passwort `POST …/Device` mit `{"deviceName": "…"}`
aufrufen) und bekommt ein `deviceToken`. Meldet `Info`, dass sie nicht mehr angemeldet ist, ruft sie `POST …/Device` mit
`{"deviceToken": "…"}` auf: Die Sitzung ist wieder angemeldet, die Antwort trägt das nächste Token, es ersetzt das
gesendete. Abmelden: `POST …/DeviceDelete`. Regeln und Fehler stehen in [docs/API.md](docs/API.md). Das Token ist für
dieses Konto so gut wie ein Passwort und gehört in den geschützten Speicher des Geräts. Benutzer sehen ihre verbundenen
Geräte auf der Seite „App“ und können jedes dort trennen.

Einstieg in den Quelltext ist der Kopf von `Api4WebtreesModule.php`: dort steht, welcher Teil des Moduls in
welcher Datei unter `src/` liegt.

Releases: `./build-release.sh` baut `api4webtrees-vX.Y.Z.zip` aus dem letzten Commit.
`latest-version.txt` auf dem Hauptzweig speist den Update-Hinweis in der webtrees-Verwaltung.
