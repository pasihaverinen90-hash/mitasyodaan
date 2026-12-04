import argparse

from . import DEFAULT_DB, create_app

parser = argparse.ArgumentParser(prog="python -m webapp", description="Reseptikirjaston käyttöliittymä")
parser.add_argument("--db", default=None,
                    help=f"tietokanta (oletus ympäristömuuttuja RESEPTI_DB tai {DEFAULT_DB})")
parser.add_argument("--host", default="127.0.0.1",
                    help="osoite (oletus 127.0.0.1 = vain tältä koneelta; 0.0.0.0 = koko verkosta)")
parser.add_argument("--port", type=int, default=5000)
parser.add_argument("--debug", action="store_true")
args = parser.parse_args()

create_app(args.db).run(host=args.host, port=args.port, debug=args.debug)
