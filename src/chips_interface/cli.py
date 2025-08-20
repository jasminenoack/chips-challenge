# src/chips_interface/cli.py
import argparse
import sys
from time import sleep
from .chip_iface import BrowserBackend, HeadlessBackend, ChipDriver


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="chip-demo", description="Demo runner for chips-interface"
    )
    parser.add_argument(
        "--backend",
        choices=["browser", "headless"],
        default="browser",
        help="Which backend to use (default: browser)",
    )
    parser.add_argument(
        "--url",
        default="http://localhost:8000",
        help="Browser: page URL to open. Headless: base URL of the bridge (e.g., http://127.0.0.1:8080).",
    )
    parser.add_argument(
        "--pack",
        required=True,
        help="Path to pack (.ccl/.dat/.c2g/.c2m). Required for both backends.",
    )
    parser.add_argument("--level", type=int, default=1, help="Level index to load (default: 1).")
    # Browser-only comfort flags
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run the browser headless (default: visible).",
    )
    parser.add_argument(
        "--slowmo",
        type=int,
        default=0,
        help="Slow down browser actions by N ms (useful when visible).",
    )
    parser.add_argument(
        "--screenshot",
        default="chip_demo.png",
        help="Where to save a screenshot at the end (default: chip_demo.png).",
    )
    args = parser.parse_args(argv)

    if args.backend == "browser":
        backend = BrowserBackend(url=args.url, headless=args.headless, slowmo_ms=args.slowmo)
    else:
        backend = HeadlessBackend(base_url=args.url)

    driver = ChipDriver(backend)
    try:
        state = driver.load(args.pack, args.level)
        sleep(0.25)
        print("Loaded:", state)

        # Simple demo moves
        for m in ["right", "left", "right", "left", "up"]:
            state = driver.step(m)
            print("Moved", m, "->", state)

        driver.screenshot(args.screenshot)
        print(f"Screenshot saved to {args.screenshot}")
        sleep(1)  # Give time to save screenshot
        driver.save_video("chip_demo.webm")
        print("Video saved to chip_demo.webm")
        return 0
    finally:
        driver.close()


if __name__ == "__main__":
    sys.exit(main())
