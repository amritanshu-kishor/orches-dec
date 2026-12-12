"""Challenge batch entry point."""

import argparse
import asyncio

from backend.batch import run

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample", action="store_true")
    print(f"Published {asyncio.run(run(parser.parse_args().sample))} plans")
