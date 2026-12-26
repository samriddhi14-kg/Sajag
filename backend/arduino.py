"""
Re-export ArduinoController from app.services.arduino_service.
"""
from app.services.arduino_service import ArduinoController, arduino_controller

__all__ = ["ArduinoController", "arduino_controller"]
