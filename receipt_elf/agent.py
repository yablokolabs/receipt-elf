"""Receipt Elf: reads receipts dropped into Box, remembers them, answers questions out loud."""
import base64
import json
import mimetypes
import os
import re
import sqlite3
import time
import uuid

from .gateway import call

DB_PATH = os.environ.get("ELF_DB", os.path.expanduser("~/receipt-elf/elf.db"))
BOX_FOLDER_NAME = os.environ.get("ELF_BOX_FOLDER", "Receipts")
VISION_MODEL = os.environ.get("ELF_VISION_MODEL", "alibaba/qwen3-vl-30b-a3b-instruct")
CHAT_MODEL = os.environ.get("ELF_CHAT_MODEL", VISION_MODEL)
PINECONE_INDEX = os.environ.get("ELF_INDEX", "receipts")
VOICE = os.environ.get("ELF_VOICE", "aura-2-thalia-en")
PC_HEADERS = {"X-Pinecone-Api-Version": "2025-10"}
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif")

EXTRACT_PROMPT = (
    "You read shop receipts. Extract this receipt as JSON with keys: "
    "merchant (string), date (YYYY-MM-DD or null), total (number), currency (ISO code), "
    "category (one of Food, Travel, Groceries, Shopping, Health, Utilities, Office, Entertainment, Other), "
    "items (list of {name, amount}), tax (number or 0), payment (string or null), "
    "business_likely (true if it looks like a work expense). Reply with JSON only."
)


# ---------- storage ----------
def db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute(
        """create table if not exists receipts(
            id text primary key, box_file_id text unique, file_name text,
            merchant text, date text, total real, currency text, category text,
            tax real, payment text, business_likely integer, items text,
            raw text, added_at real)"""
    )
    return con


def list_receipts():
    with db() as con:
        rows = con.execute("select * from receipts order by coalesce(date,'') desc, added_at desc").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["items"] = json.loads(d["items"] or "[]")
        d.pop("raw", None)
        out.append(d)
    return out


# ---------- Box ----------
_folder_id = None


def box_folder_id():
    global _folder_id
    if _folder_id:
        return _folder_id
    items = call("box", "/2.0/folders/0/items?fields=id,name,type&limit=1000")
    for e in items.get("entries", []):
        if e["type"] == "folder" and e["name"] == BOX_FOLDER_NAME:
            _folder_id = e["id"]
            return _folder_id
    created = call("box", "/2.0/folders", method="POST", body={"name": BOX_FOLDER_NAME, "parent": {"id": "0"}})
    _folder_id = created["id"]
    return _folder_id


def box_images():
    fid = box_folder_id()
    items = call("box", f"/2.0/folders/{fid}/items?fields=id,name,type,size&limit=1000")
    return [e for e in items.get("entries", []) if e["type"] == "file" and e["name"].lower().endswith(IMAGE_EXT)]


def box_upload(name: str, content: bytes) -> str:
    fid = box_folder_id()
    boundary = uuid.uuid4().hex
    ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
    attrs = json.dumps({"name": name, "parent": {"id": fid}})
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"attributes\"\r\n\r\n{attrs}\r\n"
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
        f"Content-Type: {ctype}\r\n\r\n"
    ).encode() + content + f"\r\n--{boundary}--\r\n".encode()
    res = call("box", "/upload/files/content", method="POST", body=body,
               headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    return res["entries"][0]["id"]


# ---------- model (Otari, OpenAI-compatible) ----------
def chat(messages, model=None, temperature=0):
    res = call("custom_api", "/chat/completions", method="POST",
               body={"model": model or CHAT_MODEL, "temperature": temperature, "messages": messages})
    return res["choices"][0]["message"]["content"]


def _json_from(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0) if m else text)


def extract(image: bytes, name: str) -> dict:
    ctype = mimetypes.guess_type(name)[0] or "image/png"
    url = f"data:{ctype};base64,{base64.b64encode(image).decode()}"
    text = chat([{"role": "user", "content": [
        {"type": "text", "text": EXTRACT_PROMPT},
        {"type": "image_url", "image_url": {"url": url}},
    ]}], model=VISION_MODEL)
    return _json_from(text)


# ---------- memory (Pinecone, integrated embeddings) ----------
def ensure_index():
    names = [i["name"] for i in call("pinecone", "/indexes").get("indexes", [])]
    if PINECONE_INDEX in names:
        return
    call("pinecone", "/indexes/create-for-model", method="POST", headers=PC_HEADERS, body={
        "name": PINECONE_INDEX, "cloud": "aws", "region": "us-east-1",
        "embed": {"model": "llama-text-embed-v2", "field_map": {"text": "text"}},
    })
    for _ in range(60):
        if call("pinecone", f"/indexes/{PINECONE_INDEX}")["status"].get("ready"):
            return
        time.sleep(2)


def remember(rid: str, r: dict):
    items = ", ".join(f"{i.get('name')} {i.get('amount')}" for i in r.get("items") or [])
    text = (f"Receipt from {r.get('merchant')} on {r.get('date')}: {r.get('category')} "
            f"total {r.get('total')} {r.get('currency')}. Items: {items}.")
    rec = {"_id": rid, "text": text, "merchant": str(r.get("merchant")), "date": str(r.get("date")),
           "total": float(r.get("total") or 0), "currency": str(r.get("currency")),
           "category": str(r.get("category"))}
    call("pinecone", f"/indexes/{PINECONE_INDEX}/records/namespaces/__default__/upsert", method="POST",
         body=(json.dumps(rec) + "\n").encode(),
         headers={**PC_HEADERS, "Content-Type": "application/x-ndjson"})


def recall(question: str, k: int = 8):
    res = call("pinecone", f"/indexes/{PINECONE_INDEX}/records/namespaces/__default__/search", method="POST",
               headers=PC_HEADERS, body={"query": {"inputs": {"text": question}, "top_k": k},
                                         "fields": ["text"]})
    return [h["fields"].get("text", "") for h in res.get("result", {}).get("hits", [])]


# ---------- the loop ----------
def ingest(name: str, image: bytes, source_id: str) -> dict:
    """Read one receipt image, store it locally and in Pinecone."""
    ensure_index()
    r = extract(image, name)
    rid = f"rcpt-{source_id}"
    with db() as con:
        con.execute(
            "insert or replace into receipts values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (rid, source_id, name, r.get("merchant"), r.get("date"), float(r.get("total") or 0),
             r.get("currency"), r.get("category"), float(r.get("tax") or 0), r.get("payment"),
             1 if r.get("business_likely") else 0, json.dumps(r.get("items") or []),
             json.dumps(r), time.time()))
    remember(rid, r)
    return {"file": name, **r}


def sync():
    """Read every new receipt image in the Box folder. Returns the receipts added."""
    with db() as con:
        seen = {r[0] for r in con.execute("select box_file_id from receipts")}
    added = []
    for f in box_images():
        if f["id"] in seen:
            continue
        image = call("box", f"/2.0/files/{f['id']}/content", raw=True)
        added.append(ingest(f["name"], image, f["id"]))
    return added


def ask(question: str) -> str:
    rows = list_receipts()
    ledger = "\n".join(
        f"- {r['date']} | {r['merchant']} | {r['category']} | {r['total']} {r['currency']}"
        f"{' | maybe business' if r['business_likely'] else ''}" for r in rows[:200])
    notes = "\n".join(recall(question)) if rows else ""
    return chat([
        {"role": "system", "content": "You are Receipt Elf, a cheerful personal finance elf. Answer in 1-3 short "
                                       "spoken sentences using only the receipts given. Do the maths carefully."},
        {"role": "user", "content": f"All receipts:\n{ledger or '(none yet)'}\n\nMost relevant:\n{notes}\n\n"
                                    f"Question: {question}"},
    ], temperature=0.2)


def speak(text: str) -> bytes:
    return call("deepgram", f"/v1/speak?model={VOICE}", method="POST", body={"text": text[:1900]}, raw=True)


def hear(audio: bytes, content_type: str = "audio/webm") -> str:
    res = call("deepgram", "/v1/listen?model=nova-3&smart_format=true", method="POST", body=audio,
               headers={"Content-Type": content_type})
    return res["results"]["channels"][0]["alternatives"][0]["transcript"]
