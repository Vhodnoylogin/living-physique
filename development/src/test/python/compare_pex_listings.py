"""Compare the two LP scripts after PapyrusAssembler -D, without modifying the PEX files."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
import re


def normalize(path: Path) -> str:
    text = path.read_text(encoding="utf8")
    # These scripts contain no literal label references. Reject ambiguity if that changes.
    literals = re.findall(r'"(?:\\.|[^"\\\n])*"', text)
    if any(re.search(r"_label\d+|;@line ", s) for s in literals):
        raise ValueError(f"Ambiguous quoted label or line annotation in {path}")
    for start, end in [("flag", ""), ("variable", "endVariable"), ("function", "endFunction")]:
        block = rf"^\t+\.{start} [^\n]+?\n" + (rf".*?^\t+\.{end}\n" if end else "")

        def ordered(match: re.Match) -> str:
            parts = re.findall(block, match.group(), re.M | re.S)
            if "".join(parts) != match.group():
                raise ValueError(f"Incomplete {start} block")
            return "".join(sorted(parts))

        text = re.sub(f"(?:{block})+", ordered, text, flags=re.M | re.S)
    if ".function " not in text or text.count(".function ") != text.count(".endFunction"):
        raise ValueError(f"No complete functions in {path}")
    # PapyrusAssembler assigns labels globally in the order it visits functions.
    # Use a bijection. Instruction order, operands and branch destinations are retained.
    labels: dict[str, str] = {}
    text = re.sub(r"\b_label[0-9]+\b",
                  lambda m: labels.setdefault(m.group(), f"_label{len(labels)}"), text)
    return re.sub(r" +;@line ", " ;@line ", text)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("others", type=Path, nargs="+")
    args = parser.parse_args()
    for name in ("LivingPhysique", "LivingPhysiqueMCM"):
        filename = f"{name}.disassemble.pas"
        expected = normalize(args.reference / filename)
        for folder in args.others:
            if normalize(folder / filename) != expected:
                raise SystemExit(f"Different assembly in {folder / filename}")
        print(name, expected.count(".function "), sha256(expected.encode("utf8")).hexdigest())


if __name__ == "__main__":
    main()
