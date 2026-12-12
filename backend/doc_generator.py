from pathlib import Path
import os

from fpdf import FPDF

from .rule_engine import item_rows
from .schema import Audit, Document, LineItem


class ExportBlocked(ValueError):
    pass


def pdf_bytes(title: str, sections: list[tuple[str, list[str]]], *, sample: bool = False) -> bytes:
    pdf = FPDF()
    pdf.set_title(title)
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.set_margins(18, 18, 18)
    pdf.add_page()
    candidates = [
        os.getenv("TRADEGUARD_PDF_FONT"),
        str(Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts" / "arial.ttf"),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
    ]
    font = next((path for path in candidates if path and Path(path).is_file()), None)
    family = "Helvetica"
    glyphs = None
    if font:
        from fontTools.ttLib import TTFont

        family = "TradeGuard"
        with TTFont(font) as font_file:
            glyphs = font_file.getBestCmap()
        pdf.add_font(family, fname=font)

    def paragraph(value: str, size: int, height: int) -> None:
        pdf.set_font(family, size=size)
        if glyphs is not None:
            if any(ord(character) not in glyphs for character in value if character.isprintable()):
                raise ExportBlocked("Configure a TRADEGUARD_PDF_FONT that covers the document characters.")
        else:
            try:
                value.encode("latin-1")
            except UnicodeEncodeError as exc:
                raise ExportBlocked("Configure TRADEGUARD_PDF_FONT for these document characters.") from exc
        pdf.multi_cell(0, height, value, new_x="LMARGIN", new_y="NEXT")

    pdf.set_text_color(15, 51, 70)
    paragraph(title, 18, 9)
    if sample:
        paragraph("DEMO ONLY - Synthetic benchmark shipment", 11, 7)
    for heading, lines in sections:
        if heading:
            pdf.ln(3)
            pdf.set_text_color(15, 51, 70)
            paragraph(heading, 12, 7)
        pdf.set_text_color(30, 34, 39)
        for line in lines:
            paragraph(line, 10, 5.5)
    return bytes(pdf.output())


def show(value) -> str:
    return str(value) if value is not None else "Unavailable"


def verified_document(audit: Audit, documents: dict[str, Document], sample: bool) -> Document:
    shipping = documents["shipping_bill"]
    if sample:
        invoice = documents["commercial_invoice"]
        return shipping.model_copy(update={
            "gross_weight_kg": invoice.gross_weight_kg,
            "net_weight_kg": invoice.net_weight_kg,
            "invoice_number": invoice.invoice_number,
            "invoice_date": invoice.invoice_date,
            "gstin": invoice.gstin,
            "hs_code": audit.extracted_summary.suggested_hs_code,
            "rodtep_flag": "Y",
        })
    if any(check.stage == "PRE_LEO" and check.status != "PASS" for check in audit.checks):
        raise ExportBlocked("Resolve the pre-LEO checks and run a new audit before exporting verified instructions.")
    return shipping


def verified_si(audit: Audit, documents: dict[str, Document], sample: bool) -> bytes:
    shipping = verified_document(audit, documents, sample)
    header = [
        f"Shipment reference: {shipping.doc_number}",
        f"Shipping bill / SI date: {show(shipping.doc_date)}",
        f"Exporter: {show(shipping.seller_name)}",
        f"Buyer: {show(shipping.buyer_name)}",
        f"IEC: {show(shipping.iec_code)}    Port: {show(shipping.port_code)}",
        f"GSTIN: {show(shipping.gstin)}",
        f"GST invoice: {show(shipping.invoice_number)}    Date: {show(shipping.invoice_date)}",
        f"Shipment net weight (kg): {show(shipping.net_weight_kg)}",
        f"Shipment gross weight (kg): {show(shipping.gross_weight_kg)}",
    ]
    sections = [("Shipment and GST invoice", header)]
    for index, (identifier, item) in enumerate(item_rows(shipping).items(), start=1):
        details = [
            f"Goods: {show(item.product_description or audit.product_description)}",
            f"ITC-HS: {show(item.hs_code)}",
            f"Quantity: {show(item.quantity)} {show(item.uqc)}",
            f"Net weight (kg): {show(item.net_weight_kg)}    Gross weight (kg): {show(item.gross_weight_kg)}",
            f"RODTEPY: {show(item.rodtep_flag or shipping.rodtep_flag)}",
        ]
        if item.rosctl_flag or shipping.rosctl_flag:
            details.append(f"RoSCTL: {item.rosctl_flag or shipping.rosctl_flag}")
        sections.append((f"Item {index}" if identifier == "1" else f"Item {index} - {identifier}", details))
    sections.append(("Verification record", [
        "Prepared by TradeGuard XportPRO Co-Pilot for exporter review and filing.",
        "Exporter approval: ____________________    Date: ______________",
    ]))
    return pdf_bytes("Verified Shipping Instruction & Pre-LEO Compliance Certificate", sections, sample=sample)


def edpms_packet(audit: Audit, documents: dict[str, Document], sample: bool) -> bytes:
    reconciliation = audit.reconciliation
    if not reconciliation.eligible_for_10_lakh_self_declaration:
        raise ExportBlocked("The stored audit does not establish self-declaration eligibility.")
    shipping, swift = documents["shipping_bill"], documents["swift_advice"]
    required_ids = {"TRADE_FIELDS", "EBRC_GST_SYNC", "TRADE_PARITY", "CBIC_FX_PARITY"}
    if not sample and any(
        result.id in required_ids and result.status != "PASS" for result in audit.checks
    ):
        raise ExportBlocked("Resolve shipping bill and invoice identifiers before generating the declaration.")
    sections = [
        ("To the Authorised Dealer", [
            "Request for review and closure of the EDPMS entry for the shipping bill below.",
            "Reference: FEMA 23(R)/2026-RB, regulations 4(2) and 6, as amended.",
        ]),
        ("Export transaction", [
            f"Exporter: {show(audit.exporter_name)}    IEC: {show(shipping.iec_code)}",
            f"Buyer: {show(audit.buyer_name)}",
            f"Shipping bill: {audit.shipment_id}    Port: {show(shipping.port_code)}",
            f"Shipping bill date: {show(shipping.doc_date)}    Shipment date: {show(shipping.shipment_date)}",
            f"GST invoice: {show(shipping.invoice_number)}    Date: {show(shipping.invoice_date)}",
            f"Shipping bill value: {show(shipping.value or audit.metrics.fob_value_usd)} {show(shipping.currency)}",
            f"CBIC FOB equivalent from audit (INR): {show(audit.metrics.fob_value_inr_cbic)}",
        ]),
        ("Remittance and deductions", [
            f"Bank reference: {show(swift.payment_reference)}    Value date: {show(swift.payment_date)}",
            f"Instructed (USD): {show(reconciliation.instructed_usd)}",
            f"Settled (USD): {show(reconciliation.settled_usd)}",
            f"Documented bank fees considered (USD): {show(reconciliation.bank_fee_absorbed_usd)}",
            f"Residual shortfall for review (USD): {show(reconciliation.unexplained_shortfall_usd)}",
            "Reason and supporting evidence for any shortfall: ____________________",
        ]),
        ("Exporter declaration", [
            "I confirm that the realisation particulars above are accurate and request review of the "
            "entry based on the attached shipping bill, invoice and remittance evidence.",
            "Authorised signatory: ____________________    Date: ______________",
            "Name, designation, company stamp and bank branch: ____________________",
        ]),
    ]
    return pdf_bytes("EDPMS Self-Declaration Closure Packet", sections, sample=sample)


def xportpro_payload(audit: Audit, documents: dict[str, Document], sample: bool) -> dict:
    can_release = all(result.status == "PASS" for result in audit.checks if result.stage == "PRE_LEO")
    shipping = documents["shipping_bill"]
    return {
        "schema_version": "1.0",
        "shipment_id": audit.shipment_id,
        "sample": sample,
        "ready_for_release": can_release and not sample,
        "overall_status": audit.overall_status,
        "buyer_name": audit.buyer_name,
        "exporter_name": audit.exporter_name,
        "shipping_instruction": shipping.model_dump(mode="json"),
        "items": [line.model_dump(mode="json", include=set(LineItem.model_fields))
                  for line in item_rows(shipping).values()],
        "extracted_summary": audit.extracted_summary.model_dump(mode="json"),
        "metrics": audit.metrics.model_dump(mode="json"),
        "checks": [result.model_dump(mode="json") for result in audit.checks],
        "reconciliation": audit.reconciliation.model_dump(mode="json"),
    }
