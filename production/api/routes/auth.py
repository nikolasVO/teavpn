"""
Authentication routes
"""
import os
import logging
import uuid
import bcrypt
import hmac
import hashlib
import json
from datetime import datetime, timezone, timedelta
from urllib.parse import parse_qs

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional

from core.dependencies import get_db, create_jwt_token, TRUST_LEVELS
from services.customer_identity import canonical_customer, find_telegram_customer, telegram_customer_identity

router = APIRouter(prefix="/auth", tags=["Authentication"])
logger = logging.getLogger(__name__)

TELEGRAM_BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '')

# Import Telegram bot notifications
try:
    from telegram_bot import send_invitation_accepted
    BOT_AVAILABLE = bool(TELEGRAM_BOT_TOKEN)
except ImportError:
    BOT_AVAILABLE = False


class TelegramAuthData(BaseModel):
    init_data: Optional[str] = None
    dev_client_id: Optional[str] = None


class AdminLogin(BaseModel):
    username: str
    password: str


class InviteRegistrationData(BaseModel):
    invitation_code: str
    name: str
    telegram_id: Optional[str] = None
    telegram_username: Optional[str] = None
    init_data: Optional[str] = None
    email: Optional[str] = None
    password: Optional[str] = None


def _telegram_auth_bot_token():
    # Customer sign-in follows the bot opening the Mini App and Login Widget.
    # Keep legacy notification/job activation independent of this scoped token.
    return (os.environ.get("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN")
            or os.environ.get("TELEGRAM_BOT_TOKEN", ""))


def verify_telegram_init_data(init_data: str):
    from core.security import verify_webapp
    return verify_webapp(init_data, bot_token=_telegram_auth_bot_token())


@router.post("/telegram")
async def telegram_auth(data: TelegramAuthData):
    db = get_db()
    verified = verify_telegram_init_data(data.init_data)
    if verified is None:
        raise HTTPException(status_code=401, detail="Valid Telegram authentication is required")
    telegram_id = str(verified["id"])
    identity = await telegram_customer_identity(db, telegram_id)
    existing = await canonical_customer(db, identity)
    if not existing:
        existing = {"id": str(uuid.uuid4()), "telegram_id": telegram_id, "identity_key":"telegram:"+telegram_id,
                    "username": verified.get("username"), "first_name": verified.get("first_name"),
                    "last_name": verified.get("last_name"), "status": "active", "trust_level": "newcomer",
                    "balance": 0,
            "balance_minor": 0, "balance_currency": "USD",
                    "referral_code": uuid.uuid4().hex[:8].upper(), "invites_this_month": 0,
                    "created_at": datetime.now(timezone.utc).isoformat()}
        await db.users.insert_one(existing)
    token = create_jwt_token(existing["id"], customer_identity_id=identity["id"] if identity else None)
    return {"token": token, "user": {k: v for k, v in existing.items() if k in ["id", "telegram_id", "username", "first_name", "referral_code", "balance", "subscription"]}}


@router.post("/register-invite")
async def register_via_invite(data: InviteRegistrationData):
    return await _register_invite(data, verify_telegram_init_data(data.init_data))




class UserRegister(BaseModel):
    email: str
    name: str = ""
    password: str
    invitation_code: Optional[str] = None


@router.post("/register")
async def user_register(data: UserRegister):
    if not data.invitation_code:raise HTTPException(400,'Invitation code is required')
    return await register_via_invite(InviteRegistrationData(invitation_code=data.invitation_code,name=data.name,email=data.email,password=data.password))


@router.post("/login-email")
async def user_login_email(data: UserRegister):
    db = get_db()
    email = data.email.strip().lower() if data.email else ""
    user = await db.users.find_one({"email": email}, {"_id": 0})
    if not user:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if user.get("status", "active") != "active":
        raise HTTPException(status_code=403, detail="Account is unavailable")
    if len(data.password.encode()) > 72:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not user.get("password_hash"):
        raise HTTPException(status_code=401, detail="Password not set")
    if not bcrypt.checkpw(data.password.encode(), user["password_hash"].encode()):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    identity_id = user["id"]
    user = await canonical_customer(db, user)
    token = create_jwt_token(user["id"], role="user", customer_identity_id=identity_id)
    return {"token": token, "user": {"id": user["id"], "username": user.get("username",""), "email": user.get("email","")}}




@router.post("/telegram-auth")
async def telegram_auth(data: dict):
    """Authenticate via Telegram Login Widget"""
    db = get_db()
    import hashlib, hmac

    tg_id = str(data.get("id", ""))
    first_name = data.get("first_name", "")
    username = data.get("username", "")
    auth_date = data.get("auth_date", "")
    tg_hash = data.get("hash", "")

    if not tg_id or not tg_hash:
        raise HTTPException(status_code=400, detail="Invalid Telegram data")

    from core.security import verify_widget
    if not verify_widget(data, bot_token=_telegram_auth_bot_token()):
        raise HTTPException(status_code=401, detail="Invalid or expired Telegram authentication")

    # Find or create user
    identity = await telegram_customer_identity(db, tg_id)
    user = await canonical_customer(db, identity)
    if not user:
        user = {
            "id": str(uuid.uuid4()),
            "username": first_name or username or f"tg_{tg_id}",
            "email": "",
            "phone": "",
            "telegram_id": tg_id,
            "telegram_username": username,
            "password_hash": "",
            "trust_level": "newcomer",
            "status": "active",
            "balance": 0,
            "balance_minor": 0, "balance_currency": "USD",
            "identity_key": "telegram:"+tg_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "created_by": "telegram"
        }
        await db.users.insert_one(user)
        user.pop("_id", None)

    if user.get("status","active")!="active":raise HTTPException(403,"Account is unavailable")
    token = create_jwt_token(user["id"], role="user", customer_identity_id=identity["id"] if identity else None)
    return {"token": token, "user": {"id": user["id"], "username": user.get("username",""), "telegram_id": tg_id}}


@router.post("/admin/login")
async def admin_login(data: AdminLogin):
    admin=await get_db().admins.find_one({'username':data.username},{'_id':0})
    if not admin or admin.get('status','active')!='active' or len(data.password.encode())>72:raise HTTPException(401,'Invalid credentials')
    try:valid=bcrypt.checkpw(data.password.encode(),admin['password_hash'].encode())
    except (ValueError,KeyError):valid=False
    if not valid:raise HTTPException(401,'Invalid credentials')
    return {'token':create_jwt_token(admin['id'],role=admin['role'],admin_version=admin.get('session_version',0)),'admin':{k:admin[k] for k in ['id','username','role']}}


async def _register_invite(data: InviteRegistrationData, verified):
    from services.billing import transaction
    from pydantic import EmailStr, TypeAdapter
    from pymongo.errors import DuplicateKeyError
    email=None;password_hash=None
    if verified:
        identity='telegram:'+str(verified['id'])
    else:
        if data.telegram_id or not data.email or not data.password:
            raise HTTPException(401,'Use signed Telegram authentication or email and password')
        try:email=str(TypeAdapter(EmailStr).validate_python(data.email.strip().lower()))
        except Exception:raise HTTPException(400,'Invalid email')
        if len(data.password)<8 or len(data.password.encode())>72:raise HTTPException(400,'Password must contain at least 8 characters and at most 72 UTF-8 bytes')
        password_hash=bcrypt.hashpw(data.password.encode(),bcrypt.gensalt()).decode()
        identity='email:'+email
    name=data.name.strip()
    if not 2<=len(name)<=100:raise HTTPException(400,'Name must contain 2–100 characters')
    db=get_db();now=datetime.now(timezone.utc);user_id=str(uuid.uuid4());code=data.invitation_code.strip().upper()
    async def register(session):
        invitation=await db.invitations.find_one({'code':code},session=session)
        if not invitation or not invitation.get('is_active',True):raise HTTPException(400,'Invitation is unavailable')
        if invitation.get('expires_at') and datetime.fromisoformat(invitation['expires_at'].replace('Z','+00:00'))<=now:raise HTTPException(400,'Invitation expired')
        maximum=invitation.get('max_uses',1)
        if maximum<=1 and invitation.get('status')!='pending':raise HTTPException(409,'Invitation already used')
        if invitation.get('current_uses',0)>=maximum:raise HTTPException(409,'Invitation usage limit reached')
        existing = (await db.users.find_one({'email':email},session=session) if email
                    else await find_telegram_customer(db, verified['id'], session=session))
        if existing:raise HTTPException(409,'Account already exists; sign in')
        user={'id':user_id,'identity_key':identity,'first_name':name,'full_name':name,'status':'active','trust_level':'newcomer','balance':0.0,'balance_minor':0,'balance_currency':'USD','referral_code':uuid.uuid4().hex[:12].upper(),'invited_by_id':invitation.get('inviter_id') or invitation.get('creator_id'),'created_at':now.isoformat(),'subscription':{'status':'inactive','devices_limit':0}}
        if verified:user.update(telegram_id=str(verified['id']),username=verified.get('username'))
        else:user.update(email=email,password_hash=password_hash)
        await db.users.insert_one(user,session=session)
        update={'$inc':{'current_uses':1},'$push':{'used_by':{'user_id':user_id,'used_at':now.isoformat()}}}
        if maximum<=1:update['$set']={'status':'accepted','invitee_id':user_id,'accepted_at':now.isoformat()}
        await db.invitations.update_one({'_id':invitation['_id']},update,session=session)
        # A promotional grant must be explicit data, never a magic code or a UI-only active flag.
        grant=invitation.get('vpn_grant')
        if grant:
            days=int(grant['duration_days']);devices=int(grant.get('devices',1))
            if not 1<=days<=730 or not 1<=devices<=10:raise HTTPException(409,'Invalid invitation grant')
            order_id='invite:'+user_id
            await db.orders.insert_one({'id':order_id,'user_id':user_id,'plan_id':grant.get('plan_id'),'server_id':'tea-nl-main','devices':devices,'duration_days':days,'plan_name':grant.get('name','Invitation grant'),'amount':0,'currency':'USD','status':'paid','payment_method':'invitation','settled_at':now.isoformat(),'paid_at':now.isoformat(),'created_at':now.isoformat()},session=session)
            await db.provisioning_jobs.insert_one({'_id':order_id,'order_id':order_id,'status':'pending','attempts':0,'created_at':now.isoformat()},session=session)
        return user
    try:user=await transaction(db,register)
    except DuplicateKeyError:raise HTTPException(409,'Account already exists; sign in')
    return {'success':True,'token':create_jwt_token(user_id),'user':{k:user[k] for k in ['id','first_name','balance','subscription']},'message':'Добро пожаловать! Профили по промокоду появятся после настройки VPN-доступа.'}
