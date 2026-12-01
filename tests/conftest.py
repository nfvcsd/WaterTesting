"""Shared fixtures for building small datalog files."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

import pytest

SAMPLE_DATALOG = Path(__file__).parent / "fixtures" / "cl17sc_sample.xml"
SAMPLE_READINGS = 11567

# split_sample cuts the sample's readings into [:FIRST_PART_END] and
# [SECOND_PART_START:], so the two files share OVERLAP readings, the way
# consecutive exports from the analyzer overlap.
FIRST_PART_END = 6000
SECOND_PART_START = 5500
OVERLAP = FIRST_PART_END - SECOND_PART_START

HEADER_ENTRY = """
  <Entry>
    <Time>  TIME  </Time>
    <CH1><Data>  FREE CL2  </Data></CH1>
    <CH2><Data>  FLOW RATE AVG  </Data></CH2>
  </Entry>"""


def entry(time: str, chlorine: str | None = None, flow: str | None = None) -> str:
    """One <Entry> element; pass None to leave a channel out."""
    channels = ""
    if chlorine is not None:
        channels += f"<CH1><Data>  {chlorine}  </Data></CH1>"
    if flow is not None:
        channels += f"<CH2><Data>  {flow}  </Data></CH2>"
    return f"<Entry><Time>  {time}  </Time>{channels}</Entry>"


@pytest.fixture
def sample_datalog() -> Path:
    return SAMPLE_DATALOG


@pytest.fixture
def write_datalog(tmp_path: Path) -> Callable[..., Path]:
    """Write a datalog with the standard header row followed by ``entries``."""

    def _write(*entries: str, header: str = HEADER_ENTRY) -> Path:
        path = tmp_path / "datalog.xml"
        path.write_text(
            '<?xml version="1.0" encoding="ISO-8859-1" ?>\n'
            "<Datalog>\n"
            "  <DeviceInfo>Device Name: CL17sc  </DeviceInfo>\n"
            "  <DeviceInfo>Device Location: TEST SITE  </DeviceInfo>\n"
            f"{header}\n" + "\n".join(entries) + "\n</Datalog>\n",
            encoding="latin-1",
        )
        return path

    return _write


@pytest.fixture
def split_sample(tmp_path: Path) -> tuple[Path, Path]:
    """The sample export as two overlapping files, like consecutive exports."""
    text = SAMPLE_DATALOG.read_text(encoding="latin-1")
    body_start = text.index("<Entry>")
    prefix = text[:body_start]  # XML declaration and <DeviceInfo> lines
    header, *readings = re.findall(r"<Entry>.*?</Entry>", text[body_start:], re.DOTALL)

    def write(name: str, chunk: list[str]) -> Path:
        path = tmp_path / name
        body = "\n".join([header, *chunk])
        path.write_text(f"{prefix}{body}\n</Datalog>\n", encoding="latin-1")
        return path

    return (
        write("first.xml", readings[:FIRST_PART_END]),
        write("second.xml", readings[SECOND_PART_START:]),
    )
