import argparse
import json
from pathlib import Path

from . import SCENARIOS, deploy, run, stage_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("build")
    parser.add_argument("--scenario", choices=SCENARIOS, default="normal")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--deploy-only", action="store_true")
    mode.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    root = Path("qa-results")
    if args.check_only:
        stage = stage_path(root, args.build)
        if not (stage / "ready").is_file():
            parser.error("No successful demo deployment")
    else:
        stage = deploy(root, args.build, args.scenario)
        if args.deploy_only:
            return
    report = run(stage)
    print(json.loads(report.read_text())["text"])
    print(report)


if __name__ == "__main__":
    main()
