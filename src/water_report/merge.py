"""Combine several datalog exports from the same analyzer into one.

The analyzer's exports usually overlap (one ends on the day the next begins),
so a reading that appears in more than one file is counted once.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from water_report.parse import Datalog, Reading

SERIAL_NUMBER = "Serial Number"


class DifferentAnalyzersError(ValueError):
    """The files came from different analyzers, so combining them would mix sites."""

    def __init__(self, serial_numbers: set[str]) -> None:
        self.serial_numbers = sorted(serial_numbers)
        super().__init__(
            "These files come from different analyzers "
            f"(serial numbers {', '.join(self.serial_numbers)})."
        )


def merge_datalogs(datalogs: Sequence[Datalog]) -> Datalog:
    """One datalog with every reading from ``datalogs``, in time order.

    When two files share a timestamp, the reading from the earlier file in
    ``datalogs`` is kept. Raises DifferentAnalyzersError if the files' serial
    numbers differ (files without a serial number are not checked).
    """
    if not datalogs:
        raise ValueError("No datalogs to merge")

    serial_numbers = {d.device_info.get(SERIAL_NUMBER) for d in datalogs} - {None, ""}
    if len(serial_numbers) > 1:
        raise DifferentAnalyzersError(serial_numbers)

    by_time: dict[datetime, Reading] = {}
    total = 0
    for datalog in datalogs:
        total += len(datalog.readings)
        for reading in datalog.readings:
            by_time.setdefault(reading.timestamp, reading)

    return Datalog(
        device_info=dict(datalogs[0].device_info),
        readings=sorted(by_time.values(), key=lambda reading: reading.timestamp),
        skipped_entries=sum(d.skipped_entries for d in datalogs),
        duplicate_readings=total - len(by_time),
    )
