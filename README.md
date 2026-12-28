# Receipt Elf

**A personal agent on a [Fly.io Sprite](https://sprites.dev) for the receipts piling up in your pocket. Drop in a photo
and the Elf reads it, files it in Box, remembers it, and answers your spending questions out loud. At the end of the
month it writes a report back to Box, with a "nice list" of likely work expenses ready to claim.**

There is not one API key on the machine. Every outside call goes through the Sprites connector gateway, which signs it
with credentials that stay in the Fly.io dashboard.

Built for Fly.io Hack-mas, December 2026.

![Receipts land in a Box folder. A loop on the Sprite reads each one with Qwen3-VL through Otari, keeps it in SQLite and
Pinecone, answers questions out loud with Deepgram, and writes a monthly report back to Box.](docs/architecture.png)

## What it does

- **Feed the Elf.** Drag a receipt onto the page, or drop a phone photo straight into the Box `Receipts` folder. A loop on
  the Sprite checks the folder every minute and reads anything new.
- **It reads every line.** An open-weight vision model, Qwen3-VL, turns the image into the shop, date, items, tax,
  category, payment method and whether it looks like a work expense. Amounts are copied as printed and parsed by the
  Elf, so `$1,497.03` is never read as a dollar and a half. Amounts are in US dollars unless a receipt prints another currency.
- **It remembers.** Each receipt is kept in SQLite and in a Pinecone index with integrated embeddings, so "what did I
  spend on the train to San Jose?" finds it by meaning.
- **Ask out loud.** Tap the microphone. Deepgram turns your question into text, the Elf answers from its ledger and its
  memory, and Deepgram speaks the answer. Totals are worked out by the Elf from the ledger, not by the model.
- **The Elf Report.** One tap writes `Elf-Report-YYYY-MM.csv` into `Box › Receipts › Elf Reports` (a new version if it
  is already there), with totals by category, the nice list and the naughty list, and reads you a short recap.

## The connectors

| Job | Service | Sprites connector |
|---|---|---|
| The inbox and the reports | Box | `box` |
| Reading receipts | Qwen3-VL (`alibaba/qwen3-vl-30b-a3b-instruct`) via Otari | `custom_api` |
| Memory | Pinecone, `llama-text-embed-v2` integrated embeddings | `pinecone` |
| Ears and voice | Deepgram nova-3 and Aura-2 | `deepgram` |

Inside a Sprite each one is reached at `http://sprite.internal/v1/gateway/<provider>/<connection>/<path>`, with no auth
header; `receipt_elf/gateway.py` finds the connections by name.

## Run it on a Sprite

1. Create a Sprite and add the four connectors above in the Fly.io dashboard (Sprites › Connectors).
2. Copy this repository onto the Sprite and start it:

   ```bash
   python3 server.py   # the page and the API on :8080; checks Box every 60 s
   ```

Only the Python standard library is needed. Settings are environment variables: `ELF_BOX_FOLDER` (default `Receipts`),
`ELF_VISION_MODEL`, `ELF_CHAT_MODEL`, `ELF_INDEX` (default `receipts`), `ELF_VOICE` (default `aura-2-thalia-en`),
`ELF_SYNC_SECONDS` and `PORT`.

## API

- `GET /api/receipts`: everything the Elf has read
- `POST /api/sync`: check Box for new receipts now
- `POST /api/upload`: put an image in Box (header `X-File-Name`) and read it
- `POST /api/ask` `{"question": "..."}`: the answer as text and MP3
- `POST /api/voice`: audio in, spoken answer out
- `POST /api/summary` `{"month": "YYYY-MM"}`: the Elf Report, saved to Box, with a spoken recap

## How it was tested

`tests/shoot.py` drives the real page in headless Chromium on the Sprite: it drops in a receipt, presses the microphone
button with a fake microphone that plays a recorded question, types a second question and makes the report. In the last
run every step answered, the report landed in Box and the page logged no errors. The receipts in `samples/` are made up
for the demo.

---

Yabloko Labs
