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
        extra_trees: bool = False,
        class_weight_power: float = 1.0,
    ) -> None:
        self.n_estimators = n_estimators
        self.max_depth = max_depth
        self.min_samples_leaf = min_samples_leaf
        self.random_state = random_state
        self.extra_trees = extra_trees
        self.class_weight_power = class_weight_power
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
                if self.extra_trees and len(uniq) > 2:
                    lo, hi = float(uniq[0]), float(uniq[-1])
                    cand_thresholds = rng.uniform(lo, hi, size=min(12, len(uniq) - 1))
                elif len(uniq) > 28:
                    qs = np.linspace(0.03, 0.97, 28)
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

        # Balanced class weights (tempered via class_weight_power for high-skew datasets)
        raw_counts = np.bincount(y_idx, minlength=n_classes).astype(np.float64)
        base_weights = n_samples / (n_classes * np.maximum(raw_counts, 1.0))
        class_weights = np.power(base_weights, self.class_weight_power)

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


class NumpyExtraTreesClassifier(NumpyRandomForestClassifier):
    """Pure-NumPy Extremely Randomized Trees classifier."""

    def __init__(
        self,
        n_estimators: int = 100,
        max_depth: int = 12,
        min_samples_leaf: int = 2,
        random_state: int = 42,
        class_weight_power: float = 1.0,
    ) -> None:
        super().__init__(
            n_estimators=n_estimators,
            max_depth=max_depth,
            min_samples_leaf=min_samples_leaf,
            random_state=random_state,
            extra_trees=True,
            class_weight_power=class_weight_power,
        )


class NumpyGradientBoostingClassifier:
    """Lightweight pure-NumPy logistic Gradient Boosted Trees for binary/multiclass hazards."""

    def __init__(
        self,
        n_estimators: int = 60,
        learning_rate: float = 0.12,
        max_depth: int = 3,
        min_samples_leaf: int = 5,
        random_state: int = 42,
        class_weight_power: float = 0.55,
    ) -> None:
        self.n_estimators = n_estimators
        self.learning_rate = learning_rate
        self.max_depth = max_depth
        self.min_samples_leaf = min_samples_leaf
        self.random_state = random_state
        self.class_weight_power = class_weight_power
        self.classes_: np.ndarray = np.array([])
        self.base_score_: float = 0.0
        self.trees_: list[dict[str, Any]] = []

    def _fit_reg_tree(
        self,
        X: np.ndarray,
        residuals: np.ndarray,
        sample_weights: np.ndarray,
    ) -> dict[str, Any]:
        children_left: list[int] = []
        children_right: list[int] = []
        feature: list[int] = []
        threshold: list[float] = []
        values: list[float] = []
        n_features = X.shape[1]

        def _build(idx: np.ndarray, depth: int) -> int:
            nid = len(children_left)
            children_left.append(-1)
            children_right.append(-1)
            feature.append(-2)
            threshold.append(-2.0)

            r_sub = residuals[idx]
            w_sub = sample_weights[idx]
            w_sum = float(np.sum(w_sub)) or 1.0
            mean_val = float(np.sum(w_sub * r_sub) / w_sum)
            values.append(mean_val)

            if depth >= self.max_depth or len(idx) < 2 * self.min_samples_leaf:
                return nid

            total_sse = float(np.sum(w_sub * (r_sub - mean_val) ** 2))
            if total_sse <= 1e-9:
                return nid

            best_gain = 0.0
            best_f = -1
            best_th = 0.0
            s_total = float(np.sum(w_sub * r_sub))
            base_score = (s_total * s_total) / w_sum
            rng_node = np.random.default_rng(self.random_state + nid + depth * 97)
            max_feats = n_features if n_features <= 24 else min(n_features, max(10, 2 * int(np.sqrt(n_features))))
            cand_feats = (
                rng_node.choice(n_features, size=max_feats, replace=False)
                if n_features > max_feats
                else np.arange(n_features)
            )

            for f in cand_feats:
                col = X[idx, f]
                order = np.argsort(col, kind="mergesort")
                col_s = col[order]
                if col_s[-1] <= col_s[0] + 1e-12:
                    continue
                w_s = w_sub[order]
                wr_s = w_s * r_sub[order]
                cw = np.cumsum(w_s)
                cwr = np.cumsum(wr_s)

                valid_pos = np.where(col_s[:-1] < col_s[1:] - 1e-12)[0]
                if len(valid_pos) == 0:
                    continue
                valid_pos = valid_pos[
                    (valid_pos + 1 >= self.min_samples_leaf)
                    & (len(idx) - valid_pos - 1 >= self.min_samples_leaf)
                ]
                if len(valid_pos) == 0:
                    continue
                if len(valid_pos) > 28:
                    valid_pos = valid_pos[np.linspace(0, len(valid_pos) - 1, 28, dtype=int)]

                wl = cw[valid_pos]
                wr = w_sum - wl
                sl = cwr[valid_pos]
                sr = s_total - sl
                ok = (wl > 0.0) & (wr > 0.0)
                if not np.any(ok):
                    continue
                scores = np.where(ok, (sl * sl) / np.maximum(wl, 1e-12) + (sr * sr) / np.maximum(wr, 1e-12) - base_score, -1.0)
                top_i = int(np.argmax(scores))
                gain = float(scores[top_i])
                if gain > best_gain:
                    best_gain = gain
                    best_f = int(f)
                    pos = int(valid_pos[top_i])
                    best_th = float(0.5 * (col_s[pos] + col_s[pos + 1]))

            if best_f == -1 or best_gain <= 1e-9:
                return nid
            best_mask = X[idx, best_f] <= best_th
            feature[nid] = best_f
            threshold[nid] = best_th
            children_left[nid] = _build(idx[best_mask], depth + 1)
            children_right[nid] = _build(idx[~best_mask], depth + 1)
            return nid

        _build(np.arange(len(X)), 0)
        return {
            "children_left": np.asarray(children_left, dtype=np.int32),
            "children_right": np.asarray(children_right, dtype=np.int32),
            "feature": np.asarray(feature, dtype=np.int32),
            "threshold": np.asarray(threshold, dtype=np.float64),
            "values": np.asarray(values, dtype=np.float64),
        }

    @staticmethod
    def _predict_tree_vals(tree: dict[str, Any], X: np.ndarray) -> np.ndarray:
        left, right, feat, thresh, vals = (
            tree["children_left"],
            tree["children_right"],
            tree["feature"],
            tree["threshold"],
            tree["values"],
        )
        out = np.empty(len(X), dtype=np.float64)
        for i, row in enumerate(X):
            node = 0
            while left[node] != -1:
                node = int(left[node]) if row[feat[node]] <= thresh[node] else int(right[node])
            out[i] = vals[node]
        return out

    def fit(self, X: np.ndarray, y: np.ndarray) -> "NumpyGradientBoostingClassifier":
        classes, y_idx = np.unique(y, return_inverse=True)
        self.classes_ = classes
        if len(classes) != 2:
            # Delegate cleanly to balanced RF if >2 classes
            rf = NumpyRandomForestClassifier(n_estimators=self.n_estimators, max_depth=8, random_state=self.random_state)
            rf.fit(X, y)
            self._fallback_rf = rf
            return self
        self._fallback_rf = None

        y_bin = (y_idx == 1).astype(np.float64)
        pos_cnt = max(1.0, float(np.sum(y_bin == 1)))
        neg_cnt = max(1.0, float(np.sum(y_bin == 0)))
        imbalance_ratio = max(neg_cnt / pos_cnt, 1.0)
        pos_weight = float(np.power(imbalance_ratio, self.class_weight_power))
        weights = np.where(y_bin == 1, pos_weight, 1.0)
        weights = weights / np.mean(weights)

        p0 = float(np.clip(np.sum(weights * y_bin) / np.sum(weights), 1e-4, 1.0 - 1e-4))
        self.base_score_ = float(np.log(p0 / (1.0 - p0)))
        raw_pred = np.full(len(X), self.base_score_, dtype=np.float64)
        self.trees_ = []

        for _ in range(self.n_estimators):
            probs = 1.0 / (1.0 + np.exp(-np.clip(raw_pred, -20.0, 20.0)))
            res = y_bin - probs
            tree = self._fit_reg_tree(X, res, weights)
            self.trees_.append(tree)
            step = self._predict_tree_vals(tree, X)
            raw_pred += self.learning_rate * step
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        if getattr(self, "_fallback_rf", None) is not None:
            return self._fallback_rf.predict_proba(X)
        raw = np.full(len(X), self.base_score_, dtype=np.float64)
        for tree in self.trees_:
            raw += self.learning_rate * self._predict_tree_vals(tree, X)
        p1 = 1.0 / (1.0 + np.exp(-np.clip(raw, -20.0, 20.0)))
        p0 = 1.0 - p1
        return np.column_stack([p0, p1])

    def predict(self, X: np.ndarray) -> np.ndarray:
        probs = self.predict_proba(X)
        return self.classes_[np.argmax(probs, axis=1)]
