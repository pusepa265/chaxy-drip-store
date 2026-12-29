import hmac
import hashlib
import json
import os
import uuid
from flask import Blueprint, jsonify, request
import requests

pay_bp = Blueprint("pay_bp", __name__)

PAYCHANGU_BASE = "https://api.paychangu.com"
TNM_MPAMBA_REF_ID = "27494cb5-ba9e-437f-a114-4e7a7686bcca"
AIRTEL_MONEY_REF_ID = "20be6c20-adeb-4b5b-a7ba-0769820df4fb"


def _paychangu_mode() -> str:
    mode = (os.environ.get("PAYCHANGU_ENV") or "test").strip().lower()
    return "live" if mode == "live" else "test"


def _secret_key() -> str:
    mode = _paychangu_mode()
    if mode == "test":
        return (
            os.environ.get("PAYCHANGU_TEST_SECRET_KEY")
            or os.environ.get("PAYCHANGU_SECRET_KEY")
            or ""
        ).strip()
    return (os.environ.get("PAYCHANGU_SECRET_KEY") or "").strip()


def _normalize_msisdn(mobile: str) -> str:
    digits = "".join(ch for ch in (mobile or "") if ch.isdigit())
    if digits.startswith("265"):
        return digits
    if digits.startswith("0"):
        return "265" + digits[1:]
    return "265" + digits


def _operator_ref(provider: str, mobile: str) -> str:
    p = (provider or "").strip().lower()
    norm = _normalize_msisdn(mobile)
    if "tnm" in p or "mpamba" in p or norm.startswith("26588"):
        return os.environ.get("PAYCHANGU_TNM_REF_ID", TNM_MPAMBA_REF_ID).strip()
    return os.environ.get("PAYCHANGU_AIRTEL_REF_ID", AIRTEL_MONEY_REF_ID).strip()


def _headers() -> dict:
    key = _secret_key()
    return {
        "Authorization": f"Bearer {key}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }


def _valid_webhook_signature(raw_body: bytes, data_obj: dict, sig_header: str) -> bool:
    secret = (os.environ.get("PAYCHANGU_WEBHOOK_SECRET") or "").strip()
    if not secret:
        # Allow unsigned local/sandbox webhook simulations only when no secret is configured
        return _paychangu_mode() == "test"
    if not sig_header:
        return False
    candidates = [raw_body]
    if isinstance(data_obj, dict):
        candidates.append(json.dumps(data_obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    for payload in candidates:
        digest = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
        if hmac.compare_digest(digest, sig_header.strip()):
            return True
    return False


@pay_bp.post("/api/payments/initialize")
def initialize_payment():
    if not _secret_key():
        return jsonify({
            "error": "PayChangu secret key is not configured",
            "mode": _paychangu_mode(),
        }), 500

    body = request.get_json(silent=True) or {}
    order_id = body.get("order_id")
    mobile = _normalize_msisdn(body.get("mobile") or "")
    provider = body.get("provider") or ("TNM Mpamba" if mobile.startswith("26588") else "Airtel Money")
    amount = body.get("amount")

    if not order_id or not mobile or amount is None:
        return jsonify({"error": "order_id, mobile, and amount are required"}), 400

    mode = _paychangu_mode()
    charge_id = f"chaxy-{mode}-{order_id}-{uuid.uuid4().hex[:8]}"
    payload = {
        "mobile": mobile,
        "mobile_money_operator_ref_id": _operator_ref(provider, mobile),
        "amount": str(int(round(float(amount)))),
        "charge_id": charge_id,
        "email": (body.get("email") or "info.chaxydripstore@gmail.com").strip(),
        "first_name": (body.get("first_name") or "").strip(),
        "last_name": (body.get("last_name") or "").strip(),
    }

    resp = requests.post(
        f"{PAYCHANGU_BASE}/mobile-money/payments/initialize",
        json=payload,
        headers=_headers(),
        timeout=25,
    )
    data = resp.json() if resp.content else {}
    if resp.status_code >= 400:
        return jsonify({
            "error": "PayChangu charge initialization failed",
            "mode": mode,
            "gateway": data,
        }), 502

    attach_charge_id_to_purchase(order_id, charge_id)
    return jsonify({"charge_id": charge_id, "mode": mode, "mobile": mobile, "gateway": data}), 200


@pay_bp.get("/api/payments/status/<charge_id>")
def payment_status(charge_id: str):
    if not _secret_key():
        return jsonify({"error": "PayChangu secret key is not configured"}), 500

    resp = requests.get(
        f"{PAYCHANGU_BASE}/mobile-money/payments/{charge_id}",
        headers=_headers(),
        timeout=20,
    )
    data = resp.json() if resp.content else {}
    if resp.status_code >= 400:
        return jsonify({"error": "Verification failed", "gateway": data}), 502
    return jsonify({"mode": _paychangu_mode(), "gateway": data}), 200


@pay_bp.post("/api/payments/webhook")
def paychangu_webhook():
    raw_body = request.get_data() or b""
    parsed = request.get_json(silent=True) or {}
    sig = request.headers.get("Signature") or request.headers.get("X-Paychangu-Signature") or ""

    if not _valid_webhook_signature(raw_body, parsed, sig):
        
    db_result = {"updated": False, "reason": "not_paid"}
    if charge_id and status in ("paid", "successful", "success"):
        from app import mark_purchase_paid_by_charge_id
        db_result = mark_purchase_paid_by_charge_id(charge_id, decrement_stock=False)

    return jsonify({"error": "Invalid signature"}), 401

    charge_id = (
        parsed.get("charge_id")
        or (parsed.get("data") or {}).get("charge_id")
        or parsed.get("tx_ref")
    )
    if not charge_id:
        return jsonify({"status": "ignored", "order_update": db_result}), 200

    verify_resp = requests.get(
        f"{PAYCHANGU_BASE}/mobile-money/payments/{charge_id}",
        headers=_headers(),
        timeout=20,
    )
    verify_data = verify_resp.json() if verify_resp.content else {}
    status = (((verify_data.get("data") or {}).get("status")) or "").lower()

    # Hook this into your app.py order/stock helper using charge_id (idempotent on PAID/SUCCESSFUL)
    return jsonify({
        "status": "ok",
        "mode": _paychangu_mode(),
        "charge_id": charge_id,
        "verified_status": status,
    }), 200


def attach_charge_id_to_purchase(order_id, charge_id: str) -> None:
    if not order_id or not charge_id:
        return
    try:
        from app import get_db
        conn = get_db()
        try:
            for part in str(order_id).split(","):
                part = part.strip()
                if not part:
                    continue
                conn.execute(
                    "UPDATE purchases SET charge_id = ? WHERE id = ? AND (charge_id IS NULL OR charge_id = '')",
                    (charge_id, int(part)),
                )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass
