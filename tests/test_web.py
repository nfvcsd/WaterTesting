import json

from openpyxl import load_workbook

from tests.conftest import OVERLAP, SAMPLE_READINGS, entry
from water_report.web import (
    NO_READINGS,
    NOT_A_DATALOG,
    NOT_COMBINED_BAD_FILES,
    convert_files,
)


def convert(tmp_path, paths, *, merge=False, min_chlorine=None):
    request = {
        "files": [{"path": str(path), "name": path.name} for path in paths],
        "merge": merge,
        "min_chlorine": min_chlorine,
        "output_dir": str(tmp_path / "out"),
    }
    return json.loads(convert_files(json.dumps(request)))


def test_one_report_per_file_by_default(tmp_path, split_sample):
    result = convert(tmp_path, split_sample)

    assert result["errors"] == []
    first, second = result["reports"]
    assert first["sources"] == ["first.xml"]
    assert second["sources"] == ["second.xml"]
    assert first["filename"] != second["filename"]
    assert first["readings"] + second["readings"] == SAMPLE_READINGS + OVERLAP
    for report in result["reports"]:
        assert load_workbook(report["path"])["Daily Summary"]["A1"].value == "Date"


def test_merge_makes_one_report_counting_overlap_once(tmp_path, split_sample):
    result = convert(tmp_path, split_sample, merge=True, min_chlorine=0.2)

    assert result["errors"] == []
    (report,) = result["reports"]
    assert report["filename"] == "2023-12-28_to_2024-01-17.xlsx"
    assert report["sources"] == ["first.xml", "second.xml"]
    assert report["days"] == 21
    assert report["readings"] == SAMPLE_READINGS
    assert report["duplicates"] == OVERLAP
    assert "12/30/2023" in report["low_days"]

    about = load_workbook(report["path"])["About"]
    values = {row[0]: row[1] for row in about.iter_rows(values_only=True)}
    assert values["Source files"] == "first.xml\nsecond.xml"


def test_bad_file_is_reported_and_the_rest_still_convert(tmp_path, sample_datalog):
    bad = tmp_path / "notes.xml"
    bad.write_text("<Notes/>")

    result = convert(tmp_path, [sample_datalog, bad])

    assert len(result["reports"]) == 1
    assert result["errors"] == [{"source": "notes.xml", "message": NOT_A_DATALOG}]


def test_merge_stops_if_any_file_is_bad(tmp_path, sample_datalog):
    bad = tmp_path / "notes.xml"
    bad.write_text("not xml at all")

    result = convert(tmp_path, [sample_datalog, bad], merge=True)

    assert result["reports"] == []
    assert result["errors"] == [
        {"source": "notes.xml", "message": NOT_A_DATALOG},
        {"source": None, "message": NOT_COMBINED_BAD_FILES},
    ]


def test_merge_refuses_different_analyzers(tmp_path, split_sample):
    first, second = split_sample
    second.write_text(
        second.read_text(encoding="latin-1").replace("200560011147", "999"), encoding="latin-1"
    )

    result = convert(tmp_path, [first, second], merge=True)

    assert result["reports"] == []
    (error,) = result["errors"]
    assert error["source"] is None
    assert "200560011147, 999" in error["message"]
    assert "Uncheck" in error["message"]


def test_same_file_twice_gets_distinct_names(tmp_path, sample_datalog):
    result = convert(tmp_path, [sample_datalog, sample_datalog])

    assert [r["filename"] for r in result["reports"]] == [
        "2023-12-28_to_2024-01-17.xlsx",
        "2023-12-28_to_2024-01-17 (2).xlsx",
    ]


def test_explains_empty_datalog(tmp_path, write_datalog):
    path = write_datalog(entry("2023/12/28 10:15:00 AM"))

    result = convert(tmp_path, [path])

    assert result == {"reports": [], "errors": [{"source": "datalog.xml", "message": NO_READINGS}]}
