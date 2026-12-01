import logging

import pytest
from openpyxl import load_workbook

from water_report.cli import main

EXPECTED_NAME = "2023-12-28_to_2024-01-17.xlsx"


def test_writes_report_named_by_date_range(tmp_path, sample_datalog):
    assert main([str(sample_datalog), "--output-dir", str(tmp_path)]) == 0

    report = load_workbook(tmp_path / EXPECTED_NAME)
    assert report["Daily Summary"].max_row == 22  # header + 21 days


def test_will_not_overwrite_without_force(tmp_path, sample_datalog):
    output = tmp_path / "report.xlsx"
    output.write_text("keep me")

    assert main([str(sample_datalog), "-o", str(output)]) == 1
    assert output.read_text() == "keep me"

    assert main([str(sample_datalog), "-o", str(output), "--force"]) == 0
    assert load_workbook(output)["Daily Summary"]["A1"].value == "Date"


def test_warns_about_low_chlorine_days(tmp_path, sample_datalog, caplog):
    with caplog.at_level(logging.WARNING):
        main([str(sample_datalog), "-d", str(tmp_path), "--min-chlorine", "0.2"])

    assert "fell below 0.20 mg/L" in caplog.text


def test_reports_unreadable_file(tmp_path, caplog):
    bad = tmp_path / "bad.xml"
    bad.write_text("not xml")

    assert main([str(bad), "-d", str(tmp_path)]) == 1
    assert "Could not read" in caplog.text


def test_one_report_per_file(tmp_path, split_sample):
    out = tmp_path / "reports"

    assert main([*map(str, split_sample), "-d", str(out)]) == 0

    assert len(list(out.glob("*.xlsx"))) == 2


def test_merge_writes_one_combined_report(tmp_path, split_sample, caplog):
    out = tmp_path / "reports"

    with caplog.at_level(logging.INFO):
        assert main([*map(str, split_sample), "--merge", "-d", str(out)]) == 0

    (report,) = out.glob("*.xlsx")
    assert report.name == EXPECTED_NAME
    assert load_workbook(report)["Daily Summary"].max_row == 22
    assert "overlapping readings once" in caplog.text


def test_output_path_needs_a_single_report(tmp_path, split_sample, capsys):
    args = [*map(str, split_sample), "-o", str(tmp_path / "r.xlsx")]

    with pytest.raises(SystemExit):
        main(args)
    assert "--output names a single report" in capsys.readouterr().err

    assert main([*args, "--merge"]) == 0


def test_bad_file_fails_the_run_but_others_are_written(tmp_path, sample_datalog):
    bad = tmp_path / "bad.xml"
    bad.write_text("not xml")
    out = tmp_path / "reports"

    assert main([str(sample_datalog), str(bad), "-d", str(out)]) == 1
    assert (out / EXPECTED_NAME).exists()


def test_merge_refuses_when_a_file_is_bad(tmp_path, sample_datalog, caplog):
    bad = tmp_path / "bad.xml"
    bad.write_text("not xml")

    assert main([str(sample_datalog), str(bad), "--merge", "-d", str(tmp_path)]) == 1
    assert "Not merging" in caplog.text
    assert not (tmp_path / EXPECTED_NAME).exists()
