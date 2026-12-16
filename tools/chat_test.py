"""Talks to the server by text, so you can test tools and replies without a board.
Run on the server host:
  docker exec -i -w /opt/xiaozhi-esp32-server xiaozhi-esp32-server python - "What day is it?" < chat_test.py
"""
import asyncio, json, sys, time, urllib.request, websockets

DEVICE = "02:00:00:00:00:01"  # a made-up device; its memory folder is data/memory/02-00-00-00-00-01


def token():
    body = json.dumps({"application": {"version": "2.6.0"}, "board": {"type": "test"}}).encode()
    request = urllib.request.Request("http://127.0.0.1:8003/xiaozhi/ota/", body,
                                     {"Device-Id": DEVICE, "Client-Id": "test", "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(request, timeout=10))["websocket"]["token"]


async def main(lines):
    headers = {"Authorization": "Bearer " + token(), "Device-Id": DEVICE, "Client-Id": "test", "Protocol-Version": "1"}
    name = "additional_headers" if int(websockets.__version__.split(".")[0]) >= 14 else "extra_headers"
    async with websockets.connect("ws://127.0.0.1:8000/xiaozhi/v1/", **{name: headers}) as ws:
        await ws.send(json.dumps({"type": "hello", "version": 1, "transport": "websocket",
                                  "audio_params": {"format": "opus", "sample_rate": 16000, "channels": 1, "frame_duration": 60}}))
        await ws.recv()
        await asyncio.sleep(2)
        for text in lines:
            print(">>", text)
            start, first = time.time(), None
            await ws.send(json.dumps({"type": "listen", "state": "detect", "text": text}))
            while True:
                message = await asyncio.wait_for(ws.recv(), 60)
                if isinstance(message, bytes):
                    first = first or time.time() - start
                    continue
                data = json.loads(message)
                if data.get("type") == "tts" and data.get("state") == "sentence_start":
                    print("  ", data.get("text"))
                if data.get("type") == "tts" and data.get("state") == "stop":
                    break
            print(f"   (first audio after {first:.2f}s)" if first else "   (no audio: check the voice service)")


asyncio.run(main(sys.argv[1:] or ["What day is it?"]))
