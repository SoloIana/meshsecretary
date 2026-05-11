# MeshSecretary

`meshsecretary` connects to a Meshtastic node over TCP or USB serial, listens
for text messages, stores non-command messages in SQLite, writes command
messages to a plain text log, and sends an automatic reply back to the sender.

The repository sample config defaults to TCP with `meshtastic.local`. The
packaged Ubuntu service config defaults to USB serial auto-discovery, which is
useful for ESP32-based Meshtastic nodes connected directly over USB.

## Setup

1. Create and activate a virtual environment.
2. Install the project:

```bash
pip install -e .
```

## Setup With uv

If you use `uv`, you can create the virtual environment and install the
project dependencies with:

```bash
uv sync
```

That will create `.venv` automatically if needed and install the local package
from this repository.

## Configuration

Edit [`config.ini`](/Users/iana/Development/meshsecretary/config.ini) to control:

- the Meshtastic transport: `tcp` or `serial`
- the Meshtastic host and port for TCP connections
- the serial device path for USB-connected radios, if you do not want auto-discovery
- the command log filename
- the SQLite database filename for non-command messages
- the automatic reply text
- command-triggered replies such as `*echo`, `*intro`, and `*cmd`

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

## Ubuntu Service Package

This repository includes a small Debian package builder that assembles a
`systemd` service and a `.deb` package without requiring `dpkg-buildpackage`.

Build the package:

```bash
uv sync
python3 packaging/ubuntu/build_deb.py
```

The builder vendors runtime dependencies from the local `.venv`, then writes a
package like `dist/meshsecretary_0.1.0_amd64.deb`.

Install it on Ubuntu:

```bash
sudo apt install ./dist/meshsecretary_0.1.0_amd64.deb

GitHub Actions builds the Debian package automatically for pull requests and
pushes to `main`, and publishes the `amd64` `.deb` to a GitHub Release when
you push a tag like `v0.1.0`.
```

The package installs:

- `/usr/bin/meshsecretary`
- `/usr/lib/meshsecretary` with the application and vendored Python modules
- `/etc/meshsecretary/config.ini`
- `/lib/systemd/system/meshsecretary.service`

The packaged service runs as a hardened `DynamicUser` and is granted access to
USB serial radios through Ubuntu's `dialout` group.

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
