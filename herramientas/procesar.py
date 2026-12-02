"""Procesa un video para Capacitame en una pasada: recorta, gira, quita ruido, pone las marcas de agua
(Multi Servicios izquierda, Gas Express derecha) y comprime a H.264/AAC con 'faststart'.
No agranda videos chicos: el lado largo queda en min(original, 1280).
Uso: python procesar.py entrada.mp4 salida.mp4 [--hasta S] [--quitar-final S] [--giro GRADOS]
  --hasta S          conserva solo hasta el segundo S
  --quitar-final S   quita los ultimos S segundos
  --giro GRADOS      fuerza el giro (p. ej. -90) cuando el celular lo guardo mal"""
import argparse
import os
from fractions import Fraction

import av
import noisereduce as nr
import numpy as np
from PIL import Image

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets")
MARCAS = (("izq", "marca-multiservicios.png"), ("der", "marca-agua.png"))

ap = argparse.ArgumentParser()
ap.add_argument("entrada")
ap.add_argument("salida")
ap.add_argument("--hasta", type=float)
ap.add_argument("--quitar-final", type=float)
ap.add_argument("--giro", type=int)
a = ap.parse_args()

src = av.open(a.entrada)
iv, ia = src.streams.video[0], src.streams.audio[0]
total = float(src.duration) / 1e6
fin = min(a.hasta or total, total - (a.quitar_final or 0))
assert 0 < fin <= total, (fin, total)

# 1) audio: mono, recortado, sin ruido de fondo y con el mismo volumen general
x = np.concatenate([f.to_ndarray().mean(axis=0) for f in src.decode(ia)]).astype(np.float32)
r = ia.rate
x = x[:int(fin * r)]
y = nr.reduce_noise(y=x, sr=r, stationary=False, prop_decrease=0.85)
y = np.clip(y * np.sqrt((x ** 2).mean() / ((y ** 2).mean() + 1e-12)), -0.99, 0.99).astype(np.float32)
del x

# 2) geometria: giro (metadato o forzado) y tamano de salida
src.seek(0)
giro = a.giro if a.giro is not None else int(getattr(next(src.decode(iv)), "rotation", 0) or 0)
src.seek(0)
ancho, alto = (iv.height, iv.width) if giro % 180 else (iv.width, iv.height)
escala = min(1.0, 1280 / max(ancho, alto))
ancho, alto = int(ancho * escala) // 2 * 2, int(alto * escala) // 2 * 2
w0, h0 = (alto, ancho) if giro % 180 else (ancho, alto)

capas = []
for lado, archivo in MARCAS:
    m = Image.open(os.path.join(ASSETS, archivo)).convert("RGBA")
    mw = round(ancho * 0.24)
    m = np.asarray(m.resize((mw, round(m.height * mw / m.width)), Image.LANCZOS)).astype(np.float32)
    x0 = ancho - mw - round(ancho * 0.035) if lado == "der" else round(ancho * 0.035)
    y0 = round(ancho * 0.035)
    capas.append((y0, y0 + m.shape[0], x0, x0 + mw, m[..., 3:] / 255, m[..., :3]))

dst = av.open(a.salida, "w", options={"movflags": "+faststart"})
ov = dst.add_stream("libx264", rate=iv.average_rate)
ov.width, ov.height, ov.pix_fmt, ov.time_base = ancho, alto, "yuv420p", iv.time_base
ov.codec_context.time_base = iv.time_base  # misma precision que el original: el ritmo irregular del celular no choca
ov.options = {"crf": "23", "preset": "medium", "profile": "high", "maxrate": "2500k", "bufsize": "5000k", "bf": "0"}
oa = dst.add_stream("aac", rate=r, layout="mono")
oa.bit_rate = 112_000
hecho = 0


def audio_hasta(t):
    global hecho
    tope = len(y) if t is None else min(len(y), int(t * r))
    while hecho < tope and (t is None or hecho + 1024 <= tope):
        f = av.AudioFrame.from_ndarray(y[None, hecho:hecho + 1024], format="fltp", layout="mono")
        f.sample_rate, f.pts, f.time_base = r, hecho, Fraction(1, r)
        hecho += f.samples
        dst.mux(oa.encode(f))


ultimo = -1
for c in src.decode(iv):
    if c.time is None or c.pts is None or c.pts <= ultimo:
        continue
    if c.time >= fin:
        break
    ultimo = c.pts
    rgb = c.reformat(width=w0, height=h0, format="rgb24").to_ndarray()
    if giro:
        rgb = np.ascontiguousarray(np.rot90(rgb, k=giro // 90))  # k negativo = horario
    for ya, yb, xa, xb, alfa, color in capas:
        zona = rgb[ya:yb, xa:xb].astype(np.float32)
        rgb[ya:yb, xa:xb] = (zona * (1 - alfa) + color * alfa).astype(np.uint8)
    f = av.VideoFrame.from_ndarray(rgb, format="rgb24").reformat(format="yuv420p")
    f.pts, f.time_base = c.pts, c.time_base
    dst.mux(ov.encode(f))
    audio_hasta(float(c.time))
dst.mux(ov.encode())
audio_hasta(None)
dst.mux(oa.encode())
dst.close()
print(f"listo {ancho}x{alto} {fin:.1f}s", flush=True)
