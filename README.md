# Receipt Elf

A personal agent that lives on a [Fly.io Sprite](https://fly.io/sprites). Drop a photo of a receipt into a Box folder and the elf reads it, files it, remembers it, and answers your spending questions out loud.

Built for Fly.io Hack-mas 2026.

## How it works

| Step | Service | Sprites connector |
|---|---|---|
| Receipts arrive in the Box `Receipts` folder | Box | `box` |
| An open-weight vision model reads each receipt into JSON | Qwen3-VL via Otari | `custom_api` |
| Each receipt is stored as a searchable memory | Pinecone (integrated embeddings) | `pinecone` |
| You ask by voice; the elf transcribes and answers aloud | Deepgram (nova-3, Aura-2) | `deepgram` |

No API keys live on the Sprite. Every call goes through the Sprites gateway (`http://sprite.internal/v1/gateway/...`), which attaches the credential held by Fly.io.

## Run it on a Sprite

```bash
python3 server.py   # serves the UI and API on :8080 and checks Box every 60 s
```

Only the Python standard library is needed. Settings are environment variables: `ELF_BOX_FOLDER`, `ELF_VISION_MODEL`, `ELF_INDEX`, `ELF_VOICE`, `ELF_SYNC_SECONDS`.

## API

- `GET /api/receipts`: everything the elf has read
- `POST /api/sync`: check Box for new receipts now
- `POST /api/upload`: upload an image to Box (header `X-File-Name`) and read it
- `POST /api/ask` `{"question": "..."}`: answer as text and MP3
- `POST /api/voice`: audio in, spoken answer out
