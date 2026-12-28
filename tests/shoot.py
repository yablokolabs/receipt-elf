"""Drives the real page in headless Chromium on the Sprite: drop a receipt, ask by voice (a fake microphone plays q.wav), ask by text, make the report."""
import base64, json, time, sys
from playwright.sync_api import sync_playwright
OUT = "/home/sprite/shots"
log = []
def note(*a):
    s = " ".join(str(x) for x in a); print(s, flush=True); log.append([round(time.time() - T0, 2), s])
T0 = time.time()
with sync_playwright() as pw:
    b = pw.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                                 f"--use-file-for-fake-audio-capture={OUT}/q3.wav", "--autoplay-policy=no-user-gesture-required"])
    ctx = b.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=1.5,
                        record_video_dir=f"{OUT}/video", record_video_size={"width": 1280, "height": 720})
    ctx.grant_permissions(["microphone"])
    p = ctx.new_page()
    errors = []
    p.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    p.on("pageerror", lambda e: errors.append(str(e)))
    replies = {}
    def on_resp(r):
        for k in ("api/voice", "api/ask", "api/summary"):
            if r.url.endswith(k):
                try: replies[k] = r.json()
                except Exception as e: replies[k] = {"error": str(e)}
    p.on("response", on_resp)
    p.goto("http://localhost:8080/"); p.wait_for_selector("#rows .rc", timeout=20000); time.sleep(2.5)
    note("loaded", p.locator("#rows .rc").count(), "receipts"); p.screenshot(path=f"{OUT}/s1-home.png")
    # 1 feed the elf
    p.locator("#drop").scroll_into_view_if_needed(); time.sleep(1)
    p.set_input_files("#file", f"/home/sprite/receipt-elf/samples/{sys.argv[1]}")
    note("uploading"); time.sleep(1.2); p.screenshot(path=f"{OUT}/s2-uploading.png")
    p.wait_for_function("document.getElementById('st').textContent.includes('🎉')", timeout=120000)
    time.sleep(0.8); note("status", p.locator("#st").inner_text()); p.screenshot(path=f"{OUT}/s3-uploaded.png")
    p.locator("#rows").scroll_into_view_if_needed(); time.sleep(1.5); p.screenshot(path=f"{OUT}/s4-ledger.png")
    # 2 ask by voice
    p.locator("#mic").scroll_into_view_if_needed(); time.sleep(.8)
    p.click("#mic", force=True); time.sleep(1); note("recording", p.locator("#mic").inner_text()); p.screenshot(path=f"{OUT}/s5-recording.png")
    time.sleep(3.6); p.click("#mic", force=True); note("stopped")
    p.wait_for_function("document.getElementById('ans').textContent.includes('🗣️') || document.getElementById('ans').textContent.includes('⚠️')", timeout=120000)
    time.sleep(.8); note("voice answer", p.locator("#ans").inner_text()); p.screenshot(path=f"{OUT}/s6-voice.png")
    time.sleep(6)
    # 3 ask by text
    p.fill("#q", "How much did I spend on work things this month?"); time.sleep(.6)
    p.screenshot(path=f"{OUT}/s7-typing.png"); p.press("#q", "Enter")
    p.wait_for_function("!document.getElementById('ans').textContent.includes('tiny fingers') && document.getElementById('ans').textContent.length>5", timeout=120000)
    time.sleep(.8); note("text answer", p.locator("#ans").inner_text()); p.screenshot(path=f"{OUT}/s8-text.png")
    time.sleep(6)
    # 4 report
    p.locator("#rep").scroll_into_view_if_needed(); time.sleep(.8)
    p.click("text=Make my Elf Report"); time.sleep(1)
    p.wait_for_function("document.getElementById('rep').textContent.includes('Saved') || document.getElementById('rep').textContent.includes('⚠️')", timeout=120000)
    time.sleep(1.2); note("report", p.locator("#rep").inner_text()); p.screenshot(path=f"{OUT}/s9-report.png")
    p.screenshot(path=f"{OUT}/s10-full.png", full_page=True)
    time.sleep(5)
    note("console errors", errors)
    ctx.close(); b.close()
for k, v in replies.items():
    a = v.pop("audio_mp3_b64", None) if isinstance(v, dict) else None
    if a: open(f"{OUT}/{k.split('/')[1]}.mp3", "wb").write(base64.b64decode(a))
json.dump({"log": log, "replies": replies}, open(f"{OUT}/run.json", "w"), indent=1)
