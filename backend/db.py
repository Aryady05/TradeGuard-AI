import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path

from .schema import Audit, Document

ROOT = Path(__file__).resolve().parent
DEFAULT_DB = ROOT / "data" / "tradeguard.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS rodtep_schedule (
    hs_code TEXT PRIMARY KEY, description TEXT, uqc TEXT, rodtep_rate_pct REAL,
    cap_per_unit_inr REAL, scheme_type TEXT, appendix_type TEXT,
    is_active_2026 INTEGER, replacement_hs_code TEXT, export_policy TEXT
);
CREATE TABLE IF NOT EXISTS cbic_fx_rates (
    currency_code TEXT PRIMARY KEY, unit_multiplier INTEGER, export_rate_inr REAL,
    import_rate_inr REAL, notification_no TEXT, effective_date TEXT
);
CREATE TABLE IF NOT EXISTS schedule_versions (
    hs_code TEXT, description TEXT, uqc TEXT, rodtep_rate_pct REAL,
    cap_per_unit_inr REAL, scheme_type TEXT, appendix_type TEXT, is_active_2026 INTEGER,
    replacement_hs_code TEXT, export_policy TEXT, effective_date TEXT, valid_until TEXT,
    source TEXT, secondary_rate_pct REAL, secondary_cap_inr REAL,
    PRIMARY KEY (hs_code, appendix_type, effective_date)
);
CREATE TABLE IF NOT EXISTS trade_policy (
    hs_code TEXT, effective_date TEXT, export_policy TEXT, source TEXT,
    PRIMARY KEY (hs_code, effective_date)
);
CREATE TABLE IF NOT EXISTS fx_versions (
    currency_code TEXT, unit_multiplier INTEGER, export_rate_inr REAL,
    import_rate_inr REAL, notification_no TEXT, effective_date TEXT,
    valid_until TEXT, source TEXT, PRIMARY KEY (currency_code, effective_date)
);
CREATE TABLE IF NOT EXISTS audit_repository (
    shipment_id TEXT PRIMARY KEY, created_at TEXT, buyer_name TEXT, exporter_name TEXT,
    hs_code TEXT, product_description TEXT, fob_usd REAL, protected_incentive_inr REAL,
    overall_status TEXT, full_audit_json TEXT
);
CREATE INDEX IF NOT EXISTS audit_status_date ON audit_repository(overall_status, created_at);
CREATE TABLE IF NOT EXISTS audit_documents (
    shipment_id TEXT PRIMARY KEY REFERENCES audit_repository(shipment_id) ON DELETE CASCADE,
    documents_json TEXT NOT NULL, is_sample INTEGER NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS audit_repository_fts USING fts5(
    shipment_id, buyer_name, exporter_name, hs_code, product_description, overall_status,
    content='audit_repository', content_rowid='rowid'
);
CREATE TRIGGER IF NOT EXISTS audit_insert AFTER INSERT ON audit_repository BEGIN
    INSERT INTO audit_repository_fts(
        rowid, shipment_id, buyer_name, exporter_name, hs_code, product_description, overall_status
    ) VALUES (
        new.rowid, new.shipment_id, new.buyer_name, new.exporter_name, new.hs_code,
        new.product_description, new.overall_status
    );
END;
CREATE TRIGGER IF NOT EXISTS audit_delete AFTER DELETE ON audit_repository BEGIN
    INSERT INTO audit_repository_fts(
        audit_repository_fts, rowid, shipment_id, buyer_name, exporter_name, hs_code,
        product_description, overall_status
    ) VALUES ('delete', old.rowid, old.shipment_id, old.buyer_name, old.exporter_name,
        old.hs_code, old.product_description, old.overall_status);
END;
CREATE TRIGGER IF NOT EXISTS audit_update AFTER UPDATE ON audit_repository BEGIN
    INSERT INTO audit_repository_fts(
        audit_repository_fts, rowid, shipment_id, buyer_name, exporter_name, hs_code,
        product_description, overall_status
    ) VALUES ('delete', old.rowid, old.shipment_id, old.buyer_name, old.exporter_name,
        old.hs_code, old.product_description, old.overall_status);
    INSERT INTO audit_repository_fts(
        rowid, shipment_id, buyer_name, exporter_name, hs_code, product_description, overall_status
    ) VALUES (
        new.rowid, new.shipment_id, new.buyer_name, new.exporter_name, new.hs_code,
        new.product_description, new.overall_status
    );
END;
"""


@contextmanager
def connect(path: Path):
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            yield connection
    finally:
        connection.close()


def initialize(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as connection:
        has_index = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE name='audit_repository_fts'"
        ).fetchone()
        connection.executescript("BEGIN IMMEDIATE;\n" + SCHEMA)
        if not has_index:
            connection.execute(
                "INSERT INTO audit_repository_fts(audit_repository_fts) VALUES ('rebuild')"
            )


def schedule(connection, code: str | None, on: date | None, category: str | None):
    if not code or not on:
        return None
    appendix = "4RE" if category in {"AA", "EOU", "SEZ"} else "4R"
    return connection.execute(
        """SELECT s.*, COALESCE(
               (SELECT export_policy FROM trade_policy WHERE hs_code = s.hs_code
                AND effective_date <= :on ORDER BY effective_date DESC LIMIT 1),
               s.export_policy) AS current_policy
           FROM schedule_versions s
           WHERE hs_code = :code AND appendix_type IN (:appendix, 'ROSCTL')
           AND effective_date <= :on
           ORDER BY CASE appendix_type WHEN 'ROSCTL' THEN 0 ELSE 1 END,
                   effective_date DESC LIMIT 1""",
        {"code": code, "on": on.isoformat(), "appendix": appendix},
    ).fetchone()


def policy(connection, code: str | None, on: date | None) -> str | None:
    if not code or not on:
        return None
    result = connection.execute(
        """SELECT export_policy FROM trade_policy WHERE hs_code=? AND effective_date<=?
           ORDER BY effective_date DESC LIMIT 1""",
        (code, on.isoformat()),
    ).fetchone()
    return result[0] if result else None


def fx(connection, currency: str | None, on: date | None):
    if not currency or not on:
        return None
    row = connection.execute(
        """SELECT * FROM fx_versions WHERE currency_code=? AND effective_date<=?
           ORDER BY effective_date DESC LIMIT 1""",
        (currency, on.isoformat()),
    ).fetchone()
    return row if row and on.isoformat() <= row["valid_until"] else None


def save_audit(connection, audit: Audit, documents: dict[str, Document], sample: bool) -> bool:
    existing = connection.execute(
        "SELECT is_sample FROM audit_documents WHERE shipment_id=?", (audit.shipment_id,)
    ).fetchone()
    if existing and bool(existing["is_sample"]) != sample:
        return False
    connection.execute(
        """INSERT INTO audit_repository VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(shipment_id) DO UPDATE SET
           created_at=excluded.created_at, buyer_name=excluded.buyer_name,
           exporter_name=excluded.exporter_name, hs_code=excluded.hs_code,
           product_description=excluded.product_description, fob_usd=excluded.fob_usd,
           protected_incentive_inr=excluded.protected_incentive_inr,
           overall_status=excluded.overall_status, full_audit_json=excluded.full_audit_json""",
        (
            audit.shipment_id, datetime.now(timezone.utc).isoformat(), audit.buyer_name,
            audit.exporter_name, audit.extracted_summary.hs_code, audit.product_description,
            audit.metrics.fob_value_usd, audit.metrics.protected_rodtep_inr,
            audit.overall_status, audit.model_dump_json(),
        ),
    )
    connection.execute(
        """INSERT INTO audit_documents VALUES (?, ?, ?)
           ON CONFLICT(shipment_id) DO UPDATE SET documents_json=excluded.documents_json,
           is_sample=excluded.is_sample""",
        (
            audit.shipment_id,
            json.dumps({key: doc.model_dump(mode="json") for key, doc in documents.items()}),
            int(sample),
        ),
    )
    return True


def get_audit(connection, shipment_id: str):
    row = connection.execute(
        """SELECT full_audit_json, documents_json, is_sample FROM audit_repository
           JOIN audit_documents USING (shipment_id) WHERE shipment_id=?""",
        (shipment_id,),
    ).fetchone()
    if row:
        documents = {
            key: Document.model_validate(doc)
            for key, doc in json.loads(row["documents_json"]).items()
        }
        return Audit.model_validate_json(row["full_audit_json"]), documents, bool(row["is_sample"])
    return None


def search_audits(connection, query: str, status: str | None, limit: int, offset: int):
    tokens = re.findall(r"[^\W_]+", query, flags=re.UNICODE)
    if query.strip() and not tokens:
        return []
    params = []
    predicates = []
    join = ""
    if tokens:
        join = "JOIN audit_repository_fts ON audit_repository_fts.rowid = a.rowid"
        predicates.append("audit_repository_fts MATCH ?")
        params.append(" AND ".join(f'"{token}"*' for token in tokens))
    if status:
        predicates.append("a.overall_status = ?")
        params.append(status)
    where = "WHERE " + " AND ".join(predicates) if predicates else ""
    rows = connection.execute(
        f"""SELECT a.* FROM audit_repository AS a {join} {where}
            ORDER BY a.created_at DESC, a.shipment_id LIMIT ? OFFSET ?""",
        (*params, limit, offset),
    )
    return [
        {**{key: row[key] for key in row.keys() if key != "full_audit_json"},
         "audit": json.loads(row["full_audit_json"])}
        for row in rows
    ]
