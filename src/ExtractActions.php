<?php

declare(strict_types=1);

namespace Api4Webtrees;

use Fisharebest\Webtrees\Auth;
use Fisharebest\Webtrees\Encodings\UTF8;
use Fisharebest\Webtrees\Family;
use Fisharebest\Webtrees\Gedcom;
use Fisharebest\Webtrees\GedcomRecord;
use Fisharebest\Webtrees\Individual;
use Fisharebest\Webtrees\Registry;
use Fisharebest\Webtrees\Services\GedcomExportService;
use Fisharebest\Webtrees\Tree;
use Fisharebest\Webtrees\Validator;
use Illuminate\Support\Collection;
use Psr\Http\Message\ResponseInterface;
use Psr\Http\Message\ServerRequestInterface;
use ZipArchive;

use function array_filter;
use function array_keys;
use function array_shift;
use function array_unique;
use function array_values;
use function class_exists;
use function count;
use function in_array;
use function is_array;
use function is_string;
use function preg_match_all;
use function preg_replace;
use function str_replace;
use function trim;

/**
 * Ab Stufe 50: ein Ausschnitt des Stammbaums als GEDCOM-Datei - etwa die Personen einer Tafel, um einem Verwandten
 * seinen Zweig zu geben. Arbeitet wie der Sammelbehaelter von webtrees (ClippingsCartModule::postDownloadAction):
 * Datenschutz-Filter von webtrees, Verweise auf nicht mitgenommene Datensaetze werden entfernt, Ausgabe ueber
 * webtrees' GedcomExportService (GEDCOM oder GEDZIP mit den Bildern).
 */
trait ExtractActions
{
    /** Datensaetze, die mit einer Person oder Familie mitkommen, wenn sie auf sie verweist (wie im Sammelbehaelter). */
    private static array $EXTRACT_LINKED = ['SOUR', 'NOTE', 'OBJE', 'REPO', '_LOC', 'SUBM'];

    private static int $EXTRACT_MAX = 50000;

    /**
     * POST Extract/{tree}: Rumpf { xrefs: [I1, I2, F1 ...], privacy?: visitor|member|manager|none, media?: bool, filename? }.
     * Personen und Familien aus xrefs; dazu jede Familie, die zwei der Personen verbindet (Paar, Elternteil und Kind),
     * und was sie an Quellen, Notizen, Medien, Archiven, Orten und Einreichern brauchen. privacy wie im Sammelbehaelter:
     * Mitglieder visitor/member, Verwalter des Baums auch manager, Administratoren auch none. Antwort: die Datei selbst.
     */
    public function postExtractAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree = Validator::attributes($request)->tree();

        if (!Auth::check()) {
            return $this->error(403, 'not-logged-in');
        }

        if (!Auth::isMember($tree)) {
            return $this->error(403, 'not-member');
        }

        $body    = $this->body($request);
        $wanted  = $body['xrefs'] ?? null;
        $privacy = $this->str($body, 'privacy', 'visitor');

        if (!is_array($wanted) || $wanted === []) {
            return $this->error(400, 'missing-xrefs');
        }

        if (count($wanted) > self::$EXTRACT_MAX) {
            return $this->error(400, 'too-many');
        }

        $allowed = Auth::isAdmin() ? ['none', 'manager', 'member', 'visitor'] : (Auth::isManager($tree) ? ['manager', 'member', 'visitor'] : ['member', 'visitor']);

        if (!in_array($privacy, ['none', 'manager', 'member', 'visitor'], true)) {
            return $this->error(400, 'invalid-value');
        }

        if (!in_array($privacy, $allowed, true)) {
            return $this->error(403, 'privacy-not-allowed');
        }

        $level = match ($privacy) {
            'none'    => Compat::hidden(),
            'manager' => Compat::manager(),
            'member'  => Compat::member(),
            default   => Compat::visitor(),
        };

        if (($body['media'] ?? false) === true && !class_exists(ZipArchive::class)) {
            // GEDZIP braucht die PHP-Erweiterung zip - ohne sie stuerzte webtrees' Export mit Fehler 500 ab.
            return $this->error(501, 'zip-unavailable');
        }

        $records = $this->extractRecords($tree, array_values(array_unique(array_filter($wanted, is_string(...)))), $level);

        if ($records === []) {
            return $this->error(404, 'not-found');
        }

        $xrefs = array_keys($records);
        $lines = new Collection();

        foreach ($records as $record) {
            $lines->add($this->extractGedcom($record->privatizeGedcom($level), $xrefs));
        }

        $filename = trim((string) preg_replace('/[^\p{L}\p{N} ._-]+/u', '', $this->str($body, 'filename', $tree->name())));
        $format   = ($body['media'] ?? false) === true ? 'gedzip' : 'gedcom';

        // Datenschutz ist schon angewandt (wie im Sammelbehaelter) - darum hier 'none'.
        return Registry::container()->get(GedcomExportService::class)
            ->downloadResponse($tree, false, UTF8::NAME, 'none', 'CRLF', $filename === '' ? $tree->name() : $filename, $format, $lines);
    }

    /**
     * Die Datensaetze des Ausschnitts, nach XREF: die gewuenschten Personen und Familien, die verbindenden Familien und
     * die verwiesenen Quellen, Notizen, Medien, Archive, Orte und Einreicher - jeweils nur, was die Stufe sehen darf.
     *
     * @param array<int,string> $wanted
     *
     * @return array<string,GedcomRecord>
     */
    private function extractRecords(Tree $tree, array $wanted, mixed $level): array
    {
        $records = [];
        $people  = [];

        foreach ($wanted as $xref) {
            $record = Registry::gedcomRecordFactory()->make($xref, $tree);

            if (($record instanceof Individual || $record instanceof Family) && $record->canShow() && $record->canShow($level)) {
                $records[$record->xref()] = $record;

                if ($record instanceof Individual) {
                    $people[$record->xref()] = $record;
                }
            }
        }

        // Familien, die mindestens zwei der Personen verbinden
        foreach ($people as $individual) {
            foreach ($individual->spouseFamilies(Compat::hidden())->merge($individual->childFamilies(Compat::hidden())) as $family) {
                if (isset($records[$family->xref()]) || !$family->canShow() || !$family->canShow($level)) {
                    continue;
                }

                preg_match_all('/\n1 (?:HUSB|WIFE|CHIL) @(' . Gedcom::REGEX_XREF . ')@/', $family->gedcom(), $match);
                $members = array_filter($match[1], static fn (string $x): bool => isset($people[$x]));

                if (count($members) >= 2) {
                    $records[$family->xref()] = $family;
                }
            }
        }

        // Verwiesene Datensaetze, auch ueber mehrere Stufen (Quelle -> Archiv, Medium -> Notiz)
        $queue = array_values($records);

        while ($queue !== []) {
            $record = array_shift($queue);

            preg_match_all('/\n\d ' . Gedcom::REGEX_TAG . ' @(' . Gedcom::REGEX_XREF . ')@/', $record->privatizeGedcom($level), $match);

            foreach ($match[1] as $xref) {
                if (isset($records[$xref])) {
                    continue;
                }

                $linked = Registry::gedcomRecordFactory()->make($xref, $tree);

                if ($linked instanceof GedcomRecord && in_array($linked->tag(), self::$EXTRACT_LINKED, true) && $linked->canShow($level)) {
                    $records[$xref] = $linked;
                    $queue[]        = $linked;
                }
            }
        }

        return $records;
    }

    /**
     * Verweise auf Datensaetze ausserhalb des Ausschnitts samt ihren Unterzeilen entfernen - wie der Sammelbehaelter.
     *
     * @param array<int,string> $xrefs
     */
    private function extractGedcom(string $gedcom, array $xrefs): string
    {
        foreach ([1, 2, 3, 4] as $depth) {
            $pattern = '/\n' . $depth . ' ' . Gedcom::REGEX_TAG . ' @(' . Gedcom::REGEX_XREF . ')@(?:\n[' . ($depth + 1) . '-9].*)*/';

            preg_match_all($pattern, $gedcom, $matches, PREG_SET_ORDER);

            foreach ($matches as $match) {
                if (!in_array($match[1], $xrefs, true)) {
                    $gedcom = str_replace($match[0], '', $gedcom);
                }
            }
        }

        return $gedcom;
    }
}
