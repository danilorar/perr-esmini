# Perception errors on esmini

How much does an imperfect sensor change what an automatic emergency brake (AEB) does?
This pipeline runs rear-end scenarios in [esmini](https://github.com/esmini/esmini) with an AEB controller, adds
perception errors (wrong distance, missed detections, wrong size) to what the controller sees, and records
whether the car crashes. The controller reacts to the errors, so the loop is closed.

![Closed loop: esmini gives the true state, the perception error model turns it into the perceived object list, and the controller under test sends brake and throttle commands back](docs/figures/architecture.png)

*The controller receives only the perceived object list. Collisions are measured on the true state.
The class is logged but not sent to the controller.*

**Main finding:** collisions come from bursts of missed detections around the moment the AEB should brake. A crash
map plus the detection model predicts how often each test crashes.

**Report:** _link will be added here (work in progress)._

The report's results use error values fitted on the K-Radar dataset (configs in `configs/kradar_fitted/`,
see [docs/KRADAR.md](docs/KRADAR.md)). Other configs use assumed values and show
sensitivity, not measured sensor risk.

## Setup

You need Python 3.11 or newer, about 3 GB of disk and a C++ compiler with CMake:

- **Windows:** Visual Studio with "Desktop development with C++".
- **macOS:** `xcode-select --install` and `brew install cmake`.

```bash
git clone https://github.com/danilorar/perr-esmini.git
cd perr-esmini
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r pipeline/requirements.txt
python -m pipeline setup           # downloads and builds esmini (a few minutes the first time)
python -m unittest discover tests
```

## Quick start

```bash
python -m pipeline run configs/lost_target.json --output output/my_run   # one simulation
python -m pipeline replay output/my_run                                   # watch it in the esmini viewer
python -m pipeline grid experiments/smoke.json                            # many simulations
python -m pipeline list                                                   # controllers, error plugins, scenarios
```

A run writes `summary.json` (collision, impact speed, times, smallest gap and TTC) plus per-step tables and plots.
A grid writes `results.csv` (one row per run) and `summary.csv` to `output/grids/<name>/`.

A configuration lists only what differs from the defaults:

```json
{"scenario": "gidas_1549178", "errors": [{"type": "ou", "mae_pct": 5.0}], "seed": 0}
```

## How it works

Before each controller step, esmini sends the true state of every object to Python. Error plugins
(`pipeline/errors/`, one file each) change what the controller sees, for that step only. Collisions, logs and
replays stay true, so any controller gets the errors with no extra code.

## Where to read more

| Topic | File |
|---|---|
| Result files, grid format, all error plugins and their settings | [docs/USAGE.md](docs/USAGE.md) |
| Adding an error plugin, a controller or a scenario | [docs/EXTENDING.md](docs/EXTENDING.md) |
| Every grid that was run, and why | [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md) |
| K-Radar data and the fitted error values | [docs/KRADAR.md](docs/KRADAR.md) |
| Figures and summary numbers for the report | [report_data/README.md](report_data/README.md) |

## Good to know

- The real crash cases are TASC data, even where a file or ID says GIDAS. The K-Radar tables and TASC case folders are
  not in this public repository (licence and teacher's data). See [docs/USAGE.md](docs/USAGE.md#k-radar-data).
- The same seed gives the same result on the same machine.
- AI agents must not read the HiDrive sources: see `pipeline/controllers/hidrive/AGENTS.md`.
