import argparse
from datetime import date
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from openpyxl import Workbook

from .db import ROOT
from .doc_generator import pdf_bytes
from .rule_engine import SAMPLE_SHIPMENT_ID

SAMPLE_DIRECTORY = ROOT / "samples"
INVOICE_ID = "INV-2026-0914"
INVOICE_DATE = date(2026, 9, 14)
SHIPMENT_DATE = date(2026, 9, 15)


@lru_cache(maxsize=1)
def sample_files() -> dict[str, tuple[str, bytes]]:
    parties = {
        "Buyer Name": "Nordic Home Living AB",
        "Seller Name": "Deccan Looms & Textiles Pvt. Ltd.",
    }
    goods = {
        "Product Description": "100% Organic Cotton Terry Towels",
        "Quantity": 10000,
        "UQC": "PCS",
        "Net Weight (kg)": 4200,
    }
    commercial = {"Unit Price": 85, "FOB Value USD": 850000, "Currency": "USD"}
    invoice = {"Invoice Number": INVOICE_ID, "Invoice Date": INVOICE_DATE, "GSTIN": "36AAACD1234A1Z8"}
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Purchase Order"
    for key, value in {
        "PO Number": "NHL-PO-2026-0818",
        "PO Date": date(2026, 8, 18),
        **parties, **goods, **commercial,
    }.items():
        sheet.append((key, value))
    buffer = BytesIO()
    workbook.save(buffer)

    def pdf(title: str, fields: dict, extra: list[str] | None = None) -> bytes:
        return pdf_bytes(title, [("", [
            *(f"{key}: {value}" for key, value in fields.items()), *(extra or []),
        ])])

    return {
        "purchase_order": ("Buyer_Purchase_Order.xlsx", buffer.getvalue()),
        "commercial_invoice": ("Commercial_Invoice.pdf", pdf("Commercial Invoice", {
            **invoice, **parties, **goods, **commercial, "Gross Weight (kg)": 4450,
            "HS Code": "63026090",
        })),
        "packing_list": ("Packing_List.pdf", pdf("Packing List", {
            "Packing List Number": "PL-2026-0914", **parties, **goods, "Gross Weight (kg)": 4500,
        })),
        "shipping_bill": ("Draft_Shipping_Bill.pdf", pdf("Draft Shipping Bill", {
            "Shipping Bill Number": SAMPLE_SHIPMENT_ID, "Shipping Bill Date": SHIPMENT_DATE,
            "Shipment Date": SHIPMENT_DATE, "IEC Code": "AAACD1234A", "Port Code": "INNSA1",
            "Exporter Category": "DTA", **invoice, "Invoice Date": date(2026, 9, 13),
            **parties, **goods, **commercial, "Gross Weight (kg)": 4450,
            "HS Code": "63026010", "RODTEPY": "N", "Applied FX Rate": "83.50",
        })),
        "swift_advice": ("SWIFT_MT103_Advice.pdf", pdf("SWIFT MT103 Advice", {
            "Intermediary Bank Fee": 35,
        }, [
            ":20:NHL-DECCAN-2026-014", ":33B:USD850000,00", ":32A:270329USD848765,00",
            ":71A:SHA", "Buyer quality chargeback: USD 1,200.00",
        ])),
    }


def generate_samples(directory: Path = SAMPLE_DIRECTORY) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    files = []
    for name, content in sample_files().values():
        path = directory / name
        path.write_bytes(content)
        files.append(path)
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the TradeGuard five-file sample packet.")
    parser.add_argument("--output", type=Path, default=SAMPLE_DIRECTORY)
    args = parser.parse_args()
    for path in generate_samples(args.output):
        print(path)


if __name__ == "__main__":
    main()
