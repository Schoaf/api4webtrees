<?php

declare(strict_types=1);

namespace Api4Webtrees;

use Fisharebest\Webtrees\Date;

use function array_filter;
use function array_map;
use function array_splice;
use function array_values;
use function count;
use function implode;
use function array_slice;
use function explode;
use function in_array;
use function preg_match;
use function preg_match_all;
use function preg_quote;
use function preg_replace;
use function preg_split;
use function str_contains;
use function str_replace;
use function strlen;
use function strtoupper;
use function substr;
use function substr_count;
use function trim;

use const PREG_OFFSET_CAPTURE;
use const PREG_SET_ORDER;
use const PREG_SPLIT_NO_EMPTY;
use const PREG_SPLIT_DELIM_CAPTURE;

/**
 * Reine Textfunktionen fuer GEDCOM-Zeilen: bauen, pruefen, entschaerfen. Ohne webtrees-Zustand,
 * damit sie fuer sich lesbar und testbar bleiben.
 */
final class GedcomText
{
    // Verknuepfungen laufen ueber AddIndividual/Media - nicht ueber den Fakten-Editor.
    public const array LINK_TAGS = ['FAMS', 'FAMC', 'HUSB', 'WIFE', 'CHIL', 'OBJE', 'CHAN'];

    // Ereignisse, die ohne Datum/Ort als "1 TAG Y" geschrieben werden.
    public const array EVENT_TAGS = ['BIRT', 'CHR', 'BAPM', 'DEAT', 'BURI', 'CREM', 'MARR', 'DIV', 'ENGA'];

    /**
     * Prueft das GEDCOM eines Ereignisses: genau eine Ebene-1-Zeile plus Unterzeilen 2-9 mit Tag. Liefert den
     * Fehlercode fuer die App oder null. webtrees selbst prueft nur die erste Zeile - ueber das rohe Feld "gedcom"
     * kaemen sonst weitere Ebene-1-Zeilen (FAMS, OBJE, RESN) oder ganze Datensaetze an den Regeln des Moduls vorbei.
     */
    public static function factGedcomProblem(string $gedcom): string|null
    {
        if (preg_match('/^1 ([A-Z_][A-Z0-9_]*)/', $gedcom, $match) !== 1) {
            return 'invalid-gedcom';
        }

        $tag = $match[1];

        foreach (array_slice(explode("\n", $gedcom), 1) as $line) {
            if (preg_match('/^[2-9] [A-Z_][A-Z0-9_]*( .*)?$/', $line) !== 1) {
                return 'invalid-gedcom';
            }
        }

        // Verknuepfungen entstehen nur ueber AddIndividual, Media und Unlink - nie ueber den Fakten-Editor.
        if (in_array($tag, self::LINK_TAGS, true)) {
            return 'link-tag-not-allowed';
        }

        // Ein Name traegt den Nachnamen zwischen genau zwei Schraegstrichen (oder gar keinen); "@" hat darin nichts verloren.
        if ($tag === 'NAME') {
            [$first] = explode("\n", $gedcom, 2);

            if (!in_array(substr_count($first, '/'), [0, 2], true) || str_contains($first, '@')) {
                return 'invalid-name';
            }
        }

        if (preg_match('/\n2 DATE (.+)/', $gedcom, $date_match) === 1 && !self::dateIsValid($date_match[1])) {
            return 'invalid-date';
        }

        return null;
    }

    /**
     * Alle Zeilen "<ebene> <tag> ..." in einem Block von Unterzeilen, je mit Wert und eigenen Unterzeilen.
     *
     * @return array<int,array{0:string,1:string}>
     */
    public static function subrecords(string $block, int $level, string $tag): array
    {
        $deeper = $level + 1;
        preg_match_all('/\n' . $level . ' ' . $tag . '(?: ([^\n]*))?((?:\n[' . $deeper . '-9] [^\n]*)*)/', $block, $matches, PREG_SET_ORDER);

        return array_map(static fn (array $t): array => [$t[1] ?? '', $t[2] ?? ''], $matches);
    }

    /**
     * Ein Wert samt Fortsetzungen: CONT beginnt eine neue Zeile, CONC haengt an ([$level] ist die Ebene des Werts).
     */
    public static function withContinuations(string $value, string $sub, int $level): string
    {
        $text = $value;
        preg_match_all('/\n' . ($level + 1) . ' (CONT|CONC)(?: ([^\n]*))?/', $sub, $parts, PREG_SET_ORDER);

        foreach ($parts as $part) {
            $text .= ($part[1] === 'CONT' ? "\n" : '') . ($part[2] ?? '');
        }

        return $text;
    }

    /** Der erste Wert "<ebene> <tag>" eines Datensatzes samt Fortsetzungen; leer, wenn es ihn nicht gibt. */
    public static function firstValue(string $gedcom, int $level, string $tag): string
    {
        $t = self::subrecords("\n" . $gedcom, $level, $tag)[0] ?? null;

        return $t === null ? '' : self::withContinuations($t[0], $t[1], $level);
    }

    /**
     * Zeilen hinter die Ebene-1-Zeile (samt deren CONT-Fortsetzungen) setzen.
     */
    public static function insertAfterFirstLine(string $gedcom, string $insert): string
    {
        if ($insert === '') {
            return $gedcom;
        }

        preg_match('/^[^\n]*(\n2 CONT[^\n]*)*/', $gedcom, $match);

        return $match[0] . $insert . substr($gedcom, strlen($match[0]));
    }

    /**
     * Ein Ereignis in Kopfzeile und Ebene-2-Bloecke zerlegen: jeder Block beginnt mit "\n2 " und traegt seine
     * Unterzeilen 3-9. Kopf . implode('', Bloecke) ergibt wieder das Ereignis.
     *
     * @return array{0:string,1:list<string>}
     */
    public static function headAndBlocks(string $gedcom): array
    {
        [$head] = explode("\n", $gedcom, 2);
        preg_match_all('/\n2 [^\n]*(?:\n[3-9] [^\n]*)*/', substr($gedcom, strlen($head)), $matches);

        return [$head, $matches[0]];
    }

    /**
     * Alle Unterzeilen "<level> <tag> ..." samt ihren tieferen Zeilen aus einem Block entfernen und $new anhaengen
     * ('' = nur entfernen). Das Muster fuer "nur genannte Teile ersetzen, alles andere bleibt".
     */
    public static function replaceSubrecords(string $block, int $level, string $tag, string $new): string
    {
        $pattern = '/\n' . $level . ' ' . preg_quote($tag, '/') . '(?= |\n|$)(?: [^\n]*)?(?:\n[' . ($level + 1) . '-9] [^\n]*)*/';

        return (string) preg_replace($pattern, '', $block) . $new;
    }

    /**
     * Die Medienverweise "<level> OBJE @M1@" eines Blocks durch diese Liste ersetzen; nur gueltige Kennungen kommen an.
     *
     * @param array<mixed> $media Kennungen, mit oder ohne @
     */
    public static function replaceMediaLinks(string $block, int $level, array $media): string
    {
        $block = (string) preg_replace('/\n' . $level . ' OBJE @[^\n]*(?:\n[' . ($level + 1) . '-9] [^\n]*)*/', '', $block);

        foreach ($media as $m) {
            if (preg_match('/^@?([A-Za-z0-9:_.-]+)@?$/', (string) $m, $match) === 1) {
                $block .= "\n" . $level . ' OBJE @' . $match[1] . '@';
            }
        }

        return $block;
    }

    public static function eventGedcom(string $tag, string $date, string $place, bool $happened): string
    {
        $date  = self::date($date);
        $place = self::line($place);

        if ($date === '' && $place === '') {
            return $happened ? "\n1 " . $tag . ' Y' : '';
        }

        return "\n1 " . $tag . ($date === '' ? '' : "\n2 DATE " . $date) . ($place === '' ? '' : "\n2 PLAC " . $place);
    }

    /**
     * Ein Datum in GEDCOM-Form, einzeilig: Schluesselwoerter, Monate und Kalender gross ("abt 1865" -> "ABT 1865",
     * "@#djulian@" -> "@#DJULIAN@"), Text in Klammern bleibt, wie er ist ("INT 1900 (kurz nach Neujahr)").
     * Bis 1.27.0 wurde das ganze Datum grossgeschrieben, auch der Freitext.
     */
    public static function date(string $value): string
    {
        // Abwechselnd Datumsteil und Klammertext; eine nicht geschlossene Klammer gilt bis zum Ende als Text
        $parts = preg_split('/(\([^)]*(?:\)|$))/', self::line($value), -1, PREG_SPLIT_DELIM_CAPTURE);
        $date  = '';

        foreach ($parts === false ? [] : $parts as $i => $part) {
            $date .= $i % 2 === 0 ? strtoupper($part) : $part;
        }

        return $date;
    }

    /**
     * Ein Datum, das webtrees versteht - oder nur ein Datumstext in Klammern ("(um die Jahrhundertwende)"), den
     * GEDCOM ebenso erlaubt und webtrees anzeigt, aber nicht als Datum rechnen kann.
     */
    public static function dateIsValid(string $date): bool
    {
        return self::isDatePhrase($date) || (new Date($date))->isOK();
    }

    /**
     * Nur ein Datumstext in Klammern, ohne Datum davor.
     */
    public static function isDatePhrase(string $date): bool
    {
        return preg_match('/^\([^()]*\S[^()]*\)$/', trim($date)) === 1;
    }

    /**
     * Die Ereignisarten einer Zeile "2 EVEN BAPM, MARR" (SOUR:DATA:EVEN) einzeln und gross, wie webtrees sie liest:
     * Komma oder Leerzeichen trennen.
     *
     * @return list<string>
     */
    public static function eventTypes(string $value): array
    {
        $tags = preg_split('/[,\s]+/', strtoupper(trim($value)), -1, PREG_SPLIT_NO_EMPTY);

        return $tags === false ? [] : $tags;
    }

    /**
     * Den Abschnitt "1 DATA" einer Quelle neu schreiben. $rest: die Ebene-1-Zeilen des Datensatzes ("\n1 ..."),
     * $events: null (bleibt) oder die neue Liste, $agency: null (bleibt) oder der neue Wert ('' = weg),
     * $skip: DATA-Bloecke, die nicht angefasst werden (fuer den Benutzer unsichtbar oder gesperrt).
     * Es bleiben: 2 NOTE und alles Unbekannte unter DATA; die Zeilen unter einem PLAC (_GOV, _LOC ...), dessen Text in
     * der neuen Liste wieder vorkommt (zuerst an derselben Position, sonst am ersten noch freien alten Block mit
     * diesem Ort); unbekannte Zeilen unter EVEN wandern mit ihrem Block. Bleibt unter DATA nichts, faellt die Zeile weg.
     *
     * @param list<array{types:string,date:string,place:string}>|null $events
     * @param list<string>                                             $skip
     */
    public static function replaceSourceData(string $rest, array|null $events, string|null $agency, array $skip = []): string
    {
        preg_match_all('/\n1 DATA(?: [^\n]*)?(?=\n|$)((?:\n[2-9] [^\n]*)*)/', $rest, $found, PREG_SET_ORDER | PREG_OFFSET_CAPTURE);
        $target = null;

        foreach ($found as $f) {
            if (!in_array(substr($f[0][0], 1), $skip, true)) {
                $target = $f;
                break;
            }
        }

        $head = $target === null ? "\n1 DATA" : substr($target[0][0], 0, strlen($target[0][0]) - strlen($target[1][0]));
        preg_match_all('/\n2 [^\n]*(?:\n[3-9] [^\n]*)*/', $target === null ? '' : $target[1][0], $m);
        $blocks = $m[0];
        $is     = static fn (string $block, string $tag): bool => preg_match('/^\n2 ' . $tag . '(?= |\n|$)/', $block) === 1;

        if ($events !== null) {
            // Die alten EVEN-Bloecke: Ortstext, Zeilen unter dem Ort, uebrige unbekannte Zeilen
            $old = [];
            $at  = null;

            foreach ($blocks as $i => $block) {
                if ($is($block, 'EVEN')) {
                    $at ??= $i;
                    $body = substr($block, strlen(explode("\n", substr($block, 1), 2)[0]) + 1);
                    $plac = self::subrecords($body, 3, 'PLAC')[0] ?? ['', ''];
                    $old[] = [
                        'place' => trim($plac[0]),
                        'under' => $plac[1],
                        'other' => self::replaceSubrecords(self::replaceSubrecords($body, 3, 'DATE', ''), 3, 'PLAC', ''),
                    ];
                }
            }

            $blocks = array_values(array_filter($blocks, static fn (string $block): bool => !$is($block, 'EVEN')));
            $at     = $at === null ? 0 : count(array_filter(array_slice($m[0], 0, $at), static fn (string $block): bool => !$is($block, 'EVEN')));

            // Zuordnung neuer Block -> alter Block: gleicher Ort an gleicher Position, dann gleicher Ort irgendwo,
            // zuletzt (nur fuer die unbekannten Zeilen) die gleiche Position, wenn der alte Block noch frei ist
            $match = [];
            $used  = [];

            foreach ($events as $i => $event) {
                if (isset($old[$i]) && $old[$i]['place'] === $event['place']) {
                    $match[$i] = $i;
                    $used[$i]  = true;
                }
            }

            foreach ($events as $i => $event) {
                if (!isset($match[$i])) {
                    foreach ($old as $j => $o) {
                        if (!isset($used[$j]) && $o['place'] === $event['place']) {
                            $match[$i] = $j;
                            $used[$j]  = true;
                            break;
                        }
                    }
                }
            }

            $new = [];

            foreach ($events as $i => $event) {
                $same  = isset($match[$i]) ? $old[$match[$i]] : null;
                $other = $same['other'] ?? (isset($old[$i]) && !isset($used[$i]) ? $old[$i]['other'] : '');
                $new[] = "\n2 EVEN" . ($event['types'] === '' ? '' : ' ' . $event['types'])
                    . ($event['date'] === '' ? '' : "\n3 DATE " . $event['date'])
                    . ($event['place'] === '' ? '' : "\n3 PLAC " . $event['place'] . ($same['under'] ?? ''))
                    . $other;
            }

            array_splice($blocks, $at, 0, $new);
        }

        if ($agency !== null) {
            $at = null;

            foreach ($blocks as $i => $block) {
                if ($is($block, 'AGNC')) {
                    $at ??= $i;
                } elseif ($at === null && $is($block, 'EVEN')) {
                    $after = $i + 1;
                }
            }

            $at   ??= $after ?? 0;
            $before = count(array_filter(array_slice($blocks, 0, $at), static fn (string $block): bool => $is($block, 'AGNC')));
            $blocks = array_values(array_filter($blocks, static fn (string $block): bool => !$is($block, 'AGNC')));

            if ($agency !== '') {
                array_splice($blocks, $at - $before, 0, ["\n2 AGNC " . $agency]);
            }
        }

        $data = $blocks === [] ? '' : $head . implode('', $blocks);

        if ($target === null) {
            return $rest . $data;
        }

        return substr($rest, 0, $target[0][1]) . $data . substr($rest, $target[0][1] + strlen($target[0][0]));
    }

    /**
     * Einzeiliger GEDCOM-Wert: keine Zeilenumbrueche, sonst liessen sich Zeilen einschleusen.
     */
    public static function line(string $value): string
    {
        return trim((string) preg_replace('/\s+/u', ' ', $value));
    }

    /**
     * Mehrzeiliger GEDCOM-Wert: Folgezeilen werden zu "<level> CONT ...".
     */
    public static function multiline(string $value, int $cont_level): string
    {
        $value = trim(str_replace(["\r\n", "\r"], "\n", $value));

        return str_replace("\n", "\n" . $cont_level . ' CONT ', $value);
    }

    /**
     * Namensbestandteil: einzeilig und ohne die GEDCOM-Sonderzeichen "/" (umschliesst den Nachnamen) und "@" (Verweis).
     */
    public static function namePart(string $value): string
    {
        return self::line(str_replace(['/', '@'], '', $value));
    }

    /**
     * "@I123@" - fuer GEDCOM ein Verweis auf einen Datensatz. Als Text eingegeben wuerde webtrees ihn als Verknuepfung lesen.
     */
    public static function looksLikePointer(string $value): bool
    {
        return preg_match('/^@[^@\n]+@/', trim($value)) === 1;
    }
}
