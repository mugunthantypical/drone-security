import pytest

from dronesec.runtime import build


@pytest.fixture
def make_rt(tmp_path):
    """Instant-clock sim runtime with an isolated DB and evidence folder."""
    def _make(scenario="quiet", **settings_overrides):
        rt = build({"mode": "sim", "time_scale": 0}, scenario=scenario)
        from dronesec.storage.db import Store
        store = Store(f"sqlite:///{tmp_path}/test.db")
        rt.store = rt.agent.store = rt.agent.incidents.store = rt.agent.planner.store = rt.adapter.store = store
        rt.agent.incidents.evidence_dir = tmp_path
        rt.agent.incidents.notifiers = []  # no console spam, no Telegram from tests
        rt.agent.incidents.camera_notifiers = []
        for k, v in settings_overrides.items():
            rt.agent.settings["safety"][k] = v
        return rt
    return _make
