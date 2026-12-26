/**
 * Onboarding illustrations, drawn for Twiggy (original, no external asset): one style for all three steps.
 * Comic identity (the comic identity notes): a turmeric-tinted disc ringed by a dotted kolam line, ink outlines at 2.5 px
 * with round caps, flat fills from the palette (brass, steel, banana leaf, chilli), one small turmeric star.
 * Decorative: the step heading says the same thing in words.
 */
const INK = "#2B2118"
const S = { stroke: INK, strokeWidth: 2.5, strokeLinecap: "round" as const, strokeLinejoin: "round" as const }

function Frame({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <svg viewBox="0 0 200 160" className={className} aria-hidden focusable="false">
      <circle cx="100" cy="84" r="68" fill="#FBEBCB" />
      <circle cx="100" cy="84" r="74" fill="none" stroke="#3E7A2C" strokeOpacity=".45" strokeWidth="1.4" strokeDasharray="1.5 7" strokeLinecap="round" />
      <path d="M154 30l3 7 7 3-7 3-3 7-3-7-7-3 7-3z" fill="#E3A21A" />
      {children}
    </svg>
  )
}

/** Diet: a steel bowl of dal with a sprig of leaves and rising steam. */
export function DietArt({ className }: { className?: string }) {
  return (
    <Frame className={className}>
      <path d="M86 44c-4 6 4 9 0 15M100 40c-4 6 4 9 0 15M114 44c-4 6 4 9 0 15" fill="none" {...S} stroke="#6A5A49" strokeWidth={2} />
      <path d="M48 84h104c0 26-22 44-52 44S48 110 48 84z" fill="#CDD0D3" {...S} />
      <ellipse cx="100" cy="84" rx="52" ry="10" fill="#D8962A" {...S} />
      <circle cx="84" cy="83" r="2" fill="#8A2B0A" /><circle cx="110" cy="86" r="2" fill="#3F6B1F" /><circle cx="98" cy="81" r="1.6" fill="#8A2B0A" />
      <path d="M128 78c10-18 24-22 30-20-2 8-12 20-30 20z" fill="#3E7A2C" {...S} />
      <path d="M128 78c6-6 14-11 22-14" fill="none" {...S} strokeWidth={2} />
      <path d="M70 136h60" {...S} stroke="#E8DDCB" />
    </Frame>
  )
}

/** Allergies: a shield with a tick, a peanut and a wheat ear set aside. */
export function AllergyArt({ className }: { className?: string }) {
  return (
    <Frame className={className}>
      <path d="M100 34l38 14v28c0 26-17 44-38 52-21-8-38-26-38-52V48z" fill="#FFFDF8" {...S} />
      <path d="M84 82l11 11 22-24" fill="none" {...S} stroke="#3E7A2C" strokeWidth={4} />
      <g transform="translate(30 98) rotate(-20)">
        <path d="M10 0c8 0 12 6 10 12-1 3 1 6 0 10-2 7-16 7-19 0-1-4 1-7 0-10C-1 6 3 0 10 0z" fill="#E2B65C" {...S} />
        <path d="M6 9h8M5 18h10" {...S} strokeWidth={1.5} />
      </g>
      <g transform="translate(150 92) rotate(18)">
        <path d="M6 44V0" {...S} />
        {[6, 15, 24].map((y) => (
          <g key={y}>
            <ellipse cx="1" cy={y} rx="4" ry="6" transform={`rotate(-25 1 ${y})`} fill="#E2B65C" {...S} strokeWidth={2} />
            <ellipse cx="11" cy={y} rx="4" ry="6" transform={`rotate(25 11 ${y})`} fill="#E2B65C" {...S} strokeWidth={2} />
          </g>
        ))}
      </g>
    </Frame>
  )
}

/** City: a map pin over a small skyline of arches and a dome. */
export function CityArt({ className }: { className?: string }) {
  return (
    <Frame className={className}>
      <path d="M40 128h120" {...S} />
      <path d="M50 128V96h22v32M58 128v-12a3 3 0 016 0v12" fill="#CDD0D3" {...S} />
      <path d="M128 128V90h24v38M136 128v-14a4 4 0 018 0v14" fill="#CDD0D3" {...S} />
      <path d="M80 128v-28h40v28" fill="#F3EADB" {...S} />
      <path d="M86 100c0-14 28-14 28 0" fill="#E3A21A" {...S} />
      <path d="M100 84v-4" {...S} />
      <path d="M100 26c-15 0-26 11-26 25 0 19 26 41 26 41s26-22 26-41c0-14-11-25-26-25z" fill="#C4420E" {...S} />
      <circle cx="100" cy="51" r="9" fill="#FFFDF8" {...S} />
    </Frame>
  )
}
