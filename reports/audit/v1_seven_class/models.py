"""Model factories for the audit. All take the 14 encoded features as a DataFrame."""
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier, ExtraTreesClassifier, HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold
from sklearn.naive_bayes import CategoricalNB
from sklearn.neighbors import KNeighborsClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler, FunctionTransformer
from sklearn.svm import SVC
from sklearn.tree import DecisionTreeClassifier
import numpy as np
import schema

NOMINAL = list(schema.NOMINAL_FEATURES)


def _pre(features, scale):
    nominal = [f for f in features if f in NOMINAL]
    other = [f for f in features if f not in NOMINAL]
    return ColumnTransformer(
        [("onehot", OneHotEncoder(categories=[sorted(schema.OPTIONS[f]) for f in nominal],
                                  handle_unknown="ignore", sparse_output=False), nominal),
         ("num", StandardScaler() if scale else "passthrough", other)], verbose_feature_names_out=False)


from sklearn.base import BaseEstimator, ClassifierMixin, clone

FALLBACKS = {"n": 0}


class SafeCalibrated(BaseEstimator, ClassifierMixin):
    """Sigmoid/isotonic calibration; falls back to the raw model when a class has < cv rows."""
    def __init__(self, est, method="sigmoid", cv=3):
        self.est, self.method, self.cv = est, method, cv

    def fit(self, X, y):
        _, counts = np.unique(y, return_counts=True)
        if counts.min() < self.cv:
            FALLBACKS["n"] += 1
            self.model_ = clone(self.est).fit(X, y)
        else:
            self.model_ = CalibratedClassifierCV(clone(self.est), method=self.method,
                                                 cv=StratifiedKFold(self.cv, shuffle=True, random_state=0),
                                                 ensemble=False).fit(X, y)
        self.classes_ = self.model_.classes_
        return self

    def predict_proba(self, X):
        return self.model_.predict_proba(X)

    def predict(self, X):
        return self.classes_[self.predict_proba(X).argmax(1)]


def calibrated(est, method="sigmoid", cv=3):
    return SafeCalibrated(est, method, cv)


def rf_v12(features=schema.FEATURE_ORDER, calibrate=True, **kw):
    params = dict(n_estimators=300, max_depth=12, min_samples_leaf=1, class_weight="balanced",
                  random_state=42, n_jobs=-1)
    params.update(kw)
    p = Pipeline([("pre", _pre(features, False)), ("m", RandomForestClassifier(**params))])
    return calibrated(p) if calibrate else p


def majority():
    return DummyClassifier(strategy="prior")


def logreg(features=schema.FEATURE_ORDER, C=1.0, balanced=True, calibrate=False):
    p = Pipeline([("pre", _pre(features, True)),
                  ("m", LogisticRegression(C=C, max_iter=5000, class_weight="balanced" if balanced else None))])
    return calibrated(p) if calibrate else p


def tree(features=schema.FEATURE_ORDER, depth=4, leaf=10):
    return Pipeline([("pre", _pre(features, False)),
                     ("m", DecisionTreeClassifier(max_depth=depth, min_samples_leaf=leaf, class_weight="balanced",
                                                  random_state=0))])


def extra(features=schema.FEATURE_ORDER, leaf=3, calibrate=True):
    p = Pipeline([("pre", _pre(features, False)),
                  ("m", ExtraTreesClassifier(n_estimators=300, min_samples_leaf=leaf, class_weight="balanced",
                                             random_state=0, n_jobs=-1))])
    return calibrated(p) if calibrate else p


def hgb(features=schema.FEATURE_ORDER, lr=0.05, leaf=20, depth=3, l2=1.0, iters=200, calibrate=False):
    p = Pipeline([("pre", _pre(features, False)),
                  ("m", HistGradientBoostingClassifier(learning_rate=lr, max_depth=depth, min_samples_leaf=leaf,
                                                       l2_regularization=l2, max_iter=iters,
                                                       class_weight="balanced", random_state=0))])
    return calibrated(p) if calibrate else p


def svm(features=schema.FEATURE_ORDER, C=1.0):
    return Pipeline([("pre", _pre(features, True)),
                     ("m", SVC(C=C, kernel="rbf", probability=True, class_weight="balanced", random_state=0))])


def knn(features=schema.FEATURE_ORDER, k=25):
    return Pipeline([("pre", _pre(features, True)), ("m", KNeighborsClassifier(n_neighbors=k, weights="distance"))])


def nb(features=schema.FEATURE_ORDER):
    # age binned into 5 bands so every input is categorical
    def binage(X):
        X = X.copy()
        if "age" in X:
            X["age"] = np.digitize(X["age"], [20, 25, 30, 40])
        return X.astype(int)
    return Pipeline([("bin", FunctionTransformer(binage)), ("m", CategoricalNB(alpha=1.0, min_categories=6))])


def mlp(features=schema.FEATURE_ORDER, alpha=1e-2):
    return Pipeline([("pre", _pre(features, True)),
                     ("m", MLPClassifier(hidden_layer_sizes=(32,), alpha=alpha, max_iter=2000, early_stopping=True,
                                         random_state=0))])
