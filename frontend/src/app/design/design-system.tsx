"use client"
/**
 * /design: the living reference for Twiggy v2. Every token and every component state is rendered here from the
 * real components (not pictures), so this page is also a visual regression target for the screenshots.
 */
import { useState } from "react"
import Link from "next/link"
import { ArrowRight, Heart, Leaf, MapPin, Search, ShoppingBag, SlidersHorizontal, Sparkles } from "lucide-react"
import { AppIcon, BrandSymbol, Wordmark } from "@/components/brand/logo"
import { Button, IconButton } from "@/components/ds/button"
import { Card, CardBody } from "@/components/ds/card"
import { Chip } from "@/components/ds/chip"
import { EmptyState } from "@/components/ds/empty-state"
import { Price, Rating, SafetyLine, VegMark } from "@/components/ds/food"
import { Pill } from "@/components/ds/pill"
import { Sheet, SheetContent, SheetTrigger } from "@/components/ds/sheet"
import { Skeleton, SkeletonCard, SkeletonText } from "@/components/ds/skeleton"
import { Stepper } from "@/components/ds/stepper"
import { Tab, TabList, TabPanel, Tabs } from "@/components/ds/tabs"
import { useToast } from "@/components/ds/toast"
import { cn } from "@/lib/utils"
import type { DishView, RestaurantCard as R } from "@/lib/api/client"
import { CartBarView } from "@/components/twiggy/app-shell"
import { DishCard } from "@/components/twiggy/dish-card"
import { RestaurantCard } from "@/components/twiggy/restaurant-card"
import samples from "./phase3-samples.json"

const SECTIONS = [
  ["brand", "Brand"], ["colour", "Colour"], ["type", "Type"], ["space", "Spacing"], ["shape", "Shape and depth"],
  ["motion", "Motion"], ["buttons", "Buttons"], ["pills", "Pills and chips"], ["cards", "Cards"], ["food", "Food atoms"],
  ["stepper", "Stepper"], ["commerce", "Commerce"], ["tabs", "Tabs"], ["sheet", "Sheet"], ["toast", "Toast"], ["loading", "Skeletons"], ["empty", "Empty states"],
] as const

// WCAG 2 contrast, computed here so the page proves its own colours
function luminance(hex: string) {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
}
const contrast = (a: string, b: string) => {
  const [x, y] = [luminance(a), luminance(b)].sort((m, n) => n - m)
  return (x + 0.05) / (y + 0.05)
}

// the comic identity palette (the comic identity notes, tokens in globals.css); contrast below is measured live
const COLOURS: { name: string; hex: string; use: string; text?: boolean }[] = [
  { name: "Paper", hex: "#FBF6EC", use: "Page background: light warm paper" },
  { name: "Curd white", hex: "#FFFDF8", use: "Cards, sheets, inputs" },
  { name: "Surface", hex: "#F6EFE2", use: "Grouped backgrounds, the footer" },
  { name: "Surface 2", hex: "#F3EADB", use: "Secondary buttons, insets" },
  { name: "Hairline", hex: "#E8DDCB", use: "1 px dividers where structure needs one" },
  { name: "Ink", hex: "#2B2118", use: "Text and every outline", text: true },
  { name: "Secondary", hex: "#6A5A49", use: "Supporting text", text: true },
  { name: "Twiggy orange", hex: "#C4420E", use: "The one action colour: buttons, links, selection", text: true },
  { name: "Orange, pressed", hex: "#A6370B", use: "Pressed state, accent text on tint or surface 2", text: true },
  { name: "Banana leaf", hex: "#3E7A2C", use: "Kolam dividers, leaves in drawings", text: true },
  { name: "Turmeric", hex: "#E3A21A", use: "Active nav dab, drawings (never text)" },
  { name: "Brass", hex: "#B8862F", use: "Plates and katoris in drawings" },
  { name: "Steel", hex: "#A7A9AC", use: "Tumblers and tiffins in drawings" },
  { name: "Tamarind", hex: "#6E3F22", use: "Block-print borders, photo frame rule" },
  { name: "Terracotta", hex: "#B5533C", use: "Clay cups in drawings" },
  { name: "Veg / safe", hex: "#0F7B3A", use: "Veg mark and 'safe for you' only", text: true },
  { name: "Non-veg / blocked", hex: "#B42318", use: "Non-veg mark and blocked dishes only", text: true },
  { name: "Caution", hex: "#A15C07", use: "'May contain' and egg mark only", text: true },
]

const TYPE = [
  ["type-hero", "Hero", "64 / 40 px · semibold · -0.025em · 1.05", "Safe food, honest bill."],
  ["type-title", "Title", "40 / 30 px · semibold · 1.1", "Dinner for two, under ₹600"],
  ["type-section", "Section", "28 / 24 px · semibold · 1.1", "Safe picks near you"],
  ["type-headline", "Headline", "17 px · semibold · 1.3", "Paneer Butter Masala"],
  ["type-body", "Body", "17 / 16 px · regular · 1.45", "Every dish is checked against your diet and allergies on our servers, never only in a prompt."],
  ["type-subhead", "Subhead", "15 px · regular · 1.4", "North Indian · 6.0 km · ₹680 for two"],
  ["type-caption", "Caption", "13 px · regular · 1.35", "Food + delivery + GST. Nothing else."],
] as const

export function DesignSystem() {
  const toast = useToast()
  const [qty, setQty] = useState(0)
  const [qty2, setQty2] = useState(2)
  const [chips, setChips] = useState<string[]>(["Veg"])
  const [replay, setReplay] = useState(0)

  return (
    <div className="min-h-dvh bg-white">
      <header className="glass sticky top-0 z-40 border-b border-hairline/70">
        <div className="page flex h-16 items-center gap-3">
          <Link href="/" aria-label="Twiggy home" className="rounded-sm"><Wordmark className="h-7" title="Twiggy" /></Link>
          <span className="type-subhead text-ink-2">Design system v2</span>
        </div>
      </header>

      <div className="page grid gap-fib5 pt-fib5 pb-fib6 lg:grid-cols-[200px_minmax(0,1fr)]">
        <nav aria-label="Sections" className="scrollbar-none -mx-fib3 flex gap-2 overflow-x-auto px-fib3 lg:sticky lg:top-24 lg:mx-0 lg:h-fit lg:flex-col lg:gap-0.5 lg:px-0">
          {SECTIONS.map(([id, label]) => (
            <a key={id} href={`#${id}`} className="shrink-0 rounded-full bg-surface px-3 py-1.5 type-subhead text-ink hover:bg-surface-2 lg:bg-transparent lg:px-3 lg:py-1.5 lg:text-ink-2 lg:hover:text-ink">
              {label}
            </a>
          ))}
        </nav>

        <main className="min-w-0">
          <h1 className="type-hero">Twiggy design system</h1>
          <p className="mt-fib2 max-w-2xl type-body text-ink-2">
            Calm surfaces, one orange accent, food photography doing the talking. Green and red mean diet and safety,
            nothing else. Everything below is rendered from the real components.
          </p>

          <Section id="brand" title="Brand">
            <div className="grid gap-fib3 md:grid-cols-2">
              <Tile label="Wordmark"><Wordmark className="h-14" /></Tile>
              <Tile label="Wordmark, reversed" dark><Wordmark className="h-14" tone="white" /></Tile>
              <Tile label="Symbol"><BrandSymbol className="size-24" title="Twiggy symbol" /></Tile>
              <Tile label="App icon"><div className="flex items-end gap-fib3"><AppIcon className="size-24" title="Twiggy app icon" /><AppIcon className="size-14" /><AppIcon className="size-8" /></div></Tile>
            </div>
            <p className="mt-fib2 type-caption text-ink-2">
              Clear space around the logo: at least the height of the leaf. Minimum sizes: wordmark 20 px tall, icon 16 px.
              Never recolour the letters orange, stretch, outline or add effects.
            </p>
          </Section>

          <Section id="colour" title="Colour">
            <ul className="grid gap-fib2 sm:grid-cols-2 xl:grid-cols-3">
              {COLOURS.map((c) => (
                <li key={c.hex} className="overflow-hidden rounded-card bg-white shadow-(--shadow-card)">
                  <div className="h-20" style={{ background: c.hex }} />
                  <div className="p-fib2">
                    <p className="type-headline">{c.name}</p>
                    <p className="num type-caption text-ink-2">{c.hex}</p>
                    <p className="mt-1 type-caption">{c.use}</p>
                    {c.text && (
                      <p className="num mt-1 type-caption text-ink-2">
                        on paper {contrast(c.hex, "#FBF6EC").toFixed(2)}:1 · on surface {contrast(c.hex, "#F6EFE2").toFixed(2)}:1
                        {contrast(c.hex, "#F6EFE2") >= 4.5 ? " · AA" : " · large text only"}
                      </p>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          </Section>

          <Section id="type" title="Type">
            <p className="mb-fib3 type-subhead text-ink-2">
              System font first, so Apple devices render SF Pro; Inter (optical sizes) everywhere else. Money, times and
              ratings use tabular numerals: <span className="num font-semibold text-ink">₹1,240 · 38-52 min · 4.6</span>
            </p>
            <div className="divide-y divide-hairline">
              {TYPE.map(([cls, name, spec, sample]) => (
                <div key={cls} className="grid gap-1 py-fib3 md:grid-cols-[180px_minmax(0,1fr)] md:items-baseline md:gap-fib3">
                  <div>
                    <p className="type-headline">{name}</p>
                    <p className="type-caption text-ink-2">{spec}</p>
                  </div>
                  <p className={cls}>{sample}</p>
                </div>
              ))}
            </div>
          </Section>

          <Section id="space" title="Spacing">
            <p className="mb-fib3 type-subhead text-ink-2">Fibonacci steps. 89 px between home sections on desktop, 55 px on phones. Page max width 1280 px on a 12-column grid.</p>
            <div className="flex flex-col gap-fib1">
              {[5, 8, 13, 21, 34, 55, 89, 144].map((n, i) => (
                <div key={n} className="flex items-center gap-fib2">
                  <span className="num w-16 type-caption text-ink-2">fib{i} · {n}</span>
                  <span className="h-3 rounded-full bg-accent-600" style={{ width: n * 2 }} />
                </div>
              ))}
            </div>
            <div className="grid-12 mt-fib4">
              {Array.from({ length: 12 }, (_, i) => <div key={i} className="h-16 rounded-xs bg-accent-50" />)}
            </div>
          </Section>

          <Section id="shape" title="Shape and depth">
            <div className="grid gap-fib3 sm:grid-cols-2 lg:grid-cols-4">
              {[
                ["Card · radius 20", "rounded-card shadow-(--shadow-card)"],
                ["Card hover", "rounded-card shadow-(--shadow-card-hover)"],
                ["Image · radius 16", "rounded-image bg-surface"],
                ["Floating · sheets, toasts", "rounded-sheet shadow-(--shadow-float)"],
              ].map(([label, cls]) => (
                <div key={label} className={cn("flex h-32 items-end bg-white p-fib2", cls)}>
                  <span className="type-caption text-ink-2">{label}</span>
                </div>
              ))}
            </div>
            <p className="mt-fib2 type-caption text-ink-2">No borders on cards: depth comes from layered soft shadows. Controls are pills.</p>
          </Section>

          <Section id="motion" title="Motion">
            <dl className="grid gap-x-fib4 gap-y-fib1 type-subhead sm:grid-cols-2">
              {[
                ["Reveal", "fade + 12 px rise, 400 ms, ease-out-soft"],
                ["Stagger", "40 ms between cards"],
                ["Sheet", "spring (stiffness 260, damping 24), 600 ms in, 240 ms out"],
                ["Press", "scale 0.97, 160 ms"],
                ["Stepper morph", "width on the spring, 240 ms"],
                ["Card to page", "photo morphs into the banner (View Transitions), 420 ms, 2 px blur mid-flight"],
                ["Cart bar", "springs up from below on first item (@starting-style), count pops 360 ms"],
                ["Reduced motion", "every animation collapses to an instant change"],
              ].map(([k, v]) => (
                <div key={k} className="flex gap-2 border-b border-hairline py-2"><dt className="w-32 shrink-0 font-semibold">{k}</dt><dd className="text-ink-2">{v}</dd></div>
              ))}
            </dl>
            <div className="mt-fib3 flex items-center gap-fib2">
              <Button variant="secondary" size="sm" onClick={() => setReplay((n) => n + 1)}>Replay reveal</Button>
            </div>
            <div key={replay} className="mt-fib3 grid grid-cols-2 gap-fib2 sm:grid-cols-4">
              {[0, 1, 2, 3].map((i) => (
                <div key={i} className="reveal h-24 rounded-card bg-surface" style={{ animationDelay: `${i * 40}ms` }} />
              ))}
            </div>
          </Section>

          <Section id="buttons" title="Buttons">
            <StateGrid
              rows={["primary", "secondary", "tertiary", "accent", "ghost", "destructive"] as const}
              render={(variant, state) => (
                <Button variant={variant} data-force={state === "hover" || state === "pressed" || state === "focus" ? state : undefined}
                        disabled={state === "disabled"} loading={state === "loading"} tabIndex={-1}>
                  {variant === "destructive" ? "Remove" : "Add to cart"}
                </Button>
              )}
            />
            <h3 className="mt-fib4 type-headline">Sizes, icons and links</h3>
            <div className="mt-fib2 flex flex-wrap items-center gap-fib2">
              <Button size="sm">Small</Button>
              <Button>Medium</Button>
              <Button size="lg">Large<ArrowRight /></Button>
              <Button variant="secondary"><Search />Search</Button>
              <IconButton label="Save to eatlist" variant="tertiary"><Heart /></IconButton>
              <IconButton label="Open cart"><ShoppingBag /></IconButton>
              <IconButton label="Filters" size="sm" variant="ghost"><SlidersHorizontal /></IconButton>
              <Button variant="link">Explain my bill</Button>
            </div>
          </Section>

          <Section id="pills" title="Pills and chips">
            <h3 className="type-headline">Pills (labels, never buttons)</h3>
            <div className="mt-fib2 flex flex-wrap items-center gap-fib1">
              <Pill tone="safe"><Leaf />Checked for veg, no peanuts</Pill>
              <Pill tone="accent">Fair price</Pill>
              <Pill tone="neutral">Closes 11 pm</Pill>
              <Pill tone="warning">May contain fish</Pill>
              <Pill tone="blocked">Contains peanut</Pill>
              <Pill size="sm">Small</Pill>
              <Pill size="lg" tone="accent"><Sparkles />Genie</Pill>
            </div>
            <div className="mt-fib2 flex flex-wrap gap-fib1 rounded-card bg-[url(/food/dish/paneer-butter-masala/pixabay-8991043.webp)] bg-cover bg-center p-fib3">
              <Pill tone="frosted">Rating 4.9 for ₹100</Pill>
              <Pill tone="dark">Closed now</Pill>
            </div>
            <h3 className="mt-fib4 type-headline">Chips (filters, aria-pressed)</h3>
            <div className="mt-fib2 flex flex-wrap items-center gap-fib1">
              {["Veg", "Rating 4.0+", "Under ₹300", "Within 30 min"].map((c) => (
                <Chip key={c} selected={chips.includes(c)} onClick={() => setChips((s) => (s.includes(c) ? s.filter((x) => x !== c) : [...s, c]))}>{c}</Chip>
              ))}
              <Chip icon={<SlidersHorizontal />} menu count={2}>Filters</Chip>
              <Chip unavailableReason="None open in Bengaluru">Biryani</Chip>
              <Chip data-force="hover">Hover</Chip>
              <Chip data-force="focus">Focus</Chip>
            </div>
          </Section>

          <Section id="cards" title="Cards">
            <div className="grid gap-fib3 sm:grid-cols-2 lg:grid-cols-3">
              <Card interactive>
                {/* eslint-disable-next-line @next/next/no-img-element -- design page sample */}
                <img src="/food/dish/paneer-butter-masala/pixabay-8991043.webp" alt="Paneer Butter Masala" className="photo aspect-[4/3] w-full object-cover" />
                <CardBody>
                  <p className="type-headline">Tadka Cafe 73</p>
                  <p className="num flex flex-wrap items-center gap-x-1.5 type-subhead text-ink-2"><Rating value={4.6} size="sm" /><span aria-hidden>·</span><span>38-52 min</span><span aria-hidden>·</span><span>₹680 for two</span></p>
                  <p className="type-subhead text-ink-2">North Indian</p>
                  <SafetyLine status="safe" className="mt-1">22 of 25 dishes safe for you</SafetyLine>
                </CardBody>
              </Card>
              <Card interactive data-force="hover">
                <div className="flex aspect-[4/3] items-center justify-center bg-surface type-caption text-ink-2">Hover state</div>
                <CardBody><p className="type-headline">Lifts 2 px, deeper shadow</p><p className="type-subhead text-ink-2">Never moves the layout</p></CardBody>
              </Card>
              <Card inset>
                <p className="type-headline">Inset card</p>
                <p className="mt-1 type-subhead text-ink-2">For text content: profile sections, the bill, the Food Safety Passport.</p>
                <Button variant="secondary" size="sm" className="mt-fib2">Edit</Button>
              </Card>
            </div>
          </Section>

          <Section id="food" title="Food atoms">
            <div className="grid gap-fib3 md:grid-cols-2">
              <Card inset className="flex flex-col gap-fib2">
                <h3 className="type-headline">VegMark</h3>
                <div className="flex items-center gap-fib3 type-subhead">
                  <span className="flex items-center gap-2"><VegMark type="veg" /> Vegetarian</span>
                  <span className="flex items-center gap-2"><VegMark type="egg" /> Egg</span>
                  <span className="flex items-center gap-2"><VegMark type="nonveg" /> Non-veg</span>
                </div>
                <p className="type-caption text-ink-2">Circle for veg, triangle for non-veg: shape carries meaning, not only colour.</p>
              </Card>
              <Card inset className="flex flex-col gap-fib2">
                <h3 className="type-headline">Rating and Price</h3>
                <div className="flex flex-wrap items-center gap-fib3">
                  <Rating value={4.6} /><Rating value={3.8} size="sm" /><Rating value={4.2} count={120} />
                </div>
                <div className="flex flex-wrap items-baseline gap-fib3">
                  <Price amount={343} /><Price amount={412} note="delivered" /><Price amount={1240} size="lg" /><Price amount={180} was={220} size="sm" />
                </div>
              </Card>
              <Card inset className="flex flex-col gap-fib1 md:col-span-2">
                <h3 className="type-headline">SafetyLine</h3>
                <SafetyLine status="safe">Safe for you: vegetarian, no peanut</SafetyLine>
                <SafetyLine status="may-contain">May contain fish (from the dish name)</SafetyLine>
                <SafetyLine status="blocked">Contains peanut (listed by the restaurant)</SafetyLine>
              </Card>
            </div>
          </Section>

          <Section id="stepper" title="Stepper">
            <div className="flex flex-wrap items-start gap-fib4">
              <Labeled label="Tap ADD"><Stepper quantity={qty} onChange={setQty} itemName="Masala Dosa" /></Labeled>
              <Labeled label="In cart"><Stepper quantity={qty2} onChange={setQty2} itemName="Idli Sambar" /></Labeled>
              <Labeled label="Saving"><Stepper quantity={1} onChange={() => {}} itemName="Medu Vada" busy /></Labeled>
              <Labeled label="Unavailable"><Stepper quantity={0} onChange={() => {}} itemName="Rava Upma" disabled /></Labeled>
              <Labeled label="Small"><Stepper quantity={0} onChange={() => {}} itemName="Pani Puri" size="sm" /></Labeled>
            </div>
          </Section>

          <Section id="commerce" title="Commerce">
            <p className="mb-fib3 max-w-2xl type-subhead text-ink-2">
              Real components on a snapshot of the real API (an account that is vegetarian, peanut allergy, Bengaluru). Restaurant
              card: cuisine first, then the name and &ldquo;Known for&rdquo; its signature dish (R031 is named
              &ldquo;Biryani Express&rdquo; but serves desserts); the photo is labelled with the dish it shows.
            </p>
            <div className="@container">
              <div className="grid gap-[21px] @lg:grid-cols-2 @3xl:grid-cols-3">
                <Labeled stretch label="Standard: from-price on the photo, cuisine under the name"><RestaurantCard r={samples.restaurants[0] as unknown as R} /></Labeled>
                <Labeled stretch label="Mode note (only in its own rail: best value)"><RestaurantCard note r={samples.restaurants[1] as unknown as R} /></Labeled>
                <Labeled stretch label="Closed"><RestaurantCard r={samples.restaurants[2] as unknown as R} /></Labeled>
              </div>
            </div>
            <div className="mt-fib4 grid gap-[13px] lg:grid-cols-2">
              <Labeled stretch label="Dish, safe (ADD disabled here: no cart on this page)"><DishCard d={samples.dishes[0] as unknown as DishView} canOrder={false} /></Labeled>
              <Labeled stretch label="Dish, not safe for this profile"><DishCard d={samples.dishes[1] as unknown as DishView} canOrder={false} /></Labeled>
            </div>
            <div className="mt-fib4 max-w-[400px]">
              <Labeled stretch label="Cart bar (springs up on first item; the count pops on each change)">
                <CartBarView count={2} total={412} restaurant="Biryani Express 31" billed />
              </Labeled>
            </div>
          </Section>

          <Section id="tabs" title="Tabs">
            <Tabs defaultValue="menu">
              <TabList aria-label="Restaurant">
                <Tab value="menu">Menu</Tab><Tab value="info">Info</Tab><Tab value="reviews">Safety</Tab>
              </TabList>
              <TabPanel value="menu" className="pt-fib2 type-subhead text-ink-2">Segmented tabs: a white thumb slides between options.</TabPanel>
              <TabPanel value="info" className="pt-fib2 type-subhead text-ink-2">Arrow keys move between tabs.</TabPanel>
              <TabPanel value="reviews" className="pt-fib2 type-subhead text-ink-2">Panels are linked to their tabs for screen readers.</TabPanel>
            </Tabs>
            <Tabs defaultValue="b" className="mt-fib4">
              <TabList variant="underline" aria-label="Menu categories">
                <Tab value="b">Breakfast & Tiffin</Tab><Tab value="c">Curries & Mains</Tab><Tab value="r">Rice & Biryani</Tab><Tab value="d">Desserts</Tab>
              </TabList>
              <TabPanel value="b" className="pt-fib2 type-subhead text-ink-2">Underline tabs for menu categories (scroll-spy arrives in phase 3).</TabPanel>
              <TabPanel value="c" className="pt-fib2 type-subhead text-ink-2">Curries.</TabPanel>
              <TabPanel value="r" className="pt-fib2 type-subhead text-ink-2">Rice.</TabPanel>
              <TabPanel value="d" className="pt-fib2 type-subhead text-ink-2">Desserts.</TabPanel>
            </Tabs>
          </Section>

          <Section id="sheet" title="Sheet">
            <p className="mb-fib2 type-subhead text-ink-2">A bottom sheet on phones, a floating panel from 768 px. Opens on the spring, traps focus, closes on Escape.</p>
            <div className="flex flex-wrap gap-fib2">
              <Sheet>
                <SheetTrigger render={<Button variant="tertiary"><SlidersHorizontal />Open filters sheet</Button>} />
                <SheetContent title="Filters" description="Applied only when you tap Show results."
                              footer={<Button block>Show 12 restaurants</Button>}>
                  <div className="flex flex-wrap gap-fib1 pt-fib1">
                    {["Rating 4.0+", "Under ₹300", "Within 30 min", "Open now", "Pure veg kitchen"].map((c) => <Chip key={c}>{c}</Chip>)}
                  </div>
                </SheetContent>
              </Sheet>
              <Sheet>
                <SheetTrigger render={<Button variant="tertiary"><MapPin />Open bottom sheet</Button>} />
                <SheetContent side="bottom" title="Deliver to">
                  <p className="type-subhead text-ink-2">Always a bottom sheet, on every screen size.</p>
                </SheetContent>
              </Sheet>
            </div>
          </Section>

          <Section id="toast" title="Toast">
            <div className="flex flex-wrap gap-fib2">
              <Button variant="tertiary" onClick={() => toast({ title: "Added Masala Dosa", description: "Cart total ₹412, delivered", tone: "success" })}>Success toast</Button>
              <Button variant="tertiary" onClick={() => toast({ title: "Delivery address updated", tone: "info" })}>Info toast</Button>
              <Button variant="tertiary" onClick={() => toast({ title: "Your cart changed", description: "The bill preview was cancelled; review it again.", tone: "warning" })}>Warning toast</Button>
            </div>
          </Section>

          <Section id="loading" title="Skeletons">
            <div className="grid gap-fib3 sm:grid-cols-2 lg:grid-cols-3">
              <SkeletonCard />
              <div className="flex flex-col gap-fib2 rounded-card bg-white p-fib3 shadow-(--shadow-card)">
                <Skeleton className="size-12 rounded-full" />
                <SkeletonText lines={4} />
              </div>
            </div>
          </Section>

          <Section id="empty" title="Empty states">
            <div className="grid gap-fib3 md:grid-cols-2 xl:grid-cols-3">
              <EmptyState art="bowl" title="No Biryani open in Bengaluru" headingLevel={3}>We never loosen your diet or allergen rules to fill a page.</EmptyState>
              <EmptyState art="search" title="Nothing matches “zzqx”" headingLevel={3}>Try a dish like dosa, paneer or biryani.</EmptyState>
              <EmptyState art="bag" title="Your cart is empty" headingLevel={3} action={<Button size="sm">Find safe food</Button>}>Dishes you add show up here with an honest bill.</EmptyState>
              <EmptyState art="orders" title="No orders yet" headingLevel={3}>Your first order shows up here with its live status.</EmptyState>
              <EmptyState art="bell" title="All caught up" headingLevel={3}>Order updates and receipts appear here.</EmptyState>
              <EmptyState art="offline" title="You are offline" headingLevel={3}>Your cart is safe. We will reconnect when you are back.</EmptyState>
            </div>
          </Section>
        </main>
      </div>
    </div>
  )
}

function Section({ id, title, children }: { id: string; title: string; children: React.ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-h`} className="section-gap scroll-mt-24">
      <h2 id={`${id}-h`} className="mb-fib3 type-section">{title}</h2>
      {children}
    </section>
  )
}

function Tile({ label, dark, children }: { label: string; dark?: boolean; children: React.ReactNode }) {
  return (
    <figure className={cn("flex h-44 flex-col justify-between rounded-card p-fib3", dark ? "bg-accent-600" : "bg-surface")}>
      <div className="flex flex-1 items-center justify-center">{children}</div>
      <figcaption className={cn("type-caption", dark ? "text-white" : "text-ink-2")}>{label}</figcaption>
    </figure>
  )
}

function Labeled({ label, children, stretch }: { label: string; children: React.ReactNode; stretch?: boolean }) {
  return <div className={cn("flex min-w-0 flex-col gap-fib1", !stretch && "items-start")}><span className="type-caption text-ink-2">{label}</span>{children}</div>
}

const STATES = ["default", "hover", "pressed", "focus", "disabled", "loading"] as const
function StateGrid<T extends string>({ rows, render }: { rows: readonly T[]; render: (row: T, state: (typeof STATES)[number]) => React.ReactNode }) {
  return (
    <>
    <p className="mb-fib1 type-caption text-ink-2 md:hidden">Scroll sideways for every state.</p>
    <div className="scrollbar-none -mx-fib3 overflow-x-auto px-fib3">
      <table className="border-separate border-spacing-x-fib2 border-spacing-y-fib1">
        <thead>
          <tr><th className="sr-only">Variant</th>{STATES.map((s) => <th key={s} scope="col" className="text-left type-caption font-medium text-ink-2 capitalize">{s}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r}>
              <th scope="row" className="pr-fib2 text-left type-caption font-medium text-ink-2 capitalize">{r}</th>
              {STATES.map((s) => <td key={s}>{render(r, s)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
    </>
  )
}
