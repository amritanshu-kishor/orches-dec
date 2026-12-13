import { Outlet, useLocation } from "react-router-dom";
import { useLayoutEffect } from "react";
import { Header } from "./Header";
import { TopDock } from "./TopDock";

export function AppLayout() {
  const { pathname } = useLocation();
  useLayoutEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);
  return (
    <div className="flex min-h-screen flex-col bg-bg text-text-primary">
      <TopDock />
      <div className="flex min-w-0 flex-1 flex-col">
        <Header />
        <main key={pathname} className="min-w-0 flex-1">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
