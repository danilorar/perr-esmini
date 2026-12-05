# radar.py — design notes

## What it does each step

Every simulation step, esmini sends the true state of all objects. `radar.py` answers:
"what does the sensor actually report?" Three things happen in order:

1. Compute SNR — how strong is the return this step?
2. Apply range noise — shift range by a correlated noise value
3. Apply miss — maybe mark seen=False

---

## Step 1 — Compute SNR

```
RCS  = look up target class in a table  (car=10, cyclist=1, truck=20, ...)
SNR  = k · RCS · A / R⁴

  R  = target['true_range']       comes from esmini automatically
  A  = env_factor[environment]    user sets "clear"/"rain"/"fog" in JSON
  k  = radar constant             represents transmit power, antenna gain, wavelength
```

SNR is a single number per target per step. High = strong signal. Low = weak signal.

`target['snr'] = SNR` is written so downstream plugins (`identification`, `box`) can read it.

---

## Step 2 — Range noise (replaces ou.py)

Same Ornstein-Uhlenbeck structure as `ou.py` — noise is correlated in time (drifts
slowly, then pulls back). The only difference: sigma comes from SNR instead of a
fixed percentage:

```
sigma = c1 / sqrt(SNR)
```

Larger sigma when SNR is low (far away or small target). The OU sequences are
pre-computed at `__init__` time for the full run, same as `ou.py` does it now.

---

## Step 3 — Miss detection (replaces detection.py)

Instead of a fixed miss_rate, the probability of detection this frame is:

```
Pd = 1 / (1 + exp(-(SNR_db - threshold) / sharpness))
```

When SNR >> threshold → Pd ≈ 1 → almost never misses.
When SNR << threshold → Pd ≈ 0 → almost always misses.

Same lost-target behaviour as `detection.py` (vanish or predict).

---

## User settings (JSON config)

```json
{"type": "radar", "environment": "clear", "snr_threshold_db": 13.0}
```

| Setting | What it controls |
|---|---|
| `environment` | `clear` / `rain` / `fog` — sets attenuation factor A |
| `snr_threshold_db` | SNR level where Pd = 0.5 — how resistant is this radar? |
| `tau_s` | OU correlation time (default 0.5 s, same as ou.py) |
| `lost_target` | `vanish` or `predict` — behaviour when target is missed |

Everything else (R, RCS, noise magnitude, Pd) is computed automatically.

---

## RCS table (built into the plugin, not user-configurable)

| Class | RCS (m²) | Notes |
|---|---|---|
| truck | 20 | Very strong return |
| car | 10 | Standard return |
| cyclist | 1 | Weak return |
| bicycle | 1 | Weak return |
| pedestrian | 0.5 | Very weak return |
| default | 5 | Anything not in the table |

---

## What it writes to the target dict

| Field | What it means |
|---|---|
| `target['snr']` | SNR this step — readable by identification and box |
| `target['range']` | shifted by OU noise derived from SNR |
| `target['seen']` | False if the miss draw fires |
| `target['log']` | snr_db, sigma_m, missed — logged to perception_applied.tsv |

---

## Code skeleton

```python
SETTINGS = {
    'environment':      'clear',
    'snr_threshold_db': 13.0,
    'tau_s':            0.5,
    'lost_target':      'vanish',
}

RCS_TABLE = {'truck': 20.0, 'car': 10.0, 'cyclist': 1.0, 'bicycle': 1.0, 'pedestrian': 0.5}
ENV       = {'clear': 1.0, 'rain': 0.5, 'fog': 0.3}
K         = 1e6   # radar constant (normalised so SNR ~ 1 at 50 m for a car)
C1        = 1.0   # noise scale: sigma = C1 / sqrt(SNR)

class Error:
    def __init__(self, settings, run):
        # pre-compute OU z sequences — one per target, same structure as ou.py

    def perceive(self, step, t, ego, targets):
        for target in targets:
            R   = target['true_range']
            rcs = RCS_TABLE.get(target_class, 5.0)
            snr = K * rcs * ENV[environment] / R**4

            target['snr'] = snr                      # share downstream

            sigma = C1 / math.sqrt(max(snr, 1e-9))
            target['range'] += sigma * self.z[name][step]   # OU noise

            snr_db = 10 * math.log10(max(snr, 1e-30))
            pd     = 1 / (1 + math.exp(-(snr_db - threshold) / sharpness))
            if self.miss_draw[name][step] > pd:
                target['seen'] = False
```

---

## Relationship to existing plugins

| Plugin | Status | Reason |
|---|---|---|
| `ou` | kept, unchanged | still useful for single-variable sensitivity studies |
| `detection` | kept, unchanged | same reason |
| `identification` | small change | reads `target['snr']` to derive wrong_rate if present |
| `box` | small change | reads `target['snr']` to vary dimension uncertainty if present |
| `size` | no change | downstream of identification; coupling is automatic |
| `fitted` | no change | already data-driven; alternative to radar.py, not replaced by it |
| `fov` | new, done | geometry gate; runs before radar.py in the chain |

## Chain order in JSON

```json
{"errors": [
    {"type": "fov",   "fov_deg": 60,  "max_range_m": 150},
    {"type": "radar", "environment": "clear", "snr_threshold_db": 13.0}
]}
```
