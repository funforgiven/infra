"""Exercise rendered PrometheusRule groups with Prometheus's own evaluator."""
from pathlib import Path
import subprocess
import tempfile

import yaml


def check_rules(groups, tests):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "rules.yaml").write_text(yaml.safe_dump({"groups": groups}))
        (root / "tests.yaml").write_text(yaml.safe_dump({
            "rule_files": ["rules.yaml"], "evaluation_interval": "1m", "tests": tests,
        }))
        subprocess.run(["promtool", "test", "rules", "tests.yaml"], cwd=root, check=True)
