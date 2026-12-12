import { ArrowUpRight, FolderOpen, Info, LoaderCircle, Search } from 'lucide-react'
import { useEffect, useState } from 'react'
import { compactInr, usd } from './format'
import { StatusBadge } from './Results'
import { getRepository, sampleReference } from './services/api'
import type { AuditSession, RepositoryEntry, StatusFilter } from './services/types'

const filters: { value: StatusFilter; label: string }[] = [
  { value: 'ALL', label: 'All statuses' },
  { value: 'PASS', label: 'Pass' },
  { value: 'PRE-LEO BLOCK', label: 'Pre-LEO block' },
  { value: 'ACTION REQUIRED', label: 'Action required' },
]

const date = new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeZone: 'Asia/Kolkata' })

export default function Repository({ mock, query, status, onQuery, onStatus, onOpen }: {
  mock: boolean; query: string; status: StatusFilter; onQuery: (value: string) => void;
  onStatus: (value: StatusFilter) => void; onOpen: (session: AuditSession) => void;
}) {
  const [entries, setEntries] = useState<RepositoryEntry[]>([])
  const [demo, setDemo] = useState(false)
  const [pending, setPending] = useState(true)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      setPending(true)
      setError('')
      try {
        const result = await getRepository(query, status, mock, controller.signal)
        if (!controller.signal.aborted) {
          setEntries(result.entries)
          setDemo(result.mock)
        }
      } catch (cause) {
        if (!controller.signal.aborted) {
          setError(cause instanceof Error ? cause.message : 'Could not load the repository.')
          setEntries([])
        }
      } finally {
        if (!controller.signal.aborted) setPending(false)
      }
    }, 220)
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [query, status, mock, attempt])

  return (
    <div className="space-y-5">
      <header className="repository-heading">
        <h1 id="page-heading" tabIndex={-1} className="text-3xl font-extrabold tracking-tight text-white sm:text-4xl">Historical audit repository</h1>
        <p className="mt-2 text-sm text-slate-300">Find shipment records and reopen their compliance reports.</p>
      </header>
      <section className="panel overflow-hidden" aria-labelledby="repository-title">
        <header className="panel-header">
          <div><h2 id="repository-title" className="section-title">Shipment records</h2>
            <p className="section-caption">Search by buyer, shipment ID, product, or HS code.</p></div>
        </header>
        <search className="repo-controls px-4 pb-4 sm:px-6">
          <label className="search-field" data-tour="repository-search">
            <Search size={18} />
            <span className="sr-only">Search shipment records</span>
            <input type="search" name="q" placeholder="Search shipments…" maxLength={200} value={query}
              onChange={(event) => onQuery(event.target.value)} autoComplete="off" spellCheck={false} />
          </label>
          <label className="repo-select" data-tour="repository-status">
            <span className="sr-only">Filter by status</span>
            <select value={status} name="status" onChange={(event) => onStatus(event.target.value as StatusFilter)}>
              {filters.map((filter) => <option key={filter.value} value={filter.value}>{filter.label}</option>)}
            </select>
          </label>
        </search>
        {demo && !error && <p className="notice mx-4 mb-4 sm:mx-6" role="status"><Info size={16} /> {mock ? 'Mock mode.' : 'API unavailable.'} Showing the built-in sample repository.</p>}
        <div data-tour="repository-records">
        {pending ? <p className="empty-repo" role="status"><LoaderCircle size={22} className="spin" /> Loading audits…</p> :
          error ? <div className="empty-repo"><p role="alert">{error}</p>
            <button type="button" className="secondary-button" onClick={() => setAttempt((value) => value + 1)}>Try again</button></div> :
            entries.length === 0 ? <div className="empty-repo" role="status"><FolderOpen size={25} />
              <p className="font-bold">No matching audits</p><p>Try another search or run a shipment audit.</p>
            </div> :
              <ul className="divide-y divide-slate-100 border-t border-slate-100" aria-label="Audit records">
                {entries.map((entry) => (
                  <li key={entry.shipment_id}>
                    <button type="button" className="record-row" onClick={() => onOpen({
                      audit: entry.audit, source: demo ? 'mock' : entry.shipment_id === sampleReference ? 'demo' : 'live',
                    })}>
                      <div className="min-w-0">
                        <p className="flex flex-wrap items-center gap-2 break-words text-sm font-extrabold text-teal-800">
                          {entry.shipment_id}
                          {entry.shipment_id === sampleReference && <span className="rounded bg-amber-100 px-2 py-0.5 text-[0.65rem] font-bold uppercase tracking-wide text-amber-900">Sample demo</span>}
                        </p>
                        <p className="mt-1 break-words text-sm font-bold text-slate-800">{entry.buyer_name ?? 'Buyer unavailable'}</p>
                        <p className="mt-0.5 break-words text-xs text-slate-600">{entry.product_description ?? 'Product unavailable'}{entry.hs_code && ` · HS ${entry.hs_code}`}</p>
                      </div>
                      <div className="record-money">
                        <p className="text-sm font-bold text-slate-800">{usd(entry.fob_usd)} FOB</p>
                        <p className="mt-0.5 text-xs text-slate-600">{compactInr(entry.protected_incentive_inr)} incentive</p>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusBadge status={entry.overall_status} />
                        <span className="text-xs text-slate-600">{entry.created_at ? date.format(new Date(entry.created_at)) : 'Sample'}</span>
                      </div>
                      <ArrowUpRight className="record-arrow text-teal-700" size={17} />
                    </button>
                  </li>
                ))}
              </ul>}
        </div>
      </section>
    </div>
  )
}
