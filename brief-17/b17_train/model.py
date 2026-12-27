"""Scaler + logistic regression and histogram gradient boosting with nested group CV.

numpy, scikit-learn, skl2onnx, onnx and onnxruntime are imported inside functions.
"""
from b17_rules.classes import CLASSES

from . import features
from .splits import group_folds

SEEDS = {"cv": 20270101, "model": 0}
N_SPLITS = 5
# Order matters: a tie in the inner CV goes to the earlier candidate, so logistic regression wins.
CANDIDATES = (
    ("logreg", {"C": 0.1}), ("logreg", {"C": 1.0}), ("logreg", {"C": 10.0}),
    ("hgb", {"learning_rate": 0.05, "max_leaf_nodes": 15}),
    ("hgb", {"learning_rate": 0.05, "max_leaf_nodes": 31}),
    ("hgb", {"learning_rate": 0.1, "max_leaf_nodes": 15}),
    ("hgb", {"learning_rate": 0.1, "max_leaf_nodes": 31}),
)
FIXED = {"logreg": {"max_iter": 2000}, "hgb": {"max_iter": 100, "early_stopping": False}}
TARGET_OPSET = {"": 18, "ai.onnx.ml": 3}


def train_config() -> dict:
    """Everything that decides the training; its hash is train_config_sha256."""
    return {"candidates": [[kind, params] for kind, params in CANDIDATES], "fixed": FIXED,
            "n_splits": N_SPLITS, "seeds": SEEDS, "classes": list(CLASSES),
            "numeric_inputs": list(features.NUMERIC), "categorical_inputs": ["service"],
            "target_opset": TARGET_OPSET, "selection": "inner group CV accuracy"}


def _estimator(kind, params):
    if kind == "logreg":
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import StandardScaler
        return Pipeline([("scaler", StandardScaler()),
                         ("model", LogisticRegression(**params, **FIXED[kind]))])
    from sklearn.ensemble import HistGradientBoostingClassifier
    return HistGradientBoostingClassifier(**params, **FIXED[kind], random_state=SEEDS["model"])


def _probabilities(estimator, x):
    """Six columns in the order of CLASSES; a class absent from the fit has probability 0."""
    import numpy as np
    out = np.zeros((len(x), len(CLASSES)))
    out[:, estimator.classes_.astype(int)] = estimator.predict_proba(x)
    return out


def _select(x, y, groups):
    """Index of the best candidate by inner group CV."""
    import numpy as np
    folds = np.array(group_folds(groups, N_SPLITS, SEEDS["cv"] + 1))
    best, best_correct = 0, -1
    for index, (kind, params) in enumerate(CANDIDATES):
        correct = 0
        for fold in range(folds.max() + 1):
            fit, held = folds != fold, folds == fold
            estimator = _estimator(kind, params).fit(x[fit], y[fit])
            correct += int((_probabilities(estimator, x[held]).argmax(axis=1) == y[held]).sum())
        if correct > best_correct:
            best, best_correct = index, correct
    return best


def fit(x, y, groups):
    """Return (final estimator, its candidate, out-of-fold rows as (fold, probabilities))."""
    # The limit reaches only libraries that are loaded already, so both are imported before it.
    import sklearn.ensemble  # noqa: F401
    import sklearn.linear_model  # noqa: F401
    from threadpoolctl import threadpool_limits

    # One thread: on 3 000 rows the OpenMP threads of the boosting trees wait on each other (measured on
    # a loaded laptop with 8 cores: 3367 s by default, 702 s with OMP_NUM_THREADS=1, the same model.onnx).
    with threadpool_limits(limits=1):
        return _fit(x, y, groups)


def _fit(x, y, groups):
    import numpy as np
    x, y, groups = np.asarray(x, dtype=np.float32), np.asarray(y), np.asarray(groups)
    if set(y.tolist()) != set(range(len(CLASSES))):
        raise ValueError("the training split must contain every class")
    folds = np.array(group_folds(groups.tolist(), N_SPLITS, SEEDS["cv"]))
    oof = np.zeros((len(y), len(CLASSES)))
    for fold in range(folds.max() + 1):
        train, held = folds != fold, folds == fold
        kind, params = CANDIDATES[_select(x[train], y[train], groups[train].tolist())]
        estimator = _estimator(kind, params).fit(x[train], y[train])
        oof[held] = _probabilities(estimator, x[held])
    kind, params = CANDIDATES[_select(x, y, groups.tolist())]
    final = _estimator(kind, params).fit(x, y)
    return final, {"kind": kind, "params": params}, list(zip(folds.tolist(), oof.tolist()))


def export(estimator, services) -> bytes:
    """ONNX bytes: inputs `features` and `service`, outputs `label` and `probabilities` (N x 6)."""
    import onnx
    from onnx import TensorProto, helper
    from skl2onnx import convert_sklearn
    from skl2onnx.common.data_types import FloatTensorType
    width = len(features.NUMERIC) + len(services)
    onnx_model = convert_sklearn(
        estimator, name="b17-triage",  # without a name the graph gets a random one
        initial_types=[("x", FloatTensorType([None, width]))],
        options={id(estimator): {"zipmap": False}}, target_opset=TARGET_OPSET)

    # Put the encoding of `service` in front: x = concat(features, one_hot(service)).
    graph = onnx_model.graph
    encode = [
        helper.make_node("OneHotEncoder", [features.SERVICE_INPUT], ["b17_onehot"],
                         domain="ai.onnx.ml", cats_strings=list(services), zeros=1),
        helper.make_node("Flatten", ["b17_onehot"], ["b17_service"], axis=1),
        helper.make_node("Concat", [features.INPUT_NAME, "b17_service"], ["x"], axis=1),
    ]
    nodes = encode + list(graph.node)
    del graph.node[:]
    graph.node.extend(nodes)
    del graph.input[:]
    graph.input.extend([
        helper.make_tensor_value_info(features.INPUT_NAME, TensorProto.FLOAT,
                                      [None, len(features.NUMERIC)]),
        helper.make_tensor_value_info(features.SERVICE_INPUT, TensorProto.STRING, [None, 1]),
    ])
    if not any(entry.domain == "ai.onnx.ml" for entry in onnx_model.opset_import):
        onnx_model.opset_import.append(helper.make_opsetid("ai.onnx.ml", TARGET_OPSET["ai.onnx.ml"]))
    onnx.checker.check_model(onnx_model)
    return onnx_model.SerializeToString(deterministic=True)


def parity(estimator, onnx_bytes, rows, services) -> tuple:
    """Arguments of gates.parity_check: scikit-learn against onnxruntime."""
    import numpy as np
    import onnxruntime
    x = np.asarray(features.matrix(rows, services), dtype=np.float32)
    feed = {features.INPUT_NAME: x[:, :len(features.NUMERIC)],
            features.SERVICE_INPUT: np.array([[row["service"]] for row in rows], dtype=object)}
    session = onnxruntime.InferenceSession(onnx_bytes, providers=["CPUExecutionProvider"])
    labels, probs = session.run(["label", "probabilities"], feed)
    return estimator.predict(x).tolist(), estimator.predict_proba(x).tolist(), labels.tolist(), probs.tolist()
