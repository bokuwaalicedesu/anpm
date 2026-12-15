"""Apply the training discovery pass to checkpoints admitted before automatic discovery."""
import argparse
import json
from pathlib import Path

from moc_admission import ram_admission_store
from moc_curriculum import write_durable
from moc_dendrite_training import discover
from moc_training_supervisor import training_cli


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store",type=Path)
    parser.add_argument("--report",type=Path)
    args=parser.parse_args()
    if args.report and args.report.exists():
        parser.error("Select a new report path to preserve earlier observations")
    result=discover(ram_admission_store(args.store))
    if args.report:
        write_durable(args.report,result)
    print(json.dumps({k:{name:len(result[k][name]) for name in ("registered","existing","rejected")}
                      for k in ("numerical","grounded")}))
    return 0


if __name__=="__main__":
    raise SystemExit(training_cli(main,__file__))
