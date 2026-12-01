"""Entry point for the browser converter (runs under Pyodide on GitHub Pages).

The page's web worker writes the chosen XML files into Pyodide's in-memory
filesystem, calls :func:`convert_files`, then reads each workbook back out and
hands it to the browser as a download. Nothing leaves the user's computer.

Requests and results are JSON so the JavaScript side never has to unpack
Python objects or tracebacks.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from xml.etree.ElementTree import ParseError

from water_report.merge import DifferentAnalyzersError, merge_datalogs
from water_report.parse import Datalog, read_datalog
from water_report.report import Report, make_report, unique_filenames

NOT_A_DATALOG = (
    "This doesn't look like a CL17sc datalog. Choose the .xml file exported from the analyzer."
)
NO_READINGS = "This datalog has no readings in it."
NOT_COMBINED_BAD_FILES = (
    "Nothing was combined because some files couldn't be read. "
    "Remove them, or uncheck “Combine”, and try again."
)
NOT_COMBINED_DIFFERENT_ANALYZERS = (
    "{error} They weren't combined so the report doesn't mix sites. "
    "Uncheck “Combine” to make a separate report for each."
)


@dataclass(frozen=True)
class SourceFile:
    path: Path
    name: str


def convert_files(request_json: str) -> str:
    """Build reports for the files in a JSON request and save them.

    Request::

        {"files": [{"path": "/tmp/in/0.xml", "name": "a.xml"}, ...],
         "merge": false, "min_chlorine": 0.3, "output_dir": "/tmp/out"}

    Response::

        {"reports": [{"filename": ..., "path": ..., "sources": [...], "days": ...}],
         "errors": [{"source": "a.xml" or null, "message": "..."}]}

    Without "merge", each readable file gets its own report and unreadable
    files are listed in "errors". With "merge", all files go into one report,
    or none if any file can't be read or they come from different analyzers.
    """
    request = json.loads(request_json)
    files = [SourceFile(Path(f["path"]), f["name"]) for f in request["files"]]
    output_dir = Path(request["output_dir"])
    min_chlorine = request.get("min_chlorine")

    datalogs, errors = _read_all(files)
    if request.get("merge"):
        reports = _merged_report(datalogs, errors, min_chlorine)
    else:
        reports = [make_report(datalog, [name], min_chlorine) for name, datalog in datalogs]

    output_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for report, filename in zip(
        reports, unique_filenames([r.filename for r in reports]), strict=True
    ):
        path = output_dir / filename
        report.workbook.save(path)
        results.append(_describe(report, filename, path))

    return json.dumps({"reports": results, "errors": errors})


def _read_all(files: list[SourceFile]) -> tuple[list[tuple[str, Datalog]], list[dict]]:
    datalogs, errors = [], []
    for file in files:
        try:
            datalog = read_datalog(file.path)
        except (ParseError, ValueError):
            errors.append(_error(NOT_A_DATALOG, file.name))
            continue
        if datalog.readings:
            datalogs.append((file.name, datalog))
        else:
            errors.append(_error(NO_READINGS, file.name))
    return datalogs, errors


def _merged_report(
    datalogs: list[tuple[str, Datalog]],
    errors: list[dict],
    min_chlorine: float | None,
) -> list[Report]:
    """The one combined report, or none (with the reason added to ``errors``)."""
    if errors:
        errors.append(_error(NOT_COMBINED_BAD_FILES))
        return []
    try:
        merged = merge_datalogs([datalog for _, datalog in datalogs])
    except DifferentAnalyzersError as error:
        errors.append(_error(NOT_COMBINED_DIFFERENT_ANALYZERS.format(error=error)))
        return []
    return [make_report(merged, [name for name, _ in datalogs], min_chlorine)]


def _describe(report: Report, filename: str, path: Path) -> dict:
    return {
        "filename": filename,
        "path": str(path),
        "sources": list(report.sources),
        "days": len(report.summaries),
        "days_without_readings": report.days_without_readings,
        "readings": len(report.datalog.readings),
        "skipped": report.datalog.skipped_entries,
        "duplicates": report.datalog.duplicate_readings,
        "low_days": [day.strftime("%m/%d/%Y") for day in report.low_days],
    }


def _error(message: str, source: str | None = None) -> dict:
    return {"source": source, "message": message}
