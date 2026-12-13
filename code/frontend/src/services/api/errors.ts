import type { ApiErrorBody } from "@/types/api";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;
  readonly runId: string | null;

  constructor(params: {
    message: string;
    status: number;
    code: string;
    requestId: string | null;
    runId?: string | null;
  }) {
    super(params.message);
    this.name = "ApiError";
    this.status = params.status;
    this.code = params.code;
    this.requestId = params.requestId;
    this.runId = params.runId ?? null;
  }

  get isNotFound(): boolean {
    return this.status === 404;
  }

  get isValidationError(): boolean {
    return this.status === 422;
  }

  get isBusy(): boolean {
    return this.status === 429;
  }

  get isUnavailable(): boolean {
    return this.status === 503 || this.status === 0;
  }
}

function isApiErrorBody(payload: unknown): payload is ApiErrorBody {
  if (typeof payload !== "object" || payload === null) return false;
  const rec = payload as Record<string, unknown>;
  return (
    typeof rec.error === "string" &&
    typeof rec.code === "string" &&
    typeof rec.id === "string"
  );
}

export async function parseApiError(response: Response): Promise<ApiError> {
  const headerRequestId = response.headers.get("X-Request-ID");
  const headerRunId = response.headers.get("X-Run-ID");

  try {
    const payload: unknown = await response.json();
    if (isApiErrorBody(payload)) {
      return new ApiError({
        message: payload.error,
        status: response.status,
        code: payload.code,
        requestId: payload.id || headerRequestId,
        runId: headerRunId,
      });
    }
  } catch {
    // Non-JSON error body
  }

  return new ApiError({
    message: response.statusText || `HTTP ${response.status}`,
    status: response.status,
    code: response.status === 503 ? "internal_error" : "http_error",
    requestId: headerRequestId,
    runId: headerRunId,
  });
}
