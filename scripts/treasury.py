"""The Treasury's daily par yield curves (nominal and real), one calendar year at a time.

Returns {date: {column: value}} with the column names of the Treasury's CSV ("1 Mo" ... "30 Yr" for the nominal
curve, "5 YR" ... "30 YR" for the real one), whichever source answers:
1. the Treasury's CSV download (home.treasury.gov; its address stopped answering at the end of November 2026)
2. the Treasury's XML feed (same numbers)
3. FRED's copies of the same series (DGS*, DFII*; posted the next business day)
The source used is noted on stderr.
"""
import csv
import io
import sys
import xml.etree.ElementTree as ET
from datetime import date, datetime

import requests

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
CSV_URL = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{y}/all"
           "?type={t}&field_tdr_date_value={y}&page&_format=csv")
XML_URL = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
           "?data={t}&field_tdr_date_value={y}")
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={ids}&cosd={y}-01-01&coed={y}-12-31"
TYPES = {"n": "daily_treasury_yield_curve", "r": "daily_treasury_real_yield_curve"}
# CSV column: (XML field, FRED series)
COLS = {
    "n": {"1 Mo": ("BC_1MONTH", "DGS1MO"), "3 Mo": ("BC_3MONTH", "DGS3MO"), "6 Mo": ("BC_6MONTH", "DGS6MO"),
          "1 Yr": ("BC_1YEAR", "DGS1"), "2 Yr": ("BC_2YEAR", "DGS2"), "3 Yr": ("BC_3YEAR", "DGS3"),
          "5 Yr": ("BC_5YEAR", "DGS5"), "7 Yr": ("BC_7YEAR", "DGS7"), "10 Yr": ("BC_10YEAR", "DGS10"),
          "20 Yr": ("BC_20YEAR", "DGS20"), "30 Yr": ("BC_30YEAR", "DGS30")},
    "r": {"5 YR": ("TC_5YEAR", "DFII5"), "7 YR": ("TC_7YEAR", "DFII7"), "10 YR": ("TC_10YEAR", "DFII10"),
          "20 YR": ("TC_20YEAR", "DFII20"), "30 YR": ("TC_30YEAR", "DFII30")},
}


def _num(v):
    v = (v or "").strip()
    if not v or v in (".", "-") or v.upper() == "N/A":
        return None
    try:
        return float(v)
    except ValueError:
        return None


def _get(url, timeout=60):
    r = requests.get(url, headers={"User-Agent": UA}, timeout=timeout)
    r.raise_for_status()
    return r.text


def _from_csv(y, kind):
    out = {}
    for row in csv.DictReader(io.StringIO(_get(CSV_URL.format(y=y, t=TYPES[kind])))):
        d = datetime.strptime(row["Date"], "%m/%d/%Y").date()
        out[d] = {c: _num(row.get(c)) for c in COLS[kind]}
    return out


def _from_xml(y, kind):
    root = ET.fromstring(_get(XML_URL.format(y=y, t=TYPES[kind])))
    out = {}
    for props in root.iter():
        if not props.tag.endswith("}properties"):
            continue
        f = {el.tag.split("}")[-1]: (el.text or "") for el in props}
        ds = f.get("NEW_DATE") or f.get("INDEX_DATE") or ""
        if not ds:
            continue
        d = date.fromisoformat(ds[:10])
        out[d] = {c: _num(f.get(x)) for c, (x, _) in COLS[kind].items()}
    return out


def _from_fred(y, kind):
    cols = list(COLS[kind].items())
    text = _get(FRED_URL.format(ids=",".join(s for _, (_, s) in cols), y=y), timeout=(10, 60))
    out = {}
    for row in csv.reader(io.StringIO(text)):
        if not row or not row[0][:1].isdigit():
            continue
        vals = {c: _num(row[i + 1]) if i + 1 < len(row) else None for i, (c, _) in enumerate(cols)}
        if any(v is not None for v in vals.values()):
            out[date.fromisoformat(row[0])] = vals
    return out


def year(y, kind):
    """kind "n" (nominal) or "r" (real). Raises if every source fails or answers empty."""
    errs = []
    for name, fn in (("csv", _from_csv), ("xml", _from_xml), ("fred", _from_fred)):
        try:
            out = fn(y, kind)
            if out:
                if y == date.today().year:
                    print(f"treasury {kind} {y}: {name}, last {max(out)}", file=sys.stderr)
                return out
            errs.append(f"{name}: empty")
        except Exception as e:  # noqa: BLE001
            errs.append(f"{name}: {e}")
    raise RuntimeError("; ".join(errs))
