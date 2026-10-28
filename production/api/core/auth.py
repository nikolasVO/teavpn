"""Compatibility exports for the single canonical authentication implementation."""
import os
import bcrypt
from .dependencies import create_jwt_token, verify_jwt_token, get_current_user, get_admin_user, security
from .security import verify_webapp as verify_telegram_init_data

def create_token(user_id, is_admin=False):
    if is_admin:
        raise ValueError("Administrator tokens must use the database-backed login")
    return create_jwt_token(user_id)

def verify_token(token):
    try:
        return verify_jwt_token(token)
    except Exception:
        return None

def verify_admin_credentials(username, password):
    return False  # HTTP administrator login verifies the stored bcrypt record.

def hash_password(password):
    if not 8 <= len(password) <= 128 or len(password.encode()) > 72:
        raise ValueError("Invalid password length")
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
