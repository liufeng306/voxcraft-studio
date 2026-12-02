"""配音工作台桌面主入口：启动本机服务 + pywebview 原生 macOS 窗口，关窗即释放模型内存。"""
from __future__ import annotations

import socket
import sys
import threading
import time

from server import start_server
from tts_engine import engine

PORT = 43117


def _port_open(port: int) -> bool:
    s = socket.socket()
    s.settimeout(0.25)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def main() -> None:
    headless = "--server-only" in sys.argv
    httpd = None
    if not _port_open(PORT):
        httpd = start_server(PORT)
        if headless:
            print(f"Peiyin Studio running at http://127.0.0.1:{PORT}/", flush=True)
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                engine.unload()
            return
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        for _ in range(50):
            if _port_open(PORT):
                break
            time.sleep(0.1)

    import webview

    window = webview.create_window(
        "声绘 · VoxCraft Studio",
        f"http://127.0.0.1:{PORT}/",
        width=1220,
        height=800,
        min_size=(960, 640),
    )

    def _on_closed() -> None:
        engine.unload()
        if httpd is not None:
            threading.Thread(target=httpd.shutdown, daemon=True).start()

    window.events.closed += _on_closed
    webview.start()


if __name__ == "__main__":
    main()
