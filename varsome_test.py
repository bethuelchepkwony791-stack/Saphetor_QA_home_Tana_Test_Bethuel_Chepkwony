import re
import time
from playwright.sync_api import sync_playwright, expect


def clear_cookie_banner(page):
    """Dismisses cookie consent banners and modal overlays."""
    try:
        cookie_btn = page.locator("#onetrust-accept-btn-handler")
        if cookie_btn.is_visible(timeout=1500):
            cookie_btn.click(force=True)
            print("   [+] Accepted cookie banner.", flush=True)
    except Exception:
        pass

    try:
        page.evaluate("""() => {
            const elements = document.querySelectorAll('#onetrust-consent-sdk, .onetrust-pc-dark-filter, .modal-backdrop');
            elements.forEach(el => el.remove());
        }""")
    except Exception:
        pass


def remove_disruption_popup(page):
    """Removes the Service Disruption modal or overlay."""
    try:
        close_btn = page.locator("button:has-text('×'), .close, [aria-label='Close']").first
        if close_btn.is_visible(timeout=1500):
            close_btn.click(force=True)
            print("   [+] Dismissed Service Disruption popup.", flush=True)
            return
    except Exception:
        pass

    try:
        page.evaluate("""() => {
            const elements = Array.from(document.querySelectorAll('div, section, modal, [role="dialog"]'))
                .filter(el => el.textContent && el.textContent.includes('Service Disruption'));
            elements.forEach(el => el.remove());

            const backdrops = document.querySelectorAll('.modal-backdrop, .overlay, [class*="backdrop"]');
            backdrops.forEach(bg => bg.remove());
        }""")
    except Exception:
        pass


def handle_security_validation(page):
    """Handles security pages, including pausing if a Cloudflare/reCAPTCHA challenge appears."""
    clear_cookie_banner(page)

    if "security-validation" in page.url:
        print("   [!] Security validation page detected...", flush=True)

        # 1. Detect if it's an interactive reCAPTCHA / Cloudflare challenge
        if "additional" in page.url or page.locator("iframe[src*='recaptcha'], .g-recaptcha").is_visible(timeout=2000):
            print("\n" + "="*70, flush=True)
            print("   [ACTION REQUIRED] Interactive CAPTCHA challenge detected!", flush=True)
            print("   Please complete the CAPTCHA manually in the browser window.", flush=True)
            print("="*70 + "\n", flush=True)
            
            # Pause script for 20 seconds to allow manual completion if running in headed mode
            for remaining in range(20, 0, -5):
                print(f"   Waiting for manual CAPTCHA completion ({remaining}s remaining)...", flush=True)
                time.sleep(5)
                if "security-validation" not in page.url:
                    print("   [+] Security challenge cleared!", flush=True)
                    return
            return

        # 2. Standard "Proceed" button flow
        try:
            proceed_btn = page.locator("button, input[type='submit'], a").filter(
                has_text=re.compile(r"Proceed|Continue|Submit|Verify", re.I)
            ).first

            if proceed_btn.is_visible(timeout=2000):
                proceed_btn.click(force=True)
                print("   [+] Clicked Proceed button.", flush=True)
                time.sleep(4)
            else:
                # Direct JS form submit
                page.evaluate("""() => {
                    const form = document.querySelector('form');
                    if (form) form.submit();
                }""")
                time.sleep(4)
        except Exception as e:
            print(f"   [!] Note during security handling: {e}", flush=True)


def test_varsome():
    with sync_playwright() as p:
        print("Launching Chromium browser with stealth configuration...", flush=True)
        browser = p.chromium.launch(
            headless=False,
            slow_mo=100,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-infobars",
                "--start-maximized"
            ]
        )

        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="en-US"
        )

        page = context.new_page()

        # Mask navigator.webdriver
        page.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            });
        """)

        page.set_default_timeout(45000)

        target_url = "https://varsome.com/variant/hg38/BRAF:V600E?annotation-mode=germline"

        # ------------------------------------------------------------------
        # STEP 1: Navigate to Target Variant Page with Retry Logic
        # ------------------------------------------------------------------
        print(f"\nStep 1: Navigating to variant page:\n   {target_url}", flush=True)
        
        loaded = False
        for attempt in range(1, 4):
            try:
                page.goto(target_url, wait_until="commit", timeout=30000)
                loaded = True
                break
            except Exception as e:
                print(f"   [!] Connection attempt {attempt} failed ({e}). Waiting 5 seconds...", flush=True)
                time.sleep(5)

        if not loaded:
            print("\n❌ Failed to connect to VarSome. Please switch network/hotspot or wait a few minutes.", flush=True)
            browser.close()
            return

        clear_cookie_banner(page)

        # ------------------------------------------------------------------
        # STEP 2: Handle Security Validation / CAPTCHA Loop
        # ------------------------------------------------------------------
        print("\nStep 2: Checking security validation status...", flush=True)
        start_time = time.time()

        while time.time() - start_time < 60:
            current_url = page.url

            if "/variant/" in current_url and "security-validation" not in current_url:
                print("   [+] Variant results URL loaded successfully!", flush=True)
                break

            if "security-validation" in current_url:
                handle_security_validation(page)

            time.sleep(2)

        # ------------------------------------------------------------------
        # STEP 3: Confirm Variant Page Load & Dismiss Service Disruption
        # ------------------------------------------------------------------
        print("\nStep 3: Confirming variant page target...", flush=True)
        expect(page).to_have_url(re.compile(r"/variant/"), timeout=30000)
        print(f"   [+] Verified page URL: {page.url}", flush=True)

        # Clear Service Disruption overlay if visible
        remove_disruption_popup(page)
        time.sleep(1)

        # ------------------------------------------------------------------
        # STEP 4: Confirm Verdict "Pathogenic"
        # ------------------------------------------------------------------
        print("\nStep 4: Confirming classification verdict...", flush=True)

        germline_btn = page.get_by_role("button", name="Germline Classification").first
        expect(germline_btn).to_be_visible(timeout=30000)
        print("   [+] Germline Classification section loaded.", flush=True)

        pathogenic_text = page.get_by_text(re.compile(r"Pathogenic", re.I)).filter(
            has=page.locator("visible=true")
        ).first
        expect(pathogenic_text).to_be_visible(timeout=20000)
        print("   [+] Verdict verified: 'Pathogenic'.", flush=True)

        page.screenshot(path="result_screenshot.png")
        print("\n✅ SUCCESS: Test completed successfully! Screenshot saved to result_screenshot.png", flush=True)

        browser.close()


if __name__ == "__main__":
    test_varsome()