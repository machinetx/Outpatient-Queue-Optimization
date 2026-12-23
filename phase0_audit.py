"""Minimal private input audit for Phase 1. Never publish the output directory."""
from pathlib import Path
import hashlib
import tempfile

import numpy as np
import pandas as pd
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent
EXT = ROOT / "data_external"
QUALITY = []


def q(source, sample, metric, value, unit="count"):
    QUALITY.append((source, sample, metric, value, unit))


def describe(source, sample, field, values, unit="min"):
    s = values.dropna().astype(float)
    mean, sd = s.mean(), s.std(ddof=1)
    q(source, sample, field + ".n", len(s))
    q(source, sample, field + ".cv", sd / mean if mean > 0 else np.nan, "ratio")
    for key, val in zip(("min", "mean", "std", "median", "p90", "p95", "p99", "max"),
                        (s.min(), mean, sd, *s.quantile([.5, .9, .95, .99]), s.max())):
        q(source, sample, field + "." + key, val, unit)


def structure(source, sample, data):
    q(source, sample, "rows", len(data))
    q(source, sample, "columns", len(data.columns))
    q(source, sample, "duplicate_excess", data.duplicated().sum())
    for col in data:
        q(source, sample, f"missing.{col}", data[col].isna().sum())
    ids = data.iloc[:, 0].dropna().value_counts()
    q(source, sample, "unique_ids", len(ids))
    q(source, sample, "repeated_ids", ids.gt(1).sum())
    q(source, sample, "excess_id_rows", (ids - 1).sum())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def service_mask(a):
    """Select internally consistent, positive synthetic appointment durations."""
    check, start, end = (pd.to_timedelta(a[c], errors="coerce") for c in
                         ("check_in_time", "start_time", "end_time"))
    elapsed = (end - start).dt.total_seconds() / 60
    duration = pd.to_numeric(a.appointment_duration, errors="coerce")
    return (a.status.eq("attended") & check.ge(pd.Timedelta(0)) & check.lt(pd.Timedelta(days=1))
            & start.ge(check) & elapsed.gt(0) & duration.gt(0) & np.isfinite(duration)
            & (duration - elapsed).abs().le(.1 + 1e-10))


def namcs():
    """Check dictionary fields and summarize reported and imputed visit times."""
    folder = EXT / "namcs"
    dictionary = PdfReader(folder / "doc2019-508.pdf")
    for page, fields in {42: ["SENBEFOR","PASTVIS"],54:["TIMEMD", "90 minutes or more"],
                         58:["Not imputed","SENBEFL","PASTFL"],59:["TIMEMDFL","PHYCODE","SPECCAT"],
                         100:["CSTRATM","CPSUM"],101:["PATWT","PHYSWT"]}.items():
        page_text = " ".join(dictionary.pages[page-1].extract_text().split())
        require(all(field in page_text for field in fields), f"Unexpected NAMCS dictionary page {page}")
    n = pd.read_stata(folder / "NAMCS2019-stata.dta", convert_categoricals=False)
    def count(key, value):
        q("NAMCS", "all", key, value)
    count("rows", len(n))
    count("columns", n.shape[1])
    for col in ["TIMEMD","TIMEMDFL","PHYCODE","SENBEFOR","PASTVIS","SPECCAT","PATWT","CPSUM","CSTRATM"]:
        count("missing."+col, n[col].isna().sum())
    for col in ["TIMEMDFL","PHYS","SENBEFOR","SENBEFL","PASTFL","SPECCAT"]:
        for code, size in n[col].value_counts().items():
            count(f"{col}={code}", size)
    for field in ["PHYCODE","CPSUM","CSTRATM"]:
        count("unique."+field, n[field].nunique())
    count("bad_time", (~n.TIMEMD.between(0,90)).sum())
    count("bad_flag", (~n.TIMEMDFL.isin([0,1])).sum())
    count("bad_phycode", (~n.PHYCODE.between(1,398)).sum())
    count("zero_nonimputed", (n.TIMEMD.eq(0) & n.TIMEMDFL.eq(0)).sum())
    count("zero_with_physician", (n.TIMEMD.eq(0) & n.PHYS.eq(1)).sum())
    count("PASTVIS=-7", n.PASTVIS.eq(-7).sum())
    count("nonpositive_weight", n.PATWT.le(0).sum())
    positive = n.TIMEMD.between(1,90) & n.TIMEMDFL.isin([0,1])
    valid = positive & n.TIMEMDFL.eq(0)
    subsets = {"reported": valid, "including_imputed": positive,
               "imputed_only": positive & n.TIMEMDFL.eq(1)}
    for field in ("SPECCAT", "SENBEFOR"):
        for k in sorted(n[field].dropna().unique()):
            subsets[f"reported.{field}={k}"] = valid & n[field].eq(k)
    for name, mask in subsets.items():
        t = n.loc[mask, "TIMEMD"]
        describe("NAMCS", name, "TIMEMD", t)
        q("NAMCS", name, "multiple5", t.mod(5).eq(0).mean(), "ratio")
        q("NAMCS", name, "topcoded", t.eq(90).sum())
        q("NAMCS", name, "physicians", n.loc[mask,"PHYCODE"].nunique())
    sizes = valid.groupby(n.PHYCODE).sum()
    describe("NAMCS", "all_physicians", "valid_visits", sizes, "visits")
    describe("NAMCS", "active_physicians", "valid_visits", sizes[sizes.gt(0)], "visits")
    for k, v in sizes.value_counts().sort_index().items():
        q("NAMCS", "physician_histogram", f"valid_visits={k}", v, "physicians")



NODES = ("registration", "vitals", "doctor")
SERVICES = [node + "_service" for node in NODES]


def parse_time(s):
    # Both forms are explicitly US month/day, 12-hour clock. No AM/PM repairs.
    clean = s.astype("string").str.upper().str.strip().str.replace(r"\s+", " ", regex=True)
    clean = clean.str.replace(r" *(AM|PM)$", r" \1", regex=True)
    minute = pd.to_datetime(clean, format="%m/%d/%Y %I:%M %p", errors="coerce")
    second = pd.to_datetime(clean, format="%m/%d/%Y %I:%M:%S %p", errors="coerce")
    return minute.fillna(second)


def times(t):
    """Compute waits, active service and interstation gaps in minutes."""
    require(t.shape[1] == 9, "Expected nine RFID timestamps")
    d = {}
    for i, node in enumerate(NODES):
        a, start, end = (t.iloc[:, 3*i+j] for j in range(3))
        d[node + "_wait"] = start - a
        d[node + "_service"] = end - start
        if i < 2:
            d[node + "_to_" + NODES[i+1]] = t.iloc[:, 3*(i+1)] - end
    d["total"] = t.iloc[:, -1] - t.iloc[:, 0]
    return pd.DataFrame(d) / pd.Timedelta(minutes=1)


def rfid_masks(raw, t, d):
    """Apply ordered audit flags while retaining the primary and sensitivity samples."""
    components = d.drop(columns="total")
    days = t.apply(lambda s: s.dt.normalize())
    complete = t.notna().all(axis=1)
    codes = raw.iloc[:, 0]
    tracks = t.loc[complete].copy()
    tracks.columns = list(range(9))
    tracks["code"] = codes
    different = tracks.groupby(list(range(9)))["code"].transform("nunique").gt(1)
    different = different.reindex(raw.index, fill_value=False)
    # Order defines incremental exclusion counts. Flags are also counted independently.
    flags = {
        "duplicate": raw.duplicated(),
        "incomplete": ~complete,
        "cross_day": days.nunique(axis=1).gt(1),
        "negative": components.lt(0).any(axis=1),
        "long": components.gt(360).any(axis=1) | d.total.gt(480),
        "zero_service": d[SERVICES].eq(0).any(axis=1),
        "shared_track": different,
        "repeat_id_or_missing": codes.duplicated(keep=False) | codes.isna(),
    }
    keep = pd.Series(True, index=raw.index)
    masks = {"A": keep.copy()}
    for key, flag in flags.items():
        q("RFID", "flags", key, flag.sum())
        q("RFID", "flow", "removed."+key, (keep & flag).sum())
        keep &= ~flag
        q("RFID", "flow", "remaining."+key, keep.sum())
        if key == "long":
            masks["B"] = keep.copy()
    masks["C"] = keep.copy()
    q("RFID", "flags", "shared_track_groups", len(t.loc[different].drop_duplicates()))
    return masks


def rfid(out):
    """Validate the station layout and export local duration samples without keys."""
    raw = pd.read_excel(EXT / "rfid/RFID data.xlsx")
    structure("RFID", "raw", raw)
    expected = [f"{node} {event} time" for node in ("registration", "vitals", "doctor station")
                for event in ("arrival", "process start", "process end")]
    require(raw.columns[1:].str.lower().tolist() == expected, "Unexpected RFID column order")
    t = raw.iloc[:,1:].apply(parse_time)
    d = times(t)
    for col in t:
        q("RFID", "parse_failure", col, (t[col].isna() & raw[col].notna()).sum())
    for col in d:
        q("RFID", "negative", col, d[col].lt(0).sum())
        q("RFID", "zero", col, d[col].eq(0).sum())
        q("RFID", "over120min", col, d[col].gt(120).sum())
    masks = rfid_masks(raw, t, d)
    year = t.iloc[:,0].dt.year
    seconds = t.apply(lambda s:s.dt.second.fillna(0).ne(0)).sum(axis=1)
    explicit = raw.iloc[:,1:].apply(lambda s:s.str.contains(r":\d\d:\d\d", na=False)).sum(axis=1)
    for sample, keep in masks.items():
        block = d.loc[keep]
        residual = (block.total - block.drop(columns="total").sum(axis=1, min_count=8)).abs()
        q("RFID", sample, "rows", len(block))
        q("RFID", sample, "unique_ids", raw.loc[keep].iloc[:,0].nunique())
        q("RFID", sample, "conservation_tested", residual.count())
        q("RFID", sample, "conservation_fail", residual.gt(1e-8).sum())
        q("RFID", sample, "max_residual", residual.max(), "min")
        daily = t.loc[keep].iloc[:,0].dt.strftime("%Y-%m-%d").value_counts().sort_index()
        for day, size in daily.items():
            q("RFID", sample+".daily", day, size)
        describe("RFID",sample,"daily",daily,"visits")
        for group, frame in [(sample, block), *[(f"{sample}.{int(y)}", x) for y,x in block.groupby(year)]]:
            for key in frame:
                describe("RFID",group,key,frame[key])
            q("RFID", group, "seconds_displayed", explicit.loc[frame.index].sum(), "timestamps")
            q("RFID", group, "seconds_nonzero", seconds.loc[frame.index].sum(), "timestamps")
        # No absolute timestamps, row keys, raw identifiers or linked survey answers.
        if sample=="A":
            continue
        export = block.assign(year=year)
        export.to_csv(out / f"RFID_{sample}.csv", index=False, encoding="utf-8-sig", mode="x")



def cardinality(left, right, sample):
    a, b = left.value_counts(), right.value_counts()
    common = a.index.intersection(b.index)
    x, y = a.reindex(common), b.reindex(common)
    q("linkage", sample, "overlap", len(common))
    for name, mask in {"1:1":x.eq(1)&y.eq(1), "1:N":x.eq(1)&y.gt(1),
                       "N:1":x.gt(1)&y.eq(1), "N:N":x.gt(1)&y.gt(1)}.items():
        q("linkage", sample, name, mask.sum(), "ids")
    return common, common[x.eq(1)&y.eq(1)]


def norm(s):
    return s.astype("string").str.strip().replace("",pd.NA)


def strict_candidates(left, right):
    common, single = cardinality(left, right, "A.raw")
    _, clean = cardinality(norm(left), norm(right), "A.text_trim")
    # No new pairs from coercion. Reject raw singletons ambiguous after normalization.
    stable = single[norm(single.to_series()).isin(clean).to_numpy()]
    return common, single, stable


PUBLISHED_BLOBS = {
    "appointments.csv": "3116150b356e5b7e6abc6af489ef63dadec21f4a",
    "slots.csv": "376fa93b06c9af5fa87f01eb2ba87251288b5c12",
}


def stage_metrics(frame, node):
    """Use the same complete visits for both means. Do not average individual ratios."""
    pair = frame[[node + "_wait", node + "_service"]]
    require(len(pair) > 0 and np.isfinite(pair.to_numpy()).all() and pair.ge(0).all().all(),
            "Expected paired complete nonnegative durations")
    wait, service = pair.mean()
    ratio = wait / service if service > 0 else np.nan
    share = wait / (wait + service) if wait + service > 0 else np.nan
    return wait, service, ratio, share


def main():
    """Check pinned synthetic files and construct local B/C durations and NAMCS summaries."""
    target = ROOT / "phase0"
    require(not target.exists(), "phase0 exists. Run in a fresh working copy.")
    for name, expected in PUBLISHED_BLOBS.items():
        path = ROOT / name
        require(path.is_file(), f"Missing {name}. See docs/data_sources.md")
        payload = path.read_bytes()
        blob = hashlib.sha1(f"blob {len(payload)}".encode() + bytes([0]) + payload).hexdigest()
        require(blob == expected, f"Unexpected version of {name}. Preserve original line endings.")
    QUALITY.clear()
    namcs()
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        staging = Path(tmp) / "phase0"
        private = staging / "private"
        private.mkdir(parents=True)
        rfid(private)
        pd.DataFrame(QUALITY, columns=["source","sample","metric","value","unit"]).to_csv(
            staging / "data_quality_summary.csv", index=False, encoding="utf-8-sig")
        staging.rename(target)
    print("Local input checks complete. Keep phase0 and all generated inputs private.")


if __name__=="__main__":
    main()
