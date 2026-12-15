"""Terminal styling for the installers, in the spirit of the Proxmox VE helper scripts."""

import os
import sys

BANNER = r"""
    ___         __   __    _                    __
   /   |  _____/ /__/ /_  (_)___ ___  ___  ____/ /__  _____
  / /| | / ___/ //_/ __ \/ / __ `__ \/ _ \/ __  / _ \/ ___/
 / ___ |/ /  / ,< / / / / / / / / / /  __/ /_/ /  __(__  )
/_/  |_/_/  /_/|_/_/ /_/_/_/ /_/ /_/\___/\__,_/\___/____/
"""

# Windows Terminal understands ANSI colours; the legacy console does not.
COLOR = (sys.stdout.isatty() and "NO_COLOR" not in os.environ
         and (sys.platform != "win32" or "WT_SESSION" in os.environ))


def _encodable(text):
    try:
        text.encode(sys.stdout.encoding or "ascii")
        return True
    except (UnicodeEncodeError, LookupError):
        return False


EMOJI = _encodable("✔️🦖")


def paint(text, code):
    return f"\033[{code}m{text}\033[0m" if COLOR else text


def icon(emoji, fallback):
    return emoji if EMOJI else fallback


def banner(subtitle):
    print(paint(BANNER.rstrip("\n"), "1;33"))
    print(paint(f"  {subtitle}", "1;36") + "\n", flush=True)


def setting(emoji, label, value):
    print(f"  {icon(emoji, '-')}  {paint(label + ':', '1;34')} {paint(value, '4;1;32')}")


def heading(emoji, text):
    print(f"\n  {icon(emoji, '>>')}  {paint(text, '1;36')}", flush=True)


def info(text):
    print(f"  {icon('⏳', '..')}  {paint(text, '33')}", flush=True)


def ok(text):
    print(f"  {icon('✔️', '[OK]')}  {paint(text, '32')}", flush=True)


def warn(text):
    print(f"  {icon('⚠️', '[!]')}  {paint(text, '33')}", flush=True)
