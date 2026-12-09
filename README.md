# Vizio TV App Access & Pytest Suite

A lightweight Python client and `pytest` test suite for pairing with a Vizio SmartCast TV, launching/inspecting apps, sending remote key commands, and testing app behavior both offline (mocked) and against a live TV on your local network.

## Project Structure

- `src/vizio_tv/client.py` — `VizioSmartCastClient` for SmartCast local HTTPS/HTTP API (`7345` or `9000`)
- `src/vizio_tv/simulator.py` — `VizioTVSimulator` local stateful SmartCast TV simulator (`vizio-tv-sim`)
- `src/vizio_tv/models.py` — Data models (`AppInfo`, `PairingChallenge`, `VizioApiError`)
- `src/vizio_tv/cli.py` — CLI helper for pairing and launching apps
- `tests/` — `pytest` unit tests, simulator tests, and `@pytest.mark.live` integration tests

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Running Without a TV (Local Simulator)

Vizio does not offer an official standalone SmartCast TV simulator, so this project includes `vizio-tv-sim` to emulate the SmartCast REST API locally.

1. Start the simulator in one terminal:
   ```bash
   vizio-tv-sim --port 7345 --pin 1234
   ```
   Then open `http://127.0.0.1:7345` in your browser to view the simulated TV screen (active app, power state, volume, pairing PIN, and recent key commands).
2. In another terminal, pair or run commands against it using `--scheme http`:
   ```bash
   vizio-tv --ip 127.0.0.1 --port 7345 --scheme http pair
   vizio-tv --ip 127.0.0.1 --port 7345 --scheme http --token sim-default-token launch --app-id 1 --namespace 2 --name Netflix
   vizio-tv --ip 127.0.0.1 --port 7345 --scheme http --token sim-default-token current-app
   ```
3. Or run the `live` pytest suite against the running simulator:
   ```bash
   VIZIO_TV_IP=127.0.0.1 VIZIO_TV_PORT=7345 VIZIO_TV_SCHEME=http VIZIO_AUTH_TOKEN=sim-default-token VIZIO_APP_ID=1 VIZIO_APP_NAMESPACE=2 VIZIO_APP_NAME=Netflix pytest -m live
   ```

## Pairing with Your Vizio TV

1. Find your TV's IP address in **Menu → System → System Information → IP Address**.
2. Start pairing (displays a 4-digit PIN on the TV screen):
   ```bash
   vizio-tv --ip 192.168.1.50 pair --device-name "PyTestClient" --device-id "pytest-01"
   ```
3. Enter the 4-digit PIN when prompted. Save the returned `AUTH_TOKEN` in `.env` (see `.env.example`).

## Running Tests

Run the offline unit test suite (no TV required):

```bash
pytest -m "not live"
```

Run live integration tests against your TV:

```bash
export VIZIO_TV_IP=192.168.1.50
export VIZIO_AUTH_TOKEN=your_auth_token_here
pytest -m live
```
