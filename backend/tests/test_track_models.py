"""Test that the model scores are saved in MLflow."""

from pathlib import Path

import mlflow
import pandas as pd
import pytest

from app.ml.evaluate import Score
from evals import track_models


def test_saves_one_run_per_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    errors = {"Baseline": 20.0, "XGBoost": 10.0, "Prophet": 15.0}

    def fake_evaluate(model: str, series: None, horizon: int) -> Score:
        error = errors[model]
        return Score(error, error, error, 4, pd.DataFrame())

    # The real models are slow, and other tests cover them.
    monkeypatch.setattr(track_models, "MODELS", {name: name for name in errors})
    monkeypatch.setattr(track_models, "load_sample", lambda frequency: None)
    monkeypatch.setattr(track_models, "evaluate", fake_evaluate)

    best = track_models.track("a test", tmp_path / "mlflow.db")
    assert best == {"day": "XGBoost", "week": "XGBoost", "month": "XGBoost"}

    runs = mlflow.search_runs(experiment_names=[track_models.EXPERIMENT])
    assert len(runs) == 9  # 3 models for day, week and month
    chosen = runs[runs["tags.chosen"] == "True"]
    assert set(chosen["params.model"]) == {"XGBoost"}
    assert set(chosen["metrics.error_percent"]) == {10.0}
    assert set(chosen["params.max_depth"]) == {"3"}
    assert set(runs["tags.note"]) == {"a test"}
