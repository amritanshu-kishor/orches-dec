import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

export function formatUsd(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return "Unavailable";
  }
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: value % 1 === 0 ? 0 : 2,
    maximumFractionDigits: 2,
  }).format(value);
}

export function formatPct(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return "—";
  }
  return `${Number(value.toFixed(2))}%`;
}

export function formatCount(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return "—";
  }
  return new Intl.NumberFormat("en-US").format(value);
}

export function formatBooleanState(value: boolean | null | undefined): string {
  if (value === null || value === undefined) {
    return "Unresolved";
  }
  return value ? "Pass" : "Fail";
}

export function formatMsRange(startMs: number, endMs: number): string {
  const startSec = (startMs / 1000).toFixed(2).replace(/\.00$/, "");
  const endSec = (endMs / 1000).toFixed(2).replace(/\.00$/, "");
  return `${startMs}–${endMs} ms (${startSec}s–${endSec}s)`;
}

export function formatTimestamp(iso: string | null | undefined): string {
  if (!iso) return "—";
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed
    .toISOString()
    .replace("T", " ")
    .replace(/\.\d+Z$/, " UTC");
}
