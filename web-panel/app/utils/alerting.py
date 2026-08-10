"""
Alerting: detecta servidor caído y avisa vía webhook genérico (ntfy-style) (V24).

Poll del estado del contenedor minecraft cada ALERT_INTERVAL segundos.
Transición running→down: POST down; down→running: POST recover.
Env: ALERT_WEBHOOK_URL (vacío = off), ALERT_TITLE, ALERT_INTERVAL.
"""

import logging
import os
import threading
import time

import requests

logger = logging.getLogger(__name__)


class AlertManager:
    def __init__(self, webhook_url: str = "", interval: int = 60, title: str = "MC Panel"):
        self.webhook_url = webhook_url
        self.interval = max(15, int(interval))
        self.title = title
        self._was_down = False
        self._thread = None
        self._stop = threading.Event()

    @property
    def enabled(self) -> bool:
        return bool(self.webhook_url)

    def _send(self, message: str, tags: str = "warning") -> None:
        try:
            requests.post(self.webhook_url, json={
                "topic": self.title,
                "message": message,
                "tags": [tags],
            }, timeout=10)
            logger.info(f"Alert sent: {message}")
        except Exception as e:
            logger.error(f"Alert webhook failed: {e}")

    def _check(self, is_running) -> None:
        """Máquina de estados: solo dispara en transiciones (V24)"""
        if self._was_down and is_running:
            self._was_down = False
            self._send(f"Servidor Minecraft vuelve a estar online (container={is_running})", tags="white_check_mark")
        elif not self._was_down and not is_running:
            self._was_down = True
            self._send("Servidor Minecraft está CAÍDO", tags="sos")

    def _loop(self, check_fn) -> None:
        while not self._stop.is_set():
            try:
                self._check(check_fn())
            except Exception as e:
                logger.error(f"Alert check failed: {e}")
            self._stop.wait(self.interval)

    def start(self, check_fn) -> None:
        """check_fn: callable → bool (container running)"""
        if not self.enabled or self._thread is not None:
            return
        self._thread = threading.Thread(target=self._loop, args=(check_fn,), daemon=True, name="alerting")
        self._thread.start()
        logger.info(f"Alerting ON (webhook={self.webhook_url[:40]}..., interval={self.interval}s)")

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
            self._thread = None