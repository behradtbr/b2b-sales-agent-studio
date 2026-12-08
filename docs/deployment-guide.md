# Deployment and operations

Local Python setup: see README. `python -m backend` binds loopback:8086. Set a unique random operator token (≥20 characters). The preview token in browser-check code is only for a disposable QA database and is never a production secret.

Docker setup: copy `.env.example` to `.env`, replace the token, then `docker compose up --build -d`. `docker compose logs --tail 100` and `/health` show service status. A named volume stores SQLite; never run `docker compose down -v` against live data unless intentionally deleting the database. Keep one API process: process-local locks serialize conversation mutation and SQLite coordinates queue claims. Stop the service during migrations or restore. This is a private local deployment; external DNS, TLS and hosting were not selected.

For local GPU inference, host.docker.internal resolves to the Docker host. A service bound only to host loopback may not be reachable from containers. Configure an explicit private interface/firewall or use the local Python deployment; never expose inference publicly. Generation and judge endpoints remain separate.

Scale path: PostgreSQL-backed state/outbox, distributed conversation locks, dedicated workers, external queue metrics, per-user identity/tenant controls and secrets manager. Measure workload/concurrency before choosing a distributed orchestrator. Current SQLite design is not claimed to scale horizontally.

Backups: `python scripts/backup.py /secure/backup.sqlite3` uses SQLite's online backup API; protect that file as prospect data. To restore, stop the service, retain the current database and WAL, replace with a verified backup under the correct volume owner, then run SQLite integrity checks and restart. Destination reconciliation is necessary after restoring older receipts because external side effects are not rolled back.

Production acceptance: provision HubSpot and verify fields/call association/readback, configure ElevenLabs and conduct blinded listening tests, verify designated Qwen serving and benchmark it, review client data/security policies and authorized outreach workflows. No guarantee of zero loss is possible without destination guarantees, infrastructure monitoring and backup/recovery validation.

Build environment exception observed here: the default Compose builder could not find docker-buildx. Legacy build then encountered a nested-container sysctl restriction. The verified workaround for the image build was `DOCKER_BUILDKIT=0 docker build --network=host -t northstar-sales-desk:local .`. This is a host-specific build workaround, not a requirement to expose the service or model APIs. Standard Compose remains the intended deployment on a conventional Docker host and must be tested there.

Container QA subsequently passed using a host-network container without the extra hardening flags: health, protected API, background delivery and named-volume persistence across restart. Retesting with read-only root, cap-drop and no-new-privileges failed at Python process execution (`operation not permitted`) on this nested host. Do not present this as verified hardened Compose deployment. The tested QA container/volume were removed; the built image remains available. The Compose security settings remain appropriate intended settings for a conventional host and require validation there.
