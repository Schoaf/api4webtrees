<?php

declare(strict_types=1);

namespace Api4Webtrees;

use Fisharebest\Webtrees\Auth;
use Fisharebest\Webtrees\Http\RequestHandlers\ReportGenerate;
use Fisharebest\Webtrees\I18N;
use Fisharebest\Webtrees\Module\ModuleReportInterface;
use Fisharebest\Webtrees\Registry;
use Fisharebest\Webtrees\Services\ModuleService;
use Fisharebest\Webtrees\Validator;
use Psr\Http\Message\ResponseInterface;
use Psr\Http\Message\ServerRequestInterface;
use Throwable;

use function class_exists;
use function count;
use function explode;
use function preg_match;
use function route;
use function str_contains;
use function usort;

/**
 * Stufe 61 - Berichte: welche Berichte webtrees dem Benutzer in diesem Baum anbietet und welche Eingaben jeder
 * verlangt - gelesen wie die Seite "Bericht einrichten" des Kerns aus der XML-Vorlage des Berichts, damit ein Client
 * ein eigenes Formular zeigen kann. Erzeugt wird der Bericht weiter vom Kern (runUrl).
 */
trait ReportActions
{
    public function getReportsAction(ServerRequestInterface $request): ResponseInterface
    {
        $tree = Validator::attributes($request)->tree();

        // Die Klasse heisst in webtrees 2.2 Report\ReportParserSetup, in 2.3 Report\ParserSetup.
        $parser_class = class_exists('Fisharebest\\Webtrees\\Report\\ReportParserSetup')
            ? 'Fisharebest\\Webtrees\\Report\\ReportParserSetup'
            : 'Fisharebest\\Webtrees\\Report\\ParserSetup';

        $reports = [];

        $modules = Registry::container()->get(ModuleService::class)
            ->findByComponent(ModuleReportInterface::class, $tree, Auth::user());

        foreach ($modules as $module) {
            try {
                $parser = new $parser_class($module->resourcesFolder() . $module->xmlFilename());
            } catch (Throwable) {
                continue;
            }

            $inputs = [];

            foreach ($parser->reportInputs() as $input) {
                $options = [];

                if ($input['type'] === 'select') {
                    // wie ReportSetupPage: "wert=>I18N::translate('Text')|..."
                    foreach (explode('|', (string) $input['options']) as $option) {
                        if (!str_contains($option, '=>')) {
                            continue;
                        }

                        [$key, $value] = explode('=>', $option, 2);

                        if (preg_match('/^I18N::number\((.+?)(,([\d+]))?\)$/', $value, $match) === 1) {
                            $label = I18N::number((float) $match[1], (int) ($match[3] ?? 0));
                        } elseif (preg_match('/^I18N::translate\(\'(.+)\'\)$/', $value, $match) === 1) {
                            $label = I18N::translate($match[1]);
                        } elseif (preg_match('/^I18N::translateContext\(\'(.+)\', *\'(.+)\'\)$/', $value, $match) === 1) {
                            $label = I18N::translateContext($match[1], $match[2]);
                        } else {
                            continue;
                        }

                        $options[] = ['value' => $key, 'label' => $this->plain($label)];
                    }
                }

                $inputs[] = [
                    'name'    => (string) $input['name'],
                    'label'   => $this->plain((string) $input['value']),
                    'type'    => (string) $input['type'],
                    'lookup'  => (string) $input['lookup'],
                    'default' => (string) $input['default'],
                    'options' => $options,
                ];
            }

            $reports[] = [
                'name'        => $module->name(),
                'title'       => $this->plain($parser->reportTitle()),
                'description' => $this->plain($parser->reportDescription()),
                'inputs'      => $inputs,
                'runUrl'      => route(ReportGenerate::class, ['tree' => $tree->name(), 'report' => $module->name()]),
            ];
        }

        $comparator = Compat::comparator();
        usort($reports, static fn (array $a, array $b): int => $comparator($a['title'], $b['title']));

        return response(['total' => count($reports), 'formats' => ['PDF', 'HTML'], 'destinations' => ['view', 'download'], 'reports' => $reports]);
    }
}
