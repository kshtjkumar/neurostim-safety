"""CSV and JSON import/export, and batch assessment over parameter sets.

The batch path is the one most likely to be used in anger: you have a table of
electrodes and protocols -- a current sweep, a set of contacts, a comparison of
materials -- and you want one row of safety results per combination.
"""

from __future__ import annotations

import contextlib
import csv
import functools
import json
import math
import numbers
import sys
import warnings
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import MISSING, asdict, fields, is_dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from .. import __version__
from ..geometry import (
    CylindricalBandElectrode,
    DiscElectrode,
    Electrode,
    HemisphericalElectrode,
    MicrowireElectrode,
    RectangularElectrode,
    RingElectrode,
    SphericalElectrode,
)
from ..geometry.base import _coerce_float, _is_bool_scalar
from ..materials import (
    ChronicThreshold,
    Material,
    MeasuredRange,
    WaterWindow,
    get_material,
)
from ..protocol import StimProtocol
from ..references import cite
from ..safety import SafetyCalculator
from ..safety.shannon import K_DEFAULT

_ELECTRODE_TYPES: dict[str, type[Electrode]] = {
    "disc": DiscElectrode,
    "ring": RingElectrode,
    "rectangle": RectangularElectrode,
    "band": CylindricalBandElectrode,
    "microwire": MicrowireElectrode,
    "sphere": SphericalElectrode,
    "hemisphere": HemisphericalElectrode,
}

_SHAPE_ALIASES = {
    "discelectrode": "disc",
    "ringelectrode": "ring",
    "annulus": "ring",
    "rectangularelectrode": "rectangle",
    "rect": "rectangle",
    "cylindricalbandelectrode": "band",
    "cylinder": "band",
    "dbs": "band",
    "microwireelectrode": "microwire",
    "wire": "microwire",
    "sphericalelectrode": "sphere",
    "hemisphericalelectrode": "hemisphere",
}


def _coerce_table_number(name: str, value: Any) -> float:
    """Coerce a table cell (numeric scalar or numeric string) to builtin ``float``.

    Pandas reads numeric columns as ``object`` strings whenever any row carries a
    whitespace-only cell, and ``csv.DictReader`` always yields strings. Rejects
    booleans and non-numeric strings rather than silently coercing.
    """
    if _is_bool_scalar(value):
        raise TypeError(f"{name} must be a real number, not bool ({value!r})")
    if isinstance(value, str):
        token = value.strip()
        if not token or "_" in token or not token.isascii():
            raise ValueError(f"{name} must be a real number, got {value!r}")
        try:
            result = float(token)
        except ValueError as exc:
            raise ValueError(f"{name} must be a real number, got {value!r}") from exc
        return 0.0 if result == 0.0 else result
    return _coerce_float(name, value)


def _numeric_fields(cls: type[Any]) -> frozenset[str]:
    fields = getattr(cls, "__dataclass_fields__", {})
    return frozenset(
        name
        for name, field in fields.items()
        if str(field.type) in ("float", "float | None")
    )


def _parse_bool(name: str, value: Any) -> bool:
    """Strictly parse a boolean from a table cell or mapping.

    Accepts ``bool`` / ``numpy.bool_``, case-folded ``"true"``/``"false"``/``"1"``/``"0"``,
    and exact numeric ``0``/``1`` (as pandas produces for ``0``/``1`` CSV columns with
    blanks). Rejects ``NaN``, arbitrary strings (such as ``"yes"`` or ``"maybe"``), and
    other numbers so polarity can never silently invert.
    """
    if _is_bool_scalar(value):
        return bool(value)
    if isinstance(value, str):
        token = value.strip().lower()
        if token in ("true", "1"):
            return True
        if token in ("false", "0"):
            return False
        raise ValueError(
            f"{name} must be a boolean ('true', 'false', '1', or '0'), got {value!r}"
        )
    if isinstance(value, numbers.Real):
        f = float(value)
        if not math.isfinite(f) or f not in (0.0, 1.0):
            raise ValueError(f"{name} must be a boolean (0 or 1), got {value!r}")
        return f == 1.0
    raise TypeError(f"{name} must be a boolean, got {type(value).__name__} ({value!r})")


def _material_from_dict(spec: Mapping[str, Any]) -> Material:
    """Reconstruct a :class:`~neurostim.materials.Material` from an ``asdict`` mapping."""
    allowed = set(Material.__dataclass_fields__)
    unknown = set(spec) - allowed
    if unknown:
        raise ValueError(
            f"Unknown Material field(s) {sorted(unknown)}; expected any of {sorted(allowed)}"
        )
    required = {"key", "name", "mechanism", "cic"}
    missing = required - set(spec)
    if missing:
        raise ValueError(f"Missing required Material field(s) {sorted(missing)}")

    def _build_dataclass(cls: type[Any], raw: Any, field_name: str) -> Any:
        if not isinstance(raw, Mapping):
            raise ValueError(
                f"Material.{field_name} must be a mapping, got {type(raw).__name__}"
            )
        sub_allowed = set(cls.__dataclass_fields__)
        sub_unknown = set(raw) - sub_allowed
        if sub_unknown:
            raise ValueError(
                f"Unknown {cls.__name__} field(s) {sorted(sub_unknown)}"
            )
        sub_required = {
            f.name
            for f in fields(cls)
            if f.default is MISSING and f.default_factory is MISSING
        }
        sub_missing = sub_required - set(raw)
        if sub_missing:
            raise ValueError(
                f"Missing required {cls.__name__} field(s) {sorted(sub_missing)}"
            )
        sub = dict(raw)
        if cls is MeasuredRange:
            for attr in ("anodic_first_range", "cathodic_first_range"):
                if sub.get(attr) is not None:
                    pair = sub[attr]
                    if not isinstance(pair, list | tuple) or len(pair) != 2:
                        raise ValueError(
                            f"MeasuredRange.{attr} must be a 2-element sequence, got {pair!r}"
                        )
                    sub[attr] = (pair[0], pair[1])
        return cls(**sub)

    data: dict[str, Any] = dict(spec)
    data["cic"] = _build_dataclass(MeasuredRange, data["cic"], "cic")
    if data.get("water_window") is not None:
        data["water_window"] = _build_dataclass(
            WaterWindow, data["water_window"], "water_window"
        )
    if data.get("chronic_threshold") is not None:
        data["chronic_threshold"] = _build_dataclass(
            ChronicThreshold, data["chronic_threshold"], "chronic_threshold"
        )
    for tuple_field in ("aliases", "dropped"):
        if tuple_field in data:
            raw_seq = data[tuple_field]
            if isinstance(raw_seq, str) or not isinstance(raw_seq, list | tuple):
                raise ValueError(
                    f"Material.{tuple_field} must be a list or tuple, got {raw_seq!r}"
                )
            data[tuple_field] = tuple(raw_seq)
    return Material(**data)


def electrode_from_dict(spec: Mapping[str, Any]) -> Electrode:
    """Build an electrode from a plain mapping.

    The mapping needs a ``shape`` key plus that shape's dimension keys, e.g.
    ``{"shape": "ring", "outer_diameter_um": 330, "inner_diameter_um": 270,
    "material": "Pt"}``. Unknown keys are rejected rather than ignored, so a typo in a
    dimension name fails loudly instead of silently falling back to a default. Blank cells
    (``None``, empty/whitespace strings, or ``NaN`` from mixed-shape CSVs) are dropped.
    A serialised :class:`~neurostim.materials.Material` mapping (such as emitted by
    :func:`electrode_to_dict` / :func:`report_to_json` for :func:`with_measured_cic`) is
    reconstructed into a ``Material`` instance.
    """
    data = {str(k).strip(): v for k, v in spec.items() if not _blank(v)}
    shape_raw = str(data.pop("shape", "")).strip().lower()
    shape = _SHAPE_ALIASES.get(shape_raw, shape_raw)
    if shape not in _ELECTRODE_TYPES:
        raise ValueError(
            f"Unknown electrode shape {shape_raw!r}. "
            f"Known shapes: {sorted(_ELECTRODE_TYPES)}"
        )
    cls = _ELECTRODE_TYPES[shape]
    allowed = set(cls.__dataclass_fields__)  # type: ignore[attr-defined]
    unknown = set(data) - allowed
    if unknown:
        raise ValueError(
            f"Unknown field(s) {sorted(unknown)} for shape {shape!r}; "
            f"expected any of {sorted(allowed)}"
        )
    numeric = _numeric_fields(cls)
    for key in list(data):
        if key == "material" and isinstance(data[key], Mapping):
            data[key] = _material_from_dict(data[key])
        elif key in numeric and isinstance(data[key], str):
            data[key] = _coerce_table_number(key, data[key])
        elif key not in numeric and isinstance(data[key], str):
            data[key] = data[key].strip()
    return cls(**data)


def protocol_from_dict(
    spec: Mapping[str, Any], *, null_reasons: Mapping[str, str] | None = None
) -> StimProtocol:
    """Build a :class:`~neurostim.protocol.StimProtocol` from a plain mapping.

    A ``null`` ``train_duration_s`` is how :func:`report_to_json` writes a continuous train
    (ledger 143). It is read back as ``math.inf`` only when ``null_reasons`` says so, as the
    report's own ``null_reasons`` does: a bare null is refused by name rather than taken to
    mean continuous stimulation, the most severe train there is (ledger 146). Other blank
    fields (``None``, whitespace, or ``NaN``) fall back to their defaults, as before.
    """
    if "train_duration_s" in spec and spec["train_duration_s"] is None:
        if not null_reasons or "protocol.train_duration_s" not in null_reasons:
            raise ValueError(
                "train_duration_s is null: a continuous train is math.inf, and a report "
                "written by report_to_json says so in its null_reasons -- read it with "
                "protocol_from_report, or give the duration"
            )
        spec = {**spec, "train_duration_s": math.inf}
    data = {str(k).strip(): v for k, v in spec.items() if not _blank(v)}
    allowed = set(StimProtocol.__dataclass_fields__)
    unknown = set(data) - allowed
    if unknown:
        raise ValueError(
            f"Unknown protocol field(s) {sorted(unknown)}; expected any of "
            f"{sorted(allowed)}"
        )
    if "anodic_first" in data:
        data["anodic_first"] = _parse_bool("anodic_first", data["anodic_first"])
    numeric = _numeric_fields(StimProtocol)
    for key in list(data):
        if key in numeric and isinstance(data[key], str):
            data[key] = _coerce_table_number(key, data[key])
        elif key == "waveform" and isinstance(data[key], str):
            data[key] = data[key].strip()
    return StimProtocol(**data)


def protocol_from_report(payload: Mapping[str, Any]) -> StimProtocol:
    """The protocol a :func:`report_to_json` payload was assessed with (ledger 146)."""
    return protocol_from_dict(payload["protocol"], null_reasons=payload.get("null_reasons"))


def electrode_to_dict(electrode: Electrode) -> dict[str, Any]:
    """Serialise an electrode back to a mapping accepted by :func:`electrode_from_dict`."""
    name = type(electrode).__name__.lower()
    shape = _SHAPE_ALIASES.get(name, name.replace("electrode", ""))
    out: dict[str, Any] = {"shape": shape}
    if is_dataclass(electrode):
        out.update(asdict(electrode))
    return out


def assess_batch(
    rows: Iterable[Mapping[str, Any]],
    *,
    k: float | None = None,
    policy: str = "conservative",
    compliance_V: float | None = None,
    stop_on_error: bool = False,
) -> pd.DataFrame:
    """Run a full safety assessment for every row and return one result row each.

    Each input row is a flat mapping holding electrode fields, protocol fields, and
    optionally ``k``, ``policy`` or ``compliance_V`` overrides. Rows that fail to build
    are reported in an ``error`` column rather than aborting the batch, unless
    ``stop_on_error`` is set -- a sweep of 200 currents should not be lost because one
    of them was mistyped.

    ``pulse_width_us`` is per phase: the width of the leading phase alone, as in
    :class:`~neurostim.protocol.StimProtocol` (ledger 187).

    A counter electrode is given by the same electrode columns prefixed ``counter_``
    (``counter_shape``, ``counter_diameter_um``, ``counter_material``, ...) plus
    ``counter_separation_um``; blank cells mean none (ledger 126).

    A failed row has status ``"ERROR"`` and ``None`` in every result column, and the batch
    emits :class:`BatchRowsFailedWarning` naming how many failed; their labels are in
    ``frame.attrs["rows_failed"]``. pandas skips missing values when it aggregates, so
    ``frame.limiting_current_uA.min()`` over a batch with failed rows is the minimum over
    the rows that ran -- exclude or fix the failed ones first (ledger 61/M4). No rows at
    all returns an empty frame that still has every column (ledger 51).
    """
    electrode_fields: set[str] = set()
    for cls in _ELECTRODE_TYPES.values():
        electrode_fields |= set(cls.__dataclass_fields__)  # type: ignore[attr-defined]
    protocol_fields = set(StimProtocol.__dataclass_fields__)
    control_fields = {"k", "policy", "compliance_V", "label", "counter_separation_um"}
    counter_fields = {f"counter_{field}" for field in electrode_fields | {"shape"}}

    results: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        label: Any = index
        try:
            if not isinstance(row, Mapping):
                raise TypeError(
                    f"batch row {index} must be a mapping, got {type(row).__name__}"
                )
            by_stripped: dict[str, list[str]] = {}
            clean: dict[str, Any] = {}
            for raw_key, value in row.items():
                raw_str = str(raw_key)
                stripped = raw_str.strip()
                if stripped:
                    by_stripped.setdefault(stripped, []).append(raw_str)
                if stripped or not _blank(value):
                    clean[stripped] = value
            collisions = {
                k: raw_keys for k, raw_keys in by_stripped.items() if len(raw_keys) > 1
            }
            raw_label = clean.get("label")
            label = index if ("label" in collisions or _blank(raw_label)) else raw_label
            if collisions:
                dup_desc = ", ".join(
                    f"{k!r} ({raw_keys!r})" for k, raw_keys in sorted(collisions.items())
                )
                raise ValueError(
                    f"duplicate column(s) after stripping whitespace: {dup_desc}"
                )
            e_spec = {
                key: value
                for key, value in clean.items()
                if key in electrode_fields or key == "shape"
            }
            p_spec = {
                key: value
                for key, value in clean.items()
                if key in protocol_fields and key not in electrode_fields
            }
            unknown = (
                set(clean)
                - electrode_fields
                - protocol_fields
                - control_fields
                - counter_fields
                - {"shape"}
            )
            if unknown:
                raise ValueError(f"unrecognised column(s): {sorted(unknown)}")

            electrode = electrode_from_dict(e_spec)
            protocol = protocol_from_dict(p_spec)
            # A counter electrode is the counter_-prefixed electrode columns, plus its
            # centre-to-centre separation; blank cells mean none (ledger 126).
            c_spec = {
                key[len("counter_"):]: value
                for key, value in clean.items()
                if key in counter_fields and not _blank(value)
            }
            separation = clean.get("counter_separation_um")
            row_k = clean.get("k")
            if _blank(row_k):
                effective_k = K_DEFAULT if k is None else _coerce_float("k", k)
            else:
                effective_k = _coerce_table_number("k", row_k)
            row_policy = clean.get("policy")
            effective_policy = (
                policy if _blank(row_policy) else str(row_policy).strip()
            )
            # Preserve ledger 52: an explicit NaN compliance_V cell still fails
            # construction as ERROR instead of silently skipping compliance, whereas
            # None or an empty/whitespace string falls back to the batch default.
            row_comp = clean.get("compliance_V")
            if row_comp is None or (isinstance(row_comp, str) and not row_comp.strip()):
                effective_compliance = compliance_V
            elif isinstance(row_comp, str):
                effective_compliance = _coerce_table_number("compliance_V", row_comp)
            else:
                effective_compliance = row_comp
            calc = SafetyCalculator(
                electrode,
                protocol,
                k=effective_k,
                policy=effective_policy,  # type: ignore[arg-type]
                compliance_V=effective_compliance,
                counter_electrode=electrode_from_dict(c_spec) if c_spec else None,
                counter_separation_um=(
                    None
                    if _blank(separation)
                    else _coerce_table_number("counter_separation_um", separation)
                ),
            )
            record = {"label": label, **calc.report(), "error": ""}
        except Exception as exc:
            if stop_on_error:
                raise
            record = {"label": label, "status": "ERROR", "error": f"{type(exc).__name__}: {exc}"}
        results.append(record)

    columns = ["label", *_result_columns(), "error"]
    failed = [record["label"] for record in results if record["status"] == "ERROR"]
    # With a failed row every column is built as the nullable ones are, so the failed row
    # reads None, not NaN, in each result it does not have.
    frame = _frame(results, columns, nullable=columns if failed else NULLABLE_COLUMNS)
    frame.attrs["rows_failed"] = failed
    if failed:
        warnings.warn(
            f"{len(failed)} of {len(results)} rows failed to build (labels {failed}); they "
            f"carry status 'ERROR' and no results, so exclude them before aggregating, or "
            f"pass stop_on_error=True",
            BatchRowsFailedWarning,
            stacklevel=2,
        )
    return frame


def _blank(value: Any) -> bool:
    """An absent cell: ``None``, empty/whitespace string, ``pd.NA``, or ``NaN``."""
    if value is None or value is pd.NA:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, numbers.Real) and not _is_bool_scalar(value):
        try:
            return math.isnan(float(value))
        except (TypeError, ValueError, OverflowError):
            return False
    return False


class BatchRowsFailedWarning(UserWarning):
    """Some rows of a batch failed to build and carry no results (ledger 61/M4)."""


@functools.cache
def _result_columns() -> tuple[str, ...]:
    """The keys :meth:`SafetyCalculator.report` returns, in its order.

    Read off one assessment rather than listed, so a key added to ``report()`` is a column
    of every batch, failed rows included, the day it is added.
    """
    from ..geometry.planar import DiscElectrode

    sample = SafetyCalculator(DiscElectrode(200.0, "Pt"), StimProtocol(50.0, 200.0, 130.0, 1.0))
    return tuple(sample.report())


NULLABLE_COLUMNS = (
    "limiting_current_uA",
    "required_compliance_V",
    "limit_is_provisional",
    "max_current_cic_uA",
    "cic_limit_uC_cm2",
)
"""Result columns that are ``None`` where no number exists (ledgers 84, 143, 147), where
there is no limit for a flag to qualify (ledger 158), or where the check that would give
the number did not run (ledger 114)."""


def _frame(
    records: list[dict[str, Any]],
    columns: list[str] | None = None,
    nullable: Iterable[str] = NULLABLE_COLUMNS,
) -> pd.DataFrame:
    """A results frame whose nullable columns hold ``None``, never ``NaN``.

    pandas turns ``None`` into ``NaN`` in a column that also holds numbers, and keeps it as
    ``None`` in one that does not, so the same row read differently depending on the rest
    of the batch (ledger 147). ``report()`` and the JSON say ``None``, so the frame does too:
    those columns are object dtype, a float or ``None`` in every row. On disk both are an
    empty CSV cell, as before.
    """
    frame = pd.DataFrame(records, columns=columns)
    for column in nullable:
        if column in frame and len(frame):
            frame[column] = pd.Series(
                [record.get(column) for record in records], index=frame.index, dtype=object
            )
    return frame


@contextlib.contextmanager
def _csv_unlimited_fields() -> Iterator[None]:
    """Temporarily raise ``csv.field_size_limit`` so >= 128 KiB CSV cells do not fail pre-checks."""
    previous = csv.field_size_limit()
    limit = sys.maxsize
    while limit > previous:
        try:
            csv.field_size_limit(limit)
            break
        except OverflowError:
            limit //= 10
    try:
        yield
    finally:
        csv.field_size_limit(previous)


def read_batch_csv(path: str | Path, **kwargs: Any) -> pd.DataFrame:
    """Read a batch specification CSV and assess every row.

    A file that cannot be parsed, or holds no rows to assess, raises ``ValueError`` naming
    the file: pandas' own errors gave a byte offset or "No columns to parse" and no path,
    which in a batch of many files identifies nothing (ledger 61/M14), and a header-only
    file used to come back as an empty frame, indistinguishable from a clean one
    (ledger 51).
    """
    csv_path = Path(path)
    effective_cols: int | None = None
    try:
        with (
            csv_path.open("r", encoding="utf-8-sig", newline="") as handle,
            _csv_unlimited_fields(),
        ):
            reader = csv.reader(handle)
            header = next(reader, None)
            if header is not None:
                effective_cols = len(header)
                while effective_cols > 0 and not header[effective_cols - 1].strip():
                    effective_cols -= 1
                seen_cols: dict[str, list[str]] = {}
                for col_idx, raw_col in enumerate(header[:effective_cols], start=1):
                    stripped_col = raw_col.strip()
                    if not stripped_col:
                        raise ValueError(
                            f"cannot read batch CSV {path}: blank column name at column {col_idx}"
                        )
                    seen_cols.setdefault(stripped_col, []).append(raw_col)
                dup_cols = {k: v for k, v in seen_cols.items() if len(v) > 1}
                if dup_cols:
                    raise ValueError(
                        f"cannot read batch CSV {path}: duplicate column(s) in header: "
                        + ", ".join(
                            f"{k!r} ({v!r})" for k, v in sorted(dup_cols.items())
                        )
                    )
                for row_num, row in enumerate(reader, start=2):
                    if not row or all(not cell.strip() for cell in row):
                        continue
                    if len(row) > effective_cols and any(
                        cell.strip() for cell in row[effective_cols:]
                    ):
                        raise ValueError(
                            f"cannot read batch CSV {path}: row {row_num} has "
                            f"{len(row)} columns against the header's {effective_cols} "
                            f"(extra non-empty value(s): {row[effective_cols:]!r})"
                        )
        # Keep empty cells as "" rather than float("nan") so blank optional columns
        # (including compliance_V) fall back to their defaults while explicit "nan"
        # cells still fail loudly (ledger 52, D13).
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", pd.errors.ParserWarning)
            frame = pd.read_csv(csv_path, keep_default_na=False, index_col=False)
    except (
        csv.Error,
        UnicodeDecodeError,
        pd.errors.ParserError,
        pd.errors.EmptyDataError,
    ) as exc:
        raise ValueError(f"cannot read batch CSV {path}: {type(exc).__name__}: {exc}") from exc
    if effective_cols is not None and effective_cols < len(frame.columns):
        trailing = list(frame.columns[effective_cols:])
        if all(
            (str(col).startswith("Unnamed:") or not str(col).strip())
            and all(not str(v).strip() for v in frame[col])
            for col in trailing
        ):
            frame = frame.iloc[:, :effective_cols]
    if not frame.empty:
        non_blank = frame.apply(
            lambda row: any(str(v).strip() != "" for v in row), axis=1
        )
        frame = frame.loc[non_blank].reset_index(drop=True)
    if frame.empty:
        raise ValueError(f"batch CSV {path} has no rows to assess (header only)")
    return assess_batch(frame.to_dict(orient="records"), **kwargs)


def write_csv(frame: pd.DataFrame, path: str | Path) -> Path:
    """Write a results table to CSV.

    A failed row is written as it is held: status ``ERROR``, its message in ``error``,
    empty result cells. Those two columns are the record that survives -- the frame's
    ``attrs["rows_failed"]`` does not reach a CSV -- so a table with failed rows warns
    again here, counting them from the status column (ledger 167). No comment header or
    sidecar file is added: a leading ``#`` line breaks default CSV readers (pandas,
    R's read.csv, spreadsheet import), and a sidecar can be separated from its table.
    """
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out, index=False)
    if "status" in frame:
        failed = int((frame["status"] == "ERROR").sum())
        if failed:
            warnings.warn(
                f"{failed} of {len(frame)} rows in {out} failed to build; they are the "
                f"rows with status 'ERROR' and a message in the error column, with no "
                f"results -- exclude them before aggregating",
                BatchRowsFailedWarning,
                stacklevel=2,
            )
    return out


def report_to_json(
    calc: SafetyCalculator, path: str | Path | None = None, *, indent: int = 2
) -> str:
    """Serialise a full assessment to JSON, including per-check statuses.

    Strict JSON (RFC 8259): no ``Infinity`` or ``NaN`` is ever emitted (ledger 143). A
    quantity that is unbounded is written as ``null``, and ``null_reasons`` maps its path
    to a sentence saying why:

    - ``protocol.train_duration_s`` is ``null`` for continuous stimulation;
    - ``results.required_compliance_V`` is ``null`` when no finite voltage suffices (a
      continuous unbalanced train with an uncapped offset), and the same sentence is in
      ``results.required_compliance_note``.

    A path absent from ``null_reasons`` is a real number wherever it is not ``null`` for
    the reasons documented beside its key. Serialised with ``allow_nan=False``, so a new
    non-finite field raises here instead of producing invalid JSON.
    """
    assessment = calc.assess()
    protocol = asdict(calc.p)
    results = calc.report()
    null_reasons: dict[str, str] = {}
    if math.isinf(calc.p.train_duration_s):
        protocol["train_duration_s"] = None
        null_reasons["protocol.train_duration_s"] = "continuous stimulation: the train has no end"
    if results["required_compliance_V"] is None:
        null_reasons["results.required_compliance_V"] = results["required_compliance_note"]
    if results["max_current_cic_uA"] is None:
        cic = next(c for c in assessment.checks if c.name == "Charge injection limit")
        reason = f"Charge injection limit not evaluated: {cic.summary}"
        null_reasons["results.max_current_cic_uA"] = reason
        null_reasons["results.cic_limit_uC_cm2"] = reason
    provenance = _provenance(calc.material)
    if calc.counter_electrode is not None:
        counter_mat = (
            calc.counter_electrode.material
            if isinstance(calc.counter_electrode.material, Material)
            else get_material(calc.counter_electrode.material)
        )
        provenance["counter"] = {
            "material": counter_mat.key,
            **_provenance(counter_mat),
        }
    payload = {
        "electrode": electrode_to_dict(calc.e),
        "protocol": protocol,
        "material": calc.material.key,
        "package_version": __version__,
        # Every calculator setting, the counter included (ledgers 59, 126). It used to
        # carry 4 of 11, so two assessments that differed in, say, the resting potential
        # serialised the same settings beside different results.
        "settings": calculator_settings(calc, counter_always=True),
        "results": results,
        "null_reasons": null_reasons,
        "provenance": provenance,
        # Top-level rather than inside ``results``: ``results`` is ``calc.report()``,
        # whose keys become the columns of a sweep CSV, and a list is not a CSV cell.
        "not_evaluated": [c.name for c in assessment.not_evaluated],
        # Non-empty means ``results.limiting_current_uA`` is null and the protocol is
        # unsafe as a waveform, not at some amplitude (ledger 84).
        "unsafe_at_any_amplitude": [
            c.name for c in assessment.unsafe_at_any_amplitude
        ],
        # The other way ``results.limiting_current_uA`` is null: a limit-bearing check
        # whose ceiling has closed to zero, so it permits no current at all under the
        # settings given. A separate key from the one above because the two carry
        # different instructions -- change the waveform, or change the setting that closed
        # the limit (ledger 99).
        "permits_no_current": [c.name for c in assessment.permits_no_current],
        # True means the limit was computed over a candidate set known to be missing a
        # member, so the true limit may be lower than ``results.limiting_current_uA``.
        "limits_incomplete": assessment.limits_incomplete,
        # True means the limit is inherited from the biphasic counterpart rather than set
        # by one of this protocol's own checks: a monophasic waveform is strictly worse
        # and cannot earn a higher limit than the biphasic one (ledger 2).
        "monotonicity_capped": assessment.monotonicity_capped,
        "limiting_current_by_kind": {
            kind: None if value == float("inf") else value
            for kind, value in assessment.limiting_current_by_kind.items()
        },
        "checks": [
            {
                "name": c.name,
                "status": c.status.value,
                "kind": c.kind,
                "summary": c.summary,
                "margin": None if c.margin == float("inf") else c.margin,
                "ceiling_uA": None if c.ceiling_uA == float("inf") else c.ceiling_uA,
                "provisional": c.provisional,
            }
            for c in assessment.checks
        ],
        "disclaimer": (
            "Not validated for clinical or regulatory use. Limits are empirical or "
            "modelled estimates."
        ),
    }
    text = json.dumps(payload, indent=indent, default=str, allow_nan=False)
    if path is not None:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    return text


def calculator_settings(calc: SafetyCalculator, *, counter_always: bool) -> dict[str, Any]:
    """Every setting a :class:`SafetyCalculator` was built with, under its record key.

    One builder for the JSON report, the audit record and the PDF, so the three cannot
    disagree about what was set. ``counter_always`` writes ``counter_electrode`` and
    ``counter_separation_um`` as ``None`` when no counter is supplied (the JSON). The audit
    record leaves them out then, so the digest of a record made without a counter is what
    it was before the counter keys existed.
    """
    settings: dict[str, Any] = {
        "shannon_k": calc.k,
        "cic_policy": calc.policy,
        "medium": calc.medium,
        "tissue_conductivity_S_per_m": calc.tissue_conductivity_S_per_m,
        "lead_resistance_ohm": calc.lead_resistance_ohm,
        "compliance_V": calc.compliance_V,
        "measured_impedance_ohm": calc.measured_impedance_ohm,
        "resting_potential_V": calc.resting_potential_V,
        "capacitance_uF_cm2": calc.capacitance_uF_cm2,
    }
    if counter_always or calc.counter_electrode is not None:
        settings["counter_electrode"] = (
            electrode_to_dict(calc.counter_electrode)
            if calc.counter_electrode is not None
            else None
        )
        settings["counter_separation_um"] = calc.counter_separation_um
    return settings


def _provenance(material: Any) -> dict[str, Any]:
    """Each applied constant's reference key and verified flag, and the roll-up (ledger 30).

    ``None`` for a constant the material does not carry.
    """

    def entry(constant: Any) -> dict[str, Any] | None:
        if constant is None:
            return None
        return {
            "reference": constant.reference,
            "verified": constant.verified,
            # The material the value was published for, when a user material carries it
            # over; null for a value published for this material (ledger 25).
            "inherited_from": getattr(constant, "inherited_from", "") or None,
            # The flags the PDF shows and the JSON did not (ledger 59): whether the source
            # went through peer review, and the note stored with the value -- for a user
            # measurement, the user's own.
            "peer_reviewed": cite(constant.reference).peer_reviewed,
            "note": constant.note,
        }

    return {
        "material_verified": material.verified,
        "dropped": list(material.dropped),
        "cic": entry(material.cic),
        "water_window": entry(material.water_window),
        "chronic_threshold": entry(material.chronic_threshold),
    }


def current_sweep(
    electrode: Electrode,
    base_protocol: StimProtocol,
    currents_uA: Iterable[float],
    **calculator_kwargs: Any,
) -> pd.DataFrame:
    """Assess one electrode over a range of currents.

    The common case for choosing a working amplitude: everything else is held fixed and
    the binding limit is read off the ``limiting_current_uA`` column.
    """
    from dataclasses import replace

    rows = []
    for current in currents_uA:
        current_f = _coerce_float("currents_uA element", current)
        protocol = replace(base_protocol, current_uA=current_f)
        calc = SafetyCalculator(electrode, protocol, **calculator_kwargs)
        rows.append({"current_uA": current_f, **calc.report()})
    return _frame(rows, columns=["current_uA", *_result_columns()])
