from google.cloud import firestore
from datetime import datetime

COLLECTION = "trello_tenants"

def _db():
    return firestore.Client()  

def save_request_token(tenant_id: str, oauth_token: str, oauth_token_secret: str):
    _db().collection(COLLECTION).document(tenant_id).set({
        "request_token": oauth_token,
        "request_token_secret": oauth_token_secret,
        "updated_at": datetime.utcnow().isoformat()
    }, merge=True)

def save_access_tokens(tenant_id: str, access_token: str, access_token_secret: str):
    _db().collection(COLLECTION).document(tenant_id).set({
        "access_token": access_token,
        "access_token_secret": access_token_secret,
        "request_token": None,
        "request_token_secret": None,
        "updated_at": datetime.utcnow().isoformat()
    }, merge=True)

def get_tokens(tenant_id: str) -> dict | None:
    doc = _db().collection(COLLECTION).document(tenant_id).get()
    return doc.to_dict() if doc.exists else None

def is_authorized(tenant_id: str) -> bool:
    data = get_tokens(tenant_id)
    return bool(data and data.get("access_token") and data.get("access_token_secret"))
