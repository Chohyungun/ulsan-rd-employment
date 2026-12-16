"""Read the first worksheet of each annual survey after checking its header layout."""

import argparse
import hashlib
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

import openpyxl
import pandas as pd
from openpyxl.utils.exceptions import InvalidFileException

from .collect import _private_destination
from .survey import _FORMS, _MONEY


@dataclass(frozen=True)
class Wave:
    headers: int
    biz: int
    sector: int
    direct: int | None
    # Each employment block gives year-end total, year-end R&D and current R&D.
    staff: tuple[tuple[int, int | None, int | None], ...]
    # Revenue and R&D pairs in chronological order, ending in the preceding fiscal year.
    finance: tuple[tuple[tuple[int, int], ...], ...]


_STAFF = ((169, 172, 179), (188, 192, 199), (208, 211, 218))
_WAVES = {
    2016: Wave(5, 12, 48, None, ((95, None, 98),), (((80, 83), (73, 76), (66, 69)),)),
    2017: Wave(2, 10, 2, 103, ((83, None, 91),), (((63, 65), (68, 70), (73, 75)),)),
    2018: Wave(1, 2, 4, 86, ((94, None, 106),), (((43, 46), (50, 53), (57, 60)),)),
    2019: Wave(2, 14, 2, 7, ((90, 93, None),), (((57, 59), (62, 64), (67, 69)),)),
    2020: Wave(2, 6, 3, 64, ((85, 92, None),), (((54, 60), (55, 61), (56, 62)),)),
    2021: Wave(2, 2, 5, 1, ((112, 115, 122),), (((45, 47), (50, 52), (55, 57)),)),
    2022: Wave(
        2,
        12,
        4,
        1,
        _STAFF,
        (
            ((64, 66), (69, 71), (74, 76)),
            ((80, 82), (85, 87), (90, 92)),
            ((97, 99), (102, 104), (107, 109)),
        ),
    ),
    2023: Wave(
        2,
        2,
        7,
        1,
        _STAFF,
        (
            ((95, 97), (100, 102), (105, 107)),
            ((110, 112), (115, 117), (120, 122)),
            ((126, 128), (131, 133), (136, 138)),
        ),
    ),
    2024: Wave(
        2,
        2,
        7,
        1,
        ((110, 113, 119), (127, 131, 137), (146, 149, 155)),
        (((68, 70),), ((73, 75),), ((79, 81),)),
    ),
    2025: Wave(
        4,
        2,
        7,
        1,
        ((141, 144, 150), (158, 162, 168), (177, 180, 186)),
        (
            ((82, 84),),
            ((87, 89), (92, 94), (97, 99)),
            ((103, 105), (108, 110), (113, 115)),
        ),
    ),
}
# Hash of the header cells only. Reject shifted columns, including same-width changes.
_HEADERS = {
    2016: "e328ea7398b9bea570446be7197be71891f0d2445bf314a6e28b6453e4554183",
    2017: "19f4f82912b8091e9e0216242da1a1e6b3f3040cb0800c2b5fd8d8ee3ca03c06",
    2018: "2fe6cb0791d93af27f75eafa8767230d64cb055ad8ea223695d7755ba31ae4ca",
    2019: "14309abb6e218677665f2176686e327f2c0e86733afb9b3e3488a34519911ceb",
    2020: "4dbbde105eede099ab09e91388d868821c6672437e365433e3d00495f7e716c6",
    2021: "699d1d4f1231780f6bcd6df15d3b4736ed41d2e14974bc03652162eb65695fcc",
    2022: "4053b48f8d9b3574ee92ce636d835d473772266412cdcc1b4e3a21ebdc4753b4",
    2023: "2668243cddc6942ebbca83c375a6de99cd3231e9f35ca82140ab9d8a7f0b703b",
    2024: "65352b192d0e185e3cbfa46fb78141521f5164dd77834f2a813c45918da8db8d",
    2025: "93da01c857b609c17fbf8fd5f55a67371e1b0d2279ed85369df36209dcdc83ff",
}
_MISSING = {99999, 999999, 9999999, 99998, 999998, 99997, 9999, 9998}


def _text(value):
    return "" if value is None else str(value).strip()


def _number(value):
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        token = re.match(r"^-?\d+(?:\.\d+)?", _text(value).replace(",", ""))
        if not token:
            return None
        number = float(token[0])
    return number if number not in _MISSING and math.isfinite(number) else None


def _registration(value):
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    digits = re.sub(r"\D", "", _text(value))
    return digits.zfill(10) if len(digits) in (9, 10) else None


def _pick(blocks):
    """Choose independently by revenue and employment, preferring a positive entry."""
    if len(blocks) == 1:
        return 0
    fallback = None
    for index, values in enumerate(blocks):
        for value in values:
            if value is not None:
                if value > 0:
                    return index
                if fallback is None:
                    fallback = index
    return fallback


def _extract(year, wave, index, row):
    flag = _text(row[wave.direct]) if wave.direct is not None else ""
    direct = year == 2016 or (bool(flag) if year <= 2020 else flag.startswith("1"))
    staff = _pick([[_number(row[block[0]])] for block in wave.staff])
    basis = "미구분" if len(wave.staff) == 1 else "없음"
    counts = [None] * 3
    if staff is not None:
        if len(wave.staff) > 1:
            basis = ("단독", "분리", "전체")[staff]
        counts = [_number(row[col]) if col is not None else None for col in wave.staff[staff]]
    total, end_rd, current_rd = counts
    sector = row[wave.sector]
    # The 2016 sector column was imported as floating-point codes before empty rows were removed.
    if year == 2016 and isinstance(sector, int):
        sector = float(sector)
    form = (
        year,
        index,
        _registration(row[wave.biz]),
        int(direct),
        _text(sector),
        basis,
        year - 1,
        total,
        current_rd,
        end_rd,
    )
    choice = _pick([[_number(row[rev]) for rev, _ in block] for block in wave.finance])
    block = wave.finance[choice] if choice is not None else ()
    periods = max(map(len, wave.finance))
    records = []
    for lag in range(periods, 0, -1):
        revenue = spending = selection = None
        blank = True
        if lag <= len(block):
            rev, rd = block[-lag]
            revenue, spending = _number(row[rev]), _number(row[rd])
            blank = not _text(row[rd])
            if year == 2018:
                selection = _text(row[rd - 1])
        records.append((year, index, year - lag, revenue, spending, int(blank), selection))
    return form, records


def extract_wave(year, path):
    wave = _WAVES[year]
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    forms, finance = [], []
    try:
        rows = book.worksheets[0].iter_rows(values_only=True)
        header = [[str(cell or "").strip() for cell in next(rows, ())] for _ in range(wave.headers)]
        if hashlib.sha256(json.dumps(header).encode()).hexdigest() != _HEADERS[year]:
            raise ValueError(f"Unrecognized {year} worksheet layout")
        for row in rows:
            if sum(value is not None for value in row) <= 3:
                continue
            form, records = _extract(year, wave, len(forms), row)
            forms.append(form)
            finance.extend(records)
    finally:
        book.close()
    if not forms:
        raise ValueError(f"No responses for {year}")
    return pd.DataFrame(forms, columns=_FORMS), pd.DataFrame(finance, columns=_MONEY)


def extract_workbooks(folder):
    files = {}
    for path in folder.iterdir():
        if path.suffix.lower() != ".xlsx" or path.name.startswith("~$"):
            continue
        years = re.findall(r"(?<!\d)20\d{2}(?!\d)", path.stem)
        if len(years) != 1 or int(years[0]) in files:
            raise ValueError("Ambiguous survey year")
        files[int(years[0])] = path
    if files.keys() != _WAVES.keys():
        raise ValueError("Expected one workbook for each year from 2016 to 2025")
    tables = [extract_wave(year, files[year]) for year in _WAVES]
    return tuple(pd.concat(group, ignore_index=True) for group in zip(*tables, strict=True))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        dest = _private_destination(args.output)
        forms, finance = extract_workbooks(args.folder)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=dest.parent) as tmp:
            output = Path(tmp) / "tables"
            output.mkdir(mode=0o700)
            forms.to_csv(output / "survey_firm.csv", index=False)
            finance.to_csv(output / "fy_long.csv", index=False)
            output.rename(dest)
        print(f"{len(forms)} responses, {len(finance)} fiscal-year records")
    except (
        OSError,
        ValueError,
        BadZipFile,
        InvalidFileException,
        IndexError,
        KeyError,
        ParseError,
    ):
        parser.error("Check the ten annual workbooks, header layouts and private output directory.")


if __name__ == "__main__":
    main()
