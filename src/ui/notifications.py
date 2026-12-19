"""Desktop notifications (QSystemTrayIcon) and in-app notification center."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QSystemTrayIcon

from src.config import APP_NAME
from src.core.models import NotificationItem


class NotificationManager(QObject):
    """Emits deduplicated desktop notifications and maintains an in-app notification log."""

    notifications_changed = Signal()
    open_app_requested = Signal()

    def __init__(self, icon: QIcon, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._enabled = True
        self._items: list[NotificationItem] = []
        self._seen_event_keys: set[str] = set()

        self._tray: QSystemTrayIcon | None = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self._tray = QSystemTrayIcon(icon, self)
            self._tray.setToolTip(APP_NAME)
            self._tray.messageClicked.connect(self.open_app_requested.emit)
            self._tray.activated.connect(self._on_tray_activated)
            self._tray.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.open_app_requested.emit()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled

    def set_icon(self, icon: QIcon) -> None:
        if self._tray is not None:
            self._tray.setIcon(icon)

    def items(self) -> list[NotificationItem]:
        return list(self._items)

    def unread_count(self) -> int:
        return sum(1 for it in self._items if not it.read)

    def mark_all_read(self) -> None:
        self._items = [
            NotificationItem(
                id=it.id,
                title=it.title,
                message=it.message,
                level=it.level,
                created_at=it.created_at,
                file_path=it.file_path,
                read=True,
            )
            for it in self._items
        ]
        self.notifications_changed.emit()

    def clear(self) -> None:
        self._items.clear()
        self.notifications_changed.emit()

    def notify(
        self,
        *,
        event_key: str,
        title: str,
        message: str,
        level: Literal["info", "success", "warning", "error"] = "info",
        file_path: str | None = None,
    ) -> bool:
        """Record an in-app notification and optionally show a desktop toast once per event_key."""
        if event_key in self._seen_event_keys:
            return False
        self._seen_event_keys.add(event_key)
        if len(self._seen_event_keys) > 1000:
            self._seen_event_keys.clear()

        item = NotificationItem(
            id=uuid.uuid4().hex[:10],
            title=title,
            message=message,
            level=level,
            created_at=datetime.now().strftime("%H:%M:%S"),
            file_path=file_path,
            read=False,
        )
        self._items.insert(0, item)
        if len(self._items) > 100:
            self._items = self._items[:100]
        self.notifications_changed.emit()

        if self._enabled and self._tray is not None:
            tray_icon = (
                QSystemTrayIcon.MessageIcon.Critical
                if level == "error"
                else (
                    QSystemTrayIcon.MessageIcon.Warning
                    if level == "warning"
                    else QSystemTrayIcon.MessageIcon.Information
                )
            )
            self._tray.showMessage(f"{APP_NAME} · {title}", message, tray_icon, 4500)
        return True
