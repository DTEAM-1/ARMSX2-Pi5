#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0+
"""Unattended ARMSX2 runs on the Raspberry Pi 5, from save states.

  ps2auto.py install                  install the fork's AppImages and Mesa drivers found as .zip in tg_shots
  ps2auto.py state NAME               keep, under NAME, the save state of slot 1 of the last game played
  ps2auto.py adopt NAME=TITLE ...     keep the slot 1 states of games already played; TITLE is part of
                                      the game's title, as in GT3="gran turismo 3"
  ps2auto.py states                   list the states kept
  ps2auto.py bench NAME[,NAME...] ROUNDS LABEL=BUILD[+OPTION...] ...
                                      prepare a comparison; it runs at the next launch of the game
  ps2auto.py train BUILD[+mesa] NAME...
                                      prepare the recording of a PGO profile: each state plays for
                                      90 s with an instrumented build, at the next launch of any game
  ps2auto.py look NAME[,NAME...] BUILD[+OPTION...]
                                      prepare one run per state that follows the frame time of a scene, tries a few
                                      settings while it plays, then lists every draw of its last frame
  ps2auto.py cancel                   forget what is prepared

Options: nocache (no V3DV buffer cache), noanswers (the cache only keeps the mappings), direct
(submit from the calling thread), zquant (PS2 depth rounding, for builds that skip it), twosource
(two-source blending, for builds that avoid it), mesa (our newest Mesa driver instead of the
system's; it does without the buffer cache), fulltiles (render every tile of a pass, as before our
change to the driver), merge (group render passes per target,
ARMSX2's CoalesceRenderPasses), and unlimited (no frame limiter, for
games that reach full speed).

Each run starts the game from the save state, measures one period of 30 s that begins at least
8 s after the load, then closes it with SIGTERM: a little over a minute. The order of the builds
changes every round, so a chip that warms up does not favour the first one. Leaving the game by hand stops the session."""
import csv, glob, json, os, re, shutil, signal, socket, statistics, struct, subprocess as sp, sys, time, zipfile

D = "/opt/retropie/emulators/armsx2/"
HOME = os.path.expanduser("~") + "/"
AUTO = HOME + "ps2auto/"
SHOTS = HOME + "tg_shots/"
ROMS = HOME + "RetroPie/roms/ps2/"
DATA = HOME + ".config/ARMSX2/"
LOG = DATA + "logs/emulog.txt"
PLAN = AUTO + "plan.json"
PROFILES = AUTO + "profiles/"
TRAIN_SECONDS = 90
REPORT = "/dev/shm/v3dv_mapcache.txt"  # written when the emulator exits normally
WINDOWS, SETTLE, PERIOD, LIMIT = 1, 8, 30, 120
OPTIONS = {"nocache", "noanswers", "direct", "zquant", "twosource", "mesa", "fulltiles", "merge", "unlimited"}
RUN_SECONDS = 68
INI = DATA + "inis/PCSX2.ini"
LOOK_SECONDS, TRY_SECONDS = 55, 6
TRIES = [("as set", None), ("least blending", ("accurate_blending_unit", "0")), ("as set", None),
         ("merge passes", ("CoalesceRenderPasses", "true"))]


def stop(msg):
    sys.exit("STOP: " + msg)


def root(*cmd):
    sp.run(["sudo", *cmd], check=True)


def running():
    return sp.run(["pgrep", "-x", "armsx2-qt"], capture_output=True).returncode == 0


def builds():
    return sorted(os.path.basename(p[: -len("/usr/bin/armsx2-qt")]) for p in glob.glob(D + "*/usr/bin/armsx2-qt"))


def mesas():
    found = [m[1] for p in glob.glob(D + "mesa-*/icd.json") if (m := re.search(r"/mesa-([\d.]+)/", p))]
    return sorted(found, key=lambda v: [int(x) for x in v.split(".")])


def draws_only(version):
    """Whether this driver of ours has the change that renders only the tiles drawn to."""
    return b"V3DV_DRAW_TILES" in open(f"{D}mesa-{version}/libvulkan_broadcom.so", "rb").read()


def install_mesa(z, data):
    m = re.search(rb"Mesa (\d+\.\d+\.\d+)", data)
    if not m or data[:4] != b"\x7fELF" or data[18] != 183:
        stop("this Mesa driver is damaged or not for arm64")
    home = f"{D}mesa-{m[1].decode()}"
    work = SHOTS + "extract_mesa"
    shutil.rmtree(work, ignore_errors=True)
    os.mkdir(work)
    open(work + "/libvulkan_broadcom.so", "wb").write(data)
    icd = {"file_format_version": "1.0.0", "ICD": {"library_path": home + "/libvulkan_broadcom.so", "api_version": "1.3.0"}}
    json.dump(icd, open(work + "/icd.json", "w"))
    root("rm", "-rf", home)
    root("mv", work, home)
    root("chmod", "-R", "a+rX", home)
    missing = sp.run(["ldd", home + "/libvulkan_broadcom.so"], capture_output=True, text=True).stdout
    if "not found" in missing:
        stop("libraries missing: " + ", ".join(l.split()[0] for l in missing.splitlines() if "not found" in l))
    os.remove(z)


def install():
    if running():
        stop("close the game first")
    for z in glob.glob(SHOTS + "*.zip"):
        if not zipfile.is_zipfile(z):
            continue
        with zipfile.ZipFile(z) as f:
            driver = [n for n in f.namelist() if n.endswith("libvulkan_broadcom.so")]
            if driver:
                install_mesa(z, f.read(driver[0]))
                continue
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
    print("Mesa drivers:", ", ".join(v + (" (draws only)" if draws_only(v) else "") for v in mesas()) or "the system's only")
    print("OK")


def slot1_states():
    """The save states of slot 1, newest first, as {serial: file}."""
    folder = "sstates"
    try:
        m = re.search(r"^Savestates\s*=\s*(.+)$", open(DATA + "inis/PCSX2.ini").read(), re.M)
        folder = m[1].strip() if m else folder
    except OSError:
        pass
    found = {}
    for p in sorted(glob.glob(os.path.join(DATA, folder, "* (*).01.p2s")), key=os.path.getmtime, reverse=True):
        found.setdefault(os.path.basename(p).split(" (")[0], p)
    return found


def store(name, serial, rom, src):
    os.makedirs(AUTO + "states", exist_ok=True)
    shutil.copy2(src, f"{AUTO}states/{name}.p2s")
    json.dump({"serial": serial, "rom": rom}, open(f"{AUTO}states/{name}.json", "w"))


def keep_state(name):
    if running():
        stop("close the game first")
    if not re.fullmatch(r"[\w-]+", name):
        stop("NAME takes letters, digits, - and _")
    log = read_log()
    serial = re.findall(r"Serial: (\S+)", log)
    rom = re.findall(r"isoFile open ok: (.+)", log)
    if not serial or not rom:
        stop("the log of the last game was not found")
    src = slot1_states().get(serial[-1])
    if not src:
        stop(f"no save state in slot 1 for {serial[-1]}: press Select + R1 in the game")
    store(name, serial[-1], rom[-1].strip(), src)
    list_states()


def words(title):
    roman = {"ii": "2", "iii": "3", "iv": "4", "v": "5"}
    return [roman.get(w, w) for w in re.findall(r"[a-z0-9]+", title.lower().replace("'", ""))]


def adopt(*wanted):
    if running():
        stop("close the game first")
    index = next(iter(glob.glob(D + "*/usr/**/GameIndex.yaml", recursive=True)), "")
    if not index:
        stop("GameIndex.yaml was not found")
    names = dict(re.findall(r'^([A-Z]{4}-\d{5}):[^\n]*\n(?:  [^\n]*\n)*?  name: "?([^"\n]+)', open(index, encoding="utf-8").read(), re.M))
    states = slot1_states()
    roms = [os.path.join(p, f) for p, _, fs in os.walk(ROMS) for f in fs if f.lower().endswith((".chd", ".iso", ".cso", ".zso", ".bin"))]
    for w in wanted:
        name, _, title = w.partition("=")
        if not re.fullmatch(r"[\w-]+", name) or not words(title):
            stop(f"expected NAME=TITLE, not {w}")
        fits = lambda text: set(words(title)) <= set(words(text))
        serials = [x for x in states if fits(names.get(x, ""))]
        games = sorted(p for p in roms if fits(os.path.basename(p)))
        if not serials:
            print(f"{name}: no save state in slot 1 (press Select + R1 in the game)")
        elif len(games) != 1:
            print(f"{name}: " + ("no game file with this title" if not games else "several game files: " + ", ".join(os.path.basename(g) for g in games)))
        else:
            store(name, serials[0], games[0], states[serials[0]])
    list_states()


def list_states():
    for p in sorted(glob.glob(AUTO + "states/*.p2s")):
        info = json.load(open(p[:-4] + ".json"))
        when = time.strftime("%d %b %H:%M", time.localtime(os.path.getmtime(p)))
        print(f"{os.path.basename(p)[:-4]:14} saved {when}  {os.path.basename(info.get('rom', info['serial']))}")
    print("OK")


def train(spec, *names):
    if running():
        stop("close the game first")
    build, *flags = spec.split("+")
    if set(flags) - {"mesa"} or (flags and not mesas()):
        stop("only +mesa can follow the build, with a Mesa driver of ours installed")
    if build not in builds():
        stop(f"build {build} is not installed ({', '.join(builds())})")
    if b"__llvm_profile" not in open(f"{D}{build}/usr/bin/armsx2-qt", "rb").read():
        stop(f"build {build} does not record profiles")
    runs = []
    for n in names:
        if not os.path.isfile(f"{AUTO}states/{n}.p2s"):
            stop(f"no state {n}")
        info = json.load(open(f"{AUTO}states/{n}.json"))
        if not os.path.isfile(info.get("rom", "")):
            stop(f"state {n} does not know its game: play it, press Select + R1, and keep it again")
        runs.append(dict(info, label=n, state=n, build=build, options=flags, mesa=mesas()[-1] if flags else "", round=1))
    shutil.rmtree(PROFILES, ignore_errors=True)
    os.makedirs(PROFILES)
    plan = {"name": f"TRAIN_{time.strftime('%m%d_%H%M')}", "train": True, "configs": [spec], "runs": runs}
    json.dump(plan, open(PLAN, "w"), indent=1)
    print(f"{len(runs)} recordings, about {max(1, round(len(runs) * (TRAIN_SECONDS + 15) / 60))} minutes: {' '.join(names)}")
    print("Now launch any PS2 game from EmulationStation and leave the gamepad alone. It will be slow.")
    print("OK")


def look(name, spec):
    bench(name, 1, "LOOK=" + spec)
    plan = json.load(open(PLAN))
    plan.update(name=f"LOOK_{name if ',' not in name else 'SEVERAL'}_{time.strftime('%m%d_%H%M')}", look=True)
    json.dump(plan, open(PLAN, "w"), indent=1)
    print(f"This takes about {2 * len(plan['runs'])} minutes in all.")


def bench(names, rounds, *configs):
    if running():
        stop("close the game first")
    states = []
    for n in names.split(","):
        try:
            info = json.load(open(f"{AUTO}states/{n}.json"))
        except OSError:
            info = {}
        if not os.path.isfile(f"{AUTO}states/{n}.p2s") or not os.path.isfile(info.get("rom", "")):
            print(f"Left out: {n} (play it, press Select + R1, leave, then: ps2auto.py state {n})")
        else:
            states.append(dict(info, state=n))
    if not states:
        stop("no state to run")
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
        if "mesa" in flags and not mesas():
            stop("no Mesa driver of ours is installed")
        labels.append(label)
        runs.append({"label": label, "build": build, "options": flags, "mesa": mesas()[-1] if "mesa" in flags else ""})
    order = []
    for st in states:
        for i in range(int(rounds)):
            turn = runs[i % len(runs):] + runs[:i % len(runs)]
            order += [dict(r, round=i + 1, **st) for r in (turn[::-1] if i % 2 else turn)]
    if not order:
        stop("nothing to run")
    plan = {"name": f"{states[0]['state'] if len(states) == 1 else 'BENCH'}_{time.strftime('%m%d_%H%M')}", "configs": configs, "runs": order}
    json.dump(plan, open(PLAN, "w"), indent=1)
    print(f"{len(order)} runs, about {max(1, round(len(order) * RUN_SECONDS / 60))} minutes: "
          + ", ".join(f"{st['state']} ({' '.join(r['label'] for r in order if r['state'] == st['state'])})" for st in states))
    print("Now launch any PS2 game from EmulationStation and leave the gamepad alone.")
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


def profile_time():
    return max((os.stat(p).st_mtime_ns for p in glob.glob(PROFILES + "*.profraw")), default=0)


class Pine:
    """The emulator's control socket; tools/gsctl.py in the sources documents it."""

    def __init__(self):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.settimeout(15)
        self.s.connect(os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "pcsx2.sock"))

    def read(self, n):
        b = b""
        while len(b) < n:
            part = self.s.recv(n - len(b))
            if not part:
                raise OSError("the control socket was closed")
            b += part
        return b

    def ask(self, op, *texts, number=None):
        body = bytes([op]) + (b"" if number is None else struct.pack("<I", number))
        for t in texts:
            body += struct.pack("<I", len(t.encode())) + t.encode()
        self.s.sendall(struct.pack("<I", len(body) + 4) + body)
        reply = self.read(struct.unpack("<I", self.read(4))[0] - 4)
        if reply[0] != 0:
            raise OSError(f"the emulator refused command {op:#x}")
        return json.loads(reply[5:].rstrip(b"\0"))

    def stats(self):
        return self.ask(0x10)

    def gs(self, key, value=None):
        return self.ask(0x15, "EmuCore/GS", key)["effective"] if value is None else self.ask(0x12, "EmuCore/GS", key, value)


def follow(pine, seconds, skip=0.0):
    """The mean of the statistics over some seconds."""
    time.sleep(skip)
    end, got = time.time() + seconds, []
    while time.time() < end:
        got.append(pine.stats())
        time.sleep(0.5)
    keys = ("fps", "gpu_ms_avg", "gs_thread_ms", "prims", "draws", "draw_calls", "render_passes", "barriers", "texture_copies")
    return {k: statistics.mean(g[k] for g in got) for k in keys}


def line_of(label, m):
    return (f"{label:16}{m['fps']:6.1f}{m['gpu_ms_avg']:8.1f}{m['gs_thread_ms']:7.1f}{m['prims']:8.0f}{m['draws']:7.0f}"
            f"{m['draw_calls']:7.0f}{m['render_passes']:8.0f}{m['barriers']:6.0f}{m['texture_copies']:8.0f}")


def inspect(plan, tag):
    """Follows the scene, tries settings in it, and keeps the draws of its last whole frame."""
    pine = Pine()
    rows = [f"{'':16}{'fps':>6}{'GPU ms':>8}{'GS ms':>7}{'prims':>8}{'draws':>7}{'calls':>7}{'passes':>8}{'bar':>6}{'copies':>8}"]
    for t in range(0, LOOK_SECONDS, 5):
        rows.append(line_of(f"{t:3} s", follow(pine, 5)))
    for label, change in TRIES:
        if change:
            before = pine.gs(change[0])
            pine.gs(*change)
        rows.append(line_of(label, follow(pine, TRY_SECONDS - 2, 2)))
        if change:
            pine.gs(change[0], before)
    table = DATA + "logs/gs_drawlog.csv"
    if os.path.exists(table):
        os.remove(table)
    pine.gs("DumpDrawLog", "true")
    time.sleep(1.5)
    pine.gs("DumpDrawLog", "false")
    for _ in range(20):
        time.sleep(0.5)
        if os.path.exists(table) and time.time() - os.path.getmtime(table) > 1:
            break
    draws = list(csv.reader(open(table)))
    frames = sorted({int(d[0]) for d in draws[1:]})[1:-1][-2:]
    with open(tag + "_draws.txt", "w") as f:
        csv.writer(f, lineterminator="\n").writerows([draws[0]] + [d for d in draws[1:] if int(d[0]) in frames])
    rows.append(f"Draws kept: {sum(int(d[0]) in frames for d in draws[1:])} of frames {frames}")
    dump = pine.ask(0x14, tag, number=2)["path"]
    for _ in range(60):
        if dump and os.path.exists(dump):
            rows.append(f"Dump: {dump}, {os.path.getsize(dump) / 1e6:.1f} MB")
            break
        time.sleep(0.5)
    else:
        rows.append("No dump was written")
    return rows


def change_settings(changes):
    """Changes the emulator's settings for one run; returns the settings file as it was."""
    if os.path.exists(INI + ".ps2auto"):  # an earlier session was cut short
        shutil.copy2(INI + ".ps2auto", INI)
    text = open(INI).read()
    shutil.copy2(INI, INI + ".ps2auto")
    lines = text.split("\n")
    for section, key, value in changes:
        head = f"[{section}]"
        if head not in lines:
            lines.append(head)
        at = lines.index(head) + 1
        end = next((i for i in range(at, len(lines)) if lines[i].startswith("[")), len(lines))
        kept = [x for x in lines[at:end] if not re.match(re.escape(key) + r"\s*=", x)]
        lines[at:end] = [f"{key} = {value}"] + kept
    open(INI, "w").write("\n".join(lines))
    return text


def one_run(plan, r, argv):
    """Returns (windows, problem). problem 'left' means the game was closed by hand."""
    on = set(r["options"])
    env = dict(os.environ, PS2AUTO="1", ARMSX2_BUILD=r["build"], ARMSX2_DIRECT=str(int("direct" in on)),
               ARMSX2_MAPCACHE=str(int("nocache" not in on)), V3DV_MAPCACHE_ANSWERS=str(int("noanswers" not in on)))
    env["ARMSX2_MESA"] = r.get("mesa", "")
    if "zquant" in on:
        env["ARMSX2_PS2_Z_QUANTIZATION"] = "1"
    if "twosource" in on:
        env["ARMSX2_DUAL_SOURCE_BLEND"] = "1"
    if "fulltiles" in on:
        env["V3DV_DRAW_TILES"] = "0"
    for f in (LOG, REPORT):
        if os.path.exists(f):
            os.remove(f)
    training = plan.get("train", False)
    argv = argv[: argv.index("--") + 1] + [r["rom"]]
    if training:
        env["LLVM_PROFILE_FILE"] = PROFILES + "armsx2-%m.profraw"  # every run adds to the same file
        before = profile_time()
    extra = ["-unlimited"] if "unlimited" in on else []
    changes = [("EmuCore", "EnablePINE", "true")] * bool(plan.get("look")) + [("EmuCore/GS", "CoalesceRenderPasses", "true")] * ("merge" in on)
    settings, rows = change_settings(changes) if changes else None, []
    tag = f"{SHOTS}AUTO_{plan['name']}_{r['state']}_{r['round']}{r['label']}"
    p = sp.Popen([D + "armsx2.sh", "-statefile", f"{AUTO}states/{r['state']}.p2s", *extra, *argv], env=env)
    start, windows, problem, loaded = time.time(), [], "", 0
    while p.poll() is None and time.time() - start < LIMIT + 60 * training:
        time.sleep(1)
        if plan.get("look"):
            if "Loading GS" in read_log():
                time.sleep(2)
                try:
                    rows = inspect(plan, tag)
                except (OSError, ValueError, KeyError, IndexError) as e:
                    problem = f"looking failed: {type(e).__name__} {e}"
                break
            continue
        if training:
            loaded = loaded or ("Loading GS" in read_log() and time.time())
            if loaded and time.time() - loaded >= TRAIN_SECONDS:
                break
            continue
        windows = perf(read_log())
        if len(windows) == WINDOWS:
            break
    log = read_log()
    if p.poll() is not None:
        problem = "left" if p.returncode == 0 and not problem else problem or f"the emulator stopped by itself (code {p.returncode})"
    else:
        exe = os.readlink(f"/proc/{p.pid}/exe")
        if f"/{r['build']}/" not in exe:
            problem = f"wrong build: {exe}"
        elif f"Serial: {r['serial']}" not in log:
            problem = f"the game is not {r['serial']}"
        elif r.get("mesa") and f"Mesa {r['mesa']}" not in log:
            problem = f"Mesa {r['mesa']} was not used"
        elif "Loading GS" not in log:
            problem = "the save state was not loaded"
        elif len(windows) < WINDOWS and not training and not plan.get("look"):
            problem = "not enough measurements"
        shell(f"DISPLAY=${{DISPLAY:-:0}} scrot -o '{tag}.png'")
        p.send_signal(signal.SIGTERM)
        try:
            p.wait(40 + 60 * training)
        except sp.TimeoutExpired:
            p.kill()
            p.wait()
            problem = problem or "did not close"
        if not problem and (p.returncode != 0 or ("nocache" not in on and not r.get("mesa") and not os.path.exists(REPORT))):
            problem = f"closed, but not cleanly (code {p.returncode})"
        if training and not problem and profile_time() <= before:
            problem = "no profile was written"
        if os.path.exists(LOG):
            shutil.copy(LOG, tag + "_log.txt")
    if settings is not None:
        open(INI, "w").write(settings)
        os.remove(INI + ".ps2auto")
    return windows, problem, rows


def run(argv):
    plan = json.load(open(PLAN))
    os.remove(PLAN)  # so that a problem never repeats at the next launch
    out = f"{SHOTS}AUTO_{plan['name']}.txt"
    fps, notes, bad = {}, [], 0

    def report(done):
        rows = [f"{plan['name']}: {done} of {len(plan['runs'])} runs", *("  " + c for c in plan["configs"])]
        if fps:
            rows += [f"{'':18}{'fps':>7}{'spread':>8}  runs"]
        for label, v in fps.items():
            rows.append(f"{label:18}{statistics.mean(v):7.1f}{max(v) - min(v):8.1f}  {' '.join(f'{x:.1f}' for x in v)}")
        open(out, "w").write("\n".join(rows + notes) + "\n")

    for i, r in enumerate(plan["runs"], 1):
        windows, problem, rows = one_run(plan, r, argv)
        notes += [f"--- {r['state']}"] * bool(rows) + rows
        if problem == "left":
            notes.append("STOP: the game was closed by hand")
            report(i - 1)
            return
        bad += bool(problem)
        problem = problem or ("recorded" if plan.get("train") else "")
        line = f"{i:2} {r['state']} {r['round']}{r['label']}: "
        if len(windows) == WINDOWS:
            fps.setdefault(f"{r['state']} {r['label']}", []).append(statistics.mean(w[0] for w in windows))
            line += " ".join(f"{w[0]:.1f}" for w in windows) + f" fps, GS {windows[-1][2]:.0f}% GPU {windows[-1][4]:.0f}%"
        notes.append(f"{line} {shell('vcgencmd measure_temp')} {shell('vcgencmd get_throttled')} {problem}".rstrip())
        report(i)
        if not plan.get("train") and "the game is not" in problem or "was not loaded" in problem or "wrong build" in problem:
            notes.append("STOP: see the last line")
            report(i)
            return
        time.sleep(2)
    if plan.get("train") and not bad:
        pack = f"{SHOTS}{plan['name']}.profraw.xz"
        shell(f"cat {PROFILES}*.profraw | nice xz -T2 -6 > {pack}")
        notes.append(f"Profile: {pack}, {os.path.getsize(pack) / 1e6:.1f} MB")
    notes.append(f"{bad} run(s) with a problem" if bad else "OK")
    report(len(plan["runs"]))


def main():
    cmd, *args = sys.argv[1:] or ["help"]
    if cmd == "install" and not args:
        install()
    elif cmd == "state" and len(args) == 1:
        keep_state(*args)
    elif cmd == "adopt" and args:
        adopt(*args)
    elif cmd == "states" and not args:
        list_states()
    elif cmd == "train" and len(args) >= 2:
        train(*args)
    elif cmd == "bench" and len(args) >= 3 and args[1].isdigit():
        bench(*args)
    elif cmd == "look" and len(args) == 2:
        look(*args)
    elif cmd == "cancel" and not args:
        if os.path.exists(PLAN):
            os.remove(PLAN)
        print("OK")
    elif cmd == "run":
        run(args)
    else:
        sys.exit(__doc__)


main()
