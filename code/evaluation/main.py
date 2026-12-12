"""Run independently from the repository root."""

import argparse
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from evaluation.report import evaluate

    parser = argparse.ArgumentParser()
    parser.add_argument("--sample", action="store_true")
    sys.exit(int(evaluate(parser.parse_args().sample) > 0))
