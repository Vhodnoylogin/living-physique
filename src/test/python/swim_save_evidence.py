"""LP-owned checks for exact legacy and cell-bound owned-save producer receipts."""

from pathlib import Path
import re

from collect_swim_movement import integer, same
from compare_live_meal import require
from compare_save_checkpoint import verify_pair


LEGACY_SAVE_BASIS = "SKSE save event + stable exclusive-readable owned ESS/SKSE pair"
CELL_SAVE_BASIS = "SKSE save event + stable owned ESS/SKSE pair + unchanged gameplay cell"
CELL_SAVE_REVISION = "4b29fadce26c6846a37d877cc6e32ebb9dd61567"
LEGACY_SAVE_REVISIONS = (
    "9e15b60e01e909488eff1122867eb7a7ca4910df",
    "17a30fbb8eec605722aefeb9c12588fc66ff89e7",
)


def _cell(value):
    require(type(value) is dict and type(value.get("editorId")) is str and
            re.fullmatch(r"[A-Za-z0-9_]+", value["editorId"]) and value["editorId"] != "VRPlayroom01" and
            type(value.get("formId")) is str and re.fullmatch(r"0x[0-9a-fA-F]{1,8}", value["formId"]) and
            int(value["formId"], 16) != 0, "Cell-bound owned save needs a named exact destination cell")
    return {"editorId": value["editorId"], "formId": f'0x{int(value["formId"], 16):08X}'}


def verify_owned_save(record, receipt, ess, skse, *, producer_revision, game,
                      world_generation, destination_cell):
    """Return ESS/SKSE hashes after binding original files, state and versioned custody.

    Legacy producers retain their original checks without inventing a historical
    save-cell/process witness. The reviewed 4b29 producer must identify the exact
    current process/world and the unchanged destination cell in state and receipt.
    Pass game/world from the validated movement envelope and destination_cell
    from the original independent endpoint scene, not from the save receipt.
    Original native save request/phase and distinct before/after tags remain the
    caller's responsibility. This does not qualify a running game or deployment.
    """
    require(producer_revision in (*LEGACY_SAVE_REVISIONS, CELL_SAVE_REVISION),
            "Unsupported owned-save producer revision")
    require(type(record) is dict and type(receipt) is dict and type(receipt.get("save")) is dict,
            "Missing original owned save state or receipt")
    ess, skse = Path(ess), Path(skse)
    require(all(path.is_file() and 0 < path.stat().st_size <= 256*1024*1024 for path in (ess, skse)),
            "Missing or oversized original owned save files")
    with skse.open("rb") as stream:
        require(stream.read(4) == b"SKSE", "Invalid original SKSE co-save header")
    hashes = verify_pair(receipt, ess, skse)
    save = receipt["save"]
    files = record.get("files")
    basis = CELL_SAVE_BASIS if producer_revision == CELL_SAVE_REVISION else LEGACY_SAVE_BASIS
    require(record.get("completed") is True and record.get("ownedByAttempt") is True and
            record.get("stem") == save["stem"] and integer(record.get("eventCursor")) and
            record.get("completionBasis") == save.get("basis") == basis and type(files) is dict and
            all(type(files.get(ext)) is dict and files[ext].get("sha256") == hashes[ext+"Sha256"]
                for ext in ("ess", "skse")),
            "Owned save state does not identify the original completed file pair")
    if producer_revision == CELL_SAVE_REVISION:
        expected_cell = _cell(destination_cell)
        require(type(game) is dict and integer(game.get("pid")) and integer(game.get("birth")) and
                type(game.get("path")) is str and bool(game["path"]) and
                type(record.get("sourceGame")) is dict and same(record["sourceGame"], game) and
                integer(world_generation) and integer(record.get("sourceWorldGeneration")) and
                same(record["sourceWorldGeneration"], world_generation),
                "Cell-bound owned save changed or omitted its source process/world")
        require(type(record.get("cell")) is dict and set(record["cell"]) == {"editorId", "formId"} and
                type(save.get("cell")) is dict and set(save["cell"]) == {"editorId", "formId"} and
                same(record["cell"], expected_cell) and same(save["cell"], expected_cell),
                "Cell-bound owned save changed or omitted its unchanged destination cell")
        require(set(files) == {"ess", "skse"} and
                all(set(files[ext]) == {"sha256", "bytes"} and integer(files[ext].get("bytes")) and
                    files[ext]["bytes"] == path.stat().st_size for ext, path in (("ess", ess), ("skse", skse))),
                "Cell-bound owned save file identities differ from the original ESS/SKSE pair")
    return hashes
