"""Notifications module for in-dashboard alerts and transactional outbox."""

from app.modules.notifications.models import Notification, NotificationOutbox
from app.modules.notifications.router import router

__all__ = ["Notification", "NotificationOutbox", "router"]
