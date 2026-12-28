"""Runs several jobs at the same time, for work that does not depend on each other."""
import threading


def together(jobs, at_once=6):
    """Run functions side by side. Returns [(result, error)] in the same order.
    Uses daemon threads and short waits, so Ctrl+C works at once, also on Windows."""
    results, todo, lock = [(None, None)] * len(jobs), list(enumerate(jobs)), threading.Lock()

    def worker():
        while True:
            with lock:
                if not todo:
                    return
                i, job = todo.pop(0)
            try:
                results[i] = (job(), None)
            except BaseException as exc:  # handed to the caller, never lost in a thread
                results[i] = (None, exc)
    threads = [threading.Thread(target=worker, daemon=True) for _ in range(min(at_once, len(jobs)))]
    for t in threads:
        t.start()
    for t in threads:
        while t.is_alive():
            t.join(0.1)
    return results
