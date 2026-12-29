"""Auto-fix by orchestrating matplotlib's own layout machinery.

Greedy ladder: apply a strategy, re-detect, keep it only if total severity did
not increase. v1 is orchestration-only: no custom solver.
"""

from dataclasses import dataclass
import math
from copy import deepcopy

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib import pyplot as plt

from . import check


@dataclass
class AutofixResult:
    actions: list
    residual: object  # CollisionReport


def _strategy_tight_layout(fig):
    try:
        fig.tight_layout()
        return True
    except Exception:
        return False


def _strategy_constrained_layout(fig):
    try:
        fig.set_layout_engine("constrained")
        fig.canvas.draw()
        return True
    except Exception:
        return False


def _strategy_relocate_legends(fig):
    moved = False
    for ax in fig.axes:
        leg = ax.get_legend()
        # set_loc preserves handles, styling, identity and callback references.
        # Older Matplotlib releases lack this public setter; skip the strategy.
        if leg is not None and callable(getattr(leg, "set_loc", None)):
            leg.set_loc("best")
            moved = True
    return moved


def _strategy_rotate_xticks(fig):
    rotated = False
    for ax in fig.axes:
        if ax.get_xticklabels():
            for lbl in ax.get_xticklabels():
                lbl.set_rotation(45)
                lbl.set_ha("right")
            rotated = True
    return rotated


STRATEGIES = [
    ("constrained_layout", _strategy_constrained_layout),
    ("tight_layout", _strategy_tight_layout),
    ("relocate_legends", _strategy_relocate_legends),
    ("rotate_xticks", _strategy_rotate_xticks),
]


class AutofixRollbackError(RuntimeError):
    """A custom layout or draw callback prevented restoration."""


class _LayoutSnapshot:
    """Capture built-in layout state without replacing the figure's artists."""

    def __init__(self, fig):
        self.fig = fig
        self.engine = fig.get_layout_engine()
        self.subplotpars = {
            key: getattr(fig.subplotpars, key)
            for key in ("left", "right", "top", "bottom", "wspace", "hspace")
        }
        self.axes = []
        for ax in fig.axes:
            legend = ax.get_legend()
            loc = legend._loc if legend is not None and callable(getattr(legend, "set_loc", None)) else None
            labels = [(label.get_rotation(), label.get_ha()) for label in ax.get_xticklabels(which="both")]
            self.axes.append((ax.get_position(original=True).frozen(),
                              ax.get_position().frozen(), ax.get_in_layout(),
                              ax.get_anchor(), loc, labels))

    def apply(self, fig, *, freeze):
        if len(fig.axes) != len(self.axes):
            raise AutofixRollbackError("axes changed during layout trial")
        # Validate all mappings before mutating any artist.
        for ax, (_, _, _, _, loc, labels) in zip(fig.axes, self.axes):
            if len(ax.get_xticklabels(which="both")) != len(labels):
                raise AutofixRollbackError("tick identities changed during layout trial")
            if loc is not None and not callable(getattr(ax.get_legend(), "set_loc", None)):
                raise AutofixRollbackError("legend identity changed during layout trial")
        fig.set_layout_engine("none")
        fig.subplotpars.update(**self.subplotpars)
        for ax, (original, active, in_layout, anchor, loc, labels) in zip(fig.axes, self.axes):
            ax.set_anchor(anchor)
            ax.set_position(original, which="original")
            ax.set_position(active, which="active")
            ax.set_in_layout(in_layout)
            if loc is not None:
                ax.get_legend().set_loc(loc)
            for label, (rotation, ha) in zip(ax.get_xticklabels(which="both"), labels):
                label.set_rotation(rotation)
                label.set_ha(ha)
        # An accepted layout is frozen as coordinates. This avoids another
        # automatic layout pass undoing the very geometry that was scored.
        if not freeze:
            fig.set_layout_engine(self.engine)
        fig.canvas.draw()


def _score_close(a, b):
    # Renderer-dependent subpixel variation is harmless at this scale.
    return math.isclose(a, b, rel_tol=1e-7, abs_tol=1e-6)


def _restore_and_check(snapshot, before, check_kwargs):
    try:
        snapshot.apply(snapshot.fig, freeze=False)
        actual = check(snapshot.fig, **check_kwargs)
    except Exception as exc:
        raise AutofixRollbackError("could not restore figure layout") from exc
    if not _score_close(actual.total(), before):
        raise AutofixRollbackError(
            f"restored layout score {actual.total()} differs from baseline {before}"
        )
    return actual


def autofix(fig, **check_kwargs):
    """Speculatively score isolated figure copies; apply only improvements.

    Accepted geometry is transferred to the original artists and frozen,
    then independently scored on the original renderer. Uncopyable figures
    are left unchanged; unexpected custom draw callbacks that prevent
    restoration raise an explicit error rather than returning a stale report.
    """
    actions = []
    best = check(fig, **check_kwargs)

    for name, strategy in STRATEGIES:
        if not best.has_collisions:
            break
        before = best.total()
        snapshot = _LayoutSnapshot(fig)
        trial = None
        try:
            trial = deepcopy(fig)
            FigureCanvasAgg(trial)
            candidate_baseline = check(trial, **check_kwargs)
            # A copy must represent the same initial layout.
            if not _score_close(candidate_baseline.total(), before):
                continue
            applied = strategy(trial)
            if not applied:
                continue
            trial.canvas.draw()
            candidate = check(trial, **check_kwargs)
            if candidate.total() > before:
                continue
            new_layout = _LayoutSnapshot(trial)
        except Exception:
            # No original layout operations have been attempted.
            continue
        finally:
            if trial is not None:
                # Matplotlib deepcopy can register a cloned pyplot manager.
                # Close by identity; the caller’s figure remains untouched.
                plt.close(trial)

        try:
            new_layout.apply(fig, freeze=True)
            actual = check(fig, **check_kwargs)
            if actual.total() <= before or _score_close(actual.total(), before):
                best = actual
                actions.append(name)
            else:
                best = _restore_and_check(snapshot, before, check_kwargs)
        except Exception:
            best = _restore_and_check(snapshot, before, check_kwargs)

    actual = check(fig, **check_kwargs)
    if actual.total() > best.total() and not _score_close(actual.total(), best.total()):
        raise AutofixRollbackError("figure score changed after final draw")
    return AutofixResult(actions=actions, residual=actual)
