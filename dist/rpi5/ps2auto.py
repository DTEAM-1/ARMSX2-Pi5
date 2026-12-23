#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0+
"""Unattended ARMSX2 runs on the Raspberry Pi 5, from save states.

  ps2auto.py install                  install the fork's AppImages found as .zip in tg_shots
  ps2auto.py state NAME SERIAL        keep the save state of slot 1 under NAME
  ps2auto.py bench NAME ROUNDS LABEL=BUILD[+OPTION...] ...
                                      prepare a comparison; it runs at the next launch of the game
  ps2auto.py cancel                   forget the prepared comparison

Options: nocache (no V3DV buffer cache), noanswers (the cache only keeps the mappings), direct
(submit from the calling thread), zquant (PS2 depth rounding, for builds that skip it), and
unlimited (no frame limiter, for games that reach full speed).

Each run starts the game from the save state, measures one period of 30 s that begins at least
8 s after the load, then closes it with SIGTERM: a little over a minute. The order of the builds changes every round, so
a chip that warms up does not favour the first one. Leaving the game by hand stops the session."""
import glob, json, os, re, shutil, signal, statistics, subprocess as sp, sys, time, zipfile

D = "/opt/retropie/emulators/armsx2/"
HOME = os.path.expanduser("~") + "/"
AUTO = HOME + "ps2auto/"
SHOTS = HOME + "tg_shots/"
DATA = HOME + ".config/ARMSX2/"
LOG = DATA + "logs/emulog.txt"
PLAN = AUTO + "plan.json"
REPORT = "/dev/shm/v3dv_mapcache.txt"  # written when the emulator exits normally
WINDOWS, SETTLE, PERIOD, LIMIT = 1, 8, 30, 120
OPTIONS = {"nocache", "noanswers", "direct", "zquant", "unlimited"}
RUN_SECONDS = 68


def stop(msg):
    sys.exit("STOP: " + msg)


def root(*cmd):
    sp.run(["sudo", *cmd], check=True)


def running():
    return sp.run(["pgrep", "-x", "armsx2-qt"], capture_output=True).returncode == 0


def builds():
    return sorted(os.path.basename(p[: -len("/usr/bin/armsx2-qt")]) for p in glob.glob(D + "*/usr/bin/armsx2-qt"))


def install():
    if running():
        stop("close the game first")
    for z in glob.glob(SHOTS + "*.zip"):
        if not zipfile.is_zipfile(z):
            continue
        with zipfile.ZipFile(z) as f:
            found = [(m[1], n) for n in f.namelist() if (m := re.search(r"armsx2-pi5-pr\[(\d+)\].*\.AppImage$", n))]
            if not found:
                continue
            name = "pr" + found[0][0]
            work = SHOTS + "extract_" + name
            shutil.rmtree(work, ignore_errors=True)
            os.mkdir(work)
            with f.open(found[0][1]) as src, open(work + "/a.AppImage", "wb") as dst:
                shutil.copyfileobj(src, dst)
        os.chmod(work + "/a.AppImage", 0o755)
        r = sp.run(["./a.AppImage", "--appimage-extract"], cwd=work, capture_output=True, text=True)
        if not os.path.isfile(work + "/squashfs-root/usr/bin/armsx2-qt"):
            stop(f"could not extract {name}: {r.stderr[-300:]}")
        root("rm", "-rf", D + name)
        root("mv", work + "/squashfs-root", D + name)
        root("chmod", "-R", "a+rX", D + name)
        shutil.rmtree(work)
        os.remove(z)
    print("Builds:", ", ".join(builds()))
    print("OK")


def keep_state(name, serial):
    if not re.fullmatch(r"[\w-]+", name):
        stop("NAME takes letters, digits, - and _")
    folder = "sstates"
    try:
        m = re.search(r"^Savestates\s*=\s*(.+)$", open(DATA + "inis/PCSX2.ini").read(), re.M)
        folder = m[1].strip() if m else folder
    except OSError:
        pass
    found = glob.glob(os.path.join(DATA, folder, f"{glob.escape(serial)} (*).01.p2s"))
    if not found:
        stop(f"no save state in slot 1 for {serial}")
    src = max(found, key=os.path.getmtime)
    os.makedirs(AUTO + "states", exist_ok=True)
    shutil.copy2(src, f"{AUTO}states/{name}.p2s")
    json.dump({"serial": serial}, open(f"{AUTO}states/{name}.json", "w"))
    print(f"State {name}: {os.path.basename(src)}, saved {time.strftime('%d %b %H:%M', time.localtime(os.path.getmtime(src)))}")
    print("OK")


def bench(state, rounds, *configs):
    if running():
        stop("close the game first")
    if not os.path.isfile(f"{AUTO}states/{state}.p2s"):
        stop(f"no state {state}")
    runs, labels = [], []
    for c in configs:
        label, _, spec = c.partition("=")
        build, *flags = spec.split("+")
        if not re.fullmatch(r"\w+", label) or label in labels:
            stop(f"bad or repeated label in {c}")
        if build not in builds():
            stop(f"build {build} is not installed ({', '.join(builds())})")
        if set(flags) - OPTIONS:
            stop(f"unknown option in {c}")
        labels.append(label)
        runs.append({"label": label, "build": build, "options": flags})
    order = []
    for i in range(int(rounds)):
        turn = runs[i % len(runs):] + runs[:i % len(runs)]
        order += [dict(r, round=i + 1) for r in (turn[::-1] if i % 2 else turn)]
    if not order:
        stop("nothing to run")
    serial = json.load(open(f"{AUTO}states/{state}.json"))["serial"]
    plan = {"name": f"{state}_{time.strftime('%m%d_%H%M')}", "state": state, "serial": serial, "configs": configs, "runs": order}
    json.dump(plan, open(PLAN, "w"), indent=1)
    print(f"{len(order)} runs, about {max(1, round(len(order) * RUN_SECONDS / 60))} minutes: {' '.join(r['label'] for r in order)}")
    print("Now launch the game from EmulationStation and leave the gamepad alone.")
    print("OK")


def read_log():
    try:
        return open(LOG, errors="replace").read()
    except OSError:
        return ""


def perf(log):
    m = re.search(r"\[\s*([\d.]+)\]\s+Loading GS\b", log)
    if not m:
        return []
    lines = re.findall(r"\[\s*([\d.]+)\] PerfLog: ([\d.]+) fps \| EE (\d+)% GS (\d+)%.*?VU (\d+)%.*?GPU (\d+)%", log)
    first = float(m[1]) + SETTLE + PERIOD
    return [tuple(float(x) for x in l[1:]) for l in lines if float(l[0]) >= first][:WINDOWS]


def shell(cmd):
    return sp.run(cmd, shell=True, capture_output=True, text=True).stdout.strip()


def one_run(plan, r, argv):
    """Returns (windows, problem). problem 'left' means the game was closed by hand."""
    on = set(r["options"])
    env = dict(os.environ, PS2AUTO="1", ARMSX2_BUILD=r["build"], ARMSX2_DIRECT=str(int("direct" in on)),
               ARMSX2_MAPCACHE=str(int("nocache" not in on)), V3DV_MAPCACHE_ANSWERS=str(int("noanswers" not in on)))
    if "zquant" in on:
        env["ARMSX2_PS2_Z_QUANTIZATION"] = "1"
    for f in (LOG, REPORT):
        if os.path.exists(f):
            os.remove(f)
    extra = ["-unlimited"] if "unlimited" in on else []
    p = sp.Popen([D + "armsx2.sh", "-statefile", f"{AUTO}states/{plan['state']}.p2s", *extra, *argv], env=env)
    start, windows, problem = time.time(), [], ""
    while p.poll() is None and time.time() - start < LIMIT:
        time.sleep(1)
        windows = perf(read_log())
        if len(windows) == WINDOWS:
            break
    log = read_log()
    if p.poll() is not None:
        problem = "left" if p.returncode == 0 else f"the emulator stopped by itself (code {p.returncode})"
    else:
        exe = os.readlink(f"/proc/{p.pid}/exe")
        if f"/{r['build']}/" not in exe:
            problem = f"wrong build: {exe}"
        elif f"Serial: {plan['serial']}" not in log:
            problem = f"the game is not {plan['serial']}"
        elif len(windows) < WINDOWS:
            problem = "the save state was not loaded" if "Loading GS" not in log else "not enough measurements"
        tag = f"{SHOTS}AUTO_{plan['name']}_{r['round']}{r['label']}"
        shell(f"DISPLAY=${{DISPLAY:-:0}} scrot -o '{tag}.png'")
        p.send_signal(signal.SIGTERM)
        try:
            p.wait(40)
        except sp.TimeoutExpired:
            p.kill()
            p.wait()
            problem = problem or "did not close"
        if not problem and (p.returncode != 0 or ("nocache" not in on and not os.path.exists(REPORT))):
            problem = f"closed, but not cleanly (code {p.returncode})"
        if os.path.exists(LOG):
            shutil.copy(LOG, tag + "_log.txt")
    return windows, problem


def run(argv):
    plan = json.load(open(PLAN))
    os.remove(PLAN)  # so that a problem never repeats at the next launch
    out = f"{SHOTS}AUTO_{plan['name']}.txt"
    fps, notes, bad = {}, [], 0

    def report(done):
        rows = [f"{plan['name']}: {done} of {len(plan['runs'])} runs", *("  " + c for c in plan["configs"])]
        rows += [f"{'':6}{'fps':>7}{'spread':>8}  runs"]
        for label, v in fps.items():
            rows.append(f"{label:6}{statistics.mean(v):7.1f}{max(v) - min(v):8.1f}  {' '.join(f'{x:.1f}' for x in v)}")
        open(out, "w").write("\n".join(rows + notes) + "\n")

    for i, r in enumerate(plan["runs"], 1):
        windows, problem = one_run(plan, r, argv)
        if problem == "left":
            notes.append("STOP: the game was closed by hand")
            report(i - 1)
            return
        bad += bool(problem)
        line = f"{i:2} {r['round']}{r['label']}: "
        if len(windows) == WINDOWS:
            fps.setdefault(r["label"], []).append(statistics.mean(w[0] for w in windows))
            line += " ".join(f"{w[0]:.1f}" for w in windows) + f" fps, GS {windows[-1][2]:.0f}% GPU {windows[-1][4]:.0f}%"
        notes.append(f"{line} {shell('vcgencmd measure_temp')} {shell('vcgencmd get_throttled')} {problem}".rstrip())
        report(i)
        if "the game is not" in problem or "was not loaded" in problem or "wrong build" in problem:
            notes.append("STOP: see the last line")
            report(i)
            return
        time.sleep(2)
    notes.append(f"{bad} run(s) with a problem" if bad else "OK")
    report(len(plan["runs"]))


def main():
    cmd, *args = sys.argv[1:] or ["help"]
    if cmd == "install" and not args:
        install()
    elif cmd == "state" and len(args) == 2:
        keep_state(*args)
    elif cmd == "bench" and len(args) >= 3 and args[1].isdigit():
        bench(*args)
    elif cmd == "cancel" and not args:
        if os.path.exists(PLAN):
            os.remove(PLAN)
        print("OK")
    elif cmd == "run":
        run(args)
    else:
        sys.exit(__doc__)


main()
