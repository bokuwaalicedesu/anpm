"""Monitor physical RAM while running an ANPM acquisition command."""
from argparse import ArgumentParser
from pathlib import Path

from moc_training_supervisor import supervise


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, help="Path to the RAM sampling summary")
    parser.add_argument("command", nargs="+", help="Training command after --")
    args = parser.parse_args()
    raise SystemExit(supervise(args.command,args.report))
