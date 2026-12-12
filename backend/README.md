# TradeGuard XportPRO Co-Pilot API

## Run locally

From the repository root in PowerShell, with Python 3.12 installed:

```powershell
py -3.12 -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
backend/.venv/Scripts/python.exe -m uvicorn backend.main:app --reload
```

Open [Swagger UI](http://127.0.0.1:8000/docs). The API creates `backend/data/tradeguard.db` on startup. On macOS or Linux, use `python3.12` to create the environment and `backend/.venv/bin/python` to run it.

Copy `.env.example` to `backend/.env` to set `FRONTEND_ORIGIN` or `GEMINI_API_KEY`. CORS also allows the three configured local frontend origins. Digital documents are parsed locally. For PDFs with an empty text layer, Gemini receives the PDF only when the key is set. With no key, upload an OCR-processed PDF. Use `TRADEGUARD_PDF_FONT` to point to a TrueType font for scripts outside the default font's coverage.

## Audit and export

- `POST /api/audit` takes `purchase_order`, `commercial_invoice`, `packing_list`, `shipping_bill`, and optional `swift_advice` as multipart uploads. A shipping bill/SI reference identifies the stored audit. Upload corrected documents with the same reference to update it.
- `POST /api/audit/sample` processes the five benchmark files in memory and saves the fixed audit for `SB-2026-88412`. To audit uploaded copies through the live endpoint, first assign a different shipping bill/SI reference.
- `GET /api/repository` returns a list of stored audits. It accepts `q`, `status`, `limit`, and `offset`. Search uses FTS5 token prefixes. Each result includes the full audit under `audit`.
- All three `POST /api/export/*` routes accept `{"shipment_id":"SB-2026-88412"}`. Live verified SI exports require passing pre-LEO checks. Live EDPMS exports require a qualifying shipping-bill value, usable remittance evidence and matching trade identifiers. Sample PDFs are marked as demos.
- The XportPRO payload is versioned as `1.0` and includes the filed fields, findings, and `ready_for_release`. The repository supplied no XportPRO import schema or test endpoint, so the mapping still needs validation against the actual importer.

Supply structured field labels such as `Shipping Bill Number`, `Invoice Date`, and `Net Weight (kg)`. Use the same SKU or item description per line across multi-item documents. Use ISO or day-first dates. Non-USD commercial amounts should use `FOB Value` with a separate `Currency` field. USD SWIFT advice supports MT103 tags 33B, 32A, 71A, and 71F. A documented fee is required before the engine subtracts a fee from the amount to triage.

## Regulatory data

The offline seed includes the 194 tariff lines changed by Notification 15/2026–27, including deletions, for both RoDTEP appendices. It also includes selected unchanged Appendix 4R entries and cotton terry RoSCTL entries. Coverage of unchanged tariff lines, scheme exceptions and ITC-HS policy conditions depends on imported sources. Audits surface unavailable data for review. [DGFT Notification 15/2026–27](https://egazette.gov.in/WriteReadData/2026/272726.pdf#page=12) · [DGFT Notification 41/2026–27](https://apeda.gov.in/node/7516) · [RoSCTL extension](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2317338)

FX seed coverage runs from 4 to 17 December 2026. It uses the available published reproduction of CBIC 34/2026. Import the ICEGATE notice or rate export for other filing dates or to supersede the bundled figures. The sample uses its own ₹83.50 USD rate and ₹360/kg cap. [CBIC 34/2026 reproduction](https://msmehta.in/customs-exchange-rate/) · [ICEGATE exchange rates](https://www.icegate.gov.in/icegate-services/others)

RBI eligibility uses the full shipping-bill value compared with ₹10 lakh. The live engine uses calendar months for ordinary goods shipments and flags missing actual shipment dates. The engine estimates the transaction framework from the invoice and shipment dates. Warehouse exports, project exports, bank-granted extensions, and other exceptions need separate review. The fixed sample uses its requested 270-day clock and demo eligibility. [Consolidated RBI regulations](https://www.rbi.org.in/Scripts/BS_FemaNotifications.aspx?Id=13277) · [RBI transition FAQ](https://www.rbi.org.in/scripts/FAQView.aspx?Id=181)

Place datasets in `backend/raw_datasets/` and run:

```powershell
backend/.venv/Scripts/python.exe -m backend.seed_db
backend/.venv/Scripts/python.exe -m backend.generate_samples
backend/.venv/Scripts/python.exe -m pytest backend -q
```

Record dates in `effective_date` and `valid_until` fields or as ISO dates in the filename. Put the FX notification number in `notification_no` or use filenames such as `CBIC_34_2026_2026-12-04_2026-12-17.pdf`. For conventional schedule files, supply `4R` or `4RE` in the filename or `appendix_type` column. Use percentages as percentage points in normalized CSV, for example `3.5` for 3.5%. XLSX percentage-formatted cells are recognized. For a PDF with raw fractional rates, add `_fraction_` to the filename. An omitted end date limits the imported entry to its effective date.

| Dataset | Normalized columns |
| --- | --- |
| DGFT Appendix 4R or 4RE | `hs_code,description,uqc,rodtep_rate_pct,cap_per_unit_inr,appendix_type,is_active_2026,replacement_hs_code,effective_date,valid_until,source` |
| DGFT ITC-HS export policy | `hs_code,export_policy,policy_condition,effective_date,source` |
| CBIC exchange rates | `currency_code,unit_multiplier,export_rate_inr,import_rate_inr,notification_no,effective_date,valid_until,source` |
| Ministry of Textiles RoSCTL | Schedule columns above plus `secondary_rate_pct,secondary_cap_inr`. For a source PDF named `RoSCTL.pdf`, add `RoSCTL.crosswalk.csv` with `hs_code,rosctl_item,effective_date,valid_until,source`. The crosswalk must use verified six-digit RoSCTL schedule items. |

For scanned or irregular regulatory tables, convert the relevant rows to normalized CSV. The import is transactional. Re-running it adds or updates versioned rates and keeps existing audits.
