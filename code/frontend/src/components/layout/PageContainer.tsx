import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export function PageContainer({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "mx-auto w-full max-w-[1440px] space-y-6 px-4 py-6 md:p-8",
        className,
      )}
    >
      {children}
    </div>
  );
}
