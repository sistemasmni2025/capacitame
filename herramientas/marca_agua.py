"""Pone marcas de agua (PNG con transparencia) en las esquinas superiores de un video.
El audio se copia tal cual (sin recomprimir) y los tiempos se conservan, asi los subtitulos .vtt siguen sirviendo.
Uso: python marca_agua.py entrada.mp4 salida.mp4 der:logo1.png [izq:logo2.png] [segundos_de_prueba]"""
import sys
import av
import numpy as np
from PIL import Image

entrada, salida = sys.argv[1:3]
MARCAS = [a.split(":", 1) for a in sys.argv[3:] if a.startswith(("der:", "izq:"))]
LIMITE = next((float(a) for a in sys.argv[3:] if a.replace(".", "").isdigit()), None)
ANCHO_MARCA, MARGEN = 0.24, 0.035  # proporcion del ancho del video

src = av.open(entrada)
iv, ia = src.streams.video[0], src.streams.audio[0]
w, h = iv.width, iv.height

capas = []  # (y0, y1, x0, x1, alfa, color) de cada logo ya escalado
for lado, ruta in MARCAS:
    marca = Image.open(ruta).convert("RGBA")
    mw = round(w * ANCHO_MARCA)
    marca = marca.resize((mw, round(marca.height * mw / marca.width)), Image.LANCZOS)
    m = np.asarray(marca).astype(np.float32)
    x0 = w - mw - round(w * MARGEN) if lado == "der" else round(w * MARGEN)
    y0 = round(w * MARGEN)
    capas.append((y0, y0 + marca.height, x0, x0 + mw, m[..., 3:] / 255, m[..., :3]))
assert capas, "falta al menos una marca der:archivo.png o izq:archivo.png"

dst = av.open(salida, "w", options={"movflags": "+faststart"})
ov = dst.add_stream("libx264", rate=iv.average_rate)
ov.width, ov.height, ov.pix_fmt, ov.time_base = w, h, "yuv420p", iv.time_base
ov.codec_context.time_base = iv.time_base  # misma precision que el original: evita marcas de tiempo repetidas
ov.options = {"crf": "20", "preset": "medium", "profile": "high", "maxrate": "3000k", "bufsize": "6000k", "bf": "0"}
oa = dst.add_stream_from_template(ia)

ultimo = -1
for paquete in src.demux(iv, ia):
    if LIMITE and paquete.pts is not None and float(paquete.pts * paquete.time_base) > LIMITE:
        break
    if paquete.stream is ia:
        if paquete.dts is not None:
            paquete.stream = oa
            dst.mux(paquete)
        continue
    for c in paquete.decode():
        if c.pts is None or c.pts <= ultimo:
            continue
        ultimo = c.pts
        rgb = c.to_ndarray(format="rgb24")
        for y0, y1, x0, x1, alfa, color in capas:
            zona = rgb[y0:y1, x0:x1].astype(np.float32)
            rgb[y0:y1, x0:x1] = (zona * (1 - alfa) + color * alfa).astype(np.uint8)
        f = av.VideoFrame.from_ndarray(rgb, format="rgb24").reformat(format="yuv420p")
        f.pts, f.time_base = c.pts, c.time_base
        dst.mux(ov.encode(f))
dst.mux(ov.encode())
dst.close()
print("listo", w, "x", h)
