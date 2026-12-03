"""Portable Random Forest tree serialization & pure-NumPy inference/training.

Allows scikit-learn RandomForestClassifier models (when sklearn is available) and
pure-NumPy CART Random Forests (when OS Application Control blocks sklearn .pyd DLLs)
to share an identical joblib artifact format and fast NumPy inference path.
"""

from __future__ import annotations

from typing import Any
import numpy as np


def export_sklearn_forest(clf: Any) -> list[dict[str, Any]]:
    """Extract portable NumPy arrays from a fitted sklearn RandomForestClassifier."""
    trees: list[dict[str, Any]] = []
    for est in clf.estimators_:
        t = est.tree_
        # Normalize leaf/node class counts into probabilities
        raw_val = t.value[:, 0, :].astype(float)
        row_sums = np.maximum(raw_val.sum(axis=1, keepdims=True), 1.0)
        probs = raw_val / row_sums
        trees.append(
            {
                "children_left": t.children_left.astype(np.int32),
                "children_right": t.children_right.astype(np.int32),
                "feature": t.feature.astype(np.int32),
                "threshold": t.threshold.astype(np.float64),
                "probs": probs.astype(np.float64),
            }
        )
    return trees


def predict_forest_proba(trees: list[dict[str, Any]], X: np.ndarray) -> np.ndarray:
    """Evaluate a list of serialized CART trees on 2D array X -> shape (n_samples, n_classes)."""
    n_samples = X.shape[0]
    n_classes = trees[0]["probs"].shape[1]
    accum = np.zeros((n_samples, n_classes), dtype=np.float64)

    for tree in trees:
        left = tree["children_left"]
        right = tree["children_right"]
        feat = tree["feature"]
        thresh = tree["threshold"]
        probs = tree["probs"]

        for i in range(n_samples):
            node = 0
            row = X[i]
            while left[node] != -1:
                if row[feat[node]] <= thresh[node]:
                    node = int(left[node])
                else:
                    node = int(right[node])
            accum[i] += probs[node]

    accum /= max(1, len(trees))
    return accum


class NumpyRandomForestClassifier:
    """Pure-NumPy Gini-impurity CART Random Forest Classifier (sklearn-compatible fallback)."""

    def __init__(
        self,
        n_estimators: int = 100,
        max_depth: int = 12,
        min_samples_leaf: int = 2,
        random_state: int = 42,
    ) -> None:
        self.n_estimators = n_estimators
        self.max_depth = max_depth
        self.min_samples_leaf = min_samples_leaf
        self.random_state = random_state
        self.classes_: np.ndarray = np.array([])
        self.trees_: list[dict[str, Any]] = []
        self.feature_importances_: np.ndarray = np.array([])

    def _fit_single_tree(
        self,
        X: np.ndarray,
        y_idx: np.ndarray,
        n_classes: int,
        class_weights: np.ndarray,
        rng: np.random.Generator,
        imp_accum: np.ndarray,
    ) -> dict[str, Any]:
        children_left: list[int] = []
        children_right: list[int] = []
        feature: list[int] = []
        threshold: list[float] = []
        probs: list[np.ndarray] = []

        n_features = X.shape[1]
        max_feats = max(1, int(np.sqrt(n_features)))

        def _weighted_counts(yi: np.ndarray) -> np.ndarray:
            counts = np.bincount(yi, weights=class_weights[yi], minlength=n_classes)
            return counts.astype(np.float64)

        def _gini(counts: np.ndarray) -> float:
            total = float(np.sum(counts))
            if total <= 0.0:
                return 0.0
            p = counts / total
            return 1.0 - float(np.sum(p * p))

        def _build(idx: np.ndarray, depth: int) -> int:
            node_id = len(children_left)
            children_left.append(-1)
            children_right.append(-1)
            feature.append(-2)
            threshold.append(-2.0)

            yi = y_idx[idx]
            counts = _weighted_counts(yi)
            total_w = float(np.sum(counts))
            probs.append(counts / max(total_w, 1.0))

            parent_gini = _gini(counts)
            if depth >= self.max_depth or len(idx) < 2 * self.min_samples_leaf or parent_gini <= 1e-9:
                return node_id

            best_gain = 0.0
            best_feat = -1
            best_thresh = 0.0
            best_left_mask: np.ndarray | None = None

            cand_feats = rng.choice(n_features, size=max_feats, replace=False)
            for f in cand_feats:
                col = X[idx, f]
                uniq = np.unique(col)
                if len(uniq) < 2:
                    continue
                if len(uniq) > 24:
                    qs = np.linspace(0.05, 0.95, 19)
                    cand_thresholds = np.unique(np.quantile(col, qs))
                else:
                    cand_thresholds = 0.5 * (uniq[:-1] + uniq[1:])

                for th in cand_thresholds:
                    left_mask = col <= th
                    n_left = int(np.sum(left_mask))
                    n_right = len(idx) - n_left
                    if n_left < self.min_samples_leaf or n_right < self.min_samples_leaf:
                        continue
                    c_left = _weighted_counts(yi[left_mask])
                    c_right = counts - c_left
                    w_left = float(np.sum(c_left))
                    w_right = total_w - w_left
                    if w_left <= 0 or w_right <= 0:
                        continue
                    gain = parent_gini - (w_left / total_w) * _gini(c_left) - (w_right / total_w) * _gini(c_right)
                    if gain > best_gain:
                        best_gain = gain
                        best_feat = int(f)
                        best_thresh = float(th)
                        best_left_mask = left_mask

            if best_feat == -1 or best_left_mask is None or best_gain <= 1e-9:
                return node_id

            imp_accum[best_feat] += best_gain * total_w
            feature[node_id] = best_feat
            threshold[node_id] = best_thresh
            left_id = _build(idx[best_left_mask], depth + 1)
            right_id = _build(idx[~best_left_mask], depth + 1)
            children_left[node_id] = left_id
            children_right[node_id] = right_id
            return node_id

        _build(np.arange(len(X)), 0)
        return {
            "children_left": np.asarray(children_left, dtype=np.int32),
            "children_right": np.asarray(children_right, dtype=np.int32),
            "feature": np.asarray(feature, dtype=np.int32),
            "threshold": np.asarray(threshold, dtype=np.float64),
            "probs": np.asarray(probs, dtype=np.float64),
        }

    def fit(self, X: np.ndarray, y: np.ndarray) -> "NumpyRandomForestClassifier":
        classes, y_idx = np.unique(y, return_inverse=True)
        self.classes_ = classes
        n_classes = len(classes)
        n_samples, n_features = X.shape

        # Balanced class weights
        raw_counts = np.bincount(y_idx, minlength=n_classes).astype(np.float64)
        class_weights = n_samples / (n_classes * np.maximum(raw_counts, 1.0))

        rng = np.random.default_rng(self.random_state)
        imp_accum = np.zeros(n_features, dtype=np.float64)
        self.trees_ = []

        for _ in range(self.n_estimators):
            boot_idx = rng.integers(0, n_samples, size=n_samples)
            tree = self._fit_single_tree(
                X[boot_idx],
                y_idx[boot_idx],
                n_classes,
                class_weights,
                rng,
                imp_accum,
            )
            self.trees_.append(tree)

        imp_sum = float(np.sum(imp_accum))
        self.feature_importances_ = imp_accum / imp_sum if imp_sum > 0 else np.full(n_features, 1.0 / n_features)
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        return predict_forest_proba(self.trees_, X)

    def predict(self, X: np.ndarray) -> np.ndarray:
        probs = self.predict_proba(X)
        return self.classes_[np.argmax(probs, axis=1)]
