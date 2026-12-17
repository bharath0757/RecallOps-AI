"""Network-free Chromium integration test using CDP pipes and the real ASGI app.

Set CHROME_PATH to Chrome/Chromium. No browser test package or listening port needed.
Browser requests are fulfilled by FastAPI TestClient, exercising actual UI and backend.
"""

import base64
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app


def main():
    chrome = os.environ.get("CHROME_PATH", r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    read_in, write_in = os.pipe()
    read_out, write_out = os.pipe()
    for fd in (read_in, write_out):
        os.set_inheritable(fd, True)
    with tempfile.TemporaryDirectory() as temp:
        args = [
            chrome,
            "--headless",
            "--no-sandbox",
            "--disable-gpu",
            "--no-first-run",
            "--disable-background-networking",
            "--remote-debugging-pipe",
            "--user-data-dir=" + temp + "/chrome",
        ]
        kwargs = {}
        if os.name == "nt":
            import msvcrt

            handles = [msvcrt.get_osfhandle(fd) for fd in (read_in, write_out)]
            startup = subprocess.STARTUPINFO()
            startup.lpAttributeList = {"handle_list": handles}
            kwargs["startupinfo"] = startup
            args.append("--remote-debugging-io-pipes=" + ",".join(str(h) for h in handles))
        else:
            raise RuntimeError("Use the Playwright suite on Linux; this pipe runner targets Windows.")
        proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kwargs)
        os.close(read_in)
        os.close(write_out)
        messages = queue.Queue()

        def reader():
            pending = b""
            while True:
                data = os.read(read_out, 65536)
                if not data:
                    return
                pending += data
                while b"\0" in pending:
                    part, pending = pending.split(b"\0", 1)
                    if part:
                        messages.put(json.loads(part))

        threading.Thread(target=reader, daemon=True).start()
        counter = 0
        client = TestClient(create_app(Settings(database=temp + "/test.db", api_key="a" * 32)))
        errors = []

        def send(method, params=None, session=None):
            nonlocal counter
            counter += 1
            payload = {"id": counter, "method": method, "params": params or {}}
            if session:
                payload["sessionId"] = session
            os.write(write_in, json.dumps(payload).encode() + b"\0")
            return counter

        def handle(message):
            if message.get("method") == "Fetch.requestPaused":
                p = message["params"]
                req = p["request"]
                url = req["url"]
                path = url.split("recallops.test", 1)[-1]
                response = client.request(
                    req["method"],
                    path,
                    content=req.get("postData", "").encode(),
                    headers={
                        k: v
                        for k, v in req["headers"].items()
                        if k.lower() in {"content-type", "x-api-key", "x-workspace"}
                    },
                )
                send(
                    "Fetch.fulfillRequest",
                    {
                        "requestId": p["requestId"],
                        "responseCode": response.status_code,
                        "responseHeaders": [
                            {"name": k, "value": v}
                            for k, v in response.headers.items()
                            if k not in {"content-length", "transfer-encoding"}
                        ],
                        "body": base64.b64encode(response.content).decode(),
                    },
                    message.get("sessionId"),
                )
            if message.get("method") == "Runtime.exceptionThrown":
                errors.append(message["params"])

        def call(method, params=None, session=None):
            identifier = send(method, params, session)
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                message = messages.get(timeout=20)
                if message.get("id") == identifier:
                    if "error" in message:
                        raise RuntimeError(message["error"])
                    return message.get("result", {})
                handle(message)
            raise TimeoutError(method)

        try:
            target = call("Target.createTarget", {"url": "about:blank"})["targetId"]
            session = call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
            call("Fetch.enable", {"patterns": [{"urlPattern": "http://recallops.test/*"}]}, session)
            call("Runtime.enable", session=session)
            call("Page.enable", session=session)
            call(
                "Emulation.setDeviceMetricsOverride",
                {"width": 1440, "height": 1050, "deviceScaleFactor": 1, "mobile": False},
                session,
            )
            call("Page.navigate", {"url": "http://recallops.test/"}, session)

            def evaluate(expression):
                result = call(
                    "Runtime.evaluate", {"expression": expression, "returnByValue": True, "awaitPromise": True}, session
                )
                if "exceptionDetails" in result:
                    raise AssertionError(result["exceptionDetails"])
                return result["result"].get("value")

            def wait(expression):
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    if evaluate(expression):
                        return
                    time.sleep(0.05)
                raise AssertionError("Timed out: " + expression)

            wait("document.querySelector('#auth-form') !== null")
            evaluate(
                "document.querySelector('#auth-form input').value='aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'; document.querySelector('#auth-form').requestSubmit()"
            )
            wait("document.querySelector('h1')?.textContent.includes('wiser')")
            evaluate("document.querySelector('[data-seed]').click()")
            wait("document.querySelectorAll('tbody tr').length === 5")
            # Navigate all primary pages, then exercise actual forms and comparisons.
            for page in ("memories", "history", "analytics", "settings", "compare", "incidents"):
                evaluate("location.hash=" + json.dumps(page))
                wait(
                    "document.querySelector('#breadcrumb').textContent === "
                    + json.dumps(
                        {
                            "memories": "Memory explorer",
                            "history": "Incident history",
                            "analytics": "Learning analytics",
                            "settings": "Settings & connections",
                            "compare": "Comparison lab",
                            "incidents": "Incident workspace",
                        }[page]
                    )
                )
            evaluate("document.querySelector('[data-new]').click()")
            wait("document.querySelector('dialog').open")
            evaluate("""(() => {const f=document.querySelector('#incident-form');
              for(const [k,v] of Object.entries({title:'Browser test <img src=x onerror=alert(1)>',service:'browser-api',description:'Database connection pool exhausted after scaling',logs:'PoolTimeout active=100'})) f.elements[k].value=v;
              f.requestSubmit();})()""")
            wait("document.querySelector('h1')?.textContent.includes('Browser test')")
            assert evaluate("document.querySelector('h1 img') === null"), "Stored XSS"
            evaluate("document.querySelector('[data-investigate]').click()")
            wait("document.querySelector('.analysis-top') !== null")
            evaluate("""(() => {const f=document.querySelector('#feedback-form');
              f.elements.root_cause.value='Aggregate connection pool pressure';
              f.elements.resolution.value='Reduced pool after review';
              f.elements.duration_minutes.value='12'; f.requestSubmit();})()""")
            wait(
                "document.querySelector('h2')?.textContent === 'Incident context' && !document.querySelector('#feedback-form')"
            )
            evaluate("location.hash='compare'")
            wait("document.querySelector('[data-compare]') !== null")
            evaluate(
                "document.querySelector('#compare-incident').value='DEMO-1002'; document.querySelector('[data-compare]').click()"
            )
            wait("document.querySelector('.compare-grid') !== null")
            assert evaluate("document.querySelectorAll('.compare-grid .evidence').length > 0")
            evaluate("location.hash='history'")
            wait("document.querySelector('#history-incident') !== null")
            evaluate(
                "document.querySelector('#history-incident').selectedIndex=1; document.querySelector('[data-history]').click()"
            )
            wait("document.querySelector('.timeline .analysis-top') !== null")
            evaluate("location.hash='overview'")
            wait("document.querySelector('.hero') !== null")
            evaluate("document.querySelector('[data-guided]').click()")
            wait("document.querySelector('.compare-grid') !== null && location.hash === '#compare'")
            evaluate("location.hash='overview'")
            wait("document.querySelector('.hero') !== null")
            screenshot = call("Page.captureScreenshot", {"format": "png"}, session)
            output = Path("data/browser-desktop.png")
            output.parent.mkdir(exist_ok=True)
            output.write_bytes(base64.b64decode(screenshot["data"]))
            call(
                "Emulation.setDeviceMetricsOverride",
                {"width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": True},
                session,
            )
            assert evaluate("document.documentElement.scrollWidth <= innerWidth"), "Mobile horizontal overflow"
            output = Path("data/browser-mobile.png")
            output.write_bytes(base64.b64decode(call("Page.captureScreenshot", {"format": "png"}, session)["data"]))
            assert not errors, errors
            print(
                json.dumps(
                    {
                        "status": "passed",
                        "checks": [
                            "authenticated login",
                            "six page routes",
                            "investigation timeline",
                            "guided demo",
                            "demo seed",
                            "create form",
                            "stored XSS escaping",
                            "investigation",
                            "feedback retention",
                            "memory comparison",
                            "mobile overflow",
                            "no uncaught browser errors",
                        ],
                    }
                )
            )
        finally:
            proc.terminate()
            proc.wait(timeout=10)
            os.close(write_in)
            os.close(read_out)


if __name__ == "__main__":
    main()
