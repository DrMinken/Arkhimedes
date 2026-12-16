import sys

USAGE = ("usage: python3 -m arkhimedes (server|agent) CONFIG.json\n"
         "       python3 -m arkhimedes admin SERVER_CONFIG.json [USERNAME]   create an admin / set a password\n"
         "       python3 -m arkhimedes maps SERVER_CONFIG.json [MAP]         download map pictures from the ARK wiki")

if sys.argv[1:2] == ["admin"] and len(sys.argv) in (3, 4):
    from .auth import main
    sys.exit(main(*sys.argv[2:4]))
if sys.argv[1:2] == ["maps"] and len(sys.argv) in (3, 4):
    from .server import download_maps
    sys.exit(download_maps(*sys.argv[2:4]))
if len(sys.argv) != 3 or sys.argv[1] not in ("server", "agent"):
    sys.exit(USAGE)
if sys.argv[1] == "server":
    from .server import run
else:
    from .agent import run
run(sys.argv[2])
