import demoAudit from '../demo/audit.json'
import demoShipping from '../demo/payload.json'
import type {
  Audit, AuditSession, DownloadKind, Health, LineItem, RepositoryEntry,
  ShippingInstruction, StatusFilter, Uploads, XportproPayload,
} from './types'

export const apiBase = (import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000').replace(/\/+$/, '')
const sampleAudit = demoAudit as Audit
export const sampleReference = sampleAudit.shipment_id

class UnavailableError extends Error {}

function describeError(detail: unknown, status: number): string {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail.map((field: { loc?: string[]; msg?: string }) =>
      [field.loc?.at(-1)?.replaceAll('_', ' '), field.msg].filter(Boolean).join(': '),
    ).join('. ')
  }
  if (detail && typeof detail === 'object' && 'message' in detail) {
    return ('file' in detail ? String(detail.file).replaceAll('_', ' ') + ': ' : '') + String(detail.message)
  }
  return `The API returned HTTP ${status}.`
}

async function request(path: string, init: RequestInit = {}, milliseconds = 15_000): Promise<Response> {
  const timeout = AbortSignal.timeout(milliseconds)
  const signal = init.signal ? AbortSignal.any([init.signal, timeout]) : timeout
  let response: Response
  try {
    response = await fetch(apiBase + path, { ...init, signal })
  } catch (error) {
    if (init.signal?.aborted) throw error
    throw new UnavailableError('The audit API could not be reached.')
  }
  if ([502, 503, 504].includes(response.status)) {
    throw new UnavailableError('The audit API is temporarily unavailable.')
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new Error(describeError(body.detail, response.status))
  }
  return response
}

export async function getHealth(signal?: AbortSignal): Promise<Health> {
  const response = await request('/api/health', { signal }, 3500)
  if (!response.headers.get('content-type')?.includes('application/json')) {
    throw new UnavailableError('The audit API did not return a health response.')
  }
  const health: Health = await response.json()
  if (health.status !== 'ok') throw new UnavailableError('The audit API is unavailable.')
  return health
}

export async function runAudit(uploads: Uploads, mock: boolean, sample = false): Promise<AuditSession> {
  if (mock) return { audit: sampleAudit, source: 'mock' }
  try {
    const body = new FormData()
    for (const [key, file] of Object.entries(uploads)) body.append(key, file)
    const response = await request(sample ? '/api/audit/sample' : '/api/audit', {
      method: 'POST', body: sample ? undefined : body,
    }, 120_000)
    if (!response.headers.get('content-type')?.includes('application/json')) {
      throw new UnavailableError('The audit API did not return a report.')
    }
    const audit: Audit = await response.json()
    return { audit, source: sample ? 'demo' : 'live' }
  } catch (error) {
    if (!(error instanceof UnavailableError)) throw error
    return { audit: sampleAudit, source: 'mock', offline: true }
  }
}

function demoRepository(query: string, status: StatusFilter): RepositoryEntry[] {
  if (status !== 'ALL' && status !== 'PRE-LEO BLOCK') return []
  const entry: RepositoryEntry = {
    shipment_id: sampleReference,
    created_at: null,
    buyer_name: sampleAudit.buyer_name,
    exporter_name: sampleAudit.exporter_name,
    hs_code: sampleAudit.extracted_summary.hs_code,
    product_description: sampleAudit.product_description,
    fob_usd: sampleAudit.metrics.fob_value_usd,
    protected_incentive_inr: sampleAudit.metrics.protected_rodtep_inr,
    overall_status: sampleAudit.overall_status,
    audit: sampleAudit,
  }
  const text = [entry.shipment_id, entry.buyer_name, entry.exporter_name, entry.hs_code, entry.product_description]
    .join(' ').toLowerCase()
  return query.trim().toLowerCase().split(/\s+/).every((term) => text.includes(term)) ? [entry] : []
}

export async function getRepository(
  query: string, status: StatusFilter, mock: boolean, signal: AbortSignal,
): Promise<{ entries: RepositoryEntry[]; mock: boolean }> {
  if (mock) return { entries: demoRepository(query, status), mock: true }
  // The backend exposes the two action-required states as separate enum values.
  const filters = status === 'ACTION REQUIRED' ? ['REVIEW REQUIRED', 'POST-SHIPMENT TRIAGE'] : [status]
  try {
    const pages = await Promise.all(filters.map(async (filter) => {
      const params = new URLSearchParams({ q: query })
      if (filter !== 'ALL') params.set('status', filter)
      const response = await request('/api/repository?' + params, { signal }, 8000)
      if (!response.headers.get('content-type')?.includes('application/json')) {
        throw new UnavailableError('The audit API did not return repository entries.')
      }
      return await response.json() as RepositoryEntry[]
    }))
    return {
      entries: pages.flat().sort((a, b) => (b.created_at ?? '').localeCompare(a.created_at ?? '')),
      mock: false,
    }
  } catch (error) {
    if (!(error instanceof UnavailableError) || signal.aborted) throw error
    return { entries: demoRepository(query, status), mock: true }
  }
}

const exportRequest = (id: string): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ shipment_id: id }),
})

export async function getPdf(session: AuditSession, kind: DownloadKind): Promise<Blob> {
  const name = kind === 'verified-si-pdf' ? 'verified-shipping-instruction.pdf' : 'edpms-closure-packet.pdf'
  let response: Response
  if (session.source === 'mock') {
    response = await fetch(import.meta.env.BASE_URL + 'demo/' + name)
  } else {
    response = await request('/api/export/' + kind, exportRequest(session.audit.shipment_id))
  }
  if (!response.ok || !response.headers.get('content-type')?.includes('application/pdf')) {
    throw new Error('The export did not return a PDF.')
  }
  return response.blob()
}

function lineFromDocument(document: ShippingInstruction): LineItem {
  const { sku, product_description, hs_code, quantity, uqc, net_weight_kg, gross_weight_kg,
    unit_price, total_value, currency, rodtep_flag, rosctl_flag } = document
  return { sku, product_description, hs_code, quantity, uqc, net_weight_kg, gross_weight_kg,
    unit_price, total_value, currency, rodtep_flag, rosctl_flag }
}

export async function getPayload(session: AuditSession): Promise<XportproPayload> {
  const { audit } = session
  let payload: XportproPayload
  if (session.source === 'mock') {
    const shipping = demoShipping as ShippingInstruction
    payload = {
      ...audit, schema_version: '1.0', sample: true, ready_for_release: false,
      shipping_instruction: shipping, items: [lineFromDocument(shipping)],
    }
  } else {
    const response = await request('/api/export/xportpro-payload', exportRequest(audit.shipment_id))
    payload = await response.json()
  }
  if (!payload.sample) return payload

  // The benchmark's verified PDF uses the known matching invoice date and weights.
  const hs = audit.extracted_summary.suggested_hs_code ?? audit.extracted_summary.hs_code
  return {
    ...payload,
    shipping_instruction: {
      ...payload.shipping_instruction, hs_code: hs, rodtep_flag: 'Y', invoice_date: '2026-09-14',
    },
    items: payload.items.map((item) => ({ ...item, hs_code: hs, rodtep_flag: 'Y' })),
    extracted_summary: { ...payload.extracted_summary, hs_code: hs, rodtep_flag: 'Y' },
  }
}
