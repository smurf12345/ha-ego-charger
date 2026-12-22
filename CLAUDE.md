# ha-ego-charger

Public Home Assistant integration for EGO Wi-Fi chargers. The research, captures and working plan are in the sibling project `ego-ch7000` (`docs/ha-integration-plan.md`).

## Rules
- Public repo: no real addresses, serials, login IDs, recordings or EGO code. Test IDs are made up (`tests/frames.py`).
- Monitoring only. Send chargers nothing beyond the registration replies in `azure.py`.
- `decoder.py`, `azure.py`, `listener.py` and `estimate.py` stay free of Home Assistant imports. `decoder.py` and `docs/protocol.md` start in `ego-ch7000`; copy changes across.
- Creating the GitHub repo, pushing and releasing need the user's yes. A push to `main` that changes the integration publishes a release.

## Tests
- `uv run --no-project pytest` (environment on the LifeOS server: `~/.cache/ego-ha-venv`)
- After changing `mosquitto/` or `mqtt_source.py`: `tests/broker/pull_app.py ROOTFS` (needs `zstandard`), then `tests/broker/run.sh ROOTFS` and `run.sh ROOTFS PYTHON e2e.py CONFIG_DIR broker`.
