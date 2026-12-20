"""Push notices to the installed app or browser, while EduCore is closed (Web Push).

- A person switches push on for a device (Profile → Notifications): the browser gives a subscription, kept as a
  Push Subscription. Switching it off, or the browser saying it has expired, removes it.
- Every notice in the inbox (educore.notifications.post) whose topic the person has not switched off for push is
  sent to each of their devices after the request commits, in the background: the title, the first lines, and the
  page it opens. Nothing else of the record leaves the server.
- The university's VAPID key pair is made once and kept in the site's configuration, never in the code.
"""

import base64
import hashlib
import json
from urllib.parse import urlparse

import frappe
from frappe import _
from frappe.utils import now_datetime

DOCTYPE = "Push Subscription"
PRIVATE, PUBLIC = "educore_vapid_private_key", "educore_vapid_public_key"
#: the browsers' own push services: a subscription anywhere else is refused, so EduCore never sends requests to an
#: address a browser did not give (an internal server, say). A site can add hosts with "educore_push_hosts" in its
#: site_config.json; a leading "." matches any host under it.
PUSH_HOSTS = (
	"fcm.googleapis.com",  # Chrome, Edge, Android
	".push.services.mozilla.com",  # Firefox
	".notify.windows.com",  # older Edge on Windows
	".push.apple.com",  # Safari on Mac, iPhone and iPad
)
#: devices kept per person: a new one beyond this replaces their oldest
MAX_DEVICES = 10


def _b64(raw: bytes) -> str:
	return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def keys() -> tuple[str, str]:
	"""(private, public) VAPID keys, made on first use and kept in site_config.json"""
	private, public = frappe.conf.get(PRIVATE), frappe.conf.get(PUBLIC)
	if private and public:
		return private, public
	from cryptography.hazmat.primitives import serialization
	from cryptography.hazmat.primitives.asymmetric import ec
	from frappe.installer import update_site_config

	key = ec.generate_private_key(ec.SECP256R1())
	private = _b64(key.private_numbers().private_value.to_bytes(32, "big"))
	public = _b64(key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
	update_site_config(PRIVATE, private)
	update_site_config(PUBLIC, public)
	frappe.local.conf[PRIVATE], frappe.local.conf[PUBLIC] = private, public
	return private, public


def public_key() -> str:
	return keys()[1]


def _hash(endpoint: str) -> str:
	return hashlib.sha256(endpoint.encode()).hexdigest()


def subscribe(user: str, subscription: dict, device: str | None = None) -> str:
	endpoint = (subscription or {}).get("endpoint") or ""
	key = (subscription or {}).get("keys") or {}
	if not endpoint.startswith("https://") or not key.get("p256dh") or not key.get("auth"):
		frappe.throw(_("The browser did not give a push subscription"))
	if not allowed_endpoint(endpoint):
		frappe.throw(_("This browser's push service is not one EduCore sends to"))
	existing = frappe.db.get_value(DOCTYPE, {"endpoint_hash": _hash(endpoint)})
	values = {"user": user, "endpoint": endpoint, "p256dh": key["p256dh"], "auth": key["auth"], "device": (device or "")[:140] or _("This device")}
	if existing:
		# the same browser signed in as someone else now: it is theirs
		frappe.db.set_value(DOCTYPE, existing, values)
		return existing
	for oldest in frappe.get_all(DOCTYPE, filters={"user": user}, pluck="name", order_by="creation desc")[MAX_DEVICES - 1 :]:
		frappe.delete_doc(DOCTYPE, oldest, ignore_permissions=True, force=True)
	return frappe.get_doc({"doctype": DOCTYPE, "endpoint_hash": _hash(endpoint), **values}).insert(ignore_permissions=True).name


def allowed_endpoint(endpoint: str) -> bool:
	"""An https address on a browser push service (PUSH_HOSTS, and the site's own additions), on the standard port"""
	try:
		url = urlparse(endpoint)
		port = url.port
	except ValueError:
		return False
	host = (url.hostname or "").lower()
	if url.scheme != "https" or port not in (None, 443) or url.username or url.password or not host:
		return False
	extra = frappe.conf.get("educore_push_hosts") or []
	for allowed in (*PUSH_HOSTS, *(extra if isinstance(extra, list | tuple) else [extra])):
		allowed = str(allowed).lower()
		if host == allowed.lstrip(".") or (allowed.startswith(".") and host.endswith(allowed)):
			return True
	return False


def unsubscribe(user: str, endpoint: str | None = None, name: str | None = None):
	filters = {"user": user}
	if name:
		filters["name"] = name
	elif endpoint:
		filters["endpoint_hash"] = _hash(endpoint)
	else:
		return
	for n in frappe.get_all(DOCTYPE, filters=filters, pluck="name"):
		frappe.delete_doc(DOCTYPE, n, ignore_permissions=True, force=True)


def devices(user: str) -> list[dict]:
	return [
		{**d, "creation": str(d.creation), "last_sent": str(d.last_sent) if d.last_sent else None, "endpoint_hash": d.endpoint_hash}
		for d in frappe.get_all(DOCTYPE, filters={"user": user}, fields=["name", "device", "creation", "last_sent", "endpoint_hash"], order_by="creation desc")
	]


def has_devices(user: str) -> bool:
	return bool(frappe.db.exists(DOCTYPE, {"user": user}))


def notify(user: str, title: str, body: str = "", link: str | None = None, tag: str | None = None):
	"""Send to the person's devices once the request has committed (nothing if they have none)"""
	if not has_devices(user):
		return
	payload = {"title": title[:120], "body": (body or "")[:240], "url": link or "/", "tag": tag}
	frappe.enqueue("educore.push.send", user=user, payload=payload, queue="short", enqueue_after_commit=True)


def send(user: str, payload: dict) -> int:
	"""Deliver to each device; an expired one is removed. How many received it."""
	from pywebpush import WebPushException, webpush

	private, _public = keys()
	host = frappe.utils.get_url().split("://")[-1].split(":")[0].split("/")[0] or "localhost"
	claims = {"sub": f"mailto:noreply@{host}"}
	sent = 0
	for d in frappe.get_all(DOCTYPE, filters={"user": user}, fields=["name", "endpoint", "p256dh", "auth"]):
		if not allowed_endpoint(d.endpoint):
			# kept from before the push services were checked: removed, never sent to
			frappe.delete_doc(DOCTYPE, d.name, ignore_permissions=True, force=True)
			continue
		try:
			webpush(
				subscription_info={"endpoint": d.endpoint, "keys": {"p256dh": d.p256dh, "auth": d.auth}},
				data=json.dumps(payload),
				vapid_private_key=private,
				vapid_claims=dict(claims),
				ttl=86400,
				timeout=10,
			)
			frappe.db.set_value(DOCTYPE, d.name, "last_sent", now_datetime(), update_modified=False)
			sent += 1
		except WebPushException as e:
			status = getattr(e.response, "status_code", None)
			if status in (404, 410):  # the browser unsubscribed or the subscription expired
				frappe.delete_doc(DOCTYPE, d.name, ignore_permissions=True, force=True)
			else:
				frappe.log_error(title=f"EduCore push to {user}", message=str(e))
		except Exception:
			frappe.log_error(title=f"EduCore push to {user}")
	frappe.db.commit()
	return sent
