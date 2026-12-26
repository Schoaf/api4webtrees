<?php

declare(strict_types=1);

namespace Api4Webtrees;

use Fisharebest\Webtrees\Auth;
use Fisharebest\Webtrees\Date;
use Fisharebest\Webtrees\DB;
use Fisharebest\Webtrees\Elements\UnknownElement;
use Fisharebest\Webtrees\Family;
use Fisharebest\Webtrees\Gedcom;
use Fisharebest\Webtrees\GedcomRecord;
use Fisharebest\Webtrees\Individual;
use Fisharebest\Webtrees\Registry;
use Fisharebest\Webtrees\StatisticsData;
use Fisharebest\Webtrees\StatisticsFormat;
use Fisharebest\Webtrees\Tree;
use Illuminate\Database\Query\Expression;
use Illuminate\Database\Query\JoinClause;

use function abs;
use function array_map;
use function array_values;
use function ksort;
use function round;

/**
 * Stufe 61 - Statistik, zweiter Schritt: die uebrigen Zahlen der Seite "Statistik" von webtrees, in den drei Teilen, in
 * denen der Kern sie nachlaedt (Reiter "Personen", "Familien", "Sonstiges"): GET Statistics?part=individuals|families|other.
 *
 * Wo die Zaehlklasse des Kerns (StatisticsData) die Zahlen als Daten liefert, kommen sie von dort. Wo sie nur fertiges
 * HTML liefert (erstes/letztes Ereignis, juengste/aelteste Braut ...), steht hier dieselbe
 * Abfrage noch einmal, weil die Antwort die Kennung des Datensatzes braucht - die Tests vergleichen sie mit dem Kern.
 *
 * Datenschutz wie auf der Seite des Kerns: gezaehlt wird der ganze Baum; ein Datensatz, den der Benutzer nicht sehen
 * darf, wird nicht genannt (null), eine Person nur in der Kurzform, die ihre Daten selbst verbirgt. Die aeltesten
 * Lebenden gibt es wie im Kern erst ab Mitglied.
 *
 * Nicht enthalten: Dauer der Ehen, Altersunterschied der Ehepartner, Familien mit den meisten Enkeln (der Kern liefert
 * sie nur als HTML aus langen Abfragen) sowie Alter der Eltern bei der Geburt und groesster Altersabstand zwischen
 * Geschwistern - deren Abfragen brauchen bei 10.000 Personen ueber 100 Sekunden (gemessen 11.12.2026, SQLite; auch der
 * Reiter "Familien" des Kerns bricht dort ab).
 */
trait StatisticsActions
{
    private const int STATISTICS_LIMIT = 10;

    /**
     * @return array<string,mixed>
     */
    private function statisticsIndividuals(Tree $tree, StatisticsData $data): array
    {
        $format = new StatisticsFormat();

        $average = [];

        foreach (['all' => 'ALL', 'males' => 'M', 'females' => 'F'] as $key => $sex) {
            $days          = $data->averageLifespanDays(Compat::sexOrAll($sex));
            $average[$key] = ['days' => $days, 'years' => (int) ($days / 365.25), 'age' => $this->plain($format->age($days))];
        }

        // wie Statistics::statsAge(): je Jahrhundert des Todes das mittlere Alter der Maenner und Frauen und deren Mittel
        $by_century = [];

        foreach ($data->statsAge() as $row) {
            $by_century[$row->century][$row->sex] = $row->age;
        }

        $lifespan_by_century = [];

        foreach ($by_century as $century => $values) {
            $male   = (float) ($values['M'] ?? 0);
            $female = (float) ($values['F'] ?? 0);

            $lifespan_by_century[] = [
                'century' => (int) $century,
                'label'   => $this->plain($format->century((int) $century)),
                'males'   => round($male, 1),
                'females' => round($female, 1),
                'average' => round(($male + $female) / 2.0, 1),
            ];
        }

        $oldest = fn (string $sex): array => $data->topTenOldestQuery(Compat::sexOrAll($sex), self::STATISTICS_LIMIT)
            ->map(fn (object $row): array => [
                'person' => $this->personSummary($row->individual),
                'days'   => (int) $row->days,
                'age'    => $this->plain($format->age((int) $row->days)),
            ])
            ->values()
            ->all();

        $oldest_living = null;

        if (Auth::isMember($tree)) {
            $today  = Registry::timestampFactory()->now()->julianDay();
            $living = fn (string $sex): array => $data->topTenOldestAliveQuery(Compat::sexOrAll($sex), self::STATISTICS_LIMIT)
                ->map(function (Individual $individual) use ($today, $format): array {
                    $days = $today - $individual->getBirthDate()->minimumJulianDay();

                    return ['person' => $this->personSummary($individual), 'days' => $days, 'age' => $this->plain($format->age($days))];
                })
                ->values()
                ->all();

            $oldest_living = ['males' => $living('M'), 'females' => $living('F')];
        }

        $given = static function (string $sex) use ($data): array {
            $names = [];

            foreach ($data->commonGivenNames(Compat::sexOrAll($sex), 1, self::STATISTICS_LIMIT) as $name => $count) {
                $names[] = ['name' => (string) $name, 'count' => (int) $count];
            }

            return $names;
        };

        return [
            'events' => [
                'firstBirth' => $this->statisticsFirstEvent($tree, ['BIRT'], true),
                'lastBirth'  => $this->statisticsFirstEvent($tree, ['BIRT'], false),
                'firstDeath' => $this->statisticsFirstEvent($tree, ['DEAT'], true),
                'lastDeath'  => $this->statisticsFirstEvent($tree, ['DEAT'], false),
            ],
            'lifespan' => [
                'average'   => $average,
                'byCentury' => $lifespan_by_century,
            ],
            'oldest'       => ['males' => $oldest('M'), 'females' => $oldest('F')],
            'oldestLiving' => $oldest_living,
            'names'        => [
                'surnames'    => $data->countSurnames([]),
                'givenNames'  => $data->countGivenNames([]),
                'commonGiven' => ['all' => $given('ALL'), 'males' => $given('M'), 'females' => $given('F')],
            ],
        ];
    }

    /**
     * @return array<string,mixed>
     */
    private function statisticsFamilies(Tree $tree, StatisticsData $data): array
    {
        $format = new StatisticsFormat();

        // wie Statistics::statsChildren(): mittlere Kinderzahl je Jahrhundert der Heirat
        $children_by_century = DB::table('families')
            ->selectRaw('AVG(f_numchil) AS total')
            ->selectRaw('ROUND((d_year + 49) / 100, 0) AS century')
            ->join('dates', static function (JoinClause $join): void {
                $join->on('d_file', '=', 'f_file')->on('d_gid', '=', 'f_id');
            })
            ->where('f_file', '=', $tree->id())
            ->where('d_julianday1', '<>', 0)
            ->where('d_fact', '=', 'MARR')
            ->whereIn('d_type', ['@#DGREGORIAN@', '@#DJULIAN@'])
            ->groupBy(['century'])
            ->orderBy('century')
            ->get()
            ->map(fn (object $row): array => [
                'century' => (int) $row->century,
                'label'   => $this->plain($format->century((int) $row->century)),
                'average' => round((float) $row->total, 2),
            ])
            ->all();

        $distribution = [];

        foreach ($data->statsChildrenQuery(0, 0) as $row) {
            $distribution[$row->f_numchil] = ['children' => $row->f_numchil, 'families' => $row->total];
        }

        ksort($distribution);

        $largest = [];

        foreach ($data->familiesWithTheMostChildren(self::STATISTICS_LIMIT) as $row) {
            if ($row->family instanceof Family && $row->family->canShow()) {
                $largest[] = ['family' => $this->statisticsFamily($row->family), 'children' => (int) $row->children];
            }
        }

        return [
            'events' => [
                'firstMarriage'     => $this->statisticsFirstEvent($tree, ['MARR'], true),
                'lastMarriage'      => $this->statisticsFirstEvent($tree, ['MARR'], false),
                'firstDivorce'      => $this->statisticsFirstEvent($tree, ['DIV'], true),
                'lastDivorce'       => $this->statisticsFirstEvent($tree, ['DIV'], false),
                'divorcesByCentury' => $this->eventsByCentury($tree, $data, 'DIV'),
            ],
            'marriageAge' => [
                'youngestMale'   => $this->statisticsMarriageAge($tree, 'M', 'ASC'),
                'youngestFemale' => $this->statisticsMarriageAge($tree, 'F', 'ASC'),
                'oldestMale'     => $this->statisticsMarriageAge($tree, 'M', 'DESC'),
                'oldestFemale'   => $this->statisticsMarriageAge($tree, 'F', 'DESC'),
                'byCentury'      => $this->statisticsMarriageAgeByCentury($tree),
            ],
            'children' => [
                'byCentury'       => $children_by_century,
                'distribution'    => array_values($distribution),
                'largestFamilies' => $largest,
            ],
        ];
    }

    /**
     * @return array<string,mixed>
     */
    private function statisticsOther(Tree $tree, StatisticsData $data): array
    {
        $places = fn (array $rows): array => array_map(fn (array $row): array => [
            'name'  => $row['place']->gedcomName(),
            'short' => $this->plain($row['place']->shortName()),
            'count' => (int) $row['count'],
        ], $rows);

        return [
            'events' => [
                // wie Statistics::totalEvents(): alle datierten Eintraege ausser der letzten Aenderung
                'total' => $data->countOtherEvents(['CHAN']),
                'first' => $this->statisticsFirstEvent($tree, [], true),
                'last'  => $this->statisticsFirstEvent($tree, [], false),
            ],
            'mediaByType' => array_map(
                fn (array $row): array => ['label' => $this->plain((string) $row[0]), 'count' => (int) $row[1]],
                $data->countMediaByType()
            ),
            'withSources' => [
                'individuals' => $data->countIndividualsWithSources(),
                'families'    => $data->countFamiliesWithSources(),
            ],
            'places' => [
                'births'    => $places($data->countPlacesForIndividuals('BIRT', self::STATISTICS_LIMIT)),
                'deaths'    => $places($data->countPlacesForIndividuals('DEAT', self::STATISTICS_LIMIT)),
                'marriages' => $places($data->countPlacesForFamilies('MARR', self::STATISTICS_LIMIT)),
                'countries' => $places($data->countCountries(self::STATISTICS_LIMIT)),
            ],
        ];
    }

    /**
     * Das frueheste oder spaeteste Ereignis - die Abfrage von StatisticsData::firstEvent() (dort privat; oeffentlich gibt
     * es nur HTML). Ohne $events wie im Kern: Geburt, Tod, Heirat, Scheidung samt ihren Ersatzereignissen.
     *
     * @param array<string> $events
     *
     * @return array<string,mixed>|null
     */
    private function statisticsFirstEvent(Tree $tree, array $events, bool $ascending): array|null
    {
        if ($events === []) {
            $events = [...Gedcom::BIRTH_EVENTS, ...Gedcom::DEATH_EVENTS, ...Gedcom::MARRIAGE_EVENTS, ...Gedcom::DIVORCE_EVENTS];
        }

        $row = DB::table('dates')
            ->select(['d_gid AS id', 'd_year AS year', 'd_fact AS fact', 'd_type AS type'])
            ->where('d_file', '=', $tree->id())
            ->whereIn('d_fact', $events)
            ->where('d_julianday1', '<>', 0)
            ->orderBy('d_julianday1', $ascending ? 'ASC' : 'DESC')
            ->limit(1)
            ->first();

        if ($row === null) {
            return null;
        }

        $year = (int) $row->year;
        $date = new Date($row->type . ' ' . abs($year) . ($year < 0 ? ' B.C.' : ''));

        $label = (string) $row->fact;

        foreach ([Individual::RECORD_TYPE, Family::RECORD_TYPE] as $record_type) {
            $element = Registry::elementFactory()->make($record_type . ':' . $row->fact);

            if (!$element instanceof UnknownElement) {
                $label = $element->label();
                break;
            }
        }

        $record = Registry::gedcomRecordFactory()->make((string) $row->id, $tree);
        $shown  = $record instanceof GedcomRecord && $record->canShow();

        return [
            'year'   => $year,
            'date'   => $this->plain($date->display()),
            'tag'    => (string) $row->fact,
            'label'  => $this->plain($label),
            'person' => $shown && $record instanceof Individual ? $this->personSummary($record) : null,
            'family' => $shown && $record instanceof Family ? $this->statisticsFamily($record) : null,
        ];
    }

    /**
     * Juengster/aeltester Braeutigam, juengste/aelteste Braut - die Abfrage von StatisticsData::marriageQuery().
     *
     * @return array<string,mixed>|null
     */
    private function statisticsMarriageAge(Tree $tree, string $sex, string $direction): array|null
    {
        $sex_field = $sex === 'F' ? 'f_wife' : 'f_husb';

        $row = DB::table('families')
            ->join('dates AS married', static function (JoinClause $join): void {
                $join
                    ->on('married.d_file', '=', 'f_file')
                    ->on('married.d_gid', '=', 'f_id')
                    ->where('married.d_fact', '=', 'MARR');
            })
            ->join('individuals', static function (JoinClause $join) use ($sex, $sex_field): void {
                $join
                    ->on('i_file', '=', 'f_file')
                    ->on('i_id', '=', $sex_field)
                    ->where('i_sex', '=', $sex);
            })
            ->join('dates AS birth', static function (JoinClause $join): void {
                $join
                    ->on('birth.d_file', '=', 'i_file')
                    ->on('birth.d_gid', '=', 'i_id')
                    ->where('birth.d_fact', '=', 'BIRT')
                    ->where('birth.d_julianday1', '<>', 0);
            })
            ->where('f_file', '=', $tree->id())
            ->where('married.d_julianday2', '>', new Expression(DB::prefix('birth.d_julianday1')))
            ->orderBy(new Expression(DB::prefix('married.d_julianday2') . ' - ' . DB::prefix('birth.d_julianday1')), $direction)
            ->select(['f_id AS famid', new Expression(DB::prefix('married.d_julianday2') . ' - ' . DB::prefix('birth.d_julianday1') . ' AS age'), 'i_id'])
            ->take(1)
            ->first();

        if ($row === null) {
            return null;
        }

        $family = Registry::familyFactory()->make((string) $row->famid, $tree);
        $person = Registry::individualFactory()->make((string) $row->i_id, $tree);
        $shown  = $family instanceof Family && $family->canShow();

        return [
            'days'   => (int) $row->age,
            'years'  => (int) ((int) $row->age / 365.25),
            'age'    => $this->plain((new StatisticsFormat())->age((int) $row->age)),
            'person' => $shown && $person instanceof Individual ? $this->personSummary($person) : null,
            'family' => $shown ? $this->statisticsFamily($family) : null,
        ];
    }

    /**
     * Mittleres Heiratsalter je Jahrhundert - die beiden Abfragen von Statistics::statsMarrAge() (dort fuer das Diagramm).
     *
     * @return array<int,array<string,mixed>>
     */
    private function statisticsMarriageAgeByCentury(Tree $tree): array
    {
        $format = new StatisticsFormat();
        $out    = [];

        foreach (['M' => 'fam.f_husb', 'F' => 'fam.f_wife'] as $sex => $column) {
            $rows = DB::table('dates AS married')
                ->select([
                    new Expression('AVG(' . DB::prefix('married.d_julianday2') . ' - ' . DB::prefix('birth.d_julianday1') . ' - 182.5) / 365.25 AS age'),
                    new Expression('ROUND((' . DB::prefix('married.d_year') . ' + 49) / 100, 0) AS century'),
                ])
                ->join('families AS fam', static function (JoinClause $join): void {
                    $join->on('fam.f_id', '=', 'married.d_gid')->on('fam.f_file', '=', 'married.d_file');
                })
                ->join('dates AS birth', static function (JoinClause $join) use ($column): void {
                    $join->on('birth.d_gid', '=', $column)->on('birth.d_file', '=', 'fam.f_file');
                })
                ->whereIn('married.d_type', ['@#DGREGORIAN@', '@#DJULIAN@'])
                ->where('married.d_file', '=', $tree->id())
                ->where('married.d_fact', '=', 'MARR')
                ->where('married.d_julianday1', '>', new Expression(DB::prefix('birth.d_julianday1')))
                ->whereIn('birth.d_type', ['@#DGREGORIAN@', '@#DJULIAN@'])
                ->where('birth.d_fact', '=', 'BIRT')
                ->where('birth.d_julianday1', '<>', 0)
                ->groupBy(['century'])
                ->get();

            foreach ($rows as $row) {
                $out[(int) $row->century][$sex] = (float) $row->age;
            }
        }

        ksort($out);

        $list = [];

        foreach ($out as $century => $values) {
            $male   = $values['M'] ?? 0.0;
            $female = $values['F'] ?? 0.0;

            $list[] = [
                'century' => $century,
                'label'   => $this->plain($format->century($century)),
                'males'   => round($male, 1),
                'females' => round($female, 1),
                'average' => round(($male + $female) / 2.0, 1),
            ];
        }

        return $list;
    }

    /**
     * Eine Familie in Kurzform, wie in der Liste Families.
     *
     * @return array<string,mixed>
     */
    private function statisticsFamily(Family $family): array
    {
        $husband = $family->husband();
        $wife    = $family->wife();

        return [
            'xref'    => $family->xref(),
            'name'    => $this->recordName($family),
            'url'     => $family->url(),
            'husband' => $husband instanceof Individual ? $this->personSummary($husband) : null,
            'wife'    => $wife instanceof Individual ? $this->personSummary($wife) : null,
        ];
    }
}
