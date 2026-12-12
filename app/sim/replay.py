"""Replay of a crowd-simulator run (payments.csv, gps.csv) as the app's payment feed and app-GPS feed. All SIMULATED.

Time base: run time t_run = (clock.now() - t0) mod duration_s, in simulated seconds. At --speed 10 an 11 minute run
loops every 66 real seconds. On a loop wrap, or when `world.epoch` changes (the scenario reset), the estimators are
reset and the replay starts from the beginning of the run.

Payments drive ReplayTapFeed for the app zones that are mapped bars; every other zone keeps TapFeed's Poisson taps.
GPS is a second estimate only: nothing here calls world.set_base or touches camera-driven zones.
"""
from __future__ import annotations

import bisect
import csv
import json
import shutil
import subprocess
from pathlib import Path

from app.sensing.gps import GpsZoneEstimator
from app.sensing.payments import BarActivity
from app.sim.taps import TapFeed

ROOT = Path(__file__).resolve().parents[2]
GENERATE_TIMEOUT_S = 120


def load_sensor_config(path) -> tuple[dict, str | None]:
    """(config, error). A missing or broken file gives ({}, reason): the app still starts."""
    try:
        p = Path(path)
        if not p.is_absolute():
            p = ROOT / p
        return json.loads(p.read_text(encoding="utf-8")), None
    except (OSError, ValueError) as e:
        return {}, f"sensors config unreadable ({path}): {type(e).__name__}: {e}"


class SensorReplay:
    def __init__(self, cfg: dict, world, clock, *, root: Path = ROOT, config_error: str | None = None):
        self.cfg, self.world, self.clock, self.root = cfg or {}, world, clock, Path(root)
        self.available, self.reason = False, config_error or "not loaded"
        self.zone_map: dict[str, str] = dict(self.cfg.get("zone_map") or {})        # sim zone -> app zone
        self.terminal_map: dict[str, str] = dict(self.cfg.get("terminal_map") or {})  # sim terminal -> app terminal
        self.people_scale = float(self.cfg.get("people_scale", 1.0))
        self.note = self.cfg.get("note", "")
        self.run_dir: Path | None = None
        self.duration_s = 0.0
        self.t_run = 0.0
        self._pay: list[dict] = []
        self._fix: list[dict] = []
        self._pay_t: list[float] = []
        self._truth_t: list[float] = []
        self._truth_visitors: list[float] = []
        self._p_i = self._f_i = 0
        self._cycle = 0
        self._t0 = clock.now()
        self._epoch = world.epoch
        self._idle: dict[str, bool] = {}
        self._est: dict | None = None
        self._events: list[dict] = []
        self.bars: list[str] = []
        self.bar_zone: dict[str, str] = {}        # sim bar -> app zone
        self.mapped_zones: set[str] = set()       # app zones fed by payments
        self.unmapped_terminals = 0
        if config_error:
            return
        try:
            self._load()
        except Exception as e:  # noqa: BLE001  (the app must start and work without the replay)
            self.available, self.reason = False, f"sensor replay unavailable: {type(e).__name__}: {e}"
            return
        self.available, self.reason = True, "ok"
        self._reset_estimators()
        self.tick()

    # ------------------------------------------------------------------ loading
    def _resolve(self, key: str) -> Path | None:
        v = self.cfg.get(key)
        if not v:
            return None
        p = Path(v)
        return p if p.is_absolute() else self.root / p

    def _ensure_run(self) -> Path:
        run = self._resolve("run")
        if run is None:
            raise FileNotFoundError("no run folder in the sensors config")
        if (run / "scenario_resolved.json").exists() and (run / "payments.csv").exists():
            return run
        scenario = self._resolve("scenario")
        if scenario is None:
            raise FileNotFoundError(f"run folder missing: {run}")
        node = shutil.which("node")
        if node is None:
            raise FileNotFoundError(f"run folder missing ({run}) and node is not on PATH to generate it")
        if not scenario.exists():
            raise FileNotFoundError(f"run folder missing ({run}) and scenario missing ({scenario})")
        print(f"  sensors:    generating run {run.name} with node (once)...", flush=True)
        r = subprocess.run([node, "sim/tools/headless.mjs", str(scenario), "--out", str(run), "--quiet"],
                           cwd=self.root, capture_output=True, text=True, timeout=GENERATE_TIMEOUT_S)
        if r.returncode != 0:
            raise RuntimeError(f"headless.mjs failed ({r.returncode}): {(r.stderr or r.stdout).strip()[-300:]}")
        if not (run / "payments.csv").exists():
            raise FileNotFoundError(f"headless.mjs produced no payments.csv in {run}")
        return run

    def _load(self) -> None:
        run = self._ensure_run()
        self.run_dir = run
        resolved = json.loads((run / "scenario_resolved.json").read_text(encoding="utf-8"))
        self.duration_s = float(resolved["duration_s"])
        if self.duration_s <= 0:
            raise ValueError("duration_s must be positive")
        bars = ((resolved.get("sensors") or {}).get("payments") or {}).get("bars") or {}
        zones = json.loads((run / "zones_m.json").read_text(encoding="utf-8"))
        self._zones_m, self._origin = zones["zones"], zones["origin"]

        def rows(name):
            with open(run / name, newline="", encoding="utf-8") as f:
                return list(csv.DictReader(f))

        self._pay = sorted(({"t": float(r["t"]), "terminal": r["terminal_id"], "amount": float(r["amount"])}
                            for r in rows("payments.csv")), key=lambda r: r["t"])
        self._fix = sorted(({"t": float(r["t"]), "device": r["device_id"], "lat": float(r["lat"]), "lon": float(r["lon"]),
                             "acc": float(r["accuracy_m"])} for r in rows("gps.csv")), key=lambda r: r["t"])
        truth = rows("truth_zones.csv")
        self._truth_t = [float(r["t"]) for r in truth]
        self._truth_visitors = [float(r["visitors"]) for r in truth]
        if not self._truth_t:
            raise ValueError("truth_zones.csv is empty")
        self._pay_t = [r["t"] for r in self._pay]

        est = self.cfg.get("estimators") or {}
        self._pay_kw = dict(est.get("payments") or {})
        self._gps_kw = dict(est.get("gps") or {})
        self.bars = list(bars)
        self._bars_cfg = bars
        self.bar_zone = {b: self.zone_map[b] for b in self.bars if b in self.zone_map and self.zone_map[b] in self.world.zones}
        self.mapped_zones = set(self.bar_zone.values())
        self.gps_zones = {s: a for s, a in self.zone_map.items() if a in self.world.zones and s in self._zones_m}

    def _reset_estimators(self) -> None:
        self.bar_activity = BarActivity(self._bars_cfg, start_t=0.0, **self._pay_kw)
        self.gps = GpsZoneEstimator(self._zones_m, self._origin, **self._gps_kw)
        self._p_i = self._f_i = 0
        self._idle = {b: False for b in self.bars}
        self._est = None

    # ------------------------------------------------------------------ ticking
    def tick(self) -> None:
        """Deliver every payment and fix with t <= t_run not yet delivered. Safe to call more than once per tick."""
        if not self.available:
            return
        now = self.clock.now()
        if self._epoch != self.world.epoch:
            self._epoch = self.world.epoch
            self._t0 = now
            self._cycle = 0
            self._events.clear()
            self._reset_estimators()
        elapsed = max(0.0, now - self._t0)
        cycle = int(elapsed // self.duration_s)
        t_run = elapsed - cycle * self.duration_s
        if cycle != self._cycle:
            self._cycle = cycle
            self._reset_estimators()
        self.t_run = t_run
        while self._p_i < len(self._pay) and self._pay[self._p_i]["t"] <= t_run:
            p = self._pay[self._p_i]
            self._p_i += 1
            bar = self.bar_activity.add(p["t"], p["terminal"], p["amount"])
            zone = self.bar_zone.get(bar) if bar else None
            if zone is None:
                continue
            term = self.terminal_map.get(p["terminal"])
            if term is None:
                self.unmapped_terminals += 1
                term = self.world.zones[zone].terminals[0] if self.world.zones[zone].terminals else p["terminal"]
            self._events.append({"type": "tap", "t": now, "terminal_id": term, "zone_id": zone, "amount": p["amount"],
                                 "simulated": True, "source": "replay"})
        while self._f_i < len(self._fix) and self._fix[self._f_i]["t"] <= t_run:
            f = self._fix[self._f_i]
            self._f_i += 1
            self.gps.add(f["t"], f["device"], lat=f["lat"], lon=f["lon"], accuracy_m=f["acc"])
        for bar, zone in self.bar_zone.items():
            idle = self.bar_activity.idle(bar, t_run)
            if idle and not self._idle[bar]:
                self._events.append({"type": "bar_idle", "t": now, "zone_id": zone, "simulated": True, "source": "replay",
                                     "rate": round(self.bar_activity.rate(bar, t_run), 2)})
            self._idle[bar] = idle
        self._est = self.gps.estimate(t_run, site_total=self._site_total(t_run))

    def _site_total(self, t_run: float) -> float:
        i = bisect.bisect_right(self._truth_t, t_run) - 1
        return self._truth_visitors[max(0, min(i, len(self._truth_visitors) - 1))]

    def drain_events(self) -> list[dict]:
        ev, self._events = self._events, []
        return ev

    # ------------------------------------------------------------------ queries
    def rate(self, zone_id: str) -> float:
        """Payments per simulated minute (window), 0.0 if the zone is not a replay bar."""
        for bar, z in self.bar_zone.items():
            if z == zone_id:
                return self.bar_activity.rate(bar, self.t_run)
        return 0.0

    def is_idle(self, zone_id: str) -> bool:
        for bar, z in self.bar_zone.items():
            if z == zone_id:
                return bool(self._idle.get(bar))
        return False

    def gps_people(self, zone_id: str) -> int | None:
        if not self.available or self._est is None:
            return None
        for sim, app in self.gps_zones.items():
            if app == zone_id:
                return int(round(self._est["people"].get(sim, 0.0) * self.people_scale))
        return None

    def gps_state(self) -> dict:
        if not self.available or self._est is None:
            return {"available": False, "simulated": True, "reason": self.reason}
        areas = []
        for sim, app in self.gps_zones.items():
            areas.append({"zone_id": app, "name": self.world.zones[app].name, "sim_zone": sim,
                          "people": int(round(self._est["people"].get(sim, 0.0) * self.people_scale)),
                          "phones": round(self._est["phones"].get(sim, 0.0), 1)})
        return {"available": True, "simulated": True, "run": self.run_dir.name, "t_run": round(self.t_run, 1),
                "duration_s": self.duration_s, "active_phones": self._est["active_phones"],
                "people_scale": self.people_scale, "note": self.note, "areas": areas}

    def status_line(self) -> str:
        if not self.available:
            return f"replay OFF ({self.reason})"
        return (f"replay ON, simulated run '{self.run_dir.name}' ({self.duration_s:.0f} s, loops), payments feed "
                f"{sorted(self.mapped_zones)}, GPS areas {sorted(self.gps_zones.values())}")


class ReplayTapFeed(TapFeed):
    """TapFeed whose mapped bar zones are fed by the replayed payments; every other zone keeps the Poisson taps."""

    def __init__(self, world, clock, rng, replay: SensorReplay):
        self.replay = replay
        super().__init__(world, clock, rng)

    def _init_state(self) -> None:
        super()._init_state()
        for zid in self.replay.mapped_zones:        # the parent's Poisson loop must not touch the replayed bars
            self._rate.pop(zid, None)
            self._idle.pop(zid, None)

    def tick(self) -> list[dict]:
        self.replay.tick()
        events = super().tick()
        events += self.replay.drain_events()
        return events

    def rate(self, zone_id: str) -> float:
        if zone_id in self.replay.mapped_zones:
            return self.replay.rate(zone_id)
        return super().rate(zone_id)

    def is_idle(self, zone_id: str) -> bool:
        if zone_id in self.replay.mapped_zones:
            return self.replay.is_idle(zone_id)
        return super().is_idle(zone_id)

    def source(self, zone_id: str) -> str:
        return "replay" if zone_id in self.replay.mapped_zones else "simulated"
