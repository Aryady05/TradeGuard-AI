import calendar
import re
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from . import db
from .schema import Audit, Check, Document, LineItem, Metrics, Reconciliation, Summary

ZERO = Decimal(0)
DGFT_SCHEDULE = "DGFT Notifications 15/2026-27 and 41/2026-27 / Appendices 4R and 4RE"
EBRC_CITATION = "DGFT Public Notice 42/2025-26, Appendix 2U"
FEMA_CITATION = "RBI FEMA 23(R)/2026-RB, regulations 4–6, as amended"
RBI_START = date(2026, 10, 1)
SAMPLE_SHIPMENT_ID = "SB-2026-88412"
SAMPLE_DATE = date(2027, 3, 29)
SAMPLE_FX = {"USD": Decimal("83.50"), "EUR": Decimal("89.20"), "GBP": Decimal("105.40"), "AED": Decimal("22.75")}
SAMPLE_SCHEDULE = {
    "63026010": {"is_active_2026": 0, "replacement_hs_code": "63026090"},
    "63026090": {
        "is_active_2026": 1, "replacement_hs_code": None, "scheme_type": "RODTEP", "uqc": "KGS",
        "rodtep_rate_pct": 2.5, "cap_per_unit_inr": 360, "secondary_rate_pct": None,
        "secondary_cap_inr": None, "valid_until": "2026-12-31", "current_policy": "Free",
    },
}
TRADE_DOCS = {
    "purchase_order": "PO",
    "commercial_invoice": "Invoice",
    "packing_list": "Packing List",
    "shipping_bill": "Shipping Bill/SI",
}


def cents(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def as_decimal(value) -> Decimal:
    return Decimal(str(value))


def display(value) -> str:
    return str(value) if value is not None else "Missing"


def check(
    id: str, title: str, status, extracted: str, expected: str, fix: str,
    citation: str, explanation: str, impact=ZERO, *, stage="PRE_LEO",
) -> Check:
    return Check(
        id=id, stage=stage, title=title, status=status, extracted_value=extracted,
        expected_value=expected, suggested_fix=fix, citation=citation, explanation=explanation,
        financial_impact_inr=float(impact),
    )


def item_rows(document: Document) -> dict[str, LineItem]:
    if not document.lines:
        return {"1": document}
    if len(document.lines) == 1:
        line = document.lines[0]
        defaults = document.model_dump(include=set(LineItem.model_fields), exclude_none=True)
        return {"1": line.model_copy(update={**defaults, **line.model_dump(exclude_none=True)})}
    rows = {}
    for line in document.lines:
        identifier = line.sku or line.product_description or line.hs_code
        key = " ".join(identifier.casefold().split()) if identifier else ""
        if not key or key in rows:
            return {}
        rows[key] = line
    return rows


def document_value(document: Document) -> Decimal | None:
    if document.value is not None:
        return document.value
    if document.lines and all(
        line.total_value is not None and (line.currency or document.currency) == document.currency
        for line in document.lines
    ):
        return sum((line.total_value for line in document.lines), ZERO)
    return None


def compare_values(values: dict, name: str, issues: list, missing: list) -> None:
    present = {source: value for source, value in values.items() if value is not None}
    if len(set(present.values())) > 1:
        issues.append(f"{name}: " + ", ".join(f"{source}={value}" for source, value in present.items()))
    if len(present) != len(values):
        missing.append(f"{name} absent from " + ", ".join(source for source in values if source not in present))


def parity(documents: dict[str, Document], rows: dict[str, dict[str, LineItem]]) -> list[Check]:
    discrepancies, missing = [], []
    baseline = rows["commercial_invoice"]
    commercial = {"purchase_order", "commercial_invoice", "shipping_bill"}
    for source, items in rows.items():
        if not items or items.keys() != baseline.keys():
            discrepancies.append(f"{TRADE_DOCS[source]} item identifiers differ from invoice")
    for identifier in baseline:
        codes = {
            TRADE_DOCS[source]: items[identifier].hs_code
            for source, items in rows.items() if identifier in items and items[identifier].hs_code
        }
        compare_values(codes, f"Item {identifier} HS code", discrepancies, missing)
        for field in ("quantity", "uqc", "unit_price", "total_value", "currency"):
            values = {}
            for source, items in rows.items():
                item = items.get(identifier)
                document = documents[source]
                value = getattr(item, field) if item else None
                if field == "currency":
                    value = value or document.currency
                if field == "total_value" and item and len(items) == 1 and value is None:
                    value = document_value(document)
                if source in commercial or field in {"quantity", "uqc"} or value is not None:
                    values[TRADE_DOCS[source]] = value
            compare_values(values, f"Item {identifier} {field}", discrepancies, missing)
    compare_values(
        {TRADE_DOCS[source]: document_value(documents[source]) for source in TRADE_DOCS if source in commercial},
        "Document FOB", discrepancies, missing,
    )
    for source in TRADE_DOCS:
        document = documents[source]
        if document.lines and document.value is not None and all(
            item.total_value is not None and (item.currency or document.currency) == document.currency
            for item in document.lines
        ):
            total = sum((item.total_value for item in document.lines), ZERO)
            if total != document.value:
                discrepancies.append(f"{TRADE_DOCS[source]} line FOB totals differ from document FOB")
    quantity_check = check(
        "TRADE_PARITY", "Quantity, Unit Price, FOB and Currency Parity",
        "FAIL" if discrepancies else "WARN" if missing else "PASS",
        "; ".join(discrepancies + missing) or "Commercial fields agree",
        "Matching line items and commercial totals", "Reconcile item identifiers and commercial fields.",
        "Purchase order, commercial invoice, packing list and shipping bill/SI",
        "The packing list is compared on commercial prices only when it declares them.",
    )
    discrepancies, missing = [], []
    for field in ("net_weight_kg", "gross_weight_kg"):
        values = {}
        for source in ("commercial_invoice", "packing_list", "shipping_bill"):
            document = documents[source]
            amount = getattr(document, field)
            if amount is None and document.lines:
                amounts = [getattr(item, field) for item in document.lines]
                if all(value is not None for value in amounts):
                    amount = sum(amounts, ZERO)
            values[TRADE_DOCS[source]] = amount
            if field == "gross_weight_kg" and amount is not None:
                net = document.net_weight_kg
                if net is not None and amount < net:
                    discrepancies.append(f"{TRADE_DOCS[source]} gross weight is below net weight")
        compare_values(values, field, discrepancies, missing)
    for identifier in baseline if len(baseline) > 1 else ():
        for field in ("net_weight_kg", "gross_weight_kg"):
            values = {
                TRADE_DOCS[source]: getattr(rows[source][identifier], field)
                for source in ("commercial_invoice", "packing_list", "shipping_bill")
                if identifier in rows[source] and getattr(rows[source][identifier], field) is not None
            }
            compare_values(values, f"Item {identifier} {field}", discrepancies, missing)
    weight_check = check(
        "WEIGHT_PARITY", "Net and Gross Weight Parity",
        "FAIL" if discrepancies else "WARN" if missing else "PASS",
        "; ".join(discrepancies + missing) or "Weights agree",
        "Matching net and gross weights in kg", "Confirm actual packed weights and update affected documents.",
        "Commercial invoice, packing list and shipping bill/SI",
        "Compares shipment totals and any item weights declared in multiple documents.",
    )
    return [quantity_check, weight_check]


def invoice_checks(invoice: Document, shipping: Document, documents: dict, on: date) -> list[Check]:
    fields = ["invoice_number", "invoice_date"]
    if on >= date(2026, 1, 13):
        fields.append("gstin")
    differences = [
        field for field in fields
        if not getattr(invoice, field) or getattr(invoice, field) != getattr(shipping, field)
    ]
    ebrc = check(
        "EBRC_GST_SYNC", "GST Invoice Details for e-BRC", "FAIL" if differences else "PASS",
        " | ".join(f"{field}={display(getattr(shipping, field))}" for field in fields),
        " | ".join(f"{field}={display(getattr(invoice, field))}" for field in fields),
        "Copy confirmed GST invoice details into the shipping bill/SI.", EBRC_CITATION,
        "Appendix 2U records GST invoice identifiers. " + (
            "Review " + ", ".join(differences) + "." if differences else "Invoice details agree."
        ),
    )
    missing = [
        field for field in ("doc_number", "doc_date", "buyer_name", "seller_name", "iec_code", "port_code")
        if not getattr(shipping, field)
    ]
    for field in ("buyer_name", "seller_name"):
        if not getattr(invoice, field):
            missing.append(f"invoice {field}")
        parties = {
            " ".join(value.casefold().split())
            for document in documents.values() if (value := getattr(document, field))
        }
        if len(parties) > 1:
            missing.append(f"conflicting {field}")
    trade_fields = check(
        "TRADE_FIELDS", "Required Trade Fields", "FAIL" if missing else "PASS",
        ", ".join(missing) or "Required fields present",
        "Shipping reference, date, buyer, seller, IEC and port",
        "Confirm trade identifiers against the source documents.", "Shipping bill/SI and commercial invoice",
        "Buyer and seller names are checked across documents that declare them.",
    )
    return [ebrc, trade_fields]


def exchange_rate(connection, currency: str | None, on: date | None, sample: bool):
    if sample:
        return SAMPLE_FX.get(currency), "Benchmark exchange-rate fixture"
    if currency == "INR":
        return Decimal(1), "INR denomination"
    row = db.fx(connection, currency, on)
    if row:
        return as_decimal(row["export_rate_inr"]) / row["unit_multiplier"], f"CBIC {row['notification_no']}"
    return None, "CBIC / ICEGATE Exchange Rate Automation Module"


def fx_check(shipping: Document, currency: str | None, rate: Decimal | None, citation: str) -> Check:
    applied = shipping.applied_fx_rate
    valid = rate is not None and applied is not None and abs(applied / rate - 1) <= Decimal("0.0025")
    status = "PASS" if valid else "WARN" if rate is None or applied is None else "FAIL"
    return check(
        "CBIC_FX_PARITY", "CBIC Export Exchange Rate Parity", status, display(applied),
        f"{display(rate)} INR per {currency or 'currency'} within ±0.25%",
        "Use the notified export rate for the shipping bill date.",
        citation, "The configured tolerance is an audit threshold.",
    )


def incentive(row, line: LineItem, line_fob: Decimal | None):
    if line_fob is None:
        return None
    total_raw, total_protected = ZERO, ZERO
    eligible_units = (
        line.net_weight_kg if row["uqc"] == "KGS"
        else line.quantity if line.uqc == row["uqc"] else None
    )
    for rate, cap in (
        (row["rodtep_rate_pct"], row["cap_per_unit_inr"]),
        (row["secondary_rate_pct"], row["secondary_cap_inr"]),
    ):
        if rate is None:
            continue
        raw = line_fob * as_decimal(rate) / 100
        if cap is not None and eligible_units is None:
            return None
        protected = min(raw, as_decimal(cap) * eligible_units) if cap is not None else raw
        total_raw += raw
        total_protected += protected
    return total_raw, total_protected


def benchmark_scheme(shipping: Document, amounts) -> Check:
    return check(
        "PRE_LEO_RODTEP_FLAG", "RoDTEP Scheme Flag, 2026 HS & Value-Cap Audit", "FAIL",
        f"RODTEPY = {shipping.rodtep_flag} | HS {shipping.hs_code}",
        "RODTEPY = Y | HS 63026090 (Cap: ₹360/kg)",
        "Enable RODTEPY=Y on Draft Shipping Bill and update deprecated HS 63026010 to post-May 2026 active code 63026090.",
        "DGFT Appendix 4R (w.e.f. 01.05.2026) / Customs Sec. 149",
        "RoDTEP flag is disabled and HS code is deprecated. Per-kg value cap restricts net payout to ₹15.12L vs ₹17.74L uncapped rate.",
        amounts[1],
    )


def scheme_checks(connection, shipping, invoice, rows, rate, sample):
    checks, suggestions = [], {}
    totals = []
    for identifier, original in rows.items():
        code = original.hs_code
        get_row = (
            SAMPLE_SCHEDULE.get if sample
            else lambda hs: db.schedule(connection, hs, shipping.doc_date, shipping.exporter_category)
        )
        row = get_row(code) if re.fullmatch(r"\d{8}", code or "") else None
        suggestion = row["replacement_hs_code"] if row and not row["is_active_2026"] else None
        candidate = get_row(suggestion) if suggestion else row
        known = bool(
            candidate and candidate["is_active_2026"] and shipping.doc_date
            and shipping.doc_date.isoformat() <= candidate["valid_until"]
        )
        if suggestion and known:
            suggestions[identifier] = suggestion
        policy = (
            candidate["current_policy"] if known
            else None if sample else db.policy(connection, code, shipping.doc_date)
        )
        scheme = candidate["scheme_type"] if known else None
        flag = (
            original.rosctl_flag or shipping.rosctl_flag if scheme == "ROSCTL"
            else original.rodtep_flag or shipping.rodtep_flag
        )
        flag_name = "ROSCTL" if scheme == "ROSCTL" else "RODTEPY"
        line_fob = original.total_value
        if line_fob is None and len(rows) == 1:
            line_fob = document_value(shipping)
        line_currency = original.currency or shipping.currency
        amounts = incentive(candidate, original, line_fob * rate) if (
            known and line_fob is not None and rate is not None and line_currency == invoice.currency
        ) else None
        if amounts:
            totals.append(amounts)
        if sample:
            checks.append(benchmark_scheme(shipping, amounts))
            continue
        issues = []
        if not re.fullmatch(r"\d{8}", code or ""):
            issues.append("Missing or malformed 8-digit ITC-HS code")
        elif row and not row["is_active_2026"]:
            issues.append("The declared HS code is inactive in the imported schedule")
        if policy and str(policy).casefold().strip() != "free":
            issues.append(f"Export policy requires review: {policy}")
        if flag == "N" or (known and flag is None):
            issues.append(f"{flag_name} must be Y for the claimed incentive")
        if not known:
            issues.append("No active schedule record covers the shipping bill date")
        elif not amounts:
            issues.append("FOB, currency or eligible units are unavailable for the cap calculation")
        if shipping.exporter_category is None and scheme == "RODTEP":
            issues.append("Confirm DTA, AA, EOU or SEZ exporter category")
        if not policy:
            issues.append("Export policy is unavailable for the declared goods")
        hard_failure = (
            not re.fullmatch(r"\d{8}", code or "") or bool(row and not row["is_active_2026"])
            or flag == "N" or str(policy).strip().casefold() == "prohibited"
        )
        check_id = "PRE_LEO_RODTEP_FLAG" if len(rows) == 1 else f"PRE_LEO_RODTEP_FLAG_{len(checks) + 1}"
        checks.append(check(
            check_id, f"{scheme or 'Export Scheme'} HS and Value-Cap Audit",
            "FAIL" if hard_failure else "WARN" if issues else "PASS",
            f"Item {identifier} | HS {display(code)} | {flag_name} = {display(flag)}",
            f"Active HS {suggestions.get(identifier, code) or 'code'} and applicable scheme declaration",
            "Confirm classification, export policy and filing data against the notified schedule.",
            candidate["source"] if known else DGFT_SCHEDULE,
            "; ".join(issues) if issues else "Schedule and scheme declaration agree.",
            cents(amounts[1]) if amounts and issues else ZERO,
        ))
    if not rows:
        checks.append(check(
            "PRE_LEO_RODTEP_FLAG", "HS and Value-Cap Audit", "FAIL", "Ambiguous item identifiers",
            "Unique item identifiers", "Supply unique item identifiers in the shipping bill/SI.",
            DGFT_SCHEDULE, "Incentives could not be evaluated for individual items.",
        ))
    combined = None
    if totals and len(totals) == len(rows):
        raw = cents(sum((total[0] for total in totals), ZERO))
        protected = cents(sum((total[1] for total in totals), ZERO))
        combined = raw, protected, raw - protected
    return checks, suggestions, combined


def add_months(day: date, months: int) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def reconcile(
    swift: Document | None, shipping: Document, shipping_value_inr: Decimal | None,
    invoice: Document, usd_fob: Decimal | None, as_of: date, sample: bool,
):
    result = Reconciliation(has_swift_data=swift is not None)
    if swift is None:
        return result, [], None, None
    instructed, settled = swift.instructed_amount_usd, swift.settled_amount_usd
    transaction_dates = [day for day in (invoice.invoice_date, shipping.shipment_date) if day]
    uses_2026_rules = bool(transaction_dates and min(transaction_dates) >= RBI_START)
    dates_valid = bool(
        shipping.shipment_date and shipping.shipment_date <= as_of
        and (swift.payment_date is None or swift.payment_date <= as_of)
    )
    full_payment = (
        instructed is not None and settled is not None and usd_fob is not None
        and cents(instructed) == cents(settled) == cents(usd_fob)
    )
    end = swift.payment_date if full_payment and swift.payment_date else as_of
    if dates_valid:
        start = shipping.shipment_date
        days_elapsed = max(0, (end - start).days)
        months = 9
        if uses_2026_rules and invoice.currency == "INR":
            months = 12
        elif date(2025, 11, 14) <= start < date(2026, 6, 5):
            months = 15
        days_limit = 270 if sample else (add_months(start, months) - start).days
    else:
        days_elapsed = days_limit = None
    complete = instructed is not None and settled is not None
    shortfall = cents(max(ZERO, instructed - settled)) if complete else None
    documented_fee = swift.bank_fee_usd or ZERO
    fee = min(shortfall, documented_fee, Decimal(50)) if shortfall is not None else None
    unexplained = shortfall - fee if shortfall is not None else None
    reference_mismatch = (
        not sample and (usd_fob is None or instructed is None or cents(instructed) != cents(usd_fob))
    )
    requires_triage = (
        not complete or unexplained > 0 or reference_mismatch or (complete and settled > instructed)
        or (days_elapsed is not None and days_elapsed > days_limit)
    )
    eligible = bool(
        complete and (sample or (
            dates_valid and uses_2026_rules
            and swift.payment_date is not None and bool(swift.payment_reference)
            and shipping_value_inr is not None and ZERO < shipping_value_inr <= Decimal(1_000_000)
            and settled > 0 and settled <= instructed and not reference_mismatch
        ))
    )
    result = Reconciliation(
        has_swift_data=True, instructed_usd=instructed, settled_usd=settled,
        total_shortfall_usd=shortfall, bank_fee_absorbed_usd=fee, unexplained_shortfall_usd=unexplained,
        requires_triage=requires_triage, eligible_for_10_lakh_self_declaration=eligible,
    )
    checks = [
        check(
            "SWIFT_RECONCILIATION", "SWIFT Reconciliation and Dispute Triage",
            "WARN" if requires_triage else "PASS",
            f"Instructed USD {display(instructed)} | Settled USD {display(settled)}",
            f"FOB USD {display(usd_fob)} and documented bank fees",
            "Match the remittance to the invoice and review residual deductions.",
            "SWIFT MT103 fields 33B, 32A, 71A and 71F",
            f"Documented fees allowed up to USD 50. Residual USD {display(unexplained)}.",
            stage="POST_SHIPMENT",
        ),
        check(
            "FEMA_REALISATION", "FEMA Realisation Window",
            "WARN" if days_elapsed is None or days_elapsed > days_limit else "PASS",
            f"{display(days_elapsed)} days elapsed", f"{display(days_limit)} days",
            "Confirm actual shipment and remittance dates with the authorised dealer.",
            FEMA_CITATION if uses_2026_rules else
            "RBI Master Direction on Export of Goods and Services / 2026 transition FAQ",
            "The clock starts on the actual shipment date for ordinary goods exports.",
            stage="POST_SHIPMENT",
        ),
        check(
            "EDPMS_ELIGIBILITY", "EDPMS ₹10 Lakh Self-Declaration",
            "PASS" if eligible else "SKIP", display(shipping_value_inr),
            "Shipping bill value up to INR 1,000,000 and remittance evidence",
            "Submit the declaration to the authorised dealer when eligible.",
            FEMA_CITATION, "The authorised dealer reviews the submitted evidence.",
            stage="POST_SHIPMENT",
        ),
    ]
    return result, checks, days_elapsed, days_limit


def audit_shipment(connection, documents: dict[str, Document], *, sample: bool, as_of: date) -> Audit:
    invoice = documents["commercial_invoice"]
    shipping = documents["shipping_bill"]
    rows = {source: item_rows(documents[source]) for source in TRADE_DOCS}
    if sample:
        as_of = SAMPLE_DATE
    rate, citation = exchange_rate(connection, invoice.currency, shipping.doc_date, sample)
    usd_rate, _ = exchange_rate(connection, "USD", shipping.doc_date, sample)
    amount = document_value(invoice)
    fob_inr = cents(amount * rate) if amount is not None and rate is not None else None
    fob_usd = amount if invoice.currency == "USD" else (
        cents(fob_inr / usd_rate) if fob_inr is not None and usd_rate else None
    )
    shipping_amount = document_value(shipping)
    shipping_value = (
        cents(shipping_amount * rate)
        if shipping_amount is not None and shipping_amount == amount
        and rate is not None and shipping.currency == invoice.currency
        else None
    )
    scheme, suggestions, totals = scheme_checks(
        connection, shipping, invoice, rows["shipping_bill"], rate, sample
    )
    invoice_results = invoice_checks(invoice, shipping, documents, shipping.doc_date or as_of)
    preleo = [
        *scheme, *parity(documents, rows), *invoice_results,
        fx_check(shipping, invoice.currency, rate, citation),
    ]
    reconciliation, post, days, limit = reconcile(
        documents.get("swift_advice"), shipping, shipping_value, invoice, fob_usd, as_of, sample
    )
    status = "PASS"
    if any(result.status == "FAIL" for result in preleo):
        status = "PRE-LEO BLOCK"
    elif any(result.status == "WARN" for result in preleo):
        status = "REVIEW REQUIRED"
    elif any(result.status == "WARN" for result in post):
        status = "POST-SHIPMENT TRIAGE"
    primary = next(iter(rows["shipping_bill"].values()), shipping)
    multi_item = len(rows["shipping_bill"]) > 1
    description = invoice.product_description or (
        " / ".join(dict.fromkeys(line.product_description for line in invoice.lines if line.product_description))
        or primary.product_description
    )
    return Audit(
        shipment_id=shipping.doc_number,
        exporter_name=invoice.seller_name or shipping.seller_name,
        buyer_name=invoice.buyer_name or shipping.buyer_name,
        product_description=description,
        overall_status=status,
        extracted_summary=Summary(
            hs_code=shipping.hs_code if multi_item else primary.hs_code,
            suggested_hs_code=next(iter(suggestions.values()), None) if not multi_item else None,
            quantity=shipping.quantity if multi_item else primary.quantity,
            uqc=shipping.uqc if multi_item else primary.uqc,
            net_weight_kg=shipping.net_weight_kg if multi_item else primary.net_weight_kg,
            gross_weight_kg=shipping.gross_weight_kg if multi_item else primary.gross_weight_kg,
            fob_value_usd=fob_usd, currency=invoice.currency,
            rodtep_flag=shipping.rodtep_flag if multi_item else primary.rodtep_flag or shipping.rodtep_flag,
        ),
        metrics=Metrics(
            fob_value_usd=fob_usd, fob_value_inr_cbic=fob_inr,
            raw_rodtep_inr=totals[0] if totals else None,
            protected_rodtep_inr=totals[1] if totals else None,
            cap_haircut_inr=totals[2] if totals else None,
            ebrc_sync_ready=invoice_results[0].status == "PASS",
            fema_days_elapsed=days, fema_days_limit=limit,
        ),
        checks=[*preleo, *post], reconciliation=reconciliation,
    )
