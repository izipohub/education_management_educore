"""The country's qualifications framework and regulators (Institution Settings): Namibian names by default."""

from frappe.utils import cint

from educore.institution import rules


def name() -> str:
	return rules.text("framework_name") or "NQF"


def top() -> int:
	return cint(rules.number("framework_top_level")) or 10


def as_dict() -> dict:
	return {"name": name(), "top": top()}


def regulator(field: str) -> tuple[str, ...]:
	"""The words that name a regulator in an accreditation's body (qualifications_regulator, training_regulator)"""
	return tuple(w.strip().lower() for w in (rules.text(field) or "").split(",") if w.strip())


def signatories() -> list[str]:
	return [line.strip() for line in (rules.text("certificate_signatories") or "").splitlines() if line.strip()] or ["Vice-Chancellor", "Dean", "Registrar"]
