# MeshSecretary

`meshsecretary` connects to a Meshtastic node over TCP or USB serial, listens
for text messages, stores non-command messages in SQLite, writes command
messages to a plain text log, and sends an automatic reply back to the sender.

The repository sample config defaults to TCP with `meshtastic.local`. The
packaged Ubuntu service config defaults to USB serial auto-discovery, which is
useful for ESP32-based Meshtastic nodes connected directly over USB.

## Setup

1. Use Python 3.8 or newer.
2. Create and activate a virtual environment.
3. Install the project:

```bash
pip install -e .
```

## Setup With uv

If you use `uv`, you can create the virtual environment and install the
project dependencies with:

```bash
uv sync --group dev
```

That will create `.venv` automatically if needed, install the local package
from this repository, and bring in the dev tools used by the test suite.

## Configuration

Edit [`config.ini`](/Users/iana/Development/meshsecretary/config.ini) to control:

- the Meshtastic transport: `tcp` or `serial`
- the Meshtastic host and port for TCP connections
- the serial device path for USB-connected radios, if you do not want auto-discovery
- the command log filename
- the SQLite database filename for non-command messages
- the automatic reply text
- command-triggered replies such as `*echo`, `*intro`, `*cmd`, and `*read`

Example TCP config:

```ini
[meshtastic]
transport = tcp
host = meshtastic.local
port = 4403
serial_port =
connect_timeout_seconds = 30
```

Example USB serial config for an ESP32-based node:

```ini
[meshtastic]
transport = serial
serial_port = /dev/ttyUSB0
connect_timeout_seconds = 30
```

If `transport = serial` and `serial_port` is blank, MeshSecretary asks the
Meshtastic client library to auto-discover a single attached device.

The sample config also includes a `[commands]` section where the command prefix
and each predefined command reply are stored.

## Run

```bash
meshsecretary
```

Or:

```bash
python -m meshsecretary
```

With `uv`:

```bash
uv run meshsecretary
```

Or:

```bash
uv run python -m meshsecretary
```

To use a different config file:

```bash
meshsecretary --config /path/to/config.ini
```

With `uv`:

```bash
uv run meshsecretary --config /path/to/config.ini
```

Each non-command text message is inserted into the configured SQLite database
with `sender_short`, `sender_full`, `text`, and `receive_time`. Messages that
match a configured command are written to the configured log file instead.

The `*read [password] <N>`, `*ls [password]`, and
`*cat [password] <filename> [N]` commands only work in a direct personal
message. After a password is accepted in a DM chat, the same sender can omit
it for later `read`, `ls`, and `cat` commands in that same DM thread until
the configured `password_session_seconds` timeout expires. When access is
granted, `*read` reads saved SQLite messages from newest to oldest, skips the
newest `N` rows, and returns as many of the remaining rows as fit in one
Meshtastic text packet. `*ls` returns the newline-separated list of non-hidden
files in `/var/lib/meshsecretary`. `*cat` returns file contents starting at
line `N` (default `1`) and stops at the Meshtastic payload limit. In public
channels MeshSecretary ignores these commands, logs them, and does not save
them to SQLite.

## Ubuntu Service Package

This repository includes a small Debian package builder that assembles a
`systemd` service and a `.deb` package without requiring `dpkg-buildpackage`.

Build the package:

```bash
uv sync --group dev
uv run python packaging/ubuntu/build_deb.py
```

The builder vendors runtime dependencies from the local `.venv`, then writes a
package like `dist/meshsecretary_0.1.0_amd64.deb`.

To build a Debian package for Ubuntu 20.04-style systems, target Python 3.8:

```bash
uv sync --group dev --python 3.8
uv run python packaging/ubuntu/build_deb.py --python 3.8
```

To build a Debian package that vendors Python 3.12 dependencies instead, pass
`--python 3.12`:

```bash
uv sync --group dev --python 3.12
uv run python packaging/ubuntu/build_deb.py --python 3.12
```

Install it on Ubuntu:

```bash
sudo apt install ./dist/meshsecretary_0.1.0_amd64.deb
```

GitHub Actions builds the Debian package automatically for pull requests and
pushes to `main`, and publishes the `amd64` `.deb` to a GitHub Release when
you push a tag like `v0.1.0`.

The package installs:

- `/usr/bin/meshsecretary`
- `/usr/lib/meshsecretary` with the application and vendored Python modules
- `/etc/meshsecretary/config.ini`
- `/lib/systemd/system/meshsecretary.service`

The packaged service runs as a hardened `DynamicUser` and is granted access to
USB serial radios through Ubuntu's `dialout` group.

During `.deb` installation, the `postinst` script generates a 128-bit `*read`
password, stores only a PBKDF2-SHA256 hash in `/etc/meshsecretary/config.ini`,
and prints the generated password once during install.

After installation, edit `/etc/meshsecretary/config.ini` if needed, then
enable the service:

```bash
sudo systemctl enable --now meshsecretary
```

For USB-connected ESP32 devices on Ubuntu, the packaged config already defaults
to `transport = serial` with auto-discovery. If you prefer a fixed device path,
set `serial_port` to something like `/dev/ttyUSB0` or `/dev/ttyACM0`.

Command logs are written to `/var/log/meshsecretary/messages.log` by default,
non-command messages are stored in `/var/log/meshsecretary/messages.db`, and
the service also logs to the system journal.

## Manual Read Password Generation

Generate a new 128-bit password:

```bash
uv run python - <<'PY'
import secrets
print(secrets.token_urlsafe(16))
PY
```

Generate a PBKDF2-SHA256 hash for that password:

```bash
uv run python - <<'PY'
import getpass
import hashlib
import secrets

password = getpass.getpass("Read password: ")
salt = secrets.token_bytes(16)
digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200000)
print(f"read_password_hash = pbkdf2_sha256$200000${salt.hex()}${digest.hex()}")
PY
```

Paste the resulting `read_password_hash = ...` line into the `[commands]`
section of `/etc/meshsecretary/config.ini`, then restart the service.
