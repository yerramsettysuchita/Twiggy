import { ImageResponse } from "next/og"
import { OG_INK, OG_INK_2, OG_SIZE, ogFonts, OgLogo, photoDataUri } from "@/lib/og"

export const alt = "Twiggy: food that fits your diet and allergies, with an honest bill"
export const size = OG_SIZE
export const contentType = "image/png"

// three vegetarian dishes from the local photo library (Pixabay, credited in CREDITS.md)
const PHOTOS = [
  "/food/dish/paneer-butter-masala/pixabay-8991043.jpg",
  "/food/dish/masala-dosa/pixabay-1768906.jpg",
  "/food/dish/pani-puri/pixabay-5894482.jpg",
]

export default async function Image() {
  const [fonts, photos] = await Promise.all([
    ogFonts(),
    Promise.all(PHOTOS.map((p) => photoDataUri(p))),
  ])
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", background: "#FBF6EC", fontFamily: "Inter Display" }}>
        <div style={{ display: "flex", flexDirection: "column", justifyContent: "space-between", width: 640, padding: "64px 0 64px 72px" }}>
          <OgLogo height={64} />
          <div style={{ display: "flex", flexDirection: "column" }}>
            <div style={{ fontSize: 76, fontWeight: 700, color: OG_INK, lineHeight: 1.02, letterSpacing: -2.4 }}>Safe food.</div>
            <div style={{ fontSize: 76, fontWeight: 700, color: OG_INK, lineHeight: 1.02, letterSpacing: -2.4 }}>Honest bill.</div>
            <div style={{ marginTop: 28, fontSize: 28, fontWeight: 600, color: OG_INK_2, lineHeight: 1.3, maxWidth: 520 }}>
              Every dish checked against your diet and allergies. Food, delivery and GST. Nothing else.
            </div>
          </div>
          <div style={{ display: "flex", alignItems: "center", fontSize: 22, fontWeight: 600, color: "#0F7B3A" }}>
            <div style={{ width: 12, height: 12, borderRadius: 6, background: "#0F7B3A", marginRight: 10 }} />
            Genie orders only after your yes
          </div>
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 16, padding: "40px 40px 40px 0", flex: 1 }}>
          {photos[0] && (
            // eslint-disable-next-line @next/next/no-img-element -- rendered by next/og
            <img src={photos[0]} alt="" style={{ width: 520, height: 330, objectFit: "cover", borderRadius: 28 }} />
          )}
          <div style={{ display: "flex", gap: 16 }}>
            {photos.slice(1).map((p, i) => p && (
              // eslint-disable-next-line @next/next/no-img-element -- rendered by next/og
              <img key={i} src={p} alt="" style={{ width: 252, height: 188, objectFit: "cover", borderRadius: 24 }} />
            ))}
          </div>
        </div>
      </div>
    ),
    { ...size, fonts },
  )
}
