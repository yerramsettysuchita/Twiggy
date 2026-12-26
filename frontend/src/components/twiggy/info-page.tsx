/**
 * The frame of the small information pages linked from the footer (About, Developers, Evals, Roadmap, Privacy):
 * one readable column inside the shared page container, a title, a one-line lede, then sections.
 * Server components: plain text, no client JavaScript of their own.
 */
import { cn, PAGE } from "@/lib/utils"

export function InfoPage({ eyebrow, title, lede, children }: { eyebrow: string; title: string; lede: string; children: React.ReactNode }) {
  return (
    <article className={cn(PAGE, "pb-fib5 pt-fib4")}>
      <div className="max-w-[760px] space-y-fib4">
        <header className="space-y-fib2">
          <p className="type-eyebrow text-accent-700">{eyebrow}</p>
          <h1 className="type-title text-balance">{title}</h1>
          <p className="type-body text-ink-2">{lede}</p>
        </header>
        {children}
      </div>
    </article>
  )
}

export function InfoSection({ title, id, children, className }: { title: string; id?: string; children: React.ReactNode; className?: string }) {
  return (
    <section id={id} aria-labelledby={id ? `${id}-h` : undefined} className={cn("scroll-mt-28 space-y-fib2", className)}>
      <h2 id={id ? `${id}-h` : undefined} className="type-section">{title}</h2>
      <div className="space-y-fib2 type-body text-ink [&_li]:ml-5 [&_li]:list-disc [&_li]:pl-1 [&_ul]:space-y-1.5">{children}</div>
    </section>
  )
}

/** A small two-column table for facts and figures (tabular numerals). */
export function FactTable({ rows, head }: { rows: [string, React.ReactNode][]; head?: [string, string] }) {
  return (
    <div className="overflow-x-auto rounded-card bg-surface">
      <table className="num w-full text-left type-subhead">
        {head && (
          <thead><tr className="text-ink-2"><th scope="col" className="px-[16px] pb-1 pt-[13px] font-medium">{head[0]}</th><th scope="col" className="px-[16px] pb-1 pt-[13px] font-medium">{head[1]}</th></tr></thead>
        )}
        <tbody>
          {rows.map(([k, v]) => (
            <tr key={k} className="border-t border-hairline first:border-t-0">
              <th scope="row" className="px-[16px] py-2.5 font-medium">{k}</th>
              <td className="px-[16px] py-2.5 text-ink-2">{v}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function Code({ children }: { children: string }) {
  return <pre className="overflow-x-auto rounded-card bg-ink p-[16px] text-[13px] leading-relaxed text-white"><code>{children}</code></pre>
}
