export type AuditStatus = 'PRE-LEO BLOCK' | 'REVIEW REQUIRED' | 'POST-SHIPMENT TRIAGE' | 'ACTION REQUIRED' | 'PASS'
export type StatusFilter = 'ALL' | 'PASS' | 'PRE-LEO BLOCK' | 'ACTION REQUIRED'
export type Stage = 'PRE_LEO' | 'POST_SHIPMENT'

export interface AuditCheck {
  id: string
  stage: Stage
  title: string
  status: 'PASS' | 'FAIL' | 'WARN' | 'WARNING' | 'SKIP'
  extracted_value: string
  expected_value: string
  suggested_fix: string
  citation: string
  explanation: string
  financial_impact_inr: number
}

export interface ShipmentSummary {
  hs_code: string | null
  suggested_hs_code: string | null
  quantity: number | null
  uqc: string | null
  net_weight_kg: number | null
  gross_weight_kg: number | null
  fob_value_usd: number | null
  currency: string | null
  rodtep_flag: 'Y' | 'N' | null
}

export interface Metrics {
  fob_value_usd: number | null
  fob_value_inr_cbic: number | null
  raw_rodtep_inr: number | null
  protected_rodtep_inr: number | null
  cap_haircut_inr: number | null
  ebrc_sync_ready: boolean
  fema_days_elapsed: number | null
  fema_days_limit: number | null
}

export interface Reconciliation {
  has_swift_data: boolean
  instructed_usd: number | null
  settled_usd: number | null
  total_shortfall_usd: number | null
  bank_fee_absorbed_usd: number | null
  unexplained_shortfall_usd: number | null
  requires_triage: boolean
  eligible_for_10_lakh_self_declaration: boolean
}

export interface Audit {
  shipment_id: string
  exporter_name: string | null
  buyer_name: string | null
  product_description: string | null
  overall_status: AuditStatus
  extracted_summary: ShipmentSummary
  metrics: Metrics
  checks: AuditCheck[]
  reconciliation: Reconciliation
}

export interface RepositoryEntry {
  shipment_id: string
  created_at: string | null
  buyer_name: string | null
  exporter_name: string | null
  hs_code: string | null
  product_description: string | null
  fob_usd: number | null
  protected_incentive_inr: number | null
  overall_status: AuditStatus
  audit: Audit
}

export type LineItem = {
  sku: string | null
  product_description: string | null
  hs_code: string | null
  quantity: string | null
  uqc: string | null
  net_weight_kg: string | null
  gross_weight_kg: string | null
  unit_price: string | null
  total_value: string | null
  currency: string | null
  rodtep_flag: 'Y' | 'N' | null
  rosctl_flag: 'Y' | 'N' | null
}

export interface ShippingInstruction extends LineItem {
  doc_type: 'SHIPPING_BILL_OR_SI'
  doc_number: string | null
  doc_date: string | null
  invoice_number: string | null
  invoice_date: string | null
  gstin: string | null
  buyer_name: string | null
  seller_name: string | null
  iec_code: string | null
  port_code: string | null
  total_value_usd: string | null
  applied_fx_rate: string | null
  shipment_date: string | null
  exporter_category: 'DTA' | 'AA' | 'EOU' | 'SEZ' | null
  instructed_amount_usd: string | null
  settled_amount_usd: string | null
  charges_code: 'OUR' | 'SHA' | 'BEN' | null
  bank_fee_usd: string | null
  payment_reference: string | null
  payment_date: string | null
  lines: LineItem[]
}

export interface XportproPayload {
  schema_version: string
  shipment_id: string
  sample: boolean
  ready_for_release: boolean
  overall_status: AuditStatus
  buyer_name: string | null
  exporter_name: string | null
  shipping_instruction: ShippingInstruction
  items: LineItem[]
  extracted_summary: ShipmentSummary
  metrics: Metrics
  checks: AuditCheck[]
  reconciliation: Reconciliation
}

export interface Health {
  status: 'ok'
  engine: string
  db_hs_count: number
}

export type UploadKey = 'purchase_order' | 'commercial_invoice' | 'packing_list' | 'shipping_bill' | 'swift_advice'
export type Uploads = Partial<Record<UploadKey, File>>
export type AuditSession = { audit: Audit; source: 'live' | 'demo' | 'mock'; offline?: boolean }
export type DownloadKind = 'verified-si-pdf' | 'edpms-pdf'
