// Friendly aliases over the generated OpenAPI types (schema.d.ts).
// Request-side types are derived from AnalyzeRequest because FastAPI emits separate
// "-Input" / "-Output" schemas for models that appear in both requests and responses.
import type { components } from "./schema";

type S = components["schemas"];

export type AnalysisRun = S["AnalysisRun"];
export type AnalyzeRequest = S["AnalyzeRequest"];
export type AnalysisPlan = NonNullable<AnalyzeRequest["plan"]>;
export type CohortSpec = AnalysisPlan["cohorts"][number];
export type SourceCapabilities = S["SourceCapabilities"];
export type EvidenceItem = S["EvidenceItem"];
export type ChartSpec = S["ChartSpec"];
export type TableSpec = S["TableSpec"];
export type ValidatedFinding = S["ValidatedFinding"];
export type ValidatedHypothesis = S["ValidatedHypothesis"];
export type DatasetRef = S["DatasetRef"];
export type ErrorInfo = S["ErrorInfo"];
export type PlanIssue = S["PlanIssue"];
export type StepEvent = S["StepEvent"];
export type ModelUse = S["ModelUse"];
export type ProgressEvent = S["ProgressEvent"];
export type SourceId = AnalysisPlan["source"];
export type AnalysisOp = AnalysisPlan["operations"][number];
