from datetime import date

import pytest

from water_report.parse import Datalog, read_datalog
from water_report.report import make_report, unique_filenames


def test_report_for_the_sample(sample_datalog):
    report = make_report(read_datalog(sample_datalog), ["sample.xml"], min_chlorine=0.05)

    assert report.filename == "2023-12-28_to_2024-01-17.xlsx"
    assert report.sources == ("sample.xml",)
    assert len(report.summaries) == 21
    assert report.days_without_readings == 0
    assert report.low_days == [date(2023, 12, 30)]


def test_refuses_a_datalog_without_readings():
    with pytest.raises(ValueError, match="no readings"):
        make_report(Datalog(), ["empty.xml"])


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        (["a.xlsx", "b.xlsx"], ["a.xlsx", "b.xlsx"]),
        (["a.xlsx", "a.xlsx", "a.xlsx"], ["a.xlsx", "a (2).xlsx", "a (3).xlsx"]),
        (["a.xlsx", "a (2).xlsx", "a.xlsx"], ["a.xlsx", "a (2).xlsx", "a (3).xlsx"]),
        ([], []),
    ],
)
def test_unique_filenames(names, expected):
    assert unique_filenames(names) == expected
