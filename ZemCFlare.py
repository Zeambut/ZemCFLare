"""
===========================================
  Cloudflare API Key Bot (Stealth Edition)
===========================================


Menggunakan Playwright + playwright-stealth
untuk anti-detection yang kuat terhadap
Cloudflare Turnstile / captcha.


SETUP:
  1. pip install playwright playwright-stealth rich
  2. playwright install chromium
  3. Buat file akun.txt (format: email:password)
  4. python cloudflare_bot.py


Output: API-Key.txt
"""


import asyncio
import os
import re
import sys
import io
import time


from playwright.async_api import async_playwright
from playwright_stealth import Stealth


# Force UTF-8 output for Windows terminal
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")


# Rich — lightweight imports
try:
    from rich.console import Console
    from rich.panel import Panel
    from rich import box
    from rich.live import Live
    from rich.table import Table
    import threading
    from datetime import datetime
    import urllib.request
    import json
    HAS_RICH = True
except ImportError:
    HAS_RICH = False


console = Console(highlight=False, force_terminal=True) if HAS_RICH else None


# ── Log Buffer (for Live dashboard) ──────────────────────
import collections
_log_buffer: collections.deque = collections.deque(maxlen=10)
_live_mode: bool = False



# ── Config ──────────────────────────────────────────────
WORKSPACE = os.path.dirname(os.path.abspath(__file__))
DELAY_BETWEEN_ACCOUNTS = 3  # detik antar akun (lebih aman dari detection)


# Browser args — aggressive stealth
BROWSER_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--no-sandbox",
    "--disable-dev-shm-usage",
    "--disable-extensions",
    "--disable-background-networking",
    "--disable-sync",
    "--no-first-run",
    "--autoplay-policy=no-user-gesture-required",
    "--disable-infobars",
    "--disable-component-update",
    "--disable-default-apps",
    "--no-default-browser-check",
    "--disable-features=site-per-process",
    "--incognito",
    "--disable-gpu",
    "--disable-datasaver",
    "--disable-ipc-flooding-protection",
    "--lang=en-US,en",
]


# ── Banner ──────────────────────────────────────────────
BANNER = """
   ╔═══════════════════════════════════════════════════╗
   ║   ██████╗██╗   ██╗██████╗ ██╗ ██████╗██╗     ███████╗  ║
   ║  ██╔════╝╚██╗ ██╔╝██╔══██╗██║██╔════╝██║     ██╔════╝  ║
   ║  ██║      ╚████╔╝ ██████╔╝██║██║     ██║     ███████╗  ║
   ║  ██║       ╚██╔╝  ██╔══██╗██║██║     ██║     ╚════██║  ║
   ║  ╚██████╗   ██║   ██║  ██║██║╚██████╗███████╗███████║  ║
   ║   ╚═════╝   ╚═╝   ╚═╝  ╚═╝╚═╝ ╚═════╝╚══════╝╚══════╝  ║
   ║         A P I   K E Y   B O T   v3.0              ║
   ║         Stealth Edition  •  Playwright             ║
   ╚═══════════════════════════════════════════════════╝
"""


# ── Print helpers ───────────────────────────────────────
def fast_print(text, style=None):
    if _live_mode:
        _log_buffer.append((text, style))
    elif console:
        console.print(text, style=style)
    else:
        print(text)


def step(icon, text, detail=""):
    msg = f"  {icon}  {text}"
    if detail:
        msg += f"  ({detail})"
    fast_print(msg)


def ok(text):
    fast_print(f"  ✅  {text}", style="bold green")


def fail(text):
    fast_print(f"  ❌  {text}", style="bold red")


def info(text):
    fast_print(f"  ℹ️   {text}", style="bright_blue")


def rule(char="─", width=60):
    if not _live_mode:
        fast_print(f"  {char * width}", style="dim")


def print_banner():
    if console:
        console.print(Panel(BANNER, border_style="bright_cyan", padding=(0, 0)))
    else:
        print(BANNER)



# ── Dashboard Infrastructure ────────────────────────────
def get_public_ip():
    """Mengambil IP publik yang sedang digunakan."""
    services = [
        ("https://api.ipify.org?format=json", lambda d: d.get("ip", "Unknown")),
        ("https://httpbin.org/ip", lambda d: d.get("origin", "Unknown")),
        ("https://ipinfo.io/json", lambda d: d.get("ip", "Unknown")),
    ]
    for url, parser in services:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read())
                return parser(data)
        except Exception:
            continue
    return "Unknown"


def get_stage_percentage(status: str) -> int:
    """Map status text to a percentage for progress bar."""
    s = status.lower()
    if "selesai" in s or "berhasil" in s:
        return 100
    if "confirm" in s:
        return 95
    if "copy" in s or "credentials" in s:
        return 90
    if "create token" in s:
        return 85
    if "review" in s:
        return 80
    if "centang" in s or "checkbox" in s:
        return 70
    if "ai & machine" in s:
        return 65
    if "api token" in s:
        return 60
    if "account id" in s:
        return 50
    if "dashboard" in s or "cloudflare" in s:
        return 40
    if "google" in s:
        return 30
    if "email" in s:
        return 20
    if "login" in s or "menuju" in s:
        return 10
    return 0


class DashboardState:
    def __init__(self, total_accounts, num_workers=2, public_ip="Unknown"):
        self.lock = threading.Lock()
        self.public_ip = public_ip
        self.total_accounts = total_accounts
        self.completed_count = 0
        self.success_count = 0
        self.failed_count = 0
        self.start_time = time.time()
        self.results = []
        # Per-worker state
        self.workers = {}
        for i in range(1, num_workers + 1):
            self.workers[i] = {"status": "Idle", "email": "", "percentage": 0, "index": 0}

    def update_worker(self, worker_id, status, email="", index=0):
        with self.lock:
            if worker_id not in self.workers:
                self.workers[worker_id] = {"status": "", "email": "", "percentage": 0, "index": 0}
            self.workers[worker_id]["status"] = status
            if email:
                self.workers[worker_id]["email"] = email
            if index:
                self.workers[worker_id]["index"] = index
            pct = get_stage_percentage(status)
            if pct > self.workers[worker_id].get("percentage", 0):
                self.workers[worker_id]["percentage"] = pct

    def finish_worker(self, worker_id, success, email="", api_key="", account_id="", error_msg=""):
        with self.lock:
            self.completed_count += 1
            if success:
                self.success_count += 1
                self.results.append({
                    "email": email,
                    "success": True,
                    "account_id": account_id,
                    "api_key": api_key,
                    "timestamp": datetime.now().strftime("%H:%M:%S"),
                })
            else:
                self.failed_count += 1
                self.results.append({
                    "email": email,
                    "success": False,
                    "error": error_msg,
                    "timestamp": datetime.now().strftime("%H:%M:%S"),
                })
            if worker_id in self.workers:
                self.workers[worker_id]["status"] = "[grey50]Idle (Selesai)[/grey50]"
                self.workers[worker_id]["email"] = ""
                self.workers[worker_id]["percentage"] = 0
                self.workers[worker_id]["index"] = 0


def generate_layout(state: DashboardState) -> Panel:
    elapsed = int(time.time() - state.start_time)
    percent = (state.completed_count / state.total_accounts * 100) if state.total_accounts > 0 else 0
    filled = int(20 * state.completed_count // state.total_accounts) if state.total_accounts > 0 else 0
    bar = "\u2588" * filled + "\u2591" * (20 - filled)

    lines = []
    with state.lock:
        for wid, data in sorted(state.workers.items()):
            status_text = data["status"]
            if "Idle" in status_text or not status_text:
                lines.append(
                    f"  [grey50]\u00bb[/grey50] [grey50]WORKER-{wid:<2}[/grey50] [grey30]Idle (Menunggu antrean...)[/grey30]"
                )
                continue

            pct = data.get("percentage", 0)
            filled_w = pct // 10
            bar_w = "\u2588" * filled_w + "\u2591" * (10 - filled_w)

            name = data["email"] if data["email"] else f"WORKER-{wid}"
            idx = data.get("index", 0)
            lines.append(
                f"  [bold yellow]\u00bb[/bold yellow] [yellow]WORKER-{wid:<2}[/yellow] "
                f"Akun {idx}/{state.total_accounts} {name:<25} | [[yellow]{bar_w}[/yellow]] {pct:>3}% "
                f"[cyan]({status_text})[/cyan]"
            )

    accounts_str = "\n".join(lines) if lines else "  (Belum ada proses berjalan)"

    # Build log section from buffer
    log_lines = []
    for text, style in _log_buffer:
        if style:
            log_lines.append(f"  {text}")
        else:
            log_lines.append(f"  {text}")
    log_str = "\n".join(log_lines) if log_lines else "  [grey30]Menunggu aktivitas...[/grey30]"

    content = (
        f"[bold cyan]\u26a1 CLOUDFLARE API KEY BOT v3.0 \u2014 LIVE DASHBOARD[/bold cyan]  "
        f"[magenta]Elapsed: {elapsed}s[/magenta]\n"
        f"[bold white]\U0001f310 IP Address   :[/bold white] [bold green]{state.public_ip}[/bold green]\n"
        f"[grey30]\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500[/grey30]\n"
        f"Overall: [[green]{bar}[/green]] {percent:.1f}% ({state.completed_count}/{state.total_accounts}) "
        f"| [green]\u2714 {state.success_count}[/green] | [red]\u2718 {state.failed_count}[/red]\n"
        f"[grey30]\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500[/grey30]\n"
        f"{accounts_str}\n"
        f"[grey30]\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500[/grey30]\n"
        f"[bold bright_white]  \U0001f4dc LOG:[/bold bright_white]\n"
        f"{log_str}"
    )

    return Panel(content, border_style="cyan", title="[bold white]DASHBOARD AUTOMATION[/bold white]")


# ── Account Reader ──────────────────────────────────────

def read_accounts(file_path):
    """Baca akun dari akun.txt (format: email:password)"""
    accounts = []
    if not os.path.exists(file_path):
        return accounts
    with open(file_path, "r", encoding="utf-8") as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if ":" not in line:
                step("⚠", f"Line {line_num}: format salah, skip")
                continue
            email, password = line.split(":", 1)
            email, password = email.strip(), password.strip()
            if email and password:
                accounts.append((email, password))
    return accounts


# ── Clipboard Helpers ───────────────────────────────────
async def setup_clipboard_hook(page):
    """Intercept clipboard untuk capture teks"""
    await page.evaluate("""() => {
        window.__copiedText = '';
        if (navigator.clipboard) {
            const _wt = navigator.clipboard.writeText.bind(navigator.clipboard);
            navigator.clipboard.writeText = async (t) => { window.__copiedText = t; return _wt(t); };
        }
        const _ec = document.execCommand.bind(document);
        document.execCommand = (cmd, ...args) => {
            if (cmd === 'copy') {
                const s = window.getSelection();
                if (s) window.__copiedText = s.toString();
            }
            return _ec(cmd, ...args);
        };
    }""")


async def get_copied_text(page):
    """Ambil teks terakhir yang di-copy"""
    return await page.evaluate("window.__copiedText || ''")


# ── Captcha Detection ───────────────────────────────────
async def detect_captcha(page):
    """Deteksi Cloudflare Turnstile / captcha"""
    return await page.evaluate("""() => {
        const turnstileFrame = document.querySelector(
            'iframe[src*="turnstile"], iframe[src*="challenges.cloudflare"], iframe[src*="captcha"]'
        );
        if (turnstileFrame) return true;


        const widget = document.querySelector(
            '[id*="turnstile"], [class*="turnstile"], .cf-turnstile'
        );
        if (widget) return true;


        const challenge = document.querySelector(
            '#challenge-stage, #challenge-running, #challenge-form, .cf-challenge'
        );
        if (challenge) return true;


        const input = document.querySelector('input[name="cf-turnstile-response"]');
        if (input) return true;


        const bodyText = document.body ? document.body.innerText : '';
        if (bodyText.includes('Verify you are human') ||
            bodyText.includes('Checking your browser') ||
            bodyText.includes('Just a moment') ||
            bodyText.includes('Verif')) {
            return true;
        }


        return false;
    }""")


async def wait_for_captcha_or_continue(page, timeout=180):
    """
    Deteksi captcha → pause & tunggu user solve manual.
    Maksimal tunggu timeout detik (default 3 menit).
    """
    has_captcha = await detect_captcha(page)


    if not has_captcha:
        return True


    fast_print(
        "\n  🛡️  ═══════════════════════════════════════════════════════\n"
        "  🛡️   CAPTCHA / TURNSTILE TERDETEKSI!\n"
        "  🛡️   Silakan solve captcha secara MANUAL di browser.\n"
        "  🛡️   Script otomatis melanjutkan setelah captcha selesai.\n"
        "  🛡️  ═══════════════════════════════════════════════════════\n",
        style="bold bright_yellow",
    )


    start = time.time()
    last_check = 0
    while (time.time() - start) < timeout:
        elapsed = int(time.time() - start)


        if elapsed - last_check >= 2:
            last_check = elapsed
            still_captcha = await detect_captcha(page)
            url = page.url
            on_dashboard = "dash.cloudflare.com" in url and "/login" not in url


            if not still_captcha or on_dashboard:
                fast_print(
                    f"  ✅  Captcha selesai! (setelah {elapsed}s)\n",
                    style="bold bright_green",
                )
                await asyncio.sleep(3)
                return True


            if elapsed > 0 and elapsed % 15 == 0:
                remaining = timeout - elapsed
                fast_print(
                    f"  ⏳  Menunggu captcha... ({elapsed}s berlalu, {remaining}s tersisa)",
                    style="bright_yellow",
                )


        await asyncio.sleep(1)


    fast_print(
        "\n  ⏰  Timeout captcha! Mencoba melanjutkan...\n",
        style="bold bright_red",
    )
    return False


async def wait_for_captcha_on_page(page, page_desc="halaman", timeout=120):
    """Deteksi captcha di halaman apapun"""
    await asyncio.sleep(2)
    has_captcha = await detect_captcha(page)
    if not has_captcha:
        return True


    fast_print(
        f"\n  🛡️  CAPTCHA terdeteksi di {page_desc}! "
        f"Silakan solve di browser (timeout: {timeout}s)...\n",
        style="bold bright_yellow",
    )


    start = time.time()
    while (time.time() - start) < timeout:
        await asyncio.sleep(2)
        elapsed = int(time.time() - start)
        still_captcha = await detect_captcha(page)
        if not still_captcha:
            fast_print(
                f"  ✅  Captcha {page_desc} selesai! ({elapsed}s)\n",
                style="bold bright_green",
            )
            await asyncio.sleep(2)
            return True
        if elapsed > 0 and elapsed % 15 == 0:
            fast_print(
                f"  ⏳  Menunggu captcha {page_desc}... ({elapsed}s)",
                style="bright_yellow",
            )


    fast_print(
        f"  ⏰  Timeout captcha {page_desc}, melanjutkan...\n",
        style="bold bright_red",
    )
    return False


# ── Google Login Handler ────────────────────────────────
async def handle_google_login(page, email, password):
    """Handle seluruh flow login Google OAuth"""


    step("🔑", "Menunggu halaman Google...")
    await page.wait_for_url("**/accounts.google.com/**", timeout=30000)
    await asyncio.sleep(2)


    # Cek apakah ada email input langsung
    email_input = page.locator('#identifierId')
    has_email_input = await email_input.count() > 0 and await email_input.first.is_visible()


    if not has_email_input:
        email_input = page.locator('input[type="email"]')
        has_email_input = await email_input.count() > 0 and await email_input.first.is_visible()


    if not has_email_input:
        # Account Chooser
        step("👤", "Account chooser, klik 'Use another account'...")
        use_other = None
        for text in ["Use another account", "Gunakan akun lain"]:
            el = page.locator(f'div[role="link"]:has-text("{text}"), li:has-text("{text}")').first
            if await el.count() > 0:
                use_other = el
                break


        if use_other:
            await use_other.click()
            step("👤", "Klik 'Use another account'", "✓")
        else:
            items = page.locator('li, div[role="link"]')
            if await items.count() > 0:
                await items.last.click()


        await asyncio.sleep(1.5)


        email_input = page.locator('#identifierId')
        try:
            await email_input.first.wait_for(state="visible", timeout=10000)
        except Exception:
            email_input = page.locator('input[type="email"]')
            if await email_input.count() == 0 or not await email_input.first.is_visible():
                password_input = page.locator('input[name="Passwd"]')
                if await password_input.count() > 0 and await password_input.first.is_visible():
                    step("⏳", "Langsung ke password...")
                else:
                    raise Exception("Email input dan password input tidak ditemukan")


    # Isi Email
    step("📧", f"Memasukkan email: {email}")
    email_input = page.locator('#identifierId')
    if await email_input.count() == 0:
        email_input = page.locator('input[type="email"]')
    if await email_input.count() > 0 and await email_input.first.is_visible():
        await email_input.first.click()
        await asyncio.sleep(0.2)
        await email_input.first.fill(email)
        await asyncio.sleep(0.3)


        # Klik Next
        step("▶️ ", "Klik Next (email)...")
        next_btn = page.locator('#identifierNext')
        if await next_btn.count() > 0:
            await next_btn.click()
        else:
            await page.locator('span:text-is("Next")').first.click()
        await asyncio.sleep(3)


        # Cek error
        error_el = page.locator('.o6cuMc, .dEOOab, [data-error="true"]')
        if await error_el.count() > 0:
            err_text = await error_el.first.inner_text()
            if "find" in err_text.lower() or "tidak dapat menemukan" in err_text.lower():
                raise Exception(f"Google error: {err_text}")


    # Isi Password
    step("🔐", "Memasukkan password...")
    password_input = page.locator('input[name="Passwd"]')
    if await password_input.count() == 0:
        password_input = page.locator('input[type="password"]')


    try:
        await password_input.first.wait_for(state="visible", timeout=15000)
    except Exception:
        err = await page.text_content(".o6cuMc, .dEOOab") or "Password field tidak muncul"
        raise Exception(f"Google error: {err}")


    await password_input.first.click()
    await asyncio.sleep(0.2)
    await password_input.first.fill(password)
    await asyncio.sleep(0.3)


    # Klik Next (password)
    step("▶️ ", "Klik Next (password)...")
    next_btn = page.locator('#passwordNext')
    if await next_btn.count() > 0:
        await next_btn.click()
    else:
        await page.locator('span:text-is("Next")').first.click()
    await asyncio.sleep(2)


    # Handle "I understand" + "Continue" untuk akun GSuite baru
    step("ℹ️  ", "Mengecek halaman interstitial GSuite baru...")
    await asyncio.sleep(1)

    # Klik "I understand" jika ada (akun baru GSuite)
    i_understand_btn = page.locator('span:text-is("I understand")')
    if await i_understand_btn.count() > 0 and await i_understand_btn.first.is_visible():
        step("➡️ ", "Klik 'I understand'...")
        try:
            await i_understand_btn.first.click(force=True, timeout=5000)
        except Exception:
            await i_understand_btn.first.evaluate("el => el.click()")
        await asyncio.sleep(1.5)

        # Setelah klik "I understand", klik "Continue" jika ada
        continue_btn = page.locator('span:text-is("Continue")')
        if await continue_btn.count() > 0 and await continue_btn.first.is_visible():
            step("➡️ ", "Klik 'Continue'...")
            try:
                await continue_btn.first.click(force=True, timeout=5000)
            except Exception:
                await continue_btn.first.evaluate("el => el.click()")
            await asyncio.sleep(2)
    else:
        step("ℹ️  ", "Tidak ada halaman interstitial, lanjut...")

    # Handle 2FA
    current_url = page.url
    if "challenge" in current_url or "signin/v2" in current_url:
        step("⚠", "Muncul halaman verifikasi/2FA, menunggu 5 detik...")
        await asyncio.sleep(5)


    # Klik Continue/Allow
    step("➡️ ", "Mencari tombol Continue...")
    for sel in [
        'span:text-is("Continue")',
        'button:has-text("Continue")',
        'span:text-is("Izinkan")',
        'button:has-text("Izinkan")',
        "#submit_approve_access",
        'button:has-text("Allow")',
    ]:
        btn = page.locator(sel)
        if await btn.count() > 0 and await btn.first.is_visible():
            step("➡️ ", "Klik Continue...")
            await btn.first.click()
            await asyncio.sleep(5)
            break


# ── Main Processing ─────────────────────────────────────
async def process_account(context, email, password, index, total, dashboard_state=None, worker_id=1):
    """Proses satu akun: login → buat token → copy credentials"""


    fast_print(f"  \U0001f464  Akun {index}/{total} \u2014 {email} [Worker {worker_id}]", style="bold bright_cyan")


    def _update(status):
        if dashboard_state:
            dashboard_state.update_worker(worker_id, status, email=email, index=index)

    _update(f"Menuju Cloudflare login...")


    page = await context.new_page()
    result = {"email": email, "account_id": "ERROR", "api_key": "ERROR"}


    try:
        # 1. Cloudflare Login
        _update("Login ke Cloudflare...")
        step("\u2601\ufe0f ", "Menuju Cloudflare login...", "dash.cloudflare.com/login")
        await page.goto(
            "https://dash.cloudflare.com/login",
            wait_until="domcontentloaded",
            timeout=60000,
        )
        await asyncio.sleep(2)


        # 2. Klik Google
        _update("Klik Google login...")
        step("\U0001f511", "Klik Google login...")
        google_btn = page.locator('span:text-is("Google"), button:has-text("Google")').first
        try:
            await google_btn.click(force=True, timeout=10000)
        except Exception:
            await google_btn.evaluate("el => el.click()")
        await asyncio.sleep(1.5)


        # 3-4. Google Login
        _update("Login Google...")
        step("\U0001f511", "Login Google...")
        await handle_google_login(page, email, password)


        # 4b. Cek Captcha setelah Google Login
        await asyncio.sleep(1)
        await wait_for_captcha_or_continue(page, timeout=90)


        # 5. Tunggu Cloudflare Dashboard
        _update("Menunggu redirect ke Cloudflare...")
        step("\U0001f4ca", "Menunggu redirect ke Cloudflare...")
        try:
            await page.wait_for_url(
                "https://dash.cloudflare.com/**",
                timeout=30000,
            )
        except Exception:
            if "dash.cloudflare.com" not in page.url:
                raise Exception(f"Tidak berhasil redirect ke Cloudflare. URL: {page.url}")


        step("⏳", "Halaman terdeteksi, menunggu SPA fully loaded...")


        try:
            await page.wait_for_load_state("networkidle", timeout=20000)
            step("📦", "Semua resources loaded", "networkidle ✓")
        except Exception:
            step("⚠", "Network idle timeout, melanjutkan...")


        # Tunggu body tidak kosong
        for attempt in range(5):
            body_text = await page.evaluate("document.body ? document.body.innerText.trim().length : 0")
            if body_text > 50:
                step("📄", f"Konten terdeteksi ({body_text} chars)", f"attempt {attempt+1} ✓")
                break
            step("⏳", f"Menunggu konten render...", f"attempt {attempt+1}, {body_text} chars")
            await asyncio.sleep(3)
        else:
            step("⚠", "Halaman masih kosong, tunggu 10 detik lagi...")
            await asyncio.sleep(10)
            body_text = await page.evaluate("document.body ? document.body.innerText.trim().length : 0")
            if body_text < 50:
                raise Exception(
                    f"Dashboard blank putih! URL: {page.url}, "
                    f"Body chars: {body_text}"
                )


        # Ekstrak Account ID dari URL
        url = page.url
        m = re.search(r"dash\.cloudflare\.com/([a-f0-9]+)/", url)
        cf_acc_id = m.group(1) if m else None


        if not cf_acc_id:
            step("⏳", "Account ID belum di URL, menunggu redirect account...")
            try:
                await page.wait_for_url(
                    "https://dash.cloudflare.com/[a-f0-9]*/**",
                    timeout=20000,
                )
            except Exception:
                pass
            m = re.search(r"dash\.cloudflare\.com/([a-f0-9]+)/", page.url)
            cf_acc_id = m.group(1) if m else None


        if not cf_acc_id:
            await asyncio.sleep(5)
            m = re.search(r"dash\.cloudflare\.com/([a-f0-9]+)/", page.url)
            cf_acc_id = m.group(1) if m else None


        if not cf_acc_id:
            raise Exception(
                f"Account ID tidak ditemukan di URL: {page.url}. "
                f"Pastikan login berhasil dan halaman dashboard sudah termuat."
            )

        step("👤", f"Account ID ditemukan: {cf_acc_id}", "dari URL")


        # 6. Buka halaman Workers AI Usage
        _update("Membuka Workers AI Usage...")
        step("\U0001f4e1", "Membuka halaman Workers AI usage...")
        await page.goto(
            f"https://dash.cloudflare.com/{cf_acc_id}/ai/workers-ai/usage",
            wait_until="domcontentloaded",
            timeout=60000,
        )
        await asyncio.sleep(2)
        await wait_for_captcha_on_page(page, page_desc="Workers AI Usage", timeout=120)
        try:
            await page.wait_for_load_state("networkidle", timeout=30000)
        except Exception:
            pass

        # 7. Klik tab REST API
        _update("Klik REST API...")
        step("\u2705", "Klik tab REST API...")
        rest_api_tab = page.locator('span.contents:text-is("REST API")').first
        await rest_api_tab.scroll_into_view_if_needed()
        await asyncio.sleep(0.5)
        try:
            await rest_api_tab.click(force=True, timeout=10000)
        except Exception:
            await rest_api_tab.evaluate("el => el.click()")
        await asyncio.sleep(2)

        # 8. Klik "Create a Workers AI API Token"
        _update("Klik Create a Workers AI API Token...")
        step("\u2795", "Klik Create a Workers AI API Token...")
        create_ai_token_btn = page.locator(
            'button:has-text("Create a Workers AI API Token")'
        ).first
        await create_ai_token_btn.scroll_into_view_if_needed()
        await asyncio.sleep(0.5)
        try:
            await create_ai_token_btn.click(force=True, timeout=10000)
        except Exception:
            await create_ai_token_btn.evaluate("el => el.click()")
        await asyncio.sleep(2)
        await wait_for_captcha_on_page(page, page_desc="Create AI Token", timeout=120)
        try:
            await page.wait_for_load_state("networkidle", timeout=30000)
        except Exception:
            pass

        # 9. Isi nama token
        _update("Isi nama token...")
        step("\u270f\ufe0f", "Isi nama token...")
        name_input = page.locator('input#name[name="name"]').first
        await name_input.scroll_into_view_if_needed()
        await asyncio.sleep(0.5)
        try:
            await name_input.click(force=True, timeout=5000)
        except Exception:
            await name_input.evaluate("el => el.click()")
        await asyncio.sleep(0.3)
        await name_input.fill("test")
        await asyncio.sleep(0.5)
        step("\u270f\ufe0f", "Nama: test", "\u2713")

        # 10. Klik "Create API Token"
        _update("Klik Create API Token...")
        step("\u2705", "Klik Create API Token...")
        create_token_btn = page.locator('span:text-is("Create API Token")').first
        await create_token_btn.scroll_into_view_if_needed()
        await asyncio.sleep(0.5)
        try:
            await create_token_btn.click(force=True, timeout=10000)
        except Exception:
            await create_token_btn.evaluate("el => el.click()")
        await asyncio.sleep(3)
        await wait_for_captcha_on_page(page, page_desc="Create API Token confirmation", timeout=120)
        try:
            await page.wait_for_load_state("networkidle", timeout=30000)
        except Exception:
            pass

        # 11. Copy API Token
        _update("Copy API Token...")
        step("\U0001f4cb", "Copy API Token...")
        await setup_clipboard_hook(page)
        await asyncio.sleep(1)

        copy_api_token_btn = page.locator('span:text-is("Copy API Token")').first
        await copy_api_token_btn.scroll_into_view_if_needed()
        await asyncio.sleep(0.5)
        try:
            await copy_api_token_btn.click(force=True, timeout=10000)
        except Exception:
            await copy_api_token_btn.evaluate("el => el.click()")
        await asyncio.sleep(1)
        api_key_val = (await get_copied_text(page)).strip()
        step("\U0001f4cb", f"API Key: {api_key_val[:30]}...")
        result["api_key"] = api_key_val

        # 12. Klik Finish
        _update("Klik Finish...")
        step("\u2705", "Klik Finish...")
        finish_btn = page.locator('span:text-is("Finish")').first
        await finish_btn.scroll_into_view_if_needed()
        await asyncio.sleep(0.5)
        try:
            await finish_btn.click(force=True, timeout=10000)
        except Exception:
            await finish_btn.evaluate("el => el.click()")
        await asyncio.sleep(3)
        try:
            await page.wait_for_load_state("networkidle", timeout=30000)
        except Exception:
            pass

        # 13. Copy Account ID
        _update("Copy Account ID...")
        step("\U0001f4cb", "Copy Account ID...")
        await asyncio.sleep(1)

        acc_copy_btn = page.locator('button.copy-button').first
        for attempt in range(5):
            btn_visible = await acc_copy_btn.count()
            if btn_visible > 0:
                break
            step("\u23f3", "Menunggu tombol copy Account ID...", f"attempt {attempt+1}")
            await asyncio.sleep(2)

        await acc_copy_btn.scroll_into_view_if_needed()
        await asyncio.sleep(0.5)
        try:
            await acc_copy_btn.click(force=True, timeout=5000)
        except Exception:
            await acc_copy_btn.evaluate("el => el.click()")
        await asyncio.sleep(1)
        acc_id_val = (await get_copied_text(page)).strip() or cf_acc_id
        step("\U0001f4cb", f"Account ID: {acc_id_val}")
        result["account_id"] = acc_id_val

        result["success"] = True

        ok(f"AKUN #{index} BERHASIL! [Worker {worker_id}]")
        fast_print(f"    \U0001f194  Account ID : {result['account_id']}")
        fast_print(f"    \U0001f511  API Key    : {result['api_key']}")
        if dashboard_state:
            dashboard_state.finish_worker(
                worker_id, success=True, email=email,
                api_key=result["api_key"], account_id=result["account_id"],
            )


    except Exception as e:
        fail(f"AKUN #{index} GAGAL: {e} [Worker {worker_id}]")
        if dashboard_state:
            dashboard_state.finish_worker(
                worker_id, success=False, email=email, error_msg=str(e),
            )
        try:
            shot = os.path.join(WORKSPACE, f"error_{index}.png")
            await page.screenshot(path=shot)
            info(f"Screenshot tersimpan: {shot}")
        except Exception:
            pass
    finally:
        await page.close()


    return result


# ── Worker Function ──────────────────────────────────────
async def worker_task(account_index, email, password, state, browser, stealth, worker_id):
    """Worker function: processes one account at a time."""
    ctx = await browser.new_context(
        permissions=["clipboard-read", "clipboard-write"],
        viewport={"width": 1366, "height": 768},
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        java_script_enabled=True,
        locale="en-US",
    )

    await stealth.apply_stealth_async(ctx)

    r = await process_account(
        ctx, email, password, account_index, state.total_accounts,
        dashboard_state=state, worker_id=worker_id,
    )
    await ctx.close()
    return r


# ── Entry Point ─────────────────────────────────────────
async def main():
    print()
    print_banner()

    NUM_WORKERS = 2

    # Deteksi IP publik
    info("Mendeteksi IP publik...")
    public_ip = get_public_ip()
    fast_print(f"  \U0001f310 IP Publik: {public_ip}", style="bold bright_green")
    print()

    # Baca akun
    accounts_file = os.path.join(WORKSPACE, "akun.txt")
    if not os.path.exists(accounts_file):
        fail(f"akun.txt tidak ditemukan: {accounts_file}")
        print("  Buat file akun.txt dengan format:")
        print("    email@domain.com:password")
        return

    accounts = read_accounts(accounts_file)
    if not accounts:
        fail("Tidak ada akun valid di akun.txt")
        return

    print()
    fast_print(f"  \U0001f4cb {len(accounts)} akun ditemukan:", style="bold bright_yellow")
    for i, (e, _) in enumerate(accounts, 1):
        print(f"    {i}. {e}")
    print()
    fast_print(f"  \u26a1 Mode: {NUM_WORKERS}x Concurrent Workers + Stealth Playwright", style="bright_green")
    print()

    fast_print(f"  \u26a0\ufe0f  Siap memproses {len(accounts)} akun ({NUM_WORKERS} worker paralel)?", style="bold bright_yellow")
    print(f"  \u23f3  Memulai dalam 2 detik...")
    await asyncio.sleep(2)
    print()
    fast_print(f"  \U0001f680  Memulai proses...", style="bold bright_green")
    print()

    start_time = time.time()

    # Inisialisasi dashboard state
    state = DashboardState(len(accounts), num_workers=NUM_WORKERS, public_ip=public_ip)

    # Inisialisasi playwright-stealth
    stealth = Stealth()

    # Bagi akun menjadi batch (2 akun per batch)
    batches = []
    for i in range(0, len(accounts), NUM_WORKERS):
        batch = [(i + j + 1, accounts[i + j][0], accounts[i + j][1])
                 for j in range(min(NUM_WORKERS, len(accounts) - i))]
        batches.append(batch)

    total_batches = len(batches)
    out = os.path.join(WORKSPACE, "API-Key.txt")

    # Buka file API-Key.txt dalam mode append (pertahankan data lama)
    if not os.path.exists(out):
        with open(out, "w", encoding="utf-8") as f:
            pass

    async with async_playwright() as p:
        global _live_mode
        _live_mode = True

        with Live(generate_layout(state), refresh_per_second=2, auto_refresh=False) as live:
            async def update_dashboard():
                while state.completed_count < len(accounts):
                    live.update(generate_layout(state), refresh=True)
                    await asyncio.sleep(0.5)
                live.update(generate_layout(state), refresh=True)

            dashboard_task = asyncio.ensure_future(update_dashboard())

            for batch_idx, batch in enumerate(batches):
                batch_num = batch_idx + 1
                _log_buffer.clear()

                fast_print(f"  📦  Batch {batch_num}/{total_batches} — Memproses {len(batch)} akun...",
                           style="bold bright_cyan")

                # Buat browser BARU untuk setiap batch (bersih tanpa jejak/cookies)
                fresh_browser = await p.chromium.launch(
                    headless=False,
                    args=BROWSER_ARGS,
                )

                # Jalankan 2 worker secara paralel dalam 1 batch
                batch_tasks = []
                for idx, email, pwd in batch:
                    wid = (idx - 1) % NUM_WORKERS + 1
                    state.update_worker(wid, "Memulai...", email=email, index=idx)
                    task = asyncio.create_task(worker_task(idx, email, pwd, state, fresh_browser, stealth, wid))
                    batch_tasks.append(task)

                batch_results = await asyncio.gather(*batch_tasks, return_exceptions=True)

                # Tutup browser batch ini (hilangkan semua jejak/cookies)
                await fresh_browser.close()

                # Simpan hasil batch ini ke API-Key.txt (append)
                with open(out, "a", encoding="utf-8") as f:
                    for r in batch_results:
                        if isinstance(r, Exception):
                            continue
                        if isinstance(r, dict) and r.get("success", False):
                            f.write(f"  Account ID : {r['account_id']}\n")
                            f.write(f"  API-Key    : {r['api_key']}\n\n")

                fast_print(f"  💾  Batch {batch_num}/{total_batches} selesai — Tersimpan ke API-Key.txt",
                           style="bold bright_green")

                # Delay antar batch (kecuali batch terakhir)
                if batch_idx < total_batches - 1:
                    fast_print(f"  ⏳  Menunggu {DELAY_BETWEEN_ACCOUNTS}s sebelum batch berikutnya...",
                               style="bright_yellow")
                    await asyncio.sleep(DELAY_BETWEEN_ACCOUNTS)

            await dashboard_task

        _live_mode = False
    
    total_time = time.time() - start_time


    # Ringkasan
    print()
    rule("\u2501")
    fast_print("  \U0001f4ca  RINGKASAN HASIL", style="bold bright_white")
    rule("\u2501")
    print()

    ok_count = state.success_count
    fail_count = state.failed_count
    total = len(state.results)
    success_rate = (ok_count / total * 100) if total else 0

    print(f"  Total Akun  : {total}")
    print(f"  Total Batch : {total_batches}")
    print(f"  ✅ Berhasil  : {ok_count}")
    print(f"  \u274c Gagal     : {fail_count}")
    print(f"  \U0001f4c8 Rate      : {success_rate:.1f}%")
    print()

    for i, r in enumerate(state.results, 1):
        email = r.get("email", "?")
        acc_id = r.get("account_id", "ERROR")
        api_key = r.get("api_key", "ERROR")

        if r.get("success", False):
            print(f"  \u2705 {i}. {email}")
            print(f"       Account ID: {acc_id}")
            print(f"       API Key   : {api_key[:40]}{'...' if len(api_key) > 40 else ''}")
        else:
            error_msg = r.get("error", "Unknown error")
            print(f"  \u274c {i}. {email}")
            print(f"       Error: {error_msg}")
        print()

    print(f"  \U0001f4be Tersimpan di: {out}")
    print()
    fast_print(f"  \u23f1\ufe0f  Total waktu: {total_time:.1f}s (rata-rata {total_time / len(accounts):.1f}s/akun)", style="bright_cyan")
    print()
    rule("\u2501")
    fast_print("  \U0001f3c1  SELESAI", style="bold bright_green")
    rule("\u2501")
    print()


if __name__ == "__main__":
    asyncio.run(main())