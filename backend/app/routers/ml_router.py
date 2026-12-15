"""Active learning ML retraining, model metrics, and ESP32 TinyML C++ header export."""

from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
from typing import Any

from fastapi import APIRouter, Depends, Response
import joblib
import numpy as np
from sqlalchemy.orm import Session

from ..database import get_db
from ..ml_engine import (
    ARTIFACTS_DIR,
    _load_rf_bundle,
    get_clean_models_status,
    get_dataset_audit_report,
    get_model_metrics,
    get_real_dataset_metrics,
)
from ..models import AlertFeedback, AlertRecord, TelemetryRecord, User
from ..pipeline import record_audit
from ..rf_forest import NumpyRandomForestClassifier, export_sklearn_forest
from ..security import get_current_user, require_roles

BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from scripts.train_rf_model import (  # noqa: E402
    CLASSES,
    NEUTRAL_DEFAULTS,
    RF_FEATURES,
    _compute_metrics,
    _stratified_split,
    generate_synthetic_dataset,
)

router = APIRouter(prefix="/api/v1/ml", tags=["ML & Active Learning"])


@router.get("/metrics")
def read_ml_metrics(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    feedback_count = (
        db.query(AlertFeedback)
        .filter(AlertFeedback.org_id == current_user.org_id)
        .count()
    )
    return {
        "metrics": get_model_metrics(),
        "real_dataset_metrics": get_real_dataset_metrics(),
        "dataset_audit": get_dataset_audit_report(),
        "clean_models_status": get_clean_models_status(),
        "feedback_samples": feedback_count,
    }


def _collect_feedback_samples(db: Session, org_id: int) -> tuple[np.ndarray, np.ndarray]:
    feedbacks = (
        db.query(AlertFeedback)
        .filter(AlertFeedback.org_id == org_id, AlertFeedback.telemetry_id.is_not(None))
        .all()
    )
    X_rows: list[list[float]] = []
    y_rows: list[str] = []
    for fb in feedbacks:
        tel = db.query(TelemetryRecord).filter(TelemetryRecord.id == fb.telemetry_id).first()
        alert = db.query(AlertRecord).filter(AlertRecord.id == fb.alert_id).first()
        if tel is None:
            continue
        rd = json.loads(tel.readings_json)
        # Recompute accel_mag and gyro_mag if raw axes present
        if "accel_mag" not in rd and all(k in rd and rd[k] is not None for k in ("accel_x", "accel_y", "accel_z")):
            rd["accel_mag"] = math.sqrt(float(rd["accel_x"]) ** 2 + float(rd["accel_y"]) ** 2 + float(rd["accel_z"]) ** 2)
        if "gyro_mag" not in rd and all(k in rd and rd[k] is not None for k in ("gyro_x", "gyro_y", "gyro_z")):
            rd["gyro_mag"] = math.sqrt(float(rd["gyro_x"]) ** 2 + float(rd["gyro_y"]) ** 2 + float(rd["gyro_z"]) ** 2)

        vec = [
            float(rd[f]) if isinstance(rd.get(f), (int, float)) and not isinstance(rd.get(f), bool) else NEUTRAL_DEFAULTS[f]
            for f in RF_FEATURES
        ]
        if fb.label == "FALSE_ALARM":
            label = "SAFE"
        elif alert is not None and alert.severity in ("WARNING", "CRITICAL"):
            label = alert.severity
        else:
            label = "WARNING"
        X_rows.append(vec)
        y_rows.append(label)

    if not X_rows:
        return np.empty((0, len(RF_FEATURES)), dtype=float), np.empty((0,), dtype=str)
    return np.asarray(X_rows, dtype=float), np.asarray(y_rows)


@router.post("/retrain")
def retrain_rf_with_feedback(
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    """Merge verified operator feedback, retrain RF, and hot-swap only if F1 improves."""
    active_metrics = get_model_metrics()
    active_f1 = float(active_metrics.get("f1_macro", 0.0))

    X_base, y_base = generate_synthetic_dataset(samples_per_class=600, seed=42)
    X_fb, y_fb = _collect_feedback_samples(db, current_user.org_id)
    if len(y_fb) > 0:
        X = np.vstack([X_base, X_fb])
        y = np.concatenate([y_base, y_fb])
    else:
        X, y = X_base, y_base

    X_train, X_test, y_train, y_test = _stratified_split(X, y, test_size=0.20, seed=42)
    present_labels = [c for c in CLASSES if c in set(y)]

    backend_used = "scikit-learn"
    try:
        from sklearn.ensemble import RandomForestClassifier  # type: ignore

        clf = RandomForestClassifier(
            n_estimators=120,
            max_depth=12,
            min_samples_leaf=2,
            class_weight="balanced",
            random_state=42,
            n_jobs=-1,
        )
        clf.fit(X_train, y_train)
        y_pred = clf.predict(X_test)
        trees = export_sklearn_forest(clf)
        classes = [str(c) for c in clf.classes_]
        importances = clf.feature_importances_
    except ImportError:
        backend_used = "numpy_cart_fallback"
        clf = NumpyRandomForestClassifier(
            n_estimators=120,
            max_depth=12,
            min_samples_leaf=2,
            random_state=42,
        )
        clf.fit(X_train, y_train)
        y_pred = clf.predict(X_test)
        trees = clf.trees_
        classes = [str(c) for c in clf.classes_]
        importances = clf.feature_importances_

    acc, prec, rec, new_f1, cm = _compute_metrics(y_test, y_pred, present_labels)
    new_f1_rounded = round(new_f1, 4)

    swapped = new_f1_rounded > active_f1
    new_metrics = {
        "model_name": "RandomForestClassifier",
        "hybrid_model_name": "Hybrid RF + IsolationForest",
        "model_version": "3.0.0",
        "trainer_backend": backend_used,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "data_source": f"active_learning(+{len(y_fb)}_feedback)",
        "total_samples": int(len(y)),
        "train_samples": int(len(y_train)),
        "test_samples": int(len(y_test)),
        "accuracy": round(acc, 4),
        "precision_macro": round(prec, 4),
        "recall_macro": round(rec, 4),
        "f1_macro": new_f1_rounded,
        "labels": present_labels,
        "confusion_matrix": cm,
        "feature_importances": {
            feat: round(float(imp), 4)
            for feat, imp in zip(RF_FEATURES, importances)
        },
    }

    if swapped:
        bundle = {
            "trees": trees,
            "feature_names": list(RF_FEATURES),
            "classes": classes,
            "neutral_defaults": dict(NEUTRAL_DEFAULTS),
            "model_name": "Hybrid RF + IsolationForest",
            "model_version": "3.0.0",
            "trainer_backend": backend_used,
        }
        try:
            ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
            joblib.dump(bundle, ARTIFACTS_DIR / "rf_mine_model.joblib", compress=3)
            (ARTIFACTS_DIR / "model_metrics.json").write_text(json.dumps(new_metrics, indent=2), encoding="utf-8")
        except OSError:
            tmp_dir = Path("/tmp/core_cutters_artifacts")
            tmp_dir.mkdir(parents=True, exist_ok=True)
            joblib.dump(bundle, tmp_dir / "rf_mine_model.joblib", compress=3)
            (tmp_dir / "model_metrics.json").write_text(json.dumps(new_metrics, indent=2), encoding="utf-8")
        _load_rf_bundle.cache_clear()
        get_model_metrics.cache_clear()

    record_audit(
        db,
        actor_username=current_user.username,
        actor_role=current_user.role,
        action="ML_RETRAIN_ATTEMPT",
        target="rf_mine_model",
        details=f"swapped={swapped}, active_f1={active_f1}, new_f1={new_f1_rounded}, feedback={len(y_fb)}",
        org_id=current_user.org_id,
    )
    return {
        "retrained": True,
        "swapped": swapped,
        "active_f1": active_f1,
        "new_f1": new_f1_rounded,
        "feedback_samples_used": int(len(y_fb)),
        "metrics": new_metrics if swapped else active_metrics,
    }


def _tree_to_c_fn(tree: dict[str, Any], fn_index: int, classes: list[str], max_depth: int = 5) -> str:
    left = tree["children_left"]
    right = tree["children_right"]
    feat = tree["feature"]
    thresh = tree["threshold"]
    probs = tree["probs"]
    cls_to_code = {"SAFE": 0, "WARNING": 1, "CRITICAL": 2}

    lines = [f"static inline int rf_tree_{fn_index}(const float f[10]) {{"]

    def _emit(node: int, depth: int, indent: str) -> None:
        if left[node] == -1 or depth >= max_depth:
            best_idx = int(np.argmax(probs[node]))
            best_cls = str(classes[best_idx]) if best_idx < len(classes) else "SAFE"
            lines.append(f"{indent}return {cls_to_code.get(best_cls, 0)};")
            return
        lines.append(f"{indent}if (f[{int(feat[node])}] <= {float(thresh[node]):.4f}f) {{")
        _emit(int(left[node]), depth + 1, indent + "  ")
        lines.append(f"{indent}}} else {{")
        _emit(int(right[node]), depth + 1, indent + "  ")
        lines.append(f"{indent}}}")

    _emit(0, 0, "  ")
    lines.append("}")
    return "\n".join(lines)


@router.get("/export-esp32-header")
def export_esp32_tinyml_header(current_user: User = Depends(get_current_user)):
    """Export standalone C++ decision-tree header for offline ESP32 failsafe alerts."""
    bundle = _load_rf_bundle()
    trees = (bundle["trees"][:5] if bundle else [])
    classes = list(bundle["classes"]) if bundle else ["SAFE", "WARNING", "CRITICAL"]

    header_parts = [
        "// Auto-generated CORE CUTTERS TinyML Failsafe Header",
        "// Features[10]: 0=mq4_adc, 1=mq135_adc, 2=mq2_adc, 3=temp_c, 4=humidity_pct,",
        "//               5=piezo_adc, 6=hx711_raw, 7=distance_cm, 8=accel_mag, 9=gyro_mag",
        "// Returns: 0 = SAFE, 1 = WARNING, 2 = CRITICAL",
        "#ifndef CORE_CUTTERS_TINYML_H",
        "#define CORE_CUTTERS_TINYML_H",
        "",
    ]
    for idx, t in enumerate(trees):
        header_parts.append(_tree_to_c_fn(t, idx, classes, max_depth=5))
        header_parts.append("")

    header_parts.append("static inline int predict_hazard_class(const float features[10]) {")
    if trees:
        header_parts.append("  int votes[3] = {0, 0, 0};")
        for idx in range(len(trees)):
            header_parts.append(f"  votes[rf_tree_{idx}(features)]++;")
        header_parts.append("  if (votes[2] >= votes[1] && votes[2] >= votes[0]) return 2;")
        header_parts.append("  if (votes[1] >= votes[0]) return 1;")
        header_parts.append("  return 0;")
    else:
        header_parts.append("  if (features[0] >= 1950.0f || features[5] >= 1850.0f) return 2;")
        header_parts.append("  if (features[0] >= 1150.0f || features[5] >= 850.0f) return 1;")
        header_parts.append("  return 0;")
    header_parts.append("}")
    header_parts.append("#endif // CORE_CUTTERS_TINYML_H")

    return Response(
        content="\n".join(header_parts) + "\n",
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=core_cutters_tinyml.h"},
    )
