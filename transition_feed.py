"""Shared wake-up for the two observers consuming verified final BTCUSDT klines.

The collector validates and persists the same official raw evidence before
calling this hook. Observer workflows keep independent ledgers and slot gates.
"""
import subprocess
import cao50_reliable_feed as feed

WORKFLOWS = ("transition-paper.yml", "cao50-paper.yml")


def notify():
    for workflow in WORKFLOWS:
        try:
            p = subprocess.run(
                ["gh", "workflow", "run", workflow, "--ref", "main"],
                capture_output=True, text=True, timeout=30,
            )
            if p.returncode:
                raise RuntimeError(f"dispatch exit {p.returncode}")
            print(f"Requested {workflow} after finalized candle publication", flush=True)
        except Exception as e:
            # Failure to wake one observer must not prevent waking the other.
            print(f"{workflow} dispatch unavailable; scheduled fallback remains: {e}", flush=True)


if __name__ == "__main__":
    feed.notify_observer = notify
    feed.capture_session(3)
