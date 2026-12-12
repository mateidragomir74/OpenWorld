import random
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.clock import SimClock  # noqa: E402
from app.core.world import World  # noqa: E402
from app.quests.drafting import TemplateDrafter  # noqa: E402
from app.quests.engine import QuestEngine  # noqa: E402
from app.sim.crowd import CrowdSim, Scenario  # noqa: E402
from app.sim.taps import TapFeed  # noqa: E402

CONFIG_PATH = ROOT / "app" / "config" / "festival.json"
BP_CONFIG_PATH = ROOT / "app" / "config" / "festival.beachplease.json"


def build_env(seed=0, n_fans=300, autopilot=False, with_taps=True, drafter=None, config=None):
    """`config`: path or dict of another site config (default: festival.json)."""
    rng = random.Random(seed)
    clock = SimClock()
    world = World.from_config(config if config is not None else CONFIG_PATH, random.Random(rng.random()), n_sim_fans=n_fans)
    taps = TapFeed(world, clock, random.Random(rng.random())) if with_taps else None
    engine = QuestEngine(world, clock, random.Random(rng.random()), drafter or TemplateDrafter(), taps)
    engine.autopilot = autopilot
    crowd = CrowdSim(world, engine, clock, random.Random(rng.random()))
    scenario = Scenario(world, clock, random.Random(rng.random()))
    env = SimpleNamespace(world=world, clock=clock, taps=taps, engine=engine, crowd=crowd, scenario=scenario, rng=rng)

    def step(dt=15.0, n=1, drift=True, use_crowd=True):
        """One simulated tick, in the order the server uses: scenario, taps, crowd, engine."""
        events = []
        for _ in range(n):
            clock.advance(dt)
            if drift:
                scenario.tick()
            if taps:
                events += taps.tick()
            if use_crowd:
                events += crowd.tick()
            events += engine.tick()
        return events

    env.step = step
    return env


@pytest.fixture
def make_env():
    return build_env


@pytest.fixture
def env():
    return build_env()


@pytest.fixture
def config_path():
    return CONFIG_PATH


# The few tests that make up most of the suite's run time. `pytest -q -m "not slow"` skips them (about 30 s instead of 2.5 min);
# run the full suite before anything goes to main. Refresh the list with `pytest --durations=15`.
SLOW = {
    "test_headless.py": None,           # whole file: long headless simulations
    "test_counter.py": None,            # head counter on rendered frames
    "test_media.py": None,              # ffmpeg edits
    "test_clips.py": None,
    "test_invariants.py": {"test_thousand_random_runs_violate_nothing"},
    "test_server.py": {"test_upload_accepts_real_video_and_completes"},
}


def pytest_collection_modifyitems(items):
    for it in items:
        names = SLOW.get(it.path.name, ())
        if names is None or it.originalname in names or it.name in names:
            it.add_marker(pytest.mark.slow)
