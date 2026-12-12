"""Load date-bound regulatory reference data into SQLite."""

import argparse
import re
from datetime import date
from pathlib import Path

import pandas as pd
import pdfplumber
from openpyxl import load_workbook

from .db import DEFAULT_DB, ROOT, connect, initialize
from .parser import label, normalize_unit, number, parse_date

RAW_DATASETS = ROOT / "raw_datasets"
BASELINE_DELTA = ROOT / "reference" / "dgft-15-2026-27.csv"
DGFT_4R = "https://content.dgft.gov.in/Website/dgftprod/0f9aa468-8345-4b09-a8d0-9b7c8be5920f/Appendix%204R%20%281%29.pdf"
DGFT_15 = "https://egazette.gov.in/WriteReadData/2026/272726.pdf#page=12"
DGFT_41 = "https://apeda.gov.in/node/7516"
DGFT_POLICY = "https://content.dgft.gov.in/Website/Notification_ITCHS.pdf"
CBIC_34 = "https://msmehta.in/customs-exchange-rate/"
ROSCTL_RATES = "https://egazette.gov.in/WriteReadData/2019/199526.pdf#page=64"
ROSCTL_EXTENSIONS = (
    "https://egazette.gov.in/WriteReadData/2026/271491.pdf#page=2",
    "https://www.pib.gov.in/PressReleasePage.aspx?PRID=2317338",
)

SCHEDULE_FIELDS = (
    "hs_code", "description", "uqc", "rodtep_rate_pct", "cap_per_unit_inr", "scheme_type",
    "appendix_type", "is_active_2026", "replacement_hs_code", "export_policy",
    "effective_date", "valid_until", "source", "secondary_rate_pct", "secondary_cap_inr",
)
FX_FIELDS = (
    "currency_code", "unit_multiplier", "export_rate_inr", "import_rate_inr",
    "notification_no", "effective_date", "valid_until", "source",
)
BASE_SCHEDULE = [
    (
        code, description, unit, rate, cap, "RODTEP", "4R", 1, None, policy,
        "2026-05-01", "2026-12-31", f"{DGFT_4R} | {DGFT_15} | {DGFT_41}", None, None,
    )
    for code, description, unit, rate, cap, policy in (
        ("52081190", "Other unbleached plain weave cotton fabric", "SQM", 3.5, 8.5, "Free"),
        ("84818090", "Other taps, cocks, valves and similar appliances", "KGS", 0.9, None, "Free"),
        ("30049099", "Other medicaments in measured doses", "KGS", 0.7, None,
         "Free subject to Chapter 30 Policy Condition 1"),
    )
]
BASE_SCHEDULE.extend(
    (
        code, description, "KGS", 5.0, 50.0, "ROSCTL", "ROSCTL", 1, None, "Free",
        "2026-04-01", "2026-12-31",
        " | ".join((DGFT_POLICY, ROSCTL_RATES, *ROSCTL_EXTENSIONS)), 3.2, 32.0,
    )
    for code, description in (
        ("63026010", "Handloom cotton terry toilet and kitchen linen"),
        ("63026090", "Other cotton terry toilet and kitchen linen"),
    )
)
BASE_FX = [
    (code, unit, export, import_, "34/2026", "2026-12-04", "2026-12-17", CBIC_34)
    for code, unit, import_, export in (
        ("AED", 1, 26.05, 24.55), ("AUD", 1, 62.9, 60.05), ("BHD", 1, 261.15, 230.85),
        ("CAD", 1, 66.15, 64), ("CHF", 1, 111.4, 106.8), ("CNY", 1, 14.2, 13.7),
        ("DKK", 1, 13.6, 13.25), ("EUR", 1, 102.25, 98.7), ("GBP", 1, 122.35, 118.45),
        ("HKD", 1, 12, 11.7), ("JPY", 100, 58.6, 56.8), ("KRW", 100, 7.25, 6.85),
        ("KWD", 1, 308, 289.5), ("NOK", 1, 9.55, 9.3), ("NZD", 1, 51.45, 48.85),
        ("QAR", 1, 27.15, 23.75), ("SAR", 1, 26.2, 23.35), ("SEK", 1, 9.05, 8.85),
        ("SGD", 1, 72.9, 70.45), ("TRY", 1, 1.9, 1.75), ("USD", 1, 93.7, 92),
        ("ZAR", 1, 5.5, 5.2),
    )
]

HEADER_GROUPS = {
    "hs_code": "hs code|itc hs code|itc hs|tariff item|cth|hsn code|rosctl item",
    "description": "description|description of goods|description of goods as per cth|product description|item description",
    "uqc": "uqc|unit|unit of quantity",
    "rodtep_rate_pct": "rodtep rate pct|rate as of fob|rate as age of fob|rate as percentage of fob|rate pct|rate|rebate rate",
    "cap_per_unit_inr": "cap per unit inr|cap rs per uqc|cap inr per uqc|cap per unit in rs|value cap|cap",
    "currency_code": "currency code|code|foreign currency code",
    "unit_multiplier": "unit multiplier|currency unit|unit of foreign currency",
    "export_rate_inr": "export rate inr|export rate|rate export|exported goods|for exported goods",
    "import_rate_inr": "import rate inr|import rate|rate import|imported goods|for imported goods",
    "export_policy": "export policy|policy",
    "policy_condition": "policy condition|policy conditions",
}
HEADERS = {field.replace("_", " "): field for field in (*SCHEDULE_FIELDS, *FX_FIELDS)}
HEADERS.update({
    alias: field for field, aliases in HEADER_GROUPS.items() for alias in aliases.split("|")
})
FX_NAMES = {
    label(name): code for name, code in (
        ("Australian Dollar", "AUD"), ("Bahraini Dinar", "BHD"), ("Canadian Dollar", "CAD"),
        ("Chinese Yuan", "CNY"), ("Danish Kroner", "DKK"), ("EURO", "EUR"),
        ("Hong Kong Dollar", "HKD"), ("Kuwaiti Dinar", "KWD"), ("New Zealand Dollar", "NZD"),
        ("Norwegian Kroner", "NOK"), ("Pound Sterling", "GBP"), ("Qatari Riyal", "QAR"),
        ("Saudi Arabian Riyal", "SAR"), ("Singapore Dollar", "SGD"), ("South African Rand", "ZAR"),
        ("Swedish Kroner", "SEK"), ("Swiss Franc", "CHF"), ("Turkish Lira", "TRY"),
        ("UAE Dirham", "AED"), ("US Dollar", "USD"), ("Japanese Yen", "JPY"),
        ("Korean Won", "KRW"),
    )
}


def rows_with_headers(rows):
    columns = []
    for row in rows:
        values = list(row)
        candidate = [HEADERS.get(label(value)) for value in values]
        recognized = set(candidate)
        if (
            "hs_code" in recognized and len(recognized - {None}) > 1
            or {"currency_code", "import_rate_inr", "export_rate_inr"} <= recognized
        ):
            columns = candidate
            continue
        if columns:
            yield {key: value for key, value in zip(columns, values) if key and value is not None}


def raw_rows(path: Path):
    if path.suffix.lower() == ".csv":
        frame = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
        columns = [HEADERS.get(label(value)) for value in frame.columns]
        for row in frame.itertuples(index=False, name=None):
            yield {key: value for key, value in zip(columns, row) if key and value}
    elif path.suffix.lower() == ".xlsx":
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            for sheet in workbook.worksheets:
                rows = (
                    [
                        f"{cell.value * 100:.12g}%" if isinstance(cell.value, (int, float))
                        and "%" in cell.number_format else cell.value
                        for cell in row
                    ]
                    for row in sheet.iter_rows()
                )
                yield from rows_with_headers(rows)
        finally:
            workbook.close()
    else:
        with pdfplumber.open(path) as pdf:
            historical_fx = bool(re.search(r"(?:cbic|exchange[_ -]rates?|eram)", path.stem, re.I))
            for page in pdf.pages:
                for table in page.extract_tables():
                    parsed = list(rows_with_headers(table))
                    if parsed or not historical_fx:
                        yield from parsed
                        continue
                    for row in table:
                        values = [str(cell).strip() for cell in row if cell and str(cell).strip()]
                        if len(values) == 4 and (code := FX_NAMES.get(label(values[1]))):
                            yield {
                                "currency_code": code, "unit_multiplier": 100 if code in {"JPY", "KRW"} else 1,
                                "import_rate_inr": values[2], "export_rate_inr": values[3],
                            }


def rosctl_rows(path: Path):
    """Join the two ordinary-export rate schedules using an explicit ITC-HS crosswalk."""
    crosswalk = path.with_suffix(".crosswalk.csv")
    if not crosswalk.is_file():
        yield from raw_rows(path)
        return
    frame = pd.read_csv(crosswalk, dtype=str, keep_default_na=False)
    requested = set(frame["rosctl_item"])
    rate_tables = {1: {}, 2: {}}
    schedule_no = None
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            headings = page.search(r"(?im)^\s*Schedule\s*[-–]?\s*(?P<no>[1-4IVX]+)\s*:\s*Rates")
            if schedule_no is None and not headings:
                continue
            for table in sorted(page.find_tables(), key=lambda table: table.bbox[1]):
                prior_headings = [heading for heading in headings if heading["bottom"] <= table.bbox[1]]
                if prior_headings:
                    heading = prior_headings[-1]["groups"][0].upper()
                    schedule_no = {"1": 1, "I": 1, "2": 2, "II": 2}.get(heading)
                if schedule_no is None:
                    continue
                for row in table.extract():
                    values = [str(cell).strip() for cell in row if cell and str(cell).strip()]
                    if len(values) == 5 and values[0] in requested:
                        rate_tables[schedule_no][values[0]] = values[1:]
            if all(requested <= rates.keys() for rates in rate_tables.values()):
                break
    for row in frame.to_dict(orient="records"):
        tariff = row["rosctl_item"]
        if not all(tariff in rates for rates in rate_tables.values()):
            raise ValueError(f"Could not match RoSCTL item {tariff} in both schedules.")
        description, unit, rate, cap = rate_tables[1][tariff]
        _, second_unit, second_rate, second_cap = rate_tables[2][tariff]
        if normalize_unit(unit) != normalize_unit(second_unit):
            raise ValueError(f"RoSCTL component units disagree for {tariff}.")
        yield {
            **row, "description": description, "uqc": unit, "rodtep_rate_pct": rate,
            "cap_per_unit_inr": cap, "secondary_rate_pct": second_rate, "secondary_cap_inr": second_cap,
            "appendix_type": "ROSCTL", "source": row.get("source") or path.name,
        }


def notification_15_rows(path: Path):
    """Extract the English annexures from the bilingual Gazette notification."""
    categories = {"A": ("4R",), "B": ("4RE",), "C": ("4R", "4RE"), "D": ("4R",), "E": ("4RE",)}
    by_annex = {letter: {} for letter in categories}
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                annex = None
                for row in table:
                    header = re.fullmatch(r"Annexure\s*[-–]\s*([A-E])", str(row[0]).strip(), re.I)
                    if header:
                        annex = header[1].upper()
                        continue
                    if annex is None or len(row) not in {6, 7} or not re.fullmatch(r"\d{8}", str(row[1])):
                        continue
                    hs_code = row[1]
                    if annex == "C" and str(row[2]).strip().casefold() != "omitted":
                        continue
                    offset = 1 if annex in {"D", "E"} else 0
                    by_annex[annex][hs_code] = {
                        "hs_code": hs_code,
                        "description": " ".join(str(row[2 + offset]).split()),
                        "uqc": row[3 + offset] or "",
                        "rodtep_rate_pct": row[4 + offset] or "",
                        "cap_per_unit_inr": row[5 + offset] or "",
                        "is_active_2026": int(annex != "C"),
                        "effective_date": "2026-05-01",
                        "valid_until": "2026-12-31",
                        "source": f"{DGFT_15} | {DGFT_41}",
                    }
    if [len(rows) for rows in by_annex.values()] != [142, 142, 50, 2, 2]:
        raise ValueError("Notification 15 annexure counts failed validation. Use the published bilingual Gazette PDF.")
    for letter, rows in by_annex.items():
        for appendix in categories[letter]:
            yield from ({**row, "appendix_type": appendix} for row in rows.values())


def source_date(row: dict, field: str, path: Path, date_index: int = 0) -> date | None:
    if row.get(field):
        return parse_date(row[field])
    dates = re.findall(r"\d{4}-\d{2}-\d{2}", path.stem)
    return date.fromisoformat(dates[date_index]) if len(dates) > date_index else None


def optional_number(value):
    if value is None or str(value).strip().upper() in {"", "-", "—", "NA", "N/A", "NIL", "NO CAP"}:
        return None
    result = number(value)
    if result < 0:
        raise ValueError("Rates and caps must be nonnegative.")
    return float(result)


def fx_row(row: dict, path: Path) -> tuple:
    code = str(row["currency_code"]).strip().upper()
    effective = source_date(row, "effective_date", path)
    notification = row.get("notification_no")
    if not notification:
        match = re.search(r"(\d{1,3})[_-](20\d{2})(?!-\d{2})", path.stem)
        if match:
            notification = "/".join(match.groups())
    if not effective or not notification:
        raise ValueError("FX requires notification_no and effective_date.")
    # If the file omits an end date, only its effective date is confirmed.
    until = source_date(row, "valid_until", path, 1) or effective
    unit = number(row.get("unit_multiplier") or row.get("uqc") or 1)
    export = number(row["export_rate_inr"])
    import_ = number(row["import_rate_inr"])
    if unit <= 0 or unit != int(unit) or export <= 0 or import_ <= 0 or until < effective:
        raise ValueError("Invalid FX unit, rate or date range.")
    return (
        code, int(unit), float(export), float(import_), str(notification), effective.isoformat(),
        until.isoformat(), str(row.get("source") or path.name),
    )


def scheme_row(row: dict, path: Path, effective: date, hs_code: str) -> tuple:
    appendix = str(row.get("appendix_type") or "").strip().upper()
    if not appendix:
        name = path.stem.upper()
        appendix = "ROSCTL" if "ROSCTL" in name else "4RE" if "4RE" in name else "4R" if "4R" in name else ""
    if appendix not in {"4R", "4RE", "ROSCTL"}:
        raise ValueError("Identify Appendix 4R, 4RE or RoSCTL in the file or appendix_type.")
    scheme = str(row.get("scheme_type") or ("ROSCTL" if appendix == "ROSCTL" else "RODTEP")).upper()
    if scheme != ("ROSCTL" if appendix == "ROSCTL" else "RODTEP"):
        raise ValueError("Scheme and appendix disagree.")
    active_value = str(row.get("is_active_2026", "1")).strip().lower()
    if active_value not in {"0", "false", "no", "deleted", "1", "true", "yes"}:
        raise ValueError("Invalid is_active_2026 value.")
    active = active_value in {"1", "true", "yes"}
    unit = normalize_unit(str(row.get("uqc") or ""))
    rate_value = row.get("rodtep_rate_pct")
    rate = optional_number(rate_value)
    # Some DGFT workbooks publish percentage-formatted cells as fractions.
    if rate is not None and not str(rate_value).strip().endswith("%") and re.search(
        r"(?:^|[_ -])fraction(?:[_ -]|$)", path.stem, re.I
    ):
        rate *= 100
    secondary = optional_number(row.get("secondary_rate_pct"))
    if active and (not unit or rate is None):
        raise ValueError("An active entry requires a UQC and rate.")
    if active and scheme == "ROSCTL" and secondary is None:
        raise ValueError("RoSCTL requires paired components and an 8-digit ITC-HS crosswalk.")
    replacement = re.sub(r"[\s.]+", "", str(row.get("replacement_hs_code") or ""))
    if replacement and (not re.fullmatch(r"\d{8}", replacement) or replacement == hs_code):
        raise ValueError("Invalid replacement HS code.")
    until = source_date(row, "valid_until", path, 1) or effective
    if until < effective:
        raise ValueError("Invalid schedule date range.")
    return (
        hs_code, str(row.get("description") or ""), unit, rate,
        optional_number(row.get("cap_per_unit_inr")), scheme, appendix, int(active),
        replacement or None, row.get("export_policy"), effective.isoformat(), until.isoformat(),
        str(row.get("source") or path.name), secondary, optional_number(row.get("secondary_cap_inr")),
    )


def read_dataset(path: Path):
    parsed = []
    official_delta = path.suffix.lower() == ".pdf" and re.search(
        r"(?:notification[\s_-]*15\b|272726)", path.stem, re.I
    )
    rows = raw_rows(path)
    if official_delta:
        rows = notification_15_rows(path)
    elif path.suffix.lower() == ".pdf" and "rosctl" in path.stem.lower():
        rows = rosctl_rows(path)
    for row in rows:
        code = str(row.get("currency_code") or "").strip()
        hs_code = re.sub(r"\s+", "", str(row.get("hs_code") or ""))
        if re.fullmatch(r"\d{7}(?:\.0+)?", hs_code) and "rodtep_rate_pct" in row:
            hs_code = "0" + hs_code.split(".")[0]
        if re.fullmatch(r"\d{8}\.0+", hs_code):
            hs_code = hs_code.split(".")[0]
        if re.fullmatch(r"[A-Z]{3}", code.upper()):
            parsed.append(("fx_versions", fx_row(row, path)))
        elif re.fullmatch(r"\d{8}", hs_code):
            effective = source_date(row, "effective_date", path)
            if not effective:
                raise ValueError("HS records require an effective date in a column or filename.")
            if row.get("export_policy"):
                source = str(row.get("source") or path.name)
                policy = str(row["export_policy"]).strip()
                condition = str(row.get("policy_condition") or "").strip()
                if condition and condition not in {"-", "---", "—"}:
                    policy = f"{policy} | {condition}"
                parsed.append(("trade_policy", (hs_code, effective.isoformat(), policy, source)))
            if row.get("rodtep_rate_pct") not in {None, ""} or row.get("is_active_2026") not in {None, ""}:
                parsed.append(("schedule_versions", scheme_row(row, path, effective, hs_code)))
    if not parsed:
        raise ValueError("No supported records found. For scanned or irregular PDFs, use normalized CSV.")
    return parsed


def seed(path: Path = DEFAULT_DB, directory: Path = RAW_DATASETS, *, force: bool = False) -> None:
    initialize(path)
    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        # Preserve manually imported rows across app restarts.
        if not force and connection.execute("SELECT 1 FROM schedule_versions LIMIT 1").fetchone():
            return
        records = [("schedule_versions", row) for row in BASE_SCHEDULE]
        records.extend(("fx_versions", row) for row in BASE_FX)
        records.extend(read_dataset(BASELINE_DELTA))
        if directory.exists():
            for file in sorted(directory.iterdir()):
                if file.suffix.lower() not in {".pdf", ".xlsx", ".csv"} or file.name.endswith(".crosswalk.csv"):
                    continue
                try:
                    records.extend(read_dataset(file))
                except (ValueError, KeyError, OSError) as exc:
                    raise ValueError(f"{file.name}: {exc}") from exc
        fields = {
            "schedule_versions": SCHEDULE_FIELDS,
            "fx_versions": FX_FIELDS,
            "trade_policy": ("hs_code", "effective_date", "export_policy", "source"),
        }
        for table, values in records:
            columns = fields[table]
            placeholders = ",".join("?" for _ in columns)
            connection.execute(
                f"INSERT OR REPLACE INTO {table} ({','.join(columns)}) VALUES ({placeholders})",
                values,
            )
        connection.execute("DELETE FROM rodtep_schedule")
        connection.execute("DELETE FROM cbic_fx_rates")
        connection.execute(
            """INSERT INTO rodtep_schedule
               SELECT hs_code, description, uqc, rodtep_rate_pct, cap_per_unit_inr, scheme_type,
               appendix_type, is_active_2026, replacement_hs_code,
               COALESCE((SELECT export_policy FROM trade_policy p
                         WHERE p.hs_code=s.hs_code ORDER BY p.effective_date DESC LIMIT 1),
                         s.export_policy)
               FROM (SELECT *, ROW_NUMBER() OVER (PARTITION BY hs_code
                      ORDER BY effective_date DESC, CASE appendix_type WHEN 'ROSCTL' THEN 0
                      WHEN '4R' THEN 1 ELSE 2 END) AS priority FROM schedule_versions) s
               WHERE priority=1"""
        )
        connection.execute(
            """INSERT INTO cbic_fx_rates
               SELECT currency_code, unit_multiplier, export_rate_inr, import_rate_inr,
               notification_no, effective_date FROM (SELECT *, ROW_NUMBER() OVER (
                   PARTITION BY currency_code ORDER BY effective_date DESC) AS priority
                   FROM fx_versions) WHERE priority=1"""
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--raw-datasets", type=Path, default=RAW_DATASETS)
    args = parser.parse_args()
    seed(args.db, args.raw_datasets, force=True)
    with connect(args.db) as connection:
        count = connection.execute("SELECT COUNT(*) FROM rodtep_schedule").fetchone()[0]
    print(f"{count} HS entries in {args.db}")


if __name__ == "__main__":
    main()
