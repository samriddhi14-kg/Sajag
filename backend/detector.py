"""
Re-export MonkeyDetector from app.services.detector_service.
"""
from app.services.detector_service import MonkeyDetector, detector

__all__ = ["MonkeyDetector", "detector"]
