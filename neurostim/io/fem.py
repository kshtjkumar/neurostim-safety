"""Import hooks for externally computed finite element field solutions.

Why this exists
---------------
The analytic field model in :mod:`neurostim.models.field` assumes a homogeneous,
isotropic, unbounded medium and a spherical source. Real answers about field
distribution around a real electrode in real tissue come from a finite element solve
that respects the actual geometry, the encapsulation layer, and white-matter anisotropy.
This module does not perform that solve; it brings the result of one back in so the rest
of the package can use it.

Supported input
---------------
A scattered-point field export: a table of ``x, y, z, V`` (positions in micrometres,
potential in volts). Every major solver can produce this --- COMSOL via *Export > Data*
on a cut point/volume dataset, Sim4Life via a field-to-CSV export, and any VTK-based
pipeline via ``numpy`` on the point data. CSV, TSV and ``.npz`` are read directly.

Deliberately not implemented: parsing solver-native binary formats. Those are versioned,
undocumented, and would fail silently against the wrong release. A CSV export is one
click away and cannot be misread.
"""

from __future__ import annotations

import contextlib
import csv
import math
import re
import sys
import warnings
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

from ..geometry.base import _coerce_float, _is_bool_scalar

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..geometry.base import Electrode

_POSITION_ALIASES = {
    "x": ("x", "x_um", "x [um]", "x (um)", "coord_x", "% x"),
    "y": ("y", "y_um", "y [um]", "y (um)", "coord_y"),
    "z": ("z", "z_um", "z [um]", "z (um)", "coord_z"),
}
_POTENTIAL_ALIASES = (
    "v",
    "v_v",
    "v (v)",
    "v [v]",
    "potential",
    "potential_v",
    "potential (v)",
    "potential [v]",
    "phi",
    "phi (v)",
    "phi [v]",
    "voltage",
    "voltage (v)",
    "voltage [v]",
    "es.v",
    "es.v (v)",
    "es.v [v]",
)


def _match_column(columns: list[str], candidates: tuple[str, ...]) -> str | None:
    """The one column naming this quantity, ``None`` if none does.

    More than one raises: a file carrying both ``x`` (metres) and ``x_um`` -- or
    case-duplicate columns ``x`` and ``X`` -- is ambiguous rather than silently preferring
    one (ledger 61/M6).
    """
    candidate_set = set(candidates)
    found = [c for c in columns if c.strip().lower() in candidate_set]
    if len(found) > 1:
        raise ValueError(
            f"ambiguous columns {found}: each names the same quantity; drop all but one"
        )
    return found[0] if found else None


def _split_header_line(line: str, sep: str, expected_cols: int | None = None) -> list[str]:
    text = line.strip()
    if sep == r"\s+":
        if expected_cols is not None:
            wide = [part.strip() for part in re.split(r"\s{2,}", text) if part.strip()]
            if len(wide) == expected_cols:
                return wide
        return [part.strip() for part in re.split(r"\s+", text) if part.strip()]
    if len(sep) > 1:
        return [part.strip() for part in re.split(sep, text) if part.strip()]
    return [part.strip() for part in text.split(sep)]


def _infer_sep(path: Path, first_body_line: str | None) -> str:
    suffix = path.suffix.lower()
    if suffix == ".tsv":
        return "\t"
    if suffix == ".txt":
        if first_body_line is not None:
            if "\t" in first_body_line:
                return "\t"
            if "," in first_body_line:
                return ","
            return r"\s+"
        return "\t"
    return ","


def _reject_duplicate_alias_columns(
    columns: list[str], all_aliases: set[str]
) -> None:
    """Reject exact or case-duplicate alias columns before pandas renames duplicates to ``x.1``."""
    seen: dict[str, list[str]] = {}
    for col in columns:
        key = col.strip().lower()
        if key in all_aliases:
            seen.setdefault(key, []).append(col)
    for matches in seen.values():
        if len(matches) > 1:
            raise ValueError(
                f"ambiguous columns {matches}: each names the same quantity; "
                f"drop all but one"
            )


@contextlib.contextmanager
def _csv_unlimited_fields() -> Iterator[None]:
    """Temporarily raise ``csv.field_size_limit`` so >= 128 KiB cells do not fail pre-checks."""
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


def _as_real_float_array(name: str, values: Any) -> np.ndarray:
    """Convert ``values`` to a float ndarray while rejecting bool/str/complex/datetime inputs."""
    if isinstance(values, str | bytes):
        raise TypeError(f"{name} must contain real numbers, not {type(values).__name__}")
    if isinstance(values, np.ndarray):
        if np.issubdtype(values.dtype, np.bool_):
            raise TypeError(f"{name} must contain real numbers, not bool")
        if values.dtype == object:
            flat = [_coerce_float(f"{name} element", v) for v in values.flat]
            return np.asarray(flat, dtype=float).reshape(values.shape)
        if np.issubdtype(values.dtype, np.integer) or np.issubdtype(
            values.dtype, np.floating
        ):
            return np.asarray(values, dtype=float)
        raise TypeError(f"{name} must contain real numbers, got dtype {values.dtype}")

    def _validate_nested(obj: Any) -> None:
        if isinstance(obj, str | bytes):
            raise TypeError(f"{name} must contain real numbers, not {type(obj).__name__}")
        if isinstance(obj, list | tuple):
            for item in obj:
                _validate_nested(item)
            return
        if _is_bool_scalar(obj):
            raise TypeError(f"{name} must contain real numbers, not bool ({obj!r})")
        _coerce_float(f"{name} element", obj)

    _validate_nested(values)
    return np.asarray(values, dtype=float)


def _check_no_extra_nonempty_columns(
    path: Path,
    sep: str,
    expected_cols: int,
    *,
    skip_lines: int,
    comment: str | None,
    encoding: str,
) -> None:
    """Reject body rows carrying extra non-empty columns beyond the header.

    A trailing delimiter (empty trailing field) is accepted cleanly with
    ``index_col=False``, whereas non-empty extra columns indicate a malformed row or
    wrong delimiter and must not be silently dropped.
    """
    with path.open("r", encoding=encoding, errors="replace", newline="") as handle:
        for _ in range(skip_lines):
            next(handle, None)
        if len(sep) == 1:
            try:
                with _csv_unlimited_fields():
                    for row in csv.reader(handle, delimiter=sep):
                        if not row or all(not cell.strip() for cell in row):
                            continue
                        if comment and row[0].lstrip().startswith(comment):
                            continue
                        if len(row) > expected_cols and any(
                            cell.strip() for cell in row[expected_cols:]
                        ):
                            raise ValueError(
                                f"{path.name} has a row with {len(row)} columns against "
                                f"the header's {expected_cols} (extra non-empty value(s): "
                                f"{row[expected_cols:]!r})"
                            )
            except csv.Error as exc:
                raise ValueError(f"cannot read delimited field {path.name}: {exc}") from exc
        elif sep == r"\s+":
            for raw in handle:
                stripped = raw.strip()
                if not stripped or (comment and stripped.startswith(comment)):
                    continue
                parts = stripped.split()
                if len(parts) > expected_cols:
                    raise ValueError(
                        f"{path.name} has a row with {len(parts)} columns against "
                        f"the header's {expected_cols} (extra value(s): "
                        f"{parts[expected_cols:]!r})"
                    )
        else:
            for raw in handle:
                stripped = raw.strip()
                if not stripped or (comment and stripped.startswith(comment)):
                    continue
                parts = re.split(sep, stripped)
                if len(parts) > expected_cols and any(
                    cell.strip() for cell in parts[expected_cols:]
                ):
                    raise ValueError(
                        f"{path.name} has a row with {len(parts)} columns against "
                        f"the header's {expected_cols} (extra non-empty value(s): "
                        f"{parts[expected_cols:]!r})"
                    )


def _read_delimited_field(
    path: Path, sep: str | None, read_kwargs: dict
) -> pd.DataFrame:
    """Read a delimited FEM table, preserving COMSOL ``% x, y, z, V`` header lines."""
    csv_kwargs = dict(read_kwargs)
    csv_kwargs.setdefault("encoding", "utf-8-sig")
    csv_kwargs.setdefault("index_col", False)
    encoding = str(csv_kwargs["encoding"])
    if any(k in read_kwargs for k in ("comment", "names", "header")):
        effective_sep = _infer_sep(path, None) if sep is None else sep
        return pd.read_csv(path, sep=effective_sep, **csv_kwargs)

    all_aliases = {
        alias
        for aliases in (*_POSITION_ALIASES.values(), _POTENTIAL_ALIASES)
        for alias in aliases
    }
    last_percent_line: str | None = None
    first_body_idx: int | None = None
    first_body_line: str | None = None
    with path.open("r", encoding="utf-8-sig", errors="replace") as handle:
        for idx, raw in enumerate(handle):
            stripped = raw.strip()
            if not stripped:
                continue
            if stripped.startswith("%"):
                last_percent_line = stripped
                continue
            first_body_idx = idx
            first_body_line = stripped
            break

    effective_sep = _infer_sep(path, first_body_line) if sep is None else sep

    if last_percent_line is not None and first_body_line is not None and first_body_idx is not None:
        body_cols = _split_header_line(first_body_line, effective_sep)
        body_has_alias = any(c.lower() in all_aliases for c in body_cols)
        header_cols = _split_header_line(
            last_percent_line.lstrip("%"), effective_sep, expected_cols=len(body_cols)
        )
        header_has_alias = any(c.lower() in all_aliases for c in header_cols)
        if not body_has_alias and header_has_alias:
            _reject_duplicate_alias_columns(header_cols, all_aliases)
            _check_no_extra_nonempty_columns(
                path,
                effective_sep,
                len(header_cols),
                skip_lines=first_body_idx,
                comment="%",
                encoding=encoding,
            )
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", pd.errors.ParserWarning)
                return pd.read_csv(
                    path,
                    sep=effective_sep,
                    skiprows=first_body_idx,
                    header=None,
                    names=header_cols,
                    comment="%",
                    **csv_kwargs,
                )

    if first_body_line is not None and first_body_idx is not None:
        header_cols = _split_header_line(first_body_line, effective_sep)
        _reject_duplicate_alias_columns(header_cols, all_aliases)
        _check_no_extra_nonempty_columns(
            path,
            effective_sep,
            len(header_cols),
            skip_lines=first_body_idx + 1,
            comment="%",
            encoding=encoding,
        )

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", pd.errors.ParserWarning)
        return pd.read_csv(path, sep=effective_sep, comment="%", **csv_kwargs)


@dataclass
class FEMField:
    """A scattered-point potential field imported from an external solver."""

    points_um: np.ndarray
    potential_V: np.ndarray
    source: str = ""
    current_uA: float | None = None
    note: str = ""

    def __post_init__(self) -> None:
        self.points_um = _as_real_float_array("points_um", self.points_um)
        self.potential_V = _as_real_float_array("potential_V", self.potential_V)
        if self.points_um.ndim != 2 or self.points_um.shape[1] != 3:
            raise ValueError(
                f"points_um must have shape (n, 3), got {self.points_um.shape}"
            )
        if self.potential_V.shape != (self.points_um.shape[0],):
            raise ValueError(
                f"potential_V must have one value per point: expected "
                f"{(self.points_um.shape[0],)}, got {self.potential_V.shape}"
            )
        if self.points_um.shape[0] < 4:
            raise ValueError(
                f"need at least 4 points to interpolate a 3-D field, "
                f"got {self.points_um.shape[0]}"
            )
        valid_rows = np.isfinite(self.points_um).all(axis=1) & np.isfinite(self.potential_V)
        n_valid = int(np.count_nonzero(valid_rows))
        if n_valid < 4:
            raise ValueError(
                f"need at least 4 finite points with finite potential_V to interpolate "
                f"a 3-D field, got {n_valid} valid of {self.points_um.shape[0]}"
            )
        if self.current_uA is not None:
            current = _coerce_float("current_uA", self.current_uA)
            if not math.isfinite(current) or current == 0.0:
                raise ValueError(
                    f"current_uA must be finite and non-zero, got {self.current_uA!r}"
                )
            self.current_uA = current
        # Two samples at one position with different potentials leave the interpolant an
        # arbitrary blend of them (ledger 61/M7).
        unique = np.unique(self.points_um, axis=0).shape[0]
        if unique < self.points_um.shape[0]:
            raise ValueError(
                f"{self.points_um.shape[0] - unique} duplicate position(s) among "
                f"{self.points_um.shape[0]} points; a field has one potential per point"
            )

    @property
    def n_points(self) -> int:
        """Number of sample points."""
        return int(self.points_um.shape[0])

    @property
    def bounds_um(self) -> tuple[np.ndarray, np.ndarray]:
        """Axis-aligned bounding box of the sampled region, ignoring non-finite positions.

        A single NaN position used to turn the whole box into NaN (ledger 61/M8).
        """
        finite_p = self.points_um[np.isfinite(self.points_um).all(axis=1)]
        return finite_p.min(axis=0), finite_p.max(axis=0)

    def interpolate_V(
        self, query_points_um: np.ndarray, *, method: str = "linear"
    ) -> np.ndarray:
        """Interpolate the potential at arbitrary points.

        Points outside the convex hull of the imported data return ``nan`` rather than
        an extrapolated value: extrapolating a field solution beyond its domain produces
        numbers that look plausible and are not.
        """
        from scipy.interpolate import griddata
        from scipy.spatial import QhullError

        query = _as_real_float_array("query_points_um", query_points_um)
        if query.ndim != 2 or query.shape[1] != 3:
            raise ValueError(f"query_points_um must have shape (n, 3), got {query.shape}")
        valid = np.isfinite(self.points_um).all(axis=1) & np.isfinite(self.potential_V)
        try:
            return griddata(
                self.points_um[valid], self.potential_V[valid], query, method=method
            )
        except QhullError as exc:
            raise ValueError(
                f"cannot perform 3-D {method!r} interpolation on degenerate or coplanar "
                f"sample points (need non-coplanar 3-D points spanning a volume): {exc}"
            ) from exc

    def scale_to_current(self, current_uA: float) -> FEMField:
        """Linearly rescale the field to a different stimulation current.

        Valid because the quasi-static conduction problem is linear in the source
        current. Requires the imported field to record the current it was solved at.
        """
        if self.current_uA is None:
            raise ValueError(
                "this field has no current_uA on record, so it cannot be rescaled; "
                "set FEMField.current_uA to the value the solve used"
            )
        current = _coerce_float("current_uA", current_uA)
        if not math.isfinite(current) or current == 0.0:
            raise ValueError(
                f"current_uA must be finite and non-zero, got {current_uA!r}"
            )
        factor = current / self.current_uA
        return FEMField(
            points_um=self.points_um.copy(),
            potential_V=self.potential_V * factor,
            source=self.source,
            current_uA=current,
            note=f"rescaled from {self.current_uA:g} uA by {factor:g}",
        )

    def gradient_magnitude_V_per_m(
        self, query_points_um: np.ndarray, *, step_um: float = 1.0
    ) -> np.ndarray:
        """Electric field magnitude by central differences on the interpolant.

        ``step_um`` must be large enough to span several sample spacings, or the
        difference will be dominated by interpolation noise rather than by the field.
        """
        step = _coerce_float("step_um", step_um)
        if not math.isfinite(step) or step <= 0.0:
            raise ValueError(f"step_um must be finite and > 0, got {step_um!r}")
        query = _as_real_float_array("query_points_um", query_points_um)
        if query.ndim != 2 or query.shape[1] != 3:
            raise ValueError(f"query_points_um must have shape (n, 3), got {query.shape}")
        grads = np.zeros((query.shape[0], 3))
        for axis in range(3):
            offset = np.zeros(3)
            offset[axis] = step
            forward = self.interpolate_V(query + offset)
            backward = self.interpolate_V(query - offset)
            grads[:, axis] = (forward - backward) / (2.0 * step * 1e-6)
        return np.linalg.norm(grads, axis=1)

    def describe(self) -> str:
        """Multi-line summary."""
        lo, hi = self.bounds_um
        # nan-aware, with the count beside it: one NaN printed "potential nan to nan V",
        # destroying the diagnostic the load_field docstring points at (ledger 61/M8).
        bad_v = int(np.count_nonzero(~np.isfinite(self.potential_V)))
        bad_p = int(np.count_nonzero(~np.isfinite(self.points_um).all(axis=1)))
        finite_v = self.potential_V[np.isfinite(self.potential_V)]
        lines = [
            f"FEM field: {self.n_points} points from {self.source or 'unknown source'}",
            f"  bounds x [{lo[0]:g}, {hi[0]:g}] um, "
            f"y [{lo[1]:g}, {hi[1]:g}] um, z [{lo[2]:g}, {hi[2]:g}] um"
            + (f" ({bad_p} non-finite position(s))" if bad_p else ""),
            f"  potential {finite_v.min():.4g} to "
            f"{finite_v.max():.4g} V"
            + (f" ({bad_v} non-finite value(s))" if bad_v else ""),
        ]
        if self.current_uA is not None:
            lines.append(f"  solved at {self.current_uA:g} uA")
        if self.note:
            lines.append(f"  {self.note}")
        return "\n".join(lines)


def load_field(
    path: str | Path,
    *,
    current_uA: float | None = None,
    position_scale_to_um: float = 1.0,
    **read_kwargs,
) -> FEMField:
    """Load a scattered-point field export.

    Parameters
    ----------
    position_scale_to_um:
        Multiplier converting the file's length unit to micrometres. COMSOL commonly
        exports in metres, in which case pass ``1e6``. Getting this wrong is the most
        likely import error, so the resulting bounds are worth checking against the
        geometry you modelled -- :meth:`FEMField.describe` prints them.
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"No such field export: {p}")
    scale = _coerce_float("position_scale_to_um", position_scale_to_um)
    if not math.isfinite(scale) or scale <= 0.0:
        raise ValueError(
            f"position_scale_to_um must be finite and > 0, got {position_scale_to_um!r}"
        )
    if current_uA is not None:
        current_uA = _coerce_float("current_uA", current_uA)
        if not math.isfinite(current_uA) or current_uA == 0.0:
            raise ValueError(
                f"current_uA must be finite and non-zero, got {current_uA!r}"
            )

    note = ""
    if p.suffix.lower() == ".npz":
        with np.load(p) as data:
            keys = set(data.files)
            # What save_field recorded comes back with the field; a current passed here
            # that disagrees with it is refused rather than silently preferred
            # (ledger 61/M9).
            if "current_uA" in keys:
                arr = np.asarray(data["current_uA"]).ravel()
                if arr.size != 1:
                    raise ValueError(
                        f"{p.name} 'current_uA' must be a single scalar, "
                        f"got shape {data['current_uA'].shape}"
                    )
                if np.issubdtype(arr.dtype, np.bool_):
                    raise TypeError(
                        f"{p.name} 'current_uA' must be a real number, not bool"
                    )
                saved = _coerce_float("current_uA", arr[0])
                if math.isinf(saved) or saved == 0.0:
                    raise ValueError(
                        f"{p.name} contains invalid saved current_uA = {saved!r}"
                    )
                if math.isfinite(saved):
                    if current_uA is not None and current_uA != saved:
                        raise ValueError(
                            f"{p.name} was saved at current_uA = {saved:g}; "
                            f"got current_uA = {current_uA:g}"
                        )
                    current_uA = saved
            if "note" in keys:
                note = str(data["note"])
            if {"points_um", "potential_V"} <= keys:
                points = _as_real_float_array("points_um", data["points_um"])
                potential = _as_real_float_array("potential_V", data["potential_V"])
            elif {"x", "y", "z", "v"} <= {k.lower() for k in keys}:
                lookup: dict[str, str] = {}
                for k in sorted(keys):
                    kl = k.lower()
                    if kl in ("x", "y", "z", "v"):
                        if kl in lookup:
                            raise ValueError(
                                f"ambiguous case-duplicate keys {[lookup[kl], k]} in {p.name}"
                            )
                        lookup[kl] = k
                points = np.column_stack(
                    [
                        _as_real_float_array(axis, data[lookup[axis]])
                        for axis in ("x", "y", "z")
                    ]
                )
                potential = _as_real_float_array("v", data[lookup["v"]])
            else:
                raise ValueError(
                    f"{p.name} must contain either 'points_um' and 'potential_V', or "
                    f"'x', 'y', 'z' and 'v'; found {sorted(keys)}"
                )
    else:
        sep = read_kwargs.pop("sep", None)
        frame = _read_delimited_field(p, sep, read_kwargs)
        columns = list(frame.columns)
        resolved = {
            axis: _match_column(columns, aliases)
            for axis, aliases in _POSITION_ALIASES.items()
        }
        v_col = _match_column(columns, _POTENTIAL_ALIASES)
        missing = [a for a, c in resolved.items() if c is None]
        if missing or v_col is None:
            wanted = missing + ([] if v_col else ["potential"])
            raise ValueError(
                f"Could not find column(s) for {wanted} in {p.name}. "
                f"Columns present: {columns}"
            )
        for col in (resolved["x"], resolved["y"], resolved["z"], v_col):
            assert col is not None
            if pd.api.types.is_bool_dtype(frame[col].dtype):
                raise TypeError(
                    f"column {col!r} in {p.name} must contain real numbers, not bool"
                )
        points = frame[[resolved["x"], resolved["y"], resolved["z"]]].to_numpy(float)
        potential = frame[v_col].to_numpy(float)

    return FEMField(
        points_um=points * scale,
        potential_V=potential,
        source=str(p),
        current_uA=current_uA,
        note=note,
    )


def save_field(field: FEMField, path: str | Path) -> Path:
    """Write a field to ``.npz`` for fast reloading."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        out,
        points_um=field.points_um,
        potential_V=field.potential_V,
        current_uA=np.array([np.nan if field.current_uA is None else field.current_uA]),
        note=np.array(field.note),
    )
    return out


def compare_with_point_source(
    field: FEMField,
    current_uA: float,
    sigma_S_per_m: float = 0.35,
    *,
    min_distance_um: float = 1.0,
    electrode: Electrode | None = None,
    check_scale: bool = True,
) -> pd.DataFrame:
    """Compare an imported field against the analytic point-source solution.

    Useful as a sanity check on units and on how far from the electrode the homogeneous
    approximation stays usable. Large deviations near the electrode are expected and
    correct; large deviations far from it usually mean a unit-scale mistake on import.

    Pass the ``electrode`` the field was solved for. Its
    :attr:`~neurostim.geometry.base.Electrode.environment` picks the half-space or the
    full-space point source, and a planar electrode compared against the full-space one
    reads a spurious factor of two far out (physics m4). ``None`` compares against a
    full-space point source.

    With ``check_scale`` (the default) the comparison is also a verdict: when the median
    ratio over a mid-range band of distances (a thirtieth to a third of the largest) is
    off by more than a factor of
    :data:`SCALE_TOLERANCE`, it raises, naming the likely unit mistake. It used to
    return a clean frame with every ratio at 1e6 for a potential column off by a million
    (ledger 61/M5). Pass ``check_scale=False`` when a large far-field deviation is what
    you are looking at.
    """
    from ..models.field import potential_V

    if not isinstance(check_scale, bool):
        raise TypeError(
            f"check_scale must be a bool, got {type(check_scale).__name__}"
        )
    current_uA = _coerce_float("current_uA", current_uA)
    if not math.isfinite(current_uA) or current_uA == 0.0:
        raise ValueError(
            f"current_uA must be finite and non-zero, got {current_uA!r}"
        )
    sigma_S_per_m = _coerce_float("sigma_S_per_m", sigma_S_per_m)
    if not math.isfinite(sigma_S_per_m) or sigma_S_per_m <= 0.0:
        raise ValueError(
            f"sigma_S_per_m must be finite and > 0, got {sigma_S_per_m!r}"
        )
    min_distance_um = _coerce_float("min_distance_um", min_distance_um)
    if not math.isfinite(min_distance_um) or min_distance_um < 0.0:
        raise ValueError(
            f"min_distance_um must be finite and >= 0, got {min_distance_um!r}"
        )

    # The field was solved at one current; comparing it against a point source at another
    # returned ratios off by their quotient with no complaint (ledger 62/L5).
    if field.current_uA is not None and current_uA != field.current_uA:
        raise ValueError(
            f"the field was solved at {field.current_uA:g} uA but compared at "
            f"{current_uA:g} uA; rescale it first with field.scale_to_current"
        )
    r = np.linalg.norm(field.points_um, axis=1)
    keep = r >= min_distance_um
    if not np.any(keep):
        raise ValueError(
            f"no imported points lie at least {min_distance_um:g} um from the origin; "
            f"is the field centred on the electrode?"
        )
    r_keep = r[keep]
    analytic = np.asarray(
        potential_V(current_uA, r_keep, sigma_S_per_m, electrode=electrode)
    )
    fem = field.potential_V[keep]
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(analytic != 0, fem / analytic, np.nan)
    table = pd.DataFrame(
        {
            "distance_um": r_keep,
            "fem_V": fem,
            "point_source_V": analytic,
            "ratio": ratio,
        }
    ).sort_values("distance_um", ignore_index=True)
    if check_scale:
        # A band chosen by distance, not the farther half by count: a regular grid puts
        # most of its points near the outer boundary, where a grounded solution falls to
        # zero, and a correct export read 0.0931 there (ledger 165). The band runs from a
        # thirtieth to a third of the largest distance -- clear of the electrode and of
        # the boundary -- and falls back to every point when it holds too few.
        distance = table["distance_um"].to_numpy()
        ratios = table["ratio"].to_numpy()
        finite_d = np.isfinite(distance)
        top = float(distance[finite_d].max()) if finite_d.any() else math.nan
        band = (
            ratios[finite_d & (distance >= top / 30.0) & (distance <= top / 3.0)]
            if math.isfinite(top)
            else np.empty(0, dtype=float)
        )
        if np.count_nonzero(np.isfinite(band)) < MIN_BAND_POINTS:
            band = ratios[finite_d]
        median = float(np.nanmedian(band)) if np.isfinite(band).any() else math.nan
        if not (math.isfinite(median) and 1.0 / SCALE_TOLERANCE <= median <= SCALE_TOLERANCE):
            raise ValueError(
                f"far-field FEM/point-source ratio has median {median:.3g}, outside "
                f"1/{SCALE_TOLERANCE:g} to {SCALE_TOLERANCE:g}: a unit-scale mistake is "
                f"likely (potential in mV rather than V, positions in m rather than um -- "
                f"see load_field's position_scale_to_um), or a different current; pass "
                f"check_scale=False if the deviation is real"
            )
    return table


MIN_BAND_POINTS = 5
"""Fewest finite ratios the mid-range band must hold before the check uses it alone."""

SCALE_TOLERANCE = 10.0
"""How far the far-field median ratio may stray from 1 before :func:`compare_with_point_source`
calls it a unit mistake: a decade, well outside any real far-field departure from the
homogeneous model and well inside the 1e3 and 1e6 factors unit slips produce."""
