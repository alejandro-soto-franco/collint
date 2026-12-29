"""Auto-fix by orchestrating matplotlib's own layout machinery.

Greedy ladder: apply a strategy, re-detect, keep it only if total severity did
not increase. v1 is orchestration-only: no custom solver.
"""

from dataclasses import dataclass
import math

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
    """Capture the state modified by the four built-in layout strategies."""

    def __init__(self, fig):
        self.fig = fig
        self.engine = fig.get_layout_engine()
        self.subplotpars = {
            key: getattr(fig.subplotpars, key)
            for key in ("left", "right", "top", "bottom", "wspace", "hspace")
        }
        self.axes = []
        self.legends = []
        self.labels = []
        for ax in fig.axes:
            self.axes.append((ax, ax.get_position(original=True).frozen(),
                              ax.get_position().frozen(), ax.get_in_layout(), ax.get_anchor()))
            legend = ax.get_legend()
            if legend is not None and callable(getattr(legend, "set_loc", None)):
                # Matplotlib has a public setter but no public getter.
                self.legends.append((legend, legend._loc))
            for label in ax.get_xticklabels(which="both"):
                self.labels.append((label, label.get_rotation(), label.get_ha()))

    def restore(self):
        # Disable automatic layout during geometry restoration. Restore the
        # original engine last so subsequent draws behave as before.
        self.fig.set_layout_engine("none")
        self.fig.subplotpars.update(**self.subplotpars)
        for ax, original, active, in_layout, anchor in self.axes:
            ax.set_position(original, which="original")
            ax.set_position(active, which="active")
            ax.set_anchor(anchor)
            ax.set_in_layout(in_layout)
        for legend, loc in self.legends:
            legend.set_loc(loc)
        for label, rotation, ha in self.labels:
            label.set_rotation(rotation)
            label.set_ha(ha)
        self.fig.set_layout_engine(self.engine)
        self.fig.canvas.draw()


def _restore_and_check(snapshot, before, check_kwargs):
    try:
        snapshot.restore()
        actual = check(snapshot.fig, **check_kwargs)
    except Exception as exc:
        raise AutofixRollbackError("could not restore figure layout") from exc
    if not math.isclose(actual.total(), before, rel_tol=1e-12, abs_tol=1e-12):
        raise AutofixRollbackError(
            f"restored layout score {actual.total()} differs from baseline {before}"
        )
    return actual


def autofix(fig, **check_kwargs):
    """Apply only non-worsening strategies and report the actual final figure.

    Rejected strategies roll back the built-in layout state. Custom artists
    or draw callbacks that defeat rollback cause an explicit exception rather
    than returning a misleading stale report.
    """
    actions = []
    best = check(fig, **check_kwargs)

    for name, strategy in STRATEGIES:
        if not best.has_collisions:
            break
        before = best.total()
        snapshot = _LayoutSnapshot(fig)
        try:
            applied = strategy(fig)
            fig.canvas.draw()
            after_report = check(fig, **check_kwargs)
        except Exception:
            _restore_and_check(snapshot, before, check_kwargs)
            raise
        if applied and after_report.total() <= before:
            best = after_report
            actions.append(name)
        else:
            best = _restore_and_check(snapshot, before, check_kwargs)

    # Ensure this is the score of the returned figure, not an earlier trial.
    actual = check(fig, **check_kwargs)
    if actual.total() > best.total() and not math.isclose(
        actual.total(), best.total(), rel_tol=1e-12, abs_tol=1e-12
    ):
        raise AutofixRollbackError("figure score changed after final draw")
    return AutofixResult(actions=actions, residual=actual)
