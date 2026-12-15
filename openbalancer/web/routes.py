"""Console, classic dashboard and shared session forms."""

from __future__ import annotations

import html
import json
import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from jinja2 import Environment, FileSystemLoader, select_autoescape
from starlette.concurrency import run_in_threadpool

from openbalancer.auth import DatabaseManager, PasswordHasher, User
from openbalancer.auth.keygen import generate_api_key, hash_api_key
from openbalancer.routers.dashboard import (
    AVAILABLE_PROVIDERS,
    CREDENTIAL_INPUTS,
    credential_values,
    ProviderCredentialsRequest,
)
from openbalancer.routers.user_auth import JWTHandler, get_db_manager
from openbalancer.providers import PROVIDER_REGISTRY
from openbalancer.settings import get_settings
from openbalancer.user_router import router_for_credentials


SESSION_COOKIE = "ob_session"
TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
jinja_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
)


def _render(template_name: str, context: dict) -> HTMLResponse:
    template = jinja_env.get_template(template_name)
    return HTMLResponse(template.render(**context))

router = APIRouter(tags=["web-dashboard"])


def _get_token(request: Request) -> Optional[str]:
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        return auth_header[7:]
    return request.cookies.get(SESSION_COOKIE)


def _get_user(request: Request, db: DatabaseManager) -> Optional[User]:
    token = _get_token(request)
    if not token:
        return None
    user_id = JWTHandler.get_user_id_from_token(token)
    if not user_id:
        return None
    session = db.get_session_by_token(token)
    if not session:
        return None
    return db.get_user_by_id(user_id)


def _require_user(request: Request, db: DatabaseManager = Depends(get_db_manager)) -> User:
    user = _get_user(request, db)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    return user


def _set_session(request: Request, response: RedirectResponse, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="lax",
        max_age=60 * 60 * 24,
    )


def _clear_session(response: RedirectResponse) -> None:
    response.delete_cookie(SESSION_COOKIE)


def _user_provider_creds(db: DatabaseManager, user_id: str) -> dict[str, str]:
    user_api_keys = db.get_user_api_keys(user_id)
    if not user_api_keys:
        return {}
    return json.loads(user_api_keys[0].provider_credentials or "{}")


def _masked_provider_keys(provider_creds: dict[str, str]) -> dict[str, str]:
    masked: dict[str, str] = {}
    for env_var, api_key in provider_creds.items():
        if not api_key:
            continue
        if len(api_key) > 8:
            masked[env_var] = f"{api_key[:4]}...{api_key[-4:]}"
        else:
            masked[env_var] = "***"
    return masked


def _quickstart_snippets(api_key: str, base_url: str) -> dict[str, str]:
    return {
        "curl": f"""curl -X POST {base_url}/v1/chat/completions \\
  -H "Content-Type: application/json" \\
  -H "Authorization: Bearer {api_key}" \\
  -d '{{
    "model": "auto:small",
    "messages": [
      {{"role": "user", "content": "Hello!"}}
    ]
  }}'""",
        "python": f"""import requests

headers = {{
    "Authorization": "Bearer {api_key}",
    "Content-Type": "application/json"
}}

response = requests.post(
    "{base_url}/v1/chat/completions",
    headers=headers,
    json={{
        "model": "auto:small",
        "messages": [
            {{"role": "user", "content": "Hello!"}}
        ]
    }}
)

print(response.json())""",
        "python-openai": f"""from openai import OpenAI

client = OpenAI(
    api_key="{api_key}",
    base_url="{base_url}/v1"
)

response = client.chat.completions.create(
    model="auto:small",
    messages=[
        {{"role": "user", "content": "Hello!"}}
    ]
)

print(response.choices[0].message.content)""",
        "typescript": f"""const apiKey = "{api_key}";

const response = await fetch("{base_url}/v1/chat/completions", {{
  method: "POST",
  headers: {{
    "Content-Type": "application/json",
    "Authorization": `Bearer ${{apiKey}}`
  }},
  body: JSON.stringify({{
    model: "auto:small",
    messages: [
      {{ role: "user", content: "Hello!" }}
    ]
  }})
}});

const data = await response.json();
console.log(data);""",
    }


async def _models_for_user(db: DatabaseManager, user_id: str) -> dict[str, list[str]]:
    provider_creds = _user_provider_creds(db, user_id)
    user_router = router_for_credentials(provider_creds or None, scope=f"user:{user_id}")
    from openbalancer.app import FALLBACK_PROVIDER_MODELS
    from openbalancer.providers import ProviderError

    grouped: dict[str, list[str]] = {}
    for provider_name, provider in user_router.providers.items():
        if not provider.available:
            continue
        try:
            model_ids = await provider.list_models()
        except ProviderError:
            model_ids = []
        if not model_ids:
            model_ids = FALLBACK_PROVIDER_MODELS.get(provider_name, [])
        grouped[provider_name] = model_ids[:20]
    return grouped


def _dashboard_context(
    request: Request,
    user: User,
    db: DatabaseManager,
    *,
    message: str = "",
    error: str = "",
    language: str = "python",
) -> dict:
    provider_creds = _user_provider_creds(db, user.id)
    user_api_keys = db.get_user_api_keys(user.id)
    openbalancer_key = user_api_keys[0].openbalancer_api_key if user_api_keys else None
    key_created = user_api_keys[0].created_at.isoformat() if user_api_keys else None
    key_last_used = (
        user_api_keys[0].last_used.isoformat()
        if user_api_keys and user_api_keys[0].last_used
        else None
    )

    user_router = router_for_credentials(provider_creds or None, scope=f"user:{user.id}")
    health_items = []
    for item in user_router.health():
        status_label = "healthy" if item.healthy else "unavailable"
        if item.available and not item.healthy:
            status_label = "degraded"
        health_items.append({
            "name": item.name,
            "display_name": AVAILABLE_PROVIDERS.get(item.name, {}).get("display_name", item.name),
            "status": status_label,
            "has_api_key": bool(provider_creds.get(
                AVAILABLE_PROVIDERS.get(item.name, {}).get("env_var", "")
            )),
        })

    base_url = str(request.base_url).rstrip("/")
    snippets = _quickstart_snippets(openbalancer_key, base_url) if openbalancer_key else {}
    selected_snippet = snippets.get(language, snippets.get("python", ""))

    return {
        "request": request,
        "user": user,
        "message": message,
        "error": error,
        "providers": health_items,
        "credential_inputs": CREDENTIAL_INPUTS,
        "masked_keys": _masked_provider_keys(provider_creds),
        "openbalancer_key": openbalancer_key,
        "key_created": key_created,
        "key_last_used": key_last_used,
        "language": language,
        "languages": ["curl", "python", "python-openai", "typescript"],
        "quickstart_code": selected_snippet,
        "has_openbalancer_key": bool(openbalancer_key),
    }


CONSOLE = TEMPLATES_DIR.parent / "static" / "console" / "index.html"


def _console(**state):
    document = CONSOLE.read_text(encoding="utf-8")
    encoded = html.escape(json.dumps(state), quote=True)
    return HTMLResponse(document.replace("__OB_STATE__", encoded), headers={
        "Cache-Control": "no-store", "X-Frame-Options": "DENY",
    })


def _login_page(request, mode="signin", error=""):
    if CONSOLE.exists() and not request.query_params.get("legacy"):
        return _console(mode=mode, error=error)
    return _render("login.html", {"request": request, "error": error, "auth_mode": mode})


def _console_state(db, user):
    records = db.get_user_api_keys(user.id)
    key = records[0] if records else None
    credentials = json.loads(key.provider_credentials) if key else {}
    masked = _masked_provider_keys(credentials)
    settings = get_settings()
    fields = {value[0]: name for name, value in CREDENTIAL_INPUTS.items()}
    providers = []
    for item in PROVIDER_REGISTRY.all():
        inputs = []
        for field, env in item.credential_fields.items():
            label = "API token" if env.endswith("_TOKEN") else "API key"
            if field == item.account_id_setting:
                label = "Account ID"
            inputs.append({
                "name": fields[env],
                "label": label,
                "masked": masked.get(env),
                "keyUrl": item.api_key_url if env == item.credential_id and not masked.get(env) else None,
            })
        providers.append({
            "id": item.name, "name": item.display_name,
            "model": getattr(settings, item.default_model_setting),
            "stream": item.adapter_factory.supports_streaming,
            "fields": inputs,
        })
    return {
        "email": user.email, "providers": providers,
        "key": {
            "available": bool(key.openbalancer_api_key),
            "created": key.created_at.isoformat() + "Z",
            "used": key.last_used.isoformat() + "Z" if key.last_used else None,
        } if key else None,
    }


@router.post("/dashboard/access", include_in_schema=False)
def access_key(request: Request, user: User = Depends(_require_user),
               db: DatabaseManager = Depends(get_db_manager)):
    if (request.headers.get("origin") != str(request.base_url).rstrip("/")
            or request.headers.get("x-openbalancer") != "console"):
        raise HTTPException(403, "Same-origin console request required")
    keys = db.get_user_api_keys(user.id)
    if not keys or not keys[0].openbalancer_api_key:
        raise HTTPException(404, "No active key")
    return JSONResponse({"key": keys[0].openbalancer_api_key},
                        headers={"Cache-Control": "no-store"})


@router.get("/", response_class=HTMLResponse)
async def root():
    return RedirectResponse(url="/dashboard", status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, db: DatabaseManager = Depends(get_db_manager)):
    user = _get_user(request, db)
    if user:
        return RedirectResponse(url="/dashboard", status_code=status.HTTP_303_SEE_OTHER)
    return _login_page(request)


@router.post("/login")
def login_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    db: DatabaseManager = Depends(get_db_manager),
):
    user = db.get_user_by_email(email.lower())
    if not user or not PasswordHasher.verify_password(password, user.password_hash):
        return _login_page(request, "signin", "Invalid email or password")

    token, expires_at = JWTHandler.create_access_token(
        data={"user_id": user.id, "email": user.email}
    )
    db.create_session(str(uuid.uuid4()), user.id, token, expires_at)
    response = RedirectResponse(url="/dashboard", status_code=status.HTTP_303_SEE_OTHER)
    _set_session(request, response, token)
    return response


@router.post("/register")
def register_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    db: DatabaseManager = Depends(get_db_manager),
):
    if len(password) < 8 or len(password.encode("utf-8")) > 72:
        return _login_page(request, "signup", "Use at least 8 characters and at most 72 bytes.")
    normalized_email = email.lower()
    if db.get_user_by_email(normalized_email):
        return _login_page(request, "signup", "Email is already registered")

    user_id = str(uuid.uuid4())
    password_hash = PasswordHasher.hash_password(password)
    db.create_user(user_id, normalized_email, password_hash)

    token, expires_at = JWTHandler.create_access_token(
        data={"user_id": user_id, "email": normalized_email}
    )
    db.create_session(str(uuid.uuid4()), user_id, token, expires_at)
    response = RedirectResponse(url="/dashboard", status_code=status.HTTP_303_SEE_OTHER)
    _set_session(request, response, token)
    return response


@router.post("/logout")
def logout_submit(
    request: Request,
    db: DatabaseManager = Depends(get_db_manager),
):
    token = _get_token(request)
    if token:
        db.invalidate_session(token)
    response = RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
    _clear_session(response)
    return response


@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard_page(
    request: Request,
    language: str = "python",
    msg: str = "",
    err: str = "",
    db: DatabaseManager = Depends(get_db_manager),
):
    user = await run_in_threadpool(_get_user, request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)

    if CONSOLE.exists() and not request.query_params.get("legacy"):
        state = await run_in_threadpool(_console_state, db, user)
        return _console(**state, message=msg, error=err)

    context = _dashboard_context(
        request,
        user,
        db,
        message=msg,
        error=err,
        language=language if language in {"curl", "python", "python-openai", "typescript"} else "python",
    )
    models = await _models_for_user(db, user.id)
    context["models_by_provider"] = models
    return _render("dashboard.html", context)


@router.post("/dashboard/provider-keys")
async def save_provider_keys(
    request: Request,
    db: DatabaseManager = Depends(get_db_manager),
):
    user = await run_in_threadpool(_get_user, request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)

    form = await request.form()
    payload = ProviderCredentialsRequest(**{
        field: form.get(field) or None for field in CREDENTIAL_INPUTS
    })
    provider_creds = credential_values(payload)

    if not provider_creds:
        return RedirectResponse(
            url="/dashboard?err=Please+enter+at+least+one+provider+API+key",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    return await run_in_threadpool(_save_credentials, db, user, provider_creds)


def _save_credentials(db: DatabaseManager, user: User, provider_creds: dict[str, str]):
    user_api_keys = db.get_user_api_keys(user.id)
    api_key = None
    if user_api_keys:
        api_key = user_api_keys[0].openbalancer_api_key
        key_hash = None
        if not api_key:
            api_key = generate_api_key()
            key_hash = hash_api_key(api_key)
        db.update_user_provider_credentials(
            user.id,
            provider_creds,
            key_hash=key_hash,
            openbalancer_api_key=api_key,
            merge=True,
        )
    else:
        api_key = generate_api_key()
        key_hash = hash_api_key(api_key)
        db.create_user_api_key(
            str(uuid.uuid4()),
            user.id,
            key_hash,
            provider_creds,
            openbalancer_api_key=api_key,
        )

    return RedirectResponse(
        url="/dashboard?msg=Provider+credentials+saved+successfully",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/dashboard/regenerate-key")
def regenerate_key(
    request: Request,
    db: DatabaseManager = Depends(get_db_manager),
):
    user = _get_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)

    user_api_keys = db.get_user_api_keys(user.id)
    if not user_api_keys:
        return RedirectResponse(
            url="/dashboard?err=Add+provider+credentials+before+regenerating+a+key",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    new_key = generate_api_key()
    new_hash = hash_api_key(new_key)
    db.regenerate_user_openbalancer_key(user.id, new_hash, new_key)

    return RedirectResponse(
        url="/dashboard?msg=OpenBalancer+API+key+regenerated",
        status_code=status.HTTP_303_SEE_OTHER,
    )
