"""Scores every forecasting model on the sample sales and saves the results in MLflow.

Run it from the backend folder after you change a model:
python -m evals.track_models "what you changed"

Then compare the runs in the browser:
python -m mlflow ui --backend-store-uri sqlite:///data/mlflow.db --port 5001
"""

import sys
from pathlib import Path

import mlflow

from app.config import BACKEND_DIR
from app.ml.evaluate import DEFAULT_HORIZON, Score, evaluate
from app.ml.forecast import MODELS, XGBOOST, choose_model
from app.ml.timeseries import CODES, Frequency, load_sample
from app.ml.xgboost_model import SETTINGS

DATABASE = BACKEND_DIR / "data" / "mlflow.db"
EXPERIMENT = "sales-forecast"


def track(note: str = "", database: Path = DATABASE) -> dict[Frequency, str]:
    """Save one run per model and frequency. Return the best model of each."""
    database.parent.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(f"sqlite:///{database.as_posix()}")
    if mlflow.get_experiment_by_name(EXPERIMENT) is None:
        files = database.with_name("mlflow_files").as_uri()
        mlflow.create_experiment(EXPERIMENT, artifact_location=files)
    mlflow.set_experiment(EXPERIMENT)

    best = {}
    for frequency in CODES:
        series, horizon = load_sample(frequency), DEFAULT_HORIZON[frequency]
        scores = {name: evaluate(m, series, horizon) for name, m in MODELS.items()}
        best[frequency] = choose_model(scores)
        for name, score in scores.items():
            _save(name, score, frequency, horizon, name == best[frequency], note)
    return best


def _save(
    name: str, score: Score, frequency: str, horizon: int, chosen: bool, note: str
) -> None:
    """Save the settings and the errors of one model as one MLflow run."""
    with mlflow.start_run(run_name=f"{frequency} - {name}", description=note or None):
        mlflow.set_tags({"chosen": chosen, "note": note})
        mlflow.log_params(
            {
                "model": name,
                "frequency": frequency,
                "horizon": horizon,
                "test_rounds": score.rounds,
                **(SETTINGS if name == XGBOOST else {}),
            }
        )
        mlflow.log_metrics(
            {
                "mae": score.mae,
                "rmse": score.rmse,
                "error_percent": score.error_percent,
            }
        )


if __name__ == "__main__":
    for frequency, winner in track(" ".join(sys.argv[1:])).items():
        print(f"{frequency:<6} best model: {winner}")
    print(f"Saved in {DATABASE}")
