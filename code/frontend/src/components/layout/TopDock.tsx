import * as React from "react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import {
  Activity,
  Compass,
  FolderSearch,
  Layers,
  ListChecks,
} from "lucide-react";

interface DockNavItem {
  to: string;
  label: string;
  end: boolean;
  icon: React.ComponentType<{ size?: number; strokeWidth?: number }>;
}

const NAV_ITEMS: DockNavItem[] = [
  { to: "/", label: "Overview", end: true, icon: Activity },
  {
    to: "/processing",
    label: "Campaign Processing",
    end: false,
    icon: Compass,
  },
  { to: "/workbench", label: "Agent & Decisions", end: false, icon: Layers },
  {
    to: "/campaigns",
    label: "Campaign Explorer",
    end: false,
    icon: FolderSearch,
  },
  { to: "/runs", label: "Evaluator", end: false, icon: ListChecks },
];

const ITEM = 44;
const GLYPH = 20;
const PAD = 6;
const GAP = 4;
const TIP_H = 28;
const TIP_GAP = 10;
const MAGNIFY = 1.32;
const SPREAD = 2;
const LIFT = 6;

const SYSTEM_SANS =
  'ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif';

export function TopDock() {
  const { pathname } = useLocation();
  const [expanded, setExpanded] = useState(false);
  const [hover, setHover] = useState<number | null>(null);
  const [still, setStill] = useState(false);

  useEffect(() => {
    setStill(window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }, []);

  const bar = useRef<HTMLElement | null>(null);
  const down = useRef(false);

  const activeIndex = Math.max(
    0,
    NAV_ITEMS.findIndex((item) =>
      item.end ? pathname === item.to : pathname.startsWith(item.to),
    ),
  );

  const itemAt = (clientX: number): number | null => {
    const els = bar.current?.querySelectorAll(".gdock-item");
    if (!els?.length) return null;
    let best = 0;
    let gap = Infinity;
    els.forEach((el, i) => {
      const b = el.getBoundingClientRect();
      const d = Math.abs(clientX - (b.left + b.width / 2));
      if (d < gap) {
        gap = d;
        best = i;
      }
    });
    return best;
  };

  const track = (e: React.PointerEvent) => {
    if (e.pointerType !== "mouse" && !down.current) return;
    setHover(itemAt(e.clientX));
  };

  const near = (i: number) => {
    const d = hover === null ? 99 : Math.abs(i - hover);
    return d > SPREAD ? 0 : (1 + Math.cos((Math.PI * d) / (SPREAD + 1))) / 2;
  };

  return (
    <div
      className="fixed top-0 left-1/2 z-50 -translate-x-1/2 px-6 pt-2 pb-5"
      style={{
        fontFamily: SYSTEM_SANS,
        userSelect: "none",
        WebkitUserSelect: "none",
      }}
      onMouseEnter={() => setExpanded(true)}
      onMouseLeave={() => {
        setExpanded(false);
        if (!down.current) setHover(null);
      }}
      onFocusCapture={() => setExpanded(true)}
      onBlurCapture={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) {
          setExpanded(false);
          setHover(null);
        }
      }}
    >
      <style>{`
.gdock-item:focus-visible { outline: none; box-shadow: 0 0 0 2px var(--accent); }
.gdock-tip[data-ready] { transition: transform .22s cubic-bezier(.3,.7,.3,1), width .22s cubic-bezier(.3,.7,.3,1), opacity .15s ease; }
@media (prefers-reduced-motion: reduce) { .gdock-tip[data-ready] { transition: opacity .15s ease; } }
`}</style>

      {/* Subtle shrunk liquid-glass handle visible when dock is collapsed */}
      <div
        aria-hidden="true"
        style={{
          position: "absolute",
          top: 8,
          left: "50%",
          transform: `translateX(-50%) scale(${expanded ? 0.6 : 1})`,
          width: 64,
          height: 5,
          borderRadius: 999,
          background:
            "color-mix(in srgb, var(--text-primary) 26%, transparent)",
          border:
            "1px solid color-mix(in srgb, var(--text-primary) 22%, transparent)",
          backdropFilter: "blur(14px) saturate(1.6)",
          WebkitBackdropFilter: "blur(14px) saturate(1.6)",
          boxShadow:
            "0 2px 10px rgba(0,0,0,0.35), inset 0 1px 0 rgba(255,255,255,0.28)",
          opacity: expanded ? 0 : 0.85,
          transition: still
            ? "opacity .15s ease"
            : "opacity .2s ease, transform .24s cubic-bezier(.22,1,.36,1)",
          pointerEvents: "none",
        }}
      />

      <nav
        aria-label="Primary navigation"
        ref={bar}
        onPointerDownCapture={(e) => {
          down.current = true;
          setExpanded(true);
          setHover(itemAt(e.clientX));
        }}
        onPointerMoveCapture={track}
        onPointerUpCapture={() => {
          down.current = false;
        }}
        onPointerCancelCapture={() => {
          down.current = false;
          setHover(null);
        }}
        onPointerLeave={() => {
          if (!down.current) setHover(null);
        }}
        style={{
          position: "relative",
          display: "flex",
          gap: GAP,
          padding: PAD,
          borderRadius: ITEM / 2 + PAD,
          background:
            "linear-gradient(180deg, color-mix(in srgb, var(--text-primary) 10%, transparent) 0%, color-mix(in srgb, var(--surface) 64%, transparent) 100%)",
          border:
            "1px solid color-mix(in srgb, var(--text-primary) 18%, transparent)",
          boxShadow:
            "0 18px 42px -12px rgba(0, 0, 0, 0.72), inset 0 1px 0 rgba(255, 255, 255, 0.24), inset 0 -1px 0 rgba(255, 255, 255, 0.06)",
          backdropFilter: "blur(24px) saturate(1.8)",
          WebkitBackdropFilter: "blur(24px) saturate(1.8)",
          touchAction: "pan-y",
          opacity: expanded ? 1 : 0,
          transform: expanded
            ? "translateY(0px) scale(1)"
            : "translateY(-14px) scale(0.32, 0.18)",
          transformOrigin: "50% 0%",
          transition: still
            ? "opacity .15s ease"
            : "transform .26s cubic-bezier(.22, 1, .36, 1), opacity .18s ease",
        }}
      >
        {NAV_ITEMS.map((item, i) => {
          const Icon = item.icon;
          const f = near(i);
          const grow = 1 + (MAGNIFY - 1) * f;
          const on = activeIndex === i;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className="gdock-item"
              aria-label={item.label}
              aria-current={on ? "page" : undefined}
              onFocus={() => setHover(i)}
              onBlur={() => setHover(null)}
              onPointerDown={(e) => e.stopPropagation()}
              style={{
                position: "relative",
                width: ITEM,
                height: ITEM,
                padding: 0,
                border: 0,
                borderRadius: ITEM / 2,
                background: on
                  ? "color-mix(in srgb, var(--text-primary) 10%, transparent)"
                  : "transparent",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                cursor: "pointer",
                color:
                  on || f > 0.5
                    ? "var(--text-primary)"
                    : "var(--text-secondary)",
                transition: "color .15s, background .15s",
                textDecoration: "none",
              }}
            >
              <span
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  width: GLYPH,
                  height: GLYPH,
                  transform: `translateY(${(LIFT * f).toFixed(2)}px) scale(${grow.toFixed(3)})`,
                  transformOrigin: "50% 0%",
                  transition: still
                    ? "none"
                    : "transform .14s cubic-bezier(.3,.7,.4,1)",
                }}
              >
                <Icon size={GLYPH} strokeWidth={1.75} />
              </span>
              <span
                aria-hidden
                style={{
                  position: "absolute",
                  left: "50%",
                  top: 4,
                  width: 4,
                  height: 4,
                  marginLeft: -2,
                  borderRadius: 2,
                  background: "var(--accent)",
                  opacity: on ? 1 : 0,
                  transform: `scale(${on ? 1 : 0.4})`,
                  transition: "opacity .2s, transform .2s",
                }}
              />
            </NavLink>
          );
        })}

        <DockTip
          bar={bar}
          at={expanded ? hover : null}
          words={NAV_ITEMS.map((item) => item.label)}
        />
      </nav>
    </div>
  );
}

function DockTip({
  bar,
  at,
  words,
}: {
  bar: React.RefObject<HTMLElement | null>;
  at: number | null;
  words: string[];
}) {
  const [last, setLast] = useState(0);
  const [place, setPlace] = useState<{ x: number; w: number } | null>(null);
  const word = useRef<HTMLSpanElement>(null);
  const [ready, setReady] = useState(false);

  if (at !== null && at !== last) setLast(at);
  const label = words[last] ?? "";

  useLayoutEffect(() => {
    const nav = bar.current;
    const item = nav?.querySelectorAll<HTMLElement>(".gdock-item")[last];
    const text = word.current;
    if (!nav || !item || !text) return;
    const measure = () => {
      const w = Math.ceil(text.scrollWidth) + 24;
      setPlace({ x: item.offsetLeft + item.offsetWidth / 2 - w / 2, w });
    };
    measure();
    const fonts = text.ownerDocument.fonts;
    fonts.addEventListener("loadingdone", measure);
    return () => fonts.removeEventListener("loadingdone", measure);
  }, [last, bar, label]);

  useLayoutEffect(() => {
    if (!place || ready) return;
    const id = requestAnimationFrame(() => setReady(true));
    return () => cancelAnimationFrame(id);
  }, [place, ready]);

  const on = at !== null && !!place;
  return (
    <span
      className="gdock-tip"
      aria-hidden="true"
      data-ready={ready || undefined}
      style={{
        position: "absolute",
        left: 0,
        top: `calc(100% + ${TIP_GAP + 1}px)`,
        height: TIP_H,
        width: place?.w,
        transform: place ? `translateX(${place.x}px)` : undefined,
        boxSizing: "border-box",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        borderRadius: TIP_H / 2,
        background: "color-mix(in srgb, var(--surface) 82%, transparent)",
        color: "var(--text-primary)",
        border:
          "1px solid color-mix(in srgb, var(--text-primary) 16%, transparent)",
        backdropFilter: "blur(16px) saturate(1.5)",
        WebkitBackdropFilter: "blur(16px) saturate(1.5)",
        boxShadow: "0 8px 20px -6px rgba(0, 0, 0, 0.55)",
        fontFamily: SYSTEM_SANS,
        fontWeight: 600,
        fontSize: 12,
        letterSpacing: "-0.005em",
        lineHeight: "1em",
        whiteSpace: "nowrap",
        opacity: on ? 1 : 0,
        pointerEvents: "none",
      }}
    >
      <span ref={word}>{label}</span>
    </span>
  );
}
