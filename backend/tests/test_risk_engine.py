from dronesec.auth.registry import BadgeRegistry
from dronesec.config import Checkpoint, load_settings, load_yaml
from dronesec.models import AuthStatus, Severity, TrackObservation
from dronesec.risk.engine import RiskEngine

S = load_settings()
ENGINE = RiskEngine(S["risk"], BadgeRegistry(load_yaml("authorized_registry.yaml")))
RESTRICTED = Checkpoint(id="CP-B", name="Server room", zone="server_room", restricted=True)
PUBLIC = Checkpoint(id="CP-A", name="Lobby", zone="public", restricted=False)


def obs(marker=None, dwell=1.0, frames=10, conf=0.85):
    return TrackObservation(track_id=1, confidence=conf, marker_id=marker,
                            first_seen=0, last_seen=dwell, frames_seen=frames)


def test_unbadged_person_in_restricted_zone_is_incident():
    a = ENGINE.evaluate(obs(dwell=3), RESTRICTED)
    assert a.auth is AuthStatus.UNVERIFIED
    assert a.severity is Severity.INCIDENT
    assert RiskEngine.classify(a) == "restricted_zone_intrusion"


def test_unbadged_person_in_public_area_is_not_a_threat():
    a = ENGINE.evaluate(obs(dwell=2), PUBLIC)
    assert a.severity is Severity.OBSERVATION


def test_authorized_staff_in_restricted_zone_is_not_flagged():
    a = ENGINE.evaluate(obs(marker=8, dwell=30), RESTRICTED)
    assert a.auth is AuthStatus.AUTHORIZED
    assert a.severity.rank < Severity.WARNING.rank


def test_badge_not_cleared_for_zone_is_unregistered():
    loading_bay = Checkpoint(id="X", name="x", zone="loading_bay", restricted=True)
    a = ENGINE.evaluate(obs(marker=8), loading_bay)  # Daniel is IT, not cleared for loading bay
    assert a.auth is AuthStatus.UNREGISTERED
    assert a.severity is Severity.INCIDENT


def test_loitering_builds_up_to_warning():
    assert ENGINE.evaluate(obs(dwell=2), PUBLIC).severity is Severity.OBSERVATION
    a = ENGINE.evaluate(obs(dwell=15), PUBLIC)
    assert a.severity is Severity.WARNING
    assert RiskEngine.classify(a) == "loitering"


def test_flicker_filter_ignores_brand_new_tracks():
    assert ENGINE.evaluate(obs(frames=1, dwell=10), RESTRICTED).severity is Severity.NONE


def test_threshold_offset_suppresses_incident():
    a = ENGINE.evaluate(obs(dwell=1), RESTRICTED, threshold_offset=15)
    assert a.severity is Severity.WARNING


def test_every_point_is_explained():
    a = ENGINE.evaluate(obs(dwell=5), RESTRICTED)
    assert abs(sum(f.points for f in a.factors) - a.score) < 0.2
    assert "restricted zone" in a.explanation
