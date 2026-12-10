"""Hamoru Beat を起動する: python run.py"""

import threading
import webbrowser

import uvicorn

HOST, PORT = "127.0.0.1", 17890

if __name__ == "__main__":
    url = f"http://{HOST}:{PORT}/"
    print(f"\n  Hamoru Beat を起動しました →  {url}\n  配信用歌詞 →  {url}live\n  終了するには Ctrl+C\n")
    threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run("hamoru.server:app", host=HOST, port=PORT, log_level="warning")
