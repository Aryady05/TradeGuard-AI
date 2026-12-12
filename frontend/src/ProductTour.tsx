import { ArrowLeft, ArrowRight, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import type { KeyboardEvent, RefObject } from 'react'
import { createPortal } from 'react-dom'

export type TourView = 'workspace' | 'results' | 'repository'

type Step = { target: string; title: string; description: string }
type Spotlight = { top: number; left: number; right: number; bottom: number }

const steps: Record<TourView, Step[]> = {
  workspace: [
    { target: 'sample-shipment', title: 'Try a sample shipment', description: 'This button runs the built-in textile example. The tour will not press it or create an audit.' },
    { target: 'document-uploads', title: 'Add shipment documents', description: 'Attach a purchase order, commercial invoice, packing list, and draft shipping bill. SWIFT advice is optional.' },
    { target: 'optional-swift', title: 'Add payment advice later', description: 'A SWIFT MT-103 advice lets the audit reconcile bank fees and payment shortfalls.' },
    { target: 'run-audit', title: 'Run the audit', description: 'When your files are ready, this button starts extraction and compliance checks. The tour only points to it.' },
  ],
  results: [
    { target: 'audit-kpis', title: 'Read the audit outcome', description: 'These cards show the actual incentive estimate, e-BRC sync state, payment shortfall, and filing status.' },
    { target: 'shipment-snapshot', title: 'Check extracted details', description: 'Confirm the buyer, product, HS code, quantity, weights, and FOB values against the source documents.' },
    { target: 'compliance-checks', title: 'Review every check', description: 'Each check shows the extracted value, expected value, reason, citation, and suggested correction.' },
    { target: 'export-actions', title: 'Use reviewed outputs', description: 'Download generated documents or inspect the XportPRO payload after reviewing the audit findings.' },
  ],
  repository: [
    { target: 'repository-search', title: 'Find an audit', description: 'Search past reports by shipment ID, buyer, product, or HS code.' },
    { target: 'repository-status', title: 'Filter by outcome', description: 'Narrow the list to passed audits, pre-LEO blocks, or records requiring action.' },
    { target: 'repository-records', title: 'Reopen a report', description: 'Select a record to inspect its saved audit. The tour will not open or change any record.' },
  ],
}

const padding = 6
const gutter = 12

function locate(element: Element): Spotlight {
  const rect = element.getBoundingClientRect()
  return {
    top: Math.max(0, rect.top - padding),
    left: Math.max(0, rect.left - padding),
    right: Math.min(window.innerWidth, rect.right + padding),
    bottom: Math.min(window.innerHeight, rect.bottom + padding),
  }
}

export default function ProductTour({ view, onClose, returnFocus }: {
  view: TourView; onClose: () => void; returnFocus: RefObject<HTMLButtonElement | null>
}) {
  const [index, setIndex] = useState(0)
  const [spot, setSpot] = useState<Spotlight | null>(null)
  const [cardHeight, setCardHeight] = useState(210)
  const dialog = useRef<HTMLDivElement>(null)
  const current = steps[view][index]

  const close = useCallback(() => {
    onClose()
    requestAnimationFrame(() => returnFocus.current?.focus())
  }, [onClose, returnFocus])

  useEffect(() => {
    const target = document.querySelector(`[data-tour="${current.target}"]`)
    if (!target) {
      if (index < steps[view].length - 1) setIndex(index + 1)
      else close()
      return
    }
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    target.scrollIntoView({ block: 'center', inline: 'nearest', behavior: reduced ? 'instant' : 'smooth' })
    let frame = 0
    const update = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => setSpot(locate(target)))
    }
    update()
    const observer = new ResizeObserver(update)
    observer.observe(target)
    window.addEventListener('resize', update)
    window.addEventListener('scroll', update, true)
    const settle = window.setTimeout(update, reduced ? 0 : 350)
    return () => {
      cancelAnimationFrame(frame)
      window.clearTimeout(settle)
      observer.disconnect()
      window.removeEventListener('resize', update)
      window.removeEventListener('scroll', update, true)
    }
  }, [current.target, index, close, view])

  useEffect(() => { dialog.current?.focus() }, [index, spot === null])

  useEffect(() => {
    const card = dialog.current
    if (!card) return
    const observer = new ResizeObserver(() => setCardHeight(card.offsetHeight))
    observer.observe(card)
    return () => observer.disconnect()
  }, [])

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') {
      event.preventDefault()
      close()
    }
    if (event.key !== 'Tab') return
    const buttons = Array.from(dialog.current?.querySelectorAll<HTMLButtonElement>('button:not(:disabled)') ?? [])
    if (!buttons.length) return
    const first = buttons[0]
    const last = buttons[buttons.length - 1]
    if (event.shiftKey && (document.activeElement === first || document.activeElement === dialog.current)) {
      event.preventDefault()
      last.focus()
    } else if (!event.shiftKey && (document.activeElement === last || document.activeElement === dialog.current)) {
      event.preventDefault()
      first.focus()
    }
  }

  const cardWidth = Math.min(330, window.innerWidth - gutter * 2)
  const below = spot ? window.innerHeight - spot.bottom >= cardHeight + gutter * 2 : true
  const top = spot ? Math.max(gutter, Math.min(window.innerHeight - cardHeight - gutter,
    below ? spot.bottom + gutter : spot.top - cardHeight - gutter)) : gutter
  const left = spot ? Math.max(gutter, Math.min(window.innerWidth - cardWidth - gutter,
    spot.left + (spot.right - spot.left - cardWidth) / 2)) : gutter

  return createPortal(
    <div className="tour-root" onKeyDown={onKeyDown}>
      {spot && <>
        <div className="tour-shade" style={{ inset: `0 0 ${window.innerHeight - spot.top}px 0` }} />
        <div className="tour-shade" style={{ top: spot.bottom, left: 0, right: 0, bottom: 0 }} />
        <div className="tour-shade" style={{ top: spot.top, left: 0, width: spot.left, height: spot.bottom - spot.top }} />
        <div className="tour-shade" style={{ top: spot.top, left: spot.right, right: 0, height: spot.bottom - spot.top }} />
        <div className="tour-spotlight" style={{ top: spot.top, left: spot.left, width: spot.right - spot.left, height: spot.bottom - spot.top }} />
      </>}
      {!spot && <div className="tour-shade" style={{ inset: 0 }} />}
      <div ref={dialog} className="tour-card" role="dialog" aria-modal="true" aria-labelledby="tour-title"
        aria-describedby="tour-description" tabIndex={-1} style={{ top, left, width: cardWidth }}>
        <div className="tour-card-heading">
          <span className="tour-progress">{index + 1} of {steps[view].length}</span>
          <button type="button" className="tour-close" aria-label="Close tour" onClick={close}><X size={18} /></button>
        </div>
        <h2 id="tour-title" className="tour-title">{current.title}</h2>
        <p id="tour-description" className="tour-description">{current.description}</p>
        <div className="tour-actions">
          <button type="button" className="tour-skip" onClick={close}>Skip tour</button>
          <div className="tour-steps">
            <button type="button" className="tour-back" disabled={index === 0} onClick={() => setIndex(index - 1)}><ArrowLeft size={15} /> Back</button>
            <button type="button" className="tour-next" onClick={() => index === steps[view].length - 1 ? close() : setIndex(index + 1)}>
              {index === steps[view].length - 1 ? 'Done' : 'Next'} {index < steps[view].length - 1 && <ArrowRight size={15} />}
            </button>
          </div>
        </div>
      </div>
    </div>, document.body,
  )
}
