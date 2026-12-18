"""Locked copy: every protected record is written to write-once storage before it is
committed (Sommoti M20, Nongor A19). If the storage cannot be reached, the write
fails and the business action is refused.

Drivers (site_config.json, key "audit_locked_store"):
  {"driver": "azure", "account_url": "https://<account>.blob.core.windows.net", "container": "audit-sommoti"}
      Azure Blob Storage with a version-level immutability (WORM) policy on the container,
      in the second region. Authenticates with the server's managed identity.
  {"driver": "file", "path": "/var/lib/butterfly/locked"}
      Development and tests only: files created exclusively and made read-only.
"""

import json
import os
from pathlib import Path

import frappe


class LockedStoreUnavailable(Exception):
	pass


def _conf() -> dict:
	conf = frappe.conf.get("audit_locked_store")
	if not conf:
		if frappe.conf.get("developer_mode") or frappe.flags.in_test:
			return {"driver": "file", "path": frappe.get_site_path("private", "locked")}
		raise LockedStoreUnavailable("audit_locked_store is not configured for this site")
	return conf


def blob_name(chain: str, seq: int, row_hash: str) -> str:
	# The hash is part of the name: a record whose transaction later rolled back leaves an
	# orphan copy that never links into the chain, and the next record at the same seq gets a new name.
	return f"{frappe.local.site}/{chain}/{seq:012d}-{row_hash}.json"


def put(chain: str, seq: int, row_hash: str, record: dict) -> str:
	conf = _conf()
	name = blob_name(chain, seq, row_hash)
	data = json.dumps(record, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
	try:
		if conf["driver"] == "azure":
			from azure.identity import DefaultAzureCredential
			from azure.storage.blob import BlobServiceClient

			svc = BlobServiceClient(conf["account_url"], credential=DefaultAzureCredential())
			svc.get_blob_client(conf["container"], name).upload_blob(data, overwrite=False, timeout=10)
		else:
			path = Path(conf["path"]) / name
			path.parent.mkdir(parents=True, exist_ok=True)
			fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
			with os.fdopen(fd, "wb") as fh:
				fh.write(data)
	except Exception as e:  # any failure refuses the business action
		raise LockedStoreUnavailable(f"Locked copy could not be written: {e}") from e
	return name


def list_after(chain: str, after_seq: int) -> list[dict]:
	"""Records with seq > after_seq, oldest first, for replay after a restore."""
	conf = _conf()
	prefix = f"{frappe.local.site}/{chain}/"
	out = []
	if conf["driver"] == "azure":
		from azure.identity import DefaultAzureCredential
		from azure.storage.blob import BlobServiceClient

		cont = BlobServiceClient(conf["account_url"], credential=DefaultAzureCredential()).get_container_client(conf["container"])
		for b in cont.list_blobs(name_starts_with=prefix):
			seq = int(b.name[len(prefix):].split("-")[0])
			if seq > after_seq:
				out.append(json.loads(cont.download_blob(b.name).readall()))
	else:
		root = Path(conf["path"]) / prefix
		if root.exists():
			for p in sorted(root.glob("*.json")):
				if int(p.name.split("-")[0]) > after_seq:
					out.append(json.loads(p.read_text()))
	return sorted(out, key=lambda r: r["seq"])
