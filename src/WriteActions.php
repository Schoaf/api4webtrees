<?php

declare(strict_types=1);

namespace Api4Webtrees;

use Fisharebest\Webtrees\Auth;
use Fisharebest\Webtrees\DB;
use Fisharebest\Webtrees\Elements\AbstractEventElement;
use Fisharebest\Webtrees\Exceptions\FileUploadException;
use Fisharebest\Webtrees\Fact;
use Fisharebest\Webtrees\Family;
use Fisharebest\Webtrees\FlashMessages;
use Fisharebest\Webtrees\GedcomRecord;
use Fisharebest\Webtrees\Contracts\UserInterface;
use Fisharebest\Webtrees\Individual;
use Fisharebest\Webtrees\Media;
use Fisharebest\Webtrees\Registry;
use Fisharebest\Webtrees\Tree;
use Fisharebest\Webtrees\Services\LinkedRecordService;
use Fisharebest\Webtrees\Services\MediaFileService;
use Fisharebest\Webtrees\Services\PendingChangesService;
use Fisharebest\Webtrees\Validator;
use Intervention\Image\Drivers\Gd\Driver as GdDriver;
use Intervention\Image\Drivers\Imagick\Driver as ImagickDriver;
use Intervention\Image\ImageManager;
use League\Flysystem\FilesystemException;
use Psr\Http\Message\ResponseInterface;
use Psr\Http\Message\ServerRequestInterface;
use Throwable;

use function array_column;
use function array_key_exists;
use function min;
use function max;
use function md5;
use function ltrim;
use function count;
use function array_values;
use function array_map;
use function array_splice;
use function array_pad;
use function array_slice;
use function array_keys;
use function array_filter;
use function array_merge;
use function class_exists;
use function explode;
use function extension_loaded;
use function is_int;
use function implode;
use function in_array;
use function is_array;
use function is_string;
use function preg_match;
use function preg_quote;
use function preg_replace;
use function preg_replace_callback;
use function response;
use function str_contains;
use function str_replace;
use function str_starts_with;
use function strlen;
use function strtolower;
use function strtoupper;
use function substr;
use function trim;
use function substr_replace;
use function ord;
use function unpack;
use function pack;

/**
 * Schreibende JSON-Endpunkte (POST). Jeder POST laeuft durch die CSRF-Pruefung von webtrees (Header X-CSRF-TOKEN
 * mit dem Token aus "Info"). In den Baum geschrieben wird nur ueber createFact/updateFact/createIndividual ... -
 * damit gelten Bearbeiterrechte, RESN-Sperren, Aenderungsprotokoll und Moderation genau wie in der Weboberflaeche.
 * Dazu am Ende die Benutzereinstellungen (Merkliste, Startperson, eigener Name), die webtrees je Konto speichert.
 *
 * Trait von Api4WebtreesModule: Konstanten (MEDIA_TYPES ...) und Request-Helfer (body, str, xref, error) stehen dort,
 * die JSON-Bausteine (shortTag, written-Antwort ...) in JsonBuilders.
 */
trait WriteActions
{
    /**
     * Ausstehende Aenderungen annehmen: ?xref=I123 - oder ohne xref alle des Baums.
     */
    public function postAcceptAction(ServerRequestInterface $request): ResponseInterface
    {
        return $this->moderate($request, true);
    }

    /**
     * Ausstehende Aenderungen verwerfen: ?xref=I123 - oder ohne xref alle des Baums.
     */
    public function postRejectAction(ServerRequestInterface $request): ResponseInterface
    {
        return $this->moderate($request, false);
    }

    private function moderate(ServerRequestInterface $request, bool $accept): ResponseInterface
    {
        $tree = Validator::attributes($request)->tree();

        if (!Auth::isModerator($tree)) {
            return $this->error(403, 'not-moderator');
        }

        $service = Registry::container()->get(PendingChangesService::class);
        $xref    = Validator::queryParams($request)->string('xref', '');

        if ($xref === '') {
            $accept ? $service->acceptTree($tree, self::ACCEPT_ALL_LIMIT) : $service->rejectTree($tree);
        } else {
            $record = Registry::gedcomRecordFactory()->make($xref, $tree);

            if ($record === null) {
                return $this->error(404, 'not-found');
            }

            $accept ? $service->acceptRecord($record) : $service->rejectRecord($record);
        }

        return response(['ok' => true, 'pending' => $service->pendingXrefs($tree)->count()]);
    }

    /**
     * Ereignis anlegen oder aendern: ?xref=I123
     * Rumpf: { factId?, tag, value?, date?, place?, note? }  oder  { factId?, gedcom: "1 BIRT\n2 DATE ..." }
     * Beim Aendern bleiben alle nicht genannten Unterzeilen (Quellen, Medien ...) erhalten.
     */
    public function postFactAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $record = Registry::gedcomRecordFactory()->make($this->xref($request), $tree);
        $denied = $this->denyEdit($record);

        if ($denied !== null) {
            return $denied;
        }

        $body    = $this->body($request);
        $fact_id = $this->str($body, 'factId');
        $old     = null;

        if ($fact_id !== '') {
            $old = $this->editableFact($record, $fact_id);

            if ($old instanceof ResponseInterface) {
                return $old;
            }
        }

        // Ab Stufe 65: beim Aendern wechselt tag die Ereignisart innerhalb von TAG_SWITCH_GROUPS (Taufe -> Geburt ...)
        if ($old !== null && $this->str($body, 'gedcom') === '') {
            $new_tag = strtoupper(trim($this->str($body, 'tag')));
            $old_tag = $this->shortTag($old->tag());

            if ($new_tag !== '' && $new_tag !== $old_tag) {
                $group = array_values(array_filter(self::TAG_SWITCH_GROUPS, static fn (array $g): bool => in_array($old_tag, $g, true)));

                if ($group === [] || !in_array($new_tag, $group[0], true)) {
                    return $this->error(400, 'invalid-tag');
                }
            }
        }

        [$gedcom, $problem] = $this->checkedFactGedcom($body, $old?->gedcom() ?? '');

        if ($problem !== null) {
            return $this->error(400, $problem);
        }

        // Neuer oder geaenderter Ort: Verweis "3 _LOC" auf den Ortsdatensatz, wenn eindeutig (ab Stufe 32)
        $old_place = preg_match('/\n2 PLAC ([^\n]*)/', $old?->gedcom() ?? '', $op) === 1 ? trim($op[1]) : null;
        $new_place = preg_match('/\n2 PLAC ([^\n]*)/', $gedcom, $np) === 1 ? trim($np[1]) : null;
        if ($new_place !== null && $new_place !== $old_place) {
            $gedcom = $this->withLocPointers($tree, $gedcom);
        }

        if ($old === null) {
            $record->createFact($gedcom, true);
        } else {
            $record->updateFact($fact_id, $gedcom, true);
        }

        return $this->written($record);
    }

    /**
     * Paten, Trauzeugen und andere Beteiligte eines Ereignisses schreiben (ab Stufe 20): ?xref=I123 bzw. ?xref=F12
     * Rumpf: { factId, linked?: [{ xref, role, rela?, note? }], free?: [{ text, role }], convertLevel1? }
     * - linked ersetzt die Liste der verknuepften Personen ("2 _ASSO @I…@" + "3 RELA") in dieser Reihenfolge. role:
     *   godparent oder witness (RELA wird so geschrieben, klein, wie webtrees selbst), other mit rela als freiem Text.
     *   Stand die Person schon am Ereignis, bleiben ihre weiteren Unterzeilen (3 SOUR ...) und - wenn sie zur Rolle
     *   passt - die bisherige Schreibweise von RELA ("Godfather"); note ersetzt nur die eingebettete Notiz, wenn genannt.
     *   Verknuepfungen zu Personen, die der Schreibende nicht einmal als Verweis sehen darf, bleiben immer stehen.
     * - free ersetzt die Personen ohne Datensatz: "2 _GODP <Text>" (Paten) und "2 _WITN <Text>" (Zeugen), je Person
     *   eine Zeile (GEDCOM-L); alte Notizen "Paten: …"/"Trauzeugen: …" am Ereignis gehen dabei in diese Form ueber.
     * - convertLevel1: true verschiebt "1 ASSO" der Person, die in linked stehen, in die Taufe (nur CHR/BAPM einer Person);
     *   ihre Unterzeilen (Notiz, Quelle) kommen mit.
     * Nicht genannte Teile (linked oder free) bleiben, wie sie sind. Antwort: factId (die neue Kennung des Ereignisses).
     */
    public function postAssociationAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $record = Registry::gedcomRecordFactory()->make($this->xref($request), $tree);
        $denied = $this->denyEdit($record);

        if ($denied !== null) {
            return $denied;
        }

        $body    = $this->body($request);
        $fact_id = $this->str($body, 'factId');
        $old     = $this->editableFact($record, $fact_id);

        if ($old instanceof ResponseInterface) {
            return $old;
        }

        $tag    = $this->shortTag($old->tag());
        $gedcom = $old->gedcom();
        [$head, $blocks] = GedcomText::headAndBlocks($gedcom);
        $level1 = [];
        $moved  = [];

        if (($body['convertLevel1'] ?? false) === true) {
            if (!$record instanceof Individual || !in_array($tag, ['CHR', 'BAPM'], true)) {
                return $this->error(400, 'not-a-baptism');
            }

            $level1 = $this->level1Associates($record);
        }

        if (array_key_exists('linked', $body)) {
            if (!is_array($body['linked'])) {
                return $this->error(400, 'invalid-value');
            }

            $result = $this->linkedAssociatesBlocks($tree, $body['linked'], $blocks, $level1);

            if ($result instanceof ResponseInterface) {
                return $result;
            }

            [$blocks, $moved] = $result;
        }

        if (array_key_exists('free', $body)) {
            if (!is_array($body['free'])) {
                return $this->error(400, 'invalid-value');
            }

            $blocks = $this->freeAssociatesBlocks($body['free'], $blocks);

            if ($blocks instanceof ResponseInterface) {
                return $blocks;
            }
        }

        $new_gedcom = $head . implode('', $blocks);

        if (($problem = GedcomText::factGedcomProblem($new_gedcom)) !== null) {
            return $this->error(400, $problem);
        }

        if ($new_gedcom !== $gedcom) {
            $record->updateFact($fact_id, $new_gedcom, true);
        }

        foreach ($moved as $asso_id) {
            $record->deleteFact($asso_id, true);
        }

        return $this->written($record, ['factId' => md5($new_gedcom)]);
    }

    /**
     * Die "1 ASSO" einer Person, die convertLevel1 in die Taufe holen darf: xref => [Fakt-ID, Unterzeilen um eine
     * Ebene tiefer gerueckt, ohne RELA]. Nur bearbeitbare, je Person der erste.
     *
     * @return array<string,array{0:string,1:string}>
     */
    private function level1Associates(Individual $individual): array
    {
        $level1 = [];

        foreach ($individual->facts(['ASSO'], false, null, true) as $fact) {
            if (preg_match('/^1 ASSO @([^@]+)@((?:\n[2-9] [^\n]*)*)$/', $fact->gedcom(), $m) === 1 && $fact->canEdit()) {
                $sub = (string) preg_replace_callback('/\n([2-8]) /', static fn (array $x): string => "\n" . ((int) $x[1] + 1) . ' ', $m[2]);
                $level1[$m[1]] ??= [$fact->id(), (string) preg_replace('/\n3 RELA [^\n]*/', '', $sub)];
            }
        }

        return $level1;
    }

    /**
     * Die verknuepften Beteiligten eines Ereignisses ("2 _ASSO @I…@" + "3 RELA") durch die Liste aus dem Rumpf
     * ersetzen - Regeln siehe postAssociationAction, linked. Liefert die neuen Bloecke und die Fakt-IDs der "1 ASSO",
     * die dabei in das Ereignis gewandert sind, oder die Fehlerantwort.
     *
     * @param list<mixed>                            $linked Eintraege { xref, role, rela?, note? }
     * @param list<string>                           $blocks Ebene-2-Bloecke des Ereignisses
     * @param array<string,array{0:string,1:string}> $level1 siehe level1Associates()
     *
     * @return array{0:list<string>,1:array<string,string>}|ResponseInterface
     */
    private function linkedAssociatesBlocks(Tree $tree, array $linked, array $blocks, array $level1): array|ResponseInterface
    {
        // Bisherige Verknuepfungen: Position, Kennung, Block
        $existing = [];

        foreach ($blocks as $i => $block) {
            if (preg_match('/^\n2 _ASSO @([^@]+)@/', $block, $m) === 1) {
                $existing[] = [$i, $m[1], $block];
            }
        }

        $new   = [];
        $used  = [];
        $moved = [];

        foreach ($linked as $entry) {
            if (!is_array($entry)) {
                return $this->error(400, 'invalid-value');
            }

            $xref = trim((string) ($entry['xref'] ?? ''), '@ ');
            $role = strtolower(trim((string) ($entry['role'] ?? '')));
            $rela = GedcomText::line((string) ($entry['rela'] ?? ''));
            $note = array_key_exists('note', $entry) ? (string) $entry['note'] : null;

            if (!Registry::individualFactory()->make($xref, $tree) instanceof Individual) {
                return $this->error(404, 'individual-not-found');
            }

            if (!in_array($role, ['godparent', 'witness', 'other'], true) || ($role === 'other' && $rela === '')) {
                return $this->error(400, 'invalid-role');
            }

            if (GedcomText::looksLikePointer($rela) || ($note !== null && GedcomText::looksLikePointer($note))) {
                return $this->error(400, 'invalid-value');
            }

            // Unterzeilen der bisherigen Verknuepfung derselben Person behalten (oder des 1 ASSO, der hereinkommt)
            $sub           = '';
            $existing_rela = '';

            foreach ($existing as $n => [, $x, $block]) {
                if ($x === $xref && !isset($used[$n])) {
                    $used[$n] = true;
                    $sub      = (string) preg_replace('/^\n2 _ASSO [^\n]*/', '', $block);
                    break;
                }
            }

            if ($sub === '' && isset($level1[$xref]) && !isset($moved[$xref])) {
                $moved[$xref] = $level1[$xref][0];
                $sub          = $level1[$xref][1];
            }

            if (preg_match('/\n3 RELA ([^\n]*)/', $sub, $m) === 1) {
                $existing_rela = trim($m[1]);
            }

            $sub  = (string) preg_replace('/\n3 RELA [^\n]*/', '', $sub);
            $rela = match ($role) {
                'godparent', 'witness' => $existing_rela !== '' && $this->associateRole($existing_rela) === $role ? $existing_rela : $role,
                default => $rela,
            };

            if ($note !== null) {
                $sub  = (string) preg_replace('/\n3 NOTE (?!@)[^\n]*(\n4 CON[CT][^\n]*)*/', '', $sub);
                $text = GedcomText::multiline($note, 4);
                $sub  = ($text === '' ? '' : "\n3 NOTE " . $text) . $sub;
            }

            $new[] = "\n2 _ASSO @" . $xref . "@\n3 RELA " . $rela . $sub;
        }

        // Verweise, die der Schreibende nicht sehen darf, bleiben stehen - die App kennt sie gar nicht
        foreach ($existing as $n => [, $x, $block]) {
            $person = Registry::individualFactory()->make($x, $tree);

            if (!isset($used[$n]) && $person instanceof Individual && !$person->canShowName()) {
                $new[] = $block;
            }
        }

        $position = $existing === [] ? $this->associatesPosition($blocks) : $existing[0][0];

        return [$this->replaceBlocks($blocks, array_column($existing, 0), $position, $new), $moved];
    }

    /**
     * Die freien Beteiligten ("2 _GODP <Text>", "2 _WITN <Text>" und alte Notizen "Paten: …") durch die Liste aus dem
     * Rumpf ersetzen - Regeln siehe postAssociationAction, free. Liefert die neuen Bloecke oder die Fehlerantwort.
     *
     * @param list<mixed>  $free   Eintraege { text, role } oder nur der Text
     * @param list<string> $blocks Ebene-2-Bloecke des Ereignisses
     *
     * @return list<string>|ResponseInterface
     */
    private function freeAssociatesBlocks(array $free, array $blocks): array|ResponseInterface
    {
        $new = [];

        foreach ($free as $entry) {
            $role = strtolower(trim((string) (is_array($entry) ? ($entry['role'] ?? '') : '')));
            $text = GedcomText::line(str_replace("\n", ' ', (string) (is_array($entry) ? ($entry['text'] ?? '') : $entry)));

            if (!in_array($role, ['godparent', 'witness'], true)) {
                return $this->error(400, 'invalid-role');
            }

            if (GedcomText::looksLikePointer($text)) {
                return $this->error(400, 'invalid-value');
            }

            if ($text !== '') {
                $new[] = "\n2 " . ($role === 'godparent' ? '_GODP' : '_WITN') . ' ' . $text;
            }
        }

        $remove = [];

        foreach ($blocks as $i => $block) {
            $free_note = preg_match('/^\n2 NOTE (?!@)/', $block) === 1
                && preg_match('/^(paten|taufpaten|gevattern|trauzeugen|zeugen):/iu', trim(GedcomText::withContinuations(
                    (string) preg_replace('/^\n2 NOTE ?([^\n]*)[\s\S]*$/', '$1', $block),
                    (string) preg_replace('/^\n2 NOTE[^\n]*/', '', $block),
                    2,
                ))) === 1;

            if (preg_match('/^\n2 (_GODP|_WITN)( |$)/', $block) === 1 || $free_note) {
                $remove[] = $i;
            }
        }

        $position = $remove === [] ? $this->associatesPosition($blocks) : $remove[0];

        return $this->replaceBlocks($blocks, $remove, $position, $new);
    }

    /**
     * Wohin neue Paten/Zeugen kommen, wenn es noch keine gibt: vor die erste Notiz, Quelle oder Medium des Ereignisses
     * (also hinter Datum, Ort, Art ...), sonst ans Ende.
     *
     * @param array<int,string> $blocks
     */
    private function associatesPosition(array $blocks): int
    {
        foreach ($blocks as $i => $block) {
            if (preg_match('/^\n2 (NOTE|SOUR|OBJE|RESN)( |$|\n)/', $block) === 1) {
                return $i;
            }
        }

        return count($blocks);
    }

    /**
     * Die Bloecke [$remove] entfernen und [$new] an der Stelle [$position] (Index vor dem Entfernen) einsetzen.
     *
     * @param array<int,string> $blocks
     * @param array<int,int>    $remove
     * @param array<int,string> $new
     *
     * @return array<int,string>
     */
    private function replaceBlocks(array $blocks, array $remove, int $position, array $new): array
    {
        $before = 0;

        foreach ($remove as $i) {
            if ($i < $position) {
                $before++;
            }
            unset($blocks[$i]);
        }

        $blocks = array_values($blocks);
        array_splice($blocks, $position - $before, 0, $new);

        return $blocks;
    }

    /**
     * Quellenverweis (ab Stufe 18): ?xref=I123
     * Rumpf: { factId?, index?, delete?, moveTo?, source?, page?, quality?, date?, text?, note?, media? }
     * - factId: das Ereignis; ohne factId ein allgemeiner Verweis am Datensatz ("1 SOUR"). Ist factId selbst ein
     *   solcher allgemeiner Verweis (Tag SOUR), wird dieser bearbeitet.
     * - index: der wievielte Verweis des Ereignisses (ab 0); ohne index wird ein neuer angehaengt.
     * - delete: true entfernt ihn; moveTo: neue Stelle (ab 0) - beides ohne weitere Aenderung.
     * - source: Kennung einer Quelle ("S1") oder freier Text ("laut Martha Meier"); fehlt sie, bleibt die Quelle.
     * - page, quality (0-3, "" = weg), date, text, note, media (Liste von Kennungen): nur genannte Teile werden
     *   ersetzt, alles andere am Verweis und am Ereignis bleibt, wie es ist.
     */
    public function postCitationAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $record = Registry::gedcomRecordFactory()->make($this->xref($request), $tree);
        $denied = $this->denyEdit($record);

        if ($denied !== null) {
            return $denied;
        }

        $body    = $this->body($request);
        $fact_id = $this->str($body, 'factId');
        $problem = $this->citationBodyProblem($body, $tree);

        if ($problem !== null) {
            return $problem;
        }

        // Allgemeiner Verweis am Datensatz: neu anlegen
        if ($fact_id === '') {
            if (!array_key_exists('source', $body)) {
                return $this->error(400, 'source-missing');
            }

            $new = $this->citationGedcom(1, '', $body);
            $record->createFact($new, true);

            // Die Kennung des Ereignisses ist ein Hash seines Inhalts - nach dem Schreiben braucht die App die neue.
            return $this->written($record, ['factId' => md5($new)]);
        }

        $old = $this->editableFact($record, $fact_id);

        if ($old instanceof ResponseInterface) {
            return $old;
        }

        $gedcom = $old->gedcom();

        // Der allgemeine Verweis ist selbst das Ereignis ("1 SOUR @S1@ ...")
        if ($this->shortTag($old->tag()) === 'SOUR') {
            if (($body['delete'] ?? false) === true) {
                $record->deleteFact($fact_id, true);

                return $this->written($record);
            }

            $new = $this->citationGedcom(1, $gedcom, $body);
            $record->updateFact($fact_id, $new, true);

            return $this->written($record, ['factId' => md5($new)]);
        }

        [$head, $blocks] = GedcomText::headAndBlocks($gedcom);
        $blocks = $this->citationBlocks($blocks, $body);

        if ($blocks instanceof ResponseInterface) {
            return $blocks;
        }

        $new = $head . implode('', $blocks);

        if (($problem = GedcomText::factGedcomProblem($new)) !== null) {
            return $this->error(400, $problem);
        }

        $record->updateFact($fact_id, $new, true);

        return $this->written($record, ['factId' => md5($new)]);
    }

    /**
     * Rumpf eines Quellenverweises pruefen und normieren: keine Verweise als Text, Qualitaet als Text "0"-"3" oder "",
     * ein gueltiges Datum, die Quelle als "@S1@", wenn es den Datensatz gibt. Liefert die Fehlerantwort oder null.
     *
     * @param array<string,mixed> $body wird dabei veraendert
     */
    private function citationBodyProblem(array &$body, Tree $tree): ResponseInterface|null
    {
        foreach (['page', 'text', 'note'] as $key) {
            if (GedcomText::looksLikePointer($this->str($body, $key))) {
                return $this->error(400, 'invalid-value');
            }
        }

        // Die Qualitaet kommt als Zahl (3) oder Text ("3"); "" oder null = weg
        if (array_key_exists('quality', $body)) {
            $body['quality'] = $body['quality'] === null ? '' : trim((string) $body['quality']);

            if ($body['quality'] !== '' && preg_match('/^[0-3]$/', $body['quality']) !== 1) {
                return $this->error(400, 'invalid-quality');
            }
        }

        if (array_key_exists('date', $body) && $this->str($body, 'date') !== '' && !GedcomText::dateIsValid(GedcomText::date($this->str($body, 'date')))) {
            return $this->error(400, 'invalid-date');
        }

        if (array_key_exists('source', $body)) {
            $source = $this->str($body, 'source');

            if ($source === '') {
                return $this->error(400, 'source-missing');
            }

            if (preg_match('/^@?([A-Za-z0-9:_.-]+)@?$/', $source, $m) === 1 && Registry::sourceFactory()->make($m[1], $tree) !== null) {
                $body['source'] = '@' . $m[1] . '@';
            } elseif (GedcomText::looksLikePointer($source)) {
                return $this->error(404, 'source-not-found');
            }
        }

        return null;
    }

    /**
     * Die Verweise "2 SOUR" eines Ereignisses nach dem Rumpf aendern: anhaengen (ohne index), loeschen (delete),
     * umsortieren (moveTo) oder den index-ten ersetzen. Alle anderen Bloecke bleiben an ihrer Stelle.
     *
     * @param list<string>        $blocks Ebene-2-Bloecke des Ereignisses
     * @param array<string,mixed> $body
     *
     * @return list<string>|ResponseInterface
     */
    private function citationBlocks(array $blocks, array $body): array|ResponseInterface
    {
        $positions = array_values(array_filter(array_keys($blocks), static fn (int $i): bool => str_starts_with($blocks[$i], "\n2 SOUR")));
        $index     = array_key_exists('index', $body) && $body['index'] !== null && $body['index'] !== '' ? (int) $body['index'] : null;

        if ($index !== null && !array_key_exists($index, $positions)) {
            return $this->error(404, 'citation-not-found');
        }

        if ($index === null) {
            if (!array_key_exists('source', $body)) {
                return $this->error(400, 'source-missing');
            }

            $blocks[] = $this->citationGedcom(2, '', $body);
        } elseif (($body['delete'] ?? false) === true) {
            unset($blocks[$positions[$index]]);
        } elseif (array_key_exists('moveTo', $body)) {
            $target    = max(0, min(count($positions) - 1, (int) $body['moveTo']));
            $citations = array_map(static fn (int $i): string => $blocks[$i], $positions);
            $block     = $citations[$index];
            unset($citations[$index]);
            array_splice($citations, $target, 0, [$block]);

            foreach ($positions as $n => $i) {
                $blocks[$i] = $citations[$n];
            }
        } else {
            $blocks[$positions[$index]] = $this->citationGedcom(2, $blocks[$positions[$index]], $body);
        }

        return array_values($blocks);
    }

    /**
     * Ein Verweis als GEDCOM ("\n2 SOUR @S1@\n3 PAGE ..." bzw. "1 SOUR ..." ohne fuehrenden Umbruch fuer Ebene 1).
     * [$existing]: der bisherige Block (leer = neu). Nur im Rumpf genannte Teile werden ersetzt; Unterzeilen, die die App
     * nicht kennt, bleiben.
     *
     * @param array<string,mixed> $body
     */
    private function citationGedcom(int $level, string $existing, array $body): string
    {
        $sub_level        = $level + 1;
        $prefix  = $level === 1 ? '' : "\n";
        $with_break = $level === 1 && $existing !== '' ? "\n" . $existing : $existing;
        [$head, $rest] = $with_break === '' ? ['', ''] : (array_pad(explode("\n", ltrim($with_break, "\n"), 2), 2, ''));
        $rest = $rest === '' ? '' : "\n" . $rest;

        // Die Quelle selbst: neu oder wie bisher (samt CONT-Fortsetzungen einer Text-Quelle)
        if (array_key_exists('source', $body)) {
            $value = $this->str($body, 'source');
            $head = $level . ' SOUR ' . (str_starts_with($value, '@') ? $value : GedcomText::multiline($value, $sub_level));
            $rest = (string) preg_replace('/^(\n' . $sub_level . ' CON[CT] ?[^\n]*)+/', '', $rest);
        } elseif ($head === '') {
            $head = $level . ' SOUR';
        }

        if (array_key_exists('page', $body)) {
            $page = GedcomText::multiline($this->str($body, 'page'), $sub_level + 1);
            $rest = GedcomText::replaceSubrecords($rest, $sub_level, 'PAGE', $page === '' ? '' : "\n" . $sub_level . ' PAGE ' . $page);
        }

        if (array_key_exists('quality', $body)) {
            $q = $this->str($body, 'quality');
            $rest = GedcomText::replaceSubrecords($rest, $sub_level, 'QUAY', $q === '' ? '' : "\n" . $sub_level . ' QUAY ' . $q);
        }

        if (array_key_exists('date', $body) || array_key_exists('text', $body)) {
            // DATA buendelt Datum und Text der Fundstelle; nicht genannte Teile aus dem alten DATA uebernehmen
            $existing_data = GedcomText::subrecords($rest, $sub_level, 'DATA')[0][1] ?? '';
            $old_date = GedcomText::subrecords($existing_data, $sub_level + 1, 'DATE')[0] ?? ['', ''];
            $date     = array_key_exists('date', $body) ? GedcomText::date($this->str($body, 'date')) : $old_date[0];
            $text     = array_key_exists('text', $body) ? $this->str($body, 'text') : GedcomText::firstValue(ltrim($existing_data, "\n"), $sub_level + 1, 'TEXT');
            $data     = '';

            if ($date !== '') {
                // Unterzeilen des alten Datums (TIME) bleiben, auch wenn sich das Datum aendert
                $data .= "\n" . ($sub_level + 1) . ' DATE ' . $date . $old_date[1];
            }

            if (trim($text) !== '') {
                $data .= "\n" . ($sub_level + 1) . ' TEXT ' . GedcomText::multiline($text, $sub_level + 2);
            }

            $rest = GedcomText::replaceSubrecords($rest, $sub_level, 'DATA', $data === '' ? '' : "\n" . $sub_level . ' DATA' . $data);
        }

        if (array_key_exists('note', $body)) {
            $note = GedcomText::multiline($this->str($body, 'note'), $sub_level + 1);
            // Nur eingebettete Notizen ersetzen; Verweise auf Notiz-Datensaetze bleiben
            $rest = (string) preg_replace('/\n' . $sub_level . ' NOTE (?!@)[^\n]*(\n' . ($sub_level + 1) . ' CONT[^\n]*)*/', '', $rest);
            $rest .= $note === '' ? '' : "\n" . $sub_level . ' NOTE ' . $note;
        }

        if (array_key_exists('media', $body) && is_array($body['media'])) {
            $rest = GedcomText::replaceMediaLinks($rest, $sub_level, $body['media']);
        }

        return $prefix . $head . $rest;
    }

    /**
     * Quelle anlegen oder aendern (ab Stufe 18): ohne ?xref neu (title Pflicht), mit ?xref=S1 aendern.
     * Rumpf: { title?, author?, publication?, abbreviation?, text?, note?, repository?, callNumber?, media? }
     * Nur genannte Teile werden ersetzt; repository: Kennung eines Archivs ("R1") oder "" (weg), callNumber: Signatur
     * am (ersten) Archiv; media: die verknuepften Medienobjekte (Kennungen, ersetzt die Liste). Eine neue Datei kommt
     * ueber die Route Media mit ?xref=S1 (verknuepft gleich) oder mit link=false und dann hier. Antwort: xref.
     */
    public function postSourceAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree = Validator::attributes($request)->tree();
        $xref = $this->xrefOptional($request);
        $body = $this->body($request);

        foreach (['title', 'author', 'publication', 'abbreviation', 'text', 'note', 'callNumber'] as $key) {
            if (GedcomText::looksLikePointer($this->str($body, $key))) {
                return $this->error(400, 'invalid-value');
            }
        }

        if (array_key_exists('repository', $body) && $this->str($body, 'repository') !== '') {
            $repo = preg_replace('/^@|@$/', '', $this->str($body, 'repository'));

            if (Registry::repositoryFactory()->make($repo, $tree) === null) {
                return $this->error(404, 'repository-not-found');
            }

            $body['repository'] = $repo;
        }

        // Ab Stufe 68: data - was die Quelle verzeichnet (1 DATA mit 2 EVEN, 3 DATE, 3 PLAC und 2 AGNC)
        if (array_key_exists('data', $body)) {
            $data = $this->sourceDataInput($body['data']);

            if (is_string($data)) {
                return $this->error(400, $data);
            }

            $body['data'] = $data;
        }

        if ($xref === '') {
            if (!Auth::isEditor($tree)) {
                return $this->error(403, 'not-editable');
            }

            if (GedcomText::line($this->str($body, 'title')) === '') {
                return $this->error(400, 'title-missing');
            }

            $source = $tree->createRecord($this->sourceGedcom("0 @@ SOUR", $body));

            return $this->written($source, ['xref' => $source->xref()], 201);
        }

        $source = Registry::sourceFactory()->make($xref, $tree);
        $denied = $this->denyEdit($source);

        if ($denied !== null) {
            return $denied;
        }

        // Ein Abschnitt DATA, den der Benutzer nicht sieht oder nicht aendern darf (2 RESN), bleibt, wie er ist
        $kept = [];

        foreach ($source->facts(['DATA'], false, Auth::PRIV_HIDE) as $fact) {
            if (!$fact->canShow() || !$fact->canEdit()) {
                $kept[] = $fact->gedcom();
            }
        }

        $source->updateRecord($this->sourceGedcom($source->gedcom(), $body, $kept), true);

        return $this->written($source, ['xref' => $source->xref()]);
    }

    /**
     * Das GEDCOM einer Quelle mit den im Rumpf genannten Teilen ersetzt; alles andere (Medien, weitere Archive,
     * Notiz-Datensaetze, unbekannte Zeilen) bleibt.
     *
     * @param array<string,mixed> $body
     * @param list<string>        $kept_data Abschnitte "1 DATA", die data nicht anfasst
     */
    private function sourceGedcom(string $existing, array $body, array $kept_data = []): string
    {
        [$head, $rest] = array_pad(explode("\n", $existing, 2), 2, '');
        $rest = $rest === '' ? '' : "\n" . $rest;

        foreach (['title' => 'TITL', 'author' => 'AUTH', 'publication' => 'PUBL', 'abbreviation' => 'ABBR', 'text' => 'TEXT'] as $key => $tag) {
            if (array_key_exists($key, $body)) {
                $value = GedcomText::multiline($this->str($body, $key), 2);
                $rest = GedcomText::replaceSubrecords($rest, 1, $tag, $value === '' ? '' : "\n1 " . $tag . ' ' . $value);
            }
        }

        if (array_key_exists('note', $body)) {
            $note = GedcomText::multiline($this->str($body, 'note'), 2);
            // Nur die eingebettete Notiz ersetzen; Verweise auf Notiz-Datensaetze bleiben
            $rest = (string) preg_replace('/\n1 NOTE (?!@)[^\n]*(\n2 CONT[^\n]*)*/', '', $rest);
            $rest .= $note === '' ? '' : "\n1 NOTE " . $note;
        }

        if (array_key_exists('repository', $body)) {
            $repo = $this->str($body, 'repository');
            // Das erste Archiv ersetzen, weitere bleiben
            $existing_repos = GedcomText::subrecords($rest, 1, 'REPO');
            $existing_caln = $existing_repos === [] ? '' : (GedcomText::subrecords($existing_repos[0][1], 2, 'CALN')[0][0] ?? '');
            $caln = array_key_exists('callNumber', $body) ? GedcomText::line($this->str($body, 'callNumber')) : $existing_caln;
            $rest = (string) preg_replace('/\n1 REPO(?: [^\n]*)?(?:\n[2-9] [^\n]*)*/', '', $rest, 1);
            if ($repo !== '') {
                $rest .= "\n1 REPO @" . $repo . '@' . ($caln === '' ? '' : "\n2 CALN " . $caln);
            }
        } elseif (array_key_exists('callNumber', $body)) {
            $caln = GedcomText::line($this->str($body, 'callNumber'));
            $rest = (string) preg_replace_callback('/(\n1 REPO [^\n]*)((?:\n[2-9] [^\n]*)*)/', static function (array $m) use ($caln): string {
                $sub = (string) preg_replace('/\n2 CALN(?: [^\n]*)?(?:\n[3-9] [^\n]*)*/', '', $m[2]);

                return $m[1] . ($caln === '' ? '' : "\n2 CALN " . $caln) . $sub;
            }, $rest, 1);
        }

        if (array_key_exists('media', $body) && is_array($body['media'])) {
            $rest = GedcomText::replaceMediaLinks($rest, 1, $body['media']);
        }

        if (is_array($body['data'] ?? null)) {
            $rest = GedcomText::replaceSourceData($rest, $body['data']['events'], $body['data']['agency'], $kept_data);
        }

        return $head . $rest;
    }

    /**
     * Das Feld data von POST Source pruefen und in GEDCOM-Werte bringen. events und agency sind null, wenn sie nicht
     * gesendet wurden (bleiben dann). Je Ereignis: types als Liste von Kennungen oder der gelesenen Objekte {tag, label}
     * (auch als Text "BAPM, MARR"), date als GEDCOM-Text oder das gelesene Datumsobjekt (gedcom), place als Text.
     * Ein Eintrag ganz ohne Angaben entfaellt. Liefert den Fehlercode, wenn etwas nicht stimmt.
     *
     * @return array{events:list<array{types:string,date:string,place:string}>|null,agency:string|null}|string
     */
    private function sourceDataInput(mixed $data): array|string
    {
        if (!is_array($data)) {
            return 'invalid-value';
        }

        $events = null;
        $agency = null;

        if (array_key_exists('events', $data)) {
            if (!is_array($data['events'])) {
                return 'invalid-value';
            }

            $events = [];

            foreach ($data['events'] as $event) {
                if (!is_array($event)) {
                    return 'invalid-value';
                }

                $types = $event['types'] ?? [];
                $tags  = [];

                foreach (is_array($types) ? $types : [$types] as $type) {
                    $type = is_array($type) ? ($type['tag'] ?? '') : $type;

                    if (!is_string($type)) {
                        return 'invalid-value';
                    }

                    foreach (GedcomText::eventTypes($type) as $tag) {
                        if (preg_match('/^[A-Z0-9_]+$/', $tag) !== 1) {
                            return 'invalid-value';
                        }

                        if (!in_array($tag, $tags, true)) {
                            $tags[] = $tag;
                        }
                    }
                }

                $date  = $event['date'] ?? '';
                $date  = is_array($date) ? ($date['gedcom'] ?? '') : $date;
                $place = $event['place'] ?? '';

                if (!is_string($date ?? '') || !is_string($place ?? '')) {
                    return 'invalid-value';
                }

                $date  = GedcomText::date((string) $date);
                $place = GedcomText::line((string) $place);

                if ($date !== '' && !GedcomText::dateIsValid($date)) {
                    return 'invalid-date';
                }

                if (GedcomText::looksLikePointer($place)) {
                    return 'invalid-value';
                }

                if ($tags !== [] || $date !== '' || $place !== '') {
                    $events[] = ['types' => implode(',', $tags), 'date' => $date, 'place' => $place];
                }
            }
        }

        if (array_key_exists('agency', $data)) {
            if (!is_string($data['agency'] ?? '')) {
                return 'invalid-value';
            }

            $agency = GedcomText::line((string) $data['agency']);

            if (GedcomText::looksLikePointer($agency)) {
                return 'invalid-value';
            }
        }

        return ['events' => $events, 'agency' => $agency];
    }

    /**
     * Archiv anlegen oder umbenennen (ab Stufe 18): ohne ?xref neu, mit ?xref=R1 aendern. Rumpf: { name }
     */
    public function postRepositoryAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree = Validator::attributes($request)->tree();
        $xref = $this->xrefOptional($request);
        $body = $this->body($request);
        $name = GedcomText::line($this->str($body, 'name'));

        // Ab Stufe 63: Anschrift, Telefon, E-Mail, Webadresse. Gesendet = setzen, '' = entfernen, weggelassen = bleibt.
        $lines = [];

        foreach (['address' => 'ADDR', 'phone' => 'PHON', 'email' => 'EMAIL', 'www' => 'WWW'] as $field => $tag) {
            if (is_string($body[$field] ?? null)) {
                $value = $tag === 'ADDR' ? GedcomText::multiline($body[$field], 2) : GedcomText::line($body[$field]);

                if (GedcomText::looksLikePointer($value)) {
                    return $this->error(400, 'invalid-value');
                }

                $lines[$tag] = $value;
            }
        }

        // Der Name ist beim Anlegen Pflicht; beim Aendern darf er fehlen, wenn nur die anderen Angaben kommen.
        $rename = $xref === '' || array_key_exists('name', $body) || $lines === [];

        if ($rename && ($name === '' || GedcomText::looksLikePointer($name))) {
            return $this->error(400, 'name-missing');
        }

        if ($xref === '') {
            if (!Auth::isEditor($tree)) {
                return $this->error(403, 'not-editable');
            }

            $gedcom = "0 @@ REPO\n1 NAME " . $name;

            foreach ($lines as $tag => $value) {
                $gedcom .= $value === '' ? '' : "\n1 " . $tag . ' ' . $value;
            }

            $repo = $tree->createRecord($gedcom);

            return $this->written($repo, ['xref' => $repo->xref()], 201);
        }

        $repo   = Registry::repositoryFactory()->make($xref, $tree);
        $denied = $this->denyEdit($repo);

        if ($denied !== null) {
            return $denied;
        }

        $gedcom = $repo->gedcom();

        if ($rename) {
            // Ab Stufe 63 bleibt der Name an seiner Stelle (sonst gleich hinter der Kopfzeile) - vorher rutschte er ans Ende.
            $pattern = '/\n1 NAME [^\n]*(\n[2-9] [^\n]*)*/';
            $marked  = (string) preg_replace($pattern, "\n1 NAME\x00", $gedcom, 1);
            $marked  = (string) preg_replace($pattern, '', $marked);
            $gedcom  = str_contains($marked, "\n1 NAME\x00")
                ? str_replace("\n1 NAME\x00", "\n1 NAME " . $name, $marked)
                : GedcomText::insertAfterFirstLine($marked, "\n1 NAME " . $name);
        }

        foreach ($lines as $tag => $value) {
            // Nur die erste Zeile ihrer Art (die GET Repository nennt); weitere und alle fremden Unterzeilen bleiben.
            $pattern = '/\n1 ' . $tag . '(?: [^\n]*)?((?:\n[2-9] [^\n]*)*)/';

            if (preg_match($pattern, $gedcom) !== 1) {
                $gedcom .= $value === '' ? '' : "\n1 " . $tag . ' ' . $value;
                continue;
            }

            $gedcom = (string) preg_replace_callback($pattern, static function (array $match) use ($tag, $value): string {
                if ($value === '') {
                    return '';
                }

                // Fortsetzungen des alten Werts fallen weg, gegliederte Unterzeilen (2 ADR1, 2 CITY ...) bleiben.
                return "\n1 " . $tag . ' ' . $value . preg_replace('/\n2 (CONT|CONC)(?: [^\n]*)?/', '', $match[1]);
            }, $gedcom, 1);
        }

        $repo->updateRecord($gedcom, true);

        return $this->written($repo, ['xref' => $repo->xref()]);
    }

    /**
     * Gemeinsame Notiz anlegen oder ihren Text aendern (ab Stufe 66): ohne ?xref neu, mit ?xref=N1 aendern.
     * Rumpf: { text } - mehrere Zeilen erlaubt. Wie CreateNoteAction und EditNoteAction des Kerns: der Text steht in der
     * Kopfzeile "0 @N1@ NOTE ..." und ihren Fortsetzungen; alles andere am Datensatz (Quellen, Sperre, Kennnummern)
     * bleibt beim Aendern. Geloescht wird ueber DeleteRecord, angehaengt ueber Fact mit gedcom "1 NOTE @N1@".
     */
    public function postNoteAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree = Validator::attributes($request)->tree();
        $xref = $this->xrefOptional($request);
        $text = $this->str($this->body($request), 'text');

        if (trim($text) === '') {
            return $this->error(400, 'text-missing');
        }

        if (GedcomText::looksLikePointer($text)) {
            return $this->error(400, 'invalid-value');
        }

        $text = GedcomText::multiline($text, 1);

        if ($xref === '') {
            if (!Auth::isEditor($tree)) {
                return $this->error(403, 'not-editable');
            }

            $note = $tree->createRecord('0 @@ NOTE ' . $text);

            return $this->written($note, ['xref' => $note->xref()], 201);
        }

        $note   = Registry::noteFactory()->make($xref, $tree);
        $denied = $this->denyEdit($note);

        if ($denied !== null) {
            return $denied;
        }

        // Die Kopfzeile samt Fortsetzungen ersetzen (der Kern kennt hier nur CONT; aus fremden Programmen kommt auch CONC)
        $gedcom = (string) preg_replace_callback(
            '/^0 @[^@]+@ NOTE[^\n]*(\n1 (CONT|CONC)[^\n]*)*/',
            static fn (array $match): string => '0 @' . $note->xref() . '@ NOTE ' . $text,
            $note->gedcom()
        );

        $note->updateRecord($gedcom, true);

        return $this->written($note, ['xref' => $note->xref()]);
    }

    /**
     * Den GEDCOM-Text eines ganzen Datensatzes ersetzen (ab Stufe 66): ?xref=I123   Rumpf: { gedcom }
     * Das Gegenstueck zu GET Gedcom und zu "GEDCOM-Rohdaten bearbeiten" im Kern (EditRawRecordAction). Wer darf, wie
     * bei GET Gedcom: Verwalter der Website immer, sonst wer den Datensatz bearbeiten darf, wenn im Baum
     * SHOW_GEDCOM_RECORD an ist - sonst gedcom-hidden.
     * - Die Kopfzeile bleibt, wie sie ist (Kennung und Art); nur bei einer gemeinsamen Notiz darf sich ihr Text aendern.
     * - Jede weitere Zeile ist "<Ebene> <TAG> [Wert]", die Ebene steigt hoechstens um eins - sonst invalid-gedcom.
     *   Leerzeilen fallen weg. Was die Zeilen bedeuten, prueft die Route nicht - wie der Kern.
     * - Fakten, die GET Gedcom dem Benutzer nicht zeigt, bleiben erhalten (am Ende des Datensatzes), wie im Kern.
     *   Fehlt dort in einem sichtbaren Fakt ein Verweis auf einen Datensatz, den der Benutzer nicht sehen darf,
     *   wird nichts geschrieben (hidden-links) - der Verweis ginge sonst verloren.
     * - Der Aenderungsvermerk (1 CHAN) wird neu gesetzt, wie bei jeder Schreibroute.
     * Ein zum Loeschen vorgemerkter Datensatz ist wie ueberall not-editable.
     */
    public function postGedcomAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $record = Registry::gedcomRecordFactory()->make($this->xref($request), $tree);
        $denied = $this->denyEdit($record);

        if ($denied !== null) {
            return $denied;
        }

        if (!Auth::isAdmin() && $tree->getPreference('SHOW_GEDCOM_RECORD') !== '1') {
            return $this->error(403, 'gedcom-hidden');
        }

        $lines = array_values(array_filter(
            explode("\n", str_replace(["\r\n", "\r"], "\n", $this->str($this->body($request), 'gedcom'))),
            static fn (string $line): bool => trim($line) !== ''
        ));
        $lines = array_map(static fn (string $line): string => ltrim($line), $lines);
        $old   = $this->rawGedcom($record);
        $head  = explode("\n", $old['gedcom'], 2)[0];

        if ($lines === []) {
            return $this->error(400, 'invalid-gedcom');
        }

        $same_head = $lines[0] === $head
            || $record->tag() === 'NOTE' && preg_match('/^0 @' . preg_quote($record->xref(), '/') . '@ NOTE( .*)?$/', $lines[0]) === 1;

        if (!$same_head) {
            return $this->error(400, 'invalid-gedcom');
        }

        $previous = 0;

        foreach (array_slice($lines, 1) as $line) {
            if (preg_match('/^([1-9]) [A-Z_][A-Z0-9_]*( .*)?$/', $line, $match) !== 1 || (int) $match[1] > $previous + 1) {
                return $this->error(400, 'invalid-gedcom');
            }

            $previous = (int) $match[1];
        }

        if ($old['hiddenLinks']) {
            return $this->error(409, 'hidden-links');
        }

        $gedcom = implode("\n", [...$lines, ...$old['hidden']]);

        if ($gedcom !== $record->gedcom()) {
            $record->updateRecord($gedcom, true);
        }

        return $this->written($record);
    }

    /**
     * Ereignis loeschen: ?xref=I123   Rumpf: { factId }
     */
    public function postDeleteFactAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $record = Registry::gedcomRecordFactory()->make($this->xref($request), $tree);
        $denied = $this->denyEdit($record);

        if ($denied !== null) {
            return $denied;
        }

        $fact_id = $this->str($this->body($request), 'factId');
        $fact    = $this->editableFact($record, $fact_id);

        if ($fact instanceof ResponseInterface) {
            return $fact;
        }

        if (in_array($this->shortTag($fact->tag()), GedcomText::LINK_TAGS, true)) {
            return $this->error(400, 'link-tag-not-allowed');
        }

        // Ab Stufe 48: weitere Namen lassen sich loeschen, der letzte nicht - eine Person ohne Namen kennt webtrees nicht.
        if ($this->shortTag($fact->tag()) === 'NAME' && $record->facts(['NAME'], false, null, true)->count() < 2) {
            return $this->error(400, 'last-name');
        }

        $record->deleteFact($fact_id, true);

        return $this->written($record);
    }

    /**
     * Person anlegen und verknuepfen.
     * Rumpf: { relation: child|spouse|father|mother|none, relativeTo?, family?,
     *          given, surname, sex: M|F|U, birthDate?, birthPlace?, dead?, deathDate?, deathPlace?,
     *          marriageDate?, marriagePlace?, facts?: [{tag, value?, date?, place?, note?} | {gedcom}, ...] }
     */
    public function postAddIndividualAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree = Validator::attributes($request)->tree();

        if (!Auth::isEditor($tree)) {
            return $this->error(403, 'not-editor');
        }

        $body     = $this->body($request);
        $relation = $this->str($body, 'relation', 'none');

        if (!in_array($relation, ['child', 'spouse', 'father', 'mother', 'none'], true)) {
            return $this->error(400, 'invalid-relation');
        }

        $relative = null;

        if ($relation !== 'none') {
            $relative = Registry::individualFactory()->make($this->str($body, 'relativeTo'), $tree);
            $denied   = $this->denyEdit($relative);

            if ($denied !== null) {
                return $denied;
            }
        }

        foreach (['birthDate', 'deathDate', 'marriageDate'] as $key) {
            if ($this->str($body, $key) !== '' && !GedcomText::dateIsValid(GedcomText::date($this->str($body, $key)))) {
                return $this->error(400, 'invalid-date');
            }
        }

        foreach (['birthPlace', 'deathPlace', 'marriagePlace'] as $key) {
            if (GedcomText::looksLikePointer($this->str($body, $key))) {
                return $this->error(400, 'invalid-value');
            }
        }

        // Ab Stufe 48: pedigree - das Verhaeltnis des neuen Kindes zu den Eltern (nur bei relation child)
        $pedigree = $this->pedigreeFromBody($body);

        if ($pedigree === null) {
            return $this->error(400, 'invalid-value');
        }

        $given   = GedcomText::namePart($this->str($body, 'given'));
        $surname = GedcomText::namePart($this->str($body, 'surname'));
        // Ab Stufe 49: Spitzname als eigene Zeile 2 NICK unter dem Namen, wie das Formular von webtrees ihn schreibt -
        // nicht in Anfuehrungszeichen im Namen (die setzt erst die Anzeige, siehe recordName).
        $nickname = GedcomText::namePart(str_replace('"', '', $this->str($body, 'nickname')));
        $sex     = strtoupper($this->str($body, 'sex', 'U'));
        $sex     = in_array($sex, ['M', 'F', 'U', 'X'], true) ? $sex : 'U';

        if ($given === '' && $surname === '') {
            return $this->error(400, 'name-required');
        }

        if ($relation === 'father') {
            $sex = 'M';
        } elseif ($relation === 'mother') {
            $sex = 'F';
        }

        // Vorab pruefen, damit bei einem Fehler nichts halb angelegt ist.
        $family = $relative === null ? null : $this->targetFamily($relation, $relative, $this->str($body, 'family'));

        if ($family instanceof ResponseInterface) {
            return $family;
        }

        // Weitere Angaben (Beruf, Wohnort ...) stehen gleich im neuen Datensatz - ein Schritt, nichts halb angelegt.
        $extra = $body['facts'] ?? [];

        if (!is_array($extra)) {
            return $this->error(400, 'invalid-gedcom');
        }

        $extra_gedcom = '';

        foreach ($extra as $spec) {
            [$fact_gedcom, $problem] = is_array($spec) ? $this->checkedFactGedcom($spec, '') : ['', 'invalid-gedcom'];

            if ($problem !== null) {
                return $this->error(400, $problem);
            }

            $extra_gedcom .= "\n" . $fact_gedcom;
        }

        $gedcom = "0 @@ INDI\n1 NAME " . trim($given . ' /' . $surname . '/');
        $gedcom .= $given === '' ? '' : "\n2 GIVN " . $given;
        $gedcom .= $surname === '' ? '' : "\n2 SURN " . $surname;
        $gedcom .= $nickname === '' ? '' : "\n2 NICK " . $nickname;
        $gedcom .= "\n1 SEX " . $sex;
        $gedcom .= GedcomText::eventGedcom('BIRT', $this->str($body, 'birthDate'), $this->str($body, 'birthPlace'), false);
        $gedcom .= GedcomText::eventGedcom('DEAT', $this->str($body, 'deathDate'), $this->str($body, 'deathPlace'), ($body['dead'] ?? false) === true);
        $gedcom .= $extra_gedcom;

        $new = $tree->createIndividual($this->withLocPointers($tree, $gedcom));

        if ($relative !== null) {
            $marriage = $this->withLocPointers($tree, GedcomText::eventGedcom('MARR', $this->str($body, 'marriageDate'), $this->str($body, 'marriagePlace'), false));
            $family   = $this->attach($relation, $new, $relative, $family, $marriage, false, $relation === 'child' ? $pedigree : '');
        }

        return $this->written($new, ['family' => $family instanceof GedcomRecord ? $family->xref() : null], 201);
    }

    /**
     * Zwei vorhandene Personen verknuepfen - wie AddIndividual, nur ohne neue Person.
     * Rumpf: { individual, relation: child|spouse|father|mother, relativeTo, family?, marriageDate?, marriagePlace? }
     * "individual" wird Kind/Partner/Vater/Mutter von "relativeTo".
     */
    public function postLinkAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree     = Validator::attributes($request)->tree();
        $body     = $this->body($request);
        $relation = $this->str($body, 'relation');

        if (!in_array($relation, ['child', 'spouse', 'father', 'mother'], true)) {
            return $this->error(400, 'invalid-relation');
        }

        $individual = Registry::individualFactory()->make($this->str($body, 'individual'), $tree);
        $relative   = Registry::individualFactory()->make($this->str($body, 'relativeTo'), $tree);

        foreach ([$individual, $relative] as $record) {
            $denied = $this->denyEdit($record);

            if ($denied !== null) {
                return $denied;
            }
        }

        if ($individual->xref() === $relative->xref()) {
            return $this->error(400, 'invalid-relation');
        }

        if ($this->str($body, 'marriageDate') !== '' && !GedcomText::dateIsValid(GedcomText::date($this->str($body, 'marriageDate')))) {
            return $this->error(400, 'invalid-date');
        }

        if (GedcomText::looksLikePointer($this->str($body, 'marriagePlace'))) {
            return $this->error(400, 'invalid-value');
        }

        $family = $this->targetFamily($relation, $relative, $this->str($body, 'family'));

        if ($family instanceof ResponseInterface) {
            return $family;
        }

        // Schon so verknuepft? Dann nichts doppelt eintragen.
        $already = match ($relation) {
            'child'            => $family instanceof Family && $family->children()->contains(static fn (Individual $c): bool => $c->xref() === $individual->xref()),
            'spouse'           => $relative->spouseFamilies()->contains(static fn (Family $f): bool => $f->spouse($relative)?->xref() === $individual->xref()),
            'father', 'mother' => $family instanceof Family && ($family->husband()?->xref() === $individual->xref() || $family->wife()?->xref() === $individual->xref()),
        };

        // Ab Stufe 48: pedigree - das Verhaeltnis des Kindes zu den Eltern. Ist das Kind schon in der Familie, aendert
        // Link mit pedigree nur dieses Verhaeltnis (leer entfernt es), statt link-exists zu melden.
        $pedigree = $this->pedigreeFromBody($body);

        if ($pedigree === null) {
            return $this->error(400, 'invalid-value');
        }

        if ($already && $relation === 'child' && $family instanceof Family && array_key_exists('pedigree', $body)) {
            if (!$this->setPedigree($individual, $family, $pedigree)) {
                return $this->error(403, 'fact-locked');
            }

            return $this->written($individual, ['family' => $family->xref()]);
        }

        if ($already) {
            return $this->error(409, 'link-exists');
        }

        $marriage = $this->withLocPointers($tree, GedcomText::eventGedcom('MARR', $this->str($body, 'marriageDate'), $this->str($body, 'marriagePlace'), false));
        $family   = $this->attach($relation, $individual, $relative, $family, $marriage, true, $relation === 'child' ? $pedigree : '');

        return $this->written($individual, ['family' => $family->xref()]);
    }

    /**
     * Die Familie, in die eine Person als Kind/Vater/Mutter von $relative kommt - oder null, wenn eine neue entsteht.
     * Fehler als fertige Antwort. (Partner bekommen immer eine neue Familie.)
     */
    private function targetFamily(string $relation, Individual $relative, string $family_xref): Family|ResponseInterface|null
    {
        $family = null;

        if ($relation === 'child') {
            $families = $relative->spouseFamilies();

            if ($family_xref !== '') {
                $family = $families->first(static fn (Family $f): bool => $f->xref() === $family_xref);

                if ($family === null) {
                    return $this->error(404, 'family-not-found');
                }
            } elseif ($families->count() > 1) {
                return $this->error(400, 'family-required');
            } else {
                $family = $families->first();
            }
        } elseif ($relation === 'father' || $relation === 'mother') {
            $family = $relative->childFamilies()->first();
            $slot   = $relation === 'father' ? 'HUSB' : 'WIFE';

            if ($family instanceof Family && preg_match('/\n1 ' . $slot . ' @/', $family->gedcom()) === 1) {
                return $this->error(409, 'parent-exists');
            }
        }

        if ($family instanceof Family && !$family->canEdit()) {
            return $this->error(403, 'family-locked');
        }

        return $family;
    }

    /**
     * $person als Kind/Partner/Vater/Mutter von $relative eintragen - in $family oder einer neuen Familie.
     * $person_chan: bei einer eben angelegten Person gibt es noch nichts, dessen Aenderungsdatum zu setzen waere.
     */
    private function attach(string $relation, Individual $person, Individual $relative, Family|null $family, string $marriage, bool $person_chan, string $pedigree = ''): Family
    {
        $tree = $person->tree();

        switch ($relation) {
            case 'child':
                if ($family instanceof Family) {
                    $family->createFact('1 CHIL @' . $person->xref() . '@', true);
                } else {
                    $link   = $this->sexCode($relative) === 'F' ? 'WIFE' : 'HUSB';
                    $family = $tree->createFamily("0 @@ FAM\n1 " . $link . ' @' . $relative->xref() . "@\n1 CHIL @" . $person->xref() . '@');
                    $relative->createFact('1 FAMS @' . $family->xref() . '@', true);
                }
                $person->createFact('1 FAMC @' . $family->xref() . '@' . ($pedigree === '' ? '' : "\n2 PEDI " . $pedigree), $person_chan);
                break;

            case 'spouse':
                $relative_link = $this->sexCode($relative) === 'F' ? 'WIFE' : 'HUSB';
                $person_link   = $relative_link === 'HUSB' ? 'WIFE' : 'HUSB';
                $family        = $tree->createFamily("0 @@ FAM\n1 " . $relative_link . ' @' . $relative->xref() . "@\n1 " . $person_link . ' @' . $person->xref() . '@' . $marriage);
                $relative->createFact('1 FAMS @' . $family->xref() . '@', true);
                $person->createFact('1 FAMS @' . $family->xref() . '@', $person_chan);
                break;

            default: // father, mother
                $link = $relation === 'father' ? 'HUSB' : 'WIFE';
                if ($family instanceof Family) {
                    $family->createFact('1 ' . $link . ' @' . $person->xref() . '@', true);
                } else {
                    $family = $tree->createFamily("0 @@ FAM\n1 " . $link . ' @' . $person->xref() . "@\n1 CHIL @" . $relative->xref() . '@');
                    $relative->createFact('1 FAMC @' . $family->xref() . '@', true);
                }
                $person->createFact('1 FAMS @' . $family->xref() . '@', $person_chan);
                break;
        }

        return $family;
    }

    /**
     * Datensatz loeschen: ?xref=I123
     * Uebergibt an die Loesch-Logik von webtrees selbst: Verweise anderer Datensaetze werden entfernt, eine Familie
     * mit nur noch einem Mitglied und ohne Ereignisse wird mit geloescht - genau wie in der Weboberflaeche.
     */
    public function postDeleteRecordAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $xref   = $this->xref($request);
        $record = Registry::gedcomRecordFactory()->make($xref, $tree);
        $denied = $this->denyEdit($record);

        if ($denied !== null) {
            return $denied;
        }

        $request = $request->withAttribute('xref', $xref);

        // webtrees 2.2: RequestHandlers\DeleteRecord::handle() - ab 2.3: Controllers\DeleteRecord::post()
        $old = 'Fisharebest\\Webtrees\\Http\\RequestHandlers\\DeleteRecord';
        $new = 'Fisharebest\\Webtrees\\Http\\Controllers\\DeleteRecord';

        if (class_exists($old)) {
            Registry::container()->get($old)->handle($request);
        } elseif (class_exists($new)) {
            Registry::container()->get($new)->post($request, $tree);
        } else {
            return $this->error(501, 'not-supported');
        }

        // Die Hinweise ("Die Familie ... wurde geloescht") sind fuer die Weboberflaeche gedacht - hier verwerfen,
        // sonst tauchen sie beim naechsten Seitenaufruf im Browser auf.
        FlashMessages::getMessages();

        return $this->written($record);
    }

    /**
     * Verknuepfung loesen - die Person bleibt, sie gehoert nur nicht mehr zur Familie.
     * Rumpf: { family: "F12", individual: "I34" }
     */
    public function postUnlinkAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree       = Validator::attributes($request)->tree();
        $body       = $this->body($request);
        $family     = Registry::familyFactory()->make($this->str($body, 'family'), $tree);
        $individual = Registry::individualFactory()->make($this->str($body, 'individual'), $tree);

        foreach ([$family, $individual] as $record) {
            $denied = $this->denyEdit($record);

            if ($denied !== null) {
                return $denied;
            }
        }

        $removed = 0;

        foreach ($family->facts(['HUSB', 'WIFE', 'CHIL'], false, null, true) as $fact) {
            if ($fact->value() === '@' . $individual->xref() . '@') {
                $family->deleteFact($fact->id(), true);
                $removed++;
            }
        }

        foreach ($individual->facts(['FAMS', 'FAMC'], false, null, true) as $fact) {
            if ($fact->value() === '@' . $family->xref() . '@') {
                $individual->deleteFact($fact->id(), true);
                $removed++;
            }
        }

        if ($removed === 0) {
            return $this->error(404, 'link-not-found');
        }

        return $this->written($individual, ['family' => $family->xref()]);
    }

    /**
     * Datei hochladen und als Medienobjekt mit einem Datensatz verknuepfen: ?xref=I123
     * multipart/form-data: file, title?, note?
     * Ab Stufe 67: mit factId haengt das Medium am Ereignis (2 OBJE @M1@ unter 1 BIRT, 1 MARR ...) statt am Datensatz;
     * die Antwort nennt dann die neue Kennung des Ereignisses (factId).
     */
    public function postMediaAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree = Validator::attributes($request)->tree();

        // Hochladen braucht das Upload-Recht; ein vorhandenes Medium verknuepfen nur das Bearbeitungsrecht (wie in webtrees)
        if (!Auth::canUploadMedia($tree, Auth::user()) && $this->str($this->body($request), 'media') === '') {
            return $this->error(403, 'upload-not-allowed');
        }

        $record = Registry::gedcomRecordFactory()->make($this->xref($request), $tree);
        $denied = $this->denyEdit($record);

        if ($denied !== null) {
            return $denied;
        }

        $body  = $this->body($request);

        // Ab Stufe 67: factId - das Ereignis, an das das Medium kommt. Geprueft, bevor eine Datei gespeichert wird.
        $event = null;
        if ($this->str($body, 'factId') !== '') {
            $event = $this->mediaEvent($record, $this->str($body, 'factId'));

            if ($event instanceof ResponseInterface) {
                return $event;
            }
        }

        // Ab Stufe 23: ein vorhandenes Medienobjekt verknuepfen statt hochzuladen - Rumpf { media: "M5" }
        $existing = $this->str($body, 'media');
        if ($existing !== '') {
            $media = Registry::mediaFactory()->make(trim($existing, '@'), $tree);
            if ($media === null || !$media->canShow()) {
                return $this->error(404, 'media-not-found');
            }
            if ($event !== null) {
                $linked = $this->eventMediaBlocks($event->gedcom(), $media->xref()) !== [];

                return $this->written($record, [
                    'media'         => $media->xref(),
                    'alreadyLinked' => $linked,
                    'factId'        => $linked ? $event->id() : $this->linkMediaToEvent($record, $event, $media),
                ]);
            }
            // Ab Stufe 66: alreadyLinked sagt, ob die Verknuepfung schon bestand (dann aendert sich nichts)
            if (str_contains($record->gedcom(), "\n1 OBJE @" . $media->xref() . '@')) {
                return $this->written($record, ['media' => $media->xref(), 'alreadyLinked' => true]);
            }
            $record->createFact('1 OBJE @' . $media->xref() . '@', true);

            return $this->written($record, ['media' => $media->xref(), 'alreadyLinked' => false]);
        }

        $title = Registry::elementFactory()->make('OBJE:FILE:TITL')->canonical($this->str($body, 'title'));
        $note  = Registry::elementFactory()->make('OBJE:NOTE')->canonical($this->str($body, 'note'));

        // Der Upload-Dienst von webtrees prueft Dateinamen und gesperrte Endungen (php, exe ...).
        // auto=1: Dateiname wird der SHA1 des Inhalts - keine Kollisionen, keine Sonderzeichen; die Datei liegt
        // dann immer direkt im Medienordner des Baums (einen Unterordner ignoriert webtrees bei auto=1).
        $upload_request = $request->withParsedBody([
            'file_location' => 'upload',
            'folder'        => '',
            'new_file'      => '',
            'auto'          => '1',
        ]);

        try {
            $file = Registry::container()->get(MediaFileService::class)->uploadFile($upload_request);
        } catch (FileUploadException | FilesystemException) {
            // Abgebrochener Upload oder Medienordner nicht beschreibbar - fuer die App ein fachlicher Fehler, kein 500er.
            $file = '';
        }

        if ($file === '') {
            return $this->error(400, 'upload-failed');
        }

        // Art der Datei (ab Stufe 18 waehlbar): "document" fuer Scans von Urkunden und Kirchenbuchseiten, sonst "photo".
        $type   = in_array($this->str($body, 'type'), self::MEDIA_TYPES, true) ? $this->str($body, 'type') : 'photo';
        $gedcom = "0 @@ OBJE\n" . Registry::container()->get(MediaFileService::class)->createMediaFileGedcom($file, $type, $title, $note);
        $media  = $tree->createMediaObject($gedcom);

        // Wie webtrees selbst: das Medienobjekt sofort annehmen, damit Dateisystem und Baum zusammenpassen.
        // Die Verknuepfung zur Person bleibt eine normale (ggf. ausstehende) Aenderung.
        Registry::container()->get(PendingChangesService::class)->acceptRecord($media);

        // link=false (ab Stufe 18): nur das Medienobjekt anlegen, ohne Verknuepfung - die App haengt es danach an
        // einen Quellenverweis (Route Citation, media) oder an eine Quelle (Route Source, media).
        if ($event !== null) {
            return $this->written($record, ['media' => $media->xref(), 'factId' => $this->linkMediaToEvent($record, $event, $media)], 201);
        }

        if (($body['link'] ?? true) !== false && $this->str($body, 'link') !== 'false') {
            $record->createFact('1 OBJE @' . $media->xref() . '@', true);
        }

        return $this->written($record, ['media' => $media->xref()], 201);
    }

    /**
     * Titel und Art eines Medienobjekts aendern (ab Stufe 23): ?xref=M1, Rumpf { title?, type? }. Betrifft die erste
     * Datei (1 FILE / 2 TITL, 2 FORM / 3 TYPE); alles andere am Medienobjekt bleibt.
     */
    public function postMediaObjectAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $media  = Registry::mediaFactory()->make($this->xref($request), $tree);
        $denied = $this->denyEdit($media);

        if ($denied !== null) {
            return $denied;
        }

        $body = $this->body($request);
        if (GedcomText::looksLikePointer($this->str($body, 'title'))) {
            return $this->error(400, 'invalid-value');
        }
        if (array_key_exists('type', $body) && $this->str($body, 'type') !== '' && !in_array($this->str($body, 'type'), self::MEDIA_TYPES, true)) {
            return $this->error(400, 'invalid-type');
        }

        $gedcom = (string) preg_replace_callback('/(\n1 FILE[^\n]*)((?:\n[2-9] [^\n]*)*)/', function (array $m) use ($body): string {
            $sub = $m[2];
            if (array_key_exists('title', $body)) {
                $title = GedcomText::line($this->str($body, 'title'));
                $sub = (string) preg_replace('/\n2 TITL(?: [^\n]*)?(?:\n[3-9] [^\n]*)*/', '', $sub);
                $sub = ($title === '' ? '' : "\n2 TITL " . $title) . $sub;
            }
            if (array_key_exists('type', $body)) {
                $type   = $this->str($body, 'type');
                $sub = (string) preg_replace('/\n3 TYPE[^\n]*/', '', $sub);
                if ($type !== '') {
                    $sub = preg_match('/\n2 FORM[^\n]*/', $sub) === 1
                        ? (string) preg_replace('/(\n2 FORM[^\n]*)/', '$1' . "\n3 TYPE " . $type, $sub, 1)
                        : $sub . "\n2 FORM\n3 TYPE " . $type;
                }
            }

            return $m[1] . $sub;
        }, $media->gedcom(), 1);

        $media->updateRecord($gedcom, true);

        return $this->written($media);
    }

    /**
     * Medienobjekt aus einer Datei, die schon im Medienordner liegt (ab Stufe 18) - etwa ein Kirchenbuchscan aus dem
     * Archiv (Modul Sammlungen): ?xref=<Datensatz, nur fuer die Rechtepruefung>  Rumpf: { file, title?, type? }
     * Gibt es zu der Datei schon ein Medienobjekt, kommt dessen Kennung zurueck; sonst entsteht eines - ohne
     * Verknuepfung. Die Datei bleibt, wo sie ist; verknuepft wird erst, was die App danach ausdruecklich zuordnet.
     */
    public function postMediaFromFileAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree = Validator::attributes($request)->tree();

        if (!Auth::canUploadMedia($tree, Auth::user())) {
            return $this->error(403, 'upload-not-allowed');
        }

        $body = $this->body($request);
        $file = trim(str_replace('\\', '/', $this->str($body, 'file')), '/');

        if ($file === '' || str_contains($file, '..') || str_contains($file, "\n")) {
            return $this->error(400, 'invalid-value');
        }

        if (!$tree->mediaFilesystem()->fileExists($file)) {
            return $this->error(404, 'file-not-found');
        }

        $existing = DB::table('media_file')
            ->where('m_file', '=', $tree->id())
            ->where('multimedia_file_refn', '=', $file)
            ->value('m_id');

        if ($existing !== null) {
            return response(['ok' => true, 'pending' => false, 'media' => $existing, 'existing' => true]);
        }

        $title = Registry::elementFactory()->make('OBJE:FILE:TITL')->canonical($this->str($body, 'title'));
        $type  = in_array($this->str($body, 'type'), self::MEDIA_TYPES, true) ? $this->str($body, 'type') : 'document';
        $media = $tree->createMediaObject("0 @@ OBJE\n" . Registry::container()->get(MediaFileService::class)->createMediaFileGedcom($file, $type, $title, ''));
        // Wie beim Hochladen: sofort annehmen, damit Datei und Baum zusammenpassen
        Registry::container()->get(PendingChangesService::class)->acceptRecord($media);

        return response(['ok' => true, 'pending' => false, 'media' => $media->xref(), 'existing' => false]);
    }

    /**
     * Foto von einem Datensatz loesen: ?xref=I123   Rumpf: { media: "M45" }
     * Entfernt nur die Verknuepfung (1 OBJE @M45@); das Medienobjekt und die Datei bleiben, wie beim Loesen in webtrees.
     * Ab Stufe 67: mit factId wird die Verknuepfung am Ereignis geloest (2 OBJE @M45@); die am Datensatz bleibt.
     */
    public function postUnlinkMediaAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $record = Registry::gedcomRecordFactory()->make($this->xref($request), $tree);
        $denied = $this->denyEdit($record);

        if ($denied !== null) {
            return $denied;
        }

        $body = $this->body($request);

        if ($this->str($body, 'factId') !== '') {
            $event = $this->mediaEvent($record, $this->str($body, 'factId'));

            if ($event instanceof ResponseInterface) {
                return $event;
            }

            $blocks = $this->eventMediaBlocks($event->gedcom(), trim($this->str($body, 'media'), '@'));

            if ($blocks === []) {
                return $this->error(404, 'link-not-found');
            }

            [$head, $all] = GedcomText::headAndBlocks($event->gedcom());
            $gedcom       = $head . implode('', array_diff_key($all, $blocks));
            $record->updateFact($event->id(), $gedcom, true);

            return $this->written($record, ['factId' => md5($gedcom)]);
        }

        $links = $this->mediaLinks($record, $this->str($body, 'media'));

        if ($links === []) {
            return $this->error(404, 'link-not-found');
        }

        foreach ($links as $link) {
            if (!$link->canEdit()) {
                return $this->error(403, 'fact-locked');
            }
        }

        // Ein Schreibvorgang statt einem je Verknuepfung - also auch nur eine ausstehende Aenderung.
        $lines = ['0 @' . $record->xref() . '@ ' . $record->tag()];

        foreach ($record->facts([], false, Compat::hidden(), true) as $fact) {
            if (!in_array($fact, $links, true)) {
                $lines[] = $fact->gedcom();
            }
        }

        $record->updateRecord(implode("\n", $lines), true);

        return $this->written($record);
    }

    /**
     * Bild eines Medienobjekts im Uhrzeigersinn drehen: ?xref=M45   Rumpf: { quarterTurns: 1 | 2 | 3 }
     * GEDCOM kennt keine Drehung: das gedrehte Bild kommt unter einem neuen Dateinamen dazu, und die Zeile FILE des
     * Medienobjekts zeigt darauf. Diese Aenderung und die mitgedrehten Ausschnitte (2 CROP) aller Verweise laufen ueber die
     * ausstehenden Aenderungen - wird abgelehnt, bleibt das alte Bild samt Rahmen; die alte Datei raeumt die Verwaltung
     * (nicht verwendete Mediendateien) weg. Ist ein Verweis mit Ausschnitt fuer den Benutzer nicht aenderbar, wird nichts
     * gedreht (crop-locked). JPEG behaelt seine EXIF-Daten, mit aufrechter Ausrichtung.
     */
    public function postMediaRotateAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $media  = Registry::mediaFactory()->make($this->xref($request), $tree);
        $denied = $this->denyEdit($media);

        if ($denied !== null) {
            return $denied;
        }

        if (!Auth::canUploadMedia($tree, Auth::user())) {
            return $this->error(403, 'upload-not-allowed');
        }

        $turns = $this->body($request)['quarterTurns'] ?? null;

        if (!is_int($turns) || $turns < 1 || $turns > 3) {
            return $this->error(400, 'invalid-turns');
        }

        $media_file = $media->firstImageFile();

        if ($media_file === null || $media_file->isExternal()) {
            return $this->error(400, 'not-an-image');
        }

        // Alle Verweise mit Ausschnitt - erst pruefen, dann schreiben: ein halb gedrehtes Bild waere schlimmer als keins.
        $linked  = Registry::container()->get(LinkedRecordService::class);
        $records = $linked->linkedIndividuals($media)->merge($linked->linkedFamilies($media));
        $cropped = [];

        foreach ($records as $record) {
            foreach ($this->mediaLinks($record, $media->xref()) as $link) {
                if (str_contains($link->gedcom(), "\n2 CROP")) {
                    if (!$record->canEdit() || !$link->canEdit()) {
                        return $this->error(403, 'crop-locked');
                    }

                    $cropped[] = [$record, $link];
                }
            }
        }

        $file_fact = $media->facts(['FILE'])->first(static fn (Fact $fact): bool => $fact->id() === $media_file->factId());

        if (!$file_fact instanceof Fact || !$file_fact->canEdit()) {
            return $this->error(403, 'not-editable');
        }

        $filesystem = $tree->mediaFilesystem();
        $path       = $media_file->filename();

        try {
            $manager  = extension_loaded('imagick') ? new ImageManager(new ImagickDriver()) : new ImageManager(new GdDriver());
            $original = $filesystem->read($path);
            // Intervention dreht gegen den Uhrzeigersinn; die Ausrichtung der Kamera (EXIF) wendet es beim Lesen an.
            $image   = $manager->read($original);
            $width   = $image->width();
            $height  = $image->height();
            $turned  = $image->rotate(-90 * $turns)->encodeByMediaType($media_file->mimeType(), quality: 90)->toString();
            $new     = self::turnedFilename($path, static fn (string $name): bool => $filesystem->fileExists($name));
            $filesystem->write($new, self::withExif($turned, $original));
        } catch (Throwable) {
            return $this->error(400, 'not-an-image');
        }

        $file_lines = explode("\n", $file_fact->gedcom());
        $file_lines[0] = '1 FILE ' . $new;
        $media->updateFact($file_fact->id(), implode("\n", $file_lines), true);

        foreach ($cropped as [$record, $link]) {
            $crop  = self::cropJson($link->gedcom()) ?? [];
            $lines = '';

            foreach (self::turnedCrop($crop, $width, $height, $turns) as $tag => $value) {
                $lines .= "\n3 " . $tag . ' ' . $value;
            }

            $gedcom = GedcomText::replaceSubrecords("\n" . $link->gedcom(), 2, 'CROP', "\n2 CROP" . $lines);
            $record->updateFact($link->id(), substr($gedcom, 1), true);
        }

        return $this->written($media, ['turnedCrops' => count($cropped), 'file' => $new]);
    }

    /**
     * Freier Dateiname fuer ein gedrehtes Bild: foto.jpg -> foto-turned.jpg, belegt -> foto-turned-2.jpg ...
     * Ein schon gedrehtes Bild bekommt keinen zweiten Zusatz (foto-turned.jpg -> foto-turned-2.jpg).
     *
     * @param callable(string):bool $exists
     */
    public static function turnedFilename(string $path, callable $exists): string
    {
        preg_match('/^(.*?)(?:-turned(?:-\d+)?)?(\.[^.\/]*)?$/s', $path, $parts);
        $stem      = $parts[1];
        $extension = $parts[2] ?? '';

        for ($n = 1; ; $n++) {
            $name = $stem . '-turned' . ($n === 1 ? '' : '-' . $n) . $extension;

            if (!$exists($name)) {
                return $name;
            }
        }
    }

    /**
     * Die EXIF-Daten (APP1) des urspruenglichen JPEG in das gedrehte uebernehmen - mit Ausrichtung 1 (aufrecht), sonst
     * drehten Betrachter das schon gedrehte Bild noch einmal; das Vorschaubild darin (IFD1) zeigt noch die alte Lage
     * und faellt weg. Andere Formate und Bilder ohne EXIF bleiben, wie sie sind.
     */
    public static function withExif(string $turned, string $original): string
    {
        $exif = self::jpegExif($original);

        if ($exif === null || !str_starts_with($turned, "\xFF\xD8")) {
            return $turned;
        }

        $tiff  = substr($exif, 10);
        $big   = str_starts_with($tiff, 'MM');
        $short = static fn (int $at): int => unpack($big ? 'n' : 'v', substr($tiff, $at, 2))[1];
        $long  = static fn (int $at): int => unpack($big ? 'N' : 'V', substr($tiff, $at, 4))[1];
        $ifd   = $long(4);
        $count = $short($ifd);

        for ($i = 0; $i < $count; $i++) {
            $entry = $ifd + 2 + 12 * $i;

            if ($short($entry) === 0x0112) {
                $tiff = substr_replace($tiff, pack($big ? 'n' : 'v', 1), $entry + 8, 2);
            }
        }

        $next = $ifd + 2 + 12 * $count;

        if (strlen($tiff) >= $next + 4) {
            $tiff = substr_replace($tiff, "\0\0\0\0", $next, 4);
        }

        $segment = "\xFF\xE1" . pack('n', strlen($tiff) + 8) . "Exif\0\0" . $tiff;

        // Ein EXIF, das der Treiber schon mitgeschrieben hat, wird ersetzt.
        $rest = self::jpegWithoutExif(substr($turned, 2));

        return "\xFF\xD8" . $segment . $rest;
    }

    /**
     * Das EXIF-Segment (APP1 "Exif") eines JPEG samt Kopf, oder null.
     */
    private static function jpegExif(string $jpeg): ?string
    {
        if (!str_starts_with($jpeg, "\xFF\xD8")) {
            return null;
        }

        for ($at = 2; $at + 4 <= strlen($jpeg) && $jpeg[$at] === "\xFF"; $at += 2 + $length) {
            $marker = ord($jpeg[$at + 1]);
            $length = unpack('n', substr($jpeg, $at + 2, 2))[1];

            if ($marker === 0xE1 && substr($jpeg, $at + 4, 6) === "Exif\0\0" && $length >= 16) {
                $tiff = substr($jpeg, $at + 10, $length - 8);

                return in_array(substr($tiff, 0, 2), ['II', 'MM'], true) ? substr($jpeg, $at, $length + 2) : null;
            }

            if ($marker === 0xDA) {
                break;
            }
        }

        return null;
    }

    /**
     * Die Segmente eines JPEG nach SOI ohne EXIF-Segmente.
     */
    private static function jpegWithoutExif(string $segments): string
    {
        $kept = '';

        for ($at = 0; $at + 4 <= strlen($segments) && $segments[$at] === "\xFF"; $at += 2 + $length) {
            $marker = ord($segments[$at + 1]);

            if ($marker === 0xDA) {
                break;
            }

            $length = unpack('n', substr($segments, $at + 2, 2))[1];

            if ($marker !== 0xE1 || substr($segments, $at + 4, 6) !== "Exif\0\0") {
                $kept .= substr($segments, $at, $length + 2);
            }
        }

        return $kept . substr($segments, $at);
    }

    /**
     * Ein Ausschnitt (Pixel) nach Drehen eines Bildes von $width x $height um $turns Vierteldrehungen im Uhrzeigersinn.
     * Fehlende Angaben wie GEDCOM 7: 0 bzw. bis zum Bildrand.
     *
     * @param array<string,int|null> $crop
     *
     * @return array{TOP:int,LEFT:int,HEIGHT:int,WIDTH:int}
     */
    public static function turnedCrop(array $crop, int $width, int $height, int $turns): array
    {
        $left = $crop['left'] ?? 0;
        $top  = $crop['top'] ?? 0;
        $w    = $crop['width'] ?? $width - $left;
        $h    = $crop['height'] ?? $height - $top;

        for ($i = 0; $i < $turns % 4; $i++) {
            // Eine Vierteldrehung: die linke Kante wird die obere, die Hoehe die Breite.
            [$left, $top, $w, $h] = [$height - $top - $h, $left, $h, $w];
            [$width, $height]     = [$height, $width];
        }

        return ['TOP' => $top, 'LEFT' => $left, 'HEIGHT' => $h, 'WIDTH' => $w];
    }

    /**
     * Ausschnitt eines Medienverweises setzen: ?xref=I123   Rumpf: { media: "M45", crop: {top, left, height, width} | null }
     * GEDCOM 7 "2 CROP" am Verweis (Pixel) - jede verknuepfte Person bekommt so ihren eigenen Ausschnitt desselben Bildes,
     * die Datei bleibt unveraendert. Ist das Medium noch nicht verknuepft, wird es mit dem Ausschnitt verknuepft;
     * crop null entfernt den Ausschnitt.
     */
    public function postMediaCropAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $record = Registry::gedcomRecordFactory()->make($this->xref($request), $tree);
        $denied = $this->denyEdit($record);

        if ($denied !== null) {
            return $denied;
        }

        $body       = $this->body($request);
        $media_xref = trim($this->str($body, 'media'), '@');
        $media      = Registry::mediaFactory()->make($media_xref, $tree);

        if ($media === null || !$media->canShow()) {
            return $this->error(404, 'media-not-found');
        }

        $crop = $body['crop'] ?? null;
        $lines = '';

        if ($crop !== null) {
            if (!is_array($crop)) {
                return $this->error(400, 'invalid-crop');
            }

            foreach (['top' => 'TOP', 'left' => 'LEFT', 'height' => 'HEIGHT', 'width' => 'WIDTH'] as $key => $tag) {
                $value = $crop[$key] ?? null;
                $least = $key === 'height' || $key === 'width' ? 1 : 0;

                if (!is_int($value) || $value < $least) {
                    return $this->error(400, 'invalid-crop');
                }

                $lines .= "\n3 " . $tag . ' ' . $value;
            }

            $lines = "\n2 CROP" . $lines;
        }

        $links = $this->mediaLinks($record, $media->xref());

        if ($links === []) {
            $record->createFact('1 OBJE @' . $media->xref() . '@' . $lines, true);

            return $this->written($record, ['media' => $media->xref()]);
        }

        if (!$links[0]->canEdit()) {
            return $this->error(403, 'fact-locked');
        }

        $gedcom = GedcomText::replaceSubrecords("\n" . $links[0]->gedcom(), 2, 'CROP', $lines);
        $record->updateFact($links[0]->id(), substr($gedcom, 1), true);

        return $this->written($record, ['media' => $media->xref()]);
    }

    /**
     * Hauptfoto festlegen: ?xref=I123   Rumpf: { media: "M45" }
     * webtrees zeigt als Hauptfoto das erste verknuepfte Bild - die Verknuepfung rueckt deshalb vor alle anderen.
     */
    public function postPrimaryMediaAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $record = Registry::gedcomRecordFactory()->make($this->xref($request), $tree);
        $denied = $this->denyEdit($record);

        if ($denied !== null) {
            return $denied;
        }

        $links = $this->mediaLinks($record, $this->str($this->body($request), 'media'));

        if ($links === []) {
            return $this->error(404, 'link-not-found');
        }

        $first = $record->facts(['OBJE'], false, Compat::hidden(), true)->first();

        // Ab Stufe 35 auch nach GEDCOM-L: "2 _PRIM Y" an diesem Verweis, an den anderen Verweisen faellt _PRIM weg -
        // so zeigen andere Programme dasselbe Hauptbild wie webtrees (das erste Bild).
        $prim = static function (Fact $fact, bool $hauptbild): string {
            $gedcom = GedcomText::replaceSubrecords("\n" . $fact->gedcom(), 2, '_PRIM', $hauptbild ? "\n2 _PRIM Y" : '');

            return substr($gedcom, 1);
        };
        $schon = $first === $links[0] && strtoupper(trim($links[0]->attribute('_PRIM'))) === 'Y'
            && $record->facts(['OBJE'], false, Compat::hidden(), true)->filter(static fn (Fact $f): bool => $f !== $links[0] && $f->attribute('_PRIM') !== '')->isEmpty();

        if ($schon) {
            return $this->written($record);
        }

        $lines = ['0 @' . $record->xref() . '@ ' . $record->tag()];

        foreach ($record->facts([], false, Compat::hidden(), true) as $fact) {
            if ($fact === $first) {
                $lines[] = $prim($links[0], true);
            }

            if ($fact !== $links[0]) {
                $lines[] = $fact->tag() === $record->tag() . ':OBJE' ? $prim($fact, false) : $fact->gedcom();
            }
        }

        $record->updateRecord(implode("\n", $lines), true);

        return $this->written($record);
    }

    /**
     * Ab Stufe 67: das Ereignis, an dem ein Medium haengen kann - jeder Fakt, den der Benutzer aendern darf, ausser den
     * Verknuepfungen des Datensatzes selbst (FAMS, CHIL, 1 OBJE ...), die keine Ereignisse sind.
     */
    private function mediaEvent(GedcomRecord $record, string $fact_id): Fact|ResponseInterface
    {
        $fact = $this->editableFact($record, $fact_id);

        if ($fact instanceof Fact && in_array($this->shortTag($fact->tag()), GedcomText::LINK_TAGS, true)) {
            return $this->error(400, 'invalid-fact');
        }

        return $fact;
    }

    /**
     * Die Bloecke "2 OBJE @M45@" eines Ereignisses (samt Unterzeilen), mit ihrem Index in headAndBlocks.
     *
     * @return array<int,string>
     */
    private function eventMediaBlocks(string $gedcom, string $media_xref): array
    {
        return array_filter(
            GedcomText::headAndBlocks($gedcom)[1],
            static fn (string $block): bool => $media_xref !== '' && preg_match('/^\n2 OBJE @' . preg_quote($media_xref, '/') . '@(\n|$)/', $block) === 1,
        );
    }

    /**
     * Ein Medium ans Ende eines Ereignisses haengen (2 OBJE @M45@). Liefert die neue Kennung des Ereignisses.
     */
    private function linkMediaToEvent(GedcomRecord $record, Fact $event, Media $media): string
    {
        $gedcom = $event->gedcom() . "\n2 OBJE @" . $media->xref() . '@';
        $record->updateFact($event->id(), $gedcom, true);

        return md5($gedcom);
    }

    /**
     * Die Verknuepfungen (1 OBJE @M45@) eines Datensatzes mit einem Medienobjekt, in der Reihenfolge des Datensatzes.
     *
     * @return list<Fact>
     */
    private function mediaLinks(GedcomRecord $record, string $media_xref): array
    {
        if ($media_xref === '') {
            return [];
        }

        return $record->facts(['OBJE'], false, Compat::hidden(), true)
            ->filter(static fn (Fact $fact): bool => $fact->value() === '@' . $media_xref . '@')
            ->values()
            ->all();
    }

    /**
     * GEDCOM eines Ereignisses aus dem Rumpf ({tag, value?, date?, place?, note?} oder {gedcom}) - gebaut und geprueft.
     *
     * @param array<string,mixed> $body
     *
     * @return array{0:string,1:string|null} GEDCOM und Fehlercode (null = in Ordnung)
     */
    private function checkedFactGedcom(array $body, string $old): array
    {
        // Ein Wert der Form @X@ waere fuer GEDCOM ein Verweis auf einen Datensatz, kein Text.
        foreach (['value', 'place', 'note', 'type', 'cause', 'age'] as $key) {
            if (GedcomText::looksLikePointer($this->str($body, $key))) {
                return ['', 'invalid-value'];
            }
        }

        // Ab Stufe 46: nameParts - Objekt mit den Feldern aus NAME_PARTS, je Text oder null
        if (array_key_exists('nameParts', $body)) {
            if (!is_array($body['nameParts']) || array_is_list($body['nameParts']) && $body['nameParts'] !== []) {
                return ['', 'invalid-name'];
            }

            foreach ($body['nameParts'] as $field => $part) {
                if (!in_array($field, self::NAME_PARTS, true) || $part !== null && !is_string($part)) {
                    return ['', 'invalid-name'];
                }

                if (GedcomText::looksLikePointer((string) $part)) {
                    return ['', 'invalid-value'];
                }
            }
        }

        if ($this->str($body, 'gedcom') !== '') {
            $gedcom = trim(str_replace("\r", '', $this->str($body, 'gedcom')));
        } else {
            $gedcom = $this->buildFactGedcom($body, $old);
        }

        return [$gedcom, GedcomText::factGedcomProblem($gedcom)];
    }

    /**
     * Neues Ereignis bauen oder ein bestehendes gezielt aendern.
     *
     * @param array<string,mixed> $body
     */
    private function buildFactGedcom(array $body, string $old): string
    {
        // Ab Stufe 46: mit nameParts schreibt der Client die Teile eines Namens selbst; dann leitet der Server nichts
        // mehr aus dem Wert ab (GIVN, SURN, NSFX, Spitzname) - ein nicht gesendeter Teil bleibt, wie er ist.
        $has_parts = is_array($body['nameParts'] ?? null);
        if ($old === '') {
            $tag    = strtoupper(GedcomText::line($this->str($body, 'tag')));
            $value  = GedcomText::multiline($this->str($body, 'value'), 2);
            $gedcom = '1 ' . $tag . ($value === '' ? '' : ' ' . $value);
        } else {
            [$gedcom] = explode("\n", $old, 2);
            $tag      = preg_match('/^1 (\S+)/', $gedcom, $match) === 1 ? $match[1] : '';
            $rest     = substr($old, strlen($gedcom));

            // Ab Stufe 65: andere Ereignisart (geprueft in postFactAction) - nur die erste Zeile aendert sich
            $new_tag = strtoupper(trim($this->str($body, 'tag')));
            if ($new_tag !== '' && $new_tag !== $tag && in_array($new_tag, array_merge(...self::TAG_SWITCH_GROUPS), true)) {
                $gedcom = '1 ' . $new_tag . substr($gedcom, strlen('1 ' . $tag));
                $tag    = $new_tag;
            }

            if (array_key_exists('value', $body)) {
                $value  = GedcomText::multiline($this->str($body, 'value'), 2);

                // Spitzname aus der Anzeige: Das Modul zeigt 2 NICK in Anfuehrungszeichen im Namen ("Johannes \"Jan\" de Vries",
                // siehe recordName). Hatte der gespeicherte Name keine Anfuehrungszeichen, ist ein solcher Teil der Spitzname -
                // er gehoert nach 2 NICK, nicht in den Namen (bis 1.28.0 landete er im Namen und in GIVN).
                if ($tag === 'NAME' && !$has_parts && !str_contains($gedcom, '"') && preg_match('/^([^\/]*?)\s*"([^"]*)"\s*([^\/]*)(\/.*)?$/s', $value, $nick_match) === 1) {
                    $nickname = trim($nick_match[2]);
                    $value    = trim(trim($nick_match[1]) . ' ' . trim($nick_match[3])) . (($nick_match[4] ?? '') === '' ? '' : ' ' . $nick_match[4]);
                    $value    = trim($value);
                    $nick_new = $nickname === '' ? null : $nickname;
                }

                $gedcom = '1 ' . $tag . ($value === '' ? '' : ' ' . $value);
                // Fortsetzungszeilen des alten Werts entfernen
                $rest = (string) preg_replace('/^(\n2 CONT ?.*)+/', '', $rest);

                // GIVN, SURN und NSFX stehen im Namen selbst und werden unten neu gesetzt. Spitzname und Praefixe
                // (NICK, NPFX, SPFX) lassen sich nicht aus dem Namen ableiten - sie bleiben, wie alles andere darunter.
                if ($tag === 'NAME' && !$has_parts) {
                    $rest = (string) preg_replace('/\n2 (GIVN|SURN|NSFX) .*/', '', $rest);
                }
            }

            $gedcom .= $rest;

            if (isset($nick_new)) {
                $gedcom = preg_match('/\n2 NICK .*/', $gedcom) === 1
                    ? (string) preg_replace_callback('/\n2 NICK .*/', static fn (): string => "\n2 NICK " . $nick_new, $gedcom, 1)
                    : $gedcom . "\n2 NICK " . $nick_new;
            }
        }

        if ($tag === 'NAME' && !$has_parts && array_key_exists('value', $body) && preg_match('#^([^/]*)/([^/]*)/(.*)$#s', preg_match('/^1 NAME (.*)/', $gedcom, $line) === 1 ? $line[1] : '', $match) === 1) {
            // GIVN nie mit einem Teil in Anfuehrungszeichen - der ist ein Spitzname, kein Vorname
            $given = trim((string) preg_replace('/\s*"[^"]*"\s*/', ' ', $match[1]));
            // Ein vorhandenes Praefix ("Dr.") steht vorn im Namen, gehoert aber nicht zu den Vornamen.
            if (preg_match('/\n2 NPFX (.+)/', $gedcom, $npfx) === 1 && str_starts_with($given, trim($npfx[1]) . ' ')) {
                $given = trim(substr($given, strlen(trim($npfx[1]))));
            }
            // Ebenso ein Vorsatz ("von", "de la") vor dem Familiennamen: SURN ohne ihn, wie GEDCOM es vorsieht
            $surname = trim($match[2]);
            if (preg_match('/\n2 SPFX (.+)/', $gedcom, $spfx) === 1 && str_starts_with($surname, trim($spfx[1]) . ' ')) {
                $surname = trim(substr($surname, strlen(trim($spfx[1]))));
            }
            // _RUFNAME bleibt bewusst stehen, auch wenn er nicht woertlich unter den Vornamen steht: eine korrigierte
            // Schreibweise ("Heinrich" -> "Hinrich") wuerde ihn sonst still loeschen (tests: GedcomL verliert nichts).
            $insert = ($given === '' ? '' : "\n2 GIVN " . $given) . ($surname === '' ? '' : "\n2 SURN " . $surname)
                . (trim($match[3]) === '' ? '' : "\n2 NSFX " . trim($match[3]));
            $gedcom = GedcomText::insertAfterFirstLine($gedcom, $insert);
        }

        // Namensteile (ab Stufe 46): gesendet = setzen (leer oder null entfernt die Zeile samt Unterzeilen), nicht gesendet = bleibt
        if ($tag === 'NAME' && $has_parts) {
            foreach (array_reverse(self::NAME_PARTS, true) as $gedcom_tag => $field) {
                if (!array_key_exists($field, $body['nameParts'])) {
                    continue;
                }

                $part = GedcomText::line((string) $body['nameParts'][$field]);

                if ($part === '') {
                    $gedcom = (string) preg_replace('/\n2 ' . $gedcom_tag . ' .*(\n[3-9] .*)*/', '', $gedcom);
                } elseif (preg_match('/\n2 ' . $gedcom_tag . ' .*/', $gedcom) === 1) {
                    $gedcom = (string) preg_replace_callback('/\n2 ' . $gedcom_tag . ' .*/', static fn (): string => "\n2 " . $gedcom_tag . ' ' . $part, $gedcom, 1);
                } else {
                    $gedcom = GedcomText::insertAfterFirstLine($gedcom, "\n2 " . $gedcom_tag . ' ' . $part);
                }
            }
        }

        if (array_key_exists('place', $body)) {
            $place   = GedcomText::line($this->str($body, 'place'));
            $current = preg_match('/\n2 PLAC (.*)/', $gedcom, $match) === 1 ? trim($match[1]) : '';

            // Unveraenderter Ort: Koordinaten (3 MAP ...) behalten.
            if ($place !== $current) {
                $gedcom = (string) preg_replace('/\n2 PLAC.*(\n[3-9] .*)*/', '', $gedcom);
                $gedcom = GedcomText::insertAfterFirstLine($gedcom, $place === '' ? '' : "\n2 PLAC " . $place);
            }
        }

        // Adresse (ab Stufe 33): "2 ADDR" mit Fortsetzungen ersetzen, leer entfernt sie samt Unterzeilen
        if (array_key_exists('address', $body)) {
            $address = GedcomText::multiline($this->str($body, 'address'), 3);
            $gedcom  = (string) preg_replace('/\n2 ADDR.*(\n[3-9] .*)*/', '', $gedcom);
            $gedcom  = GedcomText::insertAfterFirstLine($gedcom, $address === '' ? '' : "\n2 ADDR " . $address);
        }

        if (array_key_exists('date', $body)) {
            $date = GedcomText::date($this->str($body, 'date'));

            if ($date === '') {
                // Datum geloescht: samt seinen Unterzeilen (3 TIME ...), die ohne Datum nichts bedeuten
                $gedcom = (string) preg_replace('/\n2 DATE.*(\n[3-9] .*)*/', '', $gedcom);
            } elseif (preg_match('/\n2 DATE.*/', $gedcom) === 1) {
                // Nur die Zeile selbst ersetzen - Unterzeilen wie "3 TIME 10:30" bleiben (bis 1.27.0 gingen sie verloren)
                $gedcom = (string) preg_replace_callback('/\n2 DATE.*/', static fn (): string => "\n2 DATE " . $date, $gedcom, 1);
            } else {
                $gedcom = GedcomText::insertAfterFirstLine($gedcom, "\n2 DATE " . $date);
            }
        }

        // Art des Ereignisses (ab Stufe 20), bei der Heirat in webtrees' Form: CIVIL, RELIGIOUS, PARTNERS, COMMON LAW
        if (array_key_exists('type', $body)) {
            $type = GedcomText::line($this->str($body, 'type'));

            if ($tag === 'MARR') {
                $type = match (strtolower($type)) {
                    'civil' => 'CIVIL',
                    'religious', 'reli' => 'RELIGIOUS',
                    'partners', 'partnership' => 'PARTNERS',
                    'common law', 'common' => 'COMMON LAW',
                    default => $type,
                };
            }

            $gedcom = (string) preg_replace('/\n2 TYPE.*(\n[3-9] .*)*/', '', $gedcom);
            $gedcom = GedcomText::insertAfterFirstLine($gedcom, $type === '' ? '' : "\n2 TYPE " . $type);
        }

        // Ursache und Alter (ab Stufe 48): "2 CAUS" und "2 AGE" setzen, leer entfernt die Zeile samt Unterzeilen. Das
        // Alter in webtrees' Schreibweise (72y 3m, CHILD, STILLBORN).
        foreach (['cause' => 'CAUS', 'age' => 'AGE'] as $field => $sub) {
            if (!array_key_exists($field, $body)) {
                continue;
            }

            $text = GedcomText::line($this->str($body, $field));

            if ($sub === 'AGE' && $text !== '') {
                $text = Registry::elementFactory()->make('INDI:DEAT:AGE')->canonical($text);
            }

            if ($text === '') {
                $gedcom = (string) preg_replace('/\n2 ' . $sub . '( .*)?(\n[3-9] .*)*/', '', $gedcom);
            } elseif (preg_match('/\n2 ' . $sub . '( .*)?/', $gedcom) === 1) {
                $gedcom = (string) preg_replace_callback('/\n2 ' . $sub . '( .*)?/', static fn (): string => "\n2 " . $sub . ' ' . $text, $gedcom, 1);
            } else {
                $gedcom .= "\n2 " . $sub . ' ' . $text;
            }
        }

        if (array_key_exists('note', $body)) {
            $note   = GedcomText::multiline($this->str($body, 'note'), 3);
            // Nur die erste eingebettete Notiz ersetzen; Verweise auf Notiz-Datensaetze bleiben. Eine Patenliste
            // ("Paten: …", "Trauzeugen: …") ist keine gewoehnliche Notiz - die pflegt die Route Association (ab Stufe 20).
            $done = false;
            $gedcom   = (string) preg_replace_callback('/\n2 NOTE (?!@)([^\n]*)((?:\n3 CON[CT][^\n]*)*)/', function (array $m) use (&$done): string {
                if ($done || preg_match('/^(paten|taufpaten|gevattern|trauzeugen|zeugen):/iu', trim(GedcomText::withContinuations($m[1], $m[2], 2))) === 1) {
                    return $m[0];
                }
                $done = true;

                return '';
            }, $gedcom);
            $gedcom .= $note === '' ? '' : "\n2 NOTE " . $note;
        }

        // "1 BIRT" ohne alles waere leer - GEDCOM schreibt dafuer "1 BIRT Y".
        if ($this->emptyMeansYes($tag) && preg_match('/^1 ' . preg_quote($tag, '/') . '$/', $gedcom) === 1) {
            $gedcom .= ' Y';
        } elseif ($this->emptyMeansYes($tag)) {
            $gedcom = (string) preg_replace('/^(1 ' . preg_quote($tag, '/') . ') Y(?=\n)/', '$1', $gedcom);
        }

        return $gedcom;
    }

    /**
     * Ein Ereignis ohne Datum, Ort und Wert schreibt GEDCOM als "1 TAG Y". Fuer die Eintraege der festen Liste gilt,
     * was immer galt (EVENT_TAGS); alles Weitere (ab Stufe 48: Adoption, Testament, Ehevertrag ...) richtet sich danach,
     * ob webtrees es als Ereignis fuehrt. EVEN braucht eine Art und bekommt kein Y.
     */
    private function emptyMeansYes(string $tag): bool
    {
        if (in_array($tag, GedcomText::EVENT_TAGS, true)) {
            return true;
        }

        if ($tag === 'EVEN' || in_array($tag, self::ADDABLE_TAGS['INDI'], true) || in_array($tag, self::ADDABLE_TAGS['FAM'], true)) {
            return false;
        }

        return Registry::elementFactory()->make('INDI:' . $tag) instanceof AbstractEventElement
            || Registry::elementFactory()->make('FAM:' . $tag) instanceof AbstractEventElement;
    }

    /**
     * Das Kindschaftsverhaeltnis (2 PEDI) aus dem Rumpf: gross geschrieben, einer der Werte von webtrees oder leer.
     * null, wenn der Wert keiner davon ist.
     *
     * @param array<string,mixed> $body
     */
    private function pedigreeFromBody(array $body): string|null
    {
        $pedigree = strtoupper(trim($this->str($body, 'pedigree')));

        if ($pedigree === '') {
            return '';
        }

        return array_key_exists($pedigree, Registry::elementFactory()->make('INDI:FAMC:PEDI')->values()) ? $pedigree : null;
    }

    /**
     * Kindschaftsverhaeltnis eines Kindes zu einer Familie setzen: "2 PEDI" an seinem "1 FAMC @F@", leer entfernt es.
     * Alles andere an der Verknuepfung (Notiz, Quelle) bleibt. false, wenn die Verknuepfung nicht aenderbar ist.
     */
    private function setPedigree(Individual $child, Family $family, string $pedigree): bool
    {
        $link = $child->facts(['FAMC'], false, null, true)->first(static fn (Fact $fact): bool => trim($fact->value(), '@') === $family->xref());

        if (!$link instanceof Fact || !$link->canEdit()) {
            return false;
        }

        $gedcom = (string) preg_replace('/\n2 PEDI( .*)?(\n[3-9] .*)*/', '', $link->gedcom());
        [$first, $rest] = [...explode("\n", $gedcom, 2), ''];
        $gedcom = $first . ($pedigree === '' ? '' : "\n2 PEDI " . $pedigree) . ($rest === '' ? '' : "\n" . $rest);

        if ($gedcom !== $link->gedcom()) {
            $child->updateFact($link->id(), $gedcom, true);
        }

        return true;
    }

    /**
     * Fehlerantwort, wenn der Datensatz fehlt, nicht sichtbar oder fuer diesen Benutzer nicht aenderbar ist - sonst null.
     */
    private function denyEdit(GedcomRecord|null $record): ResponseInterface|null
    {
        $denied = $this->denyShow($record);

        if ($denied !== null) {
            return $denied;
        }

        if (!Auth::isEditor($record->tree()) || !$record->canEdit()) {
            return $this->error(403, 'not-editable');
        }

        return null;
    }

    /**
     * Das Ereignis mit dieser Kennung, wenn der Benutzer es aendern darf - sonst die Fehlerantwort
     * (fact-not-found; fact-locked bei RESN oder einer Datenschutzregel fuer dieses Ereignis).
     */
    private function editableFact(GedcomRecord $record, string $fact_id): Fact|ResponseInterface
    {
        foreach ($record->facts([], false, null, true) as $fact) {
            if ($fact->id() === $fact_id) {
                return $fact->canEdit() ? $fact : $this->error(403, 'fact-locked');
            }
        }

        return $this->error(404, 'fact-not-found');
    }

    /**
     * Merkliste aendern (ab Stufe 11, ab Stufe 30 in webtrees' Favoriten): Rumpf { xref, add: true|false, note?,
     * forTree? }. forTree setzt die Favoriten des Stammbaums (nur Verwalter). Antwort wie Bookmarks (beide Listen).
     */
    public function postBookmarksAction(ServerRequestInterface $request): ResponseInterface
    {
        if (!Auth::check()) {
            return $this->error(403, 'not-logged-in');
        }

        $tree     = Validator::attributes($request)->tree();
        $body     = $this->body($request);
        $xref     = $this->str($body, 'xref');
        $add      = (bool) ($body['add'] ?? true);
        $for_tree = ($body['forTree'] ?? false) === true;
        $note     = trim($this->str($body, 'note'));

        if ($for_tree && !Auth::isManager($tree)) {
            return $this->error(403, 'not-manager');
        }

        $individual = Registry::individualFactory()->make($xref, $tree);

        if (!$individual instanceof Individual || !$individual->canShow()) {
            return $this->error(404, 'not-found');
        }

        $this->bookmarksMigrate($tree);
        $query = DB::table('favorite')->where('gedcom_id', '=', $tree->id())->where('xref', '=', $xref);
        $for_tree ? $query->whereNull('user_id') : $query->where('user_id', '=', Auth::id());

        if ($add) {
            $vorhanden = $query->first();
            if ($vorhanden === null) {
                DB::table('favorite')->insert(['gedcom_id' => $tree->id(), 'user_id' => $for_tree ? null : Auth::id(), 'xref' => $xref, 'favorite_type' => 'INDI', 'note' => $note]);
            } elseif (isset($body['note'])) {
                $query->update(['note' => $note]);
            }
        } else {
            $query->delete();
        }

        return $this->getBookmarksAction($request);
    }

    /**
     * Startperson festlegen (ab Stufe 24): Rumpf { xref, forTree? }. Ohne forTree die eigene Standardperson des
     * Benutzers (wie unter "Mein Konto"; leere xref entfernt sie), mit forTree die des Stammbaums - nur Verwalter.
     */
    public function postStartPersonAction(ServerRequestInterface $request): ResponseInterface
    {
        if (!Auth::check()) {
            return $this->error(403, 'not-logged-in');
        }

        $tree    = Validator::attributes($request)->tree();
        $body    = $this->body($request);
        $xref    = $this->str($body, 'xref');
        $forTree = (bool) ($body['forTree'] ?? false);

        if ($forTree && !Auth::isManager($tree)) {
            return $this->error(403, 'not-manager');
        }

        if ($xref !== '') {
            $individual = Registry::individualFactory()->make($xref, $tree);

            if (!$individual instanceof Individual || !$individual->canShow()) {
                return $this->error(404, 'not-found');
            }
        } elseif ($forTree) {
            return $this->error(400, 'missing-xref');
        }

        if ($forTree) {
            $tree->setPreference('PEDIGREE_ROOT_ID', $xref);
        } else {
            $tree->setUserPreference(Auth::user(), UserInterface::PREF_TREE_DEFAULT_XREF, $xref);
        }

        $person = $tree->significantIndividual(Auth::user());

        return response([
            'ok'              => true,
            'startXref'       => $person->canShow() && Registry::individualFactory()->make($person->xref(), $tree) !== null ? $person->xref() : '',
            'defaultXref'     => $tree->getUserPreference(Auth::user(), UserInterface::PREF_TREE_DEFAULT_XREF),
            'treeDefaultXref' => $tree->getPreference('PEDIGREE_ROOT_ID'),
        ]);
    }

    /**
     * Eigenes Konto aendern (ab Stufe 25): Rumpf { realName } - der angezeigte Name (hoechstens 64 Zeichen), wie unter
     * "Mein Konto" im Browser. Benutzername, E-Mail und Passwort bleiben dem Browser vorbehalten.
     */
    public function postMyAccountAction(ServerRequestInterface $request): ResponseInterface
    {
        if (!Auth::check()) {
            return $this->error(403, 'not-logged-in');
        }

        // Zeilenumbrueche und andere Steuerzeichen werden zu Leerzeichen (das Browserfeld laesst sie auch nicht zu).
        $real_name = trim((string) preg_replace('/[\p{Cc}\p{Cf}]+/u', ' ', $this->str($this->body($request), 'realName')));

        if ($real_name === '') {
            return $this->error(400, 'missing-real-name');
        }

        if (mb_strlen($real_name) > self::REAL_NAME_MAX_LENGTH) {
            return $this->error(400, 'real-name-too-long');
        }

        Auth::user()->setRealName($real_name);

        return response(['ok' => true, 'realName' => Auth::user()->realName()]);
    }

    /**
     * @param array<string,mixed> $extra
     */
    private function written(GedcomRecord $record, array $extra = [], int $status = 200): ResponseInterface
    {
        $pending = $this->pendingChanges($record->tree())->where('xref', '=', $record->xref())->exists();

        return response(['ok' => true, 'xref' => $record->xref(), 'pending' => $pending] + $extra)->withStatus($status);
    }
}
