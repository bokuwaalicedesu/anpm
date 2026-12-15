"""Exercise two existing ANPM workloads through each read index with the same frozen certificates."""
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
from moc_numeric_desktop import AMOUNT_EXAMPLE, evaluate, sections
from moc_oven_composition import compose
from moc_packed_index import PackedIndex
from moc_ram import RamAdmissions

FIXTURE = ROOT / "docs/experiments/2026-12-12-cold-evidence/pathways.zip"
IMAGE = ROOT / "docs/experiments/2026-12-07-context-composition/oven/assets/qualification-c.png"


class ExecutionView:
    """The graph executor uses the index for programs and the checkpoint directory for dendrites."""
    def __init__(self, path, index):
        self.path = path
        self.lookup_execution = index.lookup_execution


def exercise(view):
    oven = compose(view, IMAGE, "F")
    pair = evaluate(sections(AMOUNT_EXAMPLE), view, backend="native")
    return {
        "oven_answer": oven["answer"],
        "oven_dendrite": oven["trace"]["link"],
        "oven_pathways": [row["contract_id"] for row in oven["trace"]["pathways"]],
        "percentage_answers": pair["answer"],
        "percentage_dendrites": pair["numeric_transfers"],
        "percentage_executor": pair["numeric_backend"],
    }


def main():
    with TemporaryDirectory() as tmp:
        with ZipFile(FIXTURE) as archive:
            archive.extractall(tmp)
        store = RamAdmissions(next(Path(tmp).rglob("*.apm")).parent)
        native_index = PackedIndex.from_store(store)
        view = ExecutionView(store.path, native_index)
        reads = []

        def count_reads(event, args):
            if event == "open" and str(args[0]).endswith(".apm"):
                reads.append(str(args[0]))

        sys.addaudithook(count_reads)
        python_result = exercise(store)
        native_result = exercise(view)
        assert native_result == python_result
        assert native_result["oven_answer"] == "145 °C × 9/5 + 32 = 293 °F."
        assert native_result["oven_dendrite"]["accepted"]
        assert native_result["percentage_answers"] == "1. 20 litres\n2. 220 litres"
        assert len(native_result["percentage_dendrites"]) == 1
        assert not reads
        print(json.dumps({
            "checkpoint_zip_sha256": hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
            "image_sha256": hashlib.sha256(IMAGE.read_bytes()).hexdigest(),
            "both_indexes": native_result,
            "warm_pathway_file_opens_across_both_runs": len(reads),
        }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
