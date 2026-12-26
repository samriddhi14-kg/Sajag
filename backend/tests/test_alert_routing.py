from datetime import datetime, timezone

from backend.hardware_alerts.routing import IncidentRouter, normalize_incident_type
from backend.hardware_alerts.schemas import AlertEvent


def event(incident_type: str) -> AlertEvent:
    return AlertEvent(
        source="camera",
        incident_type=incident_type,
        location="Prithvi Highway",
        occurred_at=datetime.now(timezone.utc),
    )


def test_routes_every_incident_to_ambulance_and_rescue_force():
    result = IncidentRouter().route(event("unknown_hazard"))

    assert result.authorities == ("ambulance", "rescue_force")
    assert result.ambulances_needed is None


def test_routes_disasters_to_the_matching_additional_authority():
    router = IncidentRouter()

    assert router.route(event("flood")).authorities == (
        "ambulance",
        "rescue_force",
        "road_authority",
    )
    assert router.route(event("landslide")).authorities == (
        "ambulance",
        "rescue_force",
        "road_authority",
    )
    assert router.route(event("forest_fire")).authorities == (
        "ambulance",
        "rescue_force",
        "fire_brigade",
    )


def test_estimates_ambulances_per_accident_type():
    router = IncidentRouter()

    assert router.route(event("bike_accident")).ambulances_needed == (1, 2)
    assert router.route(event("car_accident")).ambulances_needed == (3, 5)
    assert router.route(event("bus_accident")).ambulances_needed == (15, 20)


def test_normalizes_common_incident_type_aliases():
    assert normalize_incident_type("Motorcycle Accident") == "bike_accident"
    assert normalize_incident_type("Forest Fire") == "forest_fire"
    assert normalize_incident_type("Flooding") == "flood"
