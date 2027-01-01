# botyaraenc

🔐 CLI encryption tool for files and text with LAN file transfer support, built with Python and Rich.

## Features

- 🔑 **Text encryption/decryption** — AES-256-CBC with PBKDF2 key derivation
- 📁 **File encryption/decryption** — any file, any size, with progress bars
- 🎭 **File masquerading** — disguise encrypted files as .mp3, .jpg, .pdf and other extensions
- 🌐 **LAN file transfer** — send and receive encrypted files over local network via Socket.IO
- 🎨 **7 color themes** — Arch Blue, Dracula, Solarized, Catppuccin Mocha/Latte, Nord, Gruvbox
- 🌍 **Bilingual interface** — English and Russian
- 📊 **Rich CLI** — progress bars, spinners, styled output, interactive prompts
- ⚙️ **TOML configuration** — all settings stored in a clean config file
- 🛡️ **Network security** — request queue, IP blacklist, spam protection, encrypted nicknames

## Requirements

- Python 3.8+
- Linux / macOS (Windows support is limited due to terminal raw input)

## Installation

```bash
git clone https://github.com/your-username/botyaraenc.git
cd botyaraenc
pip install -r requirements.txt
```

Or with make:

```bash
make install
```

## Usage

```bash
python main.py
```

Or with make:

```bash
make run
```

Debug mode (shows full tracebacks on errors):

```bash
BOTYARAENC_DEBUG=1 python main.py
```

Or:

```bash
make dev
```

## First run

On first launch, a setup wizard will guide you through the initial configuration:

1. **Language** — English or Russian
2. **Theme** — choose from 7 color themes with live preview
3. **SHA256 display** — always show, never show, or ask each time for encrypted file hashes
4. **Default password** — optionally set a password so you don't have to type it every time (defaults to `dimasbotyara` if skipped)
5. **Config directory** — XDG Config, script directory, home directory, or custom path
6. **Files directory** — where to save encrypted files by default
7. **Maximum file size** — limit for accepting files (default 5 GB, or unlimited)
8. **Network nickname** — your display name for LAN file transfers (sent encrypted)

A summary is shown before saving. You can accept or cancel.

## Themes

| Theme | Style |
|-------|-------|
| 🔵 Arch Blue | Blue theme inspired by Arch Linux pacman |
| 🧛 Dracula | Classic Dracula dark theme |
| ☀️ Solarized Dark | Ethan Schoonover's Solarized palette |
| 🌙 Catppuccin Mocha | Catppuccin dark variant |
| ☕ Catppuccin Latte | Catppuccin light variant |
| ❄️ Nord | Arctic, north-bluish color palette |
| 🟤 Gruvbox Dark | Retro groove color scheme |

All themes affect the entire interface: prompts, labels, progress bars, success/error/warning messages, key-value pairs, and more.

## Text encryption

Encrypt any text message with AES-256-CBC:

1. Select **Encrypt text message** from the main menu
2. Enter your text
3. Enter a password (or leave empty to use the default password)
4. The encrypted text is displayed and automatically copied to clipboard (if `xclip` is available)
5. Optionally view the SHA256 hash

To decrypt, select **Decrypt text message** and paste the encrypted string.

Encrypted text carries its own PBKDF2 iteration count, so it can be decrypted regardless of the current encryption settings on this machine. Strings encrypted by older versions (without the stored count) are decrypted with the configured iteration count.

## File encryption

Encrypt any file with a progress bar:

1. Select **Encrypt file** from the main menu
2. Enter the file path (with tab completion)
3. Choose whether to masquerade the file as a different extension
4. Enter a password (or leave empty for default)
5. The file is encrypted with a real-time progress bar
6. The output is saved to your configured files directory

### File masquerading

You can disguise encrypted files as other file types:

| Extension | Type |
|-----------|------|
| `.txt` | Text file |
| `.pdf` | PDF document |
| `.doc` | Word document |
| `.zip` | ZIP archive |
| `.mp3` | MP3 audio ⚠️ |
| `.mp4` | MP4 video ⚠️ |
| `.jpg` | JPEG image ⚠️ |
| `.png` | PNG image ⚠️ |
| `.gif` | GIF image ⚠️ |
| `.dat` | Data file |
| `.bin` | Binary file |

> ⚠️ Extensions marked with a warning may be compressed by messaging apps (Telegram, WhatsApp, etc.), which will corrupt the encrypted data. The app warns you about this before proceeding.

If masquerading is not selected, the default `.enc` extension is used.

## File decryption

1. Select **Decrypt file** from the main menu
2. A list of encrypted files in your files directory is shown (if any)
3. Enter the path to the encrypted file
4. Enter the password
5. The original file is restored with the original filename

## Encrypted file format

All encrypted files use a custom binary format with the `BENC` magic bytes:

```
Offset  Size     Description
------  -------  -----------
0x00    4 bytes  Magic bytes: "BENC"
0x04    2 bytes  Format version (currently 02 00)
0x06    4 bytes  PBKDF2 iterations (big-endian uint32)
0x0A    16 bytes Salt for PBKDF2 key derivation
0x1A    16 bytes IV (initialization vector) for AES-CBC
0x2A    8 bytes  Original file size (big-endian uint64)
0x32    2 bytes  Original filename length (big-endian uint16)
0x34    N bytes  Original filename (UTF-8 encoded)
0x34+N  ...      Encrypted file data (AES-256-CBC, 64KB chunks)
```

Legacy version 1 files (`01 00`) have no iterations field between the version and the salt; they remain readable using the configured iteration count. Because format v2 stores the iteration count in the header, files can be decrypted on any machine regardless of its current encryption settings. Decryption verifies the PKCS#7 padding and the expected plaintext size, so a wrong password or a truncated file is reported as an error instead of producing a garbage output file. Empty files are supported too.

The app can detect encrypted files by checking for the `BENC` magic bytes, regardless of the file extension. This means masqueraded files are still recognized as encrypted.

## LAN file transfer

Transfer encrypted files to other botyaraenc users on the same local network.

### Sending a file

1. Select **Network file transfer** → **Send file**
2. Enter the file path
3. Choose whether to encrypt before sending (if the file isn't already encrypted)
4. Choose whether to show your nickname to the recipient
5. Enter the recipient's IP address
6. The file is sent with a real-time progress bar

### Receiving files

1. Select **Network file transfer** → **Receive file**
2. Your local IP address is displayed — share it with the sender
3. Wait for incoming requests
4. When a request arrives, you see:
   - Sender's IP address
   - Sender's nickname (decrypted)
   - File name
   - File size
   - Timestamp (with seconds)
5. Choose to **Accept**, **Reject**, or **Reject + Blacklist**

### Request queue

If multiple transfer requests arrive while you're handling one, they are queued and processed in order.

### Spam protection

If the same IP address sends more than 2 requests within 5 minutes, the third request is rejected and the IP is automatically blacklisted permanently. Blacklisted IPs are rejected immediately on every incoming transfer request.

### Blacklist

When rejecting a transfer, you can add the sender to a blacklist with a custom duration:

| Option | Duration |
|--------|----------|
| 5 minutes | Short block |
| 30 minutes | Medium block |
| 1 hour | Standard block |
| 24 hours | Day block |
| Permanent | Forever |
| Custom | Any duration (e.g., `10s`, `5m`, `2h`, `1d`) |

Duration format supports both English and Russian suffixes:

| Unit | English | Russian |
|------|---------|---------|
| Seconds | `s` | `с` |
| Minutes | `m` | `м` |
| Hours | `h` | `ч` |
| Days | `d` | `д` |

Blacklisted senders receive a generic "you have been blacklisted" message without knowing the duration.

The blacklist is managed from the Settings menu, where you can view all entries, remove individual IPs, or clear the entire list.

### Nickname encryption

Network nicknames are encrypted using the fixed key `enc_nickname_botyaraenc` before transmission. This means nicknames are not visible in plain text during transfer, but any botyaraenc user can decrypt them. This is intentional — it prevents casual snooping while keeping things simple.

### Connection handling

The network module supports:

- Automatic reconnection (up to 5 attempts)
- The sender waits for an explicit acceptance from the recipient before sending any chunks, and waits for the recipient's completion confirmation afterwards
- Graceful disconnection handling
- Transfer cancellation (both sender and receiver side)
- Auto-cleanup of partial files on cancellation or error
- Keepalive pings (25 second interval, 60 second timeout)

## Settings

All settings can be changed after setup from the **Settings** menu:

- **Change language** — switch between English and Russian
- **Change theme** — switch theme with live preview
- **SHA256 display** — always, never, or ask
- **Default password** — set a new password or reset to default (`dimasbotyara`)
- **Files directory** — change where encrypted files are saved
- **Maximum file size** — change the file size limit
- **Network nickname** — change your display name for transfers
- **Blacklist** — view, remove entries, or clear the entire blacklist
- **Reset settings** — delete config and restart setup on next launch

## Configuration file

Settings are stored in TOML format. Example `config.toml`:

```toml
language = "en"
theme = "arch_blue"
date_format = "human"
editor = "nano"
first_run = false

[encryption]
strength = "standard"
iterations = 100000
show_sha256 = "ask"

[paths]
config_dir = "/home/user/.config/botyaraenc"
files_dir = "/home/user/Documents/botyaraenc"

[network]
nickname = "botyara"
max_file_size = 5368709120

[network.blacklist]
```

The default password is stored separately in a `.default_password` file in the config directory for security. It is not included in the TOML config.

The PBKDF2 iteration count used for new encryptions comes from `encryption.iterations` if set, otherwise from `encryption.strength` (`standard` = 100k, `strong` = 500k, `maximum` = 1M), otherwise 100k. Already-encrypted files and texts carry their own iteration count, so changing this setting never breaks decryption of existing data.

If you chose a custom config directory during setup, point the `BOTYARAENC_CONFIG` environment variable at the config file (or its directory) so the app can find it on the next launch:

```bash
BOTYARAENC_CONFIG=/path/to/config.toml python main.py
```

## Project structure

```
botyaraenc/
├── main.py                 Entry point, dependency check, startup logic
├── requirements.txt        Python dependencies
├── Makefile                Convenience commands
├── README.md               This file
├── .gitignore              Git ignore rules
├── config/
│   ├── __init__.py         Config module init
│   ├── themes.py           7 color themes (Rich Theme objects)
│   ├── languages.py        EN/RU translation strings
│   └── settings.py         TOML config management, blacklist, passwords
├── core/
│   ├── __init__.py         Core module init
│   ├── crypto.py           AES-256-CBC encryption, PBKDF2, SHA256
│   ├── file_handler.py     File operations, masquerading, validation
│   └── network.py          Socket.IO file transfer, queue, blacklist
├── ui/
│   ├── __init__.py         Global Rich console setup
│   ├── setup.py            First-run setup wizard (11 steps)
│   ├── menu.py             Main menu, all operations, settings menu
│   └── prompts.py          Interactive prompts, progress bars, tables
├── utils/
│   ├── __init__.py         Utils module init
│   └── helpers.py          Path utils, IP validation, size formatting
└── tests/                  Unit/integration tests (python -m unittest discover -s tests)
```

## Dependencies

| Package | Purpose |
|---------|---------|
| [Rich](https://github.com/Textualize/rich) | Beautiful terminal output, progress bars, themes |
| [Questionary](https://github.com/tmbo/questionary) | Interactive prompts with arrow key navigation |
| [toml](https://github.com/uiri/toml) | TOML config file parsing |
| [cryptography](https://github.com/pyca/cryptography) | AES-256-CBC encryption, PBKDF2 key derivation |
| [python-socketio](https://github.com/miguelgrinberg/python-socketio) | Async Socket.IO for LAN file transfer |
| [aiohttp](https://github.com/aio-libs/aiohttp) | Async HTTP server for Socket.IO |

## Make commands

| Command | Description |
|---------|-------------|
| `make install` | Install Python dependencies |
| `make run` | Run the application |
| `make dev` | Run in debug mode (full tracebacks) |
| `make clean` | Remove `__pycache__`, `.pyc`, `.tmp` files |
| `make reset` | Delete config and password files |
| `make help` | Show available commands |

## Notes

- The terminal is fully cleared between menu screens to keep the interface clean. Errors and setup screens are not cleared, so you can read them.
- The Y/N confirmation prompts work without pressing Enter — just press the key. If a Russian keyboard layout is detected, the app will ask you to switch to English.
- The default password `dimasbotyara` is used when no custom password is set and no password is entered during encryption/decryption.
- Encrypted files are detected by their `BENC` magic bytes, not by extension. This means a file masqueraded as `.jpg` will still be recognized as encrypted by the app.
- The network transfer server listens on all interfaces (`0.0.0.0`) on port `5000` by default.

## License
MIT
