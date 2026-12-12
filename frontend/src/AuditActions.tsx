import {
  ArrowUpRight, Braces, Check, ClipboardCopy, Download, FileCheck2, FileDown, Info,
  LoaderCircle, Mic, Square, Volume2, X,
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { getPayload, getPdf } from './services/api'
import type { Audit, AuditSession, DownloadKind, XportproPayload } from './services/types'

type Recognition = EventTarget & {
  lang: string
  start: () => void
  abort: () => void
  onend: (() => void) | null
  onerror: (() => void) | null
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null
}

function speakAnswer(audit: Audit, question = ''): string {
  const unresolved = audit.checks.filter((check) => check.status !== 'PASS' && check.status !== 'SKIP')
  const { fema_days_elapsed: elapsed, fema_days_limit: limit } = audit.metrics
  if (/fema|reali[sz]ation|deadline|days left/.test(question) && elapsed !== null && limit !== null) {
    const remaining = limit - elapsed
    return `The audit shows ${elapsed} of ${limit} realisation days elapsed. ${remaining >= 0 ? `${remaining} days remain.` : `The window is ${-remaining} days overdue.`}`
  }
  const key = /weight|pack/.test(question) ? 'WEIGHT' :
    /rebate|incentive|rodtep|cap/.test(question) ? 'RODTEP' :
    /invoice|gst|certificate/.test(question) ? 'EBRC' :
    /payment|fema|swift|bank/.test(question) ? 'SWIFT' : ''
  const specific = key && audit.checks.find((check) => check.id.includes(key))
  if (specific) return `${specific.title}. ${specific.explanation} ${specific.suggested_fix}`
  return [
    `Shipment ${audit.shipment_id}. Filing status: ${audit.overall_status}.`,
    ...unresolved.slice(0, 4).map((check) => `${check.title}. ${check.suggested_fix || check.explanation}`),
  ].join(' ')
}

export function VoiceControls({ audit }: { audit: Audit }) {
  const capabilities = window as typeof window & {
    SpeechRecognition?: new () => Recognition
    webkitSpeechRecognition?: new () => Recognition
  }
  const RecognitionApi = capabilities.SpeechRecognition ?? capabilities.webkitSpeechRecognition
  const synthesis = 'speechSynthesis' in window && 'SpeechSynthesisUtterance' in window
  const recognition = useRef<Recognition | null>(null)
  const [state, setState] = useState<'speaking' | 'listening' | null>(null)
  const [message, setMessage] = useState('')

  useEffect(() => () => {
    if (recognition.current) {
      recognition.current.onend = null
      recognition.current.onerror = null
      recognition.current.onresult = null
      recognition.current.abort()
    }
    window.speechSynthesis?.cancel()
  }, [])

  function speak(text: string) {
    setMessage('')
    if (!synthesis) {
      setMessage(text)
      return
    }
    const utterance = new SpeechSynthesisUtterance(text)
    utterance.lang = 'en-IN'
    utterance.onend = () => setState(null)
    utterance.onerror = (event) => {
      setState(null)
      if (event.error !== 'canceled' && event.error !== 'interrupted') setMessage('Audio is unavailable in this browser session.')
    }
    setState('speaking')
    window.speechSynthesis.speak(utterance)
  }

  function listen() {
    if (!RecognitionApi) return
    try {
      const engine = new RecognitionApi()
      engine.lang = 'en-IN'
      let answered = false
      engine.onend = () => { if (!answered) setState(null) }
      engine.onerror = () => {
        setMessage('Microphone recognition is unavailable. You can still read or play the audit summary.')
        setState(null)
      }
      engine.onresult = (event) => {
        const question = event.results[0]?.[0]?.transcript
        if (!question) return
        answered = true
        speak(speakAnswer(audit, question.toLowerCase()))
      }
      recognition.current = engine
      engine.start()
      setMessage('Ask about weights, incentives, invoices, or payments.')
      setState('listening')
    } catch {
      setMessage('Microphone recognition is unavailable.')
    }
  }

  if (!synthesis && !RecognitionApi) return null
  return (
    <div className="max-w-72 text-left sm:text-right">
      <div className="flex flex-wrap gap-2 sm:justify-end">
        {state ? <button type="button" className="hero-control" onClick={() => {
          recognition.current?.abort()
          window.speechSynthesis?.cancel()
          setState(null)
          setMessage('')
        }}><Square size={15} /> {state === 'speaking' ? 'Stop audio' : 'Stop listening'}</button> :
          <>
            {synthesis && <button type="button" className="hero-control" onClick={() => speak(speakAnswer(audit))}><Volume2 size={16} /> Read summary</button>}
            {RecognitionApi && <button type="button" className="hero-control" onClick={listen}><Mic size={16} /> Ask</button>}
          </>}
      </div>
      {message && <p className="mt-2 text-xs text-slate-200" role="status">{message}</p>}
    </div>
  )
}

function JsonCode({ text }: { text: string }) {
  const tokens = text.split(/("(?:[^"\\]|\\.)*"(?=\s*:)|"(?:[^"\\]|\\.)*"|\b(?:true|false|null)\b|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)/g)
  return tokens.map((part, index) => {
    if (index % 2 === 0) return part
    const type = /^"/.test(part) ? (/^\s*:/.test(tokens[index + 1]) ? 'key' : 'string') : /^[\d-]/.test(part) ? 'number' : 'literal'
    return <span key={index} className={`json-${type}`}>{part}</span>
  })
}

export function ExportActions({ session }: { session: AuditSession }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const code = useRef<HTMLElement>(null)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [payload, setPayload] = useState<XportproPayload | null>(null)
  const [copy, setCopy] = useState('')
  const eligible = session.audit.reconciliation.eligible_for_10_lakh_self_declaration
  const json = payload ? JSON.stringify(payload, null, 2) : ''

  useEffect(() => {
    if (payload && !dialog.current?.open) dialog.current?.showModal()
  }, [payload])

  async function download(kind: DownloadKind) {
    setBusy(kind)
    setError('')
    try {
      const blob = await getPdf(session, kind)
      const link = document.createElement('a')
      const url = URL.createObjectURL(blob)
      link.href = url
      const name = kind === 'verified-si-pdf' ? 'verified-si' : 'edpms-closure'
      link.download = `${name}-${session.audit.shipment_id}.pdf`
      document.body.append(link)
      link.click()
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 30_000)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not download the document.')
    } finally {
      setBusy('')
    }
  }

  async function openPayload() {
    if (busy) return
    setError('')
    setCopy('')
    setBusy('payload')
    try {
      setPayload(await getPayload(session))
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load the XportPRO payload.')
    } finally {
      setBusy('')
    }
  }

  async function copyPayload() {
    try {
      await navigator.clipboard.writeText(json)
      setCopy('Copied')
    } catch {
      const selection = window.getSelection()
      if (code.current && selection) {
        const range = document.createRange()
        range.selectNodeContents(code.current)
        selection.removeAllRanges()
        selection.addRange(range)
      }
      setCopy('Clipboard unavailable. Use Ctrl+C or Command+C to copy the selected JSON.')
    }
  }

  return (
    <section aria-labelledby="export-title" className="panel p-5 sm:p-6">
      <div className="flex items-center gap-3" data-tour="export-actions"><span className="section-icon"><FileDown size={20} /></span>
        <div><h2 id="export-title" className="section-title">Export documents & sync</h2>
          <p className="section-caption">Download filing documents or inspect the XportPRO payload.</p></div>
      </div>
      <div className="export-grid mt-4">
        <button type="button" className="export-button" disabled={!!busy} onClick={() => download('verified-si-pdf')}>
          {busy === 'verified-si-pdf' ? <LoaderCircle className="spin" size={18} /> : <FileCheck2 size={18} />}
          <span>Download Verified Shipping Instruction (.pdf)</span><Download size={15} />
        </button>
        <div>
          <button type="button" className="export-button w-full" disabled={!!busy || !eligible}
            aria-describedby={!eligible ? 'edpms-unavailable' : undefined} onClick={() => download('edpms-pdf')}>
            {busy === 'edpms-pdf' ? <LoaderCircle className="spin" size={18} /> : <FileDown size={18} />}
            <span>Download RBI ₹10-Lakh EDPMS Closure Packet (.pdf)</span><Download size={15} />
          </button>
          {!eligible && <p id="edpms-unavailable" className="mt-1.5 text-xs text-slate-600">Available when the audit establishes closure eligibility.</p>}
        </div>
        <button type="button" className="export-button export-sync" aria-disabled={!!busy} onClick={openPayload}>
          {busy === 'payload' ? <LoaderCircle className="spin" size={18} /> : <Braces size={18} />}
          <span>Sync Payload to XportPRO</span><ArrowUpRight size={16} />
        </button>
      </div>
      {error && <p className="notice error-notice mt-4" role="alert">{error}</p>}
      <dialog ref={dialog} className="payload-dialog" aria-labelledby="payload-title" onClose={() => setPayload(null)}>
        <header className="flex items-start justify-between gap-3 border-b border-slate-200 p-5">
          <div className="flex items-start gap-3"><span className="section-icon"><Braces size={19} /></span>
            <div><h1 id="payload-title" className="section-title">XportPRO payload</h1>
              <p className="section-caption">{session.audit.shipment_id} · JSON preview</p></div>
          </div>
          <form method="dialog"><button className="icon-button" aria-label="Close payload preview"><X size={19} /></button></form>
        </header>
        <div className="space-y-3 p-5">
          {payload && <div className="notice"><Info size={16} className="shrink-0" />
            {payload.sample ? 'Demo preview with benchmark corrections applied.' :
              payload.ready_for_release ? 'Live payload marked ready by the API.' :
                'Live draft from the API. Apply corrections and rerun the audit before filing.'}
          </div>}
          <pre className="json-preview" tabIndex={0} aria-label="Payload JSON"><code ref={code}><JsonCode text={json} /></code></pre>
          <div className="flex flex-wrap items-center justify-end gap-3">
            {copy && copy !== 'Copied' && <p className="text-xs text-slate-600" role="status">{copy}</p>}
            <button type="button" className="primary-button" autoFocus onClick={copyPayload}>
              {copy === 'Copied' ? <Check size={16} /> : <ClipboardCopy size={16} />}
              {copy === 'Copied' ? 'Copied' : 'Copy payload'}
            </button>
          </div>
        </div>
      </dialog>
    </section>
  )
}
