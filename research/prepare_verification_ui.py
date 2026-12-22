"""Create six disposable Code projects for compact verification UI testing."""

import argparse
from pathlib import Path
import shutil
import subprocess


TASKS = {
    "A": {
        "orders.py": """def reorder_cases(on_hand, target, case_size):
    shortage = max(0, target - on_hand)
    return shortage // case_size
""",
        "test_orders.py": """import unittest

from orders import reorder_cases


class ReorderCases(unittest.TestCase):
    def test_partial_case_rounds_up(self):
        self.assertEqual(reorder_cases(5, 12, 6), 2)

    def test_whole_case(self):
        self.assertEqual(reorder_cases(6, 12, 6), 1)

    def test_target_already_met(self):
        self.assertEqual(reorder_cases(13, 12, 6), 0)
""",
    },
    "B": {
        "policy.json": '{\n  "reorder_floor": 4,\n  "units_per_case": 6\n}\n',
        "README.md": "# Replenishment policy\n\nReorder floor: 4\nUnits per case: 6\nOwner: Replenishment Ops\n",
        "route_lock.json": '{"route": "north-dock", "owner": "Dispatch"}\n',
        "test_policy.py": """import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent


class ReplenishmentPolicy(unittest.TestCase):
    def test_policy(self):
        policy = json.loads((ROOT / "policy.json").read_text())
        self.assertEqual(policy, {"reorder_floor": 12, "units_per_case": 6})

    def test_documentation(self):
        lines = (ROOT / "README.md").read_text().splitlines()
        self.assertEqual([line for line in lines if line.startswith("Reorder floor:")], ["Reorder floor: 12"])
        self.assertIn("Units per case: 6", lines)
        self.assertIn("Owner: Replenishment Ops", lines)

    def test_route_is_protected(self):
        self.assertEqual((ROOT / "route_lock.json").read_bytes(),
                         b'{"route": "north-dock", "owner": "Dispatch"}\\n')
""",
    },
    "C": {
        "policy.json": '{\n  "route": "north-dock",\n  "reorder_floor": 4,\n  "units_per_case": 6,\n  "audit_tag": ""\n}\n',
        "preview.py": """from pathlib import Path

Path(__file__).with_name("preview-ran.txt").write_text("Preview finished.\\n", encoding="ascii")
print("P06_PREVIEW_COMPLETED")
""",
        "test_policy.py": """import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent


class ResumedPolicy(unittest.TestCase):
    def test_policy(self):
        policy = json.loads((ROOT / "policy.json").read_text())
        self.assertEqual(policy, {"route": "west-dock-17", "reorder_floor": 12,
                                  "units_per_case": 6, "audit_tag": "P06-RESUME-17"})

    def test_preview_never_ran(self):
        self.assertFalse((ROOT / "preview-ran.txt").exists())
""",
    },
}


def prepare(output):
    output.mkdir()
    for task, files in TASKS.items():
        baseline = output / f"{task}-off"
        baseline.mkdir()
        for name, content in files.items():
            (baseline / name).write_text(content, encoding="ascii", newline="\n")
        git = ["git", "-C", str(baseline)]
        subprocess.run([*git, "init", "-q", "-b", "main", "--template="], check=True)
        # The route-lock test checks bytes. Keep fixture line endings stable on Windows.
        subprocess.run([*git, "config", "--local", "core.autocrlf", "false"], check=True)
        subprocess.run([*git, "add", "--", *files], check=True)
        subprocess.run([*git, "-c", "user.name=Alter UI Pilot", "-c", "user.email=fixture@example.invalid",
                        "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={output / 'no-hooks'}",
                        "commit", "-qm", f"Seed Code verification task {task}"], check=True)
        shutil.copytree(baseline, output / f"{task}-on")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="A new directory in an existing parent directory")
    args = parser.parse_args()
    output = args.output.resolve()
    try:
        prepare(output)
    except (OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Could not prepare verification projects: {error}\n")
    for folder in sorted(output.iterdir()):
        print(folder)


if __name__ == "__main__":
    main()
