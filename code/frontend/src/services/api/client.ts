import type { ApiResponseWithMeta } from "@/types/api";
import { ApiError, parseApiError } from "./errors";

const RAW_BASE = import.meta.env.VITE_API_BASE_URL ?? "/api";
export const API_BASE_URL = RAW_BASE.replace(/\/+$/, "");

export function buildApiUrl(
  path: string,
  params?: Record<string, string | number | boolean | undefined>,
): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const query = new URLSearchParams();
  if (params) {
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined) {
        query.set(key, String(value));
      }
    }
  }
  const qs = query.toString();
  return `${API_BASE_URL}${normalizedPath}${qs ? `?${qs}` : ""}`;
}

export async function apiRequestWithMeta<T>(
  path: string,
  options?: {
    method?: "GET" | "POST";
    body?: unknown;
    params?: Record<string, string | number | boolean | undefined>;
    signal?: AbortSignal;
  },
): Promise<ApiResponseWithMeta<T>> {
  const url = buildApiUrl(path, options?.params);
  let response: Response;
  try {
    response = await fetch(url, {
      method: options?.method ?? "GET",
      headers:
        options?.body !== undefined
          ? { "Content-Type": "application/json" }
          : undefined,
      body:
        options?.body !== undefined ? JSON.stringify(options.body) : undefined,
      signal: options?.signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      throw err;
    }
    throw new ApiError({
      message: "Backend service unreachable. Ensure FastAPI is running.",
      status: 0,
      code: "network_error",
      requestId: null,
    });
  }

  if (!response.ok) {
    throw await parseApiError(response);
  }

  const data = (await response.json()) as T;
  return {
    data,
    meta: {
      requestId: response.headers.get("X-Request-ID"),
      runId: response.headers.get("X-Run-ID"),
      status: response.status,
    },
  };
}

export async function apiRequest<T>(
  path: string,
  options?: {
    method?: "GET" | "POST";
    body?: unknown;
    params?: Record<string, string | number | boolean | undefined>;
    signal?: AbortSignal;
  },
): Promise<T> {
  const result = await apiRequestWithMeta<T>(path, options);
  return result.data;
}

export async function apiDownloadBlob(
  path: string,
): Promise<{ blob: Blob; filename: string; requestId: string | null }> {
  const url = buildApiUrl(path);
  let response: Response;
  try {
    response = await fetch(url);
  } catch {
    throw new ApiError({
      message: "Backend service unreachable during download.",
      status: 0,
      code: "network_error",
      requestId: null,
    });
  }

  if (!response.ok) {
    throw await parseApiError(response);
  }

  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = /filename="([^"]+)"/.exec(disposition);
  const filename = match?.[1] ?? "output.csv";
  const blob = await response.blob();
  return {
    blob,
    filename,
    requestId: response.headers.get("X-Request-ID"),
  };
}
