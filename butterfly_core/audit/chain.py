"""Hash chain for insert-only records: prevent, prove, preserve, recover.

Prevent  database triggers refuse UPDATE and DELETE (triggers.py), and the
         InsertOnlyDocument controller refuses edits in the application.
Prove    each record carries a running hash of itself and the record before it.
Preserve each record is written to the locked store before the transaction commits.
Recover  replay() re-inserts committed records from the locked store after a restore.
"""

import frappe

from . import canonical, locked_store

HEAD = "Audit Chain Head"


def _data_fields(doctype: str) -> list[tuple[str, str]]:
	return [(f.fieldname, f.fieldtype) for f in frappe.get_meta(doctype).fields]


def _lock_head(chain: str, doctype: str) -> tuple[int, str]:
	"""Serialises inserts per chain for the rest of the transaction."""
	if not frappe.db.exists(HEAD, chain):
		frappe.get_doc({"doctype": HEAD, "name": chain, "chain": chain, "record_doctype": doctype, "last_seq": 0,
			"last_hash": canonical.GENESIS}).db_insert()
	row = frappe.db.sql(f"select last_seq, last_hash from `tab{HEAD}` where name=%s for update", chain)
	return int(row[0][0]), row[0][1]


def stamp(doc) -> None:
	"""Called from InsertOnlyDocument.before_insert, inside the business transaction."""
	chain = doc.chain
	last_seq, last_hash = _lock_head(chain, doc.doctype)
	seq = last_seq + 1
	body = canonical.payload(_data_fields(doc.doctype), doc.as_dict())
	h = canonical.row_hash(chain, seq, last_hash, body)
	doc.chain_seq, doc.prev_hash, doc.row_hash = seq, last_hash, h
	record = {"chain": chain, "seq": seq, "doctype": doc.doctype, "prev_hash": last_hash, "row_hash": h, "body": body}
	doc.locked_ref = locked_store.put(chain, seq, h, record)  # raises LockedStoreUnavailable -> action refused
	frappe.db.sql(f"update `tab{HEAD}` set last_seq=%s, last_hash=%s, modified=now(6) where name=%s", (seq, h, chain))


def verify(chain: str) -> dict:
	"""Recomputes every hash from the rows in MariaDB. Any edit, deletion or insertion breaks it."""
	head = frappe.db.get_value(HEAD, chain, ["record_doctype", "last_seq", "last_hash"], as_dict=True)
	if not head:
		return {"chain": chain, "ok": True, "rows": 0, "breaks": []}
	fields = _data_fields(head.record_doctype)
	rows = frappe.db.sql(f"select * from `tab{head.record_doctype}` order by chain_seq", as_dict=True)
	prev, breaks = canonical.GENESIS, []
	for i, r in enumerate(rows, start=1):
		if r.chain_seq != i:
			breaks.append({"seq": i, "problem": f"missing or out of order (found {r.chain_seq})"})
			break
		expect = canonical.row_hash(chain, i, prev, canonical.payload(fields, r))
		if r.prev_hash != prev or r.row_hash != expect:
			breaks.append({"seq": i, "name": r.name, "problem": "hash does not match: record altered"})
		prev = r.row_hash
	if rows and (head.last_seq != len(rows) or head.last_hash != prev):
		breaks.append({"seq": head.last_seq, "problem": "chain head does not match the last record: rows deleted"})
	return {"chain": chain, "ok": not breaks, "rows": len(rows), "breaks": breaks}


def replay(chain: str) -> dict:
	"""After a database restore: re-insert, in order, every record in the locked store that
	continues the restored chain. Only records that link hash to hash are inserted; an
	orphan copy (its transaction rolled back) never links and is reported, not inserted."""
	head = frappe.db.get_value(HEAD, chain, ["record_doctype", "last_seq", "last_hash"], as_dict=True)
	if not head:
		return {"chain": chain, "replayed": 0, "orphans": []}
	seq, prev = int(head.last_seq), head.last_hash
	candidates = locked_store.list_after(chain, seq)
	by_seq: dict[int, list[dict]] = {}
	for c in candidates:
		by_seq.setdefault(c["seq"], []).append(c)
	replayed, orphans = 0, []
	while seq + 1 in by_seq:
		nxt = [c for c in by_seq.pop(seq + 1) if c["prev_hash"] == prev
			and canonical.row_hash(chain, seq + 1, prev, c["body"]) == c["row_hash"]]
		if len(nxt) != 1:
			orphans.append({"seq": seq + 1, "candidates": len(nxt), "note": "needs Internal Audit review"})
			break
		rec = nxt[0]
		values = dict(rec["body"])
		values.update(chain_seq=rec["seq"], prev_hash=rec["prev_hash"], row_hash=rec["row_hash"],
			locked_ref=locked_store.blob_name(chain, rec["seq"], rec["row_hash"]))
		cols = ", ".join(f"`{k}`" for k in values) + ", `creation`, `modified`, `owner`, `modified_by`"
		marks = ", ".join(["%s"] * len(values)) + ", now(6), now(6), 'Administrator', 'Administrator'"
		frappe.db.sql(f"insert into `tab{head.record_doctype}` ({cols}) values ({marks})", tuple(values.values()))
		seq, prev = rec["seq"], rec["row_hash"]
		frappe.db.sql(f"update `tab{HEAD}` set last_seq=%s, last_hash=%s where name=%s", (seq, prev, chain))
		replayed += 1
	orphans += [{"seq": k, "candidates": len(v), "note": "does not link to the chain: transaction rolled back"} for k, v in by_seq.items()]
	return {"chain": chain, "replayed": replayed, "orphans": orphans}
