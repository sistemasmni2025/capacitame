"""Transcribe cada videos/clXX-*.mp4 terminado que aun no tenga su clXX.vtt; espera mientras el lote siga corriendo."""
import glob
import os
import subprocess
import sys
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
VIDEOS = os.path.join(AQUI, "..", "videos")
TEXTOS = os.path.join(AQUI, "transcripciones")
os.makedirs(TEXTOS, exist_ok=True)

while True:
    pendientes = [v for v in sorted(glob.glob(os.path.join(VIDEOS, "cl*.mp4")))
                  if not v.endswith(".tmp.mp4") and not os.path.exists(os.path.join(VIDEOS, os.path.basename(v).split("-")[0] + ".vtt"))]
    for v in pendientes:
        clave = os.path.basename(v).split("-")[0]
        print("transcribiendo", clave, flush=True)
        subprocess.run([sys.executable, "-I", os.path.join(AQUI, "transcribir.py"), v,
                        os.path.join(VIDEOS, clave + ".vtt"), os.path.join(TEXTOS, clave + ".txt")], check=True)
    if not pendientes:
        if "salida=" in open(os.path.join(AQUI, "lote.log"), encoding="utf-8", errors="ignore").read():
            break
        time.sleep(30)
print("TRANSCRIPCIONES COMPLETAS", flush=True)
