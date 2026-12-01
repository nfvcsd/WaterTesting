"""Command-line entry point: ``water-report LOG.xml [LOG.xml ...] [--merge]``."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from xml.etree.ElementTree import ParseError

from water_report.merge import DifferentAnalyzersError, merge_datalogs
from water_report.parse import Datalog, read_datalog
from water_report.report import Report, make_report, unique_filenames

log = logging.getLogger("water_report")


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s: %(message)s",
    )

    datalogs = _read_datalogs(args.datalogs)
    all_read = len(datalogs) == len(args.datalogs)

    if args.merge:
        if not all_read:
            log.error("Not merging because some files couldn't be read")
            return 1
        try:
            merged = merge_datalogs([datalog for _, datalog in datalogs])
        except DifferentAnalyzersError as error:
            log.error("%s Run without --merge to get a report for each.", error)
            return 1
        reports = [make_report(merged, [path.name for path, _ in datalogs], args.min_chlorine)]
    else:
        reports = [
            make_report(datalog, [path.name], args.min_chlorine) for path, datalog in datalogs
        ]

    names = unique_filenames([report.filename for report in reports])
    saved = [
        _save(report, args.output or args.output_dir / name, args)
        for report, name in zip(reports, names, strict=True)
    ]
    return 0 if all_read and all(saved) else 1


def _read_datalogs(paths: list[Path]) -> list[tuple[Path, Datalog]]:
    """Read every file, logging (and leaving out) any that can't be used."""
    datalogs = []
    for path in paths:
        try:
            datalog = read_datalog(path)
        except (OSError, ParseError, ValueError) as error:
            log.error("Could not read %s: %s", path, error)
            continue
        if datalog.readings:
            datalogs.append((path, datalog))
        else:
            log.error("No readings found in %s", path)
    return datalogs


def _save(report: Report, output: Path, args: argparse.Namespace) -> bool:
    if output.exists() and not args.force:
        log.error("%s already exists; use --force to overwrite it", output)
        return False

    output.parent.mkdir(parents=True, exist_ok=True)
    report.workbook.save(output)
    log.info(
        "Wrote %s (%d days, %d readings)",
        output,
        len(report.summaries),
        len(report.datalog.readings),
    )
    if report.datalog.duplicate_readings:
        log.info("Counted %d overlapping readings once", report.datalog.duplicate_readings)
    if report.low_days:
        log.warning(
            "Free chlorine fell below %.2f mg/L on %d day(s): %s",
            args.min_chlorine,
            len(report.low_days),
            ", ".join(day.strftime("%m/%d/%Y") for day in report.low_days),
        )
    return True


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="water-report",
        description="Summarize Hach CL17sc datalog exports into daily Excel reports.",
    )
    parser.add_argument(
        "datalogs",
        nargs="+",
        type=_existing_file,
        metavar="datalog",
        help="datalog .xml exported from the CL17sc (one or more)",
    )
    parser.add_argument(
        "-m",
        "--merge",
        action="store_true",
        help="combine all files into one report (overlapping readings are counted once)",
    )
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument(
        "-o",
        "--output",
        type=Path,
        help="report path, for a single report (default: named by date range)",
    )
    destination.add_argument(
        "-d",
        "--output-dir",
        type=Path,
        default=Path.cwd(),
        help="folder for auto-named reports (default: current folder)",
    )
    parser.add_argument(
        "--min-chlorine",
        type=float,
        metavar="MG_L",
        help="highlight and count free chlorine readings below this value (mg/L)",
    )
    parser.add_argument("-f", "--force", action="store_true", help="overwrite existing reports")
    parser.add_argument("-v", "--verbose", action="store_true", help="show skipped entries")

    args = parser.parse_args(argv)
    if args.output and len(args.datalogs) > 1 and not args.merge:
        parser.error("--output names a single report; use --output-dir or add --merge")
    return args


def _existing_file(value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"file not found: {path}")
    return path


if __name__ == "__main__":
    sys.exit(main())
