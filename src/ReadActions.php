<?php

declare(strict_types=1);

namespace Api4Webtrees;

use Fisharebest\Algorithm\Dijkstra;
use Fisharebest\ExtCalendar\GregorianCalendar;
use Fisharebest\Webtrees\Auth;
use Fisharebest\Webtrees\Contracts\UserInterface;
use Fisharebest\Webtrees\DB;
use Fisharebest\Webtrees\Elements\AbstractXrefElement;
use Fisharebest\Webtrees\Elements\UnknownElement;
use Fisharebest\Webtrees\Fact;
use Fisharebest\Webtrees\Family;
use Fisharebest\Webtrees\Http\Exceptions\HttpServiceUnavailableException;
use Fisharebest\Webtrees\Http\RequestHandlers\ModuleAction;
use Fisharebest\Webtrees\I18N;
use Fisharebest\Webtrees\Individual;
use Fisharebest\Webtrees\Media;
use Fisharebest\Webtrees\Module\ModuleChartInterface;
use Fisharebest\Webtrees\Module\ModuleFooterInterface;
use Fisharebest\Webtrees\Module\RelationshipsChartModule;
use Fisharebest\Webtrees\Module\StatisticsChartModule;
use Fisharebest\Webtrees\Note;
use Fisharebest\Webtrees\Place;
use Fisharebest\Webtrees\Module\ModuleInterface;
use Fisharebest\Webtrees\Registry;
use Fisharebest\Webtrees\Repository;
use Fisharebest\Webtrees\Gedcom;
use Fisharebest\Webtrees\GedcomRecord;
use Fisharebest\Webtrees\Source;
use Fisharebest\Webtrees\StatisticsData;
use Fisharebest\Webtrees\Services\CalendarService;
use Fisharebest\Webtrees\Services\IndividualFactsService;
use Fisharebest\Webtrees\Services\LinkedRecordService;
use Fisharebest\Webtrees\Services\ModuleService;
use Fisharebest\Webtrees\Services\PendingChangesService;
use Fisharebest\Webtrees\Services\RelationshipService;
use Fisharebest\Webtrees\Services\SearchService;
use Fisharebest\Webtrees\Services\TreeService;
use Fisharebest\Webtrees\Services\UserService;
use Fisharebest\Webtrees\Session;
use Fisharebest\Webtrees\Site;
use Fisharebest\Webtrees\Tree;
use Fisharebest\Webtrees\Validator;
use Fisharebest\Webtrees\Webtrees;
use Illuminate\Database\Query\Builder;
use Illuminate\Database\Query\JoinClause;
use Illuminate\Support\Collection;
use Psr\Http\Message\ResponseInterface;
use Psr\Http\Message\ServerRequestInterface;
use GdImage;
use InvalidArgumentException;
use Intervention\Image\Drivers\Gd\Driver as GdDriver;
use Intervention\Image\Drivers\Imagick\Driver as ImagickDriver;
use Intervention\Image\ImageManager;
use RuntimeException;
use Throwable;

use function abs;
use function addcslashes;
use function array_filter;
use function array_flip;
use function array_keys;
use function array_map;
use function array_shift;
use function array_slice;
use function array_unique;
use function array_values;
use function class_exists;
use function count;
use function exif_read_data;
use function explode;
use function extension_loaded;
use function fclose;
use function fopen;
use function function_exists;
use function fwrite;
use function imagealphablending;
use function imagecopyresampled;
use function imagecreatefromstring;
use function imagecreatetruecolor;
use function imageflip;
use function imagegif;
use function imagejpeg;
use function imagepng;
use function imagerotate;
use function imagesavealpha;
use function imagesx;
use function imagesy;
use function imagewebp;
use function implode;
use function in_array;
use function intdiv;
use function is_array;
use function is_callable;
use function is_string;
use function json_encode;
use function max;
use function mb_stripos;
use function min;
use function ob_get_clean;
use function ob_start;
use function parse_url;
use function preg_match;
use function preg_match_all;
use function preg_quote;
use function preg_replace;
use function preg_split;
use function response;
use function rewind;
use function route;
use function round;
use function str_contains;
use function str_replace;
use function str_starts_with;
use function strtolower;
use function strlen;
use function strtoupper;
use function trim;
use function usort;

use const PHP_URL_HOST;
use const PHP_URL_SCHEME;
use const PREG_SET_ORDER;
use const PREG_SPLIT_NO_EMPTY;

/**
 * Lesende JSON-Endpunkte (GET). Gelesen wird ausschliesslich ueber die webtrees-Objekte (canShow(), facts(),
 * children() ...), damit dieselben Datenschutzregeln gelten wie auf den HTML-Seiten.
 */
trait ReadActions
{
    /**
     * Einstieg fuer die App: Versionen, angemeldeter Benutzer, sichtbare Baeume.
     * Liefert auch das CSRF-Token - die App braucht es fuer den POST auf /login.
     */
    public function getInfoAction(ServerRequestInterface $request): ResponseInterface
    {
        $user  = Auth::user();
        $trees = [];

        // Eine angemeldete App fragt beim Start hier nach: dann braucht dieser Benutzer den Hinweis auf die App nicht mehr.
        $hint = self::hintKey($request);
        if (Auth::check() && $user->getPreference($hint) === '') {
            $user->setPreference($hint, self::HINT_CONNECTED);
        }

        foreach (Registry::container()->get(TreeService::class)->all() as $tree) {
            if (!$this->treeEnabled($tree)) {
                continue;
            }

            $trees[] = [
                'name'        => $tree->name(),
                'title'       => $tree->title(),
                'individuals' => DB::table('individuals')->where('i_file', '=', $tree->id())->count(),
                'role'        => $this->role($tree, $user),
                'canEdit'     => Auth::isEditor($tree, $user),
                'canUpload'   => Auth::canUploadMedia($tree, $user),
                'canModerate' => Auth::isModerator($tree, $user),
                // Anzahl der Datensaetze mit ausstehenden Aenderungen - nur fuer die, die sie freigeben duerfen
                'pending'     => Auth::isModerator($tree, $user) ? Registry::container()->get(PendingChangesService::class)->pendingXrefs($tree)->count() : 0,
                'autoAccept'  => $user->getPreference(UserInterface::PREF_AUTO_ACCEPT_EDITS) === '1',
                'userXref'    => $tree->getUserPreference($user, UserInterface::PREF_TREE_ACCOUNT_XREF),
                'defaultXref' => $tree->getUserPreference($user, UserInterface::PREF_TREE_DEFAULT_XREF),
                // Mit wem webtrees fuer diesen Benutzer startet: eigene Standardperson, "Das bin ich", Standardperson
                // des Stammbaums, sonst die erste Person - nur wenn der Benutzer sie sehen darf (ab Stufe 24)
                'startXref'   => $this->startXref($tree, $user),
                'treeDefaultXref' => $tree->getPreference('PEDIGREE_ROOT_ID'),
                'availableModules' => $this->availableModules($tree, $user),
                // Ab Stufe 48: wie webtrees Notizen und andere Texte dieses Stammbaums zeigt - 'markdown' (Voreinstellung
                // von webtrees) oder '' fuer reinen Text (Verwaltung > Stammbaum > Format von Text und Notizen)
                'formatText'  => $tree->getPreference('FORMAT_TEXT'),
                // Ab Stufe 60: ob GET Gedcom diesem Benutzer antwortet - wie webtrees selbst den GEDCOM-Text anbietet
                'showGedcom'  => Auth::isAdmin($user) || $tree->getPreference('SHOW_GEDCOM_RECORD') === '1' && Auth::isEditor($tree, $user),
                // Anderer Wert als beim letzten Mal = neu laden (siehe lastChangeId())
                'lastChange'  => $this->lastChangeId($tree),
                // Ab Stufe 51: wann der Stammbaum zuletzt geaendert wurde, wie "zuletzt aktualisiert" in webtrees
                'updated'     => $this->treeUpdated($tree),
            ];
        }

        return response([
            'api'         => self::API_VERSION,
            'module'      => $this->customModuleVersion(),
            'webtrees'    => Webtrees::VERSION,
            'baseUrl'     => Validator::attributes($request)->string('base_url'),
            'rewriteUrls' => Validator::attributes($request)->boolean('rewrite_urls', false),
            'csrf'        => Session::getCsrfToken(),
            // Groesste Datei, die dieser Server beim Hochladen annimmt (PHP: upload_max_filesize / post_max_size).
            // Clients verkleinern Fotos so weit, dass sie hineinpassen.
            'maxUpload'   => $this->maxUploadBytes(),
            'user'        => [
                'loggedIn' => Auth::check(),
                'userName' => $user->userName(),
                'realName' => $user->realName(),
                'isAdmin'  => Auth::isAdmin($user),
                // Ab Stufe 41: die Sprache, die der Benutzer unter "Mein Konto" gewaehlt hat (de, en-GB ...) - damit eine App
                // beim ersten Anmelden in ihr starten kann. Leer fuer Gaeste und ohne eigene Wahl.
                'language' => Auth::check() ? $user->getPreference(UserInterface::PREF_LANGUAGE) : '',
                // Ab Stufe 42: Nachrichten im Posteingang (GET Messages) - fuer "2 Nachrichten" auf der Startseite der App.
                'messages' => $this->messageCount(),
            ],
            'trees'       => $trees,
            // Einstellungen der Seite "Anmelden"/"Neues Benutzerkonto anfordern" (Verwaltung > Website > Anmelden und Registrierung)
            'loginForm'   => $this->loginFormSettings(),
            // Ab Stufe 70: Impressum, Datenschutzerklaerung und aehnliche Seiten des Betreibers dieser Website
            'legalLinks'  => $this->legalLinkList($user),
        ]);
    }

    /**
     * Personenliste, optional gefiltert: ?q=<Suchworte>&page=<n>
     * &scope=all: die Suchworte muessen nicht im Namen stehen, sondern irgendwo in den sichtbaren Angaben der Person
     * (Ort, Jahr, Beruf ...) - "Huber Wien" findet die Hubers mit Wien in Geburt, Wohnort usw.
     */
    private function surnameCounts(Tree $tree): array
    {
        // Gezaehlt wird der Hauptname (wie die Liste ohne Suchwort) und nur, wessen Namen der Benutzer sehen darf -
        // der Familienname einer verborgenen Person erscheint nicht, auch nicht als Zahl. Der Name kommt aus dem
        // Datensatz wie das Feld surname der Person, nicht aus der Namenstabelle: dort steht, was beim Einspielen
        // sichtbar war.
        $counts = [];
        $total  = 0;

        DB::table('individuals')
            ->join('name', static function (JoinClause $join): void {
                $join
                    ->on('name.n_file', '=', 'individuals.i_file')
                    ->on('name.n_id', '=', 'individuals.i_id');
            })
            ->where('i_file', '=', $tree->id())
            ->where('n_num', '=', 0)
            ->orderBy('i_id')
            ->select(['individuals.*'])
            ->get()
            ->map(Registry::individualFactory()->mapper($tree))
            ->each(function (Individual $individual) use (&$counts, &$total): void {
                if ($individual->canShowName()) {
                    $surname          = $this->primarySurname($individual);
                    $counts[$surname] = ($counts[$surname] ?? 0) + 1;
                    $total++;
                }
            });

        uksort($counts, I18N::comparator());

        $surnames = [];

        foreach ($counts as $surname => $count) {
            $surnames[] = ['surname' => (string) $surname, 'count' => $count];
        }

        return ['total' => $total, 'surnames' => $surnames];
    }

    public function getIndividualsAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree  = Validator::attributes($request)->tree();
        $query = trim(Validator::queryParams($request)->string('q', ''));
        $page  = max(1, Validator::queryParams($request)->integer('page', 1));

        // Ab Stufe 51: surnames=1 liefert statt der Personen die Familiennamen mit Anzahl (fuer ein Namensregister),
        // surname=<Name> die Personen dieses Familiennamens.
        if (Validator::queryParams($request)->string('surnames', '') === '1') {
            return response($this->surnameCounts($tree));
        }

        $surname = Validator::queryParams($request)->string('surname', '');
        $by_name = array_key_exists('surname', $request->getQueryParams()) && $query === '';

        $words  = preg_split('/\s+/', $query, -1, PREG_SPLIT_NO_EMPTY) ?: [];
        $offset = ($page - 1) * self::PAGE_SIZE;

        // Eine Zeile mehr holen, um zu wissen, ob es eine weitere Seite gibt.
        if ($words === []) {
            // Reine Liste: nur der Hauptname (n_num = 0). Sonst stuenden Frauen zusaetzlich
            // unter ihrem Ehenamen (_MARNM) und waeren nach diesem einsortiert.
            $rows = DB::table('individuals')
                ->join('name', static function (JoinClause $join): void {
                    $join
                        ->on('name.n_file', '=', 'individuals.i_file')
                        ->on('name.n_id', '=', 'individuals.i_id');
                })
                ->where('i_file', '=', $tree->id())
                ->where('n_num', '=', 0)
                // Namenstabelle nur als Vorauswahl (auch Zeilen ohne Familiennamen), entschieden wird am Datensatz
                ->when($by_name, static fn (Builder $q): Builder => $q->where(static fn (Builder $w): Builder => $w
                    ->whereIn('n_surname', [$surname, '', '@N.N.'])
                    ->orWhereNull('n_surname')))
                ->orderBy('n_sort')
                ->orderBy('i_id')
                ->when(!$by_name, static fn (Builder $q): Builder => $q->offset($offset)->limit(self::PAGE_SIZE + 1))
                ->select(['individuals.*'])
                ->get()
                ->map(Registry::individualFactory()->mapper($tree));

            if ($by_name) {
                $rows = $rows
                    ->filter(fn (Individual $individual): bool => $individual->canShowName() && $this->primarySurname($individual) === $surname)
                    ->slice($offset, self::PAGE_SIZE + 1);
            }
        } elseif (Validator::queryParams($request)->string('scope', '') === 'all') {
            $rows = $this->searchAllFacts($tree, $words);

            if ($rows === null) {
                return $this->error(400, 'too-many-results');
            }

            $rows = $rows->slice($offset, self::PAGE_SIZE + 1);
        } else {
            // Suche: auch Ehe- und Zweitnamen sollen treffen, und der Spitzname aus "2 NICK".
            $rows = $this->searchNames($tree, $words, $offset, self::PAGE_SIZE + 1);
        }

        $has_more = $rows->count() > self::PAGE_SIZE;

        // Ab Stufe 61: parents=1 nennt je Person Vater und Mutter (fatherXref, motherXref) aus ihrer ersten Elternfamilie,
        // wie Pedigree sie waehlt - damit ein Client die Traeger eines Namens selbst zu Zweigen ordnen kann.
        $with_parents = Validator::queryParams($request)->string('parents', '') === '1';
        $parent_xref  = static fn (Individual|null $parent): string|null => $parent instanceof Individual && $parent->canShowName() ? $parent->xref() : null;

        // Personen mit mehreren Namen tauchen mehrfach auf - je Seite nur einmal ausgeben.
        $seen = [];
        $data = [];

        foreach ($rows->slice(0, self::PAGE_SIZE) as $individual) {
            if (!isset($seen[$individual->xref()]) && $individual->canShowName()) {
                $seen[$individual->xref()] = true;
                $summary                   = $this->personSummary($individual);

                if ($with_parents) {
                    $family                = $individual->childFamilies()->first();
                    $summary['fatherXref'] = $family instanceof Family ? $parent_xref($family->husband()) : null;
                    $summary['motherXref'] = $family instanceof Family ? $parent_xref($family->wife()) : null;
                }

                $data[] = $summary;
            }
        }

        return response([
            'query'    => $query,
            'page'     => $page,
            'nextPage' => $has_more ? $page + 1 : null,
            'data'     => $data,
        ]);
    }

    /**
     * Familienliste (ab Stufe 56): ?page=<n>[&surname=<Name>] - wie die Liste "Familien" von webtrees.
     *
     * Ohne surname alle Familien, nach dem Namen des Mannes, dann der Frau (Familien ohne Mann stehen vorn).
     * Mit surname die Partnerfamilien der Personen dieses Familiennamens - dieselbe Auswahl wie Individuals?surname=
     * (Hauptname, nur wessen Namen der Benutzer sehen darf); eine Familie erscheint also, wenn Mann oder Frau so heisst.
     * Je Familie beide Partner als Kurzfassung, die Heirat und die Zahl der Kinder, die der Benutzer sehen darf.
     */
    public function getFamiliesAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree    = Validator::attributes($request)->tree();
        $page    = max(1, Validator::queryParams($request)->integer('page', 1));
        $offset  = ($page - 1) * self::PAGE_SIZE;
        $surname = Validator::queryParams($request)->string('surname', '');

        if (array_key_exists('surname', $request->getQueryParams())) {
            $found = [];

            DB::table('individuals')
                ->join('name', static function (JoinClause $join): void {
                    $join
                        ->on('name.n_file', '=', 'individuals.i_file')
                        ->on('name.n_id', '=', 'individuals.i_id');
                })
                ->where('i_file', '=', $tree->id())
                ->where('n_num', '=', 0)
                // Namenstabelle nur als Vorauswahl, entschieden wird am Datensatz - wie in getIndividualsAction()
                ->where(static fn (Builder $w): Builder => $w
                    ->whereIn('n_surname', [$surname, '', '@N.N.'])
                    ->orWhereNull('n_surname'))
                ->orderBy('n_sort')
                ->orderBy('i_id')
                ->select(['individuals.*'])
                ->get()
                ->map(Registry::individualFactory()->mapper($tree))
                ->filter(fn (Individual $individual): bool => $individual->canShowName() && $this->primarySurname($individual) === $surname)
                ->each(static function (Individual $individual) use (&$found): void {
                    foreach ($individual->spouseFamilies() as $family) {
                        $found[$family->xref()] ??= $family;
                    }
                });

            $rows = (new Collection(array_values($found)))->slice($offset, self::PAGE_SIZE + 1);
        } else {
            // Eine Zeile mehr holen, um zu wissen, ob es eine weitere Seite gibt.
            $rows = DB::table('families')
                ->leftJoin('name AS husb', static function (JoinClause $join): void {
                    $join
                        ->on('husb.n_file', '=', 'families.f_file')
                        ->on('husb.n_id', '=', 'families.f_husb')
                        ->where('husb.n_num', '=', 0);
                })
                ->leftJoin('name AS wife', static function (JoinClause $join): void {
                    $join
                        ->on('wife.n_file', '=', 'families.f_file')
                        ->on('wife.n_id', '=', 'families.f_wife')
                        ->where('wife.n_num', '=', 0);
                })
                ->where('f_file', '=', $tree->id())
                ->orderBy('husb.n_sort')
                ->orderBy('wife.n_sort')
                ->orderBy('f_id')
                ->offset($offset)
                ->limit(self::PAGE_SIZE + 1)
                ->select(['families.*'])
                ->get()
                ->map(Registry::familyFactory()->mapper($tree));
        }

        $has_more = $rows->count() > self::PAGE_SIZE;
        $data     = [];

        foreach ($rows->slice(0, self::PAGE_SIZE) as $family) {
            if (!$family->canShow()) {
                continue;
            }

            $husband = $family->husband();
            $wife    = $family->wife();
            $data[]  = [
                'xref'          => $family->xref(),
                'name'          => $this->recordName($family),
                'url'           => $family->url(),
                'husband'       => $husband instanceof Individual ? $this->personSummary($husband) : null,
                'wife'          => $wife instanceof Individual ? $this->personSummary($wife) : null,
                'marriage'      => $this->eventJson($family->getMarriageDate(), $family->getMarriagePlace(), '', false, $this->eventCoordinates($family, Gedcom::MARRIAGE_EVENTS, $family->getMarriagePlace())),
                'childrenCount' => $family->children()->count(),
            ];
        }

        return response([
            'page'     => $page,
            'nextPage' => $has_more ? $page + 1 : null,
            'data'     => $data,
        ]);
    }

    /**
     * Personen, deren Name jedes Suchwort enthaelt, nach Namen sortiert - wie die Namenssuche von webtrees (alle Namen
     * einer Person, auch Ehe- und Zweitnamen), zusaetzlich mit dem Spitznamen aus "2 NICK": "Piet" findet Pieter Bakker
     * auch dann, wenn der Spitzname nur als NICK unter dem Namen steht und nicht im Namen selbst. Der Namensindex von
     * webtrees kennt NICK nicht, darum wird der GEDCOM-Text mitgeprueft. LIKE trifft dabei auch ueber Zeilenenden hinweg
     * ("Jan" in einem Datum nach der NICK-Zeile), deshalb zaehlt am Ende nur, was wirklich in einem Namen oder NICK steht.
     *
     * @param array<string> $words
     *
     * @return Collection<int,Individual>
     */
    private function searchNames(Tree $tree, array $words, int $offset, int $limit): Collection
    {
        $query = DB::table('individuals')
            ->join('name', static function (JoinClause $join): void {
                $join
                    ->on('name.n_file', '=', 'individuals.i_file')
                    ->on('name.n_id', '=', 'individuals.i_id');
            })
            ->where('i_file', '=', $tree->id())
            ->orderBy('n_sort')
            ->orderBy('i_id')
            ->select(['individuals.*']);

        foreach ($words as $word) {
            $like = '%' . addcslashes($word, '\\%_') . '%';
            $query->where(static function (Builder $query) use ($like): void {
                $query
                    ->where('n_full', DB::iLike(), $like)
                    ->orWhere('i_gedcom', DB::iLike(), "%\n2 NICK " . $like);
            });
        }

        $normalize = I18N::language()->normalize(...);
        $words     = array_map($normalize, $words);

        return $query
            ->offset($offset)
            ->limit($limit)
            ->get()
            ->map(Registry::individualFactory()->mapper($tree))
            ->filter(static function (Individual $individual) use ($words, $normalize): bool {
                if (!$individual->canShowName()) {
                    return false;
                }

                $names = array_map(static fn (array $name): string => $name['fullNN'], $individual->getAllNames());
                $nicks = $individual->facts(['NAME'])->map(static fn (Fact $fact): string => $fact->attribute('NICK'))->all();
                $text  = $normalize(implode("\n", array_merge($names, $nicks)));

                foreach ($words as $word) {
                    if (mb_stripos($text, $word) === false) {
                        return false;
                    }
                }

                return true;
            })
            ->values();
    }

    /**
     * Personen, bei denen jedes Suchwort in einer sichtbaren Angabe vorkommt, nach Namen sortiert.
     * Die allgemeine Suche von webtrees vergleicht mit dem rohen GEDCOM - auch mit Angaben, die der Benutzer nicht sehen
     * darf. Deshalb wird hier gegen die sichtbaren Ereignisse nachgeprueft. null: zu viele Treffer fuer webtrees.
     *
     * @param array<string> $words
     *
     * @return Collection<int,Individual>|null
     */
    private function searchAllFacts(Tree $tree, array $words): Collection|null
    {
        try {
            $found = Registry::container()->get(SearchService::class)->searchIndividuals([$tree], $words);
        } catch (HttpServiceUnavailableException) {
            return null;
        }

        $words = array_map(I18N::language()->normalize(...), $words);

        return $found
            ->filter(static function (Individual $individual) use ($words): bool {
                if (!$individual->canShowName()) {
                    return false;
                }

                $text = I18N::language()->normalize(implode("\n", $individual->facts()->map(static fn (Fact $fact): string => $fact->gedcom())->all()));

                foreach ($words as $word) {
                    if (mb_stripos($text, $word) === false) {
                        return false;
                    }
                }

                return true;
            })
            ->sort(static fn (Individual $a, Individual $b): int => [$a->sortName(), $a->xref()] <=> [$b->sortName(), $b->xref()])
            ->values();
    }

    /**
     * Eine Person mit Ereignissen, Familien und Medien: ?xref=I123
     */
    /**
     * Das Hauptfoto einer Person als quadratische Vorschau ihres Ausschnitts (CROP am Verweis): ?xref=I123
     * Antwort ist das Bild selbst. portraitUrl() zeigt hierher, sobald der Verweis einen Ausschnitt hat.
     * Ab Stufe 66: ?size=200|400|800 - Kantenlaenge in Pixeln (ohne Angabe oder mit einem anderen Wert 200). Feste
     * Werte, weil jede Groesse eine eigene Datei im Zwischenspeicher belegt.
     */
    public function getPortraitAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree       = Validator::attributes($request)->tree();
        $individual = Registry::individualFactory()->make($this->xref($request), $tree);
        $denied     = $this->denyShow($individual);

        if ($denied !== null) {
            return $denied;
        }

        $media_file = $individual->findHighlightedMediaFile();
        $crop       = $media_file !== null && $media_file->isImage() ? $this->portraitCrop($individual, $media_file) : null;

        if ($media_file === null || $crop === null || Compat::needsWatermark($media_file, Auth::user())) {
            return $this->error(404, 'no-portrait');
        }

        $filesystem = $tree->mediaFilesystem();
        $path       = $media_file->filename();
        $wanted     = Validator::queryParams($request)->string('size', '');
        $size       = in_array($wanted, array_map(strval(...), self::PORTRAIT_SIZES), true) ? (int) $wanted : self::THUMB_SIZE;

        try {
            $key = implode(':', ['api4webtrees-portrait', $tree->name(), $path, (string) $filesystem->lastModified($path), (string) json_encode($crop), (string) $size]);

            $data = Registry::cache()->file()->remember($key, fn (): string => $this->portraitImage($filesystem->read($path), $crop, $size, $media_file->mimeType()), 2592000);
        } catch (Throwable) {
            return $this->error(404, 'no-portrait');
        }

        // Statuscode als benanntes Argument auslassen: 2.2 int, ab 2.3 Enums\HttpStatusCode - der Standard (200) passt auf beiden
        return response($data, headers: ['content-type' => $media_file->mimeType(), 'cache-control' => 'private, max-age=86400']);
    }

    /**
     * Ausschnitt eines Bildes als quadratisches Vorschaubild (size x size) im Format der Datei. webtrees 2.2 bringt
     * Intervention Image mit (GD oder Imagick), ab 2.3 nur noch GD (Commit 37fefe8425, 10.07.2026) - dann direkt mit GD.
     *
     * @param array<string,int> $crop
     */
    private function portraitImage(string $binary, array $crop, int $size, string $mime_type): string
    {
        if (class_exists(ImageManager::class)) {
            $manager = extension_loaded('imagick') ? new ImageManager(new ImagickDriver()) : new ImageManager(new GdDriver());
            $image   = $manager->read($binary);

            [$left, $top, $width, $height] = $this->portraitRectangle($crop, $image->width(), $image->height());

            return $image->crop($width, $height, $left, $top)->cover($size, $size)
                ->encodeByMediaType($mime_type, quality: 85)->toString();
        }

        $image = imagecreatefromstring($binary);

        if (!$image instanceof GdImage) {
            throw new RuntimeException('Bild nicht lesbar');
        }

        $image = $this->autoRotate($image, $binary);

        [$left, $top, $width, $height] = $this->portraitRectangle($crop, imagesx($image), imagesy($image));

        // wie cover(): den Ausschnitt mittig auf ein Quadrat bringen, dann auf size x size skalieren
        $side  = min($width, $height);
        $left += intdiv($width - $side, 2);
        $top  += intdiv($height - $side, 2);

        $target = imagecreatetruecolor($size, $size);
        imagealphablending($target, false);
        imagesavealpha($target, true);
        imagecopyresampled($target, $image, 0, 0, $left, $top, $size, $size, $side, $side);

        ob_start();
        $written = match ($mime_type) {
            'image/jpeg' => imagejpeg($target, null, 85),
            'image/png'  => imagepng($target),
            'image/gif'  => imagegif($target),
            'image/webp' => function_exists('imagewebp') && imagewebp($target, null, 85),
            default      => false,
        };
        $data = ob_get_clean();

        if ($written !== true || !is_string($data)) {
            throw new RuntimeException('Bild nicht schreibbar: ' . $mime_type);
        }

        return $data;
    }

    /**
     * EXIF-Orientierung anwenden (Handyfotos hochkant): Intervention Image tat das beim Lesen selbst, GD nicht -
     * dieselbe Zuordnung wie webtrees' ImageFactory::autoRotateImage(). Nur JPEG traegt EXIF.
     */
    private function autoRotate(GdImage $image, string $binary): GdImage
    {
        if (!function_exists('exif_read_data') || !str_starts_with($binary, "\xFF\xD8")) {
            return $image;
        }

        $stream = fopen('php://temp', 'r+b');

        if ($stream === false) {
            return $image;
        }

        fwrite($stream, $binary);
        rewind($stream);
        $exif = @exif_read_data($stream, 'IFD0');
        fclose($stream);

        $orientation = is_array($exif) ? (int) ($exif['Orientation'] ?? 1) : 1;

        switch ($orientation) {
            case 2:
                imageflip($image, IMG_FLIP_HORIZONTAL);
                return $image;
            case 3:
                return imagerotate($image, 180, 0) ?: $image;
            case 4:
                imageflip($image, IMG_FLIP_VERTICAL);
                return $image;
            case 5:
                $image = imagerotate($image, -90, 0) ?: $image;
                imageflip($image, IMG_FLIP_HORIZONTAL);
                return $image;
            case 6:
                return imagerotate($image, -90, 0) ?: $image;
            case 7:
                $image = imagerotate($image, 90, 0) ?: $image;
                imageflip($image, IMG_FLIP_HORIZONTAL);
                return $image;
            case 8:
                return imagerotate($image, 90, 0) ?: $image;
            default:
                return $image;
        }
    }

    /**
     * GEDCOM 7: fehlende Angaben sind 0 bzw. bis zum Bildrand; was ueber den Rand reicht, endet dort.
     *
     * @param array<string,int> $crop
     *
     * @return array{int,int,int,int} links, oben, Breite, Hoehe
     */
    private function portraitRectangle(array $crop, int $image_width, int $image_height): array
    {
        $left   = min($crop['left'] ?? 0, $image_width - 1);
        $top    = min($crop['top'] ?? 0, $image_height - 1);
        $width  = min($crop['width'] ?? $image_width, $image_width - $left);
        $height = min($crop['height'] ?? $image_height, $image_height - $top);

        return [$left, $top, $width, $height];
    }

    /**
     * Ein Medienobjekt mit seinen Dateien und allen verknuepften Personen, je mit ihrem Ausschnitt (CROP am Verweis):
     * ?xref=M45 - wer auf einem Bild markiert ist. Ab Stufe 53 auch die Familien und Quellen, an denen es haengt
     * (wie die Seite des Medienobjekts in webtrees) - ein Kirchenbuchblatt gehoert zu seiner Quelle, nicht zu einer Person.
     */
    public function getMediaObjectAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $media  = Registry::mediaFactory()->make($this->xref($request), $tree);
        $denied = $this->denyShow($media);

        if ($denied !== null) {
            return $denied;
        }

        $people = [];

        foreach (Registry::container()->get(LinkedRecordService::class)->linkedIndividuals($media) as $individual) {
            if (!$individual->canShow()) {
                continue;
            }

            $link = $individual->facts(['OBJE'])->first(static fn (Fact $fact): bool => $fact->value() === '@' . $media->xref() . '@');

            if ($link instanceof Fact) {
                $people[] = $this->personShort($individual) + ['factId' => $link->id(), 'crop' => self::cropJson($link->gedcom())];
            }
        }

        $linked   = Registry::container()->get(LinkedRecordService::class);
        $families = $linked->linkedFamilies($media)->filter(static fn (Family $f): bool => $f->canShow());
        $sources  = $linked->linkedSources($media)->filter(static fn (Source $s): bool => $s->canShow());

        return response([
            'xref'     => $media->xref(),
            'title'    => $this->recordName($media),
            'canEdit'  => $media->canEdit(),
            'files'    => $this->mediaFilesJson($media),
            'people'   => $people,
            'families' => $families->take(self::LINKED_RECORDS_LIMIT)->map(fn (Family $f): array => [
                'xref'    => $f->xref(),
                'name'    => $this->recordName($f),
                'husband' => $f->husband() instanceof Individual && $f->husband()->canShowName() ? $f->husband()->xref() : null,
                'wife'    => $f->wife() instanceof Individual && $f->wife()->canShowName() ? $f->wife()->xref() : null,
            ])->values()->all(),
            'sources'  => $sources->take(self::LINKED_RECORDS_LIMIT)->map(fn (Source $s): array => [
                'xref'  => $s->xref(),
                'title' => $this->recordName($s),
            ])->values()->all(),
        ]);
    }

    public function getIndividualAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree       = Validator::attributes($request)->tree();
        $individual = Registry::individualFactory()->make($this->xref($request), $tree);

        $denied = $this->denyShow($individual);

        if ($denied !== null) {
            return $denied;
        }

        $parents = [];
        foreach ($individual->childFamilies() as $family) {
            // Ab Stufe 48: pedigree - das Verhaeltnis dieser Person zu diesen Eltern (2 PEDI), null ohne
            $parents[] = $this->familyJson($family, null, true) + ['pedigree' => $this->pedigree($individual, $family)];
        }

        $spouses = [];
        foreach ($individual->spouseFamilies() as $family) {
            $spouses[] = $this->familyJson($family, $individual, true);
        }

        // Familien der Eltern mit anderen Partnern (ab Stufe 12): ihre Kinder sind die Halbgeschwister. Wie der Reiter
        // "Familien" in webtrees; "parent" ist der gemeinsame Elternteil, "spouse" dessen anderer Partner.
        $own_parents = $individual->childFamilies()->flatMap(static fn (Family $family) => $family->spouses())
            ->map(static fn (Individual $parent): string => $parent->xref());
        $step = [];
        foreach ($individual->childStepFamilies() as $family) {
            $parent = $family->spouses()->first(static fn (Individual $spouse): bool => $own_parents->contains($spouse->xref()));
            $step[] = ['parent' => $parent?->xref()] + $this->familyJson($family, $parent, true);
        }

        return response([
            'person'         => $this->personSummary($individual, true),
            'relationship'   => $this->relationship($request, $individual),
            'canEdit'        => $individual->canEdit(),
            'facts'          => $this->factsJson($individual),
            'parentFamilies' => $parents,
            'spouseFamilies' => $spouses,
            'stepFamilies'   => $step,
            // Nur fuer webtrees-mobile 1.0.0 (siehe siblingsJson()/extraChildrenByParent()).
            'siblings'              => $this->siblingsJson($individual),
            'extraChildrenByParent' => $this->extraChildrenByParent($individual),
            'media'          => $this->mediaJson($individual),
            // ab Stufe 19: wo diese Person Pate, Trauzeuge ... ist (Gegenrichtung zu associates an den Fakten)
            'associatedIn'   => $this->associatedIn($individual),
            // Ab Stufe 61: die historischen Ereignisse, die webtrees in den Lebenslauf mischt (Module "Historische Ereignisse")
            'historicEvents' => $this->historicEventsJson($individual),
            // Ab Stufe 30: Forschungsaufgaben (_TODO) und letzte Aenderung (CHAN) der Person
            'tasks'          => $this->tasksJson($individual),
            'lastChange'     => $this->lastChangeJson($individual),
            // Ab Stufe 34: 1 _UID der Person
            'uids'           => $this->uidsJson($individual),
        ]);
    }

    /**
     * "Urgrossmutter", "Cousin" ... - wie $individual mit einer Bezugsperson verwandt ist.
     * Bezugsperson: ?relativeTo=<xref>, sonst die eigene Person des angemeldeten Benutzers.
     */
    private function relationship(ServerRequestInterface $request, Individual $individual): string
    {
        $tree = $individual->tree();
        $xref = Validator::queryParams($request)->string('relativeTo', '');

        if ($xref === '') {
            $xref = $tree->getUserPreference(Auth::user(), UserInterface::PREF_TREE_ACCOUNT_XREF);
        }

        if ($xref === '' || $xref === $individual->xref()) {
            return '';
        }

        $other = Registry::individualFactory()->make($xref, $tree);

        if ($other === null || !$other->canShow()) {
            return '';
        }

        // Liefert '' fuer nicht verwandte Personen.
        return $this->plain(Registry::container()->get(RelationshipService::class)->getCloseRelationshipName($other, $individual));
    }

    /**
     * Wie die Seite "Anmelden" von webtrees (LoginPage): Begruessungstext je nach Einstellung, ob Besucher ein Konto
     * anfordern duerfen, und die Nutzungsbedingungen der Seite "Neues Benutzerkonto anfordern" (null = nicht zeigen).
     * Texte in der Sprache der Anfrage (?lang=), HTML wie in webtrees.
     *
     * @return array{welcomeMessage:string,isSelfRegistrationAllowed:bool,isInAppRegistrationSupported:bool,registrationTerms:string|null}
     */
    private function loginFormSettings(): array
    {
        $welcome = match (Site::getPreference('WELCOME_TEXT_AUTH_MODE')) {
            '2'     => I18N::translate('You need to be an authorized user to access this website.'),
            '3'     => I18N::translate('You need to be a family member to access this website.'),
            '4'     => Site::getPreference('WELCOME_TEXT_AUTH_MODE_' . I18N::languageTag())
                ?: Site::getPreference('WELCOME_TEXT_AUTH_MODE_' . Site::getPreference('LANGUAGE')),
            default => I18N::translate('Anyone with a user account can access this website.'),
        };

        return [
            'welcomeMessage'            => $welcome,
            'isSelfRegistrationAllowed' => Site::getPreference('USE_REGISTRATION_MODULE') === '1',
            // Eigene Erweiterung dieses Forks, nicht in api4webtrees: es gibt die Route Register (Konto in der App anlegen).
            'isInAppRegistrationSupported' => true,
            'registrationTerms'         => Site::getPreference('SHOW_REGISTER_CAUTION') === '1'
                ? I18N::translate('<p>Notice: By completing and submitting this form, you agree:</p><ul><li>to protect the privacy of living individuals listed on our site;</li><li>and in the text box below, to explain to whom you are related, or to provide us with information on someone who should be listed on our website.</li></ul>')
                : null,
        ];
    }

    /**
     * Ab Stufe 70: die rechtlichen Seiten des Betreibers dieser Website (Impressum, Datenschutzerklaerung ...) - damit
     * eine App sie zeigen kann, ohne zu wissen, welches Modul oder welche Seite sie liefert. Auch ohne Anmeldung.
     * Drei Quellen, in dieser Reihenfolge:
     * 1. was der Betreiber in den Einstellungen dieses Moduls eingetragen hat (auch Seiten ausserhalb von webtrees),
     * 2. was eingeschaltete Module ueber eine oeffentliche Methode legalLinks() melden - Format und Regeln nach
     *    hartenthaler/hh_legal_notice#177 (Anstoss: Schoaf/webtrees-mobile#11): je Eintrag types, title, url.
     *    Ein Modul, das eine Ausnahme wirft, und einzelne ungueltige Eintraege werden uebergangen,
     * 3. die Datenschutzseite von webtrees selbst (Modul privacy-policy), wenn sie fuer diesen Benutzer in einem
     *    Stammbaum eingeschaltet ist - ihre Adresse braucht einen Baum, genommen wird der erste, den er sehen darf.
     * Dieselbe Adresse erscheint nur einmal; ihre Arten werden zusammengelegt.
     *
     * @return list<array{types:list<string>,title:string,url:string}>
     */
    private function legalLinkList(UserInterface $user): array
    {
        $links = [];
        $add   = static function (array $types, string $title, string $url) use (&$links): void {
            if (isset($links[$url])) {
                $links[$url]['types'] = array_values(array_unique([...$links[$url]['types'], ...$types]));
            } else {
                $links[$url] = ['types' => array_values(array_unique($types)), 'title' => $title, 'url' => $url];
            }
        };

        $imprint = self::legalUrl($this->getPreference(self::LEGAL_IMPRINT_SETTING));
        $privacy = self::legalUrl($this->getPreference(self::LEGAL_PRIVACY_SETTING));

        if ($imprint !== '' && $imprint === $privacy) {
            $add(['imprint', 'privacy'], I18N::translate('Impressum und Datenschutzerklärung'), $imprint);
        } else {
            if ($imprint !== '') {
                $add(['imprint'], I18N::translate('Impressum'), $imprint);
            }
            if ($privacy !== '') {
                $add(['privacy'], I18N::translate('Privacy policy'), $privacy);
            }
        }

        $module_service = Registry::container()->get(ModuleService::class);

        foreach ($module_service->all() as $module) {
            if ($module === $this || !is_callable([$module, 'legalLinks'])) {
                continue;
            }

            try {
                $entries = $module->legalLinks();
            } catch (Throwable) {
                continue;
            }

            foreach (is_array($entries) ? $entries : [] as $entry) {
                $types = is_array($entry) ? ($entry['types'] ?? null) : null;
                $title = is_array($entry) && is_string($entry['title'] ?? null) ? trim($entry['title']) : '';
                $url   = is_array($entry) && is_string($entry['url'] ?? null) ? self::legalUrl($entry['url']) : '';

                if (!is_array($types) || $types === [] || $title === '' || $url === '') {
                    continue;
                }

                if (array_filter($types, static fn (mixed $type): bool => !is_string($type) || trim($type) === '') !== []) {
                    continue;
                }

                $add(array_values($types), $title, $url);
            }
        }

        $core = $module_service->findByName('privacy-policy');

        if ($core instanceof ModuleFooterInterface) {
            foreach (Registry::container()->get(TreeService::class)->all() as $tree) {
                if (Compat::levelValue($core->accessLevel($tree, ModuleFooterInterface::class)) >= Compat::levelValue(Auth::accessLevel($tree, $user))) {
                    $all = ['module' => $core->name(), 'action' => 'Page', 'tree' => $tree->name()];

                    try {
                        $url = route('module', $all);
                    } catch (Throwable) {
                        $url = route(ModuleAction::class, $all);
                    }

                    $add(['privacy'], I18N::translate('Privacy policy'), $url);
                    break;
                }
            }
        }

        return array_values($links);
    }

    /**
     * Eine Adresse fuer legalLinks: vollstaendig, http oder https, ohne Leer- und Steuerzeichen - sonst ''.
     */
    private static function legalUrl(string $url): string
    {
        $url = trim($url);

        if ($url === '' || strlen($url) > 2000 || preg_match('/[\s\x00-\x1f\x7f"<>]/', $url) === 1) {
            return '';
        }

        $scheme = strtolower((string) parse_url($url, PHP_URL_SCHEME));

        return in_array($scheme, ['http', 'https'], true) && (string) parse_url($url, PHP_URL_HOST) !== '' ? $url : '';
    }

    /**
     * Namen der eingeschalteten Module, die dieser Benutzer in diesem Baum nutzen kann - damit eine App z. B. den Link
     * zur Datenschutzerklaerung nur zeigt, wenn es das Modul gibt. Module mit Zugriffsstufe (Menues, Reiter, Fusszeilen
     * ...) zaehlen nur, wenn die Stufe fuer den Benutzer reicht - dieselbe Pruefung wie ModuleService::findByComponent().
     *
     * @return list<string>
     */
    private function availableModules(Tree $tree, UserInterface $user): array
    {
        $module_service = Registry::container()->get(ModuleService::class);
        $user_level     = Compat::levelValue(Auth::accessLevel($tree, $user));

        return $module_service->all()
            ->filter(static fn (ModuleInterface $module): bool => $module_service->componentsWithAccess()
                ->filter(static fn (string $interface): bool => $module instanceof $interface)
                ->every(static fn (string $interface): bool => Compat::levelValue($module->accessLevel($tree, $interface)) >= $user_level))
            ->map(static fn (ModuleInterface $module): string => $module->name())
            ->sort()
            ->values()
            ->all();
    }

    /**
     * Eigene Erweiterung dieses Forks, nicht in api4webtrees: nur fuer webtrees-mobile 1.0.0. Ab 1.0.1 nimmt
     * die App die Kinder von parentFamilies ohne die Person selbst - entfernen, sobald 1.0.0 nicht mehr im
     * Umlauf ist.
     *
     * @return array<int,array<string,mixed>>
     */
    private function siblingsJson(Individual $individual): array
    {
        $family = $individual->childFamilies()->first();

        if (!$family instanceof Family) {
            return [];
        }

        $siblings = [];
        foreach ($family->children() as $child) {
            if ($child->xref() !== $individual->xref()) {
                $siblings[] = $this->personSummary($child, true);
            }
        }

        return $siblings;
    }

    /**
     * Eigene Erweiterung dieses Forks, nicht in api4webtrees: nur fuer webtrees-mobile 1.0.0 - Kinder, die ein
     * Elternteil (aus der primaeren Eltern-Familie) mit ANDEREN Partnern hat. Ab 1.0.1 zaehlt die App das aus
     * stepFamilies - entfernen, sobald 1.0.0 nicht mehr im Umlauf ist.
     *
     * @return array{father:int,mother:int}
     */
    private function extraChildrenByParent(Individual $individual): array
    {
        $family = $individual->childFamilies()->first();
        $result = ['father' => 0, 'mother' => 0];

        if (!$family instanceof Family) {
            return $result;
        }

        foreach (['father' => $family->husband(), 'mother' => $family->wife()] as $role => $parent) {
            if (!$parent instanceof Individual) {
                continue;
            }

            foreach ($parent->spouseFamilies() as $other_family) {
                if ($other_family->xref() !== $family->xref()) {
                    $result[$role] += $other_family->children()->count();
                }
            }
        }

        return $result;
    }

    /**
     * Alle Medienobjekte des Baums, neueste zuerst: ?page=<n>
     * Je Eintrag die verknuepften Personen (hoechstens drei Namen) - fuer die Fotouebersicht der App.
     * Ab Stufe 66: ?q=<Text> nur Medienobjekte, deren Titel oder Dateiname den Text enthaelt - dieselbe Suche wie
     * der Filter der Medienliste von webtrees (MediaListModule), zum Auswaehlen eines vorhandenen Bildes.
     */
    public function getMediaListAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $page   = max(1, Validator::queryParams($request)->integer('page', 1));
        $offset = ($page - 1) * self::MEDIA_PAGE_SIZE;

        // Eine Zeile mehr holen, um zu wissen, ob es eine weitere Seite gibt.
        $query  = trim(Validator::queryParams($request)->string('q', ''));
        $rows   = DB::table('media')
            ->where('m_file', '=', $tree->id())
            ->when($query !== '', static function (Builder $builder) use ($query): void {
                $like = '%' . addcslashes($query, '\\%_') . '%';

                $builder->whereIn('m_id', static function (Builder $sub) use ($like): void {
                    $sub->select('m_id')->from('media_file')->whereColumn('media_file.m_file', '=', 'media.m_file')
                        ->where(static function (Builder $either) use ($like): void {
                            $either->where('multimedia_file_refn', 'LIKE', $like)->orWhere('descriptive_title', 'LIKE', $like);
                        });
                });
            })
            ->orderByDesc('m_id')
            ->offset($offset)
            ->limit(self::MEDIA_PAGE_SIZE + 1)
            ->get()
            ->map(Registry::mediaFactory()->mapper($tree));

        $linked = Registry::container()->get(LinkedRecordService::class);
        $data   = [];

        foreach ($rows->slice(0, self::MEDIA_PAGE_SIZE) as $media) {
            if (!$media instanceof Media || !$media->canShow()) {
                continue;
            }

            $people = [];
            foreach ($linked->linkedIndividuals($media)->take(self::MEDIA_LIST_PEOPLE) as $individual) {
                if ($individual->canShowName()) {
                    $people[] = ['xref' => $individual->xref(), 'name' => $this->recordName($individual)];
                }
            }

            foreach ($this->mediaFilesJson($media) as $file) {
                $data[] = $file + ['people' => $people];
            }
        }

        return response([
            'page'     => $page,
            'nextPage' => $rows->count() > self::MEDIA_PAGE_SIZE ? $page + 1 : null,
            'data'     => $data,
        ] + ($query === '' ? [] : ['query' => $query]));
    }

    /**
     * Merkliste (ab Stufe 11): Personen, die sich der angemeldete Benutzer in diesem Baum gemerkt hat. Liegt als
     * Benutzereinstellung je Baum in webtrees (kein Modul, kein GEDCOM, keine Freigabe) und gilt fuer alle Clients.
     */
    public function getBookmarksAction(ServerRequestInterface $request): ResponseInterface
    {
        if (!Auth::check()) {
            return $this->error(403, 'not-logged-in');
        }

        $tree = Validator::attributes($request)->tree();
        $this->bookmarksMigrate($tree);

        // Ab Stufe 30 liegt die Merkliste in webtrees' Favoriten (Tabelle favorite, Block "Meine Favoriten" auf
        // "Meine Seite"); dazu die Favoriten des Stammbaums, die Verwalter fuer alle setzen.
        return response([
            'data'          => $this->favoritesJson($tree, Auth::id()),
            'treeFavorites' => $this->favoritesJson($tree, null),
        ]);
    }

    /**
     * Die Personen-Favoriten eines Benutzers (null = die des Stammbaums) als Personen mit Notiz.
     *
     * @return list<array<string,mixed>>
     */
    private function favoritesJson(Tree $tree, int|null $user_id): array
    {
        $query = DB::table('favorite')
            ->where('gedcom_id', '=', $tree->id())
            ->where('favorite_type', '=', 'INDI')
            ->orderBy('favorite_id');
        $user_id === null ? $query->whereNull('user_id') : $query->where('user_id', '=', $user_id);
        $data = [];

        foreach ($query->get() as $row) {
            $individual = Registry::individualFactory()->make((string) $row->xref, $tree);

            if ($individual instanceof Individual && $individual->canShow()) {
                $data[] = $this->personSummary($individual) + ['note' => (string) ($row->note ?? '')];
            }
        }

        return $data;
    }

    /**
     * Einmalig: die Merkliste aus der alten Benutzereinstellung (bis Stufe 29) in die Favoriten uebernehmen und die
     * Einstellung leeren. Vorhandene Favoriten bleiben, Doppelte entstehen nicht.
     */
    private function bookmarksMigrate(Tree $tree): void
    {
        $raw = $tree->getUserPreference(Auth::user(), self::BOOKMARKS_PREF);

        if ($raw === '') {
            return;
        }

        foreach (array_values(array_filter(explode(',', $raw))) as $xref) {
            if (Registry::individualFactory()->make($xref, $tree) instanceof Individual) {
                DB::table('favorite')->updateOrInsert(
                    ['gedcom_id' => $tree->id(), 'user_id' => Auth::id(), 'xref' => $xref],
                    ['favorite_type' => 'INDI', 'note' => ''],
                );
            }
        }
        $tree->setUserPreference(Auth::user(), self::BOOKMARKS_PREF, '');
    }

    /**
     * Jahrestage der naechsten Tage: ?days=<1..60> (Standard 14) - Geburts-, Heirats- und Todestage.
     * Nutzt den Kalenderdienst von webtrees; es erscheint nur, was der Benutzer sehen darf.
     */
    public function getAnniversariesAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree  = Validator::attributes($request)->tree();
        $days  = min(self::ANNIV_MAX_DAYS, max(1, Validator::queryParams($request)->integer('days', self::ANNIV_DEFAULT_DAYS)));
        // In webtrees 2.2 liefert timestampFactory()->now() ein Timestamp, das julianDay() kennt;
        // ab 2.3 kommt direkt ein CarbonImmutable, und dort wirft der Aufruf ("Method julianDay does
        // not exist."). Der Umweg ueber die Gregorianische Kalenderklasse, die webtrees ohnehin
        // mitbringt und im Kern selbst benutzt, laeuft auf beiden Fassungen.
        $now   = Registry::timestampFactory()->now();
        $today = (new GregorianCalendar())->ymdToJd((int) $now->format('Y'), (int) $now->format('n'), (int) $now->format('j'));

        $facts = Registry::container()->get(CalendarService::class)
            ->getEventsList($today, $today + $days - 1, 'BIRT MARR DEAT', false, 'anniv', $tree);

        // Grosse Baeume haben an jedem Tag Hunderte Jahrestage laengst Verstorbener (Leistungscheck 27.09.2026:
        // 50.000 Personen, 14 Tage = 5,5 MB in 4 s). Darum erst billig auswaehlen, dann nur die ersten ANNIV_LIMIT
        // ausfuehrlich beschreiben: je Tag Lebende zuerst, dann runde Jahrestage (25, 50, 75 ...), dann der Rest.
        $candidates = [];

        foreach ($facts as $fact) {
            $record = $fact->record();

            if ($fact->anniv <= 0 || !$record->canShow() || !$fact->canShow()) {
                continue;
            }

            $living = $record instanceof Individual
                ? !$record->isDead()
                : $record instanceof Family && $record->spouses()->every(static fn (Individual $spouse): bool => !$spouse->isDead());

            $candidates[] = [$fact->jd - $today, $living ? 0 : 1, $fact->anniv % self::ROUND_ANNIVERSARY_YEARS === 0 ? 0 : 1, $record->xref(), $fact];
        }

        usort($candidates, static fn (array $a, array $b): int => array_slice($a, 0, 4) <=> array_slice($b, 0, 4));

        $data = [];

        foreach (array_slice($candidates, 0, self::ANNIV_LIMIT) as [$in_days, , , , $fact]) {
            $record = $fact->record();
            $couple = [];

            if ($record instanceof Family) {
                foreach ($record->spouses() as $spouse) {
                    $couple[] = $this->personShort($spouse);
                }
            }

            $data[] = [
                'inDays'  => $in_days,
                'tag'     => $this->shortTag($fact->tag()),
                'label'   => $this->factLabel($fact),
                'years'   => $fact->anniv,
                'date'    => $this->dateJson($fact->date(), $fact->attribute('DATE')),
                'xref'    => $record->xref(),
                'name'    => $this->recordName($record),
                'person'  => $record instanceof Individual ? $this->personShort($record) : null,
                'couple'  => $couple,
            ];
        }

        // Innerhalb eines Tages alphabetisch nach Namen.
        usort($data, static fn (array $a, array $b): int => [$a['inDays'], $a['name']] <=> [$b['inDays'], $b['name']]);

        return response(['days' => $days, 'data' => $data, 'total' => count($candidates), 'more' => count($candidates) > count($data)]);
    }

    /**
     * Kalender (ab Stufe 58): ?view=day|month|year&year=1890&month=3&day=12[&events=BIRT MARR][&of=living|recent][&sex=M|F]
     *
     * Wie die Kalenderseite von webtrees und mit denselben Funktionen (CalendarService): day - die Jahrestage, die auf
     * diesen Tag fallen; month - dasselbe fuer jeden Tag des Monats, Ereignisse ohne gueltigen Tag unter day 0 ("Tag
     * nicht gesetzt"); year - die Ereignisse, die in diesem Jahr stattfanden (years ist dann 0, day null). events
     * waehlt die Ereignisse (ohne Angabe alle ausser denen, die webtrees auslaesst: Wohnort, Volkszaehlung, Notiz ...),
     * of nur Lebende (living) oder nur die letzten 100 Jahre (recent), sex nur ein Geschlecht (gilt fuer Personen).
     * Gregorianischer Kalender; ein Ereignis, das in einem anderen Kalender notiert ist, steht an seinem Tag.
     *
     * Die Eintraege haben die Form von Anniversaries, mit day statt inDays, in der Reihenfolge Tag, Datum des
     * Ereignisses. Tag und Jahr: hoechstens CALENDAR_LIMIT. Monat: hoechstens CALENDAR_DAY_LIMIT je Tag, perDay nennt
     * je Tag die volle Zahl. total und more sagen, ob es mehr gab.
     */
    public function getCalendarAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $params = Validator::queryParams($request);
        $now    = Registry::timestampFactory()->now();
        $view   = $params->string('view', 'day');
        $year   = $params->integer('year', (int) $now->format('Y'));
        $month  = $params->integer('month', (int) $now->format('n'));
        $day    = $params->integer('day', (int) $now->format('j'));
        $of     = $params->string('of', '');
        $sex    = $params->string('sex', '');
        $events = trim((string) preg_replace('/[^_A-Z ]+/', ' ', strtoupper($params->string('events', ''))));

        $calendar = new GregorianCalendar();

        if (
            !in_array($view, ['day', 'month', 'year'], true) || !in_array($of, ['', 'living', 'recent'], true) || !in_array($sex, ['', 'M', 'F'], true)
            || $year < 1 || $year > 9999 || $month < 1 || $month > 12 || $day < 1 || $day > $calendar->daysInMonth($year, $month)
        ) {
            return $this->error(400, 'invalid-value');
        }

        $service = Registry::container()->get(CalendarService::class);
        // [Tag, Fakt] - Tag 0: ohne gueltigen Tag (Monatsansicht), null: Jahresansicht
        $found = [];

        if ($view === 'year') {
            foreach ($service->getCalendarEvents($calendar->ymdToJd($year, 1, 1), $calendar->ymdToJd($year, 12, 31), $events, $tree, $of, $sex) as $fact) {
                $found[] = [null, $fact];
            }
        } elseif ($view === 'day') {
            foreach ($service->getAnniversaryEvents($calendar->ymdToJd($year, $month, $day), $events, $tree, $of, $sex) as $fact) {
                $found[] = [$day, $fact];
            }
        } else {
            for ($d = 1, $last = $calendar->daysInMonth($year, $month); $d <= $last; $d++) {
                foreach ($service->getAnniversaryEvents($calendar->ymdToJd($year, $month, $d), $events, $tree, $of, $sex) as $fact) {
                    // Wie die Monatsansicht von webtrees: ein Tag, den es im Kalender des Ereignisses gibt, sonst "Tag nicht gesetzt".
                    $own     = $fact->date()->minimumDate();
                    $found[] = [$own->day >= 1 && $own->day <= $own->daysInMonth() ? $d : 0, $fact];
                }
            }
        }

        // Erst billig auswaehlen und ordnen, dann nur die ersten CALENDAR_LIMIT ausfuehrlich beschreiben.
        $candidates = [];

        foreach ($found as [$on_day, $fact]) {
            $record = $fact->record();

            if (!$record->canShow() || !$fact->canShow()) {
                continue;
            }

            // Derselbe Fakt kommt mehrfach, wenn Anfang und Ende eines Zeitraums oder zwei Kalender treffen.
            $candidates[$record->xref() . '|' . $fact->id() . '|' . $on_day] ??= [$on_day === 0 ? 99 : (int) $on_day, $fact->date()->minimumJulianDay(), $record->xref(), $on_day, $fact];
        }

        $candidates = array_values($candidates);
        usort($candidates, static fn (array $a, array $b): int => array_slice($a, 0, 3) <=> array_slice($b, 0, 3));

        $per_day = [];

        if ($view === 'month') {
            // Je Tag begrenzen, nicht je Antwort: der Monat bleibt bis zum letzten Tag vollstaendig. Wo ein Tag mehr hat,
            // bleiben wie in Anniversaries zuerst die Lebenden, dann die runden Jahrestage (25, 50 ...), dann die aeltesten
            // Ereignisse; perDay nennt je Tag die volle Zahl, den ganzen Tag liefert view=day.
            $by_day = [];

            foreach ($candidates as $candidate) {
                $by_day[$candidate[0]][] = $candidate;
            }

            $chosen = [];

            foreach ($by_day as $entries) {
                $per_day[] = ['day' => $entries[0][3], 'total' => count($entries)];

                if (count($entries) > self::CALENDAR_DAY_LIMIT) {
                    $ranked = [];

                    foreach ($entries as $entry) {
                        $record = $entry[4]->record();
                        $living = $record instanceof Individual
                            ? !$record->isDead()
                            : $record instanceof Family && $record->spouses()->every(static fn (Individual $spouse): bool => !$spouse->isDead());
                        $round    = $entry[4]->anniv > 0 && $entry[4]->anniv % self::ROUND_ANNIVERSARY_YEARS === 0;
                        $ranked[] = [$living ? 0 : 1, $round ? 0 : 1, $entry[1], $entry[2], $entry];
                    }

                    usort($ranked, static fn (array $a, array $b): int => array_slice($a, 0, 4) <=> array_slice($b, 0, 4));
                    $entries = array_map(static fn (array $r): array => $r[4], array_slice($ranked, 0, self::CALENDAR_DAY_LIMIT));
                    usort($entries, static fn (array $a, array $b): int => array_slice($a, 0, 3) <=> array_slice($b, 0, 3));
                }

                $chosen = [...$chosen, ...$entries];
            }
        } else {
            $chosen = array_slice($candidates, 0, self::CALENDAR_LIMIT);
        }

        $data = [];

        foreach ($chosen as [, , , $on_day, $fact]) {
            $record = $fact->record();
            $couple = [];

            if ($record instanceof Family) {
                foreach ($record->spouses() as $spouse) {
                    $couple[] = $this->personShort($spouse);
                }
            }

            $data[] = [
                'day'    => $on_day,
                'tag'    => $this->shortTag($fact->tag()),
                'label'  => $this->factLabel($fact),
                'years'  => (int) $fact->anniv,
                'date'   => $this->dateJson($fact->date(), $fact->attribute('DATE')),
                'xref'   => $record->xref(),
                'name'   => $this->recordName($record),
                'person' => $record instanceof Individual ? $this->personShort($record) : null,
                'couple' => $couple,
            ];
        }

        return response([
            'view'  => $view,
            'year'  => $year,
            'month' => $view === 'year' ? null : $month,
            'day'   => $view === 'day' ? $day : null,
            'data'   => $data,
            'perDay' => $per_day,
            'total'  => count($candidates),
            'more'   => count($candidates) > count($data),
        ]);
    }

    /**
     * Ab Stufe 61: die historischen Ereignisse zwischen Geburt und Tod der Person aus den dafuer eingeschalteten Modulen
     * von webtrees (britische Monarchen, US-Praesidenten ...), wie sie der Reiter "Fakten und Ereignisse" einmischt -
     * ausgewaehlt vom Dienst des Kerns, nach Datum sortiert. Leer, wenn kein solches Modul eingeschaltet ist.
     *
     * @return array<int,array<string,mixed>>
     */
    private function historicEventsJson(Individual $individual): array
    {
        if (!$individual->canShow()) {
            return [];
        }

        return Registry::container()->get(IndividualFactsService::class)->historicFacts($individual)
            ->sort(static fn (Fact $a, Fact $b): int => $a->date()->julianDay() <=> $b->date()->julianDay())
            ->map(fn (Fact $fact): array => [
                'tag'   => $this->shortTag($fact->tag()),
                'label' => $this->factLabel($fact),
                'value' => $this->plainLines($fact->value()),
                'type'  => $this->plainLines($fact->attribute('TYPE')),
                'date'  => $this->dateJson($fact->date()),
                'place' => $this->placeJson($fact->place(), null, null),
                'note'  => $this->plainLines($fact->attribute('NOTE')),
                'source' => $fact->attribute('SOUR'),
            ])
            ->values()
            ->all();
    }

    /**
     * Statistik des Baums (ab Stufe 59): die Zahlen des Diagramms "Statistik" von webtrees - Personen nach Geschlecht
     * und lebend/verstorben, Geburten, Todesfaelle, Heiraten und Scheidungen (Summe und je Jahrhundert), Familien und
     * Kinder, Datensaetze je Art.
     *
     * Gezaehlt wird mit der Zaehlklasse des Kerns (StatisticsData) und damit wie dort: alle Datensaetze des Baums, auch
     * die, die der Benutzer nicht sehen darf - Namen oder Daten einzelner Personen nennt die Antwort nicht. Wie im Kern
     * nur, wenn das Diagramm "Statistik" fuer den Benutzer freigegeben ist (sonst chart-disabled).
     */
    public function getStatisticsAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree  = Validator::attributes($request)->tree();
        $chart = Registry::container()->get(ModuleService::class)
            ->findByComponent(ModuleChartInterface::class, $tree, Auth::user())
            ->first(static fn ($module): bool => $module instanceof StatisticsChartModule);

        if ($chart === null) {
            return $this->error(403, 'chart-disabled');
        }

        $data = new StatisticsData($tree, Registry::container()->get(UserService::class));

        // Ab Stufe 61: die uebrigen Zahlen der Seite, in den drei Teilen, in denen der Kern sie nachlaedt
        $part = Validator::queryParams($request)->string('part', '');

        if ($part !== '') {
            $answer = match ($part) {
                'individuals' => $this->statisticsIndividuals($tree, $data),
                'families'    => $this->statisticsFamilies($tree, $data),
                'other'       => $this->statisticsOther($tree, $data),
                default       => null,
            };

            return $answer === null ? $this->error(400, 'invalid-value') : response(['part' => $part] + $answer);
        }

        // Das Geschlecht nicht ueber countIndividualsBySex(): die Funktion nimmt in webtrees 2.2 einen Text, in 2.3 ein Enum.
        $by_sex = DB::table('individuals')
            ->where('i_file', '=', $tree->id())
            ->groupBy(['i_sex'])
            ->selectRaw('i_sex, COUNT(*) AS n')
            ->pluck('n', 'i_sex');

        $total   = $data->countIndividuals();
        $males   = (int) ($by_sex['M'] ?? 0);
        $females = (int) ($by_sex['F'] ?? 0);

        return response([
            'individuals' => [
                'total'    => $total,
                'males'    => $males,
                'females'  => $females,
                'unknown'  => max(0, $total - $males - $females),
                'living'   => $data->countIndividualsLiving(),
                'deceased' => $data->countIndividualsDeceased(),
            ],
            'events' => [
                'births'             => $data->countIndividualsWithEvents(['BIRT']),
                'deaths'             => $data->countIndividualsWithEvents(['DEAT']),
                'marriages'          => $data->countFamiliesWithEvents(['MARR']),
                'divorces'           => $data->countFamiliesWithEvents(['DIV']),
                'birthsByCentury'    => $this->eventsByCentury($tree, $data, 'BIRT'),
                'deathsByCentury'    => $this->eventsByCentury($tree, $data, 'DEAT'),
                'marriagesByCentury' => $this->eventsByCentury($tree, $data, 'MARR'),
            ],
            'families' => [
                'total'           => $data->countFamilies(),
                'withoutChildren' => $data->countFamiliesWithNoChildren(),
                'averageChildren' => round($data->averageChildrenPerFamily(), 2),
            ],
            'records' => [
                'total'        => $data->countAllRecords(),
                'sources'      => $data->countSources(),
                'notes'        => $data->countNotes(),
                'repositories' => $data->countRepositories(),
                'media'        => $data->countMedia(),
                'places'       => $data->countAllPlaces(),
            ],
        ]);
    }

    /**
     * Ereignisse je Jahrhundert: Anzahl und Bezeichnung von StatisticsData::countEventsByCentury(), dazu das Jahrhundert
     * als Zahl (der Kern nennt nur die uebersetzte Bezeichnung). Die Zahl kommt aus derselben Abfrage wie dort - gleiche
     * Auswahl, gleiche Reihenfolge -, darum passen beide Listen Zeile fuer Zeile zusammen; wo nicht, bleibt century null.
     *
     * @return array<int,array{century:int|null,label:string,count:int}>
     */
    private function eventsByCentury(Tree $tree, StatisticsData $data, string $event): array
    {
        $rows    = $data->countEventsByCentury($event);
        $numbers = DB::table('dates')
            ->where('d_file', '=', $tree->id())
            ->where('d_fact', '=', $event)
            ->whereIn('d_type', ['@#DGREGORIAN@', '@#DJULIAN@'])
            ->where('d_year', '<>', 0)
            ->selectRaw('ROUND((d_year + 49) / 100, 0) AS century, COUNT(*) AS total')
            ->groupBy(['century'])
            ->orderBy('century')
            ->get()
            ->map(static fn (object $row): array => [(int) $row->century, (int) $row->total])
            ->all();

        $same = count($rows) === count($numbers);
        $out  = [];

        foreach ($rows as $i => [$label, $count]) {
            $out[] = [
                'century' => $same && $numbers[$i][1] === (int) $count ? $numbers[$i][0] : null,
                'label'   => $this->plain((string) $label),
                'count'   => (int) $count,
            ];
        }

        return $out;
    }

    /**
     * Eine Familie: ?xref=F123
     */
    public function getFamilyAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $family = Registry::familyFactory()->make($this->xref($request), $tree);

        $denied = $this->denyShow($family);

        if ($denied !== null) {
            return $denied;
        }

        return response($this->familyJson($family, null) + ['canEdit' => $family->canEdit(), 'media' => $this->mediaJson($family), 'tasks' => $this->tasksJson($family), 'lastChange' => $this->lastChangeJson($family)]);
    }

    /**
     * Ahnentafel: ?xref=I123&generations=4  (Kekule-Nummern: 1 = Proband, 2 = Vater, 3 = Mutter ...)
     * &siblings=1 (ab Stufe 15): je Vorfahr seine Geschwister aus derselben Elternfamilie, als Kurzfassung.
     */
    public function getPedigreeAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree        = Validator::attributes($request)->tree();
        $generations = min(self::MAX_PEDIGREE_GEN, max(1, Validator::queryParams($request)->integer('generations', 4)));
        $root        = Registry::individualFactory()->make($this->xref($request), $tree);

        $denied = $this->denyShow($root);

        if ($denied !== null) {
            return $denied;
        }

        /** @var array<int,Individual> $ancestors */
        $ancestors = [1 => $root];
        $last      = 2 ** $generations - 1;

        for ($n = 1; $n * 2 <= $last; $n++) {
            if (!isset($ancestors[$n])) {
                continue;
            }

            $family = $ancestors[$n]->childFamilies()->first();

            if ($family instanceof Family) {
                if ($family->husband() instanceof Individual) {
                    $ancestors[$n * 2] = $family->husband();
                }
                if ($family->wife() instanceof Individual) {
                    $ancestors[$n * 2 + 1] = $family->wife();
                }
            }
        }

        $with_siblings = Validator::queryParams($request)->boolean('siblings', false);
        // Bei Ahnenschwund steht dieselbe Person mehrfach in der Tafel - ihre Geschwister nur einmal zusammenstellen.
        $siblings = [];

        // hasParents: damit die App an der obersten Reihe ein "weiter nach oben"-Symbol zeigen kann.
        $data = [];
        foreach ($ancestors as $n => $individual) {
            $family = $individual->canShow() ? $individual->childFamilies()->first() : null;
            $entry  = [
                'n'          => $n,
                'person'     => $this->personSummary($individual),
                'hasParents' => $family instanceof Family && ($family->husband() instanceof Individual || $family->wife() instanceof Individual),
                // Ab Stufe 64: die Heirat der Eltern (des Paars 2n und 2n+1), wie families[].marriage bei den Nachkommen
                'parentsMarriage' => $family instanceof Family && $family->canShow()
                    ? $this->eventJson($family->getMarriageDate(), $family->getMarriagePlace(), '', false, $this->eventCoordinates($family, Gedcom::MARRIAGE_EVENTS, $family->getMarriagePlace()))
                    : null,
            ];

            if ($with_siblings) {
                // Dieselbe Familie wie fuer die Eltern oben - Halbgeschwister gehoeren nicht dazu.
                $entry['siblings'] = $siblings[$individual->xref()] ??= $family instanceof Family
                    ? $family->children()
                        ->filter(static fn (Individual $child): bool => $child->xref() !== $individual->xref())
                        ->map(fn (Individual $child): array => $this->personSummary($child))
                        ->values()
                        ->all()
                    : [];
            }

            $data[] = $entry;
        }

        return response([
            'root'        => $root->xref(),
            'generations' => $generations,
            'ancestors'   => $data,
        ]);
    }

    /**
     * Verwandtschaft zweier Personen (ab Stufe 13): ?xref1=I1&xref2=I2[&ancestors=1][&recursion=N]
     *
     * Wie das Diagramm "Verwandtschaft" von webtrees: kuerzeste Wege ueber die Familien (Dijkstra ueber FAMS/FAMC),
     * hoechstens MAX_RELATIONSHIP_PATHS davon. Bei Ahnenschwund gibt es mehrere gleich kurze Wege. Je Weg die Schritte
     * von xref1 nach xref2 - relation: was die Person des Schritts fuer die vorige ist -, die Bezeichnung ("Cousine"),
     * wie webtrees sie fuer xref2 aus Sicht von xref1 bildet, und die gemeinsamen Vorfahren am Scheitel des Wegs.
     *
     * Datenschutz wie im Diagramm: das Diagramm muss fuer den Benutzer freigegeben sein, beide Personen sichtbar (oder
     * die Baumeinstellung "private Verwandtschaften zeigen" an). Personen unterwegs erscheinen, wie im Diagramm, als
     * Kurzfassung - fuer nicht sichtbare also "Privat" ohne Daten. "Nur ueber Vorfahren" des Baums gilt auch hier.
     *
     * Ab Stufe 54 recursion=N: auch Umwege, wie "Alle moeglichen Beziehungen finden" im Diagramm - N ist die Zahl der
     * Familien, die die Suche gleichzeitig umgehen darf, begrenzt durch die Baumeinstellung RELATIONSHIP_RECURSION.
     * Ohne Angabe 0: nur die kuerzesten Wege, wie bisher. Dann hoechstens MAX_RELATIONSHIP_DETOUR_PATHS Wege.
     */
    public function getRelationshipAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $params = Validator::queryParams($request);
        $first  = Registry::individualFactory()->make($params->isXref()->string('xref1'), $tree);
        $second = Registry::individualFactory()->make($params->isXref()->string('xref2'), $tree);

        $chart = Registry::container()->get(ModuleService::class)
            ->findByComponent(ModuleChartInterface::class, $tree, Auth::user())
            ->first(static fn ($module): bool => $module instanceof RelationshipsChartModule);

        if ($chart === null) {
            return $this->error(403, 'chart-disabled');
        }

        if ($first === null || $second === null) {
            return $this->error(404, 'not-found');
        }

        $show_private = $tree->getPreference('SHOW_PRIVATE_RELATIONSHIPS') === '1';

        if (!$show_private && (!$first->canShow() || !$second->canShow())) {
            return $this->error(403, 'private');
        }

        $ancestors = $tree->getPreference('RELATIONSHIP_ANCESTORS', RelationshipsChartModule::DEFAULT_ANCESTORS) === '1'
            || $params->boolean('ancestors', false);

        $max_recursion = max(0, (int) $tree->getPreference('RELATIONSHIP_RECURSION', RelationshipsChartModule::DEFAULT_RECURSION));
        // Eigener Validator: an $params haengt noch die Regel isXref() der beiden Kennungen.
        $recursion     = min($max_recursion, max(0, Validator::queryParams($request)->integer('recursion', 0)));
        $limit         = $recursion > 0 ? self::MAX_RELATIONSHIP_DETOUR_PATHS : self::MAX_RELATIONSHIP_PATHS;
        $cut           = false;

        $all   = $first->xref() === $second->xref() ? [[$first->xref()]] : $this->relationshipPaths($first, $second, $ancestors, $recursion, $limit + 1, $cut);
        $paths = [];

        foreach ($all as $path) {
            $json = $this->relationshipPathJson($tree, $path);

            // Wie im Diagramm: ein Weg, dessen Glieder sich nicht zuordnen lassen, faellt weg.
            if ($json !== null) {
                $paths[] = $json;
            }

            if (count($paths) === $limit) {
                break;
            }
        }

        return response([
            'xref1'     => $first->xref(),
            'xref2'     => $second->xref(),
            'ancestors' => $ancestors,
            'paths'     => $paths,
            'more'      => $cut || count($all) > count($paths),
            'recursion'    => $recursion,
            'maxRecursion' => $max_recursion,
        ]);
    }

    /**
     * Die kuerzesten Wege von $first zu $second als abwechselnde Liste Person, Familie, Person ... - Graph und Suche
     * wie in RelationshipsChartModule::calculateRelationships() (dort privat, deshalb hier nachgebaut).
     *
     * Mit $recursion > 0 auch Umwege, in der Reihenfolge des Diagramms: fuer jeden gefundenen Weg wird der Reihe nach
     * eine seiner Familien gesperrt und neu gesucht; $recursion ist die Zahl der zugleich gesperrten Familien. Jede
     * Sperrliste loest eine Suche ueber den ganzen Baum aus - darum endet die Suche, sobald $stop Wege gefunden sind,
     * spaetestens nach MAX_RELATIONSHIP_SEARCHES Sperrlisten ($cut wird dann true).
     *
     * @return list<list<string>>
     */
    private function relationshipPaths(Individual $first, Individual $second, bool $ancestors, int $recursion = 0, int $stop = PHP_INT_MAX, bool &$cut = false): array
    {
        $tree_id = $first->tree()->id();
        $rows    = DB::table('link')
            ->where('l_file', '=', $tree_id)
            ->whereIn('l_type', ['FAMS', 'FAMC'])
            ->select(['l_from', 'l_to'])
            ->get();

        $keep    = $ancestors ? array_flip($this->relationshipAncestors($first->xref(), $second->xref(), $tree_id)) : [];
        $exclude = $ancestors ? array_flip($this->commonSpouseFamilies($first->xref(), $second->xref(), $tree_id)) : [];

        $graph = [];

        foreach ($rows as $row) {
            if (!$ancestors || isset($keep[$row->l_from]) && !isset($exclude[$row->l_to])) {
                $graph[$row->l_from][$row->l_to] = 1;
                $graph[$row->l_to][$row->l_from] = 1;
            }
        }

        if (!isset($graph[$first->xref()], $graph[$second->xref()])) {
            return [];
        }

        $dijkstra = new Dijkstra($graph);
        $paths    = [];
        $queue    = [];
        $tried    = [];
        $done     = 0;

        foreach ($dijkstra->shortestPaths($first->xref(), $second->xref()) as $shortest) {
            $queue[] = ['path' => $shortest, 'exclude' => []];

            // Jeden Weg der Schlange einmal ansehen; Umwege haengen sich hinten an.
            for (; $done < count($queue); $done++) {
                $next = $queue[$done];
                // Die Bibliothek macht aus Kennungen wie "123" Zahlen.
                $path = array_map(static fn ($xref): string => (string) $xref, $next['path']);

                $paths[implode('-', $path)] = $path;

                if ($recursion > 0 && count($paths) >= $stop) {
                    break 2;
                }

                // Fuer jede Familie des Wegs (von hinten): sperren und neu suchen.
                for ($n = count($path) - 2; $n >= 1; $n -= 2) {
                    $exclude = $next['exclude'];

                    if (count($exclude) >= $recursion) {
                        continue;
                    }

                    $exclude[] = $path[$n];
                    sort($exclude);
                    $key = implode('-', $exclude);

                    // Jede Sperrliste nur einmal.
                    if (isset($tried[$key])) {
                        continue;
                    }

                    $tried[$key] = true;

                    // Obergrenze der Suchlaeufe: was bis dahin gefunden ist, gilt; "more" meldet den Abbruch.
                    if (count($tried) > self::MAX_RELATIONSHIP_SEARCHES) {
                        $cut = true;

                        break 3;
                    }

                    foreach ($dijkstra->shortestPaths($first->xref(), $second->xref(), $exclude) as $detour) {
                        $queue[] = ['path' => $detour, 'exclude' => $exclude];
                    }
                }
            }
        }

        return array_values($paths);
    }

    /**
     * Beide Personen und alle ihre Vorfahren (wie allAncestors() im Diagramm).
     *
     * @return list<string>
     */
    private function relationshipAncestors(string $xref1, string $xref2, int $tree_id): array
    {
        $found = [$xref1 => true, $xref2 => true];
        $queue = [$xref1, $xref2];

        while ($queue !== []) {
            $parents = DB::table('link AS l1')
                ->join('link AS l2', static function (JoinClause $join): void {
                    $join
                        ->on('l1.l_to', '=', 'l2.l_to')
                        ->on('l1.l_file', '=', 'l2.l_file');
                })
                ->where('l1.l_file', '=', $tree_id)
                ->where('l1.l_type', '=', 'FAMC')
                ->where('l2.l_type', '=', 'FAMS')
                ->whereIn('l1.l_from', $queue)
                ->pluck('l2.l_from');

            $queue = [];

            foreach ($parents as $parent) {
                if (!isset($found[$parent])) {
                    $found[$parent] = true;
                    $queue[]        = $parent;
                }
            }
        }

        return array_map(static fn ($xref): string => (string) $xref, array_keys($found));
    }

    /**
     * Familien, in denen beide Personen Partner sind (wie excludeFamilies() im Diagramm).
     *
     * @return list<string>
     */
    private function commonSpouseFamilies(string $xref1, string $xref2, int $tree_id): array
    {
        return DB::table('link AS l1')
            ->join('link AS l2', static function (JoinClause $join): void {
                $join
                    ->on('l1.l_to', '=', 'l2.l_to')
                    ->on('l1.l_type', '=', 'l2.l_type')
                    ->on('l1.l_file', '=', 'l2.l_file');
            })
            ->where('l1.l_file', '=', $tree_id)
            ->where('l1.l_type', '=', 'FAMS')
            ->where('l1.l_from', '=', $xref1)
            ->where('l2.l_from', '=', $xref2)
            ->pluck('l1.l_to')
            ->map(static fn ($xref): string => (string) $xref)
            ->all();
    }

    /**
     * Ein Weg als JSON. null, wenn eine Familie des Wegs ihre Glieder nicht (mehr) enthaelt.
     *
     * @param list<string> $path Person, Familie, Person ...
     *
     * @return array<string,mixed>|null
     */
    private function relationshipPathJson(Tree $tree, array $path): array|null
    {
        $codes = [
            'HUSB-HUSB' => ['husband', 'wife', 'spouse'], 'HUSB-WIFE' => ['husband', 'wife', 'spouse'],
            'WIFE-HUSB' => ['husband', 'wife', 'spouse'], 'WIFE-WIFE' => ['husband', 'wife', 'spouse'],
            'HUSB-CHIL' => ['son', 'daughter', 'child'],  'WIFE-CHIL' => ['son', 'daughter', 'child'],
            'CHIL-HUSB' => ['father', 'mother', 'parent'], 'CHIL-WIFE' => ['father', 'mother', 'parent'],
            'CHIL-CHIL' => ['brother', 'sister', 'sibling'],
        ];

        $first  = Registry::individualFactory()->make($path[0], $tree);
        $nodes  = [$first];
        $steps  = [['person' => $this->personSummary($first), 'relation' => null, 'birthOrder' => null, 'family' => null]];
        // Gemeinsame Vorfahren: wo der Weg vom Hinauf (Eltern) ins Hinab (Kinder, Geschwister) wechselt. Nur bei
        // Blutsverwandtschaft - geht der Weg ueber einen Ehepartner, gibt es keine gemeinsamen Vorfahren.
        $peak   = [];
        $upward = false;
        $inlaw  = false;

        for ($i = 1, $count = count($path); $i < $count; $i += 2) {
            $family = Registry::familyFactory()->make($path[$i], $tree);
            $next   = Registry::individualFactory()->make($path[$i + 1], $tree);

            if (!$family instanceof Family || !$next instanceof Individual) {
                return null;
            }

            $role1 = $this->familyRole($family, $path[$i - 1]);
            $role2 = $this->familyRole($family, $path[$i + 1]);
            $set   = $codes[$role1 . '-' . $role2] ?? null;

            if ($set === null) {
                return null;
            }

            $relation = $set[match ($this->sexCode($next)) { 'M' => 0, 'F' => 1, default => 2 }];

            if ($set[0] === 'father') {
                $upward = true;
            } elseif ($set[0] === 'husband') {
                $inlaw = true;
            } elseif ($set[0] === 'brother' && $peak === []) {
                // Geschwister: die Eltern der gemeinsamen Familie
                $peak   = array_values(array_filter([$this->familyMember($family, 'HUSB'), $this->familyMember($family, 'WIFE')]));
                $upward = false;
            } elseif ($set[0] === 'son' && $upward && $peak === []) {
                // hinauf bis zu einer Person, von dort in einer anderen Familie hinab (Halbgeschwister-Linie)
                $peak   = [$path[$i - 1]];
                $upward = false;
            }

            $nodes[] = $family;
            $nodes[] = $next;
            // Ab Stufe 54: bei Geschwistern, ob die Person aelter oder juenger ist als die davor (oder ihr Zwilling) -
            // wie an der Linie im Diagramm des Kerns.
            $previous = Registry::individualFactory()->make($path[$i - 1], $tree);
            $order    = $set[0] === 'brother' && $previous instanceof Individual ? $this->birthOrder($previous, $next) : null;
            $steps[]  = ['person' => $this->personSummary($next), 'relation' => $relation, 'birthOrder' => $order, 'family' => $family->xref()];
        }

        // Nur hinauf: xref2 ist selbst Vorfahr von xref1.
        if ($peak === [] && $upward) {
            $peak = [$path[count($path) - 1]];
        }

        // Nur hinab: xref1 ist Vorfahr von xref2.
        if ($peak === [] && count($path) > 1 && !$inlaw && !$upward) {
            $peak = [$path[0]];
        }

        return [
            'name'            => $this->plain(Registry::container()->get(RelationshipService::class)->nameFromPath($nodes, I18N::language())),
            'commonAncestors' => $inlaw ? [] : $peak,
            'steps'           => $steps,
        ];
    }

    /**
     * Ist $to aelter oder juenger als $from, oder ihr Zwilling? Dieselbe Regel wie RelationshipService::
     * legacyNameAlgorithm() des Kerns, mit der das Diagramm "Beziehungen" die Linie zwischen Geschwistern beschriftet:
     * verglichen wird getBirthDate() (Geburt, sonst Taufe); Zwilling bei weniger als zwei Tagen Abstand und Tagesangabe
     * auf beiden Seiten; null ohne Datum oder wenn sich die Zeitraeume ueberschneiden.
     */
    private function birthOrder(Individual $from, Individual $to): string|null
    {
        $dob1 = $from->getBirthDate();
        $dob2 = $to->getBirthDate();

        if (!$dob1->isOK() || !$dob2->isOK()) {
            return null;
        }

        if (abs($dob1->julianDay() - $dob2->julianDay()) < 2 && $dob1->minimumDate()->day > 0 && $dob2->minimumDate()->day > 0) {
            return 'twin';
        }

        if ($dob1->maximumJulianDay() < $dob2->minimumJulianDay()) {
            return 'younger';
        }

        if ($dob1->minimumJulianDay() > $dob2->maximumJulianDay()) {
            return 'older';
        }

        return null;
    }

    /** HUSB, WIFE oder CHIL - wie die Person in der Familie steht ('' wenn gar nicht). */
    private function familyRole(Family $family, string $xref): string
    {
        return preg_match('/\n1 (HUSB|WIFE|CHIL) @' . preg_quote($xref, '/') . '@/', $family->gedcom(), $match) === 1 ? $match[1] : '';
    }

    private function familyMember(Family $family, string $tag): string|null
    {
        return preg_match('/\n1 ' . $tag . ' @([^@]+)@/', $family->gedcom(), $match) === 1 ? $match[1] : null;
    }

    /**
     * Nachkommen als Baum: ?xref=I123&generations=3
     */
    public function getDescendantsAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree        = Validator::attributes($request)->tree();
        $generations = min(self::MAX_DESCENDANTS_GEN, max(1, Validator::queryParams($request)->integer('generations', 3)));
        $root        = Registry::individualFactory()->make($this->xref($request), $tree);

        $denied = $this->denyShow($root);

        if ($denied !== null) {
            return $denied;
        }

        return response([
            'root'        => $root->xref(),
            'generations' => $generations,
            'tree'        => $this->descendantsJson($root, $generations),
        ]);
    }

    /**
     * Der ganze sichtbare Baum fuer Listen und Buecher (ab Stufe 17): ?page=<n>
     *
     * Erst alle Personen, dann alle Familien, je Seite EXPORT_PAGE_SIZE Datensaetze. Verknuepft wird nur ueber
     * Kennungen (famc, fams, husband, wife, children) - der Client setzt den Baum selbst zusammen. total nennt die
     * Datensaetze insgesamt (fuer eine Fortschrittsanzeige); eine Seite kann weniger enthalten, wenn der Benutzer
     * einzelne nicht sehen darf. lastChange wie in Info: aendert er sich waehrend des Abrufs, von vorn beginnen.
     *
     * Datenschutz macht webtrees selbst: wer in einer Familie erscheint und welche Familien einer Person
     * sichtbar sind, kommt aus husband(), wife(), children(), childFamilies(), spouseFamilies() - mit der
     * Baumeinstellung "private Verwandtschaften zeigen" also wie in den Diagrammen. Personen und Familien, die nur
     * so verknuepft, aber nicht sichtbar sind, kommen als Platzhalter ohne Fakten und Medien (private: true).
     */
    public function getExportAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $page   = max(1, Validator::queryParams($request)->integer('page', 1));
        $offset = ($page - 1) * self::EXPORT_PAGE_SIZE;

        // Dieselbe Stufe, die webtrees fuer Verknuepfungen nimmt (siehe Individual::childFamilies()).
        $link_level = $tree->getPreference('SHOW_PRIVATE_RELATIONSHIPS') === '1' ? Compat::hidden() : Auth::accessLevel($tree);

        $individual_count = DB::table('individuals')->where('i_file', '=', $tree->id())->count();
        $family_count     = DB::table('families')->where('f_file', '=', $tree->id())->count();

        $individuals = [];
        $families    = [];

        if ($offset < $individual_count) {
            $rows = DB::table('individuals')
                ->where('i_file', '=', $tree->id())
                ->orderBy('i_id')
                ->offset($offset)
                ->limit(self::EXPORT_PAGE_SIZE)
                ->get()
                ->map(Registry::individualFactory()->mapper($tree));

            foreach ($rows as $individual) {
                if ($individual instanceof Individual && $individual->canShowName($link_level)) {
                    $individuals[] = $this->exportIndividualJson($individual);
                }
            }
        }

        $family_offset = max(0, $offset - $individual_count);
        $family_limit  = self::EXPORT_PAGE_SIZE - max(0, min(self::EXPORT_PAGE_SIZE, $individual_count - $offset));

        if ($family_limit > 0 && $family_offset < $family_count) {
            $rows = DB::table('families')
                ->where('f_file', '=', $tree->id())
                ->orderBy('f_id')
                ->offset($family_offset)
                ->limit($family_limit)
                ->get()
                ->map(Registry::familyFactory()->mapper($tree));

            foreach ($rows as $family) {
                if ($family instanceof Family && $family->canShow($link_level)) {
                    $families[] = $this->exportFamilyJson($family);
                }
            }
        }

        return response([
            'lastChange'  => $this->lastChangeId($tree),
            'page'        => $page,
            'nextPage'    => $offset + self::EXPORT_PAGE_SIZE < $individual_count + $family_count ? $page + 1 : null,
            'total'       => ['individuals' => $individual_count, 'families' => $family_count],
            'individuals' => $individuals,
            'families'    => $families,
        ]);
    }

    /**
     * @return array<string,mixed>
     */
    private function exportIndividualJson(Individual $individual): array
    {
        $visible = $individual->canShow();

        return $this->personSummary($individual) + [
            'famc'  => $individual->childFamilies()->map(static fn (Family $family): string => $family->xref())->values()->all(),
            'fams'  => $individual->spouseFamilies()->map(static fn (Family $family): string => $family->xref())->values()->all(),
            'facts' => $visible ? $this->factsJson($individual) : [],
            'media' => $visible ? $this->mediaJson($individual) : [],
        ];
    }

    /**
     * @return array<string,mixed>
     */
    private function exportFamilyJson(Family $family): array
    {
        $visible = $family->canShow();

        return [
            'xref'     => $family->xref(),
            'private'  => !$visible,
            // Ab Stufe 36: wer die Familie sehen darf
            'access'   => $this->zugang($family),
            'husband'  => $family->husband()?->xref(),
            'wife'     => $family->wife()?->xref(),
            'children' => $family->children()->map(static fn (Individual $child): string => $child->xref())->values()->all(),
            'marriage' => $visible ? $this->eventJson($family->getMarriageDate(), $family->getMarriagePlace(), '', false, $this->eventCoordinates($family, Gedcom::MARRIAGE_EVENTS, $family->getMarriagePlace())) : null,
            'facts'    => $visible ? $this->factsJson($family) : [],
            'media'    => $visible ? $this->mediaJson($family) : [],
        ];
    }

    /**
     * Datensaetze mit ausstehenden Aenderungen - nur fuer Moderatoren und Verwalter.
     */
    public function getPendingAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree = Validator::attributes($request)->tree();

        if (!Auth::isModerator($tree)) {
            return $this->error(403, 'not-moderator');
        }

        $rows = $this->pendingChanges($tree)
            ->join('user', 'user.user_id', '=', 'change.user_id')
            ->orderBy('change_id')
            ->select(['xref', 'real_name', 'change_time', 'old_gedcom', 'new_gedcom'])
            ->get()
            ->groupBy('xref');

        $data = [];

        foreach ($rows as $xref => $changes) {
            try {
                $record = Registry::gedcomRecordFactory()->make((string) $xref, $tree);
            } catch (InvalidArgumentException) {
                // Angelegt und gleich wieder geloescht, beides noch ausstehend: webtrees kann daraus kein Objekt
                // bauen ("Invalid GEDCOM record"). Der Moderator soll den Eintrag trotzdem sehen und wegraeumen koennen.
                $record = null;
            }

            $gedcom = (string) ($changes->last()->old_gedcom ?: $changes->first()->new_gedcom);

            $data[] = [
                'xref'    => (string) $xref,
                'type'    => $record?->tag() ?? (preg_match('/^0 @[^@]+@ (\w+)/', $gedcom, $match) === 1 ? $match[1] : ''),
                'name'    => $record !== null ? $this->recordName($record) : $this->nameFromGedcom($gedcom),
                // neu: vor der ersten Aenderung gab es den Datensatz nicht; geloescht: nach der letzten gibt es ihn nicht mehr
                'kind'    => $changes->first()->old_gedcom === '' ? 'new' : ($changes->last()->new_gedcom === '' ? 'deleted' : 'changed'),
                'changes' => $changes->count(),
                'users'   => $changes->pluck('real_name')->unique()->values()->all(),
                'time'    => (string) $changes->last()->change_time,
            ];
        }

        return response(['data' => $data]);
    }

    /**
     * Notname aus dem Rohtext, wenn webtrees kein Objekt liefern kann: die erste NAME-Zeile ohne die Schraegstriche.
     */
    private function nameFromGedcom(string $gedcom): string
    {
        return preg_match('/\n1 NAME (.+)/', $gedcom, $match) === 1 ? trim(str_replace('/', '', $match[1])) : '';
    }

    /**
     * Alle Quellen des Baums, die der Betrachter sehen darf (ab Stufe 18), nach Titel: Titel, Autor, Publikation,
     * Kurztitel, erstes Archiv mit Signatur und wie viele Personen und Familien sie zitieren.
     */
    public function getSourcesAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree = Validator::attributes($request)->tree();

        $uses = $this->linkCounts($tree, 'SOUR');

        $comparator = Compat::comparator();

        $sources = DB::table('sources')
            ->where('s_file', '=', $tree->id())
            ->get()
            ->map(Registry::sourceFactory()->mapper($tree))
            ->filter(static fn ($source): bool => $source instanceof Source && $source->canShow())
            ->map(fn (Source $source): array => $this->sourceSummary($source) + ['uses' => (int) ($uses[$source->xref()] ?? 0)])
            ->sort(static fn (array $a, array $b): int => $comparator($a['title'], $b['title']))
            ->values()
            ->all();

        return response(['total' => count($sources), 'sources' => $sources]);
    }

    /**
     * Alle Archive des Baums (ab Stufe 18): Kennung, Name, Anschrift und wie viele Quellen darauf verweisen.
     */
    public function getRepositoriesAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree = Validator::attributes($request)->tree();

        $uses = $this->linkCounts($tree, 'REPO');

        $comparator = Compat::comparator();

        $repos = DB::table('other')
            ->where('o_file', '=', $tree->id())
            ->where('o_type', '=', 'REPO')
            ->get()
            ->map(Registry::repositoryFactory()->mapper($tree))
            ->filter(static fn ($repo): bool => $repo instanceof Repository && $repo->canShow())
            ->map(fn (Repository $repo): array => [
                'xref'    => $repo->xref(),
                'name'    => $this->recordName($repo),
                'address' => GedcomText::firstValue($repo->gedcom(), 1, 'ADDR'),
                'canEdit' => $repo->canEdit(),
                'uses'    => (int) ($uses[$repo->xref()] ?? 0),
            ])
            ->sort(static fn (array $a, array $b): int => $comparator($a['name'], $b['name']))
            ->values()
            ->all();

        return response(['total' => count($repos), 'repositories' => $repos]);
    }

    /**
     * Alle gemeinsamen Notizen des Baums (ab Stufe 57), wie die Liste "Gemeinsame Notizen" von webtrees: Kennung, erste
     * Zeile und wie viele Personen, Familien, Quellen und Medien darauf verweisen. Gezaehlt wird wie dort und wie uses
     * in Sources: alle Verweise des Baums, nicht nur die fuer den Benutzer sichtbaren.
     */
    public function getNotesAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree = Validator::attributes($request)->tree();

        $count = static fn (string $table, string $file, string $id): Collection => DB::table('link')
            ->join($table, static function (JoinClause $join) use ($file, $id): void {
                $join
                    ->on($file, '=', 'l_file')
                    ->on($id, '=', 'l_from');
            })
            ->where('l_file', '=', $tree->id())
            ->where('l_type', '=', 'NOTE')
            ->groupBy(['l_to'])
            ->selectRaw('l_to, COUNT(DISTINCT l_from) AS n')
            ->pluck('n', 'l_to');

        $individuals = $count('individuals', 'i_file', 'i_id');
        $families    = $count('families', 'f_file', 'f_id');
        $sources     = $count('sources', 's_file', 's_id');
        $media       = $count('media', 'm_file', 'm_id');
        $comparator  = Compat::comparator();

        $notes = DB::table('other')
            ->where('o_file', '=', $tree->id())
            ->where('o_type', '=', Note::RECORD_TYPE)
            ->get()
            ->map(Registry::noteFactory()->mapper($tree))
            ->filter(static fn ($note): bool => $note instanceof Note && $note->canShow())
            ->map(fn (Note $note): array => [
                'xref'    => $note->xref(),
                'title'   => $this->recordName($note),
                'canEdit' => $note->canEdit(),
                'url'     => $note->url(),
                'counts'  => [
                    'individuals' => (int) ($individuals[$note->xref()] ?? 0),
                    'families'    => (int) ($families[$note->xref()] ?? 0),
                    'sources'     => (int) ($sources[$note->xref()] ?? 0),
                    'media'       => (int) ($media[$note->xref()] ?? 0),
                ],
            ])
            ->sort(static fn (array $a, array $b): int => $comparator($a['title'], $b['title']))
            ->values()
            ->all();

        return response(['total' => count($notes), 'notes' => $notes]);
    }

    /**
     * Der GEDCOM-Text eines Datensatzes zum Ansehen (ab Stufe 60): ?xref=I1 - Person, Familie, Quelle, Archiv, Notiz,
     * Medienobjekt oder jeder andere Datensatz des Baums.
     *
     * Wer ihn bekommt, regelt webtrees: der Kern bietet den GEDCOM-Text ("GEDCOM-Datensatz bearbeiten") Verwaltern
     * der Website an und, wenn die Baumeinstellung SHOW_GEDCOM_RECORD ("Benutzern erlauben, GEDCOM-Datensaetze zu
     * sehen") eingeschaltet ist, jedem, der den Datensatz bearbeiten darf. Alle anderen: gedcom-hidden. Der Rohtext
     * zeigt mehr als die aufbereiteten Felder (Aufgaben, Aenderungsvermerk mit Benutzername).
     * Gefiltert wird mit privatizeGedcom() des Kerns und der Stufe des Benutzers, so wie webtrees einen Datensatz beim
     * Export filtert: Zeilen, die der Benutzer nicht sehen darf, und Verweise auf Datensaetze, die er nicht sehen
     * darf, fehlen. Nur lesend; geschrieben wird weiter ueber die Schreibrouten.
     */
    public function getGedcomAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $record = Registry::gedcomRecordFactory()->make($this->xref($request), $tree);
        $denied = $this->denyShow($record);

        if ($denied !== null) {
            return $denied;
        }

        if (!Auth::isAdmin() && !($tree->getPreference('SHOW_GEDCOM_RECORD') === '1' && $record->canEdit())) {
            return $this->error(403, 'gedcom-hidden');
        }

        return response([
            'xref'    => $record->xref(),
            'type'    => $record->tag(),
            'name'    => $this->recordName($record),
            'canEdit' => $record->canEdit(),
            'gedcom'  => $record->isPendingDeletion() ? $record->privatizeGedcom(Auth::accessLevel($tree)) : $this->rawGedcom($record)['gedcom'],
        ]);
    }

    /**
     * Der Text eines Datensatzes, wie ihn der Benutzer sehen darf - Grundlage von GET Gedcom und POST Gedcom (Stufe 66).
     * Dieselben Regeln wie privatizeGedcom() des Kerns: Fakten, die der Benutzer nicht sehen darf, fehlen, ebenso
     * Verweise auf Datensaetze, die es nicht gibt oder die er nicht sehen darf. Anders als dort der Stand mit den
     * ausstehenden Aenderungen, in der Reihenfolge des Datensatzes (privatizeGedcom() nennt bei einer ausstehenden
     * Aenderung die alte und die neue Fassung eines Fakts).
     * hidden: die Fakten, die fehlen. hiddenLinks: in einem sichtbaren Fakt fehlt ein Verweis auf einen vorhandenen
     * Datensatz - wer diesen Text zurueckschreibt, wuerde den Verweis loeschen.
     *
     * @return array{gedcom:string,hidden:list<string>,hiddenLinks:bool}
     */
    private function rawGedcom(GedcomRecord $record): array
    {
        $level   = Auth::accessLevel($record->tree());
        $visible = $record->facts([], false, $level, true)->map(static fn (Fact $fact): string => $fact->gedcom())->all();
        $parts   = preg_split('/\n(?=1)/', $record->gedcom()) ?: [''];
        $gedcom  = (string) array_shift($parts);
        $hidden  = [];

        foreach ($parts as $part) {
            if (in_array($part, $visible, true)) {
                $gedcom .= "\n" . $part;
            } else {
                $hidden[] = $part;
            }
        }

        $hidden_links = false;
        preg_match_all('/\n(\d) ' . Gedcom::REGEX_TAG . ' @(' . Gedcom::REGEX_XREF . ')@/', $gedcom, $matches, PREG_SET_ORDER);

        foreach ($matches as $match) {
            $target = Registry::gedcomRecordFactory()->make($match[2], $record->tree());

            if ($target === null || !$target->canShow($level)) {
                $next         = 1 + (int) $match[1];
                $pattern      = '/\n' . $match[1] . ' ' . Gedcom::REGEX_TAG . ' @' . preg_quote($match[2], '/') . '@(\n[' . $next . '-9].*)*/';
                $gedcom       = (string) preg_replace($pattern, '', $gedcom);
                $hidden_links = $hidden_links || $target !== null;
            }
        }

        return ['gedcom' => $gedcom, 'hidden' => $hidden, 'hiddenLinks' => $hidden_links];
    }

    /**
     * Eine gemeinsame Notiz (ab Stufe 57): ?xref=N1 - der Text und die Personen, Familien, Quellen und Medien, die
     * darauf verweisen (nur sichtbare, hoechstens LINKED_RECORDS_LIMIT je Art).
     */
    public function getNoteAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $note   = Registry::noteFactory()->make($this->xref($request), $tree);
        $denied = $this->denyShow($note);

        if ($denied !== null) {
            return $denied;
        }

        $linked      = Registry::container()->get(LinkedRecordService::class);
        $individuals = $linked->linkedIndividuals($note)->filter(static fn (Individual $i): bool => $i->canShow());
        $families    = $linked->linkedFamilies($note)->filter(static fn (Family $f): bool => $f->canShow());
        $sources     = $linked->linkedSources($note)->filter(static fn (Source $s): bool => $s->canShow());
        $media       = $linked->linkedMedia($note)->filter(static fn (Media $m): bool => $m->canShow());

        return response([
            'xref'        => $note->xref(),
            'title'       => $this->recordName($note),
            'text'        => $note->getNote(),
            'canEdit'     => $note->canEdit(),
            'url'         => $note->url(),
            'individuals' => $individuals->take(self::LINKED_RECORDS_LIMIT)->map(fn (Individual $i): array => $this->personShort($i))->values()->all(),
            'families'    => $families->take(self::LINKED_RECORDS_LIMIT)->map(fn (Family $f): array => [
                'xref'    => $f->xref(),
                'name'    => $this->recordName($f),
                'husband' => $f->husband() instanceof Individual && $f->husband()->canShowName() ? $f->husband()->xref() : null,
                'wife'    => $f->wife() instanceof Individual && $f->wife()->canShowName() ? $f->wife()->xref() : null,
            ])->values()->all(),
            'sources'     => $sources->take(self::LINKED_RECORDS_LIMIT)->map(fn (Source $s): array => ['xref' => $s->xref(), 'title' => $this->recordName($s)])->values()->all(),
            'media'       => $media->take(self::LINKED_RECORDS_LIMIT)->map(fn (Media $m): array => ['xref' => $m->xref(), 'title' => $this->recordName($m)])->values()->all(),
            'moreIndividuals' => max(0, $individuals->count() - self::LINKED_RECORDS_LIMIT),
            'moreFamilies'    => max(0, $families->count() - self::LINKED_RECORDS_LIMIT),
            'moreSources'     => max(0, $sources->count() - self::LINKED_RECORDS_LIMIT),
            'moreMedia'       => max(0, $media->count() - self::LINKED_RECORDS_LIMIT),
        ]);
    }

    /**
     * Ein Archiv (ab Stufe 55): ?xref=R1 - Name, Anschrift, Telefon, E-Mail, Webadresse, Notizen und die Quellen, die
     * darauf verweisen (hoechstens LINKED_RECORDS_LIMIT, nach Titel), in der Form der Quellenliste.
     */
    public function getRepositoryAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $repo   = Registry::repositoryFactory()->make($this->xref($request), $tree);
        $denied = $this->denyShow($repo);

        if ($denied !== null) {
            return $denied;
        }

        $comparator = Compat::comparator();
        $sources    = Registry::container()->get(LinkedRecordService::class)->linkedSources($repo)
            ->filter(static fn (Source $source): bool => $source->canShow())
            ->map(fn (Source $source): array => $this->sourceSummary($source))
            ->sort(static fn (array $a, array $b): int => $comparator($a['title'], $b['title']))
            ->values();

        return response([
            'xref'        => $repo->xref(),
            'name'        => $this->recordName($repo),
            'address'     => GedcomText::firstValue($repo->gedcom(), 1, 'ADDR'),
            'phone'       => GedcomText::firstValue($repo->gedcom(), 1, 'PHON'),
            'email'       => GedcomText::firstValue($repo->gedcom(), 1, 'EMAIL'),
            'www'         => GedcomText::firstValue($repo->gedcom(), 1, 'WWW'),
            'notes'       => $repo->facts(['NOTE'])->filter(static fn (Fact $f): bool => $f->canShow())
                ->map(fn (Fact $f): string => $f->target() instanceof Note ? $f->target()->getNote() : $this->plainLines($f->value()))
                ->filter(static fn (string $t): bool => trim($t) !== '')->values()->all(),
            'noteFacts'  => $this->noteFacts($repo),
            'canEdit'     => $repo->canEdit(),
            'url'         => $repo->url(),
            'sources'     => $sources->take(self::LINKED_RECORDS_LIMIT)->all(),
            'moreSources' => max(0, $sources->count() - self::LINKED_RECORDS_LIMIT),
        ]);
    }

    /**
     * Eine Quelle vollstaendig (ab Stufe 18): ?xref=S1 - dazu Text, Notizen, Medien, Archive und wer sie zitiert:
     * Personen und Familien mit den Ereignissen, an denen der Verweis steht (hoechstens LINKED_RECORDS_LIMIT je Art).
     */
    public function getSourceAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree   = Validator::attributes($request)->tree();
        $source = Registry::sourceFactory()->make($this->xref($request), $tree);

        $denied = $this->denyShow($source);

        if ($denied !== null) {
            return $denied;
        }

        $linked = Registry::container()->get(LinkedRecordService::class);
        $xref   = $source->xref();

        // Die Ereignisse eines Datensatzes, die diese Quelle zitieren (auch die allgemeine Quelle "1 SOUR").
        $citing_facts = function (GedcomRecord $record) use ($xref): array {
            $labels = [];
            foreach ($record->facts() as $fact) {
                if ($fact->canShow() && str_contains($fact->gedcom(), '@' . $xref . '@')) {
                    $labels[] = $this->factLabel($fact);
                }
            }

            return array_values(array_unique($labels));
        };

        $individuals = $linked->linkedIndividuals($source, 'SOUR')->filter(static fn (Individual $i): bool => $i->canShow());
        $families    = $linked->linkedFamilies($source, 'SOUR')->filter(static fn (Family $f): bool => $f->canShow());

        return response($this->sourceSummary($source) + [
            'text'         => GedcomText::firstValue($source->gedcom(), 1, 'TEXT'),
            'notes'        => $source->facts(['NOTE'])->filter(static fn (Fact $f): bool => $f->canShow())
                ->map(fn (Fact $f): string => $f->target() instanceof Note ? $f->target()->getNote() : $this->plainLines($f->value()))
                ->filter(static fn (string $t): bool => trim($t) !== '')->values()->all(),
            'noteFacts'   => $this->noteFacts($source),
            // Ab Stufe 68: was die Quelle verzeichnet (1 DATA)
            'data'         => $this->sourceData($source),
            'media'        => $this->mediaJson($source),
            'repositories' => $this->sourceRepositories($source),
            'individuals'  => $individuals->take(self::LINKED_RECORDS_LIMIT)->map(fn (Individual $i): array => $this->personShort($i) + ['facts' => $citing_facts($i)])->values()->all(),
            'families'     => $families->take(self::LINKED_RECORDS_LIMIT)->map(fn (Family $f): array => [
                'xref'    => $f->xref(),
                'name'    => $this->recordName($f),
                'husband' => $f->husband() instanceof Individual && $f->husband()->canShowName() ? $f->husband()->xref() : null,
                'wife'    => $f->wife() instanceof Individual && $f->wife()->canShowName() ? $f->wife()->xref() : null,
                'facts'   => $citing_facts($f),
            ])->values()->all(),
            'moreIndividuals' => max(0, $individuals->count() - self::LINKED_RECORDS_LIMIT),
            'moreFamilies'    => max(0, $families->count() - self::LINKED_RECORDS_LIMIT),
        ]);
    }

    /**
     * Ab Stufe 66: die Notizen einer Quelle oder eines Archivs einzeln, je mit der Kennung des Fakts - damit ein Client
     * sie ueber Fact (aendern, hinzufuegen) und DeleteFact (entfernen) schreiben kann. xref: die Kennung der gemeinsamen
     * Notiz, null bei einer Notiz als Text. text ist der Text, wie er gespeichert ist (notes entfernt HTML und leere Notizen).
     *
     * @return list<array{factId:string,text:string,xref:string|null,canEdit:bool}>
     */
    private function noteFacts(GedcomRecord $record): array
    {
        return $record->facts(['NOTE'])
            ->filter(static fn (Fact $fact): bool => $fact->canShow())
            ->map(function (Fact $fact): array {
                $target = $fact->target();
                $shared = preg_match('/^@([^@]+)@$/', trim($fact->value()), $match) === 1;

                return [
                    'factId'  => $fact->id(),
                    'text'    => $shared ? ($target instanceof Note && $target->canShow() ? $target->getNote() : '') : $fact->value(),
                    'xref'    => $shared ? $match[1] : null,
                    'canEdit' => $fact->canEdit(),
                ];
            })
            ->values()
            ->all();
    }

    /**
     * Beschriftete Liste der Ereignisse, die die App zum Hinzufuegen anbietet: ?type=INDI|FAM
     * Ab Stufe 48 mit all=1: dazu alles, was webtrees an Person bzw. Familie sonst kennt (common: false, nach
     * Bezeichnung sortiert), und bei INDI die Auswahllisten nameTypes (2 TYPE am Namen) und pedigrees (2 PEDI an der
     * Verknuepfung zu den Eltern) - Werte und Bezeichnungen aus webtrees. Die Schalter, mit denen ein Verwalter
     * Eintraege in den Formularen von webtrees ausblendet, gelten hier nicht: ein Client faltet die Liste selbst.
     */
    public function getTagsAction(ServerRequestInterface $request): ResponseInterface
    {
        Validator::attributes($request)->tree();
        $type    = Validator::queryParams($request)->isInArray(['INDI', 'FAM'])->string('type', 'INDI');
        $all     = Validator::queryParams($request)->string('all', '') === '1';
        $factory = Registry::elementFactory();
        $data    = [];

        foreach (self::ADDABLE_TAGS[$type] as $tag) {
            $data[] = [
                'tag'     => $tag,
                'label'   => $this->plain($factory->make($type . ':' . $tag)->label()),
                'isEvent' => in_array($tag, GedcomText::EVENT_TAGS, true),
            ] + ($all ? ['common' => true] : []);
        }

        if (!$all) {
            return response(['type' => $type, 'data' => $data]);
        }

        $more = [];

        foreach (array_keys($factory->make($type)->subtags()) as $tag) {
            $tag     = (string) $tag;
            $element = $factory->make($type . ':' . $tag);

            if (
                in_array($tag, self::ADDABLE_TAGS[$type], true) || in_array($tag, self::TAGS_NOT_OFFERED, true)
                || $element instanceof AbstractXrefElement || $element instanceof UnknownElement
            ) {
                continue;
            }

            $more[] = ['tag' => $tag, 'label' => $this->plain($element->label()), 'isEvent' => $this->emptyMeansYes($tag), 'common' => false];
        }

        usort($more, static fn (array $x, array $y): int => I18N::comparator()($x['label'], $y['label']));

        $choices = static function (string $path) use ($factory): array {
            $list = [];

            foreach ($factory->make($path)->values() as $value => $label) {
                if ((string) $value !== '') {
                    $list[] = ['value' => (string) $value, 'label' => strip_tags((string) $label)];
                }
            }

            return $list;
        };

        return response(['type' => $type, 'data' => [...$data, ...$more]] + ($type === 'INDI' ? [
            'nameTypes' => $choices('INDI:NAME:TYPE'),
            'pedigrees' => $choices('INDI:FAMC:PEDI'),
        ] : []));
    }

    /**
     * Ortsvorschlaege beim Tippen: ?q=<Anfang oder Teil des Ortsnamens>
     * Wie die Autovervollstaendigung von webtrees selbst: nur fuer Bearbeiter, Suche ueber die Ortstabelle des Baums.
     * "Berlin, Deu" sucht je Ebene: "Berlin" im Ort, "Deu" in der Ebene darueber.
     */
    public function getPlacesAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree = Validator::attributes($request)->tree();

        // Ab Stufe 21: ?list=1 - die Ortsliste fuer jeden, der den Baum sieht (PlaceActions).
        if (Validator::queryParams($request)->string('list', '') === '1') {
            return $this->placeList($tree);
        }

        if (!Auth::isEditor($tree)) {
            return $this->error(403, 'not-editor');
        }

        $query = trim(Validator::queryParams($request)->string('q', ''));
        // Leerzeichen nach dem Komma gehoeren nicht zum Suchwort der naechsten Ebene.
        $search = implode(',', array_map(trim(...), explode(',', $query)));

        $data = Registry::container()->get(SearchService::class)
            ->searchPlaces($tree, $search, 0, self::PLACES_LIMIT)
            ->map(static fn (Place $place): string => $place->gedcomName())
            ->values()
            ->all();

        return response(['query' => $query, 'data' => $data]);
    }

    /**
     * Wie viele Datensaetze auf jeden Datensatz einer Art verweisen (SOUR: Quellen, REPO: Archive): Kennung -> Zahl.
     *
     * @return Collection<string,int>
     */
    private function linkCounts(Tree $tree, string $type): Collection
    {
        return DB::table('link')
            ->where('l_file', '=', $tree->id())
            ->where('l_type', '=', $type)
            ->groupBy(['l_to'])
            ->selectRaw('l_to, COUNT(DISTINCT l_from) AS n')
            ->pluck('n', 'l_to');
    }

    private function startXref(Tree $tree, UserInterface $user): string
    {
        $person = $tree->significantIndividual($user);

        // Leerer Stammbaum: webtrees liefert dann einen Platzhalter ohne Datensatz
        return $person->canShow() && Registry::individualFactory()->make($person->xref(), $tree) !== null ? $person->xref() : '';
    }

    private function role(Tree $tree, UserInterface $user): string
    {
        return match (true) {
            Auth::isManager($tree, $user)   => 'manager',
            Auth::isModerator($tree, $user) => 'moderator',
            Auth::isEditor($tree, $user)    => 'editor',
            Auth::isMember($tree, $user)    => 'member',
            default                         => 'visitor',
        };
    }
}
