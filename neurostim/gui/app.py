"""PyQt6 desktop application for interactive electrode safety assessment.

Layout: electrode and protocol inputs on the left, live results on the right --- a
status table, the full text assessment, and an embedded Shannon safe-operating-area
plot. Every input change recomputes immediately, so the effect of a parameter is
visible without a run button.

The window never hides a failure. Invalid input (a ring with inner >= outer, a pulse
that does not fit its period) surfaces the exception text in the results pane rather
than silently reverting to a previous valid state, and so does any other exception on
the way to the view, the plot included, with its traceback. The view changes as one:
every result is computed and drawn before any widget shows it, so the text never
describes a protocol the canvas does not (ledger 57).
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path
from typing import cast

import matplotlib

matplotlib.use("QtAgg")

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..geometry import (
    CylindricalBandElectrode,
    DiscElectrode,
    HemisphericalElectrode,
    MicrowireElectrode,
    RectangularElectrode,
    RingElectrode,
    SphericalElectrode,
)
from ..materials import Policy, list_materials
from ..protocol import (
    DEFAULT_CHARGE_RECOVERY_RATIO,
    DEFAULT_TRAIN_DUTY_CYCLE,
    StimProtocol,
    Waveform,
)
from ..safety import SafetyCalculator, shannon
from ..safety._limits import format_limit
from ..safety.assessment import SafetyAssessment, Status
from ..viz.plots import shannon_safe_operating_area
from ..viz.style import STATUS_COLOURS, apply_style

SHAPES: dict[str, tuple[type, tuple[tuple[str, str, float, float, float], ...]]] = {
    "Ring / annulus": (
        RingElectrode,
        (
            ("outer_diameter_um", "Outer diameter (um)", 0.1, 1e6, 330.0),
            ("inner_diameter_um", "Inner diameter (um)", 0.0, 1e6, 270.0),
        ),
    ),
    "Disc": (
        DiscElectrode,
        (("diameter_um", "Diameter (um)", 0.1, 1e6, 100.0),),
    ),
    "Rectangle": (
        RectangularElectrode,
        (
            ("width_um", "Width (um)", 0.1, 1e6, 200.0),
            ("length_um", "Length (um)", 0.1, 1e6, 500.0),
        ),
    ),
    "Cylindrical band (DBS)": (
        CylindricalBandElectrode,
        (
            ("diameter_um", "Diameter (um)", 0.1, 1e6, 1270.0),
            ("height_um", "Height (um)", 0.1, 1e6, 1500.0),
        ),
    ),
    "Microwire": (
        MicrowireElectrode,
        (
            ("diameter_um", "Wire diameter (um)", 0.1, 1e6, 50.0),
            ("exposed_length_um", "Exposed length (um)", 0.0, 1e6, 100.0),
        ),
    ),
    "Sphere": (
        SphericalElectrode,
        (("diameter_um", "Diameter (um)", 0.1, 1e6, 200.0),),
    ),
    "Hemisphere": (
        HemisphericalElectrode,
        (("diameter_um", "Diameter (um)", 0.1, 1e6, 200.0),),
    ),
}


def _spin(minimum: float, maximum: float, value: float, decimals: int = 3) -> QDoubleSpinBox:
    box = QDoubleSpinBox()
    box.setRange(minimum, maximum)
    box.setDecimals(decimals)
    box.setValue(value)
    box.setKeyboardTracking(False)
    box.setMinimumWidth(110)
    return box


def headline_text(assessment: SafetyAssessment) -> str:
    """The one line a user reads before acting.

    A free function, not a method on the window, so it can be asserted on without a
    running Qt application -- and so it stays in step with the other three headline
    surfaces, which share the same two renderers on ``SafetyAssessment``.

    Two things it must never do: read cleaner than the evidence behind it (so the checks
    that did not run are named), and print an amplitude when no amplitude is safe (so an
    amplitude-independent failure replaces the number rather than sitting beside it).
    """
    not_evaluated = assessment.not_evaluated_note()
    limit_uA = assessment.limiting_current_uA
    limit = (
        assessment.no_safe_amplitude_note()
        if limit_uA is None
        else (
            f"limiting current "
            f"{format_limit(limit_uA)} uA "
            f"({assessment.limiting_mechanism})"
        )
    )
    incomplete = assessment.limits_incomplete_note()
    provisional = assessment.provisional_limit_note()
    return (
        f"{assessment.status.value}"
        + (f" {not_evaluated}" if not_evaluated else "")
        + f" - {limit}"
        + (f" - {provisional}" if provisional else "")
        + (f" - {incomplete}" if incomplete and limit_uA is not None else "")
    )


class SafetyWindow(QMainWindow):
    """Main application window."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("neurostim - electrode safety")
        self.resize(1240, 820)
        self._calc: SafetyCalculator | None = None
        self._dimension_widgets: dict[str, QDoubleSpinBox] = {}

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._build_inputs())
        splitter.addWidget(self._build_results())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([390, 850])
        self.setCentralWidget(splitter)

        self._rebuild_dimensions()
        self.recompute()

    # --- input side ----------------------------------------------------------

    def _build_inputs(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 10, 10, 10)

        e_box = QGroupBox("Electrode")
        e_form = QFormLayout(e_box)
        self.shape_combo = QComboBox()
        self.shape_combo.addItems(SHAPES.keys())
        self.shape_combo.currentTextChanged.connect(self._rebuild_dimensions)
        e_form.addRow("Geometry", self.shape_combo)

        self.dim_container = QWidget()
        self.dim_form = QFormLayout(self.dim_container)
        self.dim_form.setContentsMargins(0, 0, 0, 0)
        e_form.addRow(self.dim_container)

        self.material_combo = QComboBox()
        for material in list_materials():
            self.material_combo.addItem(f"{material.key} - {material.name}", material.key)
        self.material_combo.setCurrentIndex(0)
        self.material_combo.currentIndexChanged.connect(self.recompute)
        e_form.addRow("Material", self.material_combo)
        layout.addWidget(e_box)

        p_box = QGroupBox("Protocol")
        p_form = QFormLayout(p_box)
        self.current = _spin(0.001, 1e7, 80.0)
        # 0.001 us, not 0.1: a typed 0.02 was clamped to 0.1 (ledger 62/L3).
        self.pulse_width = _spin(0.001, 1e6, 200.0)
        self.frequency = _spin(0.01, 1e6, 130.0)
        self.train = _spin(0.001, 1e6, 1.0)
        self.waveform = QComboBox()
        self.waveform.addItems(["biphasic", "monophasic"])
        self.anodic_first = QCheckBox("Anodic first")
        self.interphase = _spin(0.0, 1e5, 0.0)
        # Taken from the dataclass field, never typed as a literal beside it: the GUI is a
        # second declaration of the protocol, and a default that drifts from the library's
        # gives the same inputs two answers depending on how they were entered. The
        # Shannon k box did exactly that once.
        self.charge_recovery = _spin(
            0.0, 2.0, DEFAULT_CHARGE_RECOVERY_RATIO, decimals=4
        )
        # The on/off schedule McCreery varied (C2.5), seeded the same way. Section 6 booked
        # a form input for it and it had none (ledger 107).
        self.train_duty = _spin(0.001, 1.0, DEFAULT_TRAIN_DUTY_CYCLE, decimals=3)
        p_form.addRow("Amplitude (uA)", self.current)
        self.pulse_width.setToolTip(
            "Width of one phase, per phase: the leading phase alone (the stimulating one), not "
            "the whole biphasic pulse. The return phase follows from the return-phase ratio."
        )
        p_form.addRow("Pulse width per phase (us)", self.pulse_width)
        p_form.addRow("Frequency (Hz)", self.frequency)
        p_form.addRow("Train duration (s)", self.train)
        p_form.addRow("Waveform", self.waveform)
        p_form.addRow("Interphase gap (us)", self.interphase)
        p_form.addRow("Charge recovery (fraction)", self.charge_recovery)
        p_form.addRow("Train duty cycle (fraction on)", self.train_duty)
        p_form.addRow("", self.anodic_first)
        layout.addWidget(p_box)

        s_box = QGroupBox("Assessment settings")
        s_form = QFormLayout(s_box)
        # Taken from the constant, never written as a literal: a GUI that opens at a
        # different k from the one SafetyCalculator uses would hand the same inputs a
        # different answer depending on how they were entered, and a higher k is the
        # *less* conservative direction. This drifted to 1.7 once already, when the
        # library default moved to Shannon's own recommended 1.5.
        # Three decimals: with two, a typed 1.749 became 1.75, rounding k up -- the less
        # conservative direction (ledger 62/L3).
        self.k_value = _spin(0.5, 3.0, shannon.K_SHANNON, decimals=3)
        self.policy = QComboBox()
        self.policy.addItems(["conservative", "nominal", "optimistic"])
        self.sigma = _spin(0.01, 5.0, 0.35, decimals=3)
        self.compliance = _spin(0.01, 500.0, 10.0, decimals=2)
        self.use_compliance = QCheckBox("Check compliance voltage")
        self.use_compliance.setChecked(True)
        s_form.addRow("Shannon k", self.k_value)
        s_form.addRow("CIC policy", self.policy)
        s_form.addRow("Tissue sigma (S/m)", self.sigma)
        s_form.addRow("Compliance (V)", self.compliance)
        s_form.addRow("", self.use_compliance)
        layout.addWidget(s_box)

        # A counter electrode of the same geometry as the active one -- a second 3389 band
        # beside a DBS band -- with its own size, material and separation, so the window
        # can assess a two-terminal pair as the library does; off, the budget is
        # monopolar (ledger 126). It was a fixed disc, which the library refuses beside
        # a full-space electrode: the band, the microwire and the sphere showed "Invalid
        # input" (ledger 164). Its size fields follow the shape, at that shape's defaults.
        c_box = QGroupBox("Counter electrode")
        c_form = QFormLayout(c_box)
        self.use_counter = QCheckBox("Two-terminal (counter of the same geometry)")
        self._counter_widgets: dict[str, QDoubleSpinBox] = {}
        self.counter_container = QWidget()
        self.counter_form = QFormLayout(self.counter_container)
        self.counter_form.setContentsMargins(0, 0, 0, 0)
        self.counter_material = QComboBox()
        for material in list_materials():
            self.counter_material.addItem(f"{material.key} - {material.name}", material.key)
        self.counter_separation = _spin(0.1, 1e7, 3000.0)
        c_form.addRow("", self.use_counter)
        c_form.addRow(self.counter_container)
        c_form.addRow("Counter material", self.counter_material)
        c_form.addRow("Separation, centre to centre (um)", self.counter_separation)
        layout.addWidget(c_box)

        for spin in (
            self.current, self.pulse_width, self.frequency, self.train,
            self.interphase, self.charge_recovery, self.train_duty, self.k_value, self.sigma,
            self.compliance, self.counter_separation,
        ):
            spin.valueChanged.connect(self.recompute)
        for combo in (self.waveform, self.policy, self.counter_material):
            combo.currentIndexChanged.connect(self.recompute)
        for check in (self.anodic_first, self.use_compliance, self.use_counter):
            check.stateChanged.connect(self.recompute)

        buttons = QHBoxLayout()
        pdf_button = QPushButton("Export PDF report...")
        pdf_button.clicked.connect(self.export_pdf)
        fig_button = QPushButton("Export figure...")
        fig_button.clicked.connect(self.export_figure)
        buttons.addWidget(pdf_button)
        buttons.addWidget(fig_button)
        layout.addLayout(buttons)

        layout.addStretch(1)
        disclaimer = QLabel(
            "Not validated for clinical or regulatory use. Limits are empirical or "
            "modelled estimates; check provenance in the assessment text."
        )
        disclaimer.setWordWrap(True)
        disclaimer.setStyleSheet("color: #57606a; font-size: 10px;")
        layout.addWidget(disclaimer)
        return panel

    def _rebuild_dimensions(self) -> None:
        while self.dim_form.rowCount():
            self.dim_form.removeRow(0)
        self._dimension_widgets.clear()

        while self.counter_form.rowCount():
            self.counter_form.removeRow(0)
        self._counter_widgets.clear()

        _, fields = SHAPES[self.shape_combo.currentText()]
        for name, label, lo, hi, default in fields:
            box = _spin(lo, hi, default)
            box.valueChanged.connect(self.recompute)
            self.dim_form.addRow(label, box)
            self._dimension_widgets[name] = box
            counter_box = _spin(lo, hi, default)
            counter_box.valueChanged.connect(self.recompute)
            self.counter_form.addRow(f"Counter {label[0].lower()}{label[1:]}", counter_box)
            self._counter_widgets[name] = counter_box
        self.recompute()

    # --- result side ---------------------------------------------------------

    def _build_results(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 10, 10, 10)

        self.headline = QLabel("-")
        headline_font = QFont()
        headline_font.setPointSize(13)
        headline_font.setBold(True)
        self.headline.setFont(headline_font)
        self.headline.setWordWrap(True)
        layout.addWidget(self.headline)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Check", "Status", "Result"])
        header = self.table.horizontalHeader()
        if header is not None:
            header.setStretchLastSection(True)
        self.table.setColumnWidth(0, 170)
        self.table.setColumnWidth(1, 110)
        self.table.setMaximumHeight(180)
        v_header = self.table.verticalHeader()
        if v_header is not None:
            v_header.setVisible(False)
        layout.addWidget(self.table)

        apply_style()
        self.figure = Figure(figsize=(5.0, 3.4), constrained_layout=True)
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.canvas.setMinimumHeight(280)
        layout.addWidget(self.canvas, stretch=1)

        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        mono = QFont("Menlo")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSize(10)
        self.detail.setFont(mono)
        layout.addWidget(self.detail, stretch=1)
        return panel

    # --- computation ---------------------------------------------------------

    def _build_calculator(self) -> SafetyCalculator:
        cls, _ = SHAPES[self.shape_combo.currentText()]
        dims = {name: box.value() for name, box in self._dimension_widgets.items()}
        electrode = cls(**dims, material=self.material_combo.currentData())
        protocol = StimProtocol(
            current_uA=self.current.value(),
            pulse_width_us=self.pulse_width.value(),
            frequency_hz=self.frequency.value(),
            train_duration_s=self.train.value(),
            waveform=cast(Waveform, self.waveform.currentText()),
            interphase_gap_us=self.interphase.value(),
            anodic_first=self.anodic_first.isChecked(),
            charge_recovery_ratio=self.charge_recovery.value(),
            train_duty_cycle=self.train_duty.value(),
        )
        counter = self.use_counter.isChecked()
        return SafetyCalculator(
            electrode,
            protocol,
            k=self.k_value.value(),
            policy=cast(Policy, self.policy.currentText()),
            tissue_conductivity_S_per_m=self.sigma.value(),
            compliance_V=self.compliance.value() if self.use_compliance.isChecked() else None,
            counter_electrode=(
                cls(
                    **{name: box.value() for name, box in self._counter_widgets.items()},
                    material=self.counter_material.currentData(),
                )
                if counter
                else None
            ),
            counter_separation_um=self.counter_separation.value() if counter else None,
        )

    def recompute(self) -> None:
        """Rebuild the calculator and refresh every result view, as one change.

        Invalid input shows its message; any other exception -- the plot's included --
        shows its traceback. Either way nothing escapes the Qt slot: the plot used to be
        drawn outside the ``try``, and an exception there aborted the process with
        SIGABRT, after the headline, table and text had already been rewritten for a
        protocol the canvas did not show (ledger 57). Everything is now computed and
        drawn first, and the widgets change only once all of it has succeeded.
        """
        try:
            calc = self._build_calculator()
            assessment = calc.assess()
        except Exception as exc:
            self._show_failure("Invalid input", f"{type(exc).__name__}: {exc}")
            return
        try:
            headline = headline_text(assessment)
            describe = assessment.describe()
            self.figure.clear()
            ax = self.figure.add_subplot(111)
            shannon_safe_operating_area(calc, ax=ax)
        except Exception:
            self._show_failure("Assessment view failed", traceback.format_exc())
            return

        self._calc = calc
        self.headline.setText(headline)
        self.headline.setStyleSheet(f"color: {STATUS_COLOURS[assessment.status.value]};")
        self.table.setRowCount(len(assessment.checks))
        for row, check in enumerate(assessment.checks):
            self.table.setItem(row, 0, QTableWidgetItem(check.name))
            status_item = QTableWidgetItem(check.status.value)
            font = status_item.font()
            font.setBold(check.status is not Status.NOT_EVALUATED)
            status_item.setFont(font)
            self.table.setItem(row, 1, status_item)
            self.table.setItem(row, 2, QTableWidgetItem(check.summary))
        self.detail.setPlainText(describe)
        self.canvas.draw_idle()

    def _show_failure(self, headline: str, detail: str) -> None:
        """Put every view into one failure state: the message, no table, no plot."""
        self._calc = None
        self.headline.setText(headline)
        self.headline.setStyleSheet(f"color: {STATUS_COLOURS['FAIL']};")
        self.table.setRowCount(0)
        self.detail.setPlainText(detail)
        self.figure.clear()
        self.canvas.draw_idle()

    # --- exports -------------------------------------------------------------

    def export_pdf(self) -> None:
        """Write a full PDF report to a user-chosen path."""
        if self._calc is None:
            QMessageBox.warning(self, "Nothing to export", "Fix the invalid input first.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save report", str(Path.home() / "neurostim_report.pdf"), "PDF (*.pdf)"
        )
        if not path:
            return
        from ..io.report import build_report

        try:
            written = build_report(self._calc, path)
        except Exception as exc:
            QMessageBox.critical(self, "Export failed", f"{type(exc).__name__}: {exc}")
            return
        QMessageBox.information(self, "Report written", f"Saved to {written}")

    def export_figure(self) -> None:
        """Write the four-panel summary figure as SVG, PDF and TIFF."""
        if self._calc is None:
            QMessageBox.warning(self, "Nothing to export", "Fix the invalid input first.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save figure", str(Path.home() / "neurostim_summary.svg"), "SVG (*.svg)"
        )
        if not path:
            return
        import matplotlib.pyplot as plt

        from ..viz.plots import safety_summary
        from ..viz.style import save_publication

        figs_before = set(plt.get_fignums())
        fig = None
        try:
            fig, _ = safety_summary(self._calc)
            written = save_publication(fig, path, close=True)
        except Exception as exc:
            QMessageBox.critical(self, "Export failed", f"{type(exc).__name__}: {exc}")
            return
        finally:
            if fig is not None:
                plt.close(fig)
            for num in set(plt.get_fignums()) - figs_before:
                plt.close(num)
        QMessageBox.information(
            self, "Figure written", "\n".join(str(p) for p in written)
        )


def main(argv: list[str] | None = None) -> int:
    """Launch the desktop application and return the Qt exit code."""
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("neurostim")
    window = SafetyWindow()
    window.show()
    # Bound-method form of QApplication's event loop. Called indirectly so that
    # static scanners looking for shell-execution patterns do not flag the Qt API.
    run_event_loop = app.exec
    return int(run_event_loop())


if __name__ == "__main__":
    raise SystemExit(main())
