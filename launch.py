import argparse
import os
import signal
import socket
import subprocess
import sys
from pathlib import Path
from time import monotonic, sleep
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent


def wait_for_http(process: subprocess.Popen, url: str, seconds: float = 30) -> None:
    end = monotonic() + seconds
    while monotonic() < end:
        if process.poll() is not None:
            raise RuntimeError(
                f"Server exited with status {process.returncode} before becoming ready."
            )
        try:
            with urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except OSError:
            sleep(0.25)
    raise RuntimeError(f"Server did not become ready at {url}.")


def port_available(host: str, port: int) -> None:
    with socket.socket() as probe:
        if sys.platform != "win32":
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((host, port))
        except OSError as exc:
            raise RuntimeError(
                f"Cannot bind {host}:{port}. Check for an existing process."
            ) from exc


def stop(processes: list[subprocess.Popen]) -> None:
    for process in reversed(processes):
        if process.poll() is None:
            process.terminate()
    for process in reversed(processes):
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def main() -> int:
    parser = argparse.ArgumentParser(description="Start the Digital Twin API and interface.")
    parser.add_argument("--demo", action="store_true", default=os.getenv("TWIN_DEMO") == "1")
    parser.add_argument("--api-port", type=int, default=os.getenv("TWIN_API_PORT", "8765"))
    parser.add_argument("--ui-port", type=int, default=os.getenv("TWIN_UI_PORT", "8501"))
    parser.add_argument("--ui-host", default=os.getenv("TWIN_UI_HOST", "127.0.0.1"))
    args = parser.parse_args()

    if not all(1 <= port <= 65535 for port in (args.api_port, args.ui_port)):
        parser.error("The API and UI ports must be between 1 and 65535.")
    if args.api_port == args.ui_port:
        parser.error("Choose different ports for the API and the UI.")

    api_url = f"http://127.0.0.1:{args.api_port}"
    ui_url = f"http://127.0.0.1:{args.ui_port}"
    env = os.environ.copy()
    env["TWIN_API_URL"] = api_url
    processes: list[subprocess.Popen] = []

    def interrupt(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)

    try:
        port_available("127.0.0.1", args.api_port)
        port_available(args.ui_host, args.ui_port)

        if args.demo:
            from scripts.seed_demo import ensure_demo

            demo_dir = (ROOT / env.get("TWIN_DEMO_DATA_DIR", "data-demo")).resolve()
            ensure_demo(demo_dir)
            env["TWIN_DATA_DIR"] = str(demo_dir)
            env["TWIN_DEMO_WORKSPACE"] = "1"

        api = subprocess.Popen([
            sys.executable, "-m", "uvicorn", "api:app",
            "--host", "127.0.0.1", "--port", str(args.api_port),
        ], cwd=ROOT, env=env)
        processes.append(api)
        wait_for_http(api, f"{api_url}/health")

        ui = subprocess.Popen([
            sys.executable, "-m", "streamlit", "run", "ui.py",
            "--server.address", args.ui_host, "--server.port", str(args.ui_port),
            "--server.headless", "true", "--browser.gatherUsageStats", "false",
        ], cwd=ROOT, env=env)
        processes.append(ui)
        wait_for_http(ui, f"{ui_url}/_stcore/health")

        print(f"Digital Twin is ready at {ui_url}", flush=True)
        while all(process.poll() is None for process in processes):
            sleep(0.5)

        print("A server stopped. Closing the workspace.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Could not start the workspace: {exc}", file=sys.stderr)
        return 1
    finally:
        stop(processes)


if __name__ == "__main__":
    raise SystemExit(main())