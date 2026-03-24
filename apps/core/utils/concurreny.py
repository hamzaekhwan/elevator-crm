import functools
import logging
import threading
from collections.abc import Callable
from typing import Any


logger = logging.getLogger(__name__)


def run_in_thread(
    fn: Callable[..., Any], *args: Any, daemon: bool = True, **kwargs: Any
) -> threading.Thread:
    """
    Run `fn(*args, **kwargs)` in a daemon thread and return the Thread object.
    Preserves fn metadata using functools.wraps for nicer logging / stack frames.
    """

    @functools.wraps(fn)
    def _target():
        try:
            logger.info(f"Running {fn.__name__} in a background thread")
            fn(*args, **kwargs)
        except Exception:
            logger.exception(
                "Background thread raised an exception running %s", fn.__name__
            )

    thread = threading.Thread(target=_target, daemon=daemon)
    thread.start()
    return thread
