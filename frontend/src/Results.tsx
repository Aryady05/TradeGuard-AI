import {
  AlertTriangle, ArrowLeft, ArrowRight, BadgeCheck, Banknote, CircleCheck, CircleHelp,
  Clock3, FileCheck2, IndianRupee, Info, Landmark, LockKeyhole, Scale, ShieldAlert,
} from 'lucide-react'
import { useState } from 'react'
import { compactInr, inr, number, usd } from './format'
import type { Audit, AuditCheck, AuditSession, Stage } from './services/types'
import { ExportActions, VoiceControls } from './AuditActions'

export function StatusBadge({ status }: { status: string }) {
  const normalized = status === 'WARN' ? 'WARNING' : status === 'SKIP' ? 'SKIPPED' : status
  const tone = status === 'PASS' ? 'good' :
    ['FAIL', 'PRE-LEO BLOCK'].includes(status) ? 'bad' : status === 'SKIP' ? 'neutral' : 'warn'
  const Icon = tone === 'good' ? CircleCheck : tone === 'bad' ? ShieldAlert : tone === 'warn' ? AlertTriangle : Info
  return <span className={`status-badge tone-${tone}`}><Icon size={13} /> {normalized}</span>
}

function Scoreboard({ audit }: { audit: Audit }) {
  const { metrics, reconciliation } = audit
  const isBlocked = audit.overall_status === 'PRE-LEO BLOCK'
  const potential = metrics.protected_rodtep_inr
  const impact = compactInr(potential)
  const synced = metrics.ebrc_sync_ready
  const status = audit.overall_status
  const total = reconciliation.total_shortfall_usd
  const scorecards = [
    {
      icon: IndianRupee, title: isBlocked ? 'Incentive at risk' : 'Eligible incentive',
      value: (potential && isBlocked ? '−' : '') + impact,
      detail: isBlocked ? 'Potential loss before customs clearance' : 'Estimated incentive after value caps',
      tone: isBlocked ? 'bad' : 'neutral',
    },
    {
      icon: LockKeyhole, title: 'e-BRC GST sync', value: synced ? 'SYNCED' : 'FROZEN',
      detail: synced ? 'GST invoice details match' : 'Resolve GST invoice fields before sync',
      tone: synced ? 'good' : 'bad',
    },
    {
      icon: Banknote, title: 'FEMA shortfall',
      value: reconciliation.has_swift_data ? usd(total) : 'No SWIFT',
      detail: !reconciliation.has_swift_data ? 'Post-shipment advice unavailable' :
        total && total > 0 ? 'Unreconciled before bank fee review' : 'SWIFT amounts reviewed',
      tone: reconciliation.requires_triage ? 'warn' : 'neutral',
    },
    {
      icon: FileCheck2, title: 'Filing status', value: status,
      detail: 'Status reported by the audit',
      tone: status === 'PASS' ? 'good' : isBlocked ? 'bad' : 'warn',
    },
  ]
  return (
    <div className="scoreboard" aria-live="polite">
      {scorecards.map(({ icon: Icon, title, value, detail, tone }, index) => (
        <div key={title} className="score-card" data-tour={index === 0 ? 'audit-kpis' : undefined}>
          <span className={`score-icon tone-${tone}`}><Icon size={17} /></span>
          <p className="mt-2.5 text-xs font-bold text-slate-600">{title}</p>
          <p className={`score-value score-${tone} ${index === 3 ? 'filing-value' : ''}`}>{value}</p>
          <p className="mt-1 text-xs leading-relaxed text-slate-600">{detail}</p>
        </div>
      ))}
    </div>
  )
}

function ShipmentSnapshot({ audit }: { audit: Audit }) {
  const summary = audit.extracted_summary
  return (
    <section className="panel p-5 sm:p-6" aria-labelledby="snapshot-title">
      <div className="flex items-center gap-3" data-tour="shipment-snapshot">
        <span className="section-icon"><FileCheck2 size={19} /></span>
        <h2 className="section-title" id="snapshot-title">Shipment snapshot</h2>
      </div>
      <dl className="snapshot-grid mt-5">
        <div><dt>Buyer</dt><dd>{audit.buyer_name ?? 'Unavailable'}</dd></div>
        <div><dt>Product</dt><dd>{audit.product_description ?? 'Unavailable'}</dd></div>
        <div><dt>ITC-HS code</dt><dd className="flex flex-wrap items-center gap-2">
          {summary.hs_code ?? '—'}{summary.suggested_hs_code && <>
            <ArrowRight size={15} aria-label="Suggested replacement" /><span className="suggested-code">{summary.suggested_hs_code}</span>
          </>}
        </dd></div>
        <div><dt>Quantity</dt><dd>{number(summary.quantity)} {summary.uqc}</dd></div>
        <div><dt>Net / gross weight</dt><dd>{number(summary.net_weight_kg)} / {number(summary.gross_weight_kg)} kg</dd></div>
        <div><dt>FOB value</dt><dd>{usd(audit.metrics.fob_value_usd)} <span className="text-xs font-medium text-slate-600">/ {inr(audit.metrics.fob_value_inr_cbic)}</span></dd></div>
      </dl>
    </section>
  )
}

function IncentiveCard({ audit }: { audit: Audit }) {
  const { metrics } = audit
  return (
    <section className="panel p-5 sm:p-6" aria-labelledby="cap-title">
      <div className="flex items-center gap-3"><span className="section-icon"><Scale size={19} /></span>
        <h2 className="section-title" id="cap-title">Incentive cap audit</h2></div>
      <dl className="mt-4 space-y-2.5 text-sm">
        <div className="flex justify-between gap-2"><dt className="text-slate-600">Uncapped estimate</dt><dd className="font-bold">{inr(metrics.raw_rodtep_inr)}</dd></div>
        <div className="flex justify-between gap-2"><dt className="text-slate-600">Capped incentive</dt><dd className="font-bold text-teal-800">{inr(metrics.protected_rodtep_inr)}</dd></div>
        <div className="flex justify-between gap-2 rounded-lg bg-amber-50 px-3 py-2 text-amber-950"><dt>Value-cap haircut</dt><dd className="font-bold">{inr(metrics.cap_haircut_inr)}</dd></div>
      </dl>
      <p className="mt-3 flex items-center gap-2 border-t border-slate-100 pt-3 text-xs text-slate-600">
        <LockKeyhole size={14} /> Reported e-BRC lock <strong className={metrics.ebrc_sync_ready ? 'text-teal-800' : 'text-red-700'}>{metrics.ebrc_sync_ready ? 'Synced' : 'Needs attention'}</strong>
      </p>
    </section>
  )
}

function FemaCountdown({ audit }: { audit: Audit }) {
  const { fema_days_elapsed: elapsed, fema_days_limit: limit } = audit.metrics
  const valid = elapsed !== null && limit !== null && limit > 0
  const remaining = valid ? limit - elapsed : 0
  const milestones = valid ? [...[180, 240].filter((milestone) => milestone < limit), limit] : []
  const authority = audit.checks.find((check) => check.id === 'FEMA_REALISATION')?.citation
  return (
    <section className="panel p-5 sm:p-6" aria-labelledby="fema-title">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-center gap-3"><span className="section-icon"><Clock3 size={19} /></span>
          <div><h2 className="section-title" id="fema-title">FEMA realisation countdown</h2>
            {authority && <p className="section-caption break-words">{authority}</p>}</div>
        </div>
        {valid && <span className={`status-badge ${remaining >= 0 ? 'tone-warn' : 'tone-bad'}`}>
          <Clock3 size={13} /> {remaining >= 0 ? `${remaining} days remaining` : `${-remaining} days overdue`}
        </span>}
      </div>
      {valid ? <div className="mt-4">
        <p className="mb-2 text-sm font-bold text-slate-800">{elapsed} of {limit} days elapsed</p>
        <div className="timeline">
          <progress className="progress-track" aria-labelledby="fema-title" aria-valuetext={`${elapsed} of ${limit} days elapsed`}
            value={Math.min(limit, elapsed)} max={limit} />
          <div className="timeline-marks" aria-hidden="true">
            <span className="timeline-start">0</span>
            {milestones.map((day) => (
              <span key={day} className={`timeline-mark ${day === limit ? 'at-end' : ''}`} style={{ left: `${(day / limit) * 100}%` }}>
                {day}<span className="hidden sm:inline">d</span>
              </span>
            ))}
          </div>
        </div>
      </div> : <p className="mt-4 text-sm text-slate-600">The audit needs an actual shipment date and SWIFT advice to show the timeline.</p>}
    </section>
  )
}

function CheckCard({ check }: { check: AuditCheck }) {
  return (
    <article className="check-card">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h3 className="text-[0.98rem] font-extrabold text-slate-900">{check.title}</h3>
        <StatusBadge status={check.status} />
      </div>
      <dl className="comparison-grid mt-3">
        <div><dt>Extracted value</dt><dd>{check.extracted_value}</dd></div>
        <div><dt>Expected benchmark</dt><dd>{check.expected_value}</dd></div>
      </dl>
      <p className="mt-3 text-sm leading-relaxed text-slate-700">{check.explanation}</p>
      {check.suggested_fix && <div className="fix-note">
        <BadgeCheck size={17} className="mt-0.5 shrink-0" />
        <p><strong>Suggested fix</strong><span className="mt-0.5 block">{check.suggested_fix}</span></p>
      </div>}
      <footer className="mt-3 flex flex-wrap items-start justify-between gap-x-3 gap-y-2 text-xs text-slate-600">
        <span className="flex min-w-0 items-start gap-1.5 break-words [overflow-wrap:anywhere]"><Landmark size={14} className="shrink-0" /> {check.citation}</span>
        {check.financial_impact_inr > 0 && <span className="font-bold">{inr(check.financial_impact_inr)} impact</span>}
      </footer>
    </article>
  )
}

function DisputeTriage({ audit }: { audit: Audit }) {
  const { reconciliation } = audit
  const [selected, setSelected] = useState('')
  if (!reconciliation.has_swift_data ||
    (!reconciliation.requires_triage && (reconciliation.total_shortfall_usd ?? 0) <= 50)) return null

  const options = [
    { value: 'chargeback', label: 'Buyer Quality / Commercial Chargeback', note: 'Review the buyer deduction and supporting evidence.' },
    { value: 'closure', label: 'Eligible for RBI ₹10-Lakh Self-Declaration Closure',
      note: reconciliation.eligible_for_10_lakh_self_declaration ? 'Prepare the declaration for your authorised dealer.' : 'The audit did not establish eligibility.' },
    { value: 'unresolved', label: 'Unresolved FEMA Shortfall', note: 'Investigate the residual amount with your authorised dealer.' },
  ]
  return (
    <section className="panel p-5 sm:p-6" aria-labelledby="triage-title">
      <div className="flex items-start gap-3"><span className="section-icon"><CircleHelp size={19} /></span>
        <div><h2 id="triage-title" className="section-title">Dispute triage</h2>
          <p className="section-caption">{usd(reconciliation.total_shortfall_usd)} shortfall · {usd(reconciliation.bank_fee_absorbed_usd)} fees · {usd(reconciliation.unexplained_shortfall_usd)} residual</p>
        </div>
      </div>
      <fieldset className="triage-options mt-4">
        <legend className="sr-only">Classify shortfall</legend>
        {options.map((option) => (
          <label key={option.value} className="triage-option">
            <input type="radio" name="triage" value={option.value} checked={selected === option.value}
              onChange={() => setSelected(option.value)}
              disabled={option.value === 'closure' && !reconciliation.eligible_for_10_lakh_self_declaration} />
            <span className="text-xs font-bold leading-relaxed">{option.label}</span>
          </label>
        ))}
      </fieldset>
      {selected && <p role="status" className="mt-3 text-xs text-slate-600">{options.find((option) => option.value === selected)?.note} Classification recorded for this view.</p>}
    </section>
  )
}

export default function Results({ session, onBack }: { session: AuditSession; onBack: () => void }) {
  const { audit, source, offline } = session
  const [stage, setStage] = useState<Stage | 'ALL'>('ALL')
  const checks = stage === 'ALL' ? audit.checks : audit.checks.filter((check) => check.stage === stage)
  return (
    <div className="space-y-5">
      <button type="button" className="back-link" onClick={onBack}><ArrowLeft size={16} /> Back</button>
      {source !== 'live' && <div className="notice" role="status"><Info size={17} className="shrink-0" />
        {offline ? 'API unavailable. Showing the offline textile sample. Uploaded documents were not audited.' :
          source === 'mock' ? 'Mock mode. This report uses the built-in textile sample.' : 'Sample textile shipment. Figures and exports are for demonstration.'}
      </div>}
      <section className="results-hero">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <p className="hero-kicker"><FileCheck2 size={15} /> SHIPMENT AUDIT <span className="audit-reference">{audit.shipment_id}</span></p>
            <h1 id="page-heading" tabIndex={-1} className="mt-3 break-words text-3xl font-extrabold tracking-tight sm:text-4xl">Audit results</h1>
            <p className="mt-2 text-sm text-slate-300">{audit.exporter_name ?? 'Exporter unavailable'}{audit.buyer_name && ` · ${audit.buyer_name}`}</p>
          </div>
          <VoiceControls audit={audit} />
        </div>
        <Scoreboard audit={audit} />
      </section>
      <div className="result-grid"><ShipmentSnapshot audit={audit} /><IncentiveCard audit={audit} /></div>
      <FemaCountdown audit={audit} />
      <DisputeTriage audit={audit} />
      <section className="panel p-5 sm:p-6" aria-labelledby="checks-title">
        <header className="flex flex-wrap items-center justify-between gap-3" data-tour="compliance-checks">
          <div>
            <h2 id="checks-title" className="section-title">Compliance checks</h2>
            <p className="section-caption">{audit.checks.length} checks across filing and payment reconciliation</p>
          </div>
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter check stage">
            {([['ALL', 'All checks'], ['PRE_LEO', 'Pre-LEO'], ['POST_SHIPMENT', 'Post-shipment']] as const)
              .map(([value, label]) => <button className="filter-chip" type="button" key={value}
                aria-pressed={value === stage} onClick={() => setStage(value)}>{label}</button>)}
          </div>
        </header>
        <div className="check-grid mt-4">{checks.map((check) => <CheckCard key={check.id} check={check} />)}</div>
        {checks.length === 0 && <p className="mt-4 text-sm text-slate-600">No checks in this stage.</p>}
      </section>
      <ExportActions session={session} />
    </div>
  )
}
