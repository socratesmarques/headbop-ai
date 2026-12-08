"""Real free-preview journey plus responsive, keyboard-accessible purchase dialog."""

import os
import sqlite3
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

import httpx
from PIL import Image
import numpy as np
import soundfile as sf
from playwright.sync_api import expect, sync_playwright
from browser_smoke import media_files

ROOT = Path(__file__).resolve().parents[1]


def main():
    results = ROOT / "test-results" / "commerce"
    results.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="headbop-commercial-browser-") as folder:
        directory = Path(folder)
        image, audio = media_files(directory)
        samples, sample_rate = sf.read(audio)
        sf.write(audio, np.tile(samples, 15), sample_rate)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        env = {
            **os.environ,
            "HEADBOP_ENV": "development",
            "HEADBOP_COMMERCE": "1",
            "HEADBOP_PUBLIC_ORIGIN": base,
            "HEADBOP_DATA_DIR": str(directory / "data"),
            "SUPABASE_DB_URL": "",
            "CAKTO_ENABLED": "0",
            "HEADBOP_TRUSTED_PROXIES": "",
        }
        with (results / "server.log").open("w") as log:
            server = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "headbop.main:app",
                    "--port",
                    str(port),
                    "--no-proxy-headers",
                ],
                cwd=ROOT,
                env=env,
                stdout=log,
                stderr=log,
            )
            try:
                for _ in range(80):
                    try:
                        if httpx.get(base + "/api/health").status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.25)
                with sync_playwright() as p:
                    browser = p.chromium.launch(
                        executable_path=os.getenv(
                            "HEADBOP_BROWSER_EXECUTABLE", "/usr/bin/chromium"
                        ),
                        args=["--no-sandbox"],
                    )
                    context = browser.new_context(
                        locale="pt-BR",
                        reduced_motion="reduce",
                        viewport={"width": 1440, "height": 1000},
                    )
                    page = context.new_page()
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.goto(base)
                    # Gallery starts empty: all three slots, no bundled autoplay.
                    expect(page.locator(".showcase-card")).to_have_count(3)
                    expect(page.locator(".showcase-title").first).to_have_text("Em breve")
                    assert page.locator(".showcase-video[src]").count() == 0
                    # Publish a fixture using only the disposable local database.
                    poster = directory / "showcase-poster.jpg"
                    with Image.open(image) as source:
                        source.convert("RGB").resize((160, 120)).save(poster, format="JPEG")
                    with sqlite3.connect(directory / "data" / "security.sqlite3") as db:
                        for slot in (1, 2):
                            db.execute("INSERT INTO showcase_videos VALUES(?,?,?,?,?,?,?)", (
                                slot, f"Exemplo {slot}", str(slot) * 32,
                                (ROOT / "headbop/static/demo-motion.mp4").read_bytes(),
                                poster.read_bytes(), 4, time.time(),
                            ))
                    page.reload()
                    expect(page.locator(".showcase-title").first).to_have_text("Exemplo 1")
                    expect(page.locator(".showcase-title").nth(1)).to_have_text("Exemplo 2")
                    assert page.locator(".showcase-video[src]").count() == 0
                    first = page.locator(".showcase-card").first
                    first.locator(".showcase-play").focus()
                    page.keyboard.press("Enter")
                    page.wait_for_function("() => !document.querySelector('.showcase-video').paused")
                    second = page.locator(".showcase-card").nth(1)
                    second.locator(".showcase-play").click()
                    page.wait_for_function("() => document.querySelector('.showcase-video').paused")
                    for width in [320, 390, 1440]:
                        page.set_viewport_size({"width": width, "height": 1000})
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
                    page.screenshot(path=str(results / "showcase-home.png"), full_page=True)
                    page.locator("#start-creating").click()
                    expect(page.locator("#preview-allowance")).to_contain_text("2 de 2")
                    page.locator("#image-file").set_input_files(image)
                    page.locator("#audio-file").set_input_files(audio)
                    expect(page.locator('#audio-trim')).to_be_visible()
                    expect(page.locator('#trim-controls')).to_be_visible()
                    page.locator('#trim-start').fill('30')
                    page.locator('#trim-start').press('Tab')
                    expect(page.locator('#trim-summary')).to_contain_text('0:30.0 → 1:00.0')
                    for width in [320, 390, 1440]:
                        page.set_viewport_size({'width':width,'height':1000})
                        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
                        page.screenshot(path=str(results / f'audio-trim-{width}.png'), full_page=True)
                    # The editing draft is local, separate from the official preview quota.
                    media_posts = []

                    def capture_media_post(route):
                        if route.request.method == "POST":
                            media_posts.append(route.request.url)
                        route.continue_()

                    page.route("**/api/projects**", capture_media_post)
                    page.locator("#local-play").click()
                    expect(page.locator("#local-canvas")).to_be_visible(timeout=15000)
                    expect(page.locator("#local-status")).to_contain_text("Teste local")
                    expect(page.locator("#preview-allowance")).to_contain_text("2 de 2")
                    assert not media_posts
                    page.locator("#local-stop").click()
                    expect(page.locator("#local-stop")).to_be_hidden()
                    page.unroute("**/api/projects**", capture_media_post)
                    page.locator("#analyze-button").click()
                    expect(page.locator("#render-button")).to_be_enabled(timeout=120000)
                    expect(page.locator("#brush-panel")).to_be_hidden()
                    # Test a real project draft without posting any render job.
                    media_posts.clear()
                    page.route("**/api/projects**", capture_media_post)
                    page.locator('[data-mode="whole"]').click()
                    page.locator("#editor-draft-play").click()
                    expect(page.locator("#editor-draft-canvas")).to_be_visible(timeout=25000)
                    expect(page.locator("#editor-draft-status")).to_contain_text("Reproduzindo")
                    assert not media_posts
                    expect(page.locator("#preview-allowance")).to_contain_text("2 de 2")
                    page.locator("#editor-draft-stop").click()
                    expect(page.locator("#editor-draft-canvas")).to_be_hidden()
                    expect(page.locator("#image-canvas")).to_be_visible()
                    page.unroute("**/api/projects**", capture_media_post)
                    expect(page.locator("#advanced-settings")).not_to_have_attribute("open", "")
                    page.locator('#advanced-settings > summary').click()
                    for control, value, fallback_value in [('fps', '60', '30'), ('resolution', '1080', '720')]:
                        page.locator('#' + control).select_option(value)
                        expect(page.locator('#purchase-dialog')).to_be_visible()
                        expect(page.locator('#' + control)).to_have_value(fallback_value)
                        page.locator('#purchase-close').click()
                    page.locator('#advanced-settings > summary').click()
                    page.route('**/api/projects/*/render', lambda route: route.fulfill(status=429, json={'code':'queue_full','params':{'premium':False,'seconds':2}}) if route.request.method == 'POST' else route.continue_())
                    page.locator('#render-button').click()
                    expect(page.locator('#notice')).to_contain_text('Fila cheia')
                    expect(page.locator('#queue-offer')).to_be_visible()
                    page.locator('#queue-offer button').click()
                    expect(page.locator('#purchase-dialog')).to_be_visible()
                    page.locator('#purchase-close').click()
                    page.unroute('**/api/projects/*/render')
                    page.locator("#render-button").click()
                    expect(page.locator("#preview-state")).to_have_text(
                        "PRONTO PARA DAR PLAY", timeout=120000
                    )
                    expect(page.locator("#preview-allowance")).to_contain_text("1 de 2")
                    assert "/preview?" in page.locator("#preview-video").get_attribute("src")
                    page.locator("#download-video").click()
                    expect(page.locator("#purchase-dialog")).to_be_visible()
                    expect(page.locator(".purchase-price strong")).to_have_text("15,99")
                    expect(page.locator(".purchase-breakdown")).to_contain_text("R$ 0,99")
                    expect(page.locator(".purchase-provider")).to_have_text("Pagamento seguro pela Cakto")
                    page.keyboard.press("Escape")
                    expect(page.locator("#download-video")).to_be_focused()
                    with page.expect_response(
                        lambda response: "/preset?motion=smooth" in response.url
                    ):
                        page.locator('[data-motion="smooth"]').click()
                    expect(page.locator("#render-button")).to_be_enabled()
                    page.locator("#render-button").click()
                    expect(page.locator("#purchase-dialog")).to_be_visible(timeout=120000)
                    expect(page.locator("#preview-allowance")).to_contain_text("0 de 2")
                    project_id = page.evaluate("state.project.id")
                    blocked = page.evaluate(
                        """async id => {
                      const headers={'Content-Type':'application/json','X-CSRF-Token':headbopAuth.csrf};
                      const project=await (await fetch('/api/projects/'+id)).json();
                      await fetch('/api/projects/'+id+'/settings',{method:'PUT',headers,body:JSON.stringify(project.settings)});
                      return await Promise.all(['/render','/render?full=true','/video?download=false','/video?download=true','/export'].map(async path => (await fetch('/api/projects/'+id+path,{method:path.startsWith('/render')?'POST':'GET',headers})).status));
                    }""",
                        project_id,
                    )
                    assert blocked == [402] * 5, blocked
                    for width in (320, 390, 768, 1024, 1440):
                        page.set_viewport_size({"width": width, "height": 900})
                        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                        assert page.locator("#purchase-dialog").evaluate(
                            "e=>e.scrollWidth<=e.clientWidth"
                        )
                        page.locator("#purchase-dialog").evaluate("e=>e.scrollTop=0")
                        page.screenshot(path=str(results / f"modal-{width}.png"))
                        page.locator("#purchase-close").click()
                        expect(page.locator("#purchase-dialog")).to_be_hidden()
                        assert page.evaluate("state.project.id") == project_id
                        page.locator("#render-button").click()
                        expect(page.locator("#purchase-dialog")).to_be_visible()
                    # A modal traps keyboard navigation in the dialog (native <dialog>).
                    for _ in range(12):
                        page.keyboard.press("Tab")
                        assert page.evaluate(
                            "document.activeElement.closest('#purchase-dialog') !== null"
                        )
                    assert not errors, errors
                    browser.close()
                print(
                    "PASS: 2 real previews, backend bypass attempts, payment modal, project preservation, keyboard focus, 320/390/768/1024/1440px"
                )
            finally:
                server.terminate()
                try:
                    server.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


if __name__ == "__main__":
    main()
