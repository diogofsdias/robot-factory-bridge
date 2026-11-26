"""One-click demo launcher for the Robot Factory Bridge.

Double-click Run_Demo.bat (Windows) or run:  python launch_demo.py

  1  Live demo      tests -> OPC UA + Modbus simulators -> demo.py -> browser HMI,
                    then trigger a real link failure by stopping a simulator
  2  Release demo   browser HMI + over-the-air release flow: good release,
                    rejected release, bad release with automatic rollback
  3  Tests only     the 55 pytest tests, visible
  Q  Quit

Standard library only. Everything it starts is stopped again on exit.
"""
import os
import shutil
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable
HMI_PORT = 8080
URL = f"http://localhost:{HMI_PORT}"
DEPLOY = "demo_deploy"          # separate from deploy/ so your repo state is never touched
LOGS = ROOT / "demo_logs"
PORTS = {"opcua": 4840, "modbus": 5020, "hmi": HMI_PORT}

procs: dict = {}

if os.name == "nt":
    os.system("")  # enables ANSI colours in the Windows console


def c(code, text):
    return f"\033[{code}m{text}\033[0m"


def banner(text):
    print("\n" + c("1;36", "=" * 66))
    print(c("1;36", "  " + text))
    print(c("1;36", "=" * 66))


def step(text):
    print(c("1;33", "\n>> " + text))


def ok(text):
    print(c("32", "   OK  ") + text)


def say(text):
    print(c("35", "   SAY ") + text)


def die(text):
    print(c("1;31", "\n" + text))
    raise SystemExit(1)


# ---------- process helpers ----------

def port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def wait_port(port: int, name: str, timeout: float = 20.0) -> None:
    end = time.time() + timeout
    while time.time() < end:
        if port_open(port):
            return
        if name in procs and procs[name].poll() is not None:
            break
        time.sleep(0.3)
    log = LOGS / f"{name}.log"
    tail = log.read_text(errors="replace")[-1200:] if log.exists() else "(no log)"
    die(f"{name} did not come up on port {port}.\nLast log lines:\n{tail}")


def spawn(name: str, args: list) -> None:
    LOGS.mkdir(exist_ok=True)
    logfile = open(LOGS / f"{name}.log", "w")
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    procs[name] = subprocess.Popen([PY, *args], cwd=ROOT, stdout=logfile,
                                   stderr=subprocess.STDOUT, env=env, creationflags=flags)


def stop(name: str) -> None:
    p = procs.pop(name, None)
    if p and p.poll() is None:
        p.terminate()
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()


def stop_all() -> None:
    for name in list(procs):
        stop(name)


def run_visible(args: list) -> int:
    return subprocess.run([PY, *args], cwd=ROOT).returncode


def check_ports_free(names) -> None:
    busy = [f"{n} (port {PORTS[n]})" for n in names if port_open(PORTS[n])]
    if busy:
        die("Already in use: " + ", ".join(busy) + ".\n"
            "A previous run may still be open. Close it (or its Python processes) and try again.")


def ask(prompt: str) -> str:
    try:
        return input(c("1;36", prompt)).strip().lower()
    except (EOFError, KeyboardInterrupt):
        return "q"


# ---------- mode 3: tests ----------

def run_tests(pause: bool = True) -> bool:
    step("Running the automated tests")
    # temp files inside the project: Windows Temp can deny access to pytest's cleanup
    LOGS.mkdir(exist_ok=True)   # pytest creates only the last folder, not its parent
    rc =run_visible(["-m", "pytest", "-v", "--no-header",
                      "--basetemp", str(LOGS / "pytest_tmp")])
    print()
    if rc == 0:
        ok("All tests passed")
        say("55 tests cover the adapter, config validation, the HMI and the release flow.")
    else:
        print(c("1;31", "   Some tests FAILED, see above."))
    if pause:
        time.sleep(3)
    return rc == 0


# ---------- mode 1: live demo ----------

def live_demo() -> None:
    banner("LIVE DEMO: real OPC UA + Modbus simulators")
    check_ports_free(["opcua", "modbus", "hmi"])

    if not run_tests() and ask("Continue anyway? [y/N] ") != "y":
        return

    step("Starting the two simulated factories")
    spawn("opcua", ["sim/opcua_server.py"])
    spawn("modbus", ["sim/modbus_server.py"])
    wait_port(PORTS["opcua"], "opcua")
    wait_port(PORTS["modbus"], "modbus")
    ok("Factory A (OPC UA, port 4840) and Factory B (Modbus TCP, port 5020) are up")

    step("Running demo.py: ONE piece of robot code against BOTH factories")
    say("The same function drives both. It never mentions OPC UA or Modbus.")
    run_visible(["demo.py"])
    say("Note the refused restart: the safety rule is in the adapter, for every factory.")
    time.sleep(2)

    step("Starting the browser HMI against the live simulators")
    spawn("hmi", ["-m", "hmi.server"])
    wait_port(PORTS["hmi"], "hmi")
    webbrowser.open(URL)
    ok(f"HMI running at {URL}")

    menu = (
        "\n  Scenarios (watch the HMI):\n"
        "    a  Break factory A link (stop OPC UA simulator)     -> COMMS LOST\n"
        "    b  Break factory B link (stop Modbus simulator)     -> COMMS LOST\n"
        "    r  Restore both links                               -> cards recover by themselves\n"
        "    t  Run the tests again\n"
        "    q  Stop everything and quit\n"
        "  In the browser: Start, Stop, E-STOP, and Start while e-stopped (refused).\n"
    )
    while True:
        print(menu)
        choice = ask("scenario> ")
        if choice == "a":
            stop("opcua")
            ok("Factory A simulator stopped")
            say("Link lost is a state, not a crash: the card greys out, the HMI retries every 2 s.")
        elif choice == "b":
            stop("modbus")
            ok("Factory B simulator stopped")
            say("Factory A keeps running. One dead factory never slows the other.")
        elif choice == "r":
            if "opcua" not in procs:
                spawn("opcua", ["sim/opcua_server.py"])
                wait_port(PORTS["opcua"], "opcua")
            if "modbus" not in procs:
                spawn("modbus", ["sim/modbus_server.py"])
                wait_port(PORTS["modbus"], "modbus")
            ok("Simulators back up, give the cards a few seconds to reconnect")
            say("Recovery is automatic, but a real robot would still need a deliberate reset.")
        elif choice == "t":
            run_tests(pause=False)
        elif choice in ("q", "quit", "exit"):
            return


# ---------- mode 2: release / rollback demo ----------

def fresh_deploy() -> None:
    shutil.rmtree(ROOT / DEPLOY, ignore_errors=True)
    rc = run_visible(["-m", "ota", "--root", DEPLOY, "init"])
    if rc != 0:
        die("Could not initialise the demo deploy folder.")


def start_release_hmi() -> None:
    spawn("hmi", ["-m", "hmi.server", "--demo", "--deploy", DEPLOY])
    wait_port(PORTS["hmi"], "hmi")


def ota(args: list) -> None:
    run_visible(["-m", "ota", "--root", DEPLOY, *args])


def release_demo() -> None:
    banner("RELEASE DEMO: over-the-air update with automatic rollback")
    check_ports_free(["hmi"])

    step("Preparing a clean demo (both factories on v1.0.0)")
    fresh_deploy()
    step("Starting the browser HMI (in-memory factories, release flow enabled)")
    start_release_hmi()
    webbrowser.open(URL)
    ok(f"HMI running at {URL}")

    svc = ["--service", URL, "--demo"]
    # what the broken v1.2.0 does, per factory (shown as the talking point)
    broken = {
        "a": "its status tag points at an OPC UA node that does not exist (Station/StatusCode).",
        "b": "its status tag points at a Modbus register that does not exist (register 99).",
    }
    proto = {"a": "OPC UA", "b": "Modbus"}
    target = "b"
    while True:
        name = f"factory-{target}"
        print(f"\n  Release scenarios. Target: {name.upper()} ({proto[target]}). Press f to switch factory.\n"
              f"    1  Deploy v1.1.0 (good release)                 -> passes every check, goes live\n"
              f"    2  Deploy v1.2.0 (broken release)               -> REJECTED by pre-flight\n"
              f"    3  Deploy v1.2.0 skipping pre-flight            -> goes live, fails, ROLLS BACK\n"
              f"    4  Show release status and history (both factories)\n"
              f"    5  Manual rollback of {name}\n"
              f"    f  Switch target factory (A = OPC UA, B = Modbus)\n"
              f"    9  Reset demo to a clean v1.0.0 (both factories)\n"
              f"    q  Stop everything and quit\n"
              f"  Suggested order: 1, 2, 3, 4. Then f, and repeat for the other protocol.\n")
        choice = ask(f"release [{name}]> ")
        if choice == "f":
            target = "a" if target == "b" else "b"
            ok(f"Target is now factory-{target} ({proto[target]})")
        elif choice == "1":
            ota(["deploy", f"releases/{name}-v1.1.0", *svc])
            say("Checksum verified, pre-flight read every tag from the factory, service confirmed.")
        elif choice == "2":
            ota(["deploy", f"releases/{name}-v1.2.0", *svc])
            say("Caught before going live: " + broken[target])
        elif choice == "3":
            print("   (takes about 20 s: the gate waits for the running service to confirm)")
            ota(["deploy", f"releases/{name}-v1.2.0", *svc, "--skip-preflight"])
            say("The second gate: the real service never confirmed, so the previous release came back.")
            say("Same flow for OPC UA and Modbus: the release logic never mentions the protocol.")
        elif choice == "4":
            ota(["status"])
        elif choice == "5":
            ota(["rollback", name, *svc])
        elif choice == "9":
            stop("hmi")
            fresh_deploy()
            start_release_hmi()
            ok("Reset. Refresh the browser page.")
        elif choice in ("q", "quit", "exit"):
            return


# ---------- main ----------

def main() -> int:
    modes = {"1": live_demo, "2": release_demo, "3": lambda: run_tests(pause=False)}
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        while True:
            if arg in modes:
                choice, arg = arg, ""   # command-line shortcut, once
            else:
                banner("ROBOT FACTORY BRIDGE: demo launcher")
                print("   1  Live demo      tests, simulators, demo.py, browser HMI, link-failure scenarios")
                print("   2  Release demo   good release, rejected release, automatic rollback")
                print("   3  Tests only")
                print("   q  Quit")
                choice = ask("\nchoose> ")
            if choice in ("q", "quit", "exit"):
                break
            if choice in modes:
                try:
                    modes[choice]()
                finally:
                    stop_all()
            else:
                print("   Please choose 1, 2, 3 or q.")
    finally:
        stop_all()
    print("\nStopped. Bye.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
