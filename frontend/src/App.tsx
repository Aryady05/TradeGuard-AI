import {
  ClipboardList, Database, FlaskConical, HelpCircle, ShieldCheck,
} from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import ProductTour from './ProductTour'
import Repository from './Repository'
import Results from './Results'
import Workspace from './Workspace'
import { getHealth, runAudit } from './services/api'
import type { AuditSession, StatusFilter, UploadKey, Uploads } from './services/types'

type View = 'workspace' | 'repository' | 'results'
const MOCK_KEY = 'tradeguard.mock'

function readMockPreference() {
  try { return localStorage.getItem(MOCK_KEY) === 'true' } catch { return false }
}

export default function App() {
  const [mock, setMock] = useState(readMockPreference)
  const [connection, setConnection] = useState<'checking' | 'live' | 'offline'>('checking')
  const [view, setView] = useState<View>('workspace')
  const [from, setFrom] = useState<'workspace' | 'repository'>('workspace')
  const [uploads, setUploads] = useState<Uploads>({})
  const [busy, setBusy] = useState<'audit' | 'sample' | null>(null)
  const [error, setError] = useState('')
  const [report, setReport] = useState<AuditSession | null>(null)
  const [repositoryQuery, setRepositoryQuery] = useState('')
  const [repositoryStatus, setRepositoryStatus] = useState<StatusFilter>('ALL')
  const [tourView, setTourView] = useState<View | null>(null)
  const tourButton = useRef<HTMLButtonElement>(null)
  const lastView = useRef<View>('workspace')
  const running = useRef(false)
  const closeTour = useCallback(() => setTourView(null), [])

  useEffect(() => {
    if (mock) return
    const controller = new AbortController()
    getHealth(controller.signal)
      .then(() => { if (!controller.signal.aborted) setConnection('live') })
      .catch(() => { if (!controller.signal.aborted) setConnection('offline') })
    return () => controller.abort()
  }, [mock])

  useEffect(() => {
    if (lastView.current === view) return
    lastView.current = view
    window.scrollTo({ top: 0 })
    document.getElementById('page-heading')?.focus({ preventScroll: true })
  }, [view])

  useEffect(() => {
    if (tourView && tourView !== view) closeTour()
  }, [view, tourView, closeTour])

  function changeMode(value: boolean) {
    setMock(value)
    if (!value) setConnection('checking')
    try { localStorage.setItem(MOCK_KEY, String(value)) } catch { /* Embedded storage may be unavailable. */ }
  }

  function changeFile(key: UploadKey, file?: File) {
    setUploads((current) => ({ ...current, [key]: file }))
    setError('')
  }

  function openReport(session: AuditSession, origin: 'workspace' | 'repository') {
    setReport(session)
    setFrom(origin)
    setView('results')
  }

  async function run(sample: boolean) {
    if (running.current) return
    running.current = true
    setBusy(sample ? 'sample' : 'audit')
    setError('')
    try {
      const result = await runAudit(uploads, mock, sample)
      if (!mock) setConnection(result.offline ? 'offline' : 'live')
      openReport(result, 'workspace')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The audit failed.')
    } finally {
      running.current = false
      setBusy(null)
    }
  }

  const currentTab = view === 'results' ? from : view
  const connectionLabel = mock ? 'Mock dataset' : connection === 'live' ? 'API connected' :
    connection === 'offline' ? 'API offline' : 'Checking API'
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">Skip to content</a>
      <aside className="sidebar">
        <button type="button" className="brand" onClick={() => setView('workspace')} aria-label="TradeGuard AI home">
          <span className="brand-mark"><ShieldCheck size={24} strokeWidth={2} /></span>
          <span><span className="brand-name">TradeGuard <span>AI</span></span>
            <span className="brand-subtitle">XportPRO Co-Pilot</span></span>
        </button>
        <nav aria-label="Workspace navigation" className="side-nav">
          <button type="button" className="side-link" aria-current={currentTab === 'workspace' ? 'page' : undefined} onClick={() => setView('workspace')}>
            <ClipboardList size={19} /> Audit workspace
          </button>
          <button type="button" className="side-link" aria-current={currentTab === 'repository' ? 'page' : undefined} onClick={() => setView('repository')}>
            <Database size={18} /> Audit repository
          </button>
        </nav>
      </aside>
      <div className="main-shell">
        <header className="topbar">
          <div className="topbar-location"><span>Workspace</span><span aria-hidden="true">/</span><strong>
            {view === 'repository' ? 'Repository' : view === 'results' ? 'Audit report' : 'New audit'}
          </strong></div>
          <div className="flex min-w-0 flex-wrap items-center justify-end gap-2 sm:gap-4">
            <button ref={tourButton} type="button" className="tour-launch" disabled={!!busy}
              onClick={() => setTourView(view)}><HelpCircle size={16} /> Take a tour</button>
            <span className={`connection-status connection-${mock ? 'mock' : connection}`} role="status">
              <span aria-hidden="true" />{connectionLabel}
            </span>
            <label className="mode-switch">
              <FlaskConical size={15} className="hidden sm:block" />
              <input type="checkbox" role="switch" checked={mock} disabled={!!busy} onChange={(event) => changeMode(event.target.checked)} />
              <span className="switch-track" aria-hidden="true" /><span>Mock Mode</span>
            </label>
          </div>
        </header>
        <main id="main-content" className="main-content" tabIndex={-1}>
          <div className="content-width">
            {view === 'workspace' && <Workspace uploads={uploads} onChange={changeFile} onRun={run} busy={busy} error={error} />}
            {view === 'repository' && <Repository mock={mock} query={repositoryQuery} status={repositoryStatus}
              onQuery={setRepositoryQuery} onStatus={setRepositoryStatus} onOpen={(session) => openReport(session, 'repository')} />}
            {view === 'results' && report && <Results key={report.audit.shipment_id + report.source} session={report} onBack={() => setView(from)} />}
          </div>
          <div className="sr-only" role="status">{busy === 'sample' ? 'Loading sample shipment' : busy === 'audit' ? 'Running compliance audit' : ''}</div>
        </main>
      </div>
      {tourView && <ProductTour key={tourView} view={tourView} onClose={closeTour} returnFocus={tourButton} />}
    </div>
  )
}
