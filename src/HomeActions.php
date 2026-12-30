<?php

declare(strict_types=1);

namespace Api4Webtrees;

use Fisharebest\Webtrees\Auth;
use Fisharebest\Webtrees\DB;
use Fisharebest\Webtrees\Family;
use Fisharebest\Webtrees\GedcomRecord;
use Fisharebest\Webtrees\I18N;
use Fisharebest\Webtrees\Individual;
use Fisharebest\Webtrees\Module\FrequentlyAskedQuestionsModule;
use Fisharebest\Webtrees\Module\FamilyTreeNewsModule;
use Fisharebest\Webtrees\Module\HtmlBlockModule;
use Fisharebest\Webtrees\Module\ModuleBlockInterface;
use Fisharebest\Webtrees\Module\ModuleMenuInterface;
use Fisharebest\Webtrees\Module\RecentChangesModule;
use Fisharebest\Webtrees\Registry;
use Fisharebest\Webtrees\Services\HomePageService;
use Fisharebest\Webtrees\Services\ModuleService;
use Fisharebest\Webtrees\Services\UserService;
use Fisharebest\Webtrees\Statistics;
use Fisharebest\Webtrees\Tree;
use Fisharebest\Webtrees\Validator;
use Illuminate\Database\Query\Builder;
use Illuminate\Database\Query\Expression;
use Illuminate\Database\Query\JoinClause;
use Psr\Http\Message\ResponseInterface;
use Psr\Http\Message\ServerRequestInterface;

use function array_slice;
use function count;
use function explode;
use function in_array;
use function strip_tags;
use function usort;

/**
 * Stufe 61 - was der Verwalter auf die Startseite des Baums geschrieben hat: die Neuigkeiten (Block "Neuigkeiten") und
 * die HTML-Bloecke. Nur Bloecke, die auf der Startseite dieses Baums stehen und die webtrees dem Benutzer zeigt
 * (HomePageService::treeBlocks), in der Reihenfolge der Seite. Die Texte sind HTML, wie der Verwalter sie geschrieben hat.
 * Stufe 62: dazu der Block "Letzte Aenderungen" (recentChanges) mit seinen Einstellungen und die Seite "FAQ" (Faq).
 */
trait HomeActions
{
    /** Hoechstzahl der letzten Aenderungen in einer Antwort; darueber meldet `more` den Rest. */
    private const int RECENT_CHANGES_LIMIT = 500;

    public function getHomeAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree    = Validator::attributes($request)->tree();
        $service = Registry::container()->get(HomePageService::class);
        $news    = null;
        $recent  = null;
        $blocks  = [];

        // Seine Bloecke bekommt ein Baum erst, wenn seine Startseite zum ersten Mal geoeffnet wird - bis dahin gelten
        // die Vorgaben (gedcom_id -1, sonst die des Kerns). Die API legt bei einer Abfrage nichts an und liest sie nur.
        $owner = DB::table('block')->where('gedcom_id', '=', $tree->id())->exists() ? $tree->id() : -1;
        $available = $service->availableTreeBlocks($tree, Auth::user());

        foreach ([ModuleBlockInterface::MAIN_BLOCKS, ModuleBlockInterface::SIDE_BLOCKS] as $location) {
            $rows = DB::table('block')
                ->where('gedcom_id', '=', $owner)
                ->where('location', '=', $location)
                ->orderBy('block_order')
                ->pluck('module_name', 'block_id')
                ->all();

            if ($rows === [] && $owner === -1 && !DB::table('block')->where('gedcom_id', '=', -1)->exists()) {
                foreach (ModuleBlockInterface::DEFAULT_TREE_PAGE_BLOCKS[$location] as $class) {
                    $default = $available->first(static fn ($module): bool => $module instanceof $class);

                    if ($default !== null) {
                        $rows[] = $default->name();
                    }
                }
            }

            foreach ($rows as $block_id => $module_name) {
                $module = $available->get($module_name);

                if ($module instanceof FamilyTreeNewsModule && $news === null) {
                    // wie der Block: alle Neuigkeiten des Baums, die neueste zuerst
                    $news = DB::table('news')
                        ->where('gedcom_id', '=', $tree->id())
                        ->orderByDesc('updated')
                        ->get()
                        ->map(static fn (object $row): array => [
                            'id'      => (int) $row->news_id,
                            'subject' => (string) $row->subject,
                            'body'    => (string) $row->body,
                            'updated' => Registry::timestampFactory()->fromString((string) $row->updated)->format('c'),
                        ])
                        ->all();
                }

                if ($module instanceof RecentChangesModule && $recent === null) {
                    $recent = $this->recentChangesJson($tree, (int) $block_id);
                }

                if ($module instanceof HtmlBlockModule) {
                    $settings  = DB::table('block_setting')->where('block_id', '=', (int) $block_id)->pluck('setting_value', 'setting_name');
                    $languages = (string) ($settings['languages'] ?? '');

                    // Nur in den Sprachen, fuer die der Block gedacht ist
                    if ($languages !== '' && !in_array(I18N::languageTag(), explode(',', $languages), true)) {
                        continue;
                    }

                    // Eingebettete Zahlen (#totalIndividuals# ...) setzt der Kern ein
                    $statistics = Registry::container()->get(Statistics::class);

                    $blocks[] = [
                        'id'       => (int) $block_id,
                        'location' => $location,
                        'title'    => strip_tags($statistics->embedTags((string) ($settings['title'] ?? ''))),
                        'html'     => $statistics->embedTags((string) ($settings['html'] ?? '')),
                    ];
                }
            }
        }

        return response(['news' => $news, 'htmlBlocks' => $blocks, 'recentChanges' => $recent]);
    }

    /**
     * Der Block "Letzte Aenderungen" mit seinen Einstellungen (Tage, Quelle, Reihenfolge, Benutzer und Datum zeigen) -
     * die beiden Abfragen des Kerns (RecentChangesModule, dort privat): aus dem Aenderungsprotokoll jeder Datensatz
     * einmal, oder aus den CHAN-Angaben der Personen und Familien. Nur Datensaetze, die der Benutzer sehen darf.
     *
     * @return array<string,mixed>
     */
    private function recentChangesJson(Tree $tree, int $block_id): array
    {
        $settings  = DB::table('block_setting')->where('block_id', '=', $block_id)->pluck('setting_value', 'setting_name');
        $days      = (int) ($settings['days'] ?? '7');
        $source    = (string) ($settings['source'] ?? 'database');
        $sort      = (string) ($settings['sortStyle'] ?? 'date_desc');
        $show_user = (bool) ($settings['show_user'] ?? '1');
        $show_date = (bool) ($settings['show_date'] ?? '1');
        $users     = Registry::container()->get(UserService::class);
        $since     = Registry::timestampFactory()->now()->subtractDays($days);
        $rows      = [];

        if ($source === 'database') {
            $latest = DB::table('change')
                ->where('gedcom_id', '=', $tree->id())
                ->where('status', '=', 'accepted')
                ->where('new_gedcom', '<>', '')
                ->where('change_time', '>', $since->toDateTimeString())
                ->groupBy(['xref'])
                ->select([new Expression('MAX(change_id) AS recent_change_id')]);

            foreach (DB::table('change')->joinSub($latest, 'recent', 'recent_change_id', '=', 'change_id')->select(['change.*'])->get() as $row) {
                $record = Registry::gedcomRecordFactory()->make($row->xref, $tree, $row->new_gedcom);

                if ($record instanceof GedcomRecord && $record->canShow()) {
                    $rows[] = [$record, Registry::timestampFactory()->fromString($row->change_time), $users->find((int) $row->user_id)?->userName() ?? ''];
                }
            }
        } else {
            $changed = static fn (string $table, string $file, string $id): Builder => DB::table('dates')
                ->where('d_file', '=', $tree->id())
                ->where('d_julianday1', '>=', $since->julianDay())
                ->where('d_fact', '=', 'CHAN')
                ->join($table, static function (JoinClause $join) use ($file, $id): void {
                    $join->on('d_file', '=', $file)->on('d_gid', '=', $id);
                })
                ->select([$table . '.*']);

            $records = $changed('individuals', 'i_file', 'i_id')->get()->map(Registry::individualFactory()->mapper($tree))->filter(Individual::accessFilter())
                ->merge($changed('families', 'f_file', 'f_id')->get()->map(Registry::familyFactory()->mapper($tree))->filter(Family::accessFilter()));

            foreach ($records as $record) {
                $rows[] = [$record, $record->lastChangeTimestamp(), $record->lastChangeUser()];
            }
        }

        usort($rows, match ($sort) {
            'name'     => static fn (array $x, array $y): int => GedcomRecord::nameComparator()($x[0], $y[0]),
            'date_asc' => static fn (array $x, array $y): int => $x[1]->timestamp() <=> $y[1]->timestamp(),
            default    => static fn (array $x, array $y): int => $y[1]->timestamp() <=> $x[1]->timestamp(),
        });

        $records = [];

        foreach (array_slice($rows, 0, self::RECENT_CHANGES_LIMIT) as [$record, $time, $user]) {
            $records[] = [
                'xref' => $record->xref(),
                'type' => $record->tag(),
                'name' => $this->recordName($record),
                'url'  => $record->url(),
                // wie der Block: Zeitpunkt und Benutzer nur, wenn der Verwalter sie zeigen laesst
                'time' => $show_date ? $time->format('c') : null,
                'user' => $show_user ? $user : null,
            ];
        }

        return ['days' => $days, 'total' => count($rows), 'more' => count($rows) > self::RECENT_CHANGES_LIMIT, 'records' => $records];
    }

    /**
     * Stufe 62 - die Seite "FAQ" des Kerns: die Eintraege aller Baeume und dieses Baums in der Reihenfolge der Seite,
     * sprachgebundene nur in der Sprache der Anfrage. Freigabe wie das Menue des Moduls.
     */
    public function getFaqAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $module = Registry::container()->get(ModuleService::class)
            ->findByComponent(ModuleMenuInterface::class, $tree, Auth::user())
            ->first(static fn ($module): bool => $module instanceof FrequentlyAskedQuestionsModule);

        if (!$module instanceof FrequentlyAskedQuestionsModule) {
            return $this->error(403, 'faq-disabled');
        }

        $faqs = [];
        $rows = DB::table('block')
            ->where('module_name', '=', $module->name())
            ->where(static function (Builder $query) use ($tree): void {
                $query->whereNull('gedcom_id')->orWhere('gedcom_id', '=', $tree->id());
            })
            ->orderBy('block_order')
            ->pluck('block_id');

        foreach ($rows as $block_id) {
            $settings  = DB::table('block_setting')->where('block_id', '=', (int) $block_id)->pluck('setting_value', 'setting_name');
            $languages = (string) ($settings['languages'] ?? '');

            // wie die Seite: ein Eintrag braucht Ueberschrift, Text und Sprachangabe
            if (!isset($settings['header'], $settings['faqbody'], $settings['languages'])) {
                continue;
            }

            if ($languages === '' || in_array(I18N::languageTag(), explode(',', $languages), true)) {
                $faqs[] = ['id' => (int) $block_id, 'header' => (string) $settings['header'], 'body' => (string) $settings['faqbody']];
            }
        }

        return response(['total' => count($faqs), 'faqs' => $faqs]);
    }
}
