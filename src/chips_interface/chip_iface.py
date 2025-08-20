# src/chips_interface/chip_iface.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Literal, Optional, Protocol, Tuple
import shutil

# ---------- public types ----------

Move = Literal["up", "down", "left", "right", "wait"]


@dataclass
class GameState:
    level: str
    chip: Optional[Tuple[int, int]]
    inventory: Dict[str, Any]
    won: bool
    lost: bool
    done: bool
    tick: int


class ChipBackend(Protocol):
    def load(self, pack_path: str, level_index: int = 1) -> GameState: ...
    def step(self, move: Move) -> GameState: ...
    def state(self) -> GameState: ...
    def screenshot(self, path: str) -> None: ...
    def close(self) -> None: ...


# ---------- browser backend (Playwright) ----------

# mapping for keyboard inputs used by Lexy's Labyrinth
_KEY_FOR: Dict[Move, str] = {
    "up": "ArrowUp",
    "down": "ArrowDown",
    "left": "ArrowLeft",
    "right": "ArrowRight",
    "wait": "Space",
}


class BrowserBackend:
    """
    Drives Lexy's Labyrinth in a (headless) Chromium via Playwright.
    Pros: one codepath, loads .ccl/.dat via the UI, easy to watch.
    """

    def __init__(
        self,
        url: str = "http://localhost:8000",
        headless: bool = True,
        slowmo_ms: int = 0,
        # override these if the site markup changes
        play_button_text: str = "Play",
        more_levels_text: str = "More levels",
        file_input_selector: str = "input[type='file']",
        turn_based_key: str = "KeyT",
    ):
        from playwright.sync_api import sync_playwright  # lazy import

        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=headless, slow_mo=slowmo_ms)

        # enable recording in context - must create context before page
        self._context = self._browser.new_context(record_video_dir="videos/")
        self._page = self._context.new_page()  # Create page from context, not browser
        self._url = url

        self._play_button_text = play_button_text
        self._more_levels_text = more_levels_text
        self._file_input_selector = file_input_selector
        self._turn_based_key = turn_based_key

    # ---- internal helpers ----

    def _inject_state_hook(self) -> None:
        # Installs window.__chipPeek() so we can read state without scraping the canvas.
        self._page.add_init_script(
            """
            (() => {
              if (window.__chipPeek) return;
              window.__chipPeek = () => {
                try {
                  // Adapt these lookups if Lexy's globals differ in your build.
                  const g = (window.level ?? window.game ?? window.currentLevel ?? {});
                  const chip = g.chip ?? g.player ?? null;
                  return {
                    level: g.title ?? 'unknown',
                    tick: Number(g.tick ?? g.time ?? 0),
                    done: Boolean(g.done || g.won || g.lost),
                    won: Boolean(g.won),
                    lost: Boolean(g.lost),
                    chip: chip ? [Number(chip.x ?? chip.col ?? 0), Number(chip.y ?? chip.row ?? 0)] : null,
                    inventory: (chip && chip.inventory) ? chip.inventory : {},
                  };
                } catch (e) {
                  return { error: String(e) };
                }
              };
            })();
            """
        )

    def _ui_boot(self) -> None:
        self._page.goto(self._url)
        self._inject_state_hook()
        # Click "Play" if present (first time load). Ignore if it isn't.
        try:
            self._page.get_by_text(self._play_button_text, exact=True).click(timeout=3000)
        except Exception:
            pass

    def _ui_load_pack(self, pack_path: str) -> None:
        # Open the "More levels" panel and feed the file input.
        self._page.get_by_text(self._more_levels_text).click(timeout=5000)
        self._page.set_input_files(self._file_input_selector, pack_path)

    # ---- ChipBackend API ----

    def load(self, pack_path: str, level_index: int = 1) -> GameState:
        """
        Loads a pack (.ccl/.dat/.c2g/.c2m) via the UI and toggles turn-based mode for determinism.
        level_index is currently informational (most UIs enter level 1 on load).
        """
        self._ui_boot()
        self._ui_load_pack(pack_path)

        # Try to stabilize the sim: turn-based mode means one tick per keypress.
        try:
            self._page.keyboard.press(self._turn_based_key)
        except Exception:
            pass

        # If your build needs to navigate to a specific level, you can simulate UI clicks here.
        # For now, we assume level 1.
        return self.state()

    def _peek(self) -> dict:
        return self._page.evaluate("() => (window.__chipPeek && window.__chipPeek()) || {}")

    def step(
        self,
        move: Move,
        press_delay_ms: int = 10,
        max_wait_ms: int = 250,  # ~0.25s cap; tweak if needed
        poll_ms: int = 15,  # ~60fps polling
        allow_noop: bool = True,  # True = don't error if nothing changes
    ) -> GameState:
        before = self._peek()
        b_tick = int(before.get("tick") or 0)
        b_pos = tuple(before["chip"]) if isinstance(before.get("chip"), list) else None
        b_done = bool(before.get("done"))

        # Send one move (keydown+keyup)
        self._page.keyboard.press(_KEY_FOR[move], delay=press_delay_ms)

        # Poll for change: tick OR position OR done
        elapsed = 0
        while elapsed < max_wait_ms:
            s = self._peek()
            if s:
                t = int(s.get("tick") or 0)
                pos = tuple(s["chip"]) if isinstance(s.get("chip"), list) else None
                done = bool(s.get("done"))
                if t > b_tick or (pos and b_pos and pos != b_pos) or (done and not b_done):
                    break
            self._page.wait_for_timeout(poll_ms)
            elapsed += poll_ms

        # If you want to be strict about blocked moves, flip allow_noop=False
        if elapsed >= max_wait_ms and not allow_noop:
            raise TimeoutError("Move did not advance within max_wait_ms")

        return self.state()

    def state(self) -> GameState:
        data: Dict[str, Any] = self._page.evaluate(
            "() => (window.__chipPeek && window.__chipPeek()) || {}"
        )
        return GameState(
            level=str(data.get("level", "unknown")),
            chip=tuple(data["chip"]) if isinstance(data.get("chip"), list) else None,
            inventory=dict(data.get("inventory", {})),
            won=bool(data.get("won", False)),
            lost=bool(data.get("lost", False)),
            done=bool(data.get("done", False)),
            tick=int(data.get("tick", 0)),
        )

    def screenshot(self, path: str) -> None:
        self._page.screenshot(path=path)

    def save_video(self, out_path: str):
        video = self._page.video
        self._page.close()
        self._context.close()
        self._browser.close()
        # move the saved video from tmp to desired path
        shutil.move(video.path(), out_path)

    def close(self) -> None:
        try:
            self._browser.close()
        finally:
            self._pw.stop()


# ---------- optional stub so imports don't break ----------


class HeadlessBackend:
    """
    Stub to keep older imports/flags working.
    If you call it, it will explain how to switch to BrowserBackend.
    """

    def __init__(self, base_url: str = "http://127.0.0.1:8080"):
        self.base = base_url

    def _oops(self):
        raise RuntimeError(
            "HeadlessBackend is not implemented in this build. "
            "Use BrowserBackend(url=..., headless=True/False) instead."
        )

    def load(self, pack_path: str, level_index: int = 1) -> GameState:  # type: ignore[override]
        self._oops()

    def step(self, move: Move) -> GameState:  # type: ignore[override]
        self._oops()

    def state(self) -> GameState:  # type: ignore[override]
        self._oops()

    def screenshot(self, path: str) -> None:  # type: ignore[override]
        self._oops()

    def close(self) -> None:  # type: ignore[override]
        pass


# ---------- small facade ----------


class ChipDriver:
    """
    Thin facade that delegates to whichever backend you pass in.
    """

    def __init__(self, backend: ChipBackend):
        self.backend = backend

    def load(self, pack_path: str, level_index: int = 1) -> GameState:
        return self.backend.load(pack_path, level_index)

    def step(self, move: Move) -> GameState:
        return self.backend.step(move)

    def state(self) -> GameState:
        return self.backend.state()

    def screenshot(self, path: str) -> None:
        self.backend.screenshot(path)

    def save_video(self, out_path: str) -> None:
        self.backend.save_video(out_path)

    def close(self) -> None:
        self.backend.close()
