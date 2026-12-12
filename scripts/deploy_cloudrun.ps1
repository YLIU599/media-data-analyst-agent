# Build with Cloud Build and deploy to Cloud Run. Secrets come from Secret Manager; nothing secret
# is passed on the command line. Run from the repository root after `gcloud auth login`.
#
#   ./scripts/deploy_cloudrun.ps1 -Project my-project [-Service media-data-analyst-agent] [-ImdbBackend databricks]
#
# The critic and the rate-limit fallback default to DeepSeek; its key is read from the Secret Manager
# secret deepseek-api-key. Pass -CriticModel "" -FallbackModel "" to run every role on Gemini.
param(
  [Parameter(Mandatory = $true)][string]$Project,
  [string]$Service = "media-data-analyst-agent",
  [string]$Region = "us-central1",
  [ValidateSet("duckdb", "databricks")][string]$ImdbBackend = "duckdb",
  [string]$DatabricksHost = "",
  [string]$DatabricksHttpPath = "",
  [string]$CriticModel = "deepseek/deepseek-flash",
  [string]$FallbackModel = "deepseek/deepseek-flash"
)
# gcloud writes progress to stderr, so rely on exit codes rather than ErrorActionPreference.
$ErrorActionPreference = "Continue"
$image = "$Region-docker.pkg.dev/$Project/cloud-run-source-deploy/$Service"

gcloud builds submit --project $Project --tag $image .
if ($LASTEXITCODE -ne 0) { throw "Cloud Build failed" }

$envVars = @(
  "APP_ENV=prod",
  "AGENT_MODEL=vertex_ai/gemini-3.5-flash",
  "VERTEX_PROJECT=$Project",
  "VERTEX_LOCATION=global",
  "IMDB_BACKEND=$ImdbBackend",
  "RATE_LIMIT_ENABLED=true"
)
$secrets = @()
if ($CriticModel) { $envVars += "MODEL_CRITIC=$CriticModel" }
if ($FallbackModel) { $envVars += "MODEL_FALLBACK=$FallbackModel" }
if ("$CriticModel $FallbackModel" -match "deepseek/") { $secrets += "DEEPSEEK_API_KEY=deepseek-api-key:latest" }
if ($ImdbBackend -eq "databricks") {
  $envVars += @("DATABRICKS_SERVER_HOSTNAME=$DatabricksHost", "DATABRICKS_HTTP_PATH=$DatabricksHttpPath", "IMDB_FALLBACK_TO_LOCAL=false")
  $secrets += "DATABRICKS_TOKEN=databricks-token:latest"
}

$deployArgs = @(
  "run", "deploy", $Service, "--project", $Project, "--region", $Region, "--image", $image,
  "--allow-unauthenticated", "--cpu-boost", "--max-instances", "1", "--min-instances", "0",
  "--memory", "1Gi", "--timeout", "300", "--set-env-vars", ($envVars -join ",")
)
if ($secrets.Count) { $deployArgs += @("--set-secrets", ($secrets -join ",")) }
gcloud @deployArgs
if ($LASTEXITCODE -ne 0) { throw "Cloud Run deploy failed" }

