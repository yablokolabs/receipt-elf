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
    "merchant (string), date (YYYY-MM-DD or null), total (string), currency (ISO code; USD when none is printed), "
    "category (one of Food, Travel, Groceries, Shopping, Health, Utilities, Office, Entertainment, Other), "
    "items (list of {name, amount}), tax (string or \"0\"), payment (string or null), "
    "business_likely (true if it looks like a work expense). "
    "Copy every amount (total, tax, each item's amount) as a string exactly as printed, commas included, "
    "for example \"4,040.00\". Reply with JSON only."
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


def _multipart(attrs: dict, name: str, content: bytes):
    boundary = uuid.uuid4().hex
    ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"attributes\"\r\n\r\n{json.dumps(attrs)}\r\n"
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
        f"Content-Type: {ctype}\r\n\r\n"
    ).encode() + content + f"\r\n--{boundary}--\r\n".encode()
    return body, {"Content-Type": f"multipart/form-data; boundary={boundary}"}


def box_upload(name: str, content: bytes, parent_id: str = None) -> str:
    """Upload a file to Box; if a file with that name exists, add a new version instead."""
    parent_id = parent_id or box_folder_id()
    body, hdrs = _multipart({"name": name, "parent": {"id": parent_id}}, name, content)
    try:
        res = call("box", "/upload/files/content", method="POST", body=body, headers=hdrs)
    except RuntimeError as e:
        if "409" not in str(e):
            raise
        items = call("box", f"/2.0/folders/{parent_id}/items?fields=name,type&limit=1000").get("entries", [])
        same = [i["id"] for i in items if i.get("type") == "file" and i.get("name") == name]
        if not same:
            raise
        body, hdrs = _multipart({"name": name}, name, content)
        res = call("box", f"/upload/files/{same[0]}/content", method="POST", body=body, headers=hdrs)
    return res["entries"][0]["id"]


_reports_id = None


def box_reports_folder() -> str:
    """The 'Elf Reports' folder inside the Receipts folder (created on first use)."""
    global _reports_id
    if _reports_id:
        return _reports_id
    parent = box_folder_id()
    items = call("box", f"/2.0/folders/{parent}/items?fields=id,name,type&limit=1000")
    for e in items.get("entries", []):
        if e["type"] == "folder" and e["name"] == "Elf Reports":
            _reports_id = e["id"]
            return _reports_id
    _reports_id = call("box", "/2.0/folders", method="POST",
                       body={"name": "Elf Reports", "parent": {"id": parent}})["id"]
    return _reports_id


# ---------- model (Otari, OpenAI-compatible) ----------
def chat(messages, model=None, temperature=0):
    res = call("custom_api", "/chat/completions", method="POST",
               body={"model": model or CHAT_MODEL, "temperature": temperature, "messages": messages})
    return res["choices"][0]["message"]["content"]


def _json_from(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0) if m else text)


def _num(v) -> float:
    """'4,040.00' -> 4040.0. The model copies amounts as printed; we parse them, so commas can't be misread."""
    if isinstance(v, (int, float)):
        return float(v)
    t = re.sub(r"[^0-9.,-]", "", str(v or ""))
    if re.search(r",\d{1,2}$", t) and "." not in t:   # 12,50 written the European way
        t = t.replace(",", ".")
    try:
        return float(t.replace(",", "")) if t else 0.0
    except ValueError:
        return 0.0


def _fix_amounts(r: dict) -> dict:
    """Turn printed amounts into numbers, then guard: a total far below its own items is wrong."""
    r["total"], r["tax"] = _num(r.get("total")), _num(r.get("tax"))
    items = [i for i in (r.get("items") or []) if isinstance(i, dict)]
    for i in items:
        i["amount"] = _num(i.get("amount"))
    r["items"] = items
    try:
        total, tax = float(r.get("total") or 0), float(r.get("tax") or 0)
        lines = sum(float(i.get("amount") or 0) for i in items)
    except (TypeError, ValueError):
        return r
    if lines and total < 0.5 * lines:
        r["total"] = round(lines + tax, 2)
    return r


def extract(image: bytes, name: str) -> dict:
    ctype = mimetypes.guess_type(name)[0] or "image/png"
    url = f"data:{ctype};base64,{base64.b64encode(image).decode()}"
    text = chat([{"role": "user", "content": [
        {"type": "text", "text": EXTRACT_PROMPT},
        {"type": "image_url", "image_url": {"url": url}},
    ]}], model=VISION_MODEL)
    return _fix_amounts(_json_from(text))


# ---------- memory (Pinecone, integrated embeddings) ----------
_index_ok = False


def ensure_index():
    global _index_ok
    if _index_ok:
        return
    try:
        _create_index()
        _index_ok = True
    except RuntimeError as e:
        print(f"pinecone index check failed: {e}", flush=True)


def _create_index():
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
    for attempt in range(3):  # memory is a bonus: SQLite stays the source of truth
        try:
            call("pinecone", f"/indexes/{PINECONE_INDEX}/records/namespaces/__default__/upsert", method="POST",
                 body=(json.dumps(rec) + "\n").encode(),
                 headers={**PC_HEADERS, "Content-Type": "application/x-ndjson"})
            return True
        except RuntimeError as e:
            last = e
            time.sleep(2 * (attempt + 1))
    print(f"pinecone upsert failed for {rid}: {last}", flush=True)
    return False


def recall(question: str, k: int = 8):
    try:
        res = call("pinecone", f"/indexes/{PINECONE_INDEX}/records/namespaces/__default__/search", method="POST",
               headers=PC_HEADERS, body={"query": {"inputs": {"text": question}, "top_k": k},
                                         "fields": ["text"]})
    except RuntimeError as e:
        print(f"pinecone search failed: {e}", flush=True)
        return []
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
    sums = {}
    for r in rows:
        for key in (f"category {r['category']}", "work (maybe business)" if r["business_likely"] else "personal", "all"):
            k = (key, r["currency"])
            sums[k] = round(sums.get(k, 0) + (r["total"] or 0), 2)
    facts = "\n".join(f"- {k}: {v} {c}" for (k, c), v in sorted(sums.items()))
    return chat([
        {"role": "system", "content": "You are Receipt Elf, a cheeky, festive personal finance elf from the North Pole. Answer in 1-3 short "
                                       "spoken sentences using only the receipts given. Use the pre-computed totals rather than adding up yourself, "
                                       "and when asked which receipts, name every matching one. Say amounts plainly. "
                                       "You may add one tiny elf joke. Never invent receipts."},
        {"role": "user", "content": f"All receipts:\n{ledger or '(none yet)'}\n\nPre-computed totals:\n{facts}\n\n"
                                    f"Most relevant:\n{notes}\n\n"
                                    f"Question: {question}"},
    ], temperature=0.2)


def summary(month: str = None) -> dict:
    """Build the month's Elf Report: totals, naughty/nice list, CSV saved back to Box, and a spoken recap."""
    rows = list_receipts()
    month = month or time.strftime("%Y-%m")
    mine = [r for r in rows if (r["date"] or "").startswith(month)] or rows
    by_cat, by_cur = {}, {}
    for r in mine:
        key = (r["category"] or "Other", r["currency"] or "")
        by_cat[key] = round(by_cat.get(key, 0) + (r["total"] or 0), 2)
        by_cur[r["currency"] or ""] = round(by_cur.get(r["currency"] or "", 0) + (r["total"] or 0), 2)
    nice = [r for r in mine if r["business_likely"]]
    lines = ["date,merchant,category,total,currency,tax,payment,list"]
    for r in mine:
        tag = "nice (claimable)" if r["business_likely"] else "naughty"
        cells = [r["date"], r["merchant"], r["category"], r["total"], r["currency"], r["tax"], r["payment"], tag]
        lines.append(",".join('"' + str(c if c is not None else "").replace('"', "'") + '"' for c in cells))
    csv = ("\n".join(lines) + "\n").encode()
    name = f"Elf-Report-{month}.csv"
    box_id, box_error = None, None
    try:
        box_id = box_upload(name, csv, box_reports_folder())
    except Exception as e:
        box_error = str(e)[:200]
    facts = "; ".join(f"{c}: {t} {cur}" for (c, cur), t in sorted(by_cat.items(), key=lambda x: -x[1]))
    recap = chat([
        {"role": "system", "content": "You are Receipt Elf. In 2-3 short, festive spoken sentences, recap the month's "
                                       "spending from the facts given. Mention the biggest category and how many receipts "
                                       "are on the nice (claimable) list. Use only the numbers given."},
        {"role": "user", "content": f"Month {month}. {len(mine)} receipts. Totals by currency: {by_cur}. "
                                    f"By category: {facts}. Nice list: {len(nice)} receipts."},
    ], temperature=0.3)
    return {"month": month, "receipts": len(mine), "totals": by_cur,
            "by_category": [{"category": c, "currency": cur, "total": t} for (c, cur), t in by_cat.items()],
            "nice": len(nice), "naughty": len(mine) - len(nice), "csv_name": name,
            "box_file_id": box_id, "box_error": box_error, "recap": recap}


def speak(text: str) -> bytes:
    return call("deepgram", f"/v1/speak?model={VOICE}", method="POST", body={"text": text[:1900]}, raw=True)


def hear(audio: bytes, content_type: str = "audio/webm") -> str:
    res = call("deepgram", "/v1/listen?model=nova-3&smart_format=true", method="POST", body=audio,
               headers={"Content-Type": content_type})
    return res["results"]["channels"][0]["alternatives"][0]["transcript"]
