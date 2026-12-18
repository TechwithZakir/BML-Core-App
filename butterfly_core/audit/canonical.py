"""Canonical text of a record, so the hash is the same whether computed from the
document before insert or from the row read back from MariaDB."""

import hashlib
import json
from datetime import date, datetime, time, timedelta
from decimal import Decimal

SKIP = {"modified", "modified_by", "owner", "creation", "docstatus", "idx", "parent", "parentfield", "parenttype",
	"_user_tags", "_comments", "_assign", "_liked_by", "_seen", "chain_seq", "prev_hash", "row_hash", "locked_ref"}
LAYOUT = {"Section Break", "Column Break", "Tab Break", "HTML", "Button", "Heading", "Fold", "Image"}
NUMERIC = {"Int", "Float", "Currency", "Percent", "Check", "Rating", "Duration"}


def _norm(fieldtype: str, v):
	if fieldtype in NUMERIC:
		if v is None or v == "":
			v = 0  # MariaDB stores numeric fields NOT NULL DEFAULT 0

		return f"{Decimal(str(v)).normalize():f}" if not isinstance(v, bool) else str(int(v))
	if v is None or v == "":
		return None
	if fieldtype == "JSON":
		obj = json.loads(v) if isinstance(v, str) else v
		return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
	if fieldtype == "Datetime":
		if isinstance(v, str):
			v = datetime.fromisoformat(v)
		return v.replace(tzinfo=None).isoformat(timespec="microseconds")
	if fieldtype == "Date":
		return (date.fromisoformat(v) if isinstance(v, str) else v).isoformat()
	if fieldtype == "Time":
		return str(v) if not isinstance(v, (time, timedelta)) else str(v)
	return str(v)


def payload(meta_fields: list[tuple[str, str]], values: dict) -> dict:
	"""meta_fields: (fieldname, fieldtype) for every data field of the DocType."""
	out = {"name": str(values.get("name"))}
	for fieldname, fieldtype in meta_fields:
		if fieldname in SKIP or fieldtype in LAYOUT:
			continue
		out[fieldname] = _norm(fieldtype, values.get(fieldname))
	return out


def row_hash(chain: str, seq: int, prev_hash: str, body: dict) -> str:
	text = json.dumps({"chain": chain, "seq": seq, "prev": prev_hash, "body": body}, sort_keys=True,
		ensure_ascii=False, separators=(",", ":"))
	return hashlib.sha256(text.encode("utf-8")).hexdigest()


GENESIS = "0" * 64
