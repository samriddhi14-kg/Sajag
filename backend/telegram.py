"""
Re-export TelegramService from app.services.telegram_service.
"""
from app.services.telegram_service import TelegramService, telegram_service

__all__ = ["TelegramService", "telegram_service"]
