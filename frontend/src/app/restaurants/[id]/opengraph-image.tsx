import { ImageResponse } from "next/og"
import data from "@/lib/og-restaurants.json"
import { OG_INK, OG_INK_2, OG_ORANGE, OG_SIZE, ogFonts, OgLogo, photoDataUri } from "@/lib/og"

type Og = { name: string; cuisine: string; city: string; rating: number; dish: { name: string; photo: string; signature: boolean } | null }
const RESTAURANTS = data as Record<string, Og>

export const alt = "A restaurant on Twiggy"
export const size = OG_SIZE
export const contentType = "image/png"


export default async function Image({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params
  const r = RESTAURANTS[id]
  const [fonts, photo] = await Promise.all([
    ogFonts(),
    r?.dish ? photoDataUri(r.dish.photo) : Promise.resolve(null),
  ])
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", background: "#FBF6EC", fontFamily: "Inter Display" }}>
        <div style={{ display: "flex", flexDirection: "column", justifyContent: "space-between", width: 600, padding: "64px 40px 64px 72px" }}>
          <OgLogo height={56} />
          <div style={{ display: "flex", flexDirection: "column" }}>
            <div style={{ fontSize: 22, fontWeight: 700, color: OG_ORANGE, letterSpacing: 2, textTransform: "uppercase" }}>
              {r ? `${r.cuisine} · ${r.city}` : "Twiggy"}
            </div>
            <div style={{ marginTop: 14, fontSize: 68, fontWeight: 700, color: OG_INK, lineHeight: 1.04, letterSpacing: -2 }}>
              {r?.name ?? "Restaurant"}
            </div>
            {r && (
              <div style={{ display: "flex", alignItems: "center", marginTop: 22, fontSize: 30, fontWeight: 600, color: OG_INK }}>
                <svg width="28" height="28" viewBox="0 0 24 24" style={{ marginRight: 10 }}>
                  <path fill={OG_ORANGE} d="M12 2l2.9 6.3 6.9.7-5.2 4.6 1.5 6.8L12 17l-6.1 3.4 1.5-6.8L2.2 9l6.9-.7z" />
                </svg>
                {r.rating.toFixed(1)}
              </div>
            )}
          </div>
          <div style={{ fontSize: 24, fontWeight: 600, color: OG_INK_2, lineHeight: 1.35 }}>
            Every dish checked against your diet and allergies. Honest bill.
          </div>
        </div>
        <div style={{ display: "flex", flexDirection: "column", justifyContent: "center", padding: "40px 40px 40px 0", flex: 1 }}>
          {photo ? (
            <div style={{ display: "flex", flexDirection: "column" }}>
              {/* eslint-disable-next-line @next/next/no-img-element -- rendered by next/og */}
              <img src={photo} alt="" style={{ width: 560, height: 500, objectFit: "cover", borderRadius: 32 }} />
              <div style={{ marginTop: 14, fontSize: 20, fontWeight: 600, color: OG_INK_2 }}>{`${r?.dish?.signature ? "Known for" : "Pictured:"} ${r?.dish?.name ?? ""}`}</div>
            </div>
          ) : (
            <div style={{ width: 560, height: 500, borderRadius: 32, background: "#F6EFE2" }} />
          )}
        </div>
      </div>
    ),
    { ...size, fonts },
  )
}
