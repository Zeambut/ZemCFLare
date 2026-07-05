"""
===========================================
  9Router Bulk Add API Keys
===========================================

Membaca API-Key.txt, lalu menambahkan
semua API Key + Account ID ke 9router
secara otomatis menggunakan Playwright.

Flow:
  1. Login ke localhost:20128 (password: 123456)
  2. Buka halaman Providers
  3. Klik provider Cloudflare
  4. Untuk setiap key: Add → Isi API Key + Nama + Account ID → Save

Setup:
  pip install playwright rich
  playwright install chromium

Jalankan:
  python add_to_9router.py
"""

import asyncio
import os
import re
import sys
import io
import time
import random
import string

from playwright.async_api import async_playwright

# Force UTF-8
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

# Rich
try:
    from rich.console import Console
    from rich.panel import Panel
    from rich import box
    HAS_RICH = True
except ImportError:
    HAS_RICH = False

console = Console(highlight=False, force_terminal=True) if HAS_RICH else None

# ── Config ──────────────────────────────────────────────
WORKSPACE = os.path.dirname(os.path.abspath(__file__))
API_KEY_FILE = os.path.join(WORKSPACE, "API-Key.txt")
BASE_URL = "http://localhost:20128"
PASSWORD = "123456"


# ── Banner ──────────────────────────────────────────────
BANNER = """
   ╔═══════════════════════════════════════════════════╗
   ║   ██████╗██╗   ██╗██████╗ ██╗ ██████╗██╗     ███████╗  ║
   ║  ██╔════╝╚██╗ ██╔╝██╔══██╗██║██╔════╝██║     ██╔════╝  ║
   ║  ██║      ╚████╔╝ ██████╔╝██║██║     ██║     ███████╗  ║
   ║  ██║       ╚██╔╝  ██╔══██╗██║██║     ██║     ╚════██║  ║
   ║  ╚██████╗   ██║   ██║  ██║██║╚██████╗███████╗███████║  ║
   ║   ╚═════╝   ╚═╝   ╚═╝  ╚═╝╚═╝ ╚═════╝╚══════╝╚══════╝  ║
   ║        9 R O U T E R   B U L K   A D D E R     ║
   ║        Auto Add Cloudflare API Keys            ║
   ╚═══════════════════════════════════════════════════╝
"""


# ── Helpers ─────────────────────────────────────────────
def fast_print(text, style=None):
    if console:
        console.print(text, style=style)
    else:
        print(text)


def step(icon, text):
    fast_print(f"  {icon}  {text}")


def ok(text):
    fast_print(f"  ✅  {text}", style="bold green")


def fail(text):
    fast_print(f"  ❌  {text}", style="bold red")


def info(text):
    fast_print(f"  ℹ️   {text}", style="bright_blue")


def rule(char="─", width=60):
    fast_print(f"  {char * width}", style="dim")


def random_name():
    """Generate random name like 'cf-key-Ab3x'"""
    prefix = random.choice(["cf-key", "api-key", "token", "worker", "cf-api"])
    suffix = ''.join(random.choices(string.ascii_lowercase + string.digits, k=4))
    return f"{prefix}-{suffix}"


# ── Read API Keys ───────────────────────────────────────
def read_api_keys(file_path):
    """Baca API-Key.txt → list of (account_id, api_key)"""
    keys = []
    if not os.path.exists(file_path):
        return keys

    with open(file_path, "r", encoding="utf-8") as f:
        content = f.read()

    pattern = re.compile(
        r"Account ID\s*:\s*([a-f0-9]+)\s*\r?\n\s*API-Key\s*:\s*(cfut_[A-Za-z0-9]+)",
        re.IGNORECASE,
    )
    for match in pattern.finditer(content):
        account_id = match.group(1).strip()
        api_key = match.group(2).strip()
        if account_id and api_key:
            keys.append((account_id, api_key))
    return keys


# ── Main Script ─────────────────────────────────────────
async def main():
    print()
    if console:
        console.print(Panel(BANNER, border_style="bright_cyan", padding=(0, 0)))
    else:
        print(BANNER)

    # Baca keys
    info(f"Membaca: {API_KEY_FILE}")
    keys = read_api_keys(API_KEY_FILE)
    if not keys:
        fail("Tidak ada API key ditemukan!")
        return

    total = len(keys)
    ok(f"Ditemukan {total} API key untuk ditambahkan")
    print()

    fast_print(f"  🔗 Target: {BASE_URL}", style="bold bright_cyan")
    fast_print(f"  🔑 Password: {'*' * len(PASSWORD)}", style="bright_cyan")
    fast_print(f"  📦 Keys: {total}", style="bright_cyan")
    print()

    start_time = time.time()

    async with async_playwright() as p:
        # Launch browser (visible, for debugging)
        browser = await p.chromium.launch(
            headless=False,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--window-size=1366,768",
            ],
        )
        context = await browser.new_context(
            viewport={"width": 1366, "height": 768},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
        )
        page = await context.new_page()

        # ── Step 1: Login ──
        step("🌐", "Menuju 9Router dashboard...")
        await page.goto(f"{BASE_URL}/dashboard", wait_until="networkidle", timeout=30000)
        await asyncio.sleep(2)

        step("🔐", "Memasukkan password...")
        pw_input = page.locator('input[placeholder="Enter password"]')
        await pw_input.first.wait_for(state="visible", timeout=10000)
        await pw_input.first.fill(PASSWORD)
        await asyncio.sleep(0.5)

        step("🖱️", "Klik Login...")
        login_btn = page.locator('button[type="submit"]:has-text("Login")')
        await login_btn.first.click()
        await asyncio.sleep(3)

        # Tunggu dashboard load
        try:
            await page.wait_for_url("**/dashboard**", timeout=10000)
        except Exception:
            pass

        ok("Login berhasil!")
        await asyncio.sleep(1)

        # ── Step 2: Klik Providers ──
        step("📂", "Membuka halaman Providers...")
        providers_link = page.locator('a[href="/dashboard/providers"]')
        await providers_link.first.click()
        await asyncio.sleep(2)

        ok("Halaman Providers terbuka!")
        await asyncio.sleep(1)

        # ── Step 3: Klik Cloudflare card ──
        step("☁️", "Klik provider Cloudflare...")
        cloudflare_card = page.locator('h3:has-text("Cloudflare")')
        await cloudflare_card.first.click()
        await asyncio.sleep(2)

        ok("Halaman Cloudflare provider terbuka!")
        await asyncio.sleep(1)

        # ── Step 4: Loop Add Keys ──
        success_count = 0
        fail_count = 0

        for idx, (account_id, api_key) in enumerate(keys, 1):
            print()
            rule("─", 50)
            fast_print(f"  📦  Key {idx}/{total} — {account_id[:16]}...", style="bold bright_cyan")

            try:
                # Klik tombol Add
                step("➕", "Klik tombol Add...")
                add_btn = page.locator('button:has-text("Add")')
                await add_btn.first.scroll_into_view_if_needed()
                await asyncio.sleep(0.3)
                await add_btn.first.click()
                await asyncio.sleep(1.5)

                # Isi API Key (password field)
                step("🔑", "Memasukkan API Key...")
                api_key_input = page.locator('input[type="password"]').last
                await api_key_input.wait_for(state="visible", timeout=5000)
                await api_key_input.fill(api_key)
                await asyncio.sleep(0.3)

                # Isi Nama (text field, placeholder "Production Key")
                name = random_name()
                step("✏️", f"Memasukkan nama: {name}")
                name_input = page.locator('input[placeholder="Production Key"]')
                await name_input.first.wait_for(state="visible", timeout=5000)
                await name_input.first.fill(name)
                await asyncio.sleep(0.3)

                # Isi Account ID (text field, placeholder "abc123def456...")
                step("🆔", f"Memasukkan Account ID...")
                acc_id_input = page.locator('input[placeholder="abc123def456..."]')
                await acc_id_input.first.wait_for(state="visible", timeout=5000)
                await acc_id_input.first.fill(account_id)
                await asyncio.sleep(0.3)

                # Klik Save
                step("💾", "Klik Save...")
                save_btn = page.locator('button:has-text("Save")')
                await save_btn.first.click()
                await asyncio.sleep(2)

                ok(f"Key #{idx} ditambahkan! ({name} → {account_id[:12]}...)")
                success_count += 1

                # Tunggu sedikit untuk hindari rate limit
                await asyncio.sleep(1)

            except Exception as e:
                fail(f"Key #{idx} GAGAL: {e}")
                fail_count += 1

                # Screenshot error
                try:
                    shot = os.path.join(WORKSPACE, f"9router_error_{idx}.png")
                    await page.screenshot(path=shot)
                    info(f"Screenshot: {shot}")
                except Exception:
                    pass

                # Coba recover: kembali ke halaman Cloudflare provider
                try:
                    await page.goto(
                        f"{BASE_URL}/dashboard/providers",
                        wait_until="networkidle",
                        timeout=15000,
                    )
                    await asyncio.sleep(1)
                    cloudflare_card2 = page.locator('h3:has-text("Cloudflare")')
                    await cloudflare_card2.first.click()
                    await asyncio.sleep(2)
                    info("Recovered: kembali ke halaman Cloudflare provider")
                except Exception:
                    fail("Gagal recover! Mencoba reload...")
                    try:
                        await page.reload(wait_until="networkidle", timeout=15000)
                        await asyncio.sleep(2)
                    except Exception:
                        fail("Gagal reload juga!")
                        break

        # ── Summary ──
        total_time = time.time() - start_time
        print()
        rule("━")
        fast_print("  📊  RINGKASAN", style="bold bright_white")
        rule("━")
        print()
        fast_print(f"  Total Key  : {total}", style="bold bright_white")
        fast_print(f"  ✅ Berhasil : {success_count}", style="bold green")
        fast_print(f"  ❌ Gagal   : {fail_count}", style="bold red")
        rate = (success_count / total * 100) if total else 0
        fast_print(f"  📈 Rate    : {rate:.1f}%", style="bold bright_cyan")
        fast_print(f"  ⏱️  Waktu   : {total_time:.1f}s ({total_time / total:.1f}s/key)", style="bright_cyan")
        print()
        rule("━")
        fast_print("  🏁  SELESAI", style="bold bright_green")
        rule("━")
        print()

        await asyncio.sleep(3)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
