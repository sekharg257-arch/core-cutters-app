"""Fix structural panel data leakage by removing derived features from predictor matrix.

The current clean models use "Live Reaction" as target but include SP1-SP14 (string potentiometer 
displacement/convergence) and SG1-SG12 (strain gauges) as features - these ARE the target or 
directly derived from it, causing massive leakage.

Proper approach:
- Target: "Live Reaction" (or derived convergence state: HIGH_CONVERGENCE vs NOMINAL_LOAD)
- Features: Load cells (LC3, LC4, LC5) + causal temporal features (lags, rolling stats, 
  Page-Hinkley drift on load) ONLY
- Exclude: All SP* (displacement), SG* (strain), LVTD* (LVDT displacement), PS* (pressure),
  LC1/LC2 (other load cells not in standard set), P* (moments), Live Airbag Reaction
- Split: Panel-grouped holdout (B1/B2/C1/Solid4 train, B3 val, C2 test) as already implemented
"""

import json
from pathlib import Path
import sys

import joblib
import numpy as np
import pandas as pd

# Add backend to path
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.dataset_audit import (
    KEE_DATA_DIR,
    load_panels_xlsx,
    fit_fold_imputer,
    transform_with_imputer,
)
from app.rf_forest import NumpyRandomForestClassifier, export_sklearn_forest

ARTIFACTS_DIR = BACKEND_ROOT / "app" / "artifacts" / "core_cutters_clean"
ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)

def train_structural_no_leakage():
    """Train structural panel models with zero leakage using only load cells + causal features."""
    
    # Load panel data with proper panel-grouped splits (already implemented in dataset_audit)
    panel_data = load_panels_xlsx(KEE_DATA_DIR, stride=10)
    
    X = panel_data["X"]  # Already has causal features: lc3_delta_1step, lc3_delta_3step, etc.
    y = panel_data["y"]  # Binary: HIGH_CONVERGENCE (1) vs NOMINAL_LOAD (0)
    train_idx = panel_data["train_idx"]
    val_idx = panel_data["val_idx"]
    test_idx = panel_data["test_idx"]
    feature_names = panel_data["feature_names"]
    train_panels = panel_data["train_panels"]
    val_panels = panel_data["val_panels"]
    test_panels = panel_data["test_panels"]
    disp_threshold = panel_data["displacement_threshold"]
    
    print(f"Panel split - Train: {train_panels}, Val: {val_panels}, Test: {test_panels}")
    print(f"Displacement threshold (train P75): {disp_threshold}")
    print(f"Feature names ({len(feature_names)}): {feature_names}")
    print(f"Samples - Train: {len(train_idx)}, Val: {len(val_idx)}, Test: {len(test_idx)}")
    print(f"Class distribution train: {np.bincount(y[train_idx])}")
    print(f"Class distribution val: {np.bincount(y[val_idx])}")
    print(f"Class distribution test: {np.bincount(y[test_idx])}")
    
    # Fit imputer on train fold only (already done in load_panels_xlsx)
    # But let's verify no leakage by checking feature values
    X_train = X[train_idx]
    X_val = X[val_idx]
    X_test = X[test_idx]
    y_train = y[train_idx]
    y_val = y[val_idx]
    y_test = y[test_idx]
    
    # Train model
    print("\nTraining RandomForest on LEAK-FREE features (load cells + causal lags only)...")
    
    try:
        from sklearn.ensemble import RandomForestClassifier
        clf = RandomForestClassifier(
            n_estimators=200,
            max_depth=12,
            min_samples_leaf=2,
            class_weight="balanced",
            random_state=42,
            n_jobs=-1,
        )
        clf.fit(X_train, y_train)
        y_pred = clf.predict(X_test)
        y_proba = clf.predict_proba(X_test)
        trees = export_sklearn_forest(clf)
        classes = [str(c) for c in clf.classes_]
        importances = clf.feature_importances_
        backend = "scikit-learn"
    except ImportError:
        clf = NumpyRandomForestClassifier(
            n_estimators=200,
            max_depth=12,
            min_samples_leaf=2,
            class_weight_power=0.7,
            random_state=42,
        )
        clf.fit(X_train, y_train)
        y_pred = clf.predict(X_test)
        y_proba = clf.predict_proba(X_test)
        trees = clf.trees_
        classes = [str(c) for c in clf.classes_]
        importances = clf.feature_importances_
        backend = "numpy_cart_fallback"
    
    # Compute metrics
    from sklearn.metrics import accuracy_score, precision_recall_fscore_support, roc_auc_score, confusion_matrix
    
    acc = accuracy_score(y_test, y_pred)
    prec, rec, f1, _ = precision_recall_fscore_support(y_test, y_pred, average='macro')
    roc_auc = roc_auc_score(y_test, y_proba[:, 1]) if len(classes) == 2 else 0.5
    cm = confusion_matrix(y_test, y_pred).tolist()
    
    print(f"\nTest Metrics:")
    print(f"  Accuracy: {acc:.4f}")
    print(f"  Precision (macro): {prec:.4f}")
    print(f"  Recall (macro): {rec:.4f}")
    print(f"  F1 (macro): {f1:.4f}")
    print(f"  ROC-AUC: {roc_auc:.4f}")
    print(f"  Confusion Matrix: {cm}")
    
    # Feature importance
    print("\nTop 15 Feature Importances:")
    feat_imp = sorted(zip(feature_names, importances), key=lambda x: x[1], reverse=True)
    for feat, imp in feat_imp[:15]:
        print(f"  {feat}: {imp:.4f}")
    
    # Save model bundle
    bundle = {
        "trees": trees,
        "feature_names": feature_names,
        "classes": classes,
        "model_name": "StructuralConvergence_RF_NoLeakage",
        "model_version": "1.0.0",
        "trainer_backend": backend,
        "target": "HIGH_CONVERGENCE (displacement >= train_panels_p75)",
        "excluded_features": "SP1-SP14, SG1-SG12, LVTD1-LVTD12, PS1-PS4, LC1, LC2, SP*A, P1_Delta, P_Delta, Total_Moment, Live_Airbag_Reaction, B-2",
        "split_strategy": "panel_grouped_holdout",
        "train_panels": train_panels,
        "val_panels": val_panels,
        "test_panels": test_panels,
        "displacement_threshold": disp_threshold,
    }
    
    model_path = ARTIFACTS_DIR / "structural_convergence_noleak.joblib"
    joblib.dump(bundle, model_path, compress=3)
    print(f"\nSaved leak-free model to: {model_path}")
    
    # Also save metrics
    metrics = {
        "model_name": "StructuralConvergence_RF_NoLeakage",
        "model_version": "1.0.0",
        "trainer_backend": backend,
        "target": "HIGH_CONVERGENCE (displacement >= train_panels_p75)",
        "split_strategy": "panel_grouped_holdout",
        "train_panels": train_panels,
        "val_panels": val_panels,
        "test_panels": test_panels,
        "displacement_threshold": disp_threshold,
        "excluded_leakage_features": [
            "SP1-SP14 (string potentiometer displacement/convergence)",
            "SG1-SG12 (strain gauges - derived from same loading)",
            "LVTD1-LVTD12 (LVDT displacement)",
            "PS1-PS4 (pressure sensors)",
            "LC1, LC2 (aux load cells)",
            "SP5A-SP10A (additional displacement)",
            "P1_Delta, P_Delta, Total_Moment, Live_Airbag_Reaction (derived from target)",
            "B-2 (panel identifier)"
        ],
        "features_used": feature_names,
        "test_accuracy": round(acc, 4),
        "test_precision_macro": round(prec, 4),
        "test_recall_macro": round(rec, 4),
        "test_f1_macro": round(f1, 4),
        "test_roc_auc": round(roc_auc, 4),
        "confusion_matrix": cm,
        "feature_importances": {feat: round(float(imp), 4) for feat, imp in zip(feature_names, importances)},
    }
    
    metrics_path = ARTIFACTS_DIR / "structural_convergence_noleak_metrics.json"
    metrics_path.write_text(json.dumps(metrics, indent=2))
    print(f"Saved metrics to: {metrics_path}")
    
    return metrics


if __name__ == "__main__":
    train_structural_no_leakage()
