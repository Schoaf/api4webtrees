<?php

declare(strict_types=1);

namespace Api4Webtrees;

use Fisharebest\Webtrees\Auth;
use Fisharebest\Webtrees\DB;
use Fisharebest\Webtrees\Elements\CustomElement;
use Fisharebest\Webtrees\Gedcom;
use Fisharebest\Webtrees\GedcomRecord;
use Fisharebest\Webtrees\Http\Exceptions\HttpException;
use Fisharebest\Webtrees\Http\RequestHandlers\ModuleAction;
use Fisharebest\Webtrees\I18N;
use Fisharebest\Webtrees\Module\AbstractModule;
use Fisharebest\Webtrees\Module\ModuleConfigInterface;
use Fisharebest\Webtrees\Module\ModuleCustomInterface;
use Fisharebest\Webtrees\Module\ModuleCustomTrait;
use Fisharebest\Webtrees\Module\ModuleFooterInterface;
use Fisharebest\Webtrees\Module\ModuleFooterTrait;
use Fisharebest\Webtrees\Registry;
use Fisharebest\Webtrees\Tree;
use Fisharebest\Webtrees\Validator;
use Fisharebest\Webtrees\View;
use Illuminate\Database\Query\Builder;
use Psr\Http\Message\ResponseInterface;
use Psr\Http\Message\ServerRequestInterface;
use Psr\Http\Server\MiddlewareInterface;
use Psr\Http\Server\RequestHandlerInterface;
use Throwable;

use function array_map;
use function basename;
use function explode;
use function in_array;
use function is_array;
use function is_file;
use function is_string;
use function json_decode;
use function preg_match;
use function preg_quote;
use function response;
use function str_contains;
use function str_starts_with;
use function strtolower;

/**
 * Einstieg des Moduls: Metadaten, Menue, Middleware (Baum-Freigabe, Sprache) und kleine Request-Helfer.
 *
 * Alle Endpunkte laufen ueber die eingebaute Modul-Route /module/_api4webtrees_/<Action>[/<tree>]
 * (ohne URL-Rewriting: index.php?route=...). Eigene Routen gibt es bewusst nicht - die Routing-API aendert
 * sich mit webtrees 2.3, die Modul-Route bleibt.
 *
 * Aufgeteilt nach Aufgabe:
 *   src/Apps.php          die Apps, die das Modul kennt (wtAnd, wtWin, wtTux, ...) - neue kommen per Pull Request dazu
 *   src/AppPages.php      Einstellungen, Seite "App", Koppeln per Einmal-Code
 *   src/OpenInApp.php     Links in der App oeffnen: Dialog bei Aufruf von aussen, Wahl je Browser im Cookie
 *   src/ReadActions.php   lesende JSON-Endpunkte (GET)
 *   src/WriteActions.php  schreibende JSON-Endpunkte (POST)
 *   src/PlaceActions.php  Orte: Ortsliste, ein Ort, Ortsdaten (_LOC) schreiben, Orte umbenennen und zusammenfuehren
 *   src/JsonBuilders.php  Bausteine der JSON-Antworten
 *   src/MergeActions.php  Personen zusammenfuehren mit Vorschau, Protokoll und Rueckgaengig
 *   src/TaskActions.php   Forschungsaufgaben, Reihenfolge, Aenderungsverlauf (Stufe 30)
 *   src/MessageActions.php Nachrichten: Posteingang, Senden, Loeschen ueber webtrees' Nachrichtensystem (Stufe 42)
 *   src/DeviceActions.php Geraete-Token: angemeldet bleiben, auch wenn der Server die Sitzung aufraeumt (Stufe 47)
 *   src/GedcomText.php    reine GEDCOM-Textfunktionen (bauen, pruefen, entschaerfen)
 */
class Api4WebtreesModule extends AbstractModule implements ModuleCustomInterface, ModuleConfigInterface, ModuleFooterInterface, MiddlewareInterface
{
    use ModuleCustomTrait;
    use ModuleFooterTrait;

    use AppPages;
    use ReadActions;
    use WriteActions;
    use JsonBuilders;
    use PlaceActions;
    use MergeActions;
    use TaskActions;
    use OpenInApp;
    use MessageActions;
    use DeviceActions;
    use ExtractActions;
    use StatisticsActions;
    use SearchActions;
    use SubmitterActions;
    use ReportActions;
    use HomeActions;


    // webtrees benennt ein eigenes Modul nach seinem Ordner ("_api4webtrees_") - was setName() im Modul sagt,
    // ueberschreibt ModuleService::customModules() gleich nach dem Laden. Bis 1.2 hiess der Ordner webtreesand-api;
    // unter diesem Namen liegen bei Bestandsinstallationen noch die Einstellungen (siehe boot()).
    public const string OLD_MODULE_NAME = '_webtreesand-api_';
    // Was welche Stufe gebracht hat, steht in docs/API.md (Spalte "since") und in CHANGELOG.md.
    public const int    API_VERSION = 70;

    /** Benutzereinstellung je Baum: die Merkliste als Liste von Personenkennungen. */
    private const string BOOKMARKS_PREF = 'api4webtrees_bookmarks';

    public const string DESCRIPTION = 'JSON-Schnittstelle für die Apps wtAnd, wtWin und wtTux – und jeden anderen Client. Liest und schreibt mit den Rechten des angemeldeten Benutzers.';

    // Eine Textdatei mit der neuesten Versionsnummer; webtrees zeigt damit in der Modulverwaltung einen Update-Hinweis.
    private const string LATEST_VERSION_URL = 'https://raw.githubusercontent.com/thobgg/api4webtrees/main/latest-version.txt';
    private const string SUPPORT_URL        = 'https://github.com/thobgg/api4webtrees';

    // Koppeln: der Einmal-Code gilt so viele Sekunden und genau einmal. Gespeichert wird nur sein Hash.
    private const int    PAIR_SECONDS       = 600;
    private const string PAIR_SETTING       = 'webtreesand_pair';

    // Moduleinstellung: fuer welche Stammbaeume die App freigegeben ist. '*' (Standard) = alle, sonst Namen mit Komma.
    private const string TREES_SETTING      = 'app_trees';

    // Benutzereinstellung: Hinweis auf die App nicht mehr zeigen - HINT_CONNECTED (App verbunden) oder HINT_DISMISSED.
    private const string HINT_SETTING       = 'webtreesand_hint';
    private const string HINT_DESK_SETTING  = 'wtdesk_hint';
    private const string HINT_CONNECTED     = 'connected';
    private const string HINT_DISMISSED     = 'dismissed';

    // Moduleinstellung: gesetzt, sobald die Einstellungen des alten Modulnamens uebernommen sind (takeOverOldSettings).
    private const string SETTINGS_FROM_SETTING = 'settings_from';

    // Koppeln: so viele Zufallsbytes hat der Einmal-Code, als Hex also doppelt so viele Zeichen.
    private const int    PAIR_CODE_BYTES    = 24;

    // Moduleinstellung: Apps aus src/Apps.php, die der Verwalter abgeschaltet hat (Kennungen mit Komma). Leer = alle an.
    private const string APPS_OFF_SETTING   = 'apps_off';

    // Moduleinstellung: wer den Hinweis oben auf der Seite und den Fusszeilen-Link zur Seite "App" sieht (Issue #26).
    // Leer = alle angemeldeten Benutzer, sonst die Mindestrolle im Baum oder "none".
    private const string HINT_ROLE_SETTING  = 'hint_role';
    private const array  HINT_ROLES         = ['', 'editor', 'moderator', 'manager', 'admin', 'none'];

    // Ab Stufe 70: Adressen von Impressum und Datenschutzerklaerung, die der Betreiber in den Einstellungen eintraegt
    // (auch ausserhalb von webtrees, z. B. auf der Vereinswebsite). Info.legalLinks gibt sie an die Apps weiter.
    private const string LEGAL_IMPRINT_SETTING = 'legal_imprint_url';
    private const string LEGAL_PRIVACY_SETTING = 'legal_privacy_url';

    private const int PAGE_SIZE           = 50;
    private const int MEDIA_PAGE_SIZE     = 60;
    private const int PLACES_LIMIT        = 20;
    // Jahrestage je Abruf (die Apps zeigen 8); mehr meldet "more": true.
    private const int ANNIV_LIMIT         = 100;
    // Kalender (Tag, Monat, Jahr): hoechstens so viele Eintraege je Antwort, total nennt alle
    private const int CALENDAR_LIMIT      = 1000;
    // Monatsansicht: hoechstens so viele Eintraege je Tag - sonst fehlten bei einer Grenze je Antwort die spaeten Tage ganz
    private const int CALENDAR_DAY_LIMIT  = 40;
    private const int MAX_PEDIGREE_GEN    = 12;
    private const int MAX_DESCENDANTS_GEN = 10;
    // Relationship: so viele gleich kurze Wege hoechstens (Ahnenschwund kann viele ergeben)
    private const int MAX_RELATIONSHIP_PATHS = 5;
    // ... und so viele Wege hoechstens, wenn auch Umwege gesucht werden (recursion > 0)
    private const int MAX_RELATIONSHIP_DETOUR_PATHS = 20;
    // ... und so viele Suchlaeufe hoechstens: jede gesperrte Kombination von Familien ist eine Suche ueber den ganzen
    // Baum. Im Demo-Baum Falkenrath (492 Personen) brauchten 400 zufaellige Paare hoechstens 85, im Mittel 11.
    private const int MAX_RELATIONSHIP_SEARCHES = 200;
    // Export: Datensaetze je Seite (Personen und Familien zusammen)
    private const int EXPORT_PAGE_SIZE = 250;
    // Source und Place: so viele Personen bzw. Familien hoechstens je Antwort ("more..." nennt den Rest)
    private const int LINKED_RECORDS_LIMIT = 1000;
    // Anniversaries: ?days hoechstens und Standard; runde Jahrestage (25, 50, 75 ...) kommen vor den uebrigen
    private const int ANNIV_MAX_DAYS          = 60;
    private const int ANNIV_DEFAULT_DAYS      = 14;
    private const int ROUND_ANNIVERSARY_YEARS = 25;
    // MediaList: so viele verknuepfte Personen je Medium (Namen fuer die Fotouebersicht)
    private const int MEDIA_LIST_PEOPLE = 3;
    // Merkliste: so viele Personen hoechstens je Benutzer und Baum (aelteste fallen heraus)
    private const int BOOKMARKS_MAX = 500;
    // Spalte user.real_name in webtrees; laenger gaebe unter MySQL einen Serverfehler
    private const int REAL_NAME_MAX_LENGTH = 64;
    // acceptTree() von webtrees will eine Hoechstzahl - "alle" heisst hier: mehr, als ein Baum an ausstehenden Aenderungen hat
    private const int ACCEPT_ALL_LIMIT = 10000;
    // Bilder: Vorschau in Listen (quadratisch zugeschnitten) und in der Medienansicht (eingepasst), Kantenlaenge in Pixeln
    private const int THUMB_SIZE   = 200;
    // Ab Stufe 66: die Kantenlaengen, die Portrait mit ?size liefert
    private const array PORTRAIT_SIZES = [200, 400, 800];
    // Fehlercodes, wenn webtrees selbst eine Anfrage an das Modul abweist (HttpException) - sonst "http-error"
    private const array HTTP_ERROR_CODES = [400 => 'bad-request', 403 => 'forbidden', 404 => 'not-found', 405 => 'method-not-allowed'];
    private const int PREVIEW_SIZE = 400;
    // Art eines Mediums (OBJE:FILE:FORM:TYPE), wie webtrees sie zur Auswahl stellt
    private const array MEDIA_TYPES = ['photo', 'document', 'certificate', 'book', 'newspaper', 'card', 'map', 'tombstone', 'audio', 'video', 'electronic', 'film', 'fiche', 'magazine', 'manuscript', 'painting', 'other'];

    // Diese Tags sind Verknuepfungen oder Verwaltungsdaten, keine Ereignisse - sie fehlen in facts[] der Antworten.
    // (HUSB/WIFE/CHIL sind die Verknuepfungen innerhalb eines Familien-Datensatzes.) Verwandt, aber anders gemeint:
    // GedcomText::LINK_TAGS (was der Fakten-Editor nicht anfassen darf) und MERGE_LINK_TAGS (was beim Zusammenfuehren bleibt).
    private const array SKIP_FACTS = ['FAMS', 'FAMC', 'HUSB', 'WIFE', 'CHIL', 'OBJE', 'CHAN', '_UID', '_TODO', '_WT_OBJE_SORT'];

    private const array ADDABLE_TAGS = [
        'INDI' => ['BIRT', 'CHR', 'BAPM', 'CONF', 'DEAT', 'BURI', 'CREM', 'OCCU', 'RESI', 'EDUC', 'GRAD', 'RELI', 'NATI', 'TITL', 'EMIG', 'IMMI', 'NATU', 'CENS', 'RETI', 'EVEN', 'FACT', 'NOTE'],
        'FAM'  => ['MARR', 'ENGA', 'MARB', 'DIV', 'CENS', 'RESI', 'EVEN', 'NOTE'],
    ];

    // Ab Stufe 65: POST Fact mit factId und tag wechselt die Ereignisart, aber nur innerhalb einer dieser Gruppen -
    // alles unter der ersten Zeile (Datum, Ort, Quellen, Notizen, Medien, Beteiligte) bleibt.
    private const array TAG_SWITCH_GROUPS = [['BIRT', 'CHR', 'BAPM'], ['DEAT', 'BURI', 'CREM'], ['MARR', 'ENGA', 'MARB']];

    // Ab Stufe 48 (Tags mit all=1): was webtrees an Person und Familie sonst noch kennt, kommt dazu - ausser dem, was
    // einen eigenen Weg hat (Name, Geschlecht, Quelle, Beteiligte, Sperre, Verknuepfungen, Medien, Aufgaben), den
    // Ordinanzen der Mormonen und den Kennnummern fremder Systeme. Verweise auf andere Datensaetze (ALIA, SUBM ...)
    // fallen ueber ihre Elementklasse heraus.
    private const array TAGS_NOT_OFFERED = [
        'NAME', 'SEX', 'SOUR', 'ASSO', '_ASSO', 'RESN', 'SNOTE', 'FAMS', 'FAMC', 'HUSB', 'WIFE', 'CHIL', 'OBJE', 'CHAN',
        '_UID', 'UID', '_TODO', '_WT_OBJE_SORT', 'BAPL', 'CONL', 'ENDL', 'SLGC', 'SLGS', 'AFN', 'RFN', 'RIN', 'SSN',
    ];

    public function __construct()
    {
        // Siehe Sammlungen-Modul: vom DI-Container erzeugte Instanzen haben sonst keinen Namen.
        // Derselbe Name, den webtrees vergibt: der Ordner, in dem das Modul liegt.
        $this->setName('_' . basename(__DIR__) . '_');
    }

    /**
     * Einstellungen aus der Zeit vor der Umbenennung (1.3.0) uebernehmen: webtrees legt sie unter dem Modulnamen ab,
     * und der hat sich mit dem Ordner geaendert. Ohne diesen Schritt staende nach dem Update wieder "alle Baeume".
     * Laeuft einmal; danach steht unter dem neuen Namen mindestens ein Eintrag.
     */
    private function takeOverOldSettings(): void
    {
        if ($this->name() === self::OLD_MODULE_NAME) {
            return;
        }

        // Ein Fehler hier darf nie die ganze webtrees-Seite lahmlegen - boot() laeuft bei jedem Aufruf.
        try {
            foreach (['module_setting', 'module_privacy'] as $table) {
                $exists = DB::table($table)->where('module_name', '=', $this->name())->exists();

                if (!$exists) {
                    $rows = DB::table($table)->where('module_name', '=', self::OLD_MODULE_NAME)->get();

                    foreach ($rows as $row) {
                        $values = (array) $row;
                        // module_privacy hat eine Auto-ID; die alte mitzukopieren gaebe einen doppelten Schluessel.
                        unset($values['id']);
                        DB::table($table)->insert(['module_name' => $this->name()] + $values);
                    }
                }
            }

            // Auch bei einer Neuinstallation: ab jetzt gibt es einen Eintrag, die Pruefung oben faellt kuenftig kurz aus.
            if ($this->getPreference(self::SETTINGS_FROM_SETTING) === '') {
                $this->setPreference(self::SETTINGS_FROM_SETTING, self::OLD_MODULE_NAME);
            }
        } catch (Throwable) {
            // Dann eben ohne die alten Einstellungen; der Verwalter setzt sie neu.
        }
    }

    public function title(): string
    {
        return 'api4webtrees';
    }

    public function description(): string
    {
        return I18N::translate(self::DESCRIPTION);
    }

    /**
     * Quelltext-Sprache ist Deutsch (wie im Sammlungen-Modul): fuer Deutsch gibt es nichts zu uebersetzen.
     *
     * Sonst wird resources/lang/<Sprache>.php genommen - erst die genaue Kennung ("nl-BE"), dann die Sprache
     * allein ("nl"), zuletzt Englisch. Englisch ist damit eine Datei unter vielen und zugleich der Rueckfall
     * fuer Sprachen, fuer die es (noch) keine Uebersetzung gibt.
     *
     * @return array<string,string>
     */
    public function customTranslations(string $language): array
    {
        if (str_starts_with($language, 'de')) {
            return [];
        }

        foreach ([$language, explode('-', $language)[0], 'en'] as $tag) {
            // Die Kennung kommt aus webtrees, nicht aus der Anfrage - der Vergleich haelt trotzdem alles
            // fern, was kein Sprachkuerzel ist ("../", absolute Pfade).
            if (preg_match('/^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$/', $tag) !== 1) {
                continue;
            }

            $file = __DIR__ . '/resources/lang/' . $tag . '.php';

            if (is_file($file)) {
                return require $file;
            }
        }

        return [];
    }

    public function customModuleAuthorName(): string
    {
        return 'Thomas Bugge';
    }

    public function customModuleVersion(): string
    {
        return '1.50.0';
    }

    public function customModuleLatestVersionUrl(): string
    {
        return self::LATEST_VERSION_URL;
    }

    public function customModuleSupportUrl(): string
    {
        return self::SUPPORT_URL;
    }

    public function boot(): void
    {
        View::registerNamespace($this->name(), $this->resourcesFolder() . 'views/');
        $this->takeOverOldSettings();
        self::registerCropTags();
    }

    /**
     * GEDCOM 7 "2 CROP" an Medienverweisen (Route MediaCrop) - webtrees 2.2 kennt das Tag nicht; ohne Anmeldung zeigt
     * das Bearbeitungsformular es rot als unbekannt. Wie webtrees selbst es fuer GEDCOM-7-Tags tut
     * (app/CustomTags/Gedcom7.php). "Auf Fehler pruefen" prueft nur gegen Standard-GEDCOM und meldet es weiter.
     */
    private static function registerCropTags(): void
    {
        $factory = Registry::elementFactory();
        $tags    = [];
        $subtags = [];

        foreach (['INDI', 'FAM'] as $record) {
            $tags[$record . ':OBJE:CROP']        = new CustomElement(I18N::translate('Crop'));
            $tags[$record . ':OBJE:CROP:TOP']    = new CustomElement(I18N::translate('Top'));
            $tags[$record . ':OBJE:CROP:LEFT']   = new CustomElement(I18N::translate('Left'));
            $tags[$record . ':OBJE:CROP:HEIGHT'] = new CustomElement(I18N::translate('Height'));
            $tags[$record . ':OBJE:CROP:WIDTH']  = new CustomElement(I18N::translate('Width'));
        }

        $factory->registerTags($tags);

        foreach (['INDI', 'FAM'] as $record) {
            $subtags[$record . ':OBJE']      = [['CROP', '0:1']];
            $subtags[$record . ':OBJE:CROP'] = [['TOP', '0:1'], ['LEFT', '0:1'], ['HEIGHT', '0:1'], ['WIDTH', '0:1']];
        }

        $factory->registerSubTags($subtags);
    }

    public function resourcesFolder(): string
    {
        return __DIR__ . '/resources/';
    }

    /**
     * Der Weg zur Seite "App" fuer angemeldete Benutzer in freigegebenen Baeumen: ein deutlicher Hinweis oben auf der
     * Seite, bis die App verbunden oder der Hinweis weggeklickt ist - danach nur noch der Link in der Fusszeile.
     * (Ein Menuepunkt waere fuer etwas, das man einmal braucht, zu viel.)
     */
    public function getFooter(ServerRequestInterface $request): string
    {
        $tree = Validator::attributes($request)->treeOptional();

        if ($tree === null || !$this->treeEnabled($tree)) {
            return '';
        }

        // Von aussen geoeffnet: in der App oeffnen? (#22) - auch fuer Besucher, die App hat ihre eigene Anmeldung.
        $offer = $this->openOffer($request);
        $open  = $offer === null ? '' : view($this->name() . '::open-in-app', $offer);

        // Hinweis und Fusszeilen-Link nur fuer die gewaehlte Rolle (#26); das Angebot oben gilt fuer alle.
        if (!Auth::check() || !$this->hintVisible($tree)) {
            return $open;
        }

        $action = (string) $request->getAttribute('action');
        $device = self::requestDevice($request);
        $apps   = $this->apps();
        // Der Hinweis wirbt fuer die App, die zum Geraet passt - gibt es keine (Mac, iPhone ohne passende App), keinen Hinweis.
        $hint_app = Apps::matching($apps, $device)[0] ?? ($device === 'other' ? Apps::kind($apps, 'phone')[0] ?? null : null);

        return $open . view($this->name() . '::footer', [
            'app_url'   => $this->actionUrl('App', $tree->name()),
            'hint'      => $hint_app !== null
                && Auth::user()->getPreference(self::hintKey($request)) === '' && $action !== 'App' && $action !== 'Connect',
            'hint_app'  => $hint_app,
            'hint_url'  => $this->actionUrl('HintOff', $tree->name()),
            'page_url'  => (string) $request->getUri(),
            // Die Fusszeile nennt je Art die App fuer dieses Geraet, sonst die erste der Liste.
            'pc_app'    => Apps::matching($apps, $device, 'pc')[0] ?? Apps::kind($apps, 'pc')[0] ?? null,
            'phone_app' => Apps::matching($apps, $device, 'phone')[0] ?? Apps::kind($apps, 'phone')[0] ?? null,
        ]);
    }

    /**
     * Sieht der angemeldete Benutzer Hinweis und Fusszeilen-Link? Nur Anzeige - die Seite "App" und die Schnittstelle
     * bleiben fuer alle erreichbar, die Rechte regelt webtrees.
     */
    private function hintVisible(Tree $tree): bool
    {
        return match ($this->getPreference(self::HINT_ROLE_SETTING)) {
            ''          => true,
            'editor'    => Auth::isEditor($tree),
            'moderator' => Auth::isModerator($tree),
            'manager'   => Auth::isManager($tree),
            'admin'     => Auth::isAdmin(),
            default     => false,
        };
    }

    /**
     * Nennt die Adresse einen Stammbaum, z. B. .../module/_api4webtrees_/Individuals/<tree>?
     */
    private function routeNamesTree(ServerRequestInterface $request): bool
    {
        $route = Validator::queryParams($request)->string('route', '');

        if ($route === '') {
            $route = $request->getUri()->getPath();
        }

        return preg_match('#/module/' . preg_quote($this->name(), '#') . '/[^/]+/[^/]+#', $route) === 1;
    }

    /**
     * Darf die App diesen Stammbaum erreichen? Ohne gespeicherte Einstellung: ja (wie vor Version 0.8).
     */
    private function treeEnabled(Tree $tree): bool
    {
        $setting = $this->getPreference(self::TREES_SETTING, '*');

        return $setting === '*' || in_array($tree->name(), explode(',', $setting), true);
    }

    /**
     * Sprache der Antwort: ?lang=de (oder en-GB ...). Die App laeuft in der Sprache des Geraets, das
     * webtrees-Konto vielleicht in einer anderen - ohne diesen Schritt kaemen Beschriftungen ("Occupation")
     * und Datumsangaben in der Kontosprache und mischten sich mit den Texten der App.
     * Umgeschaltet wird nur fuer diese eine Antwort; Sitzung und Kontoeinstellung bleiben unberuehrt.
     */
    public function process(ServerRequestInterface $request, RequestHandlerInterface $handler): ResponseInterface
    {
        // Android, Seite "immer in der App": gleich weiter (#22)
        $open = $request->getAttribute('module') === null ? $this->openRedirect($request) : null;

        if ($open !== null) {
            return $open;
        }

        if ($request->getAttribute('module') === $this->name()) {
            // Vom Verwalter nicht fuer die App freigegebene Baeume sind ueber dieses Modul gar nicht erreichbar -
            // unabhaengig davon, was das Konto in webtrees selbst duerfte.
            $tree = $request->getAttribute('tree');

            if ($tree instanceof Tree && !$this->treeEnabled($tree) && !str_contains(strtolower((string) $request->getAttribute('action')), 'admin')) {
                return $this->error(403, 'tree-disabled');
            }

            $wanted = Validator::queryParams($request)->string('lang', '');
            $tag    = $wanted === '' ? null : $this->matchLanguage($wanted);

            if ($tag !== null && $tag !== I18N::languageTag()) {
                I18N::init($tag);
                // webtrees hat die Bezeichnungen der GEDCOM-Tags ("Geburt", "Beruf" ...) schon in der alten
                // Sprache aufgebaut - nach dem Wechsel neu registrieren, sonst bleiben sie stehen.
                (new Gedcom())->registerTags(Registry::elementFactory(), true);
                self::registerCropTags();
            }
        }

        try {
            return $handler->handle($request);
        } catch (HttpException $e) {
            if ($request->getAttribute('module') !== $this->name()) {
                throw $e;
            }

            // webtrees weist die Anfrage ab, bevor das Modul sie sieht - als JSON wie alle anderen Fehler des Moduls,
            // nicht als HTML-Seite (die ab 2.3 einen Anmelde-Link samt Anfrage-URL enthaelt).
            // Haeufigster Fall: Der Baum in der Adresse ist unbekannt oder fuer diesen Benutzer unsichtbar - webtrees setzt
            // "tree" dann auf null und der Validator meldet 400. Beides als not-found: ein Gast erfaehrt so nicht, ob es
            // einen privaten Baum gibt.
            if ($request->getAttribute('tree') === null && $this->routeNamesTree($request)) {
                return $this->error(404, 'not-found');
            }

            return $this->error($e->getCode(), self::HTTP_ERROR_CODES[$e->getCode()] ?? 'http-error');
        }
    }

    /**
     * "de-DE" -> "de", "en" -> "en-US" ... - nur Sprachen, die in dieser webtrees-Installation aktiv sind.
     */
    private function matchLanguage(string $wanted): string|null
    {
        $tags    = Compat::activeLanguageTags();
        $wanted  = strtolower($wanted);
        $primary = explode('-', $wanted)[0];

        foreach ([
            static fn (string $tag): bool => strtolower($tag) === $wanted,
            static fn (string $tag): bool => strtolower($tag) === $primary,
            static fn (string $tag): bool => $tag === 'en-US' && $primary === 'en',
            static fn (string $tag): bool => str_starts_with(strtolower($tag), $primary . '-'),
        ] as $rule) {
            foreach ($tags as $tag) {
                if ($rule($tag)) {
                    return $tag;
                }
            }
        }

        return null;
    }

    /**
     * Adresse einer Aktion dieses Moduls. Die Route heisst in webtrees 2.2 "module", ab 2.3 traegt sie den Klassennamen.
     *
     * @param array<string,string> $params
     */
    private function actionUrl(string $action, string|null $tree, array $params = []): string
    {
        $all = ['module' => $this->name(), 'action' => $action, 'tree' => $tree] + $params;

        try {
            return route('module', $all);
        } catch (Throwable) {
            return route(ModuleAction::class, $all);
        }
    }

    /**
     * Rumpf als Array - Formular/Multipart oder JSON.
     *
     * @return array<string,mixed>
     */
    private function body(ServerRequestInterface $request): array
    {
        $parsed = $request->getParsedBody();

        if (is_array($parsed) && $parsed !== []) {
            return $parsed;
        }

        $json = json_decode((string) $request->getBody(), true);

        return is_array($json) ? $json : [];
    }

    /**
     * @param array<string,mixed> $body
     */
    private function str(array $body, string $key, string $default = ''): string
    {
        $value = $body[$key] ?? $default;

        return is_string($value) ? $value : $default;
    }

    private function xref(ServerRequestInterface $request): string
    {
        return Validator::queryParams($request)->isXref()->string('xref');
    }

    /** Wie xref(), aber leer, wenn der Parameter fehlt - fuer Routen, die ohne Kennung etwas Neues anlegen. */
    private function xrefOptional(ServerRequestInterface $request): string
    {
        return Validator::queryParams($request)->string('xref', '') === '' ? '' : $this->xref($request);
    }

    /**
     * Fachliche Fehler kommen bewusst mit HTTP 200: viele Webserver (z. B. Synology Web Station,
     * nginx mit fastcgi_intercept_errors) ersetzen bei 4xx/5xx den Antwortinhalt durch ihre eigene
     * Fehlerseite - der Fehlercode kaeme nie in der App an. "status" nennt den gemeinten Code.
     */
    private function error(int $status, string $code): ResponseInterface
    {
        return response(['ok' => false, 'error' => $code, 'status' => $status]);
    }

    /**
     * Fehlerantwort, wenn es den Datensatz nicht gibt (404) oder der Benutzer ihn nicht sehen darf (403) - sonst null.
     */
    private function denyShow(GedcomRecord|null $record): ResponseInterface|null
    {
        if ($record === null) {
            return $this->error(404, 'not-found');
        }

        if (!$record->canShow()) {
            return $this->error(403, 'private');
        }

        return null;
    }

    /**
     * Die ausstehenden Aenderungen dieses Baums (Tabelle change) als Abfrage - die Aufrufer schraenken weiter ein.
     */
    private function pendingChanges(Tree $tree): Builder
    {
        return DB::table('change')->where('gedcom_id', '=', $tree->id())->where('status', '=', 'pending');
    }

    /**
     * Nummer der letzten Aenderung im Baum (auch ausstehende, angenommene, verworfene). Ein anderer Wert als beim
     * letzten Mal heisst: neu laden. Nur auf Gleichheit vergleichen - ein neuer GEDCOM-Import loescht die
     * Aenderungsliste, dann wird die Zahl kleiner.
     */
    private function lastChangeId(Tree $tree): int
    {
        return (int) DB::table('change')->where('gedcom_id', '=', $tree->id())->max('change_id');
    }

    /**
     * Ab Stufe 51: wann der Stammbaum zuletzt geaendert wurde - wie "zuletzt aktualisiert" in der Statistik von webtrees
     * (Statistics::gedcomUpdated()): die letzte angenommene Aenderung, sonst das Datum im Kopf der GEDCOM-Datei. webtrees
     * zeigt es jedem, der den Stammbaum sieht. ISO 8601, aus dem Kopf der Datei nur der Tag; null, wenn es keins von beiden gibt.
     */
    private function treeUpdated(Tree $tree): string|null
    {
        $time = DB::table('change')
            ->where('gedcom_id', '=', $tree->id())
            ->where('status', '=', 'accepted')
            ->orderBy('change_id', 'DESC')
            ->value('change_time');

        if (is_string($time)) {
            return Registry::timestampFactory()->fromString($time)->format('c');
        }

        $head = Registry::headerFactory()->make('HEAD', $tree);
        $fact = $head instanceof \Fisharebest\Webtrees\Header ? $head->facts(['DATE'])->first() : null;

        if ($fact instanceof \Fisharebest\Webtrees\Fact) {
            try {
                return Registry::timestampFactory()->fromString($fact->value(), 'j M Y')->format('Y-m-d');
            } catch (\InvalidArgumentException) {
                // Datum im Kopf unlesbar
            }
        }

        return null;
    }
}
