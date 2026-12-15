import sys

USAGE = "usage: python3 -m arkhimedes (server|agent) CONFIG.json"

if len(sys.argv) != 3 or sys.argv[1] not in ("server", "agent"):
    sys.exit(USAGE)
if sys.argv[1] == "server":
    from .server import run
else:
    from .agent import run
run(sys.argv[2])
