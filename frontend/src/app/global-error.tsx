"use client"
/**
 * The last resort, shown when the root layout itself fails: it replaces <html>, so it carries its own minimal
 * styles (the same tokens as globals.css) and needs nothing else to load.
 */
export default function GlobalError({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <html lang="en">
      <body style={{ margin: 0, minHeight: "100dvh", display: "grid", placeItems: "center", background: "#FBF6EC", color: "#2B2118",
                     fontFamily: '-apple-system, BlinkMacSystemFont, "Inter Display", Inter, system-ui, sans-serif' }}>
        <main style={{ maxWidth: 440, margin: 21, padding: "34px 34px", background: "#fff", borderRadius: 28, textAlign: "center",
                       boxShadow: "0 1px 2px rgba(0,0,0,.04), 0 12px 32px rgba(0,0,0,.06)" }}>
          <p style={{ margin: "0 0 13px", color: "#C4420E", fontWeight: 700, fontSize: 20 }}>Twiggy</p>
          <h1 style={{ margin: "0 0 13px", fontSize: 28, letterSpacing: "-0.02em" }}>Something went wrong</h1>
          <p style={{ margin: "0 0 21px", color: "#6A5A49", lineHeight: 1.45 }}>
            Twiggy could not start. Your cart and orders are kept on the server, so nothing was changed or placed.
          </p>
          <button onClick={reset} style={{ minHeight: 48, padding: "0 28px", border: 0, borderRadius: 9999, background: "#C4420E",
                                           color: "#fff", font: "inherit", fontWeight: 600, cursor: "pointer" }}>
            Try again
          </button>
        </main>
      </body>
    </html>
  )
}
