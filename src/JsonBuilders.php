<?php

declare(strict_types=1);

namespace Api4Webtrees;

use Fisharebest\Webtrees\Age;
use Fisharebest\Webtrees\Auth;
use Fisharebest\Webtrees\Date;
use Fisharebest\Webtrees\Elements\RelationIsDescriptor;
use Fisharebest\Webtrees\Elements\UnknownElement;
use Fisharebest\Webtrees\Fact;
use Fisharebest\Webtrees\Family;
use Fisharebest\Webtrees\Gedcom;
use Fisharebest\Webtrees\GedcomRecord;
use Fisharebest\Webtrees\I18N;
use Fisharebest\Webtrees\Individual;
use Fisharebest\Webtrees\Media;
use Fisharebest\Webtrees\MediaFile;
use Fisharebest\Webtrees\Note;
use Fisharebest\Webtrees\Place;
use Fisharebest\Webtrees\PlaceLocation;
use Fisharebest\Webtrees\Registry;
use Fisharebest\Webtrees\Repository;
use Fisharebest\Webtrees\Source;
use Fisharebest\Webtrees\Module\ModuleChartInterface;
use Fisharebest\Webtrees\Module\ModuleInterface;
use Fisharebest\Webtrees\Module\RelationshipsChartModule;
use Fisharebest\Webtrees\Services\LinkedRecordService;
use Fisharebest\Webtrees\Services\ModuleService;
use Fisharebest\Webtrees\Services\RelationshipService;
use Fisharebest\Webtrees\Tree;
use Illuminate\Support\Collection;

use function array_key_last;
use function array_keys;
use function array_map;
use function array_pad;
use function array_slice;
use function explode;
use function implode;
use function html_entity_decode;
use function in_array;
use function mb_strtolower;
use function preg_match;
use function preg_replace;
use function str_replace;
use function str_contains;
use function strip_tags;
use function strrpos;
use function strtr;
use function substr;
use function trim;
use function usort;

use const ENT_HTML5;
use const PHP_INT_MAX;
use const ENT_QUOTES;

/**
 * Bausteine fuer die JSON-Antworten: Personen, Familien, Ereignisse, Medien - immer ohne HTML und nur mit dem,
 * was der angemeldete Benutzer sehen darf.
 */
trait JsonBuilders
{
    // Unterangaben eines Fakts mit eigenem Feld im JSON - sie stehen nicht noch einmal in details
    private const array DETAIL_FIELDS = [
        'DATE', 'PLAC', 'TYPE', 'ADDR', 'NOTE', 'SNOTE', 'SOUR', 'OBJE', 'ASSO', '_ASSO', '_GODP', '_WITN', 'RESN',
        'GIVN', 'SURN', 'NPFX', 'SPFX', 'NSFX', 'NICK', '_RUFNAME',
    ];

    // Ab Stufe 45: die Teile eines Namens (Unterzeilen von 1 NAME) und ihr Feld in nameParts
    private const array NAME_PARTS = [
        'NPFX' => 'prefix', 'GIVN' => 'given', 'NICK' => 'nickname', 'SPFX' => 'surnamePrefix', 'SURN' => 'surname',
        'NSFX' => 'suffix', '_RUFNAME' => 'callName',
    ];

    // Unter "1 ASSO": die Beziehung steht schon in associates
    private const array ASSOCIATE_FIELDS = ['RELA', 'ROLE'];

    /**
     * Das Geschlecht (M, F, X oder U), wie der Benutzer es in den Fakten sieht (ab Stufe 28). webtrees' sex() nimmt den
     * ersten "1 SEX" - bei einer ausstehenden Aenderung ist das noch der freigegebene Wert, waehrend facts() dem
     * Bearbeiter schon den neuen zeigt. Ohne ausstehende Aenderung, und fuer alle, die keine sehen, bleibt es sex().
     */
    private function sexCode(Individual $individual): string
    {
        foreach ($individual->facts(['SEX']) as $fact) {
            if ($fact->isPendingAddition() && in_array($fact->value(), ['M', 'F', 'X', 'U'], true)) {
                return $fact->value();
            }
        }

        return Compat::sex($individual);
    }

    /**
     * Kurzform fuer lange Listen (Jahrestage): nur, was eine Zeile mit Bild braucht. Die Felder sind dieselben wie in
     * personSummary(), Clients lesen sie mit demselben Modell (fehlende Felder bleiben leer).
     *
     * @return array<string,mixed>
     */
    private function personShort(Individual $individual): array
    {
        return [
            'xref'     => $individual->xref(),
            'name'     => $this->recordName($individual),
            'sex'      => $this->sexCode($individual),
            'isDead'   => $individual->isDead(),
            'private'  => !$individual->canShow(),
            'lifespan' => $this->plain($individual->lifespan()),
            // ab Stufe 44: die Daten hinter lifespan in GEDCOM-Form, um ungenaue Lebensjahre zu kennzeichnen
            'lifespanGedcom' => $this->lifespanGedcom($individual),
            'thumb'    => $this->portraitUrl($individual),
            'url'      => $individual->url(),
        ];
    }

    /**
     * Kurzform einer Person. Fuer nicht sichtbare Personen liefert webtrees selbst
     * "Privat" als Namen und leere Daten - hier wird nichts zusaetzlich preisgegeben.
     *
     * $with_counts (ab Stufe 12, nur in der Individual-Antwort): hasParents, partnersCount, childrenCount - ob eine
     * Ansicht von dieser Person aus weiter aufklappen kann, ohne sie einzeln abzurufen. Nicht in Listen und Suche,
     * dort waeren es je Treffer unnoetige Datenbankzugriffe. Gezaehlt wird nur, was der Benutzer sehen darf.
     *
     * @return array<string,mixed>
     */
    private function primarySurname(Individual $individual): string
    {
        $primary = $individual->getAllNames()[$individual->getPrimaryName()] ?? [];

        return str_contains($primary['surname'] ?? '', '@') ? '' : $this->plain($primary['surname'] ?? '');
    }

    /**
     * @return array<string,mixed>
     */
    private function personSummary(Individual $individual, bool $with_counts = false): array
    {
        // Vor- und Nachname getrennt (Nachname samt Namenszusatz wie "de' Medici"): der Desktop-Client zeigt
        // "Nachname, Vorname" wie ein Register; sortName von webtrees laesst den Zusatz weg.
        $names   = $individual->getAllNames();
        $primary = $names[$individual->getPrimaryName()] ?? [];
        $given   = str_contains($primary['givn'] ?? '', '@') ? '' : $this->plain($primary['givn'] ?? '');
        $surname = $this->primarySurname($individual);

        $life = $this->lifespanSource($individual);

        $summary = [
            'xref'       => $individual->xref(),
            'name'       => $this->recordName($individual),
            // webtrees sortiert unbekannte Namen als "@N.N., @P.N."; angezeigt werden sie wie in webtrees als "…"
            'sortName'   => strtr($individual->sortName(), ['@N.N.' => I18N::translateContext('Unknown surname', '…'), '@P.N.' => I18N::translateContext('Unknown given name', '…')]),
            'given'      => $individual->canShowName() ? $given : '',
            'surname'    => $individual->canShowName() ? $surname : '',
            'sex'        => $this->sexCode($individual),
            'isDead'     => $individual->isDead(),
            'private'    => !$individual->canShow(),
            // Ab Stufe 36: wer die Person sehen darf (visitor, member, manager) und welche ihrer Lebensdaten Besucher nicht
            // sehen duerften - fuer Buecher zum Weitergeben ("nur, was Besucher sehen")
            'access'     => $this->zugang($individual),
            // wer den Namen sehen darf - bei Lebenden haengt das an der Baumeinstellung "Namen Lebender zeigen"
            'nameAccess' => $individual->canShowName(Compat::visitor()) ? 'visitor' : ($individual->canShowName(Compat::member()) ? 'member' : 'manager'),
            'restricted' => $this->eingeschraenkt($individual),
            'lifespan'   => $this->plain($individual->lifespan()),
            // ab Stufe 44: die Daten hinter lifespan in GEDCOM-Form ("ABT 1865"); birth.date und death.date tragen sie als gedcom
            'lifespanGedcom' => ['birth' => $life['birth'], 'death' => $life['death']],
            // ab Stufe 51: birth.tag und death.tag nennen das Ereignis, aus dem das Datum stammt (BIRT, sonst CHR, BAPM;
            // DEAT, sonst BURI, CREM) - ein Client kann "getauft" statt "geboren" schreiben
            'birth'      => $this->eventJson($individual->getBirthDate(), $individual->getBirthPlace(), $life['birth'] ?? '', $life['birthTag'], $this->eventCoordinates($individual, Gedcom::BIRTH_EVENTS, $individual->getBirthPlace())),
            'death'      => $this->eventJson($individual->getDeathDate(), $individual->getDeathPlace(), $life['death'] ?? '', $life['deathTag'], $this->eventCoordinates($individual, Gedcom::DEATH_EVENTS, $individual->getDeathPlace())),
            // ab Stufe 14: Rufname, Taufe, Begraebnis und erster Beruf - fuer Tafeln und Listen, ohne die Person
            // einzeln abzurufen. facts() liefert fuer nicht sichtbare Personen nichts, dann bleibt alles leer.
            'call'       => $individual->canShowName() ? $this->callName($individual, $primary['full'] ?? '') : '',
            'chr'        => $this->firstEventJson($individual, ['CHR', 'BAPM']),
            'buri'       => $this->firstEventJson($individual, ['BURI', 'CREM']),
            'occupation' => $this->firstFactValue($individual, 'OCCU'),
            'thumb'      => $this->portraitUrl($individual),
            'url'        => $individual->url(),
        ];

        if ($with_counts) {
            $summary['hasParents']    = $individual->childFamilies()->isNotEmpty();
            $summary['partnersCount'] = $individual->spouseFamilies()->count();
            $summary['childrenCount'] = $individual->spouseFamilies()->sum(static fn (Family $family): int => $family->children()->count());
        }

        return $summary;
    }

    /**
     * Das Hauptfoto als quadratische Vorschau - null, wenn es keins gibt oder es kein Bild ist. Hat der Verweis der Person
     * auf das Hauptfoto einen Ausschnitt (CROP), zeigt die Vorschau diesen Ausschnitt (Route Portrait); mit Wasserzeichen
     * bleibt es bei der Vorschau von webtrees.
     */
    private function portraitUrl(Individual $individual): string|null
    {
        $media_file = $individual->findHighlightedMediaFile();

        if ($media_file === null || !$media_file->isImage()) {
            return null;
        }

        $crop = $this->portraitCrop($individual, $media_file);

        if ($crop !== null && !Compat::needsWatermark($media_file, Auth::user())) {
            // crop im Adresstext: ein neuer Ausschnitt ist eine neue Adresse - Zwischenspeicher zeigen nichts Altes.
            return $this->actionUrl('Portrait', $individual->tree()->name(), ['xref' => $individual->xref(), 'crop' => substr(md5((string) json_encode($crop)), 0, 8)]);
        }

        return $media_file->imageUrl(self::THUMB_SIZE, self::THUMB_SIZE, 'crop');
    }

    /**
     * Der Ausschnitt am Verweis der Person auf das Medium dieser Datei, oder null.
     *
     * @return array{top:int|null,left:int|null,height:int|null,width:int|null}|null
     */
    private function portraitCrop(Individual $individual, MediaFile $media_file): array|null
    {
        $link = $individual->facts(['OBJE'])->first(static fn (Fact $fact): bool => $fact->value() === '@' . $media_file->media()->xref() . '@');

        return $link instanceof Fact ? self::cropJson($link->gedcom()) : null;
    }

    /**
     * Rufname: der mit * markierte Vorname ("Johann Heinrich*") oder, wie GEDCOM-L ihn schreibt,
     * 2 _RUFNAME unter dem ersten Namen. '' wenn keiner angegeben ist.
     */
    private function callName(Individual $individual, string $full_name): string
    {
        if (preg_match('/<span class="starredname">(.*?)<\/span>/', $full_name, $match) === 1) {
            return $this->plain($match[1]);
        }

        return trim($individual->facts(['NAME'])->first()?->attribute('_RUFNAME') ?? '');
    }

    /**
     * Datum und Ort des ersten sichtbaren Ereignisses mit einem der Tags - die Tags in dieser Reihenfolge bevorzugt
     * (Taufe: CHR vor BAPM, Begraebnis: BURI vor CREM).
     *
     * @param list<string> $tags
     *
     * @return array<string,mixed>|null
     */
    private function firstEventJson(Individual $individual, array $tags): array|null
    {
        foreach ($tags as $tag) {
            $fact = $individual->facts([$tag])->first();

            if ($fact instanceof Fact) {
                return $this->eventJson($fact->date(), $fact->place(), '', false, [$fact->latitude(), $fact->longitude()]);
            }
        }

        return null;
    }

    private function firstFactValue(Individual $individual, string $tag): string|null
    {
        $fact = $individual->facts([$tag])->first(static fn (Fact $fact): bool => $fact->value() !== '');

        return $fact instanceof Fact ? $this->factValue($fact, $individual->tree()) : null;
    }

    /**
     * @param Individual|null $relative_to bei Partnerfamilien: die Person, deren Partner gesucht wird
     * @param bool            $with_counts siehe personSummary() - fuer Eltern, Partner und Kinder der Familie
     *
     * @return array<string,mixed>
     */
    private function familyJson(Family $family, Individual|null $relative_to, bool $with_counts = false): array
    {
        $husband = $family->husband();
        $wife    = $family->wife();
        $spouse  = $relative_to instanceof Individual ? $family->spouse($relative_to) : null;

        $children = [];
        foreach ($family->children() as $child) {
            // Die Heiraten der Kinder gehoeren in die Lebenslinie der Eltern (ab Stufe 10): je Partnerfamilie des
            // Kindes Partner und Heirat; ohne Datum bleibt date null, die Heirat zaehlt trotzdem.
            $marriages = [];
            // Eigener Variablenname: $spouse ist der Partner DIESER Familie und wird unten noch gebraucht - eine
            // Schleifenvariable gleichen Namens zeigte der App einmal den Partner des letzten Kindes.
            foreach ($child->spouseFamilies() as $child_family) {
                $child_spouse = $child_family->spouse($child);
                $marriages[]  = [
                    'family' => $child_family->xref(),
                    'spouse' => $child_spouse instanceof Individual && $child_spouse->canShowName() ? $this->recordName($child_spouse) : '',
                    'date'   => $this->dateJson($child_family->getMarriageDate()),
                    'place'  => $this->placeJson($child_family->getMarriagePlace(), null, null),
                ];
            }
            // Ab Stufe 48: pedigree - das Verhaeltnis des Kindes zu dieser Familie (2 PEDI: BIRTH, ADOPTED, FOSTER ...), null ohne
            $children[] = $this->personSummary($child, $with_counts) + ['marriages' => $marriages, 'pedigree' => $this->pedigree($child, $family)];
        }

        return [
            'xref'     => $family->xref(),
            'name'     => $this->recordName($family),
            'url'      => $family->url(),
            'husband'  => $husband instanceof Individual ? $this->personSummary($husband, $with_counts) : null,
            'wife'     => $wife instanceof Individual ? $this->personSummary($wife, $with_counts) : null,
            'spouse'   => $spouse instanceof Individual ? $this->personSummary($spouse, $with_counts) : null,
            'marriage' => $this->eventJson($family->getMarriageDate(), $family->getMarriagePlace(), '', false, $this->eventCoordinates($family, Gedcom::MARRIAGE_EVENTS, $family->getMarriagePlace())),
            // Nur fuer webtrees-mobile 1.0.0 (siehe maritalStatus()).
            'maritalStatus' => $this->maritalStatus($family),
            'facts'    => $this->factsJson($family),
            'children' => $children,
            // Ab Stufe 36: wer die Familie sehen darf
            'access'   => $this->zugang($family),
            // Ab Stufe 34: 1 _UID der Familie
            'uids'     => $this->uidsJson($family),
        ];
    }

    /**
     * Eigene Erweiterung dieses Forks, nicht in api4webtrees: nur fuer webtrees-mobile 1.0.0, das diesen Wert
     * noch vom Server liest. Ab 1.0.1 leitet die App ihn selbst aus den Family-Facts ab - entfernen, sobald
     * 1.0.0 nicht mehr im Umlauf ist.
     *
     * verheiratet/Partnerschaft/geschieden/beendet/verwitwet/unbekannt - geschieden vs. beendet unterscheidet
     * sich daran, ob je eine Heirat (MARR) vorlag; verwitwet nur, wenn die Beziehung nicht schon vorher endete.
     */
    private function maritalStatus(Family $family): string
    {
        if ($family->facts(Gedcom::DIVORCE_EVENTS)->isNotEmpty()) {
            return $family->facts(['MARR'])->isNotEmpty() ? 'divorced' : 'ended';
        }

        $husband      = $family->husband();
        $wife         = $family->wife();
        $partner_dead = ($husband instanceof Individual && $husband->isDead())
            || ($wife instanceof Individual && $wife->isDead());

        if ($partner_dead) {
            return 'widowed';
        }

        if ($family->facts(['MARR'])->isNotEmpty()) {
            return 'married';
        }

        if ($husband instanceof Individual && $wife instanceof Individual) {
            return 'partnership';
        }

        return 'unknown';
    }

    /**
     * Kindschaftsverhaeltnis (2 PEDI an "1 FAMC @F@") eines Kindes zu einer Familie, gross geschrieben - null, wenn
     * keines dasteht oder der Benutzer die Verknuepfung nicht sehen darf.
     */
    private function pedigree(Individual $child, Family $family): string|null
    {
        $link = $child->facts(['FAMC'])->first(static fn (Fact $fact): bool => trim($fact->value(), '@') === $family->xref());
        $pedi = $link instanceof Fact ? strtoupper(trim($link->attribute('PEDI'))) : '';

        return $pedi === '' ? null : $pedi;
    }

    /**
     * @return array<string,mixed>
     */
    private function descendantsJson(Individual $individual, int $generations): array
    {
        $families = [];

        if ($generations > 1) {
            foreach ($individual->spouseFamilies() as $family) {
                $spouse   = $family->spouse($individual);
                $children = [];

                foreach ($family->children() as $child) {
                    $children[] = $this->descendantsJson($child, $generations - 1);
                }

                $families[] = [
                    'xref'     => $family->xref(),
                    'spouse'   => $spouse instanceof Individual ? $this->personSummary($spouse) : null,
                    'marriage' => $this->eventJson($family->getMarriageDate(), $family->getMarriagePlace(), '', false, $this->eventCoordinates($family, Gedcom::MARRIAGE_EVENTS, $family->getMarriagePlace())),
                    'children' => $children,
                ];
            }
        }

        return [
            'person'   => $this->personSummary($individual),
            'families' => $families,
        ];
    }

    /**
     * Ereignisse und Attribute eines Datensatzes. facts() filtert bereits nach Zugriffsrechten.
     *
     * Ab Stufe 19 je Fakt zusaetzlich: typeLabel (TYPE uebersetzt), noteKinds (parallel zu notes), associates
     * (2 _ASSO: Paten, Trauzeugen ...) und freeAssociates (aus Notizen "Paten: ..."). Alles additiv.
     *
     * @return array<int,array<string,mixed>>
     */
    private function factsJson(GedcomRecord $record): array
    {
        $tree  = $record->tree();
        $facts = Compat::sortFacts($record->facts());
        $data  = [];

        foreach ($facts as $fact) {
            $tag = $this->shortTag($fact->tag());

            if (in_array($tag, self::SKIP_FACTS, true) || $fact->isPendingDeletion()) {
                continue;
            }

            $place = $fact->place();
            $type  = $fact->attribute('TYPE');
            [$notes, $kinds, $free, $note_xrefs] = $this->factNotesJson($fact, $tree);

            $data[] = [
                'id'             => $fact->id(),
                // Ab Stufe 28: true = eine Aenderung, die auf Freigabe wartet. Sehen nur Benutzer, denen webtrees ausstehende
                // Aenderungen zeigt (Bearbeiter, Moderatoren); fuer alle anderen immer false.
                'pending'        => $fact->isPendingAddition(),
                'tag'            => $tag,
                'label'          => $this->factLabel($fact),
                // false: ein Tag, das webtrees nicht kennt (Hersteller-Tag ohne Definition, z. B. _INET).
                // Clients koennen solche Zeilen ausblenden; in webtrees selbst bleiben sie unveraendert erhalten.
                'known'          => !Registry::elementFactory()->make($fact->tag()) instanceof UnknownElement,
                'value'          => $this->factValue($fact, $tree),
                // Ab Stufe 35: der Wert, wie er im GEDCOM steht, wenn value ihn uebersetzt zeigt (1 _STAT NOT MARRIED ->
                // "unverheiratet") - Clients brauchen ihn, um den Wert wieder zu schreiben. Sonst null.
                'gedcomValue'    => $fact->value() !== $this->factValue($fact, $tree) ? $fact->value() : null,
                'type'           => $type,
                // TYPE so, wie webtrees ihn anzeigt (FAM:MARR:TYPE: civil -> "Standesamtliche Heirat"); unbekannte
                // Werte bleiben roh, ohne TYPE null.
                'typeLabel'      => $type === '' ? null : $this->plain(Registry::elementFactory()->make($fact->tag() . ':TYPE')->value($type, $tree)),
                'date'           => $this->dateJson($fact->date(), $fact->attribute('DATE')),
                'place'          => $this->placeJson($place, $fact->latitude(), $fact->longitude()),
                // Ab Stufe 33: Adresse am Ereignis (2 ADDR mit Fortsetzungen, sonst 3 ADR1), null ohne
                'address'        => $this->factAddress($fact->gedcom()),
                // Ab Stufe 36: wer das Ereignis sehen darf - visitor, member oder manager (RESN, Datenschutzregeln des Baums)
                'access'         => $this->zugang($fact),
                // Ab Stufe 34: GEDCOM-L-Angaben am Ort und an der Adresse, die sonst kein eigenes Feld haben
                'extras'         => $this->gedcomLExtras($fact->gedcom()),
                'notes'          => $notes,
                'noteKinds'      => $kinds,
                // Ab Stufe 61: je Notiz die Kennung des Notiz-Datensatzes, wenn sie am Ereignis als Verweis haengt
                // (2 NOTE @N1@), sonst null - fuer den Verweis auf GET Note. Gleiche Reihenfolge wie notes.
                'noteXrefs'      => $note_xrefs,
                'sources'        => $this->factSources($fact, $tree),
                'associates'     => $this->factAssociates($fact, $tree),
                'freeAssociates' => $free,
                // Ab Stufe 23: eine Notiz, die auf einen Notiz-Datensatz zeigt (1 NOTE @N1@) - Clients aendern sie dann
                // nicht als Text, sonst ginge die Verknuepfung verloren.
                'noteXref'       => $tag === 'NOTE' && preg_match('/^@([^@]+)@$/', $fact->value(), $nx) === 1 ? $nx[1] : null,
                // Ab Stufe 37: alle uebrigen Angaben des Fakts als Zeilen zum Anzeigen (Alter, Telefon, Abstammung ...)
                'details'        => $this->factDetails($fact, $tree),
                // Ab Stufe 45: bei NAME die Teile des Namens, wie sie darunter stehen - fuer jeden Namen, nicht nur den
                // ersten (Geburts-, Ehe-, Rufname ...). Sonst null. Bis 1.27.0 kamen sie nirgends heraus (Issue #27).
                'nameParts'      => $tag === 'NAME' ? $this->nameParts($fact) : null,
                // Ab Stufe 48: Ursache (2 CAUS) und Alter (2 AGE) wie gespeichert, null ohne - zum Bearbeiten; in
                // details stehen sie weiter so, wie webtrees sie zeigt.
                'cause'          => $fact->attribute('CAUS') === '' ? null : $fact->attribute('CAUS'),
                'age'            => $fact->attribute('AGE') === '' ? null : $fact->attribute('AGE'),
                // Ab Stufe 67: die Medien direkt am Ereignis (2 OBJE @M1@) - Urkunden-Scans an Geburt, Taufe, Heirat ...
                // Aufbau wie die Medien an einer Fundstelle; was der Betrachter nicht sehen darf, fehlt.
                'media'          => $this->factMediaJson($fact, $tree),
            ];
        }

        if ($record instanceof Individual) {
            $this->attachLevel1Associates($data);
        }

        return $data;
    }

    /**
     * Ab Stufe 34: GEDCOM-L-Angaben (Addendum zu GEDCOM 5.5.1) an einem Ereignis, die kein eigenes Feld haben: am Ort die
     * GOV-Kennung (3 _GOV), Postleitzahl (3 _POST, mit Datum) und der Maidenhead-Locator (3 _MAIDENHEAD), an der Adresse
     * der Name des Empfaengers (3 _NAME). Der Verweis auf den Ortsdatensatz (3 _LOC) steckt schon in place.location.
     *
     * @return list<array{tag:string,value:string,date:string|null}>
     */
    private function gedcomLExtras(string $gedcom): array
    {
        $out = [];
        foreach (['PLAC' => ['_GOV', '_POST', '_MAIDENHEAD'], 'ADDR' => ['_NAME']] as $parent => $tags) {
            foreach (GedcomText::subrecords("\n" . $gedcom, 2, $parent) as [, $sub]) {
                foreach ($tags as $tag) {
                    foreach (GedcomText::subrecords($sub, 3, $tag) as [$value, $inner]) {
                        if (trim($value) === '') {
                            continue;
                        }
                        $date  = trim(GedcomText::subrecords($inner, 4, 'DATE')[0][0] ?? '');
                        $out[] = ['tag' => $parent . ':' . $tag, 'value' => trim($value), 'date' => $date === '' ? null : $date];
                    }
                }
            }
        }

        return $out;
    }

    /**
     * Ab Stufe 36: die niedrigste Rolle, die einen Datensatz oder ein Ereignis sehen darf - "visitor" (Besucher), "member"
     * (angemeldete Mitglieder) oder "manager" (Verwalter). webtrees entscheidet wie auf seinen Seiten: RESN, die
     * Datenschutzregeln des Baums je Ereignisart und Person, bei Personen auch die Regeln fuer Lebende.
     */
    private function zugang(GedcomRecord|Fact $x): string
    {
        if ($x->canShow(Compat::visitor())) {
            return 'visitor';
        }

        return $x->canShow(Compat::member()) ? 'member' : 'manager';
    }

    /**
     * Ab Stufe 36: die Lebensdaten einer Person (BIRT, CHR, BAPM, DEAT, BURI, CREM, OCCU), die Besucher nicht sehen
     * duerften, obwohl die Person selbst fuer sie sichtbar ist. Leer, wenn alles oeffentlich ist.
     *
     * @return list<string>
     */
    private function eingeschraenkt(Individual $individual): array
    {
        if (!$individual->canShow(Compat::visitor())) {
            return [];
        }
        $tags = [];
        foreach ($individual->facts(['BIRT', 'CHR', 'BAPM', 'DEAT', 'BURI', 'CREM', 'OCCU']) as $fact) {
            if (!$fact->canShow(Compat::visitor())) {
                $tags[] = $this->shortTag($fact->tag());
            }
        }

        return array_values(array_unique($tags));
    }

    /**
     * Ab Stufe 34: die eindeutigen Kennungen eines Datensatzes (1 _UID, GEDCOM-L/PAF) - Programme erkennen daran denselben
     * Datensatz in zwei Dateien wieder.
     *
     * @return list<string>
     */
    private function uidsJson(GedcomRecord $record): array
    {
        return array_values(array_filter(array_map(
            static fn (array $t): string => trim($t[0]),
            GedcomText::subrecords("\n" . $record->gedcom(), 1, '_UID')
        ), static fn (string $v): bool => $v !== ''));
    }

    /** Adresse eines Ereignisses: "2 ADDR" mit "3 CONT"-Zeilen; ohne Wert die Zeile "3 ADR1". Null, wenn keine. */
    private function factAddress(string $gedcom): string|null
    {
        if (preg_match('/\n2 ADDR ?([^\n]*)((?:\n3 [^\n]*)*)/', $gedcom, $m) !== 1) {
            return null;
        }

        $text = trim(GedcomText::withContinuations($m[1], $m[2], 2));

        if ($text === '' && preg_match('/\n3 ADR1 ([^\n]*)/', $m[2], $a) === 1) {
            $text = trim($a[1]);
        }

        return $text === '' ? null : $text;
    }

    /**
     * "1 ASSO @I…@" + "2 RELA godparent" an der Person (GEDCOM 5.5.1, ältere Exporte): der Pate erscheint
     * zusaetzlich bei der Taufe (CHR, sonst BAPM) mit level1: true. Der Fakt ASSO selbst bleibt in der Liste stehen -
     * so, wie ihn aeltere Clients kennen; neuere blenden ihn aus, wenn sie ihn ueber die Taufe zeigen.
     *
     * @param array<int,array<string,mixed>> $data
     */
    private function attachLevel1Associates(array &$data): void
    {
        $target = null;

        foreach (['CHR', 'BAPM'] as $tag) {
            foreach ($data as $i => $fact) {
                if ($fact['tag'] === $tag) {
                    $target = $i;
                    break 2;
                }
            }
        }

        if ($target === null) {
            return;
        }

        foreach ($data as $fact) {
            if ($fact['tag'] === 'ASSO') {
                foreach ($fact['associates'] as $associate) {
                    if ($associate['role'] === 'godparent') {
                        $data[$target]['associates'][] = $associate;
                    }
                }
            }
        }
    }

    /**
     * Verknuepfte Personen eines Ereignisses (2 _ASSO @I…@ mit 3 RELA, 3 NOTE, 3 SOUR) - Paten, Trauzeugen ... Bei
     * einem Fakt "1 ASSO" an der Person ist der Fakt selbst die Verknuepfung (ein Eintrag, level1: true).
     *
     * @return array<int,array<string,mixed>>
     */
    private function factAssociates(Fact $fact, Tree $tree): array
    {
        if ($this->shortTag($fact->tag()) === 'ASSO') {
            [, $rest] = array_pad(explode("\n", $fact->gedcom(), 2), 2, '');
            $entry    = $this->associateJson($fact->value(), $rest === '' ? '' : "\n" . $rest, 1, $tree, true, $fact);

            return $entry === null ? [] : [$entry];
        }

        $data = [];

        foreach (GedcomText::subrecords($fact->gedcom(), 2, '_ASSO') as [$value, $sub]) {
            $entry = $this->associateJson($value, $sub, 2, $tree, false, $fact);

            if ($entry !== null) {
                $data[] = $entry;
            }
        }

        return $data;
    }

    /**
     * Ein Eintrag fuer associates[]. Datenschutz wie bei verborgenen Kindern: darf der Betrachter die Person nicht
     * sehen, bleiben nur xref und private: true - kein Name, kein Geschlecht. Darf er nicht einmal den Verweis sehen
     * (canShowName), faellt der Eintrag ganz weg. Verweise auf fehlende Datensaetze fallen weg.
     *
     * @return array<string,mixed>|null
     */
    private function associateJson(string $value, string $sub, int $level, Tree $tree, bool $level1, Fact|null $fact = null): array|null
    {
        if (preg_match('/^@([^@]+)@$/', trim($value), $match) !== 1) {
            return null;
        }

        $individual = Registry::individualFactory()->make($match[1], $tree);

        if (!$individual instanceof Individual || !$individual->canShowName()) {
            return null;
        }

        $sub_level       = $level + 1;
        $private = !$individual->canShow();
        $rela    = trim(GedcomText::subrecords($sub, $sub_level, 'RELA')[0][0] ?? '');
        $role    = $this->associateRole($rela);

        return [
            'xref'    => $match[1],
            'name'    => $private ? null : $this->recordName($individual),
            'sex'     => $private ? null : $this->sexCode($individual),
            'rela'    => $rela,
            'role'    => $role,
            'label'   => $this->associateLabel($rela, $role, $private ? 'U' : $this->sexCode($individual)),
            'private' => $private,
            // Ab Stufe 36: wer den Paten/Zeugen sehen darf (ein lebender Pate gehoert nicht in ein Buch fuer Besucher)
            'access'  => $this->zugang($individual),
            'level1'  => $level1,
            'notes'   => $this->notesFromBlock($sub, $sub_level, $tree),
            'sources' => $this->sourcesFromBlock($sub, $sub_level, $tree),
            // Ab Stufe 52: Alter beim Ereignis und Verwandtschaft zur Person bzw. zu den Ehepartnern - wie webtrees
            // es neben Paten und Zeugen zeigt ("32 Jahre", "Tante").
            'age'           => $private || $fact === null ? null : $this->associateAge($individual, $fact),
            'relationships' => $private || $fact === null ? [] : $this->associateRelationships($individual, $fact),
        ];
    }

    /** Alter des Beteiligten am Tag des Ereignisses, in der Sprache der Anfrage; null ohne beide Daten oder bei der Person selbst. */
    private function associateAge(Individual $individual, Fact $fact): string|null
    {
        if ($individual === $fact->record() || !$individual->getBirthDate()->isOK() || !$fact->date()->isOK()) {
            return null;
        }

        return (string) new Age($individual->getBirthDate(), $fact->date());
    }

    /**
     * Verwandtschaft des Beteiligten: bei einer Person zu ihr, bei einer Familie zu beiden Ehepartnern. Wie in webtrees
     * nur, wenn das Beziehungs-Diagramm fuer den Betrachter freigegeben ist; Ehepartner, die er nicht sehen darf, fehlen.
     *
     * @return array<int,array{xref:string,name:string}>
     */
    private function associateRelationships(Individual $individual, Fact $fact): array
    {
        $record = $fact->record();
        $to     = $record instanceof Individual ? [$record] : ($record instanceof Family ? $record->spouses()->all() : []);
        $chart  = Registry::container()->get(ModuleService::class)
            ->findByComponent(ModuleChartInterface::class, $individual->tree(), Auth::user())
            ->first(static fn (ModuleInterface $module): bool => $module instanceof RelationshipsChartModule);

        if ($chart === null) {
            return [];
        }

        $data = [];

        foreach ($to as $person) {
            if ($person === $individual || !$person->canShow()) {
                continue;
            }

            $name = Registry::container()->get(RelationshipService::class)->getCloseRelationshipName($person, $individual);

            if ($name !== '') {
                $data[] = ['xref' => $person->xref(), 'name' => trim(html_entity_decode(strip_tags($name), ENT_QUOTES | ENT_HTML5))];
            }
        }

        return $data;
    }

    private function visibleXref(Individual|null $individual): string|null
    {
        return $individual instanceof Individual && $individual->canShow() ? $individual->xref() : null;
    }

    /**
     * RELA normalisiert, ohne Ruecksicht auf Gross-/Kleinschreibung: godparent, witness oder other.
     */
    /**
     * RELA als Schluessel von webtrees: klein, Leerzeichen und Bindestriche als Unterstrich. Andere Programme schreiben
     * "Registry officer" oder "Civil-registrar", webtrees kennt registry_officer und civil_registrar.
     */
    private static function relaKey(string $rela): string
    {
        return (string) preg_replace('/[\s-]+/u', '_', mb_strtolower(trim($rela)));
    }

    private function associateRole(string $rela): string
    {
        $rela = self::relaKey($rela);

        if (in_array($rela, ['godparent', 'godfather', 'godmother', 'pate', 'patin', 'taufpate', 'taufpatin', 'gevatter', 'gevatterin'], true)) {
            return 'godparent';
        }

        if (in_array($rela, ['witness', 'trauzeuge', 'trauzeugin', 'zeuge', 'zeugin'], true)) {
            return 'witness';
        }

        return 'other';
    }

    /**
     * Beschriftung wie webtrees (RelationIsDescriptor): "godparent" wird nach dem Geschlecht der verknuepften Person zu
     * "Pate"/"Patin". Werte, die webtrees nicht kennt (godfather, Gevatter ...), bekommen die Beschriftung ihrer Rolle;
     * sonst bleibt der Rohwert.
     */
    private function associateLabel(string $rela, string $role, string $sex): string
    {
        $element = Registry::elementFactory()->make('INDI:*:_ASSO:RELA');
        $element = $element instanceof RelationIsDescriptor ? $element : new RelationIsDescriptor('');
        $values  = $element->values(Compat::sexArgument($sex)) + $element->values(Compat::sexArgument('U'));
        $key     = self::relaKey($rela);

        return $values[$key] ?? ($role === 'other' ? $rela : $values[$role] ?? $rela);
    }

    /**
     * Gegenrichtung (ab Stufe 19): bei welchen Ereignissen anderer Personen und Familien diese Person als Pate, Zeuge ...
     * steht - wie webtrees' IndividualFactsService ueber die Verknuepfungen ASSO und _ASSO. Nur sichtbare Datensaetze
     * (LinkedRecordService filtert) und sichtbare Fakten (facts()). Ein "1 ASSO" an der Person zaehlt mit: steht er
     * fuer einen Paten und hat die Person eine Taufe, wird deren Ereignis genannt (level1: true). Nach Datum sortiert.
     *
     * @return array<int,array<string,mixed>>
     */
    private function associatedIn(Individual $individual): array
    {
        $service = Registry::container()->get(LinkedRecordService::class);
        $records = new Collection();

        foreach (['ASSO', '_ASSO'] as $type) {
            $records = $records->merge($service->linkedIndividuals($individual, $type))->merge($service->linkedFamilies($individual, $type));
        }

        $pointer = '@' . $individual->xref() . '@';
        $data    = [];
        $order   = [];

        foreach ($records->unique(static fn (GedcomRecord $record): string => $record->xref()) as $record) {
            $facts   = $record->facts()->filter(static fn (Fact $fact): bool => !$fact->isPendingDeletion());
            $baptism = $facts->first(fn (Fact $fact): bool => $this->shortTag($fact->tag()) === 'CHR')
                ?? $facts->first(fn (Fact $fact): bool => $this->shortTag($fact->tag()) === 'BAPM');

            foreach ($facts as $fact) {
                $links = [];

                if ($this->shortTag($fact->tag()) === 'ASSO' && trim($fact->value()) === $pointer) {
                    $links[] = [trim($fact->attribute('RELA')), true];
                }

                foreach (GedcomText::subrecords($fact->gedcom(), 2, '_ASSO') as [$value, $sub]) {
                    if (trim($value) === $pointer) {
                        $links[] = [trim(GedcomText::subrecords($sub, 3, 'RELA')[0][0] ?? ''), false];
                    }
                }

                foreach ($links as [$rela, $level1]) {
                    $role  = $this->associateRole($rela);
                    $shown = $level1 && $role === 'godparent' && $baptism instanceof Fact ? $baptism : $fact;
                    $date  = $shown->date();

                    $order[] = $date->isOK() ? $date->minimumJulianDay() : PHP_INT_MAX;
                    $data[]  = [
                        'record'     => $record->xref(),
                        'recordType' => $record instanceof Family ? 'FAM' : 'INDI',
                        'name'       => $this->recordName($record),
                        'tag'        => $this->shortTag($shown->tag()),
                        'label'      => $this->factLabel($shown),
                        'factId'     => $shown->id(),
                        'date'       => $this->dateJson($date),
                        'place'      => $this->placeJson($shown->place(), null, null),
                        'rela'       => $rela,
                        'role'       => $role,
                        'label2'     => $this->associateLabel($rela, $role, $this->sexCode($individual)),
                        'level1'     => $level1,
                        'url'        => $record->url(),
                        // Bei Familien die Partner, damit ein Client den Eintrag oeffnen kann - nur sichtbare
                        'husband'    => $record instanceof Family ? $this->visibleXref($record->husband()) : null,
                        'wife'       => $record instanceof Family ? $this->visibleXref($record->wife()) : null,
                    ];
                }
            }
        }

        $keys = array_keys($data);
        usort($keys, static fn (int $a, int $b): int => $order[$a] <=> $order[$b] ?: $a <=> $b);

        return array_map(static fn (int $key): array => $data[$key], $keys);
    }

    /**
     * Ab Stufe 67: die Medien direkt an einem Ereignis (2 OBJE @M1@, GEDCOM 5.5.1 MULTIMEDIA_LINK im EVENT_DETAIL),
     * je Datei ein Eintrag wie bei den Medien einer Fundstelle. Medien an den Fundstellen des Ereignisses (3 OBJE)
     * stehen weiter dort.
     *
     * @return list<array<string,mixed>>
     */
    private function factMediaJson(Fact $fact, Tree $tree): array
    {
        $data = [];

        foreach (GedcomText::subrecords("\n" . $fact->gedcom(), 2, 'OBJE') as [$obje]) {
            if (preg_match('/^@([^@]+)@$/', trim($obje), $match) === 1) {
                $medium = Registry::mediaFactory()->make($match[1], $tree);

                if ($medium instanceof Media && $medium->canShow()) {
                    $data = [...$data, ...$this->mediaFilesJson($medium)];
                }
            }
        }

        return $data;
    }

    /**
     * @return array<int,array<string,mixed>>
     */
    private function mediaJson(GedcomRecord $record): array
    {
        $data = [];

        // Das Hauptfoto bestimmt webtrees selbst: das erste verknuepfte Medienobjekt mit einem Bild.
        $primary = $record instanceof Individual ? $record->findHighlightedMediaFile()?->media()->xref() : null;

        foreach ($record->facts(['OBJE']) as $fact) {
            $media = $fact->target();

            if (!$media instanceof Media || !$media->canShow()) {
                continue;
            }

            foreach ($this->mediaFilesJson($media) as $file) {
                // factId: die Verknuepfung (1 OBJE @M1@) - fuer UnlinkMedia und PrimaryMedia.
                // highlighted (ab Stufe 34): GEDCOM-L "_PRIM Y" am Verweis oder an der Datei - so markieren andere Programme
                // das Bild, das sie als Hauptbild zeigen; webtrees selbst nimmt weiter das erste Bild (primary).
                // crop: GEDCOM 7 "2 CROP" am Verweis - der Ausschnitt dieses Datensatzes, das Bild selbst bleibt ganz.
                $data[] = $file + ['factId' => $fact->id(), 'primary' => $media->xref() === $primary,
                    'highlighted' => strtoupper(trim($fact->attribute('_PRIM'))) === 'Y' || preg_match('/\n2 _PRIM Y\b/i', $media->gedcom()) === 1,
                    'crop' => self::cropJson($fact->gedcom())];
            }
        }

        return $data;
    }

    /**
     * Der Ausschnitt eines Medienverweises (GEDCOM 7: "2 CROP" mit "3 TOP/LEFT/HEIGHT/WIDTH", in Pixeln) oder null.
     * Fehlende Angaben sind null - TOP und LEFT dann 0, HEIGHT und WIDTH bis zum Bildrand, wie GEDCOM 7 es vorsieht.
     *
     * @return array{top:int|null,left:int|null,height:int|null,width:int|null}|null
     */
    public static function cropJson(string $link_gedcom): array|null
    {
        if (preg_match('/\n2 CROP(?: [^\n]*)?((?:\n[3-9] [^\n]*)*)/', $link_gedcom, $match) !== 1) {
            return null;
        }

        $crop = [];

        foreach (['top' => 'TOP', 'left' => 'LEFT', 'height' => 'HEIGHT', 'width' => 'WIDTH'] as $key => $tag) {
            $crop[$key] = preg_match('/\n3 ' . $tag . ' (\d+)/', $match[1], $value) === 1 ? (int) $value[1] : null;
        }

        return $crop;
    }

    /**
     * Die Dateien eines Medienobjekts. Defekte oder fehlende Dateien werden uebersprungen.
     *
     * @return array<int,array<string,mixed>>
     */
    private function mediaFilesJson(Media $media): array
    {
        $data = [];

        // Ab Stufe 52: Notizen des Medienobjekts (1 NOTE, Text oder gemeinsame Notiz) - webtrees zeigt sie beim Bild.
        $notes = [];

        foreach ($media->facts(['NOTE']) as $fact) {
            $note = $fact->target();
            $text = $note instanceof Note ? ($note->canShow() ? $note->getNote() : '') : $fact->value();

            if (trim($text) !== '') {
                $notes[] = $text;
            }
        }

        foreach ($media->mediaFiles() as $media_file) {
            $is_image = $media_file->isImage();
            $thumb    = $is_image ? $media_file->imageUrl(self::PREVIEW_SIZE, self::PREVIEW_SIZE, 'contain') : null;
            $full     = $media_file->isExternal() ? $media_file->filename() : $media_file->downloadUrl('inline');

            $data[] = [
                'xref'    => $media->xref(),
                'title'   => $media_file->title() !== '' ? $media_file->title() : $this->recordName($media),
                'mime'    => $media_file->mimeType(),
                'isImage' => $is_image,
                'thumb'   => $thumb,
                'file'    => $full,
                'url'     => $media->url(),
                // Pfad der Datei im Medienordner des Baums (ab Stufe 9) - damit eine App die Datei bei anderen Modulen
                // benennen kann, etwa um ueber Sammlungen EXIF zu schreiben. null bei Internetadressen.
                'path'    => $media_file->isExternal() ? null : $media_file->filename(),
                // Art (FORM:TYPE, z. B. photo, document) und Format (jpg, pdf) - ab Stufe 23
                'type'    => $media_file->type() === '' ? null : $media_file->type(),
                'format'  => $media_file->format() === '' ? null : $media_file->format(),
                'notes'   => $notes,
            ];
        }

        return $data;
    }

    /**
     * @return array<string,mixed>|null
     */
    /**
     * Ab Stufe 44: Geburts- und Sterbedatum, aus denen webtrees die Lebensjahre (lifespan) bildet, so wie sie im GEDCOM
     * stehen ("ABT 1865", "BET 1915 AND 1918") - lifespan zeigt nur die Jahre, ein Client kann so ungenaue kennzeichnen.
     * Dieselbe Auswahl wie Individual::getBirthDate()/getDeathDate(): das erste gueltige Datum von BIRT, sonst CHR,
     * BAPM (DEAT, BURI, CREM). Nur sichtbare Ereignisse (facts() wendet den Datenschutz an); null, wo es keins gibt.
     *
     * @return array{birth:string|null,death:string|null}
     */
    private function lifespanGedcom(Individual $individual): array
    {
        $life = $this->lifespanSource($individual);

        return ['birth' => $life['birth'], 'death' => $life['death']];
    }

    /**
     * Wie lifespanGedcom(), dazu ab Stufe 51 birthTag und deathTag: das Ereignis, aus dem das Datum stammt.
     *
     * @return array{birth:string|null,death:string|null,birthTag:string|null,deathTag:string|null}
     */
    private function lifespanSource(Individual $individual): array
    {
        $first = static function (array $tags) use ($individual): array {
            if (!$individual->canShow()) {
                return [null, null];
            }

            foreach ($tags as $tag) {
                foreach ($individual->facts([$tag], false, null, true) as $fact) {
                    if ($fact->date()->isOK()) {
                        return [$fact->attribute('DATE'), $tag];
                    }
                }
            }

            return [null, null];
        };

        [$birth, $birth_tag] = $first(['BIRT', 'CHR', 'BAPM']);
        [$death, $death_tag] = $first(['DEAT', 'BURI', 'CREM']);

        return ['birth' => $birth, 'death' => $death, 'birthTag' => $birth_tag, 'deathTag' => $death_tag];
    }

    private function eventJson(Date $date, Place $place, string $gedcom = '', string|null|false $tag = false, array $coordinates = [null, null]): array|null
    {
        $date_json  = $this->dateJson($date, $gedcom);
        $place_json = $this->placeJson($place, $coordinates[0], $coordinates[1]);

        if ($date_json === null && $place_json === null) {
            return null;
        }

        // $tag nur bei Geburt und Tod einer Person (ab Stufe 51): das Ereignis, aus dem das Datum stammt
        return ['date' => $date_json, 'place' => $place_json] + ($tag === false ? [] : ['tag' => $tag]);
    }

    /**
     * Ab Stufe 61: die Koordinaten, die am Ereignis selbst stehen (3 MAP unter 2 PLAC) - vom ersten der Ereignisse $tags,
     * das diesen Ort nennt und Koordinaten hat. So rechnet auch die Karte der Vorfahren im Kern: erst das Ereignis, dann
     * die geografischen Daten von webtrees (das Zweite uebernimmt placeJson()).
     *
     * @param array<string> $tags
     *
     * @return array{0:float|null,1:float|null}
     */
    private function eventCoordinates(GedcomRecord $record, array $tags, Place $place): array
    {
        if ($place->gedcomName() === '') {
            return [null, null];
        }

        foreach ($record->facts($tags) as $fact) {
            if ($fact->place()->gedcomName() === $place->gedcomName() && $fact->latitude() !== null && $fact->longitude() !== null) {
                return [$fact->latitude(), $fact->longitude()];
            }
        }

        return [null, null];
    }

    private const CALENDAR_NAMES = [
        '@#DGREGORIAN@' => 'gregorian',
        '@#DJULIAN@'    => 'julian',
        '@#DHEBREW@'    => 'jewish',
        '@#DFRENCH R@'  => 'french',
        '@#DHIJRI@'     => 'hijri',
        '@#DJALALI@'    => 'jalali',
        '@#DROMAN@'     => 'roman',
    ];

    /**
     * @return array<string,mixed>|null
     */
    private function dateJson(Date $date, string $gedcom = ''): array|null
    {
        // Ab Stufe 44: ein Datum, das nur aus Text in Klammern besteht ("(um die Jahrhundertwende)"), kommt mit diesem Text,
        // year 0 und jd 0 - wie webtrees ein Datum ohne Tag bewertet. Nur, wo das GEDCOM-Datum mitkommt (Ereignisse).
        if (!$date->isOK() && $gedcom !== '' && GedcomText::isDatePhrase($gedcom)) {
            return [
                'text'     => $this->plain(trim($gedcom, " ()")),
                'year'     => 0,
                'jd'       => 0,
                'calendar' => 'gregorian',
                'gedcom'   => $gedcom,
            ];
        }

        if (!$date->isOK()) {
            return null;
        }

        $json = [
            'text' => $this->plain($date->display()),
            'year' => $date->gregorianYear(),
            'jd'   => $date->minimumJulianDay(),
            // Kalender, in dem das Datum geschrieben ist (Stufe 43): gregorian, julian, jewish, french, hijri, jalali, roman
            'calendar' => self::CALENDAR_NAMES[Compat::calendarEscape($date->minimumDate())] ?? 'gregorian',
        ];

        // Bei Ereignissen zusaetzlich das Datum, wie es im GEDCOM steht ("ABT 1850", "9 NOV 1957") - damit ein
        // Client es zum Bearbeiten vorbelegen kann, ohne die Anzeige ("um 1850") zurueckuebersetzen zu muessen.
        if ($gedcom !== '') {
            $json['gedcom'] = $gedcom;
        }

        return $json;
    }

    /**
     * @return array<string,mixed>|null
     */
    private function placeJson(Place $place, float|null $latitude, float|null $longitude): array|null
    {
        if ($place->gedcomName() === '') {
            return null;
        }

        // Steht am Ereignis keine Koordinate (2 PLAC / 3 MAP), kennt webtrees den Ort vielleicht aus seiner
        // Ortstabelle (Verwaltung -> Geografische Daten).
        if ($latitude === null || $longitude === null) {
            $location  = new PlaceLocation($place->gedcomName());
            $latitude  = $location->latitude();
            $longitude = $location->longitude();
        }

        return [
            'name'  => $place->gedcomName(),
            'short' => $this->plain($place->shortName()),
            'lat'   => $latitude,
            'lng'   => $longitude,
        ];
    }

    /**
     * Fuer unbekannte (Hersteller-)Tags liefert webtrees das Tag samt Pfad ("INDI:_INET") - dann nur das Tag.
     */
    private function factLabel(Fact $fact): string
    {
        $label = $this->plain($fact->label());

        return preg_match('/^[A-Z_]+(:[A-Z0-9_]+)+$/', $label) === 1 ? $this->shortTag($label) : $label;
    }

    /**
     * Wert eines Ereignisses so, wie webtrees ihn anzeigt (Geschlecht, Ja/Nein, Notiztext ...), ohne HTML.
     */
    private function factValue(Fact $fact, Tree $tree): string
    {
        $value = $fact->value();

        if ($value === '') {
            return '';
        }

        // Mit Zeilen: Notizen und andere Texte ueber mehrere Zeilen (CONT) behalten ihre Umbrueche.
        return $this->plainLines(Registry::elementFactory()->make($fact->tag())->value($value, $tree));
    }

    /**
     * Notizen eines Ereignisses (2 NOTE) samt Einordnung: notes (die Texte), noteKinds (parallel dazu:
     * "note" oder "associates") und freeAssociates - zuerst aus den GEDCOM-L-Tags "2 _GODP <Text>" (Paten, unter
     * CHR/BAPM) und "2 _WITN <Text>" (Zeugen; GEDCOM-L, webtrees kennt sie), je Person eine Zeile
     * ("Friedrich Plate, Anbauer zu Celle"): name bis zum ersten Komma, detail der Rest; eine Zeile mit ";" zaehlt wie
     * eine Notiz "Paten: …" als Liste. Danach die Eintraege aus solchen Notizen (siehe freeAssociates()).
     *
     * @return array{0:array<int,string>,1:array<int,string>,2:array<int,array<string,mixed>>}
     */
    private function factNotesJson(Fact $fact, Tree $tree): array
    {
        $notes = [];
        $kinds = [];
        $xrefs = [];
        $free  = [];

        foreach (['_GODP' => 'godparent', '_WITN' => 'witness'] as $tag => $role) {
            foreach (GedcomText::subrecords($fact->gedcom(), 2, $tag) as [$value, $sub]) {
                $text = GedcomText::withContinuations($value, $sub, 2);
                $free = [...$free, ...$this->freeEntries($role, str_contains($text, ';') ? $text : $text . ';')];
            }
        }

        foreach ($this->notesWithXrefs($fact->gedcom(), 2, $tree) as [$text, $xref]) {
            $entries = $this->freeAssociates($text);
            $notes[] = $text;
            $xrefs[] = $xref;
            $kinds[] = $entries === null ? 'note' : 'associates';
            $free    = [...$free, ...$entries ?? []];
        }

        return [$notes, $kinds, $free, $xrefs];
    }

    /**
     * Notizen "<ebene> NOTE" in einem Block: Texte mit Fortsetzungen (CONT = neue Zeile, CONC = angehaengt), Verweise
     * auf Notiz-Datensaetze aufgeloest - nur sichtbare. Leere fallen weg.
     *
     * @return array<int,string>
     */
    private function notesFromBlock(string $block, int $level, Tree $tree): array
    {
        return array_map(static fn (array $note): string => $note[0], $this->notesWithXrefs($block, $level, $tree));
    }

    /**
     * Wie notesFromBlock(), je Notiz mit der Kennung des Notiz-Datensatzes (null bei einer Notiz als Text).
     *
     * @return array<int,array{0:string,1:string|null}>
     */
    private function notesWithXrefs(string $block, int $level, Tree $tree): array
    {
        $notes = [];

        foreach (GedcomText::subrecords($block, $level, 'NOTE') as [$value, $sub]) {
            $xref = null;

            if (preg_match('/^@([^@]+)@$/', trim($value), $match) === 1) {
                $note = Registry::noteFactory()->make($match[1], $tree);
                $text = $note instanceof Note && $note->canShow() ? $note->getNote() : '';
                $xref = $match[1];
            } else {
                $text = GedcomText::withContinuations($value, $sub, $level);
            }

            if (trim($text) !== '') {
                $notes[] = [$text, $xref];
            }
        }

        return $notes;
    }

    /**
     * Freie Paten und Trauzeugen - Personen ohne eigenen Datensatz - aus einer Notiz, die mit "Paten:", "Taufpaten:",
     * "Gevattern:", "Trauzeugen:" oder "Zeugen:" beginnt (Gross-/Kleinschreibung egal). Personen trennt ";", name ist
     * der Text bis zum ersten Komma, detail der Rest. Alte Schreibweise nur mit Kommas: ein Eintrag mit name null und
     * dem ganzen Text - nicht raten. null, wenn die Notiz keine solche Liste ist.
     *
     * @return array<int,array<string,mixed>>|null
     */
    private function freeAssociates(string $text): array|null
    {
        if (preg_match('/^(paten|taufpaten|gevattern|trauzeugen|zeugen):\s*(.*)$/isu', trim($text), $match) !== 1) {
            return null;
        }

        return $this->freeEntries(in_array(mb_strtolower($match[1]), ['trauzeugen', 'zeugen'], true) ? 'witness' : 'godparent', $match[2]);
    }

    /**
     * Die Personen einer Liste "A, Beruf zu Ort; B, …" (siehe freeAssociates()).
     *
     * @return array<int,array<string,mixed>>
     */
    private function freeEntries(string $role, string $text): array
    {
        $rest = GedcomText::line($text);

        if ($rest === '') {
            return [];
        }

        if (!str_contains($rest, ';')) {
            return [['role' => $role, 'name' => null, 'detail' => null, 'text' => $rest]];
        }

        $entries = [];

        foreach (explode(';', $rest) as $part) {
            $part = trim($part);

            if ($part === '') {
                continue;
            }

            [$name, $detail] = array_pad(array_map(trim(...), explode(',', $part, 2)), 2, null);
            $entries[]       = ['role' => $role, 'name' => $name, 'detail' => $detail, 'text' => $part];
        }

        return $entries;
    }

    /**
     * Kopfdaten einer Quelle: Titel, Autor, Publikation, Kurztitel, erstes sichtbares Archiv mit Signatur.
     *
     * @return array<string,mixed>
     */
    private function sourceSummary(Source $source): array
    {
        $attr = static fn (string $tag): string => GedcomText::firstValue($source->gedcom(), 1, $tag);
        $repos = $this->sourceRepositories($source);
        $repo  = $repos[0] ?? null;

        return [
            'xref'         => $source->xref(),
            'title'        => $this->recordName($source),
            'author'       => $attr('AUTH'),
            'publication'  => $attr('PUBL'),
            'abbreviation' => $attr('ABBR'),
            'repository'   => $repo['name'] ?? '',
            'callNumber'   => $repo['callNumber'] ?? '',
            // Ab Stufe 55: alle Archive der Quelle (repository und callNumber nennen nur das erste)
            'repositories' => $repos,
            'canEdit'      => $source->canEdit(),
            'url'          => $source->url(),
        ];
    }

    /**
     * Ab Stufe 68: der Abschnitt "Daten" einer Quelle (1 DATA) - was sie verzeichnet: je "2 EVEN" die Ereignisarten mit
     * Zeitraum (3 DATE) und Ort (3 PLAC), dazu die Behoerde (2 AGNC) und die Notizen (2 NOTE, nur zum Lesen).
     * Mehrere "1 DATA" (laut GEDCOM unzulaessig, kommt vor) werden zusammengefasst; ohne DATA ist alles leer.
     *
     * @return array{events:list<array<string,mixed>>,agency:string,notes:list<string>}
     */
    private function sourceData(Source $source): array
    {
        $tree   = $source->tree();
        $events = [];
        $agency = '';
        $notes  = [];

        foreach ($source->facts(['DATA']) as $fact) {
            if (!$fact->canShow()) {
                continue;
            }

            $gedcom = $fact->gedcom();

            foreach (GedcomText::subrecords($gedcom, 2, 'EVEN') as [$value, $sub]) {
                $types = [];

                foreach (GedcomText::eventTypes($value) as $tag) {
                    $label = $tag;

                    foreach (['INDI', 'FAM'] as $record_type) {
                        $element = Registry::elementFactory()->make($record_type . ':' . $tag);

                        if (!$element instanceof UnknownElement) {
                            $label = $this->plain($element->label());
                            break;
                        }
                    }

                    $types[] = ['tag' => $tag, 'label' => $label];
                }

                $date = trim(GedcomText::subrecords($sub, 3, 'DATE')[0][0] ?? '');

                $events[] = [
                    'types' => $types,
                    'date'  => $date === '' ? null : $this->dateJson(new Date($date), $date),
                    'place' => trim(GedcomText::subrecords($sub, 3, 'PLAC')[0][0] ?? ''),
                ];
            }

            if ($agency === '') {
                $agnc   = GedcomText::subrecords($gedcom, 2, 'AGNC')[0] ?? null;
                $agency = $agnc === null ? '' : trim(GedcomText::withContinuations($agnc[0], $agnc[1], 2));
            }

            foreach (GedcomText::subrecords($gedcom, 2, 'NOTE') as [$value, $sub]) {
                if (preg_match('/^@([^@]+)@$/', trim($value), $match) === 1) {
                    $note = Registry::noteFactory()->make($match[1], $tree);
                    $text = $note instanceof Note && $note->canShow() ? $note->getNote() : '';
                } else {
                    $text = GedcomText::withContinuations($value, $sub, 2);
                }

                if (trim($text) !== '') {
                    $notes[] = $text;
                }
            }
        }

        return ['events' => $events, 'agency' => $agency, 'notes' => $notes];
    }

    /**
     * Archive einer Quelle (1 REPO @R1@ mit 2 CALN), nur sichtbare.
     *
     * @return array<int,array{xref:string,name:string,callNumber:string}>
     */
    private function sourceRepositories(Source $source): array
    {
        $data = [];

        foreach (GedcomText::subrecords("\n" . $source->gedcom(), 1, 'REPO') as [$value, $sub]) {
            if (preg_match('/^@([^@]+)@$/', trim($value), $m) !== 1) {
                continue;
            }
            $repo = Registry::repositoryFactory()->make($m[1], $source->tree());
            if ($repo instanceof Repository && $repo->canShow()) {
                $data[] = ['xref' => $m[1], 'name' => $this->recordName($repo), 'callNumber' => GedcomText::subrecords($sub, 2, 'CALN')[0][0] ?? ''];
            }
        }

        return $data;
    }

    /**
     * Quellenverweise eines Ereignisses (2 SOUR), vollstaendig ab Stufe 18.
     *
     * @return array<int,array<string,mixed>>
     */
    private function factSources(Fact $fact, Tree $tree): array
    {
        // Ein allgemeiner Verweis am Datensatz ("1 SOUR @S1@" mit 2 PAGE ...) ist selbst der Verweis
        if ($this->shortTag($fact->tag()) === 'SOUR') {
            [, $rest] = array_pad(explode("\n", $fact->gedcom(), 2), 2, '');
            $citation = $this->citationJson($fact->value(), $rest === '' ? '' : "\n" . $rest, 1, $tree);

            return $citation === null ? [] : [$citation];
        }

        return $this->sourcesFromBlock($fact->gedcom(), 2, $tree);
    }

    /**
     * Quellenverweise "<ebene> SOUR" in einem Block (Ereignis, _ASSO ...), nur sichtbare Quellen.
     *
     * @return array<int,array<string,mixed>>
     */
    private function sourcesFromBlock(string $block, int $level, Tree $tree): array
    {
        $sources = [];

        foreach (GedcomText::subrecords($block, $level, 'SOUR') as [$value, $sub]) {
            $citation = $this->citationJson($value, $sub, $level, $tree);

            if ($citation !== null) {
                $sources[] = $citation;
            }
        }

        return $sources;
    }

    /**
     * Ein Quellenverweis: die Quelle (Datensatz "@S1@" oder eine Text-Quelle ohne Datensatz, "laut Martha Meier"),
     * Seite (PAGE), Qualitaet (QUAY 0-3), Datum und Text der Fundstelle (DATA/DATE, DATA/TEXT), Notizen und Medien.
     * Eine Quelle, die der Betrachter nicht sehen darf, faellt samt Seite weg - wie in webtrees.
     *
     * @return array<string,mixed>|null
     */
    private function citationJson(string $value, string $sub, int $level, Tree $tree): array|null
    {
        $sub_level = $level + 1;

        if (preg_match('/^@([^@]+)@$/', trim($value), $match) === 1) {
            $source = Registry::sourceFactory()->make($match[1], $tree);

            if ($source === null || !$source->canShow()) {
                return null;
            }

            $xref  = $match[1];
            $title = $this->recordName($source);
        } else {
            $xref  = '';
            $title = GedcomText::withContinuations($value, $sub, $level);
        }

        $first  = static fn (string $tag): array|null => GedcomText::subrecords($sub, $sub_level, $tag)[0] ?? null;
        $page  = $first('PAGE');
        $quay  = $first('QUAY');
        $data  = $first('DATA');
        $date_gedcom = $data !== null ? (GedcomText::subrecords($data[1], $sub_level + 1, 'DATE')[0][0] ?? '') : '';
        $texts = $data !== null ? array_map(static fn (array $t): string => GedcomText::withContinuations($t[0], $t[1], $sub_level + 1),
            GedcomText::subrecords($data[1], $sub_level + 1, 'TEXT')) : [];
        // Eine Text-Quelle darf ihren Text auch direkt unter sich tragen (3 TEXT statt 3 DATA / 4 TEXT)
        if ($xref === '') {
            $texts = [...$texts, ...array_map(static fn (array $t): string => GedcomText::withContinuations($t[0], $t[1], $sub_level),
                GedcomText::subrecords($sub, $sub_level, 'TEXT'))];
        }

        $notes = $this->notesFromBlock($sub, $sub_level, $tree);

        // Ab Stufe 52: das Ereignis, zu dem die Fundstelle gehoert (3 EVEN, 4 ROLE) - webtrees zeigt "Ereignis: Kindstaufe".
        $even  = $first('EVEN');
        $event = null;

        if ($even !== null && trim($even[0]) !== '') {
            $plain = static fn (string $html): string => trim(html_entity_decode(strip_tags($html), ENT_QUOTES | ENT_HTML5));
            $role  = trim(GedcomText::subrecords($even[1], $sub_level + 1, 'ROLE')[0][0] ?? '');
            $event = [
                'tag'   => trim($even[0]),
                'label' => $plain(Registry::elementFactory()->make('INDI:SOUR:EVEN')->value(trim($even[0]), $tree)),
                'role'  => $role === '' ? null : $plain(Registry::elementFactory()->make('INDI:SOUR:EVEN:ROLE')->value($role, $tree)),
            ];
        }

        $media = [];
        foreach (GedcomText::subrecords($sub, $sub_level, 'OBJE') as [$obje]) {
            if (preg_match('/^@([^@]+)@$/', trim($obje), $obje_match) === 1) {
                $medium = Registry::mediaFactory()->make($obje_match[1], $tree);
                if ($medium instanceof Media && $medium->canShow()) {
                    $media = [...$media, ...$this->mediaFilesJson($medium)];
                }
            }
        }

        return [
            'xref'    => $xref,
            'title'   => $title,
            'page'    => $page !== null ? GedcomText::withContinuations($page[0], $page[1], $sub_level) : '',
            'quality' => $quay !== null && preg_match('/^[0-3]$/', trim($quay[0])) === 1 ? (int) trim($quay[0]) : null,
            'date'    => $date_gedcom !== '' ? $this->dateJson(new Date($date_gedcom), $date_gedcom) : null,
            'text'    => implode("\n\n", $texts),
            'notes'   => $notes,
            'media'   => $media,
            'event'   => $event,
        ];
    }

    /**
     * Ab Stufe 45: die Teile eines Namens (2 NPFX, GIVN, NICK, SPFX, SURN, NSFX, _RUFNAME), wie sie im GEDCOM stehen;
     * null, wo eine Zeile fehlt. Der Fakt selbst ist schon nach dem Datenschutz gefiltert - die Teile zeigen nichts,
     * was nicht ohnehin in seinem Wert (dem vollen Namen) steht oder als Spitzname im angezeigten Namen.
     *
     * @return array<string,string|null>
     */
    private function nameParts(Fact $fact): array
    {
        $parts = [];

        foreach (self::NAME_PARTS as $gedcom_tag => $field) {
            $value          = trim($fact->attribute($gedcom_tag));
            $parts[$field]  = $value === '' ? null : $value;
        }

        return $parts;
    }

    /**
     * "INDI:BIRT" -> "BIRT"
     */
    private function shortTag(string $tag): string
    {
        $pos = strrpos($tag, ':');

        return $pos === false ? $tag : substr($tag, $pos + 1);
    }

    /**
     * Angezeigter Name eines Datensatzes als Text. Bei Personen kommt ein Spitzname aus "2 NICK" in Anfuehrungszeichen
     * hinter den Vornamen ("Johannes \"Jan\" de Vries") - webtrees selbst zeigt NICK nur als eigene Zeile, viele
     * Programme schreiben den Spitznamen aber so und nicht in den Namen. Steht schon ein Spitzname im Namen, bleibt es dabei.
     */
    private function recordName(GedcomRecord $record): string
    {
        // Manche Programme (Heredis) schreiben "1 NAME Benoit Joseph/PRUVOST/" ohne Leerzeichen vor dem Familiennamen;
        // webtrees entfernt nur die Schraegstriche und zeigt "Benoit JosephPRUVOST". Hier kommt das fehlende Leerzeichen
        // in die Ausgabe (auch im Namen der Familie), die Daten bleiben, wie sie sind. Nicht bei Schriften, die ohne
        // Leerzeichen zwischen den Namensteilen auskommen (Chinesisch, Japanisch, Koreanisch).
        $html = (string) preg_replace(
            '/(?<=[^\s>(])(?<![\p{Han}\p{Hiragana}\p{Katakana}\p{Hangul}])(<span class="SURN">)(?![\p{Han}\p{Hiragana}\p{Katakana}\p{Hangul}])/u',
            ' $1',
            $record->fullName()
        );
        $text = $this->plain($html);

        if (!$record instanceof Individual || !$record->canShowName() || $record->getPrimaryName() !== 0) {
            return $text;
        }

        $fact = $record->facts(['NAME'])->first();
        if ($fact === null || str_contains($fact->value(), '"')) {
            return $text;
        }

        $nick = trim($fact->attribute('NICK'));
        if ($nick === '' || str_contains($text, '"' . $nick . '"')) {
            return $text;
        }

        // Vornamen = Teil vor dem Familiennamen, ohne Rufnamen-Stern
        $given = trim(str_replace('*', '', (string) preg_replace('/\/.*$/s', '', $fact->value())));
        if ($given === '') {
            // Ohne Vornamen zeigt webtrees "… Familienname"
            $given = str_starts_with($text, '…') ? '…' : '';
            if ($given === '') {
                return '"' . $nick . '" ' . $text;
            }
        }
        if (str_starts_with($text, $given)) {
            return $given . ' "' . $nick . '"' . substr($text, strlen($given));
        }

        return $text . ' "' . $nick . '"';
    }

    /**
     * Wie plain(), aber Zeilenumbrueche und Absaetze bleiben erhalten. webtrees liefert mehrzeilige Texte als HTML
     * (<br>, <p>); ohne diesen Schritt klebten die Zeilen aneinander ("seines Vaters.In der Familie ...").
     */
    /**
     * Die Unterangaben eines Fakts, die kein eigenes Feld haben, als Zeilen: Bezeichnung und Wert, wie webtrees sie
     * anzeigt, in der Sprache der Anfrage; level 0 steht direkt unter dem Fakt. So zeigt ein Client jede Angabe, auch
     * eine, die er nicht kennt, ohne das GEDCOM zu lesen.
     *
     * @return list<array{tag:string,label:string,value:string,level:int}>
     */
    private function factDetails(Fact $fact, Tree $tree): array
    {
        // Fortsetzungszeilen an ihren Wert haengen
        $lines = [];
        foreach (array_slice(explode("\n", $fact->gedcom()), 1) as $line) {
            if (preg_match('/^(\d) (CONT|CONC)(?: (.*))?$/', $line, $c) === 1) {
                // Eine Fortsetzung direkt unter dem Fakt ("1 NOTE Text" + "2 CONT ...") gehoert zu dessen Wert, der schon
                // vollstaendig in value steht - keine eigene Angabe
                if ($lines !== []) {
                    $lines[array_key_last($lines)][2] .= ($c[2] === 'CONT' ? "\n" : '') . ($c[3] ?? '');
                }
            } elseif (preg_match('/^(\d) (\S+)(?: (.*))?$/', $line, $m) === 1) {
                $lines[] = [(int) $m[1], $m[2], $m[3] ?? ''];
            }
        }

        // Ein Quellenverweis steht schon in sources, die Beziehung einer verknuepften Person in associates
        if ($this->shortTag($fact->tag()) === 'SOUR') {
            return [];
        }

        $covered = $this->shortTag($fact->tag()) === 'ASSO' ? [...self::DETAIL_FIELDS, ...self::ASSOCIATE_FIELDS] : self::DETAIL_FIELDS;
        $rows    = [];
        $stack   = explode(':', $fact->tag());
        $skip    = null;

        foreach ($lines as [$level, $tag, $value]) {
            if ($skip !== null && $level > $skip) {
                continue;
            }

            $skip  = null;
            $stack = [...array_slice($stack, 0, $level), $tag];

            if ($level === 2 && in_array($tag, $covered, true) || $tag === 'CHAN') {
                $skip = $level;
                continue;
            }

            $element = Registry::elementFactory()->make(implode(':', $stack));
            $rows[]  = [
                'tag'   => $tag,
                'label' => $this->plain($element->label()),
                'value' => $value === '' ? '' : $this->plainLines($element->value($value, $tree)),
                'level' => $level - 2,
            ];
        }

        return $rows;
    }

    private function plainLines(string $html): string
    {
        $html  = (string) preg_replace('/<br\s*\/?>/i', "\n", $html);
        $html  = (string) preg_replace('/<\/(p|div|li|h[1-6]|blockquote|tr)>/i', "\n\n", $html);
        $lines = explode("\n", html_entity_decode(strip_tags($html), ENT_QUOTES | ENT_HTML5, 'UTF-8'));
        $lines = array_map(fn (string $line): string => $this->plain($line), $lines);

        // Hoechstens eine Leerzeile zwischen Absaetzen
        return trim((string) preg_replace('/\n{3,}/', "\n\n", implode("\n", $lines)));
    }

    private function plain(string $html): string
    {
        // Spitzname im Namen ("Johannes \"Jan\" /de Vries/"): webtrees macht daraus <q class="wt-nickname">, strip_tags
        // wuerde die Anfuehrungszeichen verlieren
        $html = (string) preg_replace('/<q class="wt-nickname">(.*?)<\/q>/s', '"$1"', $html);
        $text = html_entity_decode(strip_tags($html), ENT_QUOTES | ENT_HTML5, 'UTF-8');

        // Bidi-Steuerzeichen, die webtrees um Namen und Daten legt
        $text = str_replace(["\u{202A}", "\u{202B}", "\u{202C}", "\u{200E}", "\u{200F}", "\u{2068}", "\u{2069}"], '', $text);

        return trim((string) preg_replace('/\s+/u', ' ', $text));
    }
}
