"""Turn a datalog into a finished report. Shared by the CLI and the web page."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import PurePath

from openpyxl import Workbook

from water_report.excel import build_workbook, report_filename
from water_report.parse import Datalog
from water_report.summarize import DailySummary, days_without_readings, summarize_by_day


@dataclass(frozen=True)
class Report:
    filename: str
    workbook: Workbook
    sources: tuple[str, ...]
    datalog: Datalog
    summaries: list[DailySummary]

    @property
    def low_days(self) -> list[date]:
        """Days with at least one free chlorine reading below the minimum."""
        return [s.day for s in self.summaries if s.chlorine_below_minimum]

    @property
    def days_without_readings(self) -> int:
        return days_without_readings(self.summaries)


def make_report(
    datalog: Datalog,
    sources: Sequence[str],
    min_chlorine: float | None = None,
) -> Report:
    """Summarize ``datalog`` by day and build its workbook."""
    if not datalog.readings:
        raise ValueError("The datalog has no readings")
    summaries = summarize_by_day(datalog.readings, min_chlorine=min_chlorine)
    return Report(
        filename=report_filename(datalog),
        workbook=build_workbook(datalog, summaries, sources, min_chlorine),
        sources=tuple(sources),
        datalog=datalog,
        summaries=summaries,
    )


def unique_filenames(names: Sequence[str]) -> list[str]:
    """Make names distinct by adding " (2)", " (3)", ... to repeats."""
    used: set[str] = set()
    unique = []
    for name in names:
        path = PurePath(name)
        candidate, copy = name, 1
        while candidate in used:
            copy += 1
            candidate = f"{path.stem} ({copy}){path.suffix}"
        used.add(candidate)
        unique.append(candidate)
    return unique
