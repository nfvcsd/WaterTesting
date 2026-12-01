from datetime import datetime

import pytest

from tests.conftest import OVERLAP, SAMPLE_DATALOG, SAMPLE_READINGS
from water_report.merge import DifferentAnalyzersError, merge_datalogs
from water_report.parse import Datalog, Reading, read_datalog


def datalog(serial: str | None, *readings: tuple[str, float], skipped: int = 0) -> Datalog:
    info = {} if serial is None else {"Serial Number": serial}
    return Datalog(
        device_info=info,
        readings=[Reading(datetime.fromisoformat(t), cl2, 190.0) for t, cl2 in readings],
        skipped_entries=skipped,
    )


def test_overlapping_exports_rebuild_the_original(split_sample):
    first, second = (read_datalog(path) for path in split_sample)

    merged = merge_datalogs([first, second])

    assert merged.readings == read_datalog(SAMPLE_DATALOG).readings
    assert len(merged.readings) == SAMPLE_READINGS
    assert merged.duplicate_readings == OVERLAP


def test_readings_come_out_in_time_order_whatever_the_file_order():
    later = datalog("1", ("2024-01-02 00:00", 0.5))
    earlier = datalog("1", ("2024-01-01 00:00", 0.4))

    merged = merge_datalogs([later, earlier])

    assert [r.timestamp.day for r in merged.readings] == [1, 2]


def test_first_file_wins_when_timestamps_match():
    first = datalog("1", ("2024-01-01 00:00", 0.4))
    second = datalog("1", ("2024-01-01 00:00", 0.9))

    merged = merge_datalogs([first, second])

    assert [r.free_chlorine for r in merged.readings] == [0.4]
    assert merged.duplicate_readings == 1


def test_refuses_files_from_different_analyzers():
    with pytest.raises(DifferentAnalyzersError, match="111, 222"):
        merge_datalogs([datalog("222", ("2024-01-01", 0.4)), datalog("111", ("2024-01-02", 0.4))])


def test_files_without_a_serial_number_are_not_checked():
    merged = merge_datalogs([datalog(None, ("2024-01-01", 0.4)), datalog("1", ("2024-01-02", 0.4))])

    assert len(merged.readings) == 2


def test_adds_up_skipped_entries():
    merged = merge_datalogs([datalog("1", skipped=2), datalog("1", skipped=3)])

    assert merged.skipped_entries == 5


def test_needs_at_least_one_datalog():
    with pytest.raises(ValueError, match="No datalogs"):
        merge_datalogs([])
