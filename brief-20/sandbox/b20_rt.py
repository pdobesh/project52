"""Runtime inside the process of the program, and its entry point (``python -m b20_rt``).

A program reads tables with ``load_table``, gives its result with one call of ``emit`` and may use
``look``, ``drop`` and ``rng``. The runtime writes ``out/result.json``, ``out/run_log.json`` and,
after a failure, ``out/error.json`` in the scratch folder.

The log runs in the same process as the program, under the same user. It catches mistakes, not a
program that means to evade it: such a program can rewrite the log or the result. Callers must not
trust either.
"""

from __future__ import annotations

import ast
import builtins
import functools
import json
import math
import os
import random
import sys
import traceback
from pathlib import Path

from b20_exec import canon

EXIT_EXCEPTION = 70
EXIT_MEMORY = 71
EXIT_EMIT = 72
ALLOWED_IMPORTS = frozenset({"numpy", "pandas", "scipy", "statsmodels", "math", "b20_rt"})
MAX_ITEMS = canon.MAX_LOG_ITEMS
MAX_LOG_BYTES = 262144
TABLE_ATTR = "b20_table"

SCIPY_TESTS = ("ttest_ind", "ttest_rel", "ttest_1samp", "mannwhitneyu", "wilcoxon", "ks_2samp",
               "f_oneway", "kruskal", "chi2_contingency", "fisher_exact", "binomtest", "pearsonr",
               "spearmanr", "kendalltau", "linregress", "permutation_test", "ttest_ind_from_stats")
STATSMODELS_TESTS = (
    ("statsmodels.stats.proportion", "proportions_ztest"),
    ("statsmodels.stats.weightstats", "ztest"),
    ("statsmodels.stats.weightstats", "ttest_ind"),
    ("statsmodels.stats.contingency_tables", "mcnemar"),
    ("statsmodels.duration.survfunc", "survdiff"),
)
STATSMODELS_FITS = (
    ("statsmodels.regression.linear_model", "OLS"),
    ("statsmodels.regression.linear_model", "WLS"),
    ("statsmodels.genmod.generalized_linear_model", "GLM"),
    ("statsmodels.discrete.discrete_model", "Logit"),
    ("statsmodels.duration.hazard_regression", "PHReg"),
    ("statsmodels.regression.mixed_linear_model", "MixedLM"),
)


class EmitError(ValueError):
    """``emit`` was called wrongly. The run ends with ``invalid_result`` even if this is caught."""


class _State:
    def __init__(self, root: Path = Path("."), seeds=()):
        self.root = root
        self.seeds = list(seeds)
        self.emitted = False
        self.emit_failed = False
        self.depth = 0
        self.truncated = False
        self.tables: dict[str, dict] = {}
        self.lists = {key: [] for key in ("drops", "joins", "tests", "fits", "corrections", "looks")}
        self.totals = dict.fromkeys(canon.RUN_LOG_TOTALS, 0)

    def add(self, key: str, item: dict) -> None:
        if len(self.lists[key]) < MAX_ITEMS:
            self.lists[key].append(item)
        else:
            self.truncated = True


_state = _State()


def _rows(data):
    try:
        return int(len(data))
    except TypeError:
        return None


def load_table(name: str):
    """Read ``in/<name>.csv``. Only an empty field is missing; an unknown name is a ``KeyError``."""
    import pandas

    path = _state.root / "in" / f"{name}.csv"
    if not isinstance(name, str) or "/" in name or "\\" in name or not path.is_file():
        raise KeyError(name)
    frame = pandas.read_csv(path, keep_default_na=False, na_values=[""], low_memory=False,
                            float_precision="round_trip")
    entry = _state.tables.setdefault(
        name, {"name": name, "rows": len(frame), "columns": len(frame.columns), "calls": 0})
    entry["calls"] += 1
    frame.attrs[TABLE_ATTR] = name
    return frame


def emit(*, answer, finding=None, **values) -> None:
    """Hand over the result, exactly once. ``finding=None`` is not written."""
    try:
        if _state.emitted:
            raise EmitError("emit was called twice")
        result = {"answer": answer, **values}
        if finding is not None:
            result["finding"] = finding
        result = canon.result_vars(result)
        if type(result["answer"]) not in (int, float):
            raise EmitError("answer must be a number")
        if "finding" in result and type(result["finding"]) is not bool:
            raise EmitError("finding must be a boolean")
        if "n_used" in result and type(result["n_used"]) is not int:
            raise EmitError("n_used must be an integer")
    except ValueError as error:
        _state.emit_failed = True
        raise EmitError(str(error)) from None
    _write("result.json", canon.canonical_bytes(result))
    _state.emitted = True


def look(data=None, label: str = ""):
    """Record one look at the data and return the data unchanged."""
    _state.totals["looks"] += 1
    _state.add("looks", {"label": str(label)[:canon.MAX_STRING],
                         "rows": None if data is None else _rows(data)})
    return data


def drop(df, mask, reason: str):
    """``df`` without the rows where ``mask`` is true. The rows are counted in the run log."""
    import numpy

    if not isinstance(reason, str) or not 1 <= len(reason) <= canon.MAX_STRING:
        raise ValueError("reason must have 1 to 200 characters")
    if bool(getattr(mask, "isna", lambda: numpy.False_)().any()):
        raise ValueError("mask has missing values")
    flags = numpy.asarray(mask)
    if flags.dtype == object:
        if not all(isinstance(v, (bool, numpy.bool_)) for v in flags.ravel()):
            raise ValueError("mask must be boolean")
        flags = flags.astype(bool)
    if flags.dtype != bool or flags.shape != (len(df),):
        raise ValueError("mask must be boolean and as long as the table")
    kept = df[~flags]
    dropped = int(flags.sum())
    _state.totals["rows_dropped"] += dropped
    _state.add("drops", {"table": df.attrs.get(TABLE_ATTR), "reason": reason,
                         "rows_before": len(df), "rows_dropped": dropped, "rows_after": len(kept)})
    return kept


def rng(i: int = 0):
    """A generator of the ``i``-th seed of the request."""
    import numpy

    return numpy.random.Generator(numpy.random.PCG64(_state.seeds[i]))


# Wrappers. A call inside a wrapped call is not recorded.

def _wrap(function, record):
    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        _state.depth += 1
        try:
            result = function(*args, **kwargs)
        finally:
            _state.depth -= 1
        if _state.depth == 0:
            try:
                record(args, kwargs, result)
            except Exception:  # the log must never change what the program does
                _state.truncated = True
        return result

    return wrapper


def _pvalues(result, position):
    import numpy

    value = getattr(result, "pvalue", None)
    if value is None and position is not None and isinstance(result, tuple):
        value = result[position]
    if value is None:
        return 0, None
    values = numpy.asarray(value, dtype=float).ravel()
    finite = values[numpy.isfinite(values)]
    return int(values.size), (float(finite.min()) if finite.size else None)


def _observations(fn, args, kwargs):
    import numpy

    values = list(args) + [kwargs[k] for k in ("a", "b", "x", "y", "data", "table", "observed",
                                                "count", "nobs", "n", "x1", "x2", "time")
                           if k in kwargs]
    if fn.endswith(".ttest_ind_from_stats"):  # summaries only: nobs1 is argument 3, nobs2 argument 6
        nobs = [kwargs[k] if k in kwargs else args[i] for k, i in (("nobs1", 2), ("nobs2", 5))]
        return sum(int(numpy.asarray(v).sum()) for v in nobs)
    if fn.endswith((".chi2_contingency", ".fisher_exact", ".mcnemar")):
        return int(numpy.asarray(values[0]).sum()) if values else None
    if fn.endswith(".binomtest"):
        return int(kwargs["n"] if "n" in kwargs else args[1])
    if fn.endswith(".proportions_ztest"):
        nobs = kwargs["nobs"] if "nobs" in kwargs else args[1]
        return int(numpy.asarray(nobs).sum())
    if fn.endswith(".survdiff"):
        return int(numpy.size(values[0])) if values else None
    if fn.endswith(".permutation_test"):
        values = list(values[0])
    sizes = [int(numpy.size(v)) for v in values
             if not isinstance(v, (str, bytes)) and numpy.ndim(v) >= 1]
    return sum(sizes) if sizes else None


def _test_recorder(fn, position=None):
    def record(args, kwargs, result):
        n_pvalues, p_min = _pvalues(result, position)
        try:
            n_obs = _observations(fn, args, kwargs)
        except Exception:
            n_obs = None
        _state.totals["tests"] += 1
        _state.totals["pvalues"] += n_pvalues
        _state.add("tests", {"fn": fn, "n_pvalues": n_pvalues, "n_obs": n_obs, "p_min": p_min})

    return record


def _correction_recorder(args, kwargs, result):
    pvalues = args[0] if args else kwargs["pvals"]
    method = args[2] if len(args) > 2 else kwargs.get("method", "hs")
    _state.add("corrections", {"method": str(method)[:canon.MAX_STRING], "n_pvalues": _rows(pvalues)})


def _patch_pandas() -> None:
    import pandas

    def record(args, kwargs, result):
        left = args[0] if args else kwargs.get("left")
        right = args[1] if len(args) > 1 else kwargs.get("right", kwargs.get("other"))
        _state.add("joins", {"rows_left": _rows(left), "rows_right": _rows(right),
                             "rows_out": _rows(result)})

    pandas.merge = _wrap(pandas.merge, record)
    pandas.DataFrame.merge = _wrap(pandas.DataFrame.merge, record)
    pandas.DataFrame.join = _wrap(pandas.DataFrame.join, record)


def _patch_scipy() -> None:
    import scipy.stats

    for name in SCIPY_TESTS:
        setattr(scipy.stats, name,
                _wrap(getattr(scipy.stats, name), _test_recorder(f"scipy.stats.{name}")))


def _patch_statsmodels() -> None:
    import importlib

    # position of the p-value in a returned tuple
    positions = {"proportions_ztest": 1, "ztest": 1, "ttest_ind": 1, "survdiff": 1}
    # Import everything first: a module that re-exports a function must not bind it twice.
    functions = [(importlib.import_module(module), name) for module, name in STATSMODELS_TESTS]
    classes = [getattr(importlib.import_module(module), name) for module, name in STATSMODELS_FITS]
    multitest = importlib.import_module("statsmodels.stats.multitest")
    for module, name in functions:
        fn = f"{module.__name__}.{name}"
        setattr(module, name,
                _wrap(getattr(module, name), _test_recorder(fn, positions.get(name))))
    multitest.multipletests = _wrap(multitest.multipletests, _correction_recorder)
    for cls in classes:
        def record(args, kwargs, result, fn=f"{cls.__module__}.{cls.__name__}.fit"):
            _state.totals["fits"] += 1
            _state.add("fits", {"fn": fn, "n_params": _rows(getattr(result, "params", ())),
                                "n_obs": _rows(args[0].endog)})

        cls.fit = _wrap(cls.fit, record)


def _imported_names(tree) -> set[str]:
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.add(node.module.split(".")[0])
    return names


def _environment() -> dict:
    from importlib.metadata import PackageNotFoundError, version

    found = {"python": ".".join(map(str, sys.version_info[:3]))}
    for name in ("numpy", "pandas", "scipy", "statsmodels"):
        try:
            found[name] = version(name)
        except PackageNotFoundError:
            found[name] = None
    return found


def _run_log(imports) -> dict:
    log = {"schema": canon.RUN_LOG_SCHEMA, "tables_read": list(_state.tables.values())[:MAX_ITEMS],
           **_state.lists, "totals": _state.totals, "truncated": _state.truncated,
           "imports_outside_list": sorted(imports - ALLOWED_IMPORTS)[:MAX_ITEMS],
           "environment": _environment()}
    keep = MAX_ITEMS
    while keep and len(canon.canonical_bytes(log)) > MAX_LOG_BYTES:
        keep //= 2
        log.update({key: log[key][:keep] for key in canon.RUN_LOG_LISTS})
        log["truncated"] = True
    return log


def _write(name: str, data: bytes) -> None:
    folder = _state.root / "out"
    folder.mkdir(exist_ok=True)
    (folder / name).write_bytes(data)


def main() -> None:
    global _state
    root = Path.cwd()
    seeds = json.loads((root / "seeds.json").read_text(encoding="utf-8"))
    _state = _State(root, seeds)
    code = (root / "program.py").read_bytes().decode("utf-8")
    exit_code, error_name, imports = 0, None, set()
    try:
        program = compile(code, "program.py", "exec")
        imports = _imported_names(ast.parse(code))
        import numpy

        _patch_pandas()
        if "scipy" in code or "statsmodels" in code:
            _patch_scipy()
        if "statsmodels" in code:
            _patch_statsmodels()
        seed = seeds[0] if seeds else 0
        random.seed(seed)
        numpy.random.seed([seed & 0xFFFFFFFF, (seed >> 32) & 0xFFFFFFFF])
        sys.argv = ["program.py"]
        exec(program, {"__name__": "__main__", "__file__": str(root / "program.py"),
                       "__builtins__": builtins})
    except SystemExit as error:
        if error.code not in (None, 0):
            exit_code = error.code if type(error.code) is int else EXIT_EXCEPTION
            error_name = "SystemExit"
    except MemoryError:
        exit_code, error_name = EXIT_MEMORY, "MemoryError"
    except BaseException as error:  # noqa: B036 - every failure of the program becomes a status
        exit_code, error_name = EXIT_EXCEPTION, type(error).__name__
        traceback.print_exc(limit=20)
    if _state.emit_failed:
        exit_code, error_name = EXIT_EMIT, "EmitError"
    # The log is written after a failure too. Under memory pressure it may be lost.
    for name, value in (("run_log.json", lambda: _run_log(imports)),
                        ("error.json", lambda: error_name and {"type": error_name})):
        try:
            content = value()
            if content:
                _write(name, canon.canonical_bytes(content))
        except BaseException:  # noqa: B036
            pass
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:
            pass
    os._exit(exit_code if 0 <= exit_code <= 255 else EXIT_EXCEPTION)


if __name__ == "__main__":
    # ``-m`` runs this file as ``__main__``; the program imports ``b20_rt``. One module, one state.
    import b20_rt

    b20_rt.main()
