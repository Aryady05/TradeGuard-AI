const numbers = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 })
const dollars = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 2, minimumFractionDigits: 0 })

export const number = (value: number | null) => value === null ? '—' : numbers.format(value)
export const usd = (value: number | null) => value === null ? '—' : dollars.format(value)
export const inr = (value: number | null) => value === null ? '—' : '₹' + numbers.format(value)
export function compactInr(value: number | null) {
  if (value === null) return '—'
  if (Math.abs(value) >= 10_000_000) return inr(value / 10_000_000) + 'Cr'
  if (Math.abs(value) >= 100_000) return inr(value / 100_000) + 'L'
  return inr(value)
}
