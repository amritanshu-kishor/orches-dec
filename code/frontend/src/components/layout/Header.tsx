import { useLocation } from "react-router-dom";
import { ChartNoAxesColumnIncreasing, Eclipse, Moon } from "lucide-react";
import { useTheme, type AppTheme } from "@/hooks/useTheme";
import { useServiceStatus } from "@/hooks/useServiceStatus";
import { cn } from "@/lib/utils";

function getPageTitle(pathname: string): string {
  if (pathname.startsWith("/workbench")) return "Agent & Decisions";
  if (pathname.startsWith("/campaigns") || pathname.startsWith("/processing"))
    return "Campaign Processing";
  if (pathname.startsWith("/runs")) return "Evaluator";
  return "Overview";
}

export function Header() {
  const { pathname } = useLocation();
  const { theme, setTheme } = useTheme();
  const { isLive, isReady } = useServiceStatus();
  const title = getPageTitle(pathname);

  const themes: { id: AppTheme; label: string }[] = [
    { id: "pitch-black", label: "Pitch Black" },
    { id: "charcoal-beige", label: "Charcoal & Beige" },
  ];

  return (
    <header className="flex h-16 items-center justify-between gap-2 border-b border-border bg-bg px-4 md:px-8">
      <div className="flex items-center gap-3">
        <span className="grid h-6 w-6 place-items-center rounded-md bg-accent text-accent-foreground">
          <ChartNoAxesColumnIncreasing size={15} strokeWidth={2.5} />
        </span>
        <h1 className="text-sm font-medium tracking-normal text-text-primary">
          {title}
        </h1>
        <span className="hidden items-center gap-1.5 text-xs text-text-secondary sm:inline-flex">
          <span
            className={cn(
              "h-1.5 w-1.5 rounded-full",
              isLive && isReady ? "bg-accent" : "border border-current",
            )}
          />
          {isLive && isReady ? "Ready" : isLive ? "Degraded" : "Offline"}
        </span>
      </div>

      <div
        className="theme-switch"
        data-warm={theme === "charcoal-beige"}
        role="group"
        aria-label="Theme switcher"
      >
        {themes.map((item) => {
          const active = theme === item.id;
          return (
            <button
              key={item.id}
              type="button"
              aria-pressed={active}
              onClick={() => setTheme(item.id)}
              aria-label={item.label}
              title={item.label}
            >
              {item.id === "pitch-black" ? (
                <Moon size={15} />
              ) : (
                <Eclipse size={15} />
              )}
              <span className="hidden lg:inline">{item.label}</span>
            </button>
          );
        })}
      </div>
    </header>
  );
}
