# Setup guide for AI agents (and people)

You are helping someone build the Mochi voice assistant. Work through the steps in order and run the
check at the end of each before moving on.

## Rules

- **Secrets:** never print, commit or paste Wi-Fi passwords, API keys, device keys or `auth_key`.
  Have the user type passwords themselves (`flash-device.sh` prompts for them). `private/` and
  `data/.config.yaml` stay out of git.
- **Ask first** before flashing a board, changing a firewall, editing a reverse proxy, or anything else
  outside this folder. Back up what you are about to change.
- **Never expose ports 8000 or 8003 to the internet.** The server hands a connection token to any device
  that asks its setup address, so reaching the port is enough to use it.
- Report what you actually checked. Some things can only be confirmed by the user at the device.

## 0. Ask the user

1. Which board? The Waveshare ESP32-S3-ePaper-1.54 **V2** or the ESP32-S3-RLCD-4.2.
2. Where will the server run, and how do you reach it (local, SSH, a VM or container)?
3. LLM endpoint URL, model name and API key. It must support tool calling.
4. Home network only, or reachable from elsewhere? (step 4)
5. Time zone.
6. CPU voice, or an AMD GPU?

## 1. Back up the board

With the board on USB, using [esptool](https://github.com/espressif/esptool):

```bash
mkdir -p private
esptool --port PORT --no-stub read-flash 0x0 0x800000 private/factory-backup.bin
```

This board needed `--no-stub`. **Check:** the file is 8388608 bytes. The RLCD board has 16 MB: use `0x1000000` and expect 16777216 bytes.

## 2. Server

On the server host, copy `server/` to `/opt/xiaozhi`, then from there:

```bash
mkdir -p data models/SenseVoiceSmall patches
curl -L -o models/SenseVoiceSmall/model.pt https://modelscope.cn/models/iic/SenseVoiceSmall/resolve/master/model.pt
cp config.example.yaml data/.config.yaml && chmod 600 data/.config.yaml
cp searxng/settings.yml.example searxng/settings.yml
```

The model download is the source the upstream project documents. Then:

- Fill in `data/.config.yaml`: every `CHANGE_ME`, `LLM_HOST`, `LLM_PORT`, the `websocket` address the device will use,
  and `timezone_offset`. Generate `auth_key` and the searxng `secret_key` with `openssl rand -hex 32`.
- Set the time zone in a `.env` file next to the compose file: `TZ=Europe/London` style.
- Create the patched copies of the server files. Do this again whenever you change the image:

```bash
docker run --rm -i -v "$PWD/patches:/tmp/patches" -w /opt/xiaozhi-esp32-server --entrypoint python \
  ghcr.io/xinnan-tech/xiaozhi-esp32-server@sha256:71fdfb77a382260dba52ef854618dfe2f96aa76e973e14c8bcf64bfc40c02539 - < patch_server.py
docker compose up -d
```

`patch_server.py` stops with an error if a line it expects is missing. Do not work around that by
skipping the edit; find the new form of the line. One edit gives every connection its own memory object:
without it, devices can see each other's memory.

**Check:** `docker compose logs xiaozhi` shows no traceback, and this prints an answer and a
"first audio" time (`tools/chat_test.py` from this repo):

```bash
docker exec -i -w /opt/xiaozhi-esp32-server xiaozhi-esp32-server python - "What day is it?" "Set up my profile." < chat_test.py
```

It uses a made-up device. Delete `data/memory/02-00-00-00-00-01` afterwards.

## 3. Voice

The compose file starts Kokoro on the CPU (expect roughly 1 to 2 s for a new sentence).

**Optional AMD GPU** (well under 1 s): unpack `ghcr.io/remsky/kokoro-fastapi-rocm:v0.3.0` to
`/opt/kokoro-rocm` (about 16 GB; `docker create` then `docker export`), fetch the model with the image's
`download_model.py --output api/src/models/v1_0`, copy `voice/sitecustomize.py` to
`/opt/kokoro-rocm/app/tune/`, install `voice/kokoro-tts.service` with its placeholders filled in, point
the TTS `url` in the config at it, and remove the `kokoro` service from the compose file. It runs directly on the host,
because GPU access from inside a container can fail.

**Check:** `chat_test.py` still reports a first-audio time.

## 4. Choose how devices reach the server

**Home network only:** use `http://SERVER_IP:8003/xiaozhi/ota/` in the firmware and
`ws://SERVER_IP:8000/xiaozhi/v1/` in the config. Traffic is unencrypted; keep the network trusted.

**From anywhere:** put a reverse proxy with TLS in front that only passes requests carrying a known
device key. `network/publish-route.sh` writes that block into a Caddyfile on a VPS, from
`private/device-keys.tsv`. The VPS needs a private path to the server (for example a VPN). Run it after
step 5, and again after adding or removing a device.

```bash
MOCHI_DOMAIN=voice.example.com MOCHI_UPSTREAM=http://SERVER_PRIVATE_NAME MOCHI_VPS=my-vps network/publish-route.sh
```

**Check:** `curl -i https://YOUR_DOMAIN/xiaozhi/ota/` without a key returns 404.

Optional: `network/isolation.nft` keeps a server VM or container off the rest of your home network.

## 5. Firmware

```bash
git clone --depth 1 --branch v2.6.0 https://github.com/78/xiaozhi-esp32 xz
cd xz
git apply ../firmware/mochi-v2.6.0.patch
cp -R ../firmware/files/. .
cd ../firmware/mascot
python3 make_images.py            # needs Pillow; add "girl", "puppy" or "boy" for another set
cp cat_images.h ../../xz/main/boards/waveshare/esp32-s3-epaper-1.54/
python3 patch_cat.py ../../xz
cd ../..
```

The cats in `firmware/mascot/art/` are the default. Alternative sets are in
`firmware/mascot/art-girl/`, `art-puppy/` and `art-boy/`; use one with
`python3 make_images.py girl`, `puppy` or `boy`. The set is compiled into
the firmware, so changing it means building and flashing again. To use your own pictures,
replace the six in either folder and adjust that set's crops in `make_images.py`.

Edit `CONFIG_OTA_URL` in `xz/mochi.defaults` to your server, then build:

```bash
docker run --rm -v "$PWD/xz:/project" -w /project espressif/idf:release-v6.1 bash -c \
  'export SDKCONFIG_DEFAULTS="sdkconfig.defaults;sdkconfig.defaults.esp32s3;mochi.defaults"; idf.py set-target esp32s3 && idf.py build'
```

After changing `mochi.defaults`, delete `xz/sdkconfig` and build again. The wake word is set there too.

Flash from the computer the board is plugged into:

```bash
BUILD=xz/build firmware/flash-device.sh living-room --no-default
```

It makes the device's key, asks for Wi-Fi networks (2.4 GHz only) and records the device in
`private/device-keys.tsv`. Without `--no-default` it also adds networks listed in
`private/wifi-default.txt` (name, a tab, password on each line).

**Check:** the user says "Hey Mochi", asks something and hears a reply. Also have them try a
30-second timer and the BOOT button.

### The RLCD board instead

Clone, apply the patch and copy `firmware/files` as above. Then, in place of the mascot steps:

```bash
cd firmware/rlcd
python3 make_images.py            # needs Pillow
python3 patch_rlcd.py ../../xz
cd ../..
```

Edit `CONFIG_OTA_URL` in `xz/mochi-rlcd.defaults`, and build with that file in place of `mochi.defaults`
in the command above. Flash with `firmware/flash-device.sh`, as above. Use a fresh source folder for
each board.

**Check:** the user can talk over a long reply, and after "Goodbye" the idle screen shows the time. Set
the device's city (step 6) for the weather to appear.

### Calendar (optional)

Ask which devices may show it: everyone near them can see and hear it. Suggest a separate family
calendar. In Google Calendar the address is under Settings, the calendar, Integrate calendar, **Secret
address in iCal format** (a Workspace administrator may have hidden it). It works like a password, so the
user saves it on the server host themselves, in the `server/` folder:

```bash
printf 'Secret address: '; read -rs u; echo; (umask 077; printf '%s\n' "$u" > data/calendar.url); unset u
```

Then put the MAC address of each device that may see it, one per line, in `server/data/calendar.devices`
(they are in `private/device-keys.tsv`), and restart the server container. On an existing install, first
rerun `patch_server.py`, add `calendar` to the functions in `data/.config.yaml` and run
`docker compose up -d`.

**Check:** add a test event, then ask that device "What am I doing this week?"

## 6. Per device

```bash
export MOCHI_SSH=server-host          # add MOCHI_IN="..." if the server is inside a VM or container
tools/set-location.sh living-room "Denver, CO"
tools/memory.sh living-room           # add "clear" to erase
```

## Troubleshooting

| Symptom | Check |
|---|---|
| "Error connecting" | Server up? Address right in the firmware and config? Device key published? |
| "Sorry, I can't answer right now" | LLM address, model name and key; see the server log |
| Tools are never called | The model or endpoint does not support tool calling |
| Speaks Chinese | The patches or prompt are not mounted; see the server log |
| Every restart breaks devices | `server.auth_key` is empty |
| New sentences take seconds on AMD | `sitecustomize.py` is not being loaded |
| No Wi-Fi it knows | Restart the board; after about a minute it opens a `Xiaozhi-xxxx` hotspot |

## Extending

- **Server tool:** add a file in `server/plugins/` (copy the shape of `local_search.py`), mount it in the
  compose file, add its name to `functions:` in the config, restart. No reflash.
- **Device tool** (runs on the board): see `firmware/files/.../device_timers.h`. Needs a rebuild and reflash.
