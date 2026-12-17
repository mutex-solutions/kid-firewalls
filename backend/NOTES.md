# Backend

This is a synthetic, loopback-only service with no monitoring. Management POSTs require `X-Kidfw-Lab: 1` and JSON. The header prevents accidental cross-origin actions; it is not authentication. Never expose the management listener. See the API and operations guides in `docs/`.
