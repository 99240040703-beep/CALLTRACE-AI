# CALLTRACE AI

Call Intelligence & Geolocation Security Research Platform.

CALLTRACE AI is a consent-based security research dashboard for analyzing call metadata, phone-number numbering information, researcher-supplied IP addresses, and browser GPS permission behavior on devices you own or are authorized to test. It does not secretly track callers, intercept calls, or bypass location permissions.

## Stack
- FastAPI + SQLAlchemy
- SQLite by default; PostgreSQL via `DATABASE_URL`
- Vanilla JS, responsive CSS, Leaflet + OpenStreetMap
- JWT authentication and Argon2 password hashing

## Local run
```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000.

On first visit, create the administrator account from the signup screen. Set `SECRET_KEY` to a long random value before deploying. Set `DATABASE_URL` to a PostgreSQL connection string for persistent production data.

## Deploy on Render
Create a Python web service from this repository with build command `pip install -r requirements.txt` and start command `uvicorn app.main:app --host 0.0.0.0 --port $PORT`. Configure `SECRET_KEY` and `DATABASE_URL` in Render environment settings. The app reads `PORT` automatically through the start command.

## Safety and limitations
- Phone numbers reveal numbering metadata, not a person's live GPS location.
- IP geolocation is approximate and must only be performed for IPs supplied for legitimate research.
- Browser GPS requires an explicit user action and browser permission.
- Standard cellular voice calls do not expose the caller's IP address to this application.
- Use only test data, your own devices, or participants who have explicitly agreed.
