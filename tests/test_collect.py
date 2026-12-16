"""File format and failure handling checks. No network or organization records required."""

import io
import os
from pathlib import Path

import pandas as pd
import pytest

from ulsan_rd.collect import Portal, distinct_projects, main, standardize_mss

PENSION = (
    "자료생성년월 DATA_CRT_YM,사업장명,사업자등록번호,적용일자,가입자수(고지인원 수 포함),"
    "신규취득자수,상실가입자수,법정동주소광역시도코드,사업장도로명상세주소\n"
)


def test_current_release_then_history(monkeypatch):
    portal = Portal("nps")
    pages = iter(
        [
            f"fn_fileDataDown('{portal.dataset}', 'uddi:current')",
            '<a data-public-pk="uddi:past" data-public-detail-sn="1"></a>' * 2,
        ]
    )
    monkeypatch.setattr(portal, "request", lambda *args, **kwargs: io.BytesIO(next(pages).encode()))
    assert portal.releases() == ["uddi:current", "uddi:past"]


def test_stop_at_verification(monkeypatch, tmp_path):
    portal = Portal("mss")
    responses = iter(
        [
            b'{"status":true, "atchFileId":"", "fileDetailSn":""}',
            b'{"needCaptcha":true}',
        ]
    )
    monkeypatch.setattr(portal, "request", lambda *args, **kwargs: io.BytesIO(next(responses)))
    with pytest.raises(ValueError, match="verification"):
        portal.download("", tmp_path / "download.csv")
    assert not list(tmp_path.iterdir())


def test_pension_file_priority_and_null_fields(tmp_path):
    # Only reference dates and geography are populated. Never turn missing counts into zeros.
    newest, older = tmp_path / "new.csv", tmp_path / "old.csv"
    newest.write_text(PENSION + "2020-02,,,,,,,31,\n2020-02,,,,,,,,울산\n", encoding="cp949")
    older.write_text(PENSION + "202002,,,,,,,31,\n202001,,,,,,,11,\n", encoding="utf-8-sig")
    dest = tmp_path / "private"
    main(["nps", "--input", str(newest), str(older), "--output", str(dest)])
    monthly = pd.read_csv(dest / "nps.csv.gz", dtype="string")
    assert monthly.ym.tolist() == ["202002", "202002"]
    assert monthly[["name", "bn6", "n", "acq", "loss"]].isna().all().all()
    assert pd.read_csv(dest / "manifest.csv").retained.tolist() == [2, 0]
    assert newest.exists() and older.exists()


def test_mss_historical_headers_and_incomplete_matches():
    headers = ["사업년도", "과제명", "주관기관명", "세부공고명", "산업기술표준분류"]
    raw = pd.DataFrame([["2019년", "", "", "", ""]] * 2, columns=headers, dtype="string")
    projects = standardize_mss(raw)
    assert projects.year.tolist() == [2019, 2019]
    assert projects[["notice", "project_id", "lead_org"]].isna().all().all()
    assert len(distinct_projects(projects)) == 2


@pytest.mark.parametrize("content", ["<html>blocked", "", PENSION + "201913,,,,,,,31,\n"])
def test_invalid_input_leaves_no_release(tmp_path, content, capsys):
    path = tmp_path / "confidential.csv"
    path.write_text(content, encoding="utf-8")
    dest = tmp_path / "private"
    with pytest.raises(SystemExit):
        main(["nps", "--input", str(path), "--output", str(dest)])
    assert list(tmp_path.iterdir()) == [path]
    assert path.name not in capsys.readouterr().err


def test_refuse_repository_or_existing_destination(tmp_path):
    (tmp_path / ".git").mkdir()
    for path in (tmp_path, tmp_path / "private", Path("relative")):
        with pytest.raises(SystemExit):
            main(["mss", "--input", "unused.csv", "--output", str(path)])
    assert not (tmp_path / "private").exists()


def test_archived_nps_extracts():
    root = os.getenv("ULSAN_RD_NPS_ARCHIVE")
    if not root:
        pytest.skip("Set ULSAN_RD_NPS_ARCHIVE to check the archived monthly extracts")
    from ulsan_rd.collect import standardize_nps

    files = sorted(Path(root).glob("*.csv.gz"))
    assert len(files) == 132
    total = 0
    months = set()
    for path in files:
        data = pd.read_csv(path, dtype="string", keep_default_na=False)
        rows = standardize_nps(data)
        assert len(rows) == data.in_ulsan.eq("1").sum()
        total += len(rows)
        months.update(rows.ym.unique())
    assert (len(months), total) == (132, 1_174_960)
