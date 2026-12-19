"""Start HybridEye only when absent. Never replace an existing listener."""
import argparse
import http.client
import os
from pathlib import Path
import select
import subprocess
import sys

if sys.flags.isolated or getattr(sys.flags, "safe_path", False):
    sys.path.append(str(Path(__file__).resolve().parent))
from hybrideye_config import settings


def running(port):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        conn.request("GET", "/")
        response = conn.getresponse()
        if response.status != 200 or b"<title>HybridEye " not in response.read(4096):
            raise RuntimeError("port occupied")
        return True
    except ConnectionRefusedError:
        return False
    finally:
        conn.close()


def ensure(port):
    url = f"http://127.0.0.1:{port}"
    if running(port):
        return "already running"
    # The server binds before printing its URL. Only the process that wins
    # the bind can announce a new dashboard, even across concurrent sessions.
    env = os.environ.copy()
    if "HYBRIDEYE_CONFIG" in env:
        env["HYBRIDEYE_CONFIG"] = str(Path(env["HYBRIDEYE_CONFIG"]).expanduser().absolute())
    child = subprocess.Popen(
        [sys.executable, "-I", "dashboard.py", "--port", str(port)],
        cwd=Path(__file__).resolve().parent,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        start_new_session=True, env=env,
    )
    with child.stdout:
        if not select.select([child.stdout], [], [], 5)[0]:
            child.terminate()
            child.wait(timeout=2)
            raise TimeoutError("startup timed out")
        started = child.stdout.readline().strip() == url.encode()
    if not started:
        child.wait(timeout=2)
    if not running(port):
        raise RuntimeError("dashboard unavailable or port occupied")
    return f"started {url}" if started else "already running"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    args = settings(parser, helper=True)
    try:
        print(ensure(args.port))
    except (OSError, http.client.HTTPException, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        reason = str(error) if isinstance(error, RuntimeError) else type(error).__name__
        sys.exit(f"HybridEye unavailable on port {args.port}: {reason}")
