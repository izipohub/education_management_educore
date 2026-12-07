"""The app as an installable web app (PWA): its manifest, named after the university (EduCore Branding), so
staff and students can install EduCore on a computer or phone and open it like any other app."""

import json

import frappe
from werkzeug.wrappers import Response

ICONS = "/assets/educore_theme/images"


@frappe.whitelist(allow_guest=True, methods=["GET"])
def manifest():
	from educore_theme.branding import get_branding

	brand = get_branding()
	name = brand.get("institution_name") or "EduCore"
	short = name if len(name) <= 12 else "EduCore"
	body = {
		"id": "/",
		"name": name,
		"short_name": short,
		"description": "Admissions, studies, teaching, examinations, finance and staff self-service",
		"start_url": "/",
		"scope": "/",
		"display": "standalone",
		"background_color": "#f4f2ec",
		"theme_color": brand.get("primary_color") or "#07142b",
		"icons": [
			{"src": f"{ICONS}/educore-mark-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
			{"src": f"{ICONS}/educore-mark-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
			{"src": f"{ICONS}/educore-mark-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
		],
	}
	return Response(json.dumps(body), mimetype="application/manifest+json", headers={"Cache-Control": "public, max-age=3600"})
