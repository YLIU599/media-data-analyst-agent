"""Checks on the job definition in databricks.yml, without a workspace."""

from __future__ import annotations

from pathlib import Path

import yaml

BUNDLE = Path(__file__).resolve().parents[2] / "databricks.yml"


def _jobs() -> dict:
    return yaml.safe_load(BUNDLE.read_text(encoding="utf-8"))["resources"]["jobs"]


def test_job_parameters_do_not_shadow_task_parameters():
    # Databricks passes job parameters to every task and lets them override task parameters with
    # the same name. A job parameter `snapshot_date` once replaced the date the land task hands to
    # bronze with an empty string.
    for name, job in _jobs().items():
        job_params = {p["name"] for p in job.get("parameters", [])}
        for task in job["tasks"]:
            task_params = set((task.get("notebook_task") or {}).get("base_parameters", {}))
            assert not job_params & task_params, (name, task["task_key"], job_params & task_params)


def test_load_tasks_take_the_date_from_the_land_task():
    for job in _jobs().values():
        for task in job["tasks"]:
            params = (task.get("notebook_task") or {}).get("base_parameters", {})
            if params.get("stage") in ("bronze", "silver", "gold"):
                assert params["snapshot_date"] == "{{tasks.land.values.snapshot_date}}", task["task_key"]
