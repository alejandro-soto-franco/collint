# collint

![Python · Matplotlib](https://img.shields.io/badge/Python-Matplotlib-365987?style=flat-square)

A legend can sit inside the axes without covering a single point. Collint samples the pixels underneath it before reporting a collision. It also checks tick labels, annotations, colour bars and subplot boundaries in the rendered figure.

[Install](#install) · [Command line](#command-line)

<img src="docs/readme/example.png" alt="The same legend obscures part of a parabola on the left and sits in an empty part of the axes on the right." width="610">

Both boxes lie inside the axes. Only the first covers data. This schematic illustrates the pixel check in the [collision report](#report). [Figure source](docs/readme/example.tex)

## Install

Install the verified Linux x86_64 ABI3 wheel from PyPI (CPython 3.10+):

```bash
python -m pip install collint==0.1.2
```

For source installation, a Rust toolchain is required (the core is a compiled extension).

```bash
pip install git+https://github.com/alejandro-soto-franco/collint
```

Or from a clone:

```bash
git clone https://github.com/alejandro-soto-franco/collint
cd collint
pip install .
```

Supported Python versions: 3.10 to 3.13.

## Quick start

```python
import matplotlib.pyplot as plt
import collint

fig, ax = plt.subplots(figsize=(2, 2))
ax.plot(range(100), range(100))
ax.set_xticks(range(0, 100))
ax.set_xticklabels([f"label{i}" for i in range(100)])

report = collint.check(fig)
print(report.has_collisions)        # True
print(report.severity)              # worst overlap fraction
print(report.to_json())             # machine-readable list
```

`check` never mutates the figure. It draws the figure on an Agg renderer if needed and works headless.

## Report

`check` returns a `CollisionReport`:

```python
report = collint.check(fig)

report.has_collisions      # bool
report.collisions          # list of Collision
report.severity            # max severity across collisions (0.0 if none)
report.total()             # summed severity
report.exit_code()         # 0 if clean, 1 if any collision
report.by_type("text_text")  # collisions of one kind
report.to_json()           # JSON string
```

Each `Collision` has the two elements involved:

```python
for c in report.collisions:
    print(c.kind)           # "text_text" | "clipping" | "over_data" | "element_element"
    print(c.a_role, c.a_id) # e.g. "tick-label", "axes0.tick.140..."
    print(c.a_box)          # (x0, y0, x1, y1) in display pixels
    print(c.b_role, c.b_id)
    print(c.b_box)
    print(c.severity)       # overlap fraction, or clip overhang in pixels
```

## Auto-fixing

`autofix` tries to resolve collisions by applying matplotlib's own layout tools (constrained layout, tight layout, legend relocation, tick rotation), re-checking after each step and keeping a change only if it does not make things worse.

```python
result = collint.autofix(fig)
print(result.actions)            # e.g. ["constrained_layout"]
print(result.residual.has_collisions)  # what remains after fixing
```

`autofix` reports exactly which steps it applied. Strategies are scored on isolated figure copies. Accepted geometry is transferred to the existing artists and frozen, then the actual figure is scored again. If custom layout or draw callbacks prevent restoration, Collint raises an explicit error rather than returning a stale collision report.

## Annotated overlay

Save a copy of the figure with every colliding region outlined in red:

```python
from collint.overlay import render_overlay

report = collint.check(fig)
render_overlay(fig, report, "overlay.png")
```

The overlay is written to disk and the original figure is left unchanged.

## Command line

Point the CLI at a Python file that defines a module-level `fig`. It prints the JSON report and exits non-zero when collisions are found. A figure-generation pipeline can fail on that exit status.

```bash
collint myfigure.py
collint myfigure.py --overlay overlay.png
collint myfigure.py --no-pixels      # skip pixel confirmation, geometry only
```

```python
# myfigure.py
import matplotlib.pyplot as plt

fig, ax = plt.subplots()
ax.plot([0, 1, 2], [0, 1, 0])
```

Exit code is 0 when the figure is clean and 1 when it has collisions.

## pytest integration

Installing `collint` registers an `assert_no_collisions` fixture:

```python
def test_my_plot_is_clean(assert_no_collisions):
    fig = build_my_plot()
    assert_no_collisions(fig)
```

The assertion fails with the JSON report when the figure has collisions.

## savefig hook

Opt in to a warning every time a figure with collisions is saved:

```python
import collint
collint.install()

fig.savefig("out.png")   # warns if out.png has visual collisions
```

## Configuration

Thresholds can be passed to `check` (and through `autofix`):

```python
collint.check(
    fig,
    use_pixels=True,        # confirm over-data collisions by sampling pixels
    overlap_fraction=0.02,  # minimum overlap (fraction of the smaller box)
    clip_px=1.0,            # minimum clip overhang in pixels
    ink_fraction=0.05,      # minimum data ink under a decoration to confirm over-data
)
```

Defaults ignore sub-pixel and antialiasing noise. Set `use_pixels=False` to run geometry-only detection. This is faster but reports any legend or annotation whose bounding box overlaps a data artist, even over empty regions.
