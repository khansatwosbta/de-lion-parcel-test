import argparse
import asyncio
from pathlib import Path

from agents.services.image_describer import ImageDescriberAgent


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Image Describer Agent on a local image file")
    parser.add_argument("image_path", type=Path, help="Path to the image file")
    args = parser.parse_args()

    agent = ImageDescriberAgent()
    description = asyncio.run(agent.run(args.image_path.read_bytes()))
    print(description)


if __name__ == "__main__":
    main()
