"""Verify Vaani webhook signatures.

Per docs.vaanivoice.ai/guides/webhook-setup: lifecycle events send
`X-Webhook-Signature: <hex>` and `call_postprocessing` sends
`X-Webhook-Signature: sha256=<hex>`, both HMAC-SHA256 of the raw body.
Signatures are only sent when the webhook has a secret configured.
"""
import hashlib
import hmac


def verify(raw_body: bytes, header_value: str | None, secret: str | None) -> bool:
    if not secret:
        return True  # no secret configured on our side -> accept (dev mode)
    if not header_value:
        return False
    received = header_value.strip()
    if received.startswith("sha256="):
        received = received[len("sha256="):]
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, received)
