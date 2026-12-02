"""Transcribe un video a WebVTT con faster-whisper (local). Uso: python transcribir.py video.mp4 salida.vtt texto.txt"""
import sys
from faster_whisper import WhisperModel

video, vtt, txt = sys.argv[1:4]


def ts(s):
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}"


modelo = WhisperModel("small", device="cpu", compute_type="int8")
segmentos, info = modelo.transcribe(video, language="es", vad_filter=True, beam_size=5)
with open(vtt, "w", encoding="utf-8", newline="\n") as fv, open(txt, "w", encoding="utf-8") as ft:
    fv.write("WEBVTT\n\n")
    for s in segmentos:
        t = s.text.strip()
        fv.write(f"{ts(s.start)} --> {ts(s.end)}\n{t}\n\n")
        ft.write(f"[{int(s.start // 60)}:{int(s.start % 60):02d}] {t}\n")
print("listo", round(info.duration / 60, 1), "min")
