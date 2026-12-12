import { ClipboardList, Database, HelpCircle, ShieldCheck } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import ProductTour from './ProductTour'
import Repository from './Repository'
import Results from './Results'
import Workspace from './Workspace'
import { getHealth, runAudit } from './services/api'
import type { AuditSession, StatusFilter, UploadKey, Uploads } from './services/types'

type View = 'workspace' | 'repository' | 'results'

export default function App() {
  const [connection, setConnection] = useState<'checking' | 'live' | 'offline'>('checking')
  const [view, setView] = useState<View>('workspace')
  const [from, setFrom] = useState<'workspace' | 'repository'>('workspace')
  const [uploads, setUploads] = useState<Uploads>({})
  const [busy, setBusy] = useState<'audit' | null>(null)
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
    const controller = new AbortController()
    getHealth(controller.signal)
      .then(() => { if (!controller.signal.aborted) setConnection('live') })
      .catch(() => { if (!controller.signal.aborted) setConnection('offline') })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (lastView.current === view) return
    lastView.current = view
    window.scrollTo({ top: 0 })
    document.getElementById('page-heading')?.focus({ preventScroll: true })
  }, [view])

  useEffect(() => {
    if (tourView && tourView !== view) closeTour()
  }, [view, tourView, closeTour])

  function changeFile(key: UploadKey, file?: File) {
    setUploads((current) => ({ ...current, [key]: file }))
    setError('')
  }

  function openReport(session: AuditSession, origin: 'workspace' | 'repository') {
    setReport(session)
    setFrom(origin)
    setView('results')
  }

  async function run() {
    if (running.current) return
    running.current = true
    setBusy('audit')
    setError('')
    try {
      const result = await runAudit(uploads)
      setConnection('live')
      openReport(result, 'workspace')
    } catch (cause) {
      if (cause instanceof TypeError || (cause instanceof Error && cause.message.includes('API'))) setConnection('offline')
      setError(cause instanceof Error ? cause.message : 'The audit failed.')
    } finally {
      running.current = false
      setBusy(null)
    }
  }

  const currentTab = view === 'results' ? from : view
  const connectionLabel = connection === 'live' ? 'API connected' :
    connection === 'offline' ? 'API offline' : 'Checking API'
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">Skip to content</a>
      <header className="topbar">
        <button type="button" className="brand" onClick={() => setView('workspace')} aria-label="TradeGuard AI home">
          <span className="brand-mark"><ShieldCheck size={24} strokeWidth={2} /></span>
          <span><span className="brand-name">TradeGuard <span>AI</span></span>
            <span className="brand-subtitle">XportPRO Co-Pilot</span></span>
        </button>
        <nav aria-label="Main navigation" className="top-nav">
          <button type="button" className="top-link" aria-current={currentTab === 'workspace' ? 'page' : undefined} onClick={() => setView('workspace')}>
            <ClipboardList size={19} /> Audit workspace
          </button>
          <button type="button" className="top-link" aria-current={currentTab === 'repository' ? 'page' : undefined} onClick={() => setView('repository')}>
            <Database size={18} /> Audit repository
          </button>
        </nav>
        <div className="topbar-actions">
          <button ref={tourButton} type="button" className="tour-launch" disabled={!!busy}
            onClick={() => setTourView(view)}><HelpCircle size={16} /> Take a tour</button>
          <span className={`connection-status connection-${connection}`} role="status">
            <span aria-hidden="true" />{connectionLabel}
          </span>
        </div>
      </header>
      <main id="main-content" className="main-content" tabIndex={-1}>
        <div className="content-width">
          {view === 'workspace' && <Workspace uploads={uploads} onChange={changeFile} onRun={run} busy={busy} error={error} />}
          {view === 'repository' && <Repository query={repositoryQuery} status={repositoryStatus}
            onQuery={setRepositoryQuery} onStatus={setRepositoryStatus} onOpen={(session) => openReport(session, 'repository')} />}
          {view === 'results' && report && <Results key={report.audit.shipment_id + report.source} session={report} onBack={() => setView(from)} />}
        </div>
        <div className="sr-only" role="status">{busy === 'audit' ? 'Running compliance audit' : ''}</div>
      </main>
      {tourView && <ProductTour key={tourView} view={tourView} onClose={closeTour} returnFocus={tourButton} />}
    </div>
  )
}
