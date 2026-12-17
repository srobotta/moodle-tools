<?php
// This file is part of Moodle - http://moodle.org/
//
// Moodle is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
//
// Moodle is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU General Public License for more details.
//
// You should have received a copy of the GNU General Public License
// along with Moodle.  If not, see <http://www.gnu.org/licenses/>.

/**
 * CLI script: print one date in each month, for each installed language,
 * using the same date format as the on-screen log report (report/log).
 *
 * The log report formats its time column with:
 *   userdate($time, get_string('strftimedatetimeaccurate', 'core_langconfig'))
 * (see report/log/classes/table_log.php::col_time()).
 * 
 * To run this in a moodle installation, copy this file into admin/cli and
 * then run it via: php admin/cli/print_dates_by_language.php
 *
 * @package    core
 * @copyright  2026 Stephan Robotta <stephan.robotta@bfh.ch>
 * @license    http://www.gnu.org/copyleft/gpl.html GNU GPL v3 or later
 */

define('CLI_SCRIPT', true);

require(__DIR__ . '/../../config.php');
require_once($CFG->libdir . '/clilib.php');

// Year to use for the sample dates (defaults to the current year).
[$options, $unrecognised] = cli_get_params(
    ['help' => false, 'year' => (int) date('Y'), 'day' => 15, 'csv' => false],
    ['h' => 'help', 'c' => 'csv']
);

if ($options['help']) {
    cli_writeln(<<<EOT
Print one sample date in each month, for each installed language,
in the same format used by the log report.

Options:
    -h, --help   Print this help.
    --year=YYYY  Year to use for the sample dates (default: current year).
    --day=D      Day of month to use (default: 15).
    -c, --csv    Use the CSV / download export format instead of the
                 on-screen format.

Example:
    php public/report/log/cli/print_dates_by_language.php --year=2026 --csv
EOT);
    exit(0);
}

$year = $options['year'];
$day = $options['day'];

// The log report uses two different format strings (see report/log/classes/table_log.php::col_time()):
// - on-screen:            strftimedatetimeaccurate       (e.g. '%d %B %Y, %I:%M:%S %p')
// - download/CSV export:  strftimedatetimeshortaccurate  (e.g. '%d/%m/%y, %H:%M:%S')
$formatstringid = $options['csv'] ? 'strftimedatetimeshortaccurate' : 'strftimedatetimeaccurate';

// All installed/translated languages, e.g. ['en' => 'English', 'de' => 'Deutsch', ...].
$languages = get_string_manager()->get_list_of_translations();

foreach ($languages as $langcode => $langname) {
    // Switch the active language so both the format string and the month / am-pm
    // names are resolved for this language (exactly as a user with this lang sees them).
    force_current_language($langcode);

    // The format string itself can be localised per language.
    $dateformat = get_string($formatstringid, 'core_langconfig');

    cli_heading("$langname ($langcode)");

    for ($month = 1; $month <= 12; $month++) {
        // Noon avoids any DST edge effects on the displayed day.
        $timestamp = make_timestamp($year, $month, $day, 12, 0, 0);
        cli_writeln(userdate($timestamp, $dateformat));
    }

    cli_writeln('');
}

// Restore the default language.
force_current_language($CFG->lang ?? 'en');
