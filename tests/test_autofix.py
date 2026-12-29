import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

import collint
from collint.autofix import autofix


def test_autofix_reduces_or_clears_clipping():
    fig, ax = plt.subplots(figsize=(2, 2))
    ax.plot(range(10), range(10))
    ax.set_ylabel("a very long y axis label that gets clipped at the edge")
    before = collint.check(fig).total()
    result = autofix(fig)
    after = result.residual.total()
    assert after <= before
    plt.close(fig)


def test_autofix_never_worse_on_clean_figure():
    fig, ax = plt.subplots()
    ax.plot([0, 1, 2], [0, 1, 0])
    before = collint.check(fig).total()
    result = autofix(fig)
    after = result.residual.total()
    assert after <= before
    assert isinstance(result.actions, list)
    plt.close(fig)


def test_rejected_layout_restores_actual_figure(monkeypatch):
    import importlib
    module = importlib.import_module("collint.autofix")
    fig, ax = plt.subplots(figsize=(2, 2))
    ax.plot([0, 1], [0, 1])
    ax.set_ylabel("very very long y label")
    ax.set_xticks(range(10))
    ax.set_xticklabels([f"label-{i}" for i in range(10)])
    before = collint.check(fig).total()
    original = ax.get_position().bounds
    original_in_layout = ax.get_in_layout()

    def worse(fig):
        ax = fig.axes[0]
        ax.set_position([-.5, -.5, .8, .8])
        ax.get_xticklabels()[0].set_rotation(90)
        return True

    monkeypatch.setattr(module, "STRATEGIES", [("worse", worse)])
    result = module.autofix(fig)
    assert result.actions == []
    assert result.residual.total() == collint.check(fig).total()
    assert result.residual.total() == before
    assert ax.get_position().bounds == original
    assert ax.get_in_layout() == original_in_layout
    assert ax.get_xticklabels()[0].get_rotation() == 0
    plt.close(fig)


def test_partial_failure_rolls_back(monkeypatch):
    import importlib
    module = importlib.import_module("collint.autofix")
    fig, ax = plt.subplots(figsize=(2, 2))
    ax.set_ylabel("very very long y label")
    ax.set_xticks(range(10))
    ax.set_xticklabels([f"label-{i}" for i in range(10)])
    before = collint.check(fig).total()

    def partial(fig):
        ax = fig.axes[0]
        ax.set_position([-.5, -.5, .8, .8])
        return False

    monkeypatch.setattr(module, "STRATEGIES", [("partial", partial)])
    result = module.autofix(fig)
    assert result.actions == []
    assert result.residual.total() == collint.check(fig).total() == before
    plt.close(fig)


def test_trials_do_not_leak_or_close_original_figures():
    fig, ax = plt.subplots(figsize=(2, 2))
    ax.set_xticks(range(12))
    ax.set_xticklabels([f"long label {i}" for i in range(12)])
    before = set(plt.get_fignums())
    autofix(fig)
    assert set(plt.get_fignums()) == before
    assert plt.fignum_exists(fig.number)
    plt.close(fig)
