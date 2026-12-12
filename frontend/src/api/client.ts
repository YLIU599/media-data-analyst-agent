import type { AnalysisRun, AnalyzeRequest, ErrorInfo, ProgressEvent, SourceCapabilities } from "./types";

/** Every non-2xx response from the API has the shape {"error": ErrorInfo}. */
export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly info: ErrorInfo,
  ) {
    super(info.message);
  }
}

const NETWORK_ERROR: ErrorInfo = { code: "network", message: "Could not reach the API.", retryable: true, issues: [] };

async function send(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
  } catch {
    throw new ApiError(0, NETWORK_ERROR);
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
  return response;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  return (await (await send(path, init)).json()) as T;
}

/** POST /api/v2/analyses/stream: calls onEvent for each progress line and resolves with the finished run. */
async function analyzeStream(body: AnalyzeRequest, onEvent: (event: ProgressEvent) => void): Promise<AnalysisRun> {
  const response = await send("/api/v2/analyses/stream", { method: "POST", body: JSON.stringify(body) });
  if (!response.body) throw new ApiError(0, NETWORK_ERROR);
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    let chunk: ReadableStreamReadResult<Uint8Array>;
    try {
      chunk = await reader.read();
    } catch {
      throw new ApiError(0, { ...NETWORK_ERROR, message: "The connection closed before the run finished." });
    }
    buffer += decoder.decode(chunk.value ?? new Uint8Array(), { stream: !chunk.done });
    const lines = buffer.split("\n");
    buffer = chunk.done ? "" : (lines.pop() ?? "");
    for (const line of lines) {
      if (!line.trim()) continue;
      const event = JSON.parse(line) as ProgressEvent;
      if (event.type === "run" && event.run) return event.run;
      if (event.type === "error" && event.error) throw new ApiError(event.http_status ?? 500, event.error);
      onEvent(event);
    }
    if (chunk.done) throw new ApiError(0, { ...NETWORK_ERROR, message: "The connection closed before the run finished." });
  }
}

export const api = {
  sources: () => request<SourceCapabilities[]>("/api/v2/sources"),
  analyze: (body: AnalyzeRequest) => request<AnalysisRun>("/api/v2/analyses", { method: "POST", body: JSON.stringify(body) }),
  analyzeStream,
  get: (runId: string) => request<AnalysisRun>(`/api/v2/analyses/${encodeURIComponent(runId)}`),
};
