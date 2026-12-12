from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

DocType = Literal[
    "PURCHASE_ORDER", "COMMERCIAL_INVOICE", "PACKING_LIST",
    "SHIPPING_BILL_OR_SI", "SWIFT_ADVICE",
]
Amount = Annotated[Decimal, Field(ge=0, max_digits=20, decimal_places=8)]
CheckStatus = Literal["PASS", "FAIL", "WARN", "SKIP"]
AuditStatus = Literal["PRE-LEO BLOCK", "REVIEW REQUIRED", "POST-SHIPMENT TRIAGE", "PASS"]


class LineItem(BaseModel):
    sku: str | None = None
    product_description: str | None = None
    hs_code: str | None = None
    quantity: Amount | None = None
    uqc: str | None = None
    net_weight_kg: Amount | None = None
    gross_weight_kg: Amount | None = None
    unit_price: Amount | None = None
    total_value: Amount | None = None
    currency: str | None = None
    rodtep_flag: Literal["Y", "N"] | None = None
    rosctl_flag: Literal["Y", "N"] | None = None


class Document(LineItem):
    model_config = ConfigDict(extra="forbid")

    doc_type: DocType
    doc_number: str | None = None
    doc_date: date | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    gstin: str | None = None
    buyer_name: str | None = None
    seller_name: str | None = None
    iec_code: str | None = None
    port_code: str | None = None
    total_value_usd: Amount | None = None
    applied_fx_rate: Amount | None = None
    shipment_date: date | None = None
    exporter_category: Literal["DTA", "AA", "EOU", "SEZ"] | None = None
    instructed_amount_usd: Amount | None = None
    settled_amount_usd: Amount | None = None
    charges_code: Literal["OUR", "SHA", "BEN"] | None = None
    bank_fee_usd: Amount | None = None
    payment_reference: str | None = None
    payment_date: date | None = None
    lines: list[LineItem] = Field(default_factory=list)

    @property
    def value(self) -> Decimal | None:
        if self.total_value is not None:
            return self.total_value
        if self.currency == "USD":
            return self.total_value_usd
        return None


class Check(BaseModel):
    id: str
    stage: Literal["PRE_LEO", "POST_SHIPMENT"]
    title: str
    status: CheckStatus
    extracted_value: str
    expected_value: str
    suggested_fix: str
    citation: str
    explanation: str
    financial_impact_inr: float = 0


class Summary(BaseModel):
    hs_code: str | None
    suggested_hs_code: str | None
    quantity: float | None
    uqc: str | None
    net_weight_kg: float | None
    gross_weight_kg: float | None
    fob_value_usd: float | None
    currency: str | None
    rodtep_flag: Literal["Y", "N"] | None


class Metrics(BaseModel):
    fob_value_usd: float | None
    fob_value_inr_cbic: float | None
    raw_rodtep_inr: float | None
    protected_rodtep_inr: float | None
    cap_haircut_inr: float | None
    ebrc_sync_ready: bool
    fema_days_elapsed: int | None
    fema_days_limit: int | None


class Reconciliation(BaseModel):
    has_swift_data: bool
    instructed_usd: float | None = None
    settled_usd: float | None = None
    total_shortfall_usd: float | None = None
    bank_fee_absorbed_usd: float | None = None
    unexplained_shortfall_usd: float | None = None
    requires_triage: bool = False
    eligible_for_10_lakh_self_declaration: bool = False


class Audit(BaseModel):
    shipment_id: str
    exporter_name: str | None
    buyer_name: str | None
    product_description: str | None
    overall_status: AuditStatus
    extracted_summary: Summary
    metrics: Metrics
    checks: list[Check]
    reconciliation: Reconciliation


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shipment_id: str = Field(min_length=1, max_length=120)
