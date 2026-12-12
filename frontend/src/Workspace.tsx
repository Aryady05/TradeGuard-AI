import {
  ArrowDownToLine, ArrowRight, Banknote, Check, ClipboardCheck, FileCheck2, FilePenLine,
  FileSpreadsheet, FileText, Fingerprint, Layers3, LoaderCircle, Package, ScanLine, ShieldCheck,
  Sparkles, Upload, X,
} from 'lucide-react'
import { useId, useRef, useState } from 'react'
import type { UploadKey, Uploads } from './services/types'

const slots = [
  { key: 'purchase_order', title: 'Buyer Purchase Order', formats: ['pdf', 'xlsx', 'csv', 'eml', 'txt'], icon: FileSpreadsheet },
  { key: 'commercial_invoice', title: 'Commercial Invoice', formats: ['pdf', 'xlsx'], icon: FileText },
  { key: 'packing_list', title: 'Packing List', formats: ['pdf', 'xlsx'], icon: Package },
  { key: 'shipping_bill', title: 'Draft Shipping Bill / Shipping Instructions', formats: ['pdf', 'txt'], icon: FilePenLine },
  { key: 'swift_advice', title: 'Bank SWIFT MT-103 / IRM Advice', formats: ['pdf'], icon: Banknote, optional: true },
] as const

const coverage = [
  { icon: Layers3, title: 'Cross-document parity', detail: 'Quantity, unit price, FOB, and shipment weights.' },
  { icon: ShieldCheck, title: 'RoDTEP & RoSCTL', detail: 'Check tariff codes, scheme flags, and incentive caps.' },
  { icon: Fingerprint, title: 'GST & e-BRC sync', detail: 'Match invoice details across your shipment documents.' },
  { icon: Banknote, title: 'FX & FEMA realisation', detail: 'Review CBIC rates, bank fees, and payment shortfalls.' },
]

function UploadSlot({ slot, file, onFile }: {
  slot: typeof slots[number]; file?: File; onFile: (file?: File) => void;
}) {
  const id = useId()
  const input = useRef<HTMLInputElement>(null)
  const [error, setError] = useState('')
  const [dragging, setDragging] = useState(false)
  const optional = 'optional' in slot
  const Icon = slot.icon

  function choose(files: FileList | null) {
    const candidate = files?.[0]
    if (!candidate) return
    const ext = candidate.name.split('.').at(-1)?.toLowerCase()
    const formats: readonly string[] = slot.formats
    if (files.length > 1 || !ext || !formats.includes(ext)) {
      setError(`Choose one ${formats.map((format) => format.toUpperCase()).join(', ')} file.`)
    } else if (candidate.size === 0 || candidate.size > 12 * 1024 * 1024) {
      setError('Choose a non-empty file up to 12 MB.')
    } else {
      if (input.current) input.current.files = files
      onFile(candidate)
      setError('')
      return
    }
    if (input.current) input.current.value = ''
    onFile()
  }

  return (
    <div data-tour={slot.key === 'swift_advice' ? 'optional-swift' : undefined}
      className={`upload-slot ${file ? 'is-filled' : ''} ${dragging ? 'is-dragging' : ''}`}
      onDragOver={(event) => { event.preventDefault(); setDragging(true) }}
      onDragLeave={(event) => {
        if (!(event.relatedTarget instanceof Node) || !event.currentTarget.contains(event.relatedTarget)) {
          setDragging(false)
        }
      }}
      onDrop={(event) => {
        event.preventDefault()
        setDragging(false)
        choose(event.dataTransfer.files)
      }}>
      <label className="upload-target" htmlFor={id}>
        <span className="file-icon"><Icon size={19} /></span>
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm font-bold text-slate-800">
            {slot.title}{optional && <span className="tiny-tag">Optional</span>}
          </span>
          <span id={id + '-help'} className="mt-1 block truncate text-xs text-slate-500"
            title={file?.name}>
            {file ? file.name : slot.formats.map((format) => format.toUpperCase()).join(' · ')}
          </span>
          {error && <span id={id + '-error'} className="mt-1 block text-xs text-red-700" role="alert">{error}</span>}
        </span>
        {file ? <Check size={18} className="shrink-0 text-teal-700" /> :
          <span className="upload-affordance"><Upload size={15} /><span>Choose file</span></span>}
      </label>
      <input className="sr-only" id={id} ref={input} type="file" name={slot.key}
        accept={slot.formats.map((format) => '.' + format).join(',')}
        required={!optional && !file}
        aria-invalid={error ? true : undefined}
        aria-describedby={id + '-help' + (error ? ' ' + id + '-error' : '')}
        onChange={(event) => choose(event.currentTarget.files)} />
      {file && <button type="button" className="icon-button mr-2" aria-label={`Remove ${slot.title}`} onClick={() => {
        if (input.current) input.current.value = ''
        setError('')
        onFile()
      }}><X size={17} /></button>}
    </div>
  )
}

export default function Workspace({ uploads, onChange, onRun, busy, error }: {
  uploads: Uploads; onChange: (key: UploadKey, file?: File) => void;
  onRun: (sample: boolean) => void; busy: 'sample' | 'audit' | null; error: string;
}) {
  const count = slots.filter((slot) => !('optional' in slot) && uploads[slot.key]).length
  return (
    <div className="space-y-6">
      <section className="workspace-hero">
        <div className="relative z-10 max-w-2xl">
          <div className="hero-kicker"><ScanLine size={15} /> PRE-LEO &amp; POST-SHIPMENT</div>
          <h1 id="page-heading" tabIndex={-1} className="hero-heading">Export audit workspace</h1>
          <p className="hero-description">Verify shipment documents, catch discrepancies before customs, and protect export incentives.</p>
          <button type="button" className="sample-button" data-tour="sample-shipment" disabled={!!busy} onClick={() => onRun(true)}>
            {busy === 'sample' ? <LoaderCircle size={17} className="spin" /> : <Sparkles size={17} />}
            {busy === 'sample' ? 'Loading sample shipment…' : 'Load Sample Multi-Format Textile Shipment'}
            {busy !== 'sample' && <ArrowRight size={16} className="ml-1" />}
          </button>
        </div>
        <div className="hero-art" aria-hidden="true">
          <div className="hero-orbit orbit-outer" /><div className="hero-orbit orbit-inner" />
          <div className="art-file art-left"><FileSpreadsheet size={23} /></div>
          <div className="art-file art-right"><FileCheck2 size={22} /></div>
          <div className="art-shield"><ShieldCheck size={55} strokeWidth={1.45} /></div>
          <div className="art-file art-bottom"><ArrowDownToLine size={18} /></div>
        </div>
      </section>

      {error && <p className="notice error-notice" role="alert">{error}</p>}
      <div className="workspace-grid">
        <section className="panel overflow-hidden">
          <header className="panel-header" data-tour="document-uploads">
            <div className="flex items-start gap-3">
              <span className="section-icon"><Upload size={19} /></span>
              <div>
                <h2 id="upload-heading" className="section-title">Shipment documents</h2>
                <p className="section-caption">Add your documents or drag them into the slots below.</p>
              </div>
            </div>
            <span className="tiny-tag hidden self-start sm:inline-flex">{count}/4 required</span>
          </header>
          <form aria-labelledby="upload-heading" method="post" encType="multipart/form-data"
            onSubmit={(event) => { event.preventDefault(); onRun(false) }}>
            <fieldset disabled={!!busy} className="space-y-2.5 px-4 pb-4 sm:px-6">
              <legend className="sr-only">Shipment document uploads</legend>
              {slots.map((slot) => (
                <UploadSlot key={slot.key} slot={slot} file={uploads[slot.key]} onFile={(file) => onChange(slot.key, file)} />
              ))}
            </fieldset>
            <div className="upload-footer">
              <span className="flex items-center gap-1.5 text-xs text-slate-500"><FileText size={15} /> Up to 12 MB per file</span>
              <button className="primary-button" type="submit" data-tour="run-audit" disabled={!!busy}>
                {busy === 'audit' ? <LoaderCircle size={18} className="spin" /> : <ScanLine size={18} />}
                {busy === 'audit' ? 'Running compliance audit…' : 'Run AI Documentation & Compliance Audit'}
              </button>
            </div>
          </form>
        </section>

        <aside className="space-y-4">
          <section className="panel p-5 sm:p-6">
            <div className="flex items-center gap-3">
              <span className="section-icon"><ClipboardCheck size={20} /></span>
              <h2 className="section-title">Audit coverage</h2>
            </div>
            <ul className="mt-4 divide-y divide-slate-100">
              {coverage.map(({ icon: Icon, title, detail }) => (
                <li key={title} className="flex items-start gap-3 py-3.5 last:pb-0">
                  <Icon size={18} className="mt-0.5 shrink-0 text-teal-700" />
                  <div>
                    <p className="text-sm font-bold text-slate-800">{title}</p>
                    <p className="mt-0.5 text-[0.82rem] leading-relaxed text-slate-600">{detail}</p>
                  </div>
                </li>
              ))}
            </ul>
          </section>
          <section className="readiness-panel" aria-labelledby="readiness-title">
            <div className="flex items-center justify-between gap-3">
              <h2 id="readiness-title" className="text-sm font-bold text-slate-800">Upload progress</h2>
              <span className="font-mono text-xs font-bold text-teal-800">{count} / 4</span>
            </div>
            <progress className="progress-track mt-3" value={count} max={4} aria-labelledby="readiness-title" />
            <p className="mt-2 text-xs leading-relaxed text-slate-600" aria-live="polite">
              {count === 4 ? 'Required documents attached.' : `${4 - count} required document${count === 3 ? '' : 's'} to attach.`}
            </p>
          </section>
        </aside>
      </div>
    </div>
  )
}
