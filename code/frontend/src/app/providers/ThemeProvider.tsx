import { useLayoutEffect, useState, type ReactNode } from "react";
import { ThemeContext, type AppTheme } from "@/hooks/useTheme";

const STORAGE_KEY = "cda-theme";

function getInitialTheme(): AppTheme {
  if (typeof window === "undefined") return "pitch-black";
  const saved = window.localStorage.getItem(STORAGE_KEY);
  return saved === "charcoal-beige" ? "charcoal-beige" : "pitch-black";
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<AppTheme>(getInitialTheme);

  useLayoutEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    window.localStorage.setItem(STORAGE_KEY, theme);
  }, [theme]);

  const setTheme = (next: AppTheme) => {
    setThemeState(next);
  };

  const toggleTheme = () => {
    setThemeState((prev) =>
      prev === "pitch-black" ? "charcoal-beige" : "pitch-black",
    );
  };

  return (
    <ThemeContext.Provider value={{ theme, setTheme, toggleTheme }}>
      {children}
    </ThemeContext.Provider>
  );
}
