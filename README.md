# MeshSecretary

`meshsecretary` connects to a Meshtastic node over TCP, listens for text
messages, appends each one to a plain text log file, and sends an automatic
reply back to the sender.

The default configuration targets `meshtastic.local`.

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

- the Meshtastic host and port
- the message log filename
- the automatic reply text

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

Each received text message is appended to the configured log file as one line
with a timestamp, sender metadata, and the message body.

## Ubuntu Service Package

This repository includes a small Debian package builder that assembles a
`systemd` service and a `.deb` package without requiring `dpkg-buildpackage`.

Build the package:

```bash
uv sync
python3 packaging/ubuntu/build_deb.py
```

The builder vendors runtime dependencies from the local `.venv`, then writes a
package like `dist/meshsecretary_0.1.0_all.deb`.

Install it on Ubuntu:

```bash
sudo apt install ./dist/meshsecretary_0.1.0_all.deb
```

The package installs:

- `/usr/bin/meshsecretary`
- `/usr/lib/meshsecretary` with the application and vendored Python modules
- `/etc/meshsecretary/config.ini`
- `/lib/systemd/system/meshsecretary.service`

After installation, edit `/etc/meshsecretary/config.ini` if needed, then
enable the service:

```bash
sudo systemctl enable --now meshsecretary
```

Logs are written to `/var/log/meshsecretary/messages.log` by default, and the
service also logs to the system journal.
