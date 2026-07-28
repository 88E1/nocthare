<p align="center">
  <img src="https://github.com/user-attachments/assets/c645d248-d472-4bb7-90fc-2c90648a81e0" alt="Nocthare" width="96" />
</p>

<h1 align="center">Nocthare</h1>

<p align="center">
  <strong>The next-gen Linux terminal.</strong><br/>
  Natural language in. The right command out. Everything local.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-linux-orange?style=flat-square" alt="Platform: Linux" />
  <img src="https://img.shields.io/badge/python-3.10%2B-blue?style=flat-square" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/inference-local-success?style=flat-square" alt="Local inference" />
  <img src="https://img.shields.io/badge/PRs-welcome-brightgreen?style=flat-square" alt="PRs welcome" />
</p>

<p align="center">
  <img src="https://github.com/user-attachments/assets/fa022c0f-2358-4b6b-afb8-46716fc05265" alt="Nocthare terminal demo" width="100%" />
</p>

---

## Overview

Nocthare is an AI-powered terminal assistant built natively for Linux. It translates plain English into precise, distro-aware shell commands, explains every step before anything runs, and executes tasks directly on your machine, with inference that stays local, private, and secure.

No more copying commands you don't understand from old forum threads. Nocthare reads your system, writes the exact command, and teaches you why it works.

## Features

**Natural language interface** &nbsp;·&nbsp; Describe the task; Nocthare generates the exact command for your distribution (Arch, Ubuntu, Debian, Fedora, and more).

**System-aware context** &nbsp;·&nbsp; Suggestions are informed by your actual environment: package manager, installed packages, running processes, filesystem, and dependencies.

**Review-before-run workflow** &nbsp;·&nbsp; Every command ships with a plain-English breakdown and a safety check. Nothing executes until you approve it &nbsp;·&nbsp; `[E]xecute, [M]odify, [D]escribe, [V]isualize, [A]bort`.

**Voice mode** &nbsp;·&nbsp; Explain what you need out loud. Nocthare listens, transcribes, and generates the command.

**Local inference** &nbsp;·&nbsp; Powered by an on-device model (`ollama`) and/or cloud model vendors (`Anthropic, OpenAI, Google`). Your prompts and system context never leave your machine unless you opt into cloud execution.

**Built to teach** &nbsp;·&nbsp; Each suggestion doubles as a micro-lesson, so you get more capable with every command.

## Installation

#### Requirements

| | Minimum |
|---|---|
| OS | Linux (any modern distribution, or WSL2) |
| Python | 3.10 or later |
| Memory | 8 GB RAM recommended for local inference |

#### Install from PyPI

```
pip install nocthare
```

## Usage

Launch the interactive session:

```
noct
```

Ask for what you want in plain English. Example session:

```
Entering BABBLE mode, press Ctrl+C to exit.

noct> How do I manage the package cache automatically?

Generated command:
  sudo pacman -S pacman-contrib && sudo systemctl enable --now paccache.timer

Explanation:
  pacman -S pacman-contrib                installs paccache plus the systemd units
  systemctl enable --now paccache.timer   enable at boot and start immediately
  paccache.timer                          runs cleanup on a schedule (weekly by default)

Safety check:
  ✓ system modification — requires sudo approval

[E]xecute, [M]odify, [D]escribe, [V]isualize, [A]bort:
```

Review, then choose an action:

| Key | Action |
|:---:|---|
| `E` | Execute the command |
| `M` | Modify it before running |
| `D` | Describe each part in more detail |
| `V` | Visualize what will change |
| `A` | Abort |

Show help and available flags (including voice mode):

```
noct --help
```

Voice mode:

```
noct -v
```

## How it works

1. **Input** &nbsp;·&nbsp; You describe the task in natural language. Nocthare parses it and detects your environment.
2. **Review** &nbsp;·&nbsp; It generates the exact command with a line-by-line explanation and a safety classification.
3. **Execute** &nbsp;·&nbsp; On approval, it runs the command and reports the outcome, prompting only where the underlying tool would (e.g. `[Y/n]`).

## Security & privacy

- **Local by default.** Model inference and command generation run on-device. No telemetry, no prompt logging.
- **Human in the loop.** Privileged operations (`sudo`, package installs, system modification) always require explicit approval.
- **Full transparency.** The complete command is displayed and explained before execution, Nocthare never runs anything you haven't seen.

## Contributing

Contributions are welcome &nbsp;·&nbsp; bug reports, feature requests, and pull requests. 

1. Fork the [repository](https://github.com/88E1/nocthare)
2. Create a feature branch:

```
git checkout -b feature/amazing-feature
```

3. Commit your changes and open a pull request

