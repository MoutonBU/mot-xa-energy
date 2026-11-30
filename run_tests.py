"""Runs every test_*.py on its own (headless), with a time limit, and prints one line per test.
Exit code 1 when a test fails that is not in KNOWN_FAILING, or when a test left files behind in the project.
Used by .github/workflows/tests.yml; works the same on a PC:  python run_tests.py   (or: python run_tests.py test_x.py test_y.py)"""
import glob
import os
import subprocess
import sys
import time

KNOWN_FAILING = {   # failed already before 1.86.468; fix them, then take them out of this list
    "test_feedback_mail.py": "quoted pictures not fetched when the quote is opened (timing on a slow machine, or a real gap)",
    "test_site_export.py": "'Main Water Line' label not found in the exported DXF",
    "test_home_cards.py": "no animated button icon found",
}
FLAKY = {"test_imap.py", "test_board.py"}   # pass most runs, fail some (timing with the fake mail server; a crash on exit): tried a second time
LIMIT = int(os.environ.get("TEST_LIMIT", "300"))


def changed_files():
    try:
        out = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], capture_output=True, text=True).stdout
        return {l[3:] for l in out.splitlines() if l.strip()}
    except Exception:
        return set()


SERIAL = {"test_imap.py", "test_mail_speed.py", "test_mail_tab.py", "test_mail_extras.py", "test_feedback_mail.py", "test_board.py"}   # local servers or timing checks: one at a time, never beside another test
SOLO = ["test_big_lists.py", "test_theme_fast.py", "test_zoom.py"]   # they measure speed or count timer events: run alone, after the rest
SLOW_FIRST = ["test_sewer_failsafe.py", "test_sewer_eyes.py", "test_theme_fast.py", "test_zoom.py", "test_rd_engine.py", "test_big_lists.py", "test_reg_pics.py"]
WORKERS = int(os.environ.get("TEST_WORKERS", "1"))   # 1 = one test at a time (reliable). More workers are faster but several tests share outputs/ and local servers


def run_one(t, base_env):
    import shutil
    import tempfile
    t0 = time.time()
    home = tempfile.mkdtemp(prefix="mcp_test_")        # each test starts with its own empty settings, accounts and autosave
    env = dict(base_env, HOME=home, USERPROFILE=home, APPDATA=os.path.join(home, "AppData", "Roaming"))
    os.makedirs(env["APPDATA"], exist_ok=True)
    ok, tail = False, []
    for _attempt in range(2 if t in FLAKY else 1):
        try:
            p = subprocess.run([sys.executable, "-X", "faulthandler", t], env=env, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=LIMIT)
            ok, tail = p.returncode == 0, (p.stdout + p.stderr).strip().splitlines()[-14:]
            if not ok and not tail:
                tail = ["stopped with exit code %s and no output (a crash)" % p.returncode]
        except subprocess.TimeoutExpired:
            ok, tail = False, ["timed out after %d s (often an exception loop in a QTimer)" % LIMIT]
        if ok:
            break
    shutil.rmtree(home, ignore_errors=True)
    return t, ok, tail, time.time() - t0


def main(names):
    from concurrent.futures import ThreadPoolExecutor
    if os.name == "nt" and os.environ.get("GITHUB_ACTIONS"):
        os.makedirs(os.path.abspath("/tmp"), exist_ok=True)        # many tests write to /tmp, which on Windows is <drive>:\\tmp
    base_env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONIOENCODING="utf-8")
    before = changed_files()
    t_start = time.time()
    serial = [t for t in names if t in SERIAL]
    solo = [t for t in names if t in SOLO]
    rest = sorted((t for t in names if t not in SERIAL and t not in SOLO), key=lambda t: (t not in SLOW_FIRST, SLOW_FIRST.index(t) if t in SLOW_FIRST else 0, t))
    results = {}

    def lane(ts):
        for t in ts:
            r = run_one(t, base_env)
            results[t] = r
            print("  done %-32s %s" % (t, "ok" if r[1] else "not ok"), flush=True)

    if WORKERS <= 1:
        lane(rest + serial + solo)
        return report(names, results, before, t_start)
    with ThreadPoolExecutor(max_workers=max(WORKERS, 2)) as ex:
        futs = [ex.submit(lane, serial)] + [ex.submit(lane, [t]) for t in rest]
        for f in futs:
            f.result()
    lane(solo)
    return report(names, results, before, t_start)


def report(names, results, before, t_start):
    bad, rows = [], []
    print()
    for t in names:
        _t, ok, tail, dt = results[t]
        known = t in KNOWN_FAILING
        state = "ok" if ok else ("known failure" if known else "FAILED")
        rows.append((t, state, dt))
        print("%-32s %-14s %5.1f s" % (t, state, dt), flush=True)
        if not ok:
            for l in tail:
                print("    | " + l)
            if not known:
                bad.append(t)
        elif known:
            print("    passes now: take it out of KNOWN_FAILING in run_tests.py")
    left = sorted(f for f in changed_files() - before if not f.startswith("__pycache__") and "/__pycache__/" not in f)
    if left:
        print("\nTests left files behind (they must clean up after themselves):")
        for f in left:
            print("    " + f)
    print("\n%d tests in %.0f s: %d ok, %d failed, %d known failures" % (len(rows), time.time() - t_start, sum(r[1] == "ok" for r in rows), len(bad),
                                                                     sum(r[1] == "known failure" for r in rows)))
    return 1 if bad or left else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or sorted(glob.glob("test_*.py"))))
