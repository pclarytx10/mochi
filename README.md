# Mochi: a self-hosted voice assistant on ESP32-S3 boards

Say **"Hey Mochi"** to a small e-paper speaker and it answers using a language model on your own
hardware. It is built on [xiaozhi-esp32](https://github.com/78/xiaozhi-esp32) (firmware) and
[xiaozhi-esp32-server](https://github.com/xinnan-tech/xiaozhi-esp32-server) (server). This repo holds
only our additions and patches; it does not include their code base.

## What it adds

- **English throughout:** replaces the Chinese prompt, tools and messages that reach the model or voice.
- **Tools:** US weather, news, web search, Wikipedia, date and time, and a morning briefing.
- **Memory per device:** a profile and notes the model keeps itself, plus a short profile interview.
- **Timers and reminders** that ring on the device, and reminders for a day or date.
- **Your calendar**, read-only, from a Google (or other iCal) address: ask what is on, and see it on the 4.2" screen.
- **Faster, cleaner speech:** splits replies at English full stops and keeps the spaces in streamed text.
- **A cat on the screen** that sleeps when idle and reacts to the conversation.

- **Setup at flash time:** Wi-Fi networks and a per-device access key, for use behind a reverse proxy.

![The six cat faces](firmware/mascot/preview.png)

### Alternative artwork

The cat is the default. Three other sets are included: a girl with pigtails, a puppy and a sci-fi boy.
To use one, run `python3 make_images.py girl`, `puppy` or `boy` when you build the firmware
([setup guide](AGENTS.md)).

![The girl set](firmware/mascot/preview-girl.png)

![The puppy set](firmware/mascot/preview-puppy.png)

![The sci-fi boy set](firmware/mascot/preview-boy.png)

New to Mochi? Start with the [quick start guide](docs/quick-start.md).

## The 4.2" screen board

Mochi also runs on the Waveshare **ESP32-S3-RLCD-4.2**, a 400 x 300 black and white reflective screen.
On it:

- **You can talk over her** (echo cancellation).
- **An idle screen** shows the date and time, outside weather, running timers, today's and tomorrow's events and reminders, and a
  sleeping cat. A reminder with a clock time chimes.
- She has her own, larger artwork, with chat text beside it.

It has no backlight and no touch.

![The six cat faces for the 4.2 inch screen](firmware/rlcd/preview.png)

## How it fits together

```mermaid
flowchart LR
    device["E-paper board<br/>wake word, timers, screen"]
    proxy["Reverse proxy (optional)<br/>TLS and device key check"]
    subgraph home["Your server"]
        server["Voice server<br/>speech-to-text, tools, memory"]
        search["Web search"]
        tts["Text-to-speech<br/>CPU or GPU"]
    end
    llm["Your language model"]
    web["Weather, news and Wikipedia"]

    device <--> proxy <--> server
    server <--> llm
    server <--> tts
    server <--> search
    server <--> web
```

On a home network the board can connect to the server directly, without the proxy.

## What you need

| | |
|---|---|
| Board | Waveshare ESP32-S3-ePaper-1.54 **V2** (8 MB flash, 8 MB PSRAM) or ESP32-S3-RLCD-4.2 (16 MB, 8 MB) |
| Server | A Linux machine with Docker |
| Model | An OpenAI-compatible endpoint with tool calling |
| Versions | Firmware **v2.6.0**; server image pinned by digest in `server/docker-compose.yml` |

Speech-to-text (FunASR SenseVoice) runs on the CPU. Text-to-speech (Kokoro) runs on the CPU, or on an
AMD GPU with the files in `voice/`.

## Setting it up

Follow [AGENTS.md](AGENTS.md). It is written so you can hand it to an AI coding agent, and it reads
fine for people too.

## Layout

| Path | What it is |
|---|---|
| `server/` | Compose file, example config, tools, memory provider, patch script |
| `firmware/` | Patch for v2.6.0, new source files, build settings, flash script, mascot scripts; `firmware/rlcd/` for the 4.2" board |
| `network/` | Optional public route (Caddy) and firewall rules |
| `voice/` | Optional GPU voice service |
| `docs/` | Quick start guide for people using a Mochi |
| `tools/` | Set a device's city, view or erase its memory, chat with the server by text |

## Limits

- English only, and weather is US only.
- No over-the-air updates: the English wake-word model takes the space. Reflash over USB.
- The upstream server says it has not passed a security review. Do not expose its ports to the internet.
- The flash is not encrypted: anyone holding a device can read its Wi-Fi password and key.
- Memory is shared by everyone who uses a device, and saved facts appear in the server log.
- These files were cleaned up from a working setup. The firmware was rebuilt from them; the setup steps
  as a whole have not been run on a fresh machine.
- Not yet confirmed on real hardware: timers ringing, volume by voice, adding a reminder by voice and
  its chime.
- Anyone who can reach ports 8000 or 8003 and knows a device's MAC address can read its reminders,
  calendar and weather city. Block those ports for everything but your reverse proxy.
- The calendar is read-only, and its events do not chime.

## License

MIT, see [LICENSE](LICENSE). Upstream credits are in [NOTICE.md](NOTICE.md).
