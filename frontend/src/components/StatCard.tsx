export function StatCard({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return <article className="stat-card"><p>{label}</p><strong>{value}</strong>{hint && <small>{hint}</small>}</article>
}
