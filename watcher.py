#!/usr/bin/env python3
"""GA6 "chart without a CSV" night watcher.

Modes
  python watcher.py login      one-time: opens a browser so YOU sign in to GA6
  python watcher.py watch      poll GA6 every ~30s; when the chart opens, run the agent,
                               publish to GitHub, submit the permalink
  python watcher.py selftest   check gh / git / agent / notifications are ready
  python watcher.py export-state   save login as state.b64 for the GitHub Actions secret

Config (environment variables, or a .env file next to this script)
  GH_REPO      your PUBLIC repo, e.g. avisehgal/ga6-chart   (required)
  NTFY_TOPIC   random topic name for phone alerts via ntfy.sh (recommended)
  AGENT_CMD    command that reads the prompt on stdin; default:
               claude -p --permission-mode bypassPermissions
  GA6_URL      defaults to the GA6 page
  POLL_SECONDS defaults to 30
"""
import json, os, pathlib, re, shutil, subprocess, sys, time, urllib.parse, urllib.request
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

BASE = pathlib.Path(__file__).resolve().parent
PROFILE = BASE / "profile"      # saved GA6 login (keep private, never commit)
JOB = BASE / "job"              # working files for one run (never published as-is)
REPO_DIR = BASE / "repo"        # local clone of GH_REPO
STATUS_SEL = "#q-night-chart-server-status"
MAX_ATTEMPTS = 3


def load_env():
    f = BASE / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env()
GA6_URL = os.environ.get("GA6_URL", "https://exam.sanand.workers.dev/tds-2026-09-ga6")
GH_REPO = os.environ.get("GH_REPO", "")
NTFY = os.environ.get("NTFY_TOPIC", "")
POLL = int(os.environ.get("POLL_SECONDS", "30"))
AGENT_CMD = os.environ.get("AGENT_CMD", "claude -p --permission-mode bypassPermissions")
CI = bool(os.environ.get("GITHUB_ACTIONS"))          # running on GitHub Actions
STATE = BASE / "state.json"                          # saved GA6 login (cookies) - NEVER commit
MAX_MIN = float(os.environ.get("MAX_MINUTES", "0"))  # 0 = run forever
if CI:
    GH_REPO = os.environ.get("GITHUB_REPOSITORY", GH_REPO)
    REPO_DIR = BASE                                  # the checkout is the answer repo


_SCRUB = [(re.compile(r"quizSign=[^&\s\"')]+"), "quizSign=X"), (re.compile(r"email=[^&\s\"')]+"), "email=X"),
          (re.compile(r"[\w.+-]+@ds\.study\.iitm\.ac\.in"), "<email>"), (re.compile(r"v2\.\d{6,}\.[\w%+/=.-]+"), "<sig>")]


def scrub(t):
    t = str(t)
    for rx, r in _SCRUB:
        t = rx.sub(r, t)
    return t


def log(*a):
    print(time.strftime("%H:%M:%S"), *[scrub(x) for x in a], flush=True)


def notify(msg):
    msg = scrub(msg)
    if os.environ.get("TEST_MODE"):
        msg = "[TEST] " + msg
    log("NOTIFY:", msg)
    if not NTFY:
        return
    try:
        req = urllib.request.Request(f"https://ntfy.sh/{NTFY}", data=msg.encode(), method="POST")
        urllib.request.urlopen(req, timeout=10).close()
    except Exception as e:  # alerts are best-effort
        log("ntfy failed:", e)


def launch(p, headless=True):
    if CI:  # fresh browser + saved cookies from the GA6_STATE secret
        b = p.chromium.launch(headless=True, args=["--no-sandbox"])
        return b.new_context(storage_state=str(STATE), viewport={"width": 1280, "height": 900})
    # Real Chrome if installed (Google sign-in dislikes automation), else bundled Chromium.
    kw = dict(user_data_dir=str(PROFILE), headless=headless,
              args=["--disable-blink-features=AutomationControlled"],
              ignore_default_args=["--enable-automation"], viewport={"width": 1280, "height": 900})
    try:
        return p.chromium.launch_persistent_context(channel="chrome", **kw)
    except Exception:
        return p.chromium.launch_persistent_context(**kw)


# ---------------------------------------------------------------- page helpers
def read_status(page):
    """Return (is_open, status_text, chart_href or None). Raises PWTimeout if page isn't the GA6 page."""
    for i in range(3):  # retry if another navigation (login redirect, reload) interrupts
        try:
            page.goto(GA6_URL, wait_until="domcontentloaded", timeout=30000)
            break
        except Exception:
            if i == 2:
                raise
            page.wait_for_timeout(3000)
    page.wait_for_selector(STATUS_SEL, state="attached", timeout=20000)
    btn = page.get_by_role("button", name="Refresh status")
    if btn.count():
        try:
            btn.first.click(timeout=3000)
            page.wait_for_timeout(1500)
        except PWTimeout:
            pass
    text = page.locator(STATUS_SEL).first.inner_text().strip()
    link = page.locator('a:has-text("Open your chart")').first
    href = link.get_attribute("href") if link.count() else None
    closed = "no chart currently available" in text.lower()
    return (not closed), text, href


def submit_link(page, permalink):
    page.goto(GA6_URL, wait_until="domcontentloaded", timeout=30000)
    box = page.locator('input[placeholder*="github.com/user/repo"]')
    box.first.wait_for(state="attached", timeout=20000)
    box.first.evaluate("(el,v)=>{el.value=v;el.dispatchEvent(new Event('input',{bubbles:true}));"
                       "el.dispatchEvent(new Event('change',{bubbles:true}))}", permalink)
    page.get_by_role("button", name="Submit and grade").first.evaluate("el=>el.click()")
    page.wait_for_timeout(8000)
    ok = page.get_by_text("Correct!", exact=True).first
    bad = page.get_by_text(re.compile("Incorrect"), exact=False).first
    verdict = "unknown"
    try:
        if ok.is_visible():
            verdict = "correct"
        elif bad.is_visible():
            verdict = "incorrect"
    except Exception:
        pass
    page.screenshot(path=str(JOB / "submit.png"))
    return verdict


# ---------------------------------------------------------------- chart capture
def capture_chart(ctx, chart_url):
    """Open the chart and dump everything an agent could need (text, DOM, network, screenshot)."""
    net = JOB / "net"
    net.mkdir(parents=True, exist_ok=True)
    page = ctx.new_page()
    seen = []

    def on_resp(r):
        try:
            ct = r.headers.get("content-type", "")
            if any(t in ct for t in ("json", "javascript", "text", "csv", "svg")):
                body = r.text()
                name = re.sub(r"\W+", "_", urllib.parse.urlparse(r.url).path)[-60:] or "root"
                (net / f"{len(seen):03d}_{name}.txt").write_text(f"URL: {r.url.split('?')[0]}\n\n{body}")
                seen.append(r.url)
        except Exception:
            pass

    page.on("response", on_resp)
    page.goto(chart_url, wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(3000)
    (JOB / "chart_page.html").write_text(page.content())
    (JOB / "chart_text.txt").write_text(page.inner_text("body"))
    page.screenshot(path=str(JOB / "chart.png"), full_page=True)
    log(f"captured chart: {len(seen)} network bodies")
    return page


# ---------------------------------------------------------------- agent + publish
def run_agent(feedback=""):
    prompt = (BASE / "agent_prompt.md").read_text()
    if feedback:
        prompt += f"\n\n## Previous attempt feedback\n{feedback}\n"
    for f in ("report.json", "README.md", "extract.txt"):
        (JOB / f).unlink(missing_ok=True)
    log("running agent...")
    r = subprocess.run(AGENT_CMD, shell=True, input=prompt, text=True, cwd=str(JOB),
                       capture_output=True, timeout=20 * 60)
    (JOB / "agent_log.txt").write_text((r.stdout or "") + "\n--- stderr ---\n" + (r.stderr or ""))
    log("agent exit", r.returncode)


FORBIDDEN = [r"quizSign", r"questionData\?", r"[\w.+-]+@ds\.study\.iitm\.ac\.in", r"v2\.\d{6,}\.", r"ghp_\w+", r"github_pat_\w+"]


def validate():
    for f in ("report.json", "README.md", "extract.txt"):
        if not (JOB / f).exists() or not (JOB / f).read_text().strip():
            raise ValueError(f"{f} missing/empty")
        txt = (JOB / f).read_text()
        for pat in FORBIDDEN:
            if re.search(pat, txt):
                raise ValueError(f"{f} contains forbidden secret-like text: {pat}")
    d = json.loads((JOB / "report.json").read_text())
    if not isinstance(d.get("assignment"), str) or not d["assignment"]:
        raise ValueError("report.json: assignment must be a non-empty string")
    v = d.get("values")
    if not isinstance(v, dict) or not v:
        raise ValueError("report.json: values must be a non-empty object")
    for k, x in v.items():
        if not re.fullmatch(r"D\d+", k) or isinstance(x, bool) or not isinstance(x, int):
            raise ValueError(f"report.json: bad entry {k!r}: {x!r} (need Dnn -> whole-dollar int)")
    return d


def sh(*cmd, cwd=None):
    return subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def publish():
    if not (REPO_DIR / ".git").exists():
        sh("gh", "repo", "clone", GH_REPO, str(REPO_DIR))
    if CI:
        sh("git", "config", "user.email", "ga6-agent@users.noreply.github.com", cwd=REPO_DIR)
        sh("git", "config", "user.name", "ga6-agent", cwd=REPO_DIR)
    sh("git", "pull", "--rebase", "--autostash", cwd=REPO_DIR)
    for f in ("report.json", "README.md", "extract.txt"):
        shutil.copy(JOB / f, REPO_DIR / f)
    sh("git", "add", "report.json", "README.md", "extract.txt", cwd=REPO_DIR)
    status = sh("git", "status", "--porcelain", cwd=REPO_DIR)
    if status:
        sh("git", "commit", "-m", f"GA6 chart extraction {time.strftime('%Y-%m-%d %H:%M:%S')}", cwd=REPO_DIR)
        sh("git", "push", cwd=REPO_DIR)
    sha = sh("git", "rev-parse", "HEAD", cwd=REPO_DIR)
    permalink = f"https://github.com/{GH_REPO}/blob/{sha}/report.json"
    raw = f"https://raw.githubusercontent.com/{GH_REPO}/{sha}/report.json"
    for _ in range(12):  # wait until the commit is publicly readable
        try:
            if json.loads(urllib.request.urlopen(raw, timeout=10).read()) == json.loads((JOB / "report.json").read_text()):
                return permalink
        except Exception:
            pass
        time.sleep(5)
    raise RuntimeError("commit not publicly readable (is the repo PUBLIC?)")


def mark_done():
    """Commit DONE.txt so later scheduled runs exit immediately."""
    if os.environ.get("TEST_MODE"):
        return  # a test run must never stop the real watcher
    try:
        (REPO_DIR / "DONE.txt").write_text("answered correctly " + time.strftime("%Y-%m-%d %H:%M:%S") + "\n")
        sh("git", "add", "DONE.txt", cwd=REPO_DIR)
        sh("git", "commit", "-m", "GA6 done", cwd=REPO_DIR)
        sh("git", "push", cwd=REPO_DIR)
    except Exception as e:
        log("mark_done failed:", e)


def handle_open(ctx, page, chart_href):
    JOB.mkdir(exist_ok=True)
    chart_url = urllib.parse.urljoin(GA6_URL, chart_href)
    (JOB / "chart_url.txt").write_text(chart_url)  # local only; contains your signed token
    notify("GA6 chart window OPEN - agent starting")
    cp = capture_chart(ctx, chart_url)
    cp.close()
    feedback = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            run_agent(feedback)
            validate()
            link = publish()
            verdict = submit_link(page, link)
            log(f"attempt {attempt}: {link} -> {verdict}")
            notify(f"GA6 attempt {attempt}: {verdict}\n{link}")
            if verdict == "correct":
                mark_done()
                return True
            feedback = (f"Attempt {attempt} was graded '{verdict}'. Re-check the chart carefully "
                        "(hover values, units, date codes) and fix report.json. Previous values:\n"
                        + (JOB / "report.json").read_text())
        except Exception as e:
            log("attempt failed:", repr(e))
            notify(f"GA6 attempt {attempt} error: {e}")
            feedback = f"Attempt {attempt} failed with: {e}"
        # stop retrying if the window has closed meanwhile
        try:
            still, _, _ = read_status(page)
            if not still:
                notify("Window closed; stopping.")
                return False
        except Exception:
            pass
    return False


# ---------------------------------------------------------------- modes
def cmd_login():
    with sync_playwright() as p:
        ctx = launch(p, headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(GA6_URL)
        input("Sign in to GA6 in the opened window until you can see the questions, then press Enter here...")
        page.wait_for_timeout(3000)
        try:
            _, text, _ = read_status(page)
            print("OK, login saved. Status reads:", text)
        except Exception as e:
            print("Could not read the GA6 questions page. Login probably not finished:", repr(e)[:200])
            print("Run `python watcher.py login` again.")
        finally:
            ctx.close()


def cmd_export_state():
    """Save the GA6 login as state.json + state.b64 for the GitHub secret GA6_STATE."""
    import base64
    with sync_playwright() as p:
        ctx = launch(p, headless=True)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        _, text, _ = read_status(page)
        ctx.storage_state(path=str(STATE))
        ctx.close()
    (BASE / "state.b64").write_text(base64.b64encode(STATE.read_bytes()).decode())
    print("Saved state.b64 (status read:", text + "). Treat it like a password.")


def cmd_watch():
    if not GH_REPO:
        sys.exit("Set GH_REPO=youruser/yourrepo (public) first")
    if (REPO_DIR / "DONE.txt").exists():
        log("DONE.txt present - nothing to do")
        return
    deadline = time.time() + MAX_MIN * 60 if MAX_MIN else None
    done, last_err = False, 0
    with sync_playwright() as p:
        ctx = launch(p, headless=True)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        if not CI:
            notify("GA6 watcher started")
        while not done:
            if deadline and time.time() > deadline:
                log("time limit reached; exiting so the next scheduled run continues")
                break
            try:
                is_open, text, href = read_status(page)
                log("status:", text[:80])
                if is_open and href:
                    done = handle_open(ctx, page, href)
                    if not done:
                        time.sleep(POLL)
                        continue
            except Exception as e:
                log("poll error:", repr(e)[:200])
                if time.time() - last_err > 1800:  # alert at most every 30 min
                    notify(f"GA6 watcher problem (login expired?): {repr(e)[:150]}")
                    last_err = time.time()
            if not done:
                time.sleep(POLL)
        if done:
            notify("GA6 watcher finished (correct answer submitted).")
        ctx.close()


def cmd_selftest():
    ok = True
    for name, cmd in (("git", "git --version"), ("gh auth", "gh auth status"), ("agent", AGENT_CMD.split()[0] + " --version")):
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
        print(("OK  " if r.returncode == 0 else "FAIL"), name)
        ok &= r.returncode == 0
    print("GH_REPO:", GH_REPO or "NOT SET")
    ok &= bool(GH_REPO)
    notify("GA6 selftest: phone alerts work")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    {"login": cmd_login, "watch": cmd_watch, "selftest": cmd_selftest, "export-state": cmd_export_state}.get(
        sys.argv[1] if len(sys.argv) > 1 else "", lambda: sys.exit(__doc__))()
