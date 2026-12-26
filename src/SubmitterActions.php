<?php

declare(strict_types=1);

namespace Api4Webtrees;

use Fisharebest\Webtrees\Auth;
use Fisharebest\Webtrees\DB;
use Fisharebest\Webtrees\Fact;
use Fisharebest\Webtrees\Family;
use Fisharebest\Webtrees\I18N;
use Fisharebest\Webtrees\Individual;
use Fisharebest\Webtrees\Module\ModuleMenuInterface;
use Fisharebest\Webtrees\Module\ModuleTabInterface;
use Fisharebest\Webtrees\Module\StoriesModule;
use Fisharebest\Webtrees\Note;
use Fisharebest\Webtrees\Registry;
use Fisharebest\Webtrees\Services\LinkedRecordService;
use Fisharebest\Webtrees\Services\ModuleService;
use Fisharebest\Webtrees\Submitter;
use Fisharebest\Webtrees\Tree;
use Fisharebest\Webtrees\Validator;
use Psr\Http\Message\ResponseInterface;
use Psr\Http\Message\ServerRequestInterface;

use function count;
use function explode;
use function in_array;
use function max;
use function trim;

/**
 * Stufe 61 - Einsender und Geschichten.
 *
 * Einsender (SUBM): die Liste "Einsender" von webtrees und der einzelne Datensatz, wie Repositories und Repository.
 *
 * Geschichten: die Texte des webtrees-Moduls "Geschichten" (Tabellen block und block_setting), als Liste des Baums und
 * je Person - nur, wenn das Modul fuer den Benutzer freigegeben ist, und wie dort nur zu Personen, die er sehen darf,
 * und in der Sprache der Anfrage.
 */
trait SubmitterActions
{
    public function getSubmittersAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree       = Validator::attributes($request)->tree();
        $comparator = Compat::comparator();

        $submitters = DB::table('other')
            ->where('o_file', '=', $tree->id())
            ->where('o_type', '=', Submitter::RECORD_TYPE)
            ->get()
            ->map(Registry::submitterFactory()->mapper($tree))
            ->filter(static fn ($submitter): bool => $submitter instanceof Submitter && $submitter->canShow())
            ->map(fn (Submitter $submitter): array => [
                'xref'    => $submitter->xref(),
                'name'    => $this->recordName($submitter),
                'address' => $this->submitterValue($submitter, 'ADDR'),
                'canEdit' => $submitter->canEdit(),
                'url'     => $submitter->url(),
            ])
            ->sort(static fn (array $a, array $b): int => $comparator($a['name'], $b['name']))
            ->values()
            ->all();

        return response(['total' => count($submitters), 'submitters' => $submitters]);
    }

    /**
     * Ein Einsender: ?xref=X1 - Name, Anschrift, Telefon, E-Mail, Webadresse, Notizen und wer auf ihn verweist.
     */
    public function getSubmitterAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree      = Validator::attributes($request)->tree();
        $submitter = Registry::submitterFactory()->make($this->xref($request), $tree);
        $denied    = $this->denyShow($submitter);

        if ($denied !== null) {
            return $denied;
        }

        $linked      = Registry::container()->get(LinkedRecordService::class);
        $individuals = $linked->linkedIndividuals($submitter)->filter(static fn (Individual $i): bool => $i->canShow());
        $families    = $linked->linkedFamilies($submitter)->filter(static fn (Family $f): bool => $f->canShow());

        return response([
            'xref'        => $submitter->xref(),
            'name'        => $this->recordName($submitter),
            'address'     => $this->submitterValue($submitter, 'ADDR'),
            'phone'       => $this->submitterValue($submitter, 'PHON'),
            'email'       => $this->submitterValue($submitter, 'EMAIL'),
            'www'         => $this->submitterValue($submitter, 'WWW'),
            'notes'       => $submitter->facts(['NOTE'])
                ->map(fn (Fact $f): string => $f->target() instanceof Note ? $f->target()->getNote() : $this->plainLines($f->value()))
                ->filter(static fn (string $t): bool => trim($t) !== '')->values()->all(),
            'canEdit'     => $submitter->canEdit(),
            'url'         => $submitter->url(),
            'individuals' => $individuals->take(self::LINKED_RECORDS_LIMIT)->map(fn (Individual $i): array => $this->personShort($i))->values()->all(),
            'families'    => $families->take(self::LINKED_RECORDS_LIMIT)->map(fn (Family $f): array => [
                'xref'    => $f->xref(),
                'name'    => $this->recordName($f),
                'husband' => $f->husband() instanceof Individual && $f->husband()->canShowName() ? $f->husband()->xref() : null,
                'wife'    => $f->wife() instanceof Individual && $f->wife()->canShowName() ? $f->wife()->xref() : null,
            ])->values()->all(),
            'moreIndividuals' => max(0, $individuals->count() - self::LINKED_RECORDS_LIMIT),
            'moreFamilies'    => max(0, $families->count() - self::LINKED_RECORDS_LIMIT),
        ]);
    }

    /**
     * Der Wert einer Zeile der Ebene 1 - nur aus dem, was der Benutzer sehen darf (facts() prueft die Sperrvermerke).
     */
    private function submitterValue(Submitter $submitter, string $tag): string
    {
        $fact = $submitter->facts([$tag])->first();

        return $fact instanceof Fact ? $this->plainLines($fact->value()) : '';
    }

    /**
     * Geschichten: ohne xref die Liste des Baums (Titel und Person, wie die Liste des Moduls), mit ?xref=I1 die
     * Geschichten dieser Person mit ihrem Text (HTML, wie im Reiter des Moduls).
     */
    public function getStoriesAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree = Validator::attributes($request)->tree();
        $xref = $this->xrefOptional($request);

        // Der Reiter an der Person und die Liste im Menue werden in webtrees getrennt freigegeben.
        $module = Registry::container()->get(ModuleService::class)
            ->findByComponent($xref === '' ? ModuleMenuInterface::class : ModuleTabInterface::class, $tree, Auth::user())
            ->first(static fn ($module): bool => $module instanceof StoriesModule);

        if (!$module instanceof StoriesModule) {
            return $this->error(403, 'stories-disabled');
        }

        if ($xref !== '') {
            $individual = Registry::individualFactory()->make($xref, $tree);
            $denied     = $this->denyShow($individual);

            if ($denied !== null) {
                return $denied;
            }
        }

        $query = DB::table('block')
            ->where('module_name', '=', $module->name())
            ->where('gedcom_id', '=', $tree->id())
            ->orderBy('block_id');

        if ($xref !== '') {
            $query->where('xref', '=', $xref);
        }

        $stories = [];

        foreach ($query->get() as $row) {
            $person = Registry::individualFactory()->make((string) $row->xref, $tree);

            if (!$person instanceof Individual || !$person->canShow()) {
                continue;
            }

            $settings  = DB::table('block_setting')->where('block_id', '=', (int) $row->block_id)->pluck('setting_value', 'setting_name');
            $languages = (string) ($settings['languages'] ?? '');

            if ($languages !== '' && !in_array(I18N::languageTag(), explode(',', $languages), true)) {
                continue;
            }

            $story = [
                'id'        => (int) $row->block_id,
                'title'     => (string) ($settings['title'] ?? ''),
                'languages' => $languages === '' ? [] : explode(',', $languages),
            ];

            // die Liste nennt die Person, die Abfrage je Person den Text
            if ($xref === '') {
                $story['person'] = $this->personSummary($person);
            } else {
                $story['body'] = (string) ($settings['story_body'] ?? '');
            }

            $stories[] = $story;
        }

        return response(['total' => count($stories), 'stories' => $stories]);
    }
}
