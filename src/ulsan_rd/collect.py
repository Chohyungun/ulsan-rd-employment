"""Download public file releases or standardize local copies in a private directory."""

import argparse
import gzip
import hashlib
import json
import re
import shutil
import time
from http.client import HTTPException
from http.cookiejar import CookieJar
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener

import pandas as pd

from .linkage import _name

BASE = "https://www.data.go.kr"
DATASETS = {"nps": "15083277", "mss": "3044610"}
NPS = {
    "ym": ("자료생성년월", "자료생성연월"),
    "name": ("사업장명",),
    "bn6": ("사업자등록번호",),
    "adpt": ("적용일자",),
    "n": ("가입자수",),
    "acq": ("신규취득자수",),
    "loss": ("상실가입자수",),
    "status": ("사업장가입상태코드",),
    "indnm": ("사업장업종코드명",),
    "ind": ("사업장업종코드",),
    "sgg": ("법정동주소광역시시군구코드",),
    "wtype": ("사업장형태구분코드",),
    "scsn": ("탈퇴일자",),
}
MSS = {
    "year": ("사업년도", "사업연도", "연도", "협약년도"),
    "project_id": ("과제번호",),
    "title": ("과제명",),
    "program": ("사업명", "세부사업", "내역사업명"),
    "notice": ("공고명",),
    "lead_org": ("주관기관", "수행기관", "주관기업"),
    "mgmt_org": ("관리기관",),
    "agency": ("전문기관",),
    "tech_class": ("산업기술분류", "산업기술표준분류", "기술분류"),
}


class Portal:
    """The two datasets use the portal's file catalogue and a single history response."""

    def __init__(self, source):
        self.dataset = DATASETS[source]
        self.page = f"/data/{self.dataset}/fileData.do"
        self.session = build_opener(HTTPCookieProcessor(CookieJar()))

    def request(self, path, *, query=None, form=None):
        url = BASE + path
        if query:
            url += "?" + urlencode(query)
        body = urlencode(form).encode() if form else None
        req = Request(url, data=body, headers={"Referer": BASE + self.page})
        response = self.session.open(req, timeout=600)
        if response.status != 200:
            response.close()
            raise ValueError("Unexpected HTTP response")
        return response

    def releases(self):
        with self.request(self.page) as response:
            page = response.read().decode()
        current = re.search(
            rf"""fn_fileDataDown\(\s*['"]{self.dataset}['"],\s*['"](uddi:[^'"]+)""", page
        )
        if not current:
            raise ValueError("Current release missing")
        first = current[1]
        form = {"publicDataPk": self.dataset, "publicDataDetailPk": first}
        with self.request("/tcs/dss/selectHistAndCsvData.do", form=form) as response:
            history = response.read().decode()
        archives = re.findall(r"""data-public-pk=['"](uddi:[^"']+)['"]""", history)
        if not archives or len(archives) != history.count("data-public-detail-sn="):
            raise ValueError("Incomplete release catalogue")
        return list(dict.fromkeys([first, *archives]))

    def download(self, release, dest):
        query = {
            "recommendDataYn": "Y",
            "publicDataPk": self.dataset,
            "publicDataDetailPk": release,
        }
        with self.request("/tcs/dss/selectFileDataDownload.do", query=query) as response:
            meta = json.load(response)
        if meta["status"] not in (True, "true"):
            raise ValueError("File unavailable")
        attachment = {key: meta[key] for key in ("atchFileId", "fileDetailSn")}
        with self.request("/cmm/cmm/check-limit.json", form=attachment) as response:
            if json.load(response)["needCaptcha"] is not False:
                raise ValueError("Portal requires manual verification")
        attachment["dataNm"] = meta["dataSetFileDetailInfo"].get("dataNm", "")
        with self.request("/cmm/cmm/fileDownload.do", query=attachment) as response:
            size = response.headers.get("Content-Length")
            with dest.open("xb") as stream:
                shutil.copyfileobj(response, stream, length=1 << 20)
            if size and dest.stat().st_size != int(size):
                raise ValueError("Truncated file")


def _fields(frame, schema, required):
    # Headers may include SQL types or lengthy parenthetical definitions.
    labels = {col: re.sub(r"\s+", "", col) for col in frame}
    result = pd.DataFrame(index=frame.index)
    for field, prefixes in schema.items():
        column = next(
            (col for prefix in prefixes for col, name in labels.items() if name.startswith(prefix)),
            None,
        )
        if column is None:
            if field in required:
                raise ValueError(f"Missing required field {field}")
            result[field] = pd.Series(pd.NA, index=frame.index, dtype="string")
        else:
            result[field] = frame[column].str.strip().replace("", pd.NA)
            del labels[column]
    return result


def _register_keys(register):
    if not {"unit", "biz", "name"} <= set(register):
        raise ValueError("Expected unit, biz and name in the register")
    keys = {}
    for number, company in zip(register.biz, register.name, strict=True):
        digits = re.sub(r"\D", "", number)
        normalized = _name(company)
        if len(digits) == 10 and len(normalized) >= 2:
            keys.setdefault(digits[:6], set()).add(normalized)
    if not keys:
        raise ValueError("No usable register entries")
    return keys


def standardize_nps(frame, *, nationwide=False, register_keys=None):
    """Keep separate workplace rows. Linking and aggregation follow collection."""
    region = [c for c in frame if "광역시도코드" in c]
    addresses = [c for c in frame if "주소" in c and "코드" not in c]
    if not (region or addresses):
        raise ValueError("Missing geography")
    local = pd.Series(False, index=frame.index)
    for col in region:
        local |= frame[col].str.strip().eq("31").fillna(False)
    for col in addresses:
        local |= frame[col].str.lstrip().str.startswith("울산", na=False)
    selected = local.copy()
    if register_keys:
        columns = {key: NPS[key] for key in ("bn6", "name")}
        external = _fields(frame.loc[~local], columns, set(columns)).fillna("")
        prefixes = external.bn6.str.replace(r"\D", "", regex=True).str[:6]
        candidates = prefixes[prefixes.isin(register_keys)]
        selected.loc[candidates.index] = [
            _name(name) in register_keys[prefix]
            for prefix, name in zip(candidates, external.name.loc[candidates.index], strict=True)
        ]
    out = _fields(
        frame if nationwide else frame.loc[selected],
        NPS,
        {"ym", "name", "bn6", "adpt", "n", "acq", "loss"},
    )
    out["in_ulsan"] = local.loc[out.index].astype(int)
    out["ym"] = out.ym.str.replace(r"[-./]", "", regex=True)
    if not out.ym.str.fullmatch(r"20\d{2}(?:0[1-9]|1[0-2])", na=False).all():
        raise ValueError("Invalid reference month")
    out["bn6"] = out.bn6.str.replace(r"\D", "", regex=True).str.extract(r"^(\d{6})", expand=False)
    for col in ("adpt", "scsn"):
        dates = out[col].str.replace(r"[-./]", "", regex=True)
        valid = pd.to_datetime(dates, format="%Y%m%d", errors="coerce").notna()
        out[col] = dates.where(valid & dates.str.len().eq(8))
    for col in ("n", "acq", "loss"):
        raw = out[col]
        valid = raw.str.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)")
        out[col] = raw.where(valid).str.replace(",", "", regex=False).astype("Int64")
    return out


def standardize_mss(frame):
    out = _fields(frame, MSS, {"year", "title", "lead_org"})
    out["year"] = out.year.str.extract(r"(?<!\d)(20\d\d)(?!\d)", expand=False).astype("Int64")
    return out


def distinct_projects(data):
    """Project numbers are absent in some years. Keep incomplete matches for review."""
    key = data[["year", "project_id", "title", "lead_org"]].copy()
    key["title"] = key.title.str.replace(r"\s+", "", regex=True)
    key["project_id"] = key.project_id.fillna("")
    return data.loc[~(key.notna().all(axis=1) & key.duplicated())]


def _encoding(path):
    reader = gzip.open if path.suffix == ".gz" else open
    with reader(path, "rb") as stream:
        header = stream.readline(65536)
    if not header or header.lstrip().startswith((b"<", b"{", b"[")):
        raise ValueError("Expected CSV")
    try:
        header.decode("utf-8-sig")
        return "utf-8-sig"
    except UnicodeDecodeError:
        header.decode("cp949")
        return "cp949"


def _convert(source, paths, folder, nationwide, register_keys):
    seen_months = set()
    projects = []
    audit = []
    with gzip.open(folder / f"{source}.csv.gz", "wt", encoding="utf-8", newline="") as stream:
        for i, path in enumerate(paths):
            encoding = _encoding(path)
            with path.open("rb") as raw:
                digest = hashlib.file_digest(raw, "sha256").hexdigest()
            count = written = incomplete = 0
            periods = set()
            with pd.read_csv(
                path, encoding=encoding, dtype="string", chunksize=100_000, keep_default_na=False
            ) as chunks:
                for chunk in chunks:
                    count += len(chunk)
                    if source == "nps":
                        rows = standardize_nps(
                            chunk, nationwide=nationwide, register_keys=register_keys
                        )
                        periods.update(rows.ym.unique())
                        rows = rows.loc[~rows.ym.isin(seen_months)]
                        if rows.empty:
                            continue
                        rows.to_csv(stream, index=False, header=not seen_months and not written)
                        required = ["name", "bn6", "adpt", "n", "acq", "loss"]
                    else:
                        rows = standardize_mss(chunk)
                        periods.update(rows.year.dropna().unique())
                        projects.append(rows.assign(source_index=i))
                        required = ["year", "title", "lead_org"]
                    incomplete += int(rows[required].isna().any(axis=1).sum())
                    written += len(rows)
            if not count or not periods:
                raise ValueError("Release contains no usable observations")
            seen_months.update(periods)
            audit.append(
                dict(
                    index=i,
                    sha256=digest,
                    encoding=encoding,
                    periods="|".join(map(str, sorted(periods))),
                    records=count,
                    retained=written,
                    incomplete=incomplete,
                )
            )
            print(f"{source} [{i}] {count:,} records")
        if projects:
            unique = distinct_projects(pd.concat(projects, ignore_index=True))
            unique.drop(columns="source_index").to_csv(stream, index=False)
            counts = unique.source_index.value_counts()
            for entry in audit:
                entry["retained"] = int(counts.get(entry["index"], 0))
    pd.DataFrame(audit).to_csv(folder / "manifest.csv", index=False)


def _download_files(source, folder, delay, limit, keep_raw):
    portal = Portal(source)
    releases = portal.releases()
    print(f"{len(releases)} releases listed")
    for i, release in enumerate(releases[:limit]):
        if i:
            time.sleep(delay)
        path = folder / f"release_{i:03d}.csv"
        portal.download(release, path)
        yield path
        if not keep_raw:
            path.unlink()


def _private_destination(path):
    if not path.is_absolute():
        raise ValueError("Use an absolute output path")
    dest = path.resolve()
    for parent in (dest, *dest.parents):
        if (parent / ".git").exists() or (parent / "src/ulsan_rd").is_dir():
            raise ValueError("Choose a directory outside the repository")
    if dest.exists():
        raise ValueError("Choose a new output directory")
    return dest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=DATASETS)
    parser.add_argument("--output", required=True, type=Path, help="New private directory")
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--input", type=Path, nargs="+", help="Local CSV files, newest first")
    modes.add_argument("--download", action="store_true", help="Fetch public releases")
    parser.add_argument("--limit", type=int, help="Maximum releases, newest first")
    parser.add_argument("--keep-raw", action="store_true", help="Retain downloaded CSV files")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--nationwide", action="store_true", help="Retain all NPS rows")
    scope.add_argument("--register", type=Path, help="Keep exact register matches outside Ulsan")
    args = parser.parse_args(argv)
    if args.input and (args.keep_raw or args.limit is not None):
        parser.error("--keep-raw and --limit require --download")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    if (args.nationwide or args.register) and args.source != "nps":
        parser.error("--nationwide and --register are for pension data only")
    try:
        dest = _private_destination(args.output)
        keys = None
        if args.register:
            keys = _register_keys(pd.read_csv(args.register, dtype=str, keep_default_na=False))
        dest.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=dest.parent) as tmp:
            folder = Path(tmp) / "release"
            folder.mkdir(mode=0o700)
            delay = 20 if args.source == "nps" else 5
            paths = args.input or _download_files(
                args.source, folder, delay, args.limit, args.keep_raw
            )
            _convert(args.source, paths, folder, args.nationwide, keys)
            folder.rename(dest)
    except (
        OSError,
        EOFError,
        HTTPException,
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
    ) as exc:
        # Do not expose record values, paths, cookies or download URLs in logs.
        parser.error(f"Collection stopped ({type(exc).__name__}). Check access and file format.")


if __name__ == "__main__":
    main()
