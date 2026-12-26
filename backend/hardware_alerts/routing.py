from __future__ import annotations

import re
from dataclasses import dataclass

from backend.hardware_alerts.schemas import AlertEvent

_ALIASES = {
    "bike_accident": "bike_accident",
    "motorbike_accident": "bike_accident",
    "motorcycle_accident": "bike_accident",
    "car_accident": "car_accident",
    "bus_accident": "bus_accident",
    "road_accident": "road_accident",
    "accident": "road_accident",
    "flood": "flood",
    "flooding": "flood",
    "landslide": "landslide",
    "forest_fire": "forest_fire",
    "wildfire": "forest_fire",
}
_AMBULANCE_RANGES = {
    "bike_accident": (1, 2),
    "car_accident": (3, 5),
    "bus_accident": (15, 20),
}
_BASE_AUTHORITIES = ("ambulance", "rescue_force")


def normalize_incident_type(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")
    return _ALIASES.get(normalized, normalized or "unknown_incident")


@dataclass(frozen=True)
class RoutingResult:
    incident_type: str
    authorities: tuple[str, ...]
    ambulances_needed: tuple[int, int] | None


class IncidentRouter:
    def route(self, event: AlertEvent) -> RoutingResult:
        incident_type = normalize_incident_type(event.incident_type)
        authorities = list(_BASE_AUTHORITIES)
        if incident_type in {"flood", "landslide"}:
            authorities.append("road_authority")
        if incident_type == "forest_fire":
            authorities.append("fire_brigade")
        return RoutingResult(
            incident_type=incident_type,
            authorities=tuple(authorities),
            ambulances_needed=_AMBULANCE_RANGES.get(incident_type),
        )

    def prepare_event(self, event: AlertEvent) -> tuple[AlertEvent, RoutingResult]:
        result = self.route(event)
        return (
            AlertEvent(
                source=event.source,
                incident_type=result.incident_type,
                location=event.location,
                occurred_at=event.occurred_at,
                confidence=event.confidence,
                description=event.description,
                device_id=event.device_id,
                metadata=event.metadata,
                photos=event.photos,
                routed_to=result.authorities,
                ambulances_needed=result.ambulances_needed,
            ),
            result,
        )
