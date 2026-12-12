from datetime import date
from io import BytesIO

import pdfplumber
import pytest
from fastapi.testclient import TestClient

from . import db
from .main import create_app
from .parser import ParseError, parse_document
from .rule_engine import SAMPLE_SHIPMENT_ID, audit_shipment
from .seed_db import seed


@pytest.fixture(autouse=True)
def isolate_gemini_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "audit.db")) as active:
        yield active


def pdf_text(content):
    with pdfplumber.open(BytesIO(content)) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def test_benchmark_contract_and_exports(client):
    response = client.post("/api/audit/sample")
    assert response.status_code == 200
    audit = response.json()
    assert set(audit) == {
        "shipment_id", "exporter_name", "buyer_name", "product_description", "overall_status",
        "extracted_summary", "metrics", "checks", "reconciliation",
    }
    assert audit["shipment_id"] == SAMPLE_SHIPMENT_ID
    assert audit["overall_status"] == "PRE-LEO BLOCK"
    assert audit["extracted_summary"] == {
        "hs_code": "63026010", "suggested_hs_code": "63026090", "quantity": 10000, "uqc": "PCS",
        "net_weight_kg": 4200, "gross_weight_kg": 4450, "fob_value_usd": 850000,
        "currency": "USD", "rodtep_flag": "N",
    }
    assert audit["metrics"] == {
        "fob_value_usd": 850000, "fob_value_inr_cbic": 70975000, "raw_rodtep_inr": 1774375,
        "protected_rodtep_inr": 1512000, "cap_haircut_inr": 262375, "ebrc_sync_ready": False,
        "fema_days_elapsed": 195, "fema_days_limit": 270,
    }
    assert audit["reconciliation"] == {
        "has_swift_data": True, "instructed_usd": 850000, "settled_usd": 848765,
        "total_shortfall_usd": 1235, "bank_fee_absorbed_usd": 35, "unexplained_shortfall_usd": 1200,
        "requires_triage": True, "eligible_for_10_lakh_self_declaration": True,
    }
    for endpoint, expected in (
        ("verified-si-pdf", "RODTEPY: Y"), ("edpms-pdf", "Residual shortfall for review (USD): 1200"),
    ):
        result = client.post(f"/api/export/{endpoint}", json={"shipment_id": SAMPLE_SHIPMENT_ID})
        assert result.status_code == 200
        assert result.headers["content-type"] == "application/pdf"
        assert expected in pdf_text(result.content)
        assert "DEMO ONLY" in pdf_text(result.content)
    payload = client.post("/api/export/xportpro-payload", json={"shipment_id": SAMPLE_SHIPMENT_ID}).json()
    assert payload["sample"] is True
    assert payload["ready_for_release"] is False


def live_files(*, hs="52081190", reference="SB-LIVE-2026-1", fob=5000, fx=92, flag="Y"):
    fields = (
        f"HS Code: {hs}\nDescription: Cotton fabric\nQuantity: 25,000 SQM\n"
        f"Currency: USD\nUnit Price: {fob / 25000}\nFOB Value: {fob}\n"
        "Net Weight: 500 kg\nGross Weight: 550 kg\nBuyer: Nord Trading\nSeller: Loom Export"
    )
    invoice = "\nInvoice Number: INV-001\nInvoice Date: 2026-12-04\nGSTIN: 36AAACD1234A1Z8"
    shipping = (
        f"\nShipping Bill Number: {reference}\nShipping Bill Date: 2026-12-04\n"
        f"RODTEPY = {flag}\nFX Rate: {fx}\nShipment Date: 2026-12-04\nExporter Category: DTA\n"
        "IEC: AAACD1234A\nPort Code: INNSA1"
    )
    return {
        "purchase_order": ("po.eml", ("Subject: PO\nContent-Type: text/plain; charset=utf-8\n\n" + fields).encode()),
        "commercial_invoice": ("invoice.txt", (fields + invoice).encode()),
        "packing_list": ("pack.csv", b"Quantity,25000\nUQC,SQM\nNet Weight,500\nGross Weight,550\n"),
        "shipping_bill": ("shipping.txt", (fields + invoice + shipping).encode()),
    }


def test_live_cors_search_and_export(client):
    preflight = client.options("/api/audit", headers={
        "Origin": "http://127.0.0.1:5173", "Access-Control-Request-Method": "POST",
    })
    assert preflight.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"
    assert client.get("/docs").status_code == 200
    assert client.get("/api/health").json()["db_hs_count"] >= 199
    result = client.post("/api/audit", files=live_files())
    assert result.status_code == 200, result.text
    audit = result.json()
    assert audit["overall_status"] == "PASS", audit["checks"]
    assert audit["metrics"]["fob_value_inr_cbic"] == 460000
    assert audit["metrics"]["protected_rodtep_inr"] == 16100
    assert audit["reconciliation"]["has_swift_data"] is False
    reference = audit["shipment_id"]
    assert client.get("/api/repository", params={"q": "SB-LIVE Nord", "status": "PASS"}).json()[0]["shipment_id"] == reference
    assert client.get("/api/repository", params={"q": '"*'}).json() == []
    assert client.post("/api/export/verified-si-pdf", json={"shipment_id": reference}).status_code == 200
    assert client.post("/api/export/edpms-pdf", json={"shipment_id": reference}).status_code == 409
    updated = client.post("/api/audit", files=live_files(flag="N")).json()
    assert updated["overall_status"] == "PRE-LEO BLOCK"
    assert client.get("/api/repository", params={"q": "Nord", "status": "PASS"}).json() == []
    assert client.post("/api/export/verified-si-pdf", json={"shipment_id": reference}).status_code == 409


@pytest.mark.parametrize(("fob", "eligible"), [(5000, True), (850000, False)])
def test_live_fema_threshold_uses_whole_shipping_bill(tmp_path, fob, eligible):
    types = {
        "purchase_order": "PURCHASE_ORDER", "commercial_invoice": "COMMERCIAL_INVOICE",
        "packing_list": "PACKING_LIST", "shipping_bill": "SHIPPING_BILL_OR_SI",
    }
    documents = {key: parse_document(name, data, types[key]) for key, (name, data) in live_files(fob=fob).items()}
    documents["swift_advice"] = parse_document(
        "swift.txt", f":20:WIRE123\n:33B:USD{fob},00\n:32A:261205USD{fob-35},00\n:71F:USD35,00".encode(),
        "SWIFT_ADVICE",
    )
    path = tmp_path / "tradeguard.db"
    seed(path)
    with db.connect(path) as connection:
        result = audit_shipment(connection, documents, sample=False, as_of=date(2026, 12, 12))
    assert result.reconciliation.eligible_for_10_lakh_self_declaration == eligible
    assert result.reconciliation.bank_fee_absorbed_usd == 35
    assert result.metrics.fema_days_elapsed == 8
    assert result.metrics.fema_days_limit == 274


def test_unknown_live_hs_and_fx_do_not_inherit_sample(client):
    response = client.post("/api/audit", files=live_files(hs="00000000", fx=83.5))
    assert response.status_code == 200
    audit = response.json()
    assert audit["extracted_summary"]["suggested_hs_code"] is None
    assert audit["metrics"]["protected_rodtep_inr"] is None
    assert next(check for check in audit["checks"] if check["id"] == "CBIC_FX_PARITY")["status"] == "FAIL"


def test_empty_pdf_local_and_gemini_gate(monkeypatch):
    from fpdf import FPDF

    from . import parser
    from .schema import Document

    pdf = FPDF()
    pdf.add_page()
    empty = bytes(pdf.output())
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ParseError, match="no text layer"):
        parse_document("scan.pdf", empty, "PACKING_LIST")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    calls = []

    def vision(data, doc_type, key):
        calls.append((data, doc_type, key))
        return Document(doc_type=doc_type, doc_number="PL-1")

    monkeypatch.setattr(parser, "gemini_pdf", vision)
    assert parse_document("scan.pdf", empty, "PACKING_LIST").doc_number == "PL-1"
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(text="Packing List No: PL-LOCAL")
    digital = bytes(pdf.output())
    assert parse_document("digital.pdf", digital, "PACKING_LIST").doc_number == "PL-1"
    assert len(calls) == 2

    def unavailable(*_args):
        raise ParseError("Gemini could not extract this scanned PDF.")

    monkeypatch.setattr(parser, "gemini_pdf", unavailable)
    assert parse_document("digital.pdf", digital, "PACKING_LIST").doc_number == "PL-LOCAL"
    with pytest.raises(ParseError, match="Gemini could not read this scanned PDF"):
        parse_document("scan.pdf", empty, "PACKING_LIST")


def test_annotated_packing_pdf_and_shipping_fields_parse():
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    for line in (
        "Packing List No: PL-2026-0891 Date: 2026-12-02",
        "Net Weight: 4,200.00 KGS | Gross Weight: 4,450.00 KGS | Volume: 58.40 CBM.",
    ):
        pdf.cell(text=line, new_x="LMARGIN", new_y="NEXT")
    packing = parse_document("packing.pdf", bytes(pdf.output()), "PACKING_LIST")
    assert packing.doc_number == "PL-2026-0891"
    assert packing.net_weight_kg == 4200
    assert packing.gross_weight_kg == 4450

    shipping = parse_document("shipping.txt", (
        "Draft SB Reference: SB-LIVE-2026-1\n"
        "GST Invoice Number: DLT/EXP/26-27/0891\n"
        "GST Invoice Date: 2026-12-03\n"
        "CBIC Exchange Rate: 92.00 INR/USD (Notification No. 34/2026)\n"
        "Total FOB Value: 850000.00 USD\n"
        "RODTEPY Flag: N\n"
    ).encode(), "SHIPPING_BILL_OR_SI")
    assert shipping.doc_number == "SB-LIVE-2026-1"
    assert shipping.invoice_date == date(2026, 12, 3)
    assert shipping.applied_fx_rate == 92
    assert shipping.total_value == 850000
    assert shipping.rodtep_flag == "N"


def test_raw_data_seeds_date_bound_records(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "fx.csv").write_text(
        "currency_code,unit_multiplier,import_rate_inr,export_rate_inr,notification_no,effective_date,valid_until\n"
        "JPY,100,60,58,35/2026,2026-12-18,2026-12-31\n", encoding="utf-8",
    )
    (raw / "4RE.csv").write_text(
        "hs_code,description,uqc,rodtep_rate_pct,cap_per_unit_inr,effective_date,valid_until,export_policy\n"
        "52081190,Woven fabric,SQM,2.5,7,2026-05-01,2026-12-31,Free\n", encoding="utf-8",
    )
    path = tmp_path / "tradeguard.db"
    seed(path, raw)
    seed(path, raw)
    with db.connect(path) as connection:
        assert db.fx(connection, "JPY", date(2026, 12, 4))["export_rate_inr"] == 56.8
        assert db.fx(connection, "JPY", date(2026, 12, 18))["export_rate_inr"] == 58
        assert db.fx(connection, "JPY", date(2027, 1, 1)) is None
        assert db.schedule(connection, "52081190", date(2026, 12, 4), "SEZ")["rodtep_rate_pct"] == 2.5
        assert db.schedule(connection, "52081190", date(2026, 12, 4), "DTA")["rodtep_rate_pct"] == 3.5
        assert not db.schedule(connection, "84219900", date(2026, 12, 4), "DTA")["is_active_2026"]
        assert db.schedule(connection, "63026090", date(2026, 12, 4), "DTA")["scheme_type"] == "ROSCTL"
