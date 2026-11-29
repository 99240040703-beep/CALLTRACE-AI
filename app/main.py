import os, csv, io, ipaddress, secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
import jwt
import phonenumbers
import requests
from fastapi import FastAPI, HTTPException, Depends, Header
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from pwdlib import PasswordHash
from sqlalchemy import create_engine, String, Integer, Float, DateTime, ForeignKey, Text, select, desc
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker, Session

SECRET_KEY = os.getenv("SECRET_KEY", "")
if not SECRET_KEY:
    SECRET_KEY = secrets.token_urlsafe(48)
    print("WARNING: SECRET_KEY not configured; sessions will be invalidated on restart. Set SECRET_KEY in production.")
ALGORITHM = "HS256"
TOKEN_HOURS = 12
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./calltrace.db")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgresql://") and "+psycopg" not in DATABASE_URL:
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
password_hash = PasswordHash.recommended()

class Base(DeclarativeBase): pass
class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
class CallEvent(Base):
    __tablename__ = "call_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    number: Mapped[str] = mapped_column(String(40))
    direction: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str] = mapped_column(Text, default="")
    contact_name: Mapped[str] = mapped_column(String(120), default="")
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
class ResearchRecord(Base):
    __tablename__ = "research_records"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    subject: Mapped[str] = mapped_column(String(255))
    result_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

Base.metadata.create_all(engine)
from sqlalchemy import inspect, text as sql_text
if "contact_name" not in {c["name"] for c in inspect(engine).get_columns("call_events")}:
    with engine.begin() as conn:
        conn.execute(sql_text("ALTER TABLE call_events ADD COLUMN contact_name VARCHAR(120) NOT NULL DEFAULT ''"))
app = FastAPI(title="CALLTRACE AI", version="1.0.0", description="Consent-based call intelligence and geolocation security research.")
app.mount("/static", StaticFiles(directory="app/static"), name="static")

def db_session():
    db = SessionLocal()
    try: yield db
    finally: db.close()

def current_user(authorization: Optional[str] = Header(default=None), db: Session = Depends(db_session)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Sign in to continue")
    try:
        payload = jwt.decode(authorization[7:], SECRET_KEY, algorithms=[ALGORITHM])
        user = db.get(User, int(payload["sub"]))
    except Exception:
        user = None
    if not user: raise HTTPException(401, "Session expired. Please sign in again.")
    return user

class AuthIn(BaseModel):
    email: str
    password: str = Field(min_length=10, max_length=128)
class CallIn(BaseModel):
    number: str = Field(min_length=3, max_length=40)
    direction: str
    status: str
    duration_seconds: int = Field(default=0, ge=0, le=86400)
    notes: str = Field(default="", max_length=1000)
class PhoneIn(BaseModel):
    number: str
    region: Optional[str] = None
class IpIn(BaseModel):
    ip: str
class GpsIn(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy_m: float = Field(ge=0, le=1000000)
    permission_state: str = "granted"
    device_label: str = Field(default="My test device", max_length=100)

def token_for(user):
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": str(user.id), "iat": now, "exp": now + timedelta(hours=TOKEN_HOURS)}, SECRET_KEY, algorithm=ALGORITHM)

def save_record(db, user, kind, subject, data):
    import json
    row = ResearchRecord(user_id=user.id, kind=kind, subject=subject, result_json=json.dumps(data))
    db.add(row); db.commit(); db.refresh(row)
    return row

@app.get("/", response_class=HTMLResponse)
def home():
    with open("app/static/index.html", encoding="utf-8") as f: return f.read()

@app.get("/health")
def health(): return {"status":"ok","app":"CALLTRACE AI","time":datetime.now(timezone.utc).isoformat()}

@app.post("/api/auth/signup")
def signup(body: AuthIn, db: Session = Depends(db_session)):
    email = body.email.strip().lower()
    if "@" not in email or len(email) > 255: raise HTTPException(400, "Enter a valid email address")
    if db.scalar(select(User).where(User.email == email)): raise HTTPException(409, "An account with this email already exists")
    user = User(email=email, password=password_hash.hash(body.password))
    db.add(user); db.commit(); db.refresh(user)
    return {"token":token_for(user),"email":user.email}

@app.post("/api/auth/login")
def login(body: AuthIn, db: Session = Depends(db_session)):
    user = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if not user or not password_hash.verify(body.password, user.password): raise HTTPException(401, "Incorrect email or password")
    return {"token":token_for(user),"email":user.email}

@app.get("/api/me")
def me(user=Depends(current_user)): return {"email":user.email}

@app.get("/api/dashboard")
def dashboard(user=Depends(current_user), db: Session=Depends(db_session)):
    calls = db.scalars(select(CallEvent).where(CallEvent.user_id==user.id).order_by(desc(CallEvent.occurred_at)).limit(6)).all()
    records = db.scalars(select(ResearchRecord).where(ResearchRecord.user_id==user.id).order_by(desc(ResearchRecord.created_at)).limit(6)).all()
    return {"calls_total":db.scalar(select(CallEvent).where(CallEvent.user_id==user.id).count()) if False else len(db.scalars(select(CallEvent.id).where(CallEvent.user_id==user.id)).all()),
            "research_total":len(db.scalars(select(ResearchRecord.id).where(ResearchRecord.user_id==user.id)).all()),
            "calls":[{"id":c.id,"number":c.number,"direction":c.direction,"status":c.status,"duration_seconds":c.duration_seconds,"occurred_at":c.occurred_at.isoformat()} for c in calls],
            "activity":[{"kind":r.kind,"subject":r.subject,"created_at":r.created_at.isoformat()} for r in records]}

@app.get("/api/calls")
def list_calls(user=Depends(current_user), db: Session=Depends(db_session)):
    rows=db.scalars(select(CallEvent).where(CallEvent.user_id==user.id).order_by(desc(CallEvent.occurred_at))).all()
    return [{"id":r.id,"number":r.number,"contact_name":r.contact_name,"direction":r.direction,"status":r.status,"duration_seconds":r.duration_seconds,"notes":r.notes,"occurred_at":r.occurred_at.isoformat()} for r in rows]

@app.post("/api/calls")
def add_call(body: CallIn, user=Depends(current_user), db: Session=Depends(db_session)):
    if body.direction not in ("incoming","outgoing","missed"): raise HTTPException(400,"Invalid call direction")
    if body.status not in ("answered","missed","declined","completed"): raise HTTPException(400,"Invalid call status")
    row=CallEvent(user_id=user.id,**body.model_dump()); db.add(row); db.commit(); db.refresh(row)
    return {"id":row.id,"message":"Call event saved"}

@app.delete("/api/calls/{call_id}")
def delete_call(call_id:int,user=Depends(current_user),db:Session=Depends(db_session)):
    row=db.get(CallEvent,call_id)
    if not row or row.user_id!=user.id: raise HTTPException(404,"Call event not found")
    db.delete(row);db.commit();return {"ok":True}

@app.post("/api/phone-intel")
def phone_intel(body:PhoneIn,user=Depends(current_user),db:Session=Depends(db_session)):
    raw=body.number.strip()
    try:
        parsed=phonenumbers.parse(raw,body.region.upper() if body.region else None)
        valid=phonenumbers.is_valid_number(parsed)
        possible=phonenumbers.is_possible_number(parsed)
        result={"input":raw,"valid":valid,"possible":possible,"formatted_international":phonenumbers.format_number(parsed,phonenumbers.PhoneNumberFormat.INTERNATIONAL),
                "formatted_e164":phonenumbers.format_number(parsed,phonenumbers.PhoneNumberFormat.E164),
                "country_calling_code":parsed.country_code,"region":phonenumbers.region_code_for_number(parsed),
                "number_type":str(phonenumbers.number_type(parsed)).replace("_"," ").title() if valid else "Unknown",
                "carrier_hint":phonenumbers.carrier.name_for_number(parsed,"en") or "Not reliably available",
                "location_note":"Numbering-plan metadata only. This is not a live location or subscriber identity."}
    except Exception as e:
        raise HTTPException(400,"Could not parse number. Include country code, e.g. +14155552671.")
    save_record(db,user,"phone","Phone number ending "+raw[-4:],result)
    return result

@app.post("/api/ip-lab")
def ip_lab(body:IpIn,user=Depends(current_user),db:Session=Depends(db_session)):
    try: ip=ipaddress.ip_address(body.ip.strip())
    except ValueError: raise HTTPException(400,"Enter a valid IPv4 or IPv6 address")
    if not ip.is_global: raise HTTPException(400,"Private, reserved, loopback and non-public IP addresses cannot be geolocated.")
    result={"ip":str(ip),"version":ip.version,"approximate":True,"status":"lookup_unavailable","city":None,"region":None,"country":None,"latitude":None,"longitude":None,
            "accuracy_note":"IP geolocation is approximate and may identify an ISP gateway or VPN exit, not a person's exact location."}
    try:
        response=requests.get("https://ipapi.co/"+str(ip)+"/json/",timeout=5,headers={"User-Agent":"CALLTRACE-AI-research/1.0"})
        if response.ok:
            data=response.json()
            if not data.get("error"):
                result.update({"status":"success","city":data.get("city"),"region":data.get("region"),"country":data.get("country_name"),
                               "latitude":data.get("latitude"),"longitude":data.get("longitude"),"org":data.get("org")})
    except requests.RequestException: pass
    save_record(db,user,"ip",str(ip),result)
    return result

@app.post("/api/gps-lab")
def gps_lab(body:GpsIn,user=Depends(current_user),db:Session=Depends(db_session)):
    result={"latitude":body.latitude,"longitude":body.longitude,"accuracy_m":body.accuracy_m,"permission_state":body.permission_state,
            "device_label":body.device_label,"captured_at":datetime.now(timezone.utc).isoformat(),
            "notice":"Submitted by an authenticated user after an explicit browser GPS permission prompt. This record is not collected in the background."}
    save_record(db,user,"gps",body.device_label,result)
    return {"message":"Consent-based GPS test saved","record":result}

@app.get("/api/records")
def records(user=Depends(current_user),db:Session=Depends(db_session)):
    import json
    rows=db.scalars(select(ResearchRecord).where(ResearchRecord.user_id==user.id).order_by(desc(ResearchRecord.created_at)).limit(100)).all()
    return [{"id":r.id,"kind":r.kind,"subject":r.subject,"result":json.loads(r.result_json),"created_at":r.created_at.isoformat()} for r in rows]

@app.get("/api/report.csv")
def report_csv(user=Depends(current_user),db:Session=Depends(db_session)):
    rows=db.scalars(select(CallEvent).where(CallEvent.user_id==user.id).order_by(desc(CallEvent.occurred_at))).all()
    out=io.StringIO(); writer=csv.writer(out);writer.writerow(["id","number","direction","status","duration_seconds","notes","occurred_at"])
    for r in rows: writer.writerow([r.id,r.number,r.direction,r.status,r.duration_seconds,r.notes,r.occurred_at.isoformat()])
    return StreamingResponse(iter([out.getvalue()]),media_type="text/csv",headers={"Content-Disposition":"attachment; filename=calltrace-call-events.csv"})

@app.post("/api/ai/analyze")
def analyze(body:dict,user=Depends(current_user)):
    kind=str(body.get("kind","general"))
    if kind=="phone":
        return {"summary":"Phone-number intelligence can validate number format and reveal numbering-plan metadata such as calling code and region. It cannot determine a subscriber's live GPS position.","risk":"high","confidence":"high","next_steps":["Verify the number through an authorized contact channel","Treat carrier and numbering data as potentially incomplete","Do not infer a person's location from the country or area code"]}
    if kind=="ip":
        return {"summary":"An IP lookup estimates the network egress location. VPNs, mobile carrier gateways, corporate proxies and shared networks can make it differ substantially from the device or person.","risk":"medium","confidence":"medium","next_steps":["Record the source and timestamp of the lookup","Compare with a second reputable source if justified","Never present an IP estimate as an exact address"]}
    if kind=="gps":
        return {"summary":"Browser GPS can provide device coordinates only after a user action and browser permission. Accuracy depends on device sensors, environment and the permission level granted.","risk":"high","confidence":"high","next_steps":["Use a device you own or have explicit authorization to test","Test denied, approximate and precise permission states","Revoke browser location permission after the test if no longer needed"]}
    return {"summary":"CALLTRACE AI analyzes only the records you intentionally submit. A normal cellular voice call does not expose the other caller's GPS coordinates or IP address to this application.","risk":"low","confidence":"high","next_steps":["Use consent-based test records","Document data source and confidence","Minimize retention of personal information"]}


# --- Mobile Cabin: explicit device pairing and user-approved location sharing ---
from sqlalchemy import Boolean
class PairedDevice(Base):
    __tablename__ = "paired_devices"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    label: Mapped[str] = mapped_column(String(100), default="My Android phone")
    phone_number: Mapped[str] = mapped_column(String(30), default="")
    pair_code: Mapped[str] = mapped_column(String(12), unique=True, index=True)
    device_token: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    paired: Mapped[bool] = mapped_column(Boolean, default=False)
    shared_with_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    last_seen: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
Base.metadata.create_all(engine)
if "shared_with_user_id" not in {c["name"] for c in inspect(engine).get_columns("paired_devices")}:
    with engine.begin() as conn:
        conn.execute(sql_text("ALTER TABLE paired_devices ADD COLUMN shared_with_user_id INTEGER REFERENCES users(id)"))

class PairStartIn(BaseModel):
    label: str = Field(default="My phone", max_length=100)
    phone_number: str = Field(default="", max_length=30)
class PairFinishIn(BaseModel):
    code: str = Field(min_length=6, max_length=12)
    label: str = Field(default="My phone", max_length=100)
class DeviceLocationIn(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy_m: float = Field(ge=0, le=1000000)
    captured_at: Optional[str] = None
class ShareAcceptIn(BaseModel):
    code: str = Field(min_length=8, max_length=32)

class DeviceCallIn(BaseModel):
    number: str = Field(min_length=3, max_length=40)
    contact_name: str = Field(default="", max_length=120)
    direction: str
    status: str
    duration_seconds: int = Field(default=0, ge=0, le=86400)
    occurred_at: Optional[str] = None

@app.get("/cabin", response_class=HTMLResponse)
def mobile_cabin():
    with open("app/static/cabin.html", encoding="utf-8") as f: return f.read()

@app.post("/api/cabin/pair/start")
def cabin_pair_start(body: PairStartIn, user=Depends(current_user), db: Session=Depends(db_session)):
    code = str(secrets.randbelow(900000) + 100000)
    row = PairedDevice(user_id=user.id, label=body.label.strip() or "My phone",
        phone_number=body.phone_number.strip(), pair_code=code, device_token=secrets.token_urlsafe(36))
    db.add(row); db.commit(); db.refresh(row)
    return {"code": code, "pair_url": "/cabin?pair=" + code,
        "expires_in_minutes": 10, "notice": "Pair code is single-use. Phone number is self-declared until an SMS verification provider is configured."}

@app.post("/api/cabin/pair/finish")
def cabin_pair_finish(body: PairFinishIn, db: Session=Depends(db_session)):
    row = db.scalar(select(PairedDevice).where(PairedDevice.pair_code == body.code, PairedDevice.paired == False))
    if not row or (row.created_at.replace(tzinfo=timezone.utc) if row.created_at.tzinfo is None else row.created_at) < datetime.now(timezone.utc) - timedelta(minutes=10):
        raise HTTPException(400, "Pair code expired or already used. Generate a new code in your dashboard.")
    row.paired = True
    row.label = body.label.strip() or row.label
    row.last_seen = datetime.now(timezone.utc)
    db.commit()
    return {"device_token": row.device_token, "label": row.label, "message": "Phone paired. Location sharing remains off until you enable it."}

def paired_device(authorization: Optional[str] = Header(default=None), db: Session=Depends(db_session)):
    if not authorization or not authorization.startswith("Device "):
        raise HTTPException(401, "Paired device token required")
    row = db.scalar(select(PairedDevice).where(PairedDevice.device_token == authorization[7:], PairedDevice.paired == True))
    if not row: raise HTTPException(401, "Device pairing is invalid or revoked")
    row.last_seen = datetime.now(timezone.utc); db.commit()
    return row

class LocationShareInvite(Base):
    __tablename__ = "location_share_invites"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
Base.metadata.create_all(engine)

@app.post("/api/cabin/share/invite")
def create_location_invite(user=Depends(current_user), db: Session=Depends(db_session)):
    code = secrets.token_urlsafe(12)
    db.add(LocationShareInvite(owner_user_id=user.id, code=code))
    db.commit()
    return {"code": code, "message": "Share invitation created. The other person must pair their own phone and accept this invitation."}

@app.post("/api/cabin/device/share/accept")
def accept_location_invite(body: ShareAcceptIn, device=Depends(paired_device), db: Session=Depends(db_session)):
    invite = db.scalar(select(LocationShareInvite).where(LocationShareInvite.code == body.code, LocationShareInvite.active == True))
    if not invite: raise HTTPException(404, "Invitation is invalid or revoked")
    if invite.owner_user_id == device.user_id: raise HTTPException(400, "Use a different account for the invited participant")
    device.shared_with_user_id = invite.owner_user_id
    db.commit()
    invite.active = False
    db.commit()
    return {"ok": True, "message": "Location sharing linked. This phone's owner can stop sharing at any time."}

@app.post("/api/cabin/device/location")
def cabin_device_location(body: DeviceLocationIn, device=Depends(paired_device), db: Session=Depends(db_session)):
    import json
    payload = {"latitude": body.latitude, "longitude": body.longitude, "accuracy_m": body.accuracy_m,
        "captured_at": body.captured_at or datetime.now(timezone.utc).isoformat(),
        "source": "paired phone browser after explicit GPS permission"}
    target_user_id = device.shared_with_user_id or device.user_id
    db.add(ResearchRecord(user_id=target_user_id, kind="device_location", subject=device.label + (" (shared participant)" if device.shared_with_user_id else ""), result_json=json.dumps(payload)))
    db.commit()
    return {"ok": True, "message": "Your phone location was saved"}

@app.post("/api/cabin/device/call-event")
def cabin_device_call(body: DeviceCallIn, device=Depends(paired_device), db: Session=Depends(db_session)):
    if body.direction not in ("incoming", "outgoing", "missed"): raise HTTPException(400, "Invalid call direction")
    if body.status not in ("answered", "missed", "declined", "completed"): raise HTTPException(400, "Invalid call status")
    row = CallEvent(user_id=device.user_id, number=body.number, contact_name=body.contact_name.strip(), direction=body.direction, status=body.status,
        duration_seconds=body.duration_seconds, notes="Imported by paired-device integration after phone permissions were granted.", occurred_at=datetime.fromisoformat(body.occurred_at.replace("Z","+00:00")) if body.occurred_at else datetime.now(timezone.utc))
    db.add(row); db.commit()
    return {"ok": True, "message": "Call event imported"}

@app.get("/api/cabin/devices")
def cabin_devices(user=Depends(current_user), db: Session=Depends(db_session)):
    rows = db.scalars(select(PairedDevice).where(PairedDevice.user_id == user.id).order_by(desc(PairedDevice.created_at))).all()
    return [{"id":r.id,"label":r.label,"phone_number":r.phone_number,"paired":r.paired,
        "last_seen":r.last_seen.isoformat() if r.last_seen else None} for r in rows]

@app.delete("/api/cabin/devices/{device_id}")
def cabin_revoke(device_id:int, user=Depends(current_user), db: Session=Depends(db_session)):
    row = db.get(PairedDevice, device_id)
    if not row or row.user_id != user.id: raise HTTPException(404, "Device not found")
    db.delete(row); db.commit()
    return {"ok": True}
