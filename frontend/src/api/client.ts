import type { AnalysisRun, AnalyzeRequest, ErrorInfo, SourceCapabilities } from "./types";

/** Every non-2xx response from the API has the shape {"error": ErrorInfo}. */
export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly info: ErrorInfo,
  ) {
    super(info.message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
  } catch {
    throw new ApiError(0, { code: "network", message: "Could not reach the API.", retryable: true, issues: [] });
  }
  if (!response.ok) {
    let info: ErrorInfo = { code: "http_" + response.status, message: response.statusText, retryable: false, issues: [] };
    try {
      const body = await response.json();
      if (body?.error) info = body.error;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(response.status, info);
  }
  return (await response.json()) as T;
}

export const api = {
  sources: () => request<SourceCapabilities[]>("/api/v2/sources"),
  analyze: (body: AnalyzeRequest) => request<AnalysisRun>("/api/v2/analyses", { method: "POST", body: JSON.stringify(body) }),
  recent: (limit = 8) => request<AnalysisRun[]>(`/api/v2/analyses?limit=${limit}`),
  get: (runId: string) => request<AnalysisRun>(`/api/v2/analyses/${encodeURIComponent(runId)}`),
};
