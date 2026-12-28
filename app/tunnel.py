from __future__ import annotations

import asyncio
import logging
import re
from pathlib import Path

from app.config import Settings

logger = logging.getLogger(__name__)
SERVEO_URL_RE = re.compile(r"https://[a-zA-Z0-9.-]+\.serveousercontent\.com")


def _update_env_webapp_url(new_url: str, env_path: Path = Path(".env")) -> None:
    if not env_path.exists():
        return
    lines = env_path.read_text(encoding="utf-8").splitlines()
    updated = False
    new_lines = []
    for line in lines:
        if line.startswith("WEBAPP_URL="):
            new_lines.append(f"WEBAPP_URL={new_url}")
            updated = True
        else:
            new_lines.append(line)
    if not updated:
        new_lines.append(f"WEBAPP_URL={new_url}")
    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


async def run_auto_tunnel(settings: Settings) -> None:
    """Continuously maintains an HTTPS Serveo tunnel and updates settings.WEBAPP_URL."""
    while True:
        proc = None
        try:
            logger.info("Starting Serveo HTTPS tunnel for port %s...", settings.PORT)
            proc = await asyncio.create_subprocess_exec(
                "ssh",
                "-o", "StrictHostKeyChecking=no",
                "-o", "ServerAliveInterval=30",
                "-o", "ServerAliveCountMax=2",
                "-R", f"80:localhost:{settings.PORT}",
                "serveo.net",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            assert proc.stdout is not None
            while True:
                raw_line = await proc.stdout.readline()
                if not raw_line:
                    break
                line = raw_line.decode("utf-8", errors="ignore").strip()
                match = SERVEO_URL_RE.search(line)
                if match:
                    new_url = match.group(0)
                    if settings.WEBAPP_URL != new_url:
                        settings.WEBAPP_URL = new_url
                        _update_env_webapp_url(new_url)
                    logger.info("Active HTTPS tunnel updated: %s", new_url)
            await proc.wait()
            logger.warning("Serveo tunnel exited (code=%s). Reconnecting in 2s...", proc.returncode)
        except asyncio.CancelledError:
            if proc and proc.returncode is None:
                proc.terminate()
            raise
        except Exception as exc:
            logger.error("Auto-tunnel error: %s. Retrying in 5s...", exc)
            await asyncio.sleep(3)
        await asyncio.sleep(2)
