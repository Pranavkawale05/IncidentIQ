"""Generate steady synthetic checkout traffic against the owned Compose service."""

import asyncio
import json
from datetime import datetime, timezone

import httpx

from lab.telemetry import TIMEOUT, traced_get, tracer_provider


async def main() -> None:
    provider = tracer_provider("traffic")
    tracer = provider.get_tracer(__name__)
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, trust_env=False) as client:
            while True:
                try:
                    await traced_get(client, tracer, "gateway", "/checkout")
                except httpx.RequestError:
                    print(json.dumps({
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "service": "traffic", "event": "gateway_unreachable", "level": "WARNING",
                    }), flush=True)
                await asyncio.sleep(0.5)
    finally:
        provider.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
