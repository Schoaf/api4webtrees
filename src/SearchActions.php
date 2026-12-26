<?php

declare(strict_types=1);

namespace Api4Webtrees;

use Fisharebest\Webtrees\Auth;
use Fisharebest\Webtrees\Family;
use Fisharebest\Webtrees\GedcomRecord;
use Fisharebest\Webtrees\Http\Exceptions\HttpServiceUnavailableException;
use Fisharebest\Webtrees\Http\RequestHandlers\SearchAdvancedPage;
use Fisharebest\Webtrees\I18N;
use Fisharebest\Webtrees\Individual;
use Fisharebest\Webtrees\Log;
use Fisharebest\Webtrees\Note;
use Fisharebest\Webtrees\Place;
use Fisharebest\Webtrees\Registry;
use Fisharebest\Webtrees\Repository;
use Fisharebest\Webtrees\Services\SearchService;
use Fisharebest\Webtrees\Source;
use Fisharebest\Webtrees\Tree;
use Fisharebest\Webtrees\Validator;
use Illuminate\Support\Collection;
use Psr\Http\Message\ResponseInterface;
use Psr\Http\Message\ServerRequestInterface;
use ReflectionClass;
use Throwable;

use function array_filter;
use function array_map;
use function array_values;
use function explode;
use function implode;
use function in_array;
use function is_array;
use function is_string;
use function mb_stripos;
use function preg_match;
use function preg_match_all;
use function preg_replace;
use function str_ends_with;
use function strtr;
use function trim;

use const PREG_SET_ORDER;

/**
 * Stufe 61 - die drei Suchen von webtrees: GET Search?mode=general|phonetic|advanced, dazu mode=fields fuer das Formular
 * der erweiterten Suche. Gesucht wird mit dem Suchdienst des Kerns (SearchService), im Baum der Route.
 *
 * Der Suchdienst findet einen Datensatz auch ueber Text, den der Benutzer nicht sehen darf. Wie schon bei
 * Individuals?scope=all wird darum bei der allgemeinen Suche gegen den sichtbaren Text nachgeprueft.
 *
 * Wie der Kern schreibt die Route Suchen von Besuchern ins Suchprotokoll.
 */
trait SearchActions
{
    private const int SEARCH_LIMIT = 1000;

    private const array SEARCH_KINDS = ['individuals', 'families', 'sources', 'repositories', 'notes', 'locations'];

    public function getSearchAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $params = $request->getQueryParams();
        $mode   = is_string($params['mode'] ?? null) ? $params['mode'] : 'general';

        try {
            $answer = match ($mode) {
                'general'  => $this->searchGeneral($tree, $params),
                'phonetic' => $this->searchPhonetic($tree, $params),
                'advanced' => $this->searchAdvanced($tree, $params),
                'fields'   => $this->searchFields(),
                default    => null,
            };
        } catch (HttpServiceUnavailableException) {
            return $this->error(400, 'too-many-results');
        }

        return $answer === null ? $this->error(400, 'invalid-value') : response(['mode' => $mode] + $answer);
    }

    /**
     * Allgemeine Suche: q, dazu in=individuals,families,sources,repositories,notes,locations (ohne Angabe wie im Kern
     * Personen und Familien).
     *
     * @param array<mixed> $params
     *
     * @return array<string,mixed>|null
     */
    private function searchGeneral(Tree $tree, array $params): array|null
    {
        $query = is_string($params['q'] ?? null) ? trim($params['q']) : '';
        $in    = is_string($params['in'] ?? null) ? array_values(array_filter(array_map(trim(...), explode(',', $params['in'])))) : [];

        foreach ($in as $kind) {
            if (!in_array($kind, self::SEARCH_KINDS, true)) {
                return null;
            }
        }

        if ($in === []) {
            $in = ['individuals', 'families'];
        }

        $words   = $this->searchTerms($query);
        $service = Registry::container()->get(SearchService::class);
        $found   = [];

        if ($words !== []) {
            if (Auth::id() === null) {
                Log::addSearchLog('General: ' . $query, [$tree]);
            }

            $normal  = array_map(I18N::language()->normalize(...), $words);
            $visible = fn (GedcomRecord $record): bool => $this->searchVisible($record, $normal);
            $by_name = static fn (GedcomRecord $a, GedcomRecord $b): int => [$a->sortName(), $a->xref()] <=> [$b->sortName(), $b->xref()];

            foreach ($in as $kind) {
                switch ($kind) {
                    case 'individuals':
                        $rows = $this->searchAllFacts($tree, $words);

                        if ($rows === null) {
                            throw new HttpServiceUnavailableException('too many results');
                        }

                        $found[$kind] = $rows;
                        break;

                    case 'families':
                        // wie im Kern: Treffer im Text der Familie und Treffer in den Namen der Partner
                        $in_text = $service->searchFamilies([$tree], $words)->filter($visible);
                        $in_name = $service->searchFamilyNames([$tree], $words)
                            ->filter(function (Family $family) use ($normal): bool {
                                $names = [];

                                foreach ([$family->husband(), $family->wife()] as $spouse) {
                                    if ($spouse instanceof Individual && $spouse->canShowName()) {
                                        foreach ($spouse->getAllNames() as $name) {
                                            $names[] = $this->plain($name['full'] ?? '');
                                        }
                                    }
                                }

                                return $this->searchContains(implode("\n", $names), $normal);
                            });

                        $found[$kind] = $in_text->merge($in_name)->unique(static fn (Family $family): string => $family->xref())->sort($by_name)->values();
                        break;

                    case 'sources':
                        $found[$kind] = $service->searchSources([$tree], $words)->filter($visible)->sort($by_name)->values();
                        break;

                    case 'repositories':
                        $found[$kind] = $service->searchRepositories([$tree], $words)->filter($visible)->sort($by_name)->values();
                        break;

                    case 'notes':
                        $found[$kind] = $service->searchNotes([$tree], $words)->filter($visible)->sort($by_name)->values();
                        break;

                    case 'locations':
                        $found[$kind] = $service->searchLocations([$tree], $words)->filter($visible)->sort($by_name)->values();
                        break;
                }
            }
        }

        $answer = ['query' => $query, 'in' => $in, 'more' => []];

        foreach ($in as $kind) {
            $rows                  = $found[$kind] ?? new Collection();
            $answer['more'][$kind] = $rows->count() > self::SEARCH_LIMIT;
            $answer[$kind]         = $rows->slice(0, self::SEARCH_LIMIT)->map($this->searchRecord(...))->values()->all();
        }

        return $answer;
    }

    /**
     * Phonetische Suche: firstname, lastname, place und soundex=Russell|DaitchM - wie die Seite des Kerns.
     *
     * @param array<mixed> $params
     *
     * @return array<string,mixed>|null
     */
    private function searchPhonetic(Tree $tree, array $params): array|null
    {
        $text      = static fn (string $key): string => is_string($params[$key] ?? null) ? trim($params[$key]) : '';
        $firstname = $text('firstname');
        $lastname  = $text('lastname');
        $place     = $text('place');
        $soundex   = $text('soundex') === '' ? 'Russell' : $text('soundex');

        if (!in_array($soundex, ['Russell', 'DaitchM'], true)) {
            return null;
        }

        $individuals = new Collection();

        if ($lastname !== '' || $firstname !== '' || $place !== '') {
            if (Auth::id() === null) {
                Log::addSearchLog('Phonetic: first=' . $firstname . ', last=' . $lastname . ', place=' . $place, [$tree]);
            }

            $individuals = Registry::container()->get(SearchService::class)
                ->searchIndividualsPhonetic($soundex, $lastname, $firstname, $place, [$tree]);
        }

        return ['soundex' => $soundex] + $this->searchIndividualList($individuals);
    }

    /**
     * Erweiterte Suche: fields[INDI:NAME:SURN]=..., modifiers[INDI:NAME:SURN]=EXACT|BEGINS|CONTAINS|SDX,
     * modifiers[INDI:BIRT:DATE]=0|1|2|5|10|20 (Jahre davor und danach) - wie die Seite des Kerns. Ein Ortsfeld nimmt
     * hier den Namen des Orts (der Kern die Nummer seiner Ortstabelle).
     *
     * @param array<mixed> $params
     *
     * @return array<string,mixed>|null
     */
    private function searchAdvanced(Tree $tree, array $params): array|null
    {
        $given     = is_array($params['fields'] ?? null) ? $params['fields'] : [];
        $given_mod = is_array($params['modifiers'] ?? null) ? $params['modifiers'] : [];
        $allowed   = $this->searchFieldNames();
        $fields    = [];
        $modifiers = [];
        $log       = [];

        foreach ($given as $name => $value) {
            if (!is_string($name) || !is_string($value) || !in_array($name, $allowed, true)) {
                return null;
            }

            $value = (string) preg_replace('/^\s+|\s+$/uD', '', $value);

            if ($value === '') {
                continue;
            }

            $log[] = $name . '=' . $value;

            if (str_ends_with($name, ':PLAC')) {
                // Der Kern vergleicht mit der Nummer des Orts; ein Ort, den der Baum nicht kennt, hat keine Treffer.
                $id = (new Place($value, $tree))->id();

                if ($id === 0) {
                    return $this->searchIndividualList(new Collection());
                }

                $value = (string) $id;
            }

            $fields[$name] = $value;
            $modifier      = $given_mod[$name] ?? null;

            if (str_ends_with($name, ':DATE')) {
                if ($modifier !== null && !in_array((string) $modifier, ['0', '1', '2', '5', '10', '20'], true)) {
                    return null;
                }

                $modifiers[$name] = (string) ($modifier ?? '0');
            } elseif (preg_match('/(GIVN|SURN)$/', $name) === 1) {
                if ($modifier !== null && !in_array($modifier, ['EXACT', 'BEGINS', 'CONTAINS', 'SDX', 'SDX_STD', 'SDX_DM'], true)) {
                    return null;
                }

                $modifiers[$name] = (string) ($modifier ?? 'EXACT');
            }
        }

        if ($fields === []) {
            return $this->searchIndividualList(new Collection());
        }

        if (Auth::id() === null) {
            Log::addSearchLog('Advanced: ' . implode(', ', $log), [$tree]);
        }

        return $this->searchIndividualList(
            Registry::container()->get(SearchService::class)->searchIndividualsAdvanced($tree, $fields, $modifiers)
        );
    }

    /**
     * Die Felder der erweiterten Suche mit Beschriftung, in der Reihenfolge des Kerns: erst die, die sein Formular von
     * sich aus zeigt (default), dann die uebrigen.
     *
     * @return array<string,mixed>
     */
    private function searchFields(): array
    {
        $fields = [];

        foreach ($this->searchFieldNames(true) as $name => $default) {
            $element  = Registry::elementFactory()->make(strtr($name, ['MOTHER:' => 'INDI:', 'FATHER:' => 'INDI:']));
            $fields[] = [
                'name'    => $name,
                'label'   => $this->plain($element->label()),
                'default' => $default,
                'kind'    => str_ends_with($name, ':DATE') ? 'date' : (str_ends_with($name, ':PLAC') ? 'place' : (preg_match('/(GIVN|SURN)$/', $name) === 1 ? 'name' : 'text')),
            ];
        }

        $option = fn (string $value, string $label): array => ['value' => $value, 'label' => $this->plain($label)];

        return [
            'fields'        => $fields,
            'nameModifiers' => [
                $option('EXACT', I18N::translate('Exact')),
                $option('BEGINS', I18N::translate('Begins with')),
                $option('CONTAINS', I18N::translate('Contains')),
                $option('SDX', I18N::translate('Sounds like')),
            ],
            'dateModifiers' => [
                $option('0', I18N::translate('Exact date')),
                ...array_map(static fn (int $years): array => $option((string) $years, I18N::plural('±%s year', '±%s years', $years, I18N::number($years))), [1, 2, 5, 10, 20]),
            ],
        ];
    }

    /**
     * Die Feldnamen der erweiterten Suche aus der Seite des Kerns (dort private Konstanten).
     *
     * @return array<int,string>|array<string,bool> mit $with_default: Name => steht im Formular des Kerns von sich aus
     */
    private function searchFieldNames(bool $with_default = false): array
    {
        try {
            $class   = new ReflectionClass(SearchAdvancedPage::class);
            $default = (array) $class->getConstant('DEFAULT_ADVANCED_FIELDS');
            $other   = (array) $class->getConstant('OTHER_ADVANCED_FIELDS');
        } catch (Throwable) {
            $default = [];
            $other   = [];
        }

        if (!$with_default) {
            return [...$default, ...$other];
        }

        $names = [];

        foreach ($default as $name) {
            $names[(string) $name] = true;
        }

        foreach ($other as $name) {
            $names[(string) $name] = false;
        }

        return $names;
    }

    /**
     * @param Collection<int,Individual> $individuals
     *
     * @return array<string,mixed>
     */
    private function searchIndividualList(Collection $individuals): array
    {
        $rows = $individuals
            ->filter(static fn (Individual $individual): bool => $individual->canShowName())
            ->sort(static fn (Individual $a, Individual $b): int => [$a->sortName(), $a->xref()] <=> [$b->sortName(), $b->xref()])
            ->values();

        return [
            'total'       => $rows->count(),
            'more'        => $rows->count() > self::SEARCH_LIMIT,
            'individuals' => $rows->slice(0, self::SEARCH_LIMIT)->map(fn (Individual $individual): array => $this->personSummary($individual))->values()->all(),
        ];
    }

    /**
     * Ein Treffer in der Form der jeweiligen Liste (Individuals, Families, Sources, Repositories, Notes).
     *
     * @return array<string,mixed>
     */
    private function searchRecord(GedcomRecord $record): array
    {
        if ($record instanceof Individual) {
            return $this->personSummary($record);
        }

        if ($record instanceof Family) {
            // die Partner nur mit Kennung und Name - die volle Kurzform je Treffer waere bei vielen Treffern Ballast
            $spouse = fn (Individual|null $person): array|null => $person instanceof Individual && $person->canShowName()
                ? ['xref' => $person->xref(), 'name' => $this->recordName($person)]
                : null;

            return [
                'xref'          => $record->xref(),
                'name'          => $this->recordName($record),
                'url'           => $record->url(),
                'husband'       => $spouse($record->husband()),
                'wife'          => $spouse($record->wife()),
                'marriage'      => $this->eventJson($record->getMarriageDate(), $record->getMarriagePlace()),
                'childrenCount' => $record->children()->count(),
            ];
        }

        if ($record instanceof Source) {
            return $this->sourceSummary($record);
        }

        if ($record instanceof Repository) {
            return ['xref' => $record->xref(), 'name' => $this->recordName($record), 'address' => GedcomText::firstValue($record->gedcom(), 1, 'ADDR'), 'canEdit' => $record->canEdit()];
        }

        if ($record instanceof Note) {
            return ['xref' => $record->xref(), 'title' => $this->recordName($record), 'canEdit' => $record->canEdit(), 'url' => $record->url()];
        }

        return ['xref' => $record->xref(), 'name' => $this->recordName($record), 'url' => $record->url()];
    }

    /**
     * Suchworte wie SearchGeneralPage::extractSearchTerms(): Worte in Anfuehrungszeichen bleiben zusammen.
     *
     * @return array<int,string>
     */
    private function searchTerms(string $query): array
    {
        $terms = [];

        preg_match_all('/"([^"]+)"/', $query, $matches, PREG_SET_ORDER);

        foreach ($matches as $match) {
            $terms[] = trim($match[1]);
            $query   = strtr($query, [$match[0] => '']);
        }

        $query = (string) preg_replace('/\p{Han}/u', '$0 ', $query);

        preg_match_all('/[\S]+/', $query, $matches, PREG_SET_ORDER);

        foreach ($matches as $match) {
            $terms[] = $match[0];
        }

        return array_values(array_filter($terms, static fn (string $term): bool => $term !== ''));
    }

    /**
     * Steht jedes Suchwort in dem, was der Benutzer vom Datensatz sehen darf?
     *
     * @param array<int,string> $words schon normalisiert
     */
    private function searchVisible(GedcomRecord $record, array $words): bool
    {
        return $record->canShow() && $this->searchContains($record->privatizeGedcom(Auth::accessLevel($record->tree())), $words);
    }

    /**
     * @param array<int,string> $words schon normalisiert
     */
    private function searchContains(string $text, array $words): bool
    {
        $text = I18N::language()->normalize($text);

        foreach ($words as $word) {
            if (mb_stripos($text, $word) === false) {
                return false;
            }
        }

        return true;
    }
}
