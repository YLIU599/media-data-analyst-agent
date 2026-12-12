// Generated from openapi.json by scripts/gen-api.mjs. Do not edit by hand.
export interface paths {
    "/api/v2/analyses": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Create Analysis
         * @description Run one analysis. Agent mode takes a question; deterministic mode takes a plan.
         */
        post: operations["create_analysis_api_v2_analyses_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v2/analyses/stream": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Stream Analysis
         * @description Run one analysis and report each step as it starts and finishes, in the same response.
         *
         *     Runs are kept in process memory, so progress is streamed here rather than polled from a
         *     second request that could reach another instance. Rate limits are checked before streaming.
         */
        post: operations["stream_analysis_api_v2_analyses_stream_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v2/analyses/{run_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Analysis */
        get: operations["get_analysis_api_v2_analyses__run_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v2/sources": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Sources
         * @description Configured data sources, what each supports, and whether it is currently available.
         */
        get: operations["list_sources_api_v2_sources_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Health */
        get: operations["health_health_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /** AnalysisPlan */
        "AnalysisPlan-Input": {
            /** Cohorts */
            cohorts: components["schemas"]["CohortSpec"][];
            /** Operations */
            operations: ("cohort_compare" | "rating_distribution" | "trend" | "top_titles" | "score_popularity_gap")[];
            /**
             * Rank By
             * @default score
             * @enum {string}
             */
            rank_by: "score" | "votes";
            /**
             * Source
             * @enum {string}
             */
            source: "bangumi" | "imdb";
            /**
             * Top N
             * @default 5
             */
            top_n: number;
            /** Trend By */
            trend_by?: ("year" | "decade" | "season") | null;
        };
        /** AnalysisPlan */
        "AnalysisPlan-Output": {
            /** Cohorts */
            cohorts: components["schemas"]["CohortSpec"][];
            /** Operations */
            operations: ("cohort_compare" | "rating_distribution" | "trend" | "top_titles" | "score_popularity_gap")[];
            /**
             * Rank By
             * @default score
             * @enum {string}
             */
            rank_by: "score" | "votes";
            /**
             * Source
             * @enum {string}
             */
            source: "bangumi" | "imdb";
            /**
             * Top N
             * @default 5
             */
            top_n: number;
            /** Trend By */
            trend_by?: ("year" | "decade" | "season") | null;
        };
        /** AnalysisRun */
        AnalysisRun: {
            /** Answer */
            answer: string;
            /** Answer Numeric Check */
            answer_numeric_check: ("verified" | "mismatch" | "no_numbers") | null;
            /** Backend */
            backend: string | null;
            /** Caveats */
            caveats: string[];
            /** Charts */
            charts: components["schemas"]["ChartSpec"][];
            /**
             * Cohorts
             * @description Cohorts the run resolved, with their labels.
             */
            cohorts: components["schemas"]["CohortSpec"][];
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            critic: components["schemas"]["CriticSummary"] | null;
            /** Data As Of */
            data_as_of: string | null;
            /** Datasets */
            datasets: components["schemas"]["DatasetRef"][];
            error: components["schemas"]["ErrorInfo"] | null;
            /** Evidence */
            evidence: components["schemas"]["EvidenceItem"][];
            /** Findings */
            findings: components["schemas"]["ValidatedFinding"][];
            /** Flagged Findings */
            flagged_findings: components["schemas"]["ValidatedFinding"][];
            /** Follow Up Questions */
            follow_up_questions: string[];
            /** Hypotheses */
            hypotheses: components["schemas"]["ValidatedHypothesis"][];
            /**
             * Mode
             * @enum {string}
             */
            mode: "agent" | "deterministic";
            plan: components["schemas"]["AnalysisPlan-Output"] | null;
            /** Question */
            question: string | null;
            /** Run Id */
            run_id: string;
            /** Source */
            source: ("bangumi" | "imdb") | null;
            /**
             * Status
             * @enum {string}
             */
            status: "completed" | "insufficient_data" | "out_of_scope" | "needs_clarification" | "failed";
            /** Steps */
            steps: components["schemas"]["StepEvent"][];
            /** Tables */
            tables: components["schemas"]["TableSpec"][];
            usage: components["schemas"]["RunUsage"];
        };
        /** AnalyzeRequest */
        AnalyzeRequest: {
            /**
             * Mode
             * @default agent
             * @enum {string}
             */
            mode: "agent" | "deterministic";
            plan?: components["schemas"]["AnalysisPlan-Input"] | null;
            /** Question */
            question?: string | null;
            /** Source */
            source?: ("bangumi" | "imdb") | null;
        };
        /** ChartPoint */
        ChartPoint: {
            /** Label */
            label: string | null;
            /** X */
            x: string;
            /** X Value */
            x_value: number | null;
            /** Y */
            y: number;
        };
        /** ChartSeries */
        ChartSeries: {
            /** Name */
            name: string;
            /** Points */
            points: components["schemas"]["ChartPoint"][];
        };
        /** ChartSpec */
        ChartSpec: {
            /** Chart Id */
            chart_id: string;
            /** Evidence Ids */
            evidence_ids: string[];
            /**
             * Kind
             * @enum {string}
             */
            kind: "bar" | "line" | "histogram" | "scatter";
            /** Series */
            series: components["schemas"]["ChartSeries"][];
            /** Title */
            title: string;
            /** X Label */
            x_label: string;
            /** Y Label */
            y_label: string;
        };
        /**
         * CohortSpec
         * @description A group of titles to analyse. Which fields apply depends on the source.
         */
        CohortSpec: {
            /**
             * Genres
             * @description IMDb only: at most one genre, e.g. Drama.
             */
            genres?: string[];
            /**
             * Label
             * @description Optional short display label. A canonical label is generated when omitted.
             */
            label?: string | null;
            /**
             * Min Votes
             * @description Minimum number of ratings per title. Uses the source default when omitted.
             */
            min_votes?: number | null;
            /** @description Bangumi only: one anime season. */
            season?: components["schemas"]["SeasonRef"] | null;
            /**
             * Title Types
             * @description IMDb only: title types such as movie or tvSeries.
             */
            title_types?: string[];
            /**
             * Year From
             * @description First release year (inclusive). Bangumi: whole-year cohorts; IMDb: start year range.
             */
            year_from?: number | null;
            /**
             * Year To
             * @description Last release year (inclusive).
             */
            year_to?: number | null;
        };
        /** CriticSummary */
        CriticSummary: {
            /**
             * Model
             * @description The model that actually produced this review.
             */
            model: string | null;
            /** Summary */
            summary: string;
            /**
             * Verdict
             * @enum {string}
             */
            verdict: "pass" | "revise";
        };
        /** DatasetRef */
        DatasetRef: {
            /** Cohort Label */
            cohort_label: string;
            /** Dataset Id */
            dataset_id: string;
            /** Description */
            description: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "items" | "aggregate";
            /** N Rows */
            n_rows: number;
            provenance: components["schemas"]["Provenance"];
            /** Warnings */
            warnings: string[];
        };
        /** ErrorBody */
        ErrorBody: {
            error: components["schemas"]["ErrorInfo"];
        };
        /** ErrorInfo */
        ErrorInfo: {
            /** Code */
            code: string;
            /** Issues */
            issues: components["schemas"]["PlanIssue"][];
            /** Message */
            message: string;
            /**
             * Retryable
             * @default false
             */
            retryable: boolean;
        };
        /** EvidenceItem */
        EvidenceItem: {
            /** Cohort Label */
            cohort_label: string | null;
            /** Dataset Ids */
            dataset_ids: string[];
            /** Evidence Id */
            evidence_id: string;
            /** Flags */
            flags: ("low_sample" | "truncated_input" | "top_k_sample")[];
            /** Method */
            method: string;
            /** Metric */
            metric: string;
            /**
             * Op
             * @enum {string}
             */
            op: "cohort_compare" | "rating_distribution" | "trend" | "top_titles" | "score_popularity_gap";
            /** Subject */
            subject: string | null;
            /** Text Value */
            text_value: string | null;
            /** Unit */
            unit: string | null;
            /** Value */
            value: number | null;
        };
        /** MetricDef */
        MetricDef: {
            /** Description */
            description: string;
            /** Label */
            label: string;
            /**
             * Role
             * @enum {string}
             */
            role: "score" | "votes";
            /** Source Field */
            source_field: string;
        };
        /** ModelUse */
        ModelUse: {
            /**
             * Agent
             * @description Agent name, e.g. analysis_orchestrator, eda_specialist, critic.
             */
            agent: string;
            /** Calls */
            calls: number;
            /**
             * Fallback
             * @description True when the agent's configured model was rate limited and this fallback model served the calls.
             * @default false
             */
            fallback: boolean;
            /**
             * Model
             * @description LiteLLM model string that served these calls.
             */
            model: string;
        };
        /** PlanIssue */
        PlanIssue: {
            /** Code */
            code: string;
            /** Field */
            field: string;
            /** Message */
            message: string;
        };
        /**
         * ProgressEvent
         * @description One line of the POST /api/v2/analyses/stream response (NDJSON).
         */
        ProgressEvent: {
            /** Agent */
            agent: string | null;
            /** @description error: why the run failed; always the last line on failure. */
            error: components["schemas"]["ErrorInfo"] | null;
            /**
             * Http Status
             * @description error: the status the non-streaming endpoint would return.
             */
            http_status: number | null;
            /**
             * Name
             * @description started: the step that began.
             */
            name: string | null;
            /** @description run: the finished run; always the last line on success. */
            run: components["schemas"]["AnalysisRun"] | null;
            /** @description step: a step that finished, as it appears in the run. */
            step: components["schemas"]["StepEvent"] | null;
            /**
             * Type
             * @enum {string}
             */
            type: "started" | "step" | "run" | "error";
        };
        /** Provenance */
        Provenance: {
            /** Api Calls */
            api_calls: string[];
            /** Backend */
            backend: string;
            /**
             * Cached
             * @default false
             */
            cached: boolean;
            /** Coverage */
            coverage: number | null;
            /** Duration Ms */
            duration_ms: number;
            /** Query Id */
            query_id: string | null;
            /** Query Params */
            query_params: string[];
            /**
             * Retrieved At
             * Format: date-time
             */
            retrieved_at: string;
            /** Row Count */
            row_count: number;
            /** Snapshot Date */
            snapshot_date: string | null;
            /**
             * Source
             * @enum {string}
             */
            source: "bangumi" | "imdb";
            /** Tables */
            tables: string[];
            /**
             * Truncated
             * @default false
             */
            truncated: boolean;
        };
        /** RunUsage */
        RunUsage: {
            /**
             * By Agent
             * @description Which model served each agent's calls.
             */
            by_agent: components["schemas"]["ModelUse"][];
            /**
             * Input Tokens
             * @default 0
             */
            input_tokens: number;
            /**
             * Llm Calls
             * @default 0
             */
            llm_calls: number;
            /**
             * Models
             * @description Distinct models that served calls in this run.
             */
            models: string[];
            /**
             * Output Tokens
             * @default 0
             */
            output_tokens: number;
            /**
             * Total Ms
             * @default 0
             */
            total_ms: number;
        };
        /** SeasonRef */
        SeasonRef: {
            /**
             * Season
             * @enum {string}
             */
            season: "winter" | "spring" | "summer" | "fall";
            /**
             * Year
             * @description Calendar year of the anime season, e.g. 2025.
             */
            year: number;
        };
        /** SourceCapabilities */
        SourceCapabilities: {
            /** Attribution */
            attribution: string | null;
            /** Available */
            available: boolean;
            /** Backend */
            backend: string;
            /** Cohort Dimensions */
            cohort_dimensions: ("season" | "year_range" | "title_type" | "genre")[];
            /** Data As Of */
            data_as_of: string | null;
            /** Default Min Votes */
            default_min_votes: number;
            /** Description */
            description: string;
            /** Display Name */
            display_name: string;
            /** Example Questions */
            example_questions: string[];
            /** Genres */
            genres: string[];
            /** Max Cohorts */
            max_cohorts: number;
            /** Max Items Per Cohort */
            max_items_per_cohort: number;
            /** Metrics */
            metrics: components["schemas"]["MetricDef"][];
            /** Min Votes Options */
            min_votes_options: number[] | null;
            /** Notes */
            notes: string[];
            /** Operations */
            operations: ("cohort_compare" | "rating_distribution" | "trend" | "top_titles" | "score_popularity_gap")[];
            /**
             * Source
             * @enum {string}
             */
            source: "bangumi" | "imdb";
            /** Title Types */
            title_types: string[];
            /** Trend By */
            trend_by: ("year" | "decade" | "season")[];
            /** Unavailable Reason */
            unavailable_reason: string | null;
            /** Year Max */
            year_max: number | null;
            /** Year Min */
            year_min: number | null;
        };
        /** StepEvent */
        StepEvent: {
            /** Agent */
            agent: string | null;
            /** Detail */
            detail: string | null;
            /** Duration Ms */
            duration_ms: number;
            /** Name */
            name: string;
            /** Seq */
            seq: number;
            /**
             * Status
             * @enum {string}
             */
            status: "ok" | "error" | "skipped";
        };
        /** TableSpec */
        TableSpec: {
            /** Columns */
            columns: string[];
            /** Evidence Ids */
            evidence_ids: string[];
            /** Rows */
            rows: (string | number | null)[][];
            /** Table Id */
            table_id: string;
            /** Title */
            title: string;
        };
        /** ValidatedFinding */
        ValidatedFinding: {
            /** Critic Reason */
            critic_reason: string | null;
            /** Critic Support */
            critic_support: ("supported" | "partially_supported" | "unsupported") | null;
            /** Evidence Ids */
            evidence_ids: string[];
            /** Finding Id */
            finding_id: string;
            /**
             * Numeric Check
             * @enum {string}
             */
            numeric_check: "verified" | "mismatch" | "no_numbers" | "uncited";
            /** Numeric Detail */
            numeric_detail: string | null;
            /** Statement */
            statement: string;
            /**
             * Status
             * @enum {string}
             */
            status: "evidence_backed" | "flagged";
        };
        /** ValidatedHypothesis */
        ValidatedHypothesis: {
            /**
             * Confidence
             * @enum {string}
             */
            confidence: "low" | "medium";
            /** Critic Label */
            critic_label: ("plausible_untested" | "overreach" | "contradicted_by_evidence") | null;
            /** Critic Reason */
            critic_reason: string | null;
            /** Hypothesis Id */
            hypothesis_id: string;
            /** Rationale */
            rationale: string;
            /** Statement */
            statement: string;
            /**
             * Status
             * @enum {string}
             */
            status: "exploratory" | "flagged";
            /** Supporting Finding Ids */
            supporting_finding_ids: string[];
            /** Test Suggestion */
            test_suggestion: string;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    create_analysis_api_v2_analyses_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AnalyzeRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AnalysisRun"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
            /** @description Unprocessable Entity */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
            /** @description Too Many Requests */
            429: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
            /** @description Bad Gateway */
            502: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
            /** @description Gateway Timeout */
            504: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
        };
    };
    stream_analysis_api_v2_analyses_stream_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AnalyzeRequest"];
            };
        };
        responses: {
            /** @description NDJSON: one ProgressEvent per line, ending with a run or an error event. */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProgressEvent"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
            /** @description Unprocessable Entity */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
            /** @description Too Many Requests */
            429: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
            /** @description Bad Gateway */
            502: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
            /** @description Gateway Timeout */
            504: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
        };
    };
    get_analysis_api_v2_analyses__run_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AnalysisRun"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
            /** @description Unprocessable Entity */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
            /** @description Too Many Requests */
            429: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
            /** @description Bad Gateway */
            502: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
            /** @description Gateway Timeout */
            504: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
        };
    };
    list_sources_api_v2_sources_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SourceCapabilities"][];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
            /** @description Unprocessable Entity */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
            /** @description Too Many Requests */
            429: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
            /** @description Bad Gateway */
            502: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
            /** @description Gateway Timeout */
            504: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorBody"];
                };
            };
        };
    };
    health_health_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: string;
                    };
                };
            };
        };
    };
}
