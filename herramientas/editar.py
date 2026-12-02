"""Edita un video para la web en una pasada: quita tramos, pone una imagen sobre otro tramo (con su audio),
limpia el ruido de fondo, aplica el giro, comprime a 720p H.264/AAC con 'faststart'.
Uso: python editar.py entrada.mp4 salida.mp4 imagen.png"""
import sys
from fractions import Fraction
import av
import numpy as np
import noisereduce as nr
from PIL import Image
import av.logging

av.logging.set_level(av.logging.WARNING)  # errores de ffmpeg al log

entrada, salida, ruta_img = sys.argv[1:4]
LIMITE = float(sys.argv[4]) if len(sys.argv) > 4 else None  # segundos, solo para pruebas
CORTES = [(18 * 60 + 31, 18 * 60 + 38), (18 * 60 + 43, 19 * 60 + 10)]   # segundos del original a quitar
IMAGEN = (10 * 60 + 37, 10 * 60 + 42)                                     # tramo donde se ve la foto


def cortado(t):
    return any(a <= t < b for a, b in CORTES)


def nuevo_t(t):  # tiempo en el video final
    return t - sum(min(t, b) - a for a, b in CORTES if t > a)


assert nuevo_t(18 * 60 + 40) == 18 * 60 + 33 and nuevo_t(20 * 60) == 20 * 60 - 7 - 27

src = av.open(entrada)
iv, ia = src.streams.video[0], src.streams.audio[0]
r = ia.rate

# 1) audio completo en mono -> quitar cortes -> limpiar ruido -> mismo volumen general
print("leyendo audio...", flush=True)
x = np.concatenate([f.to_ndarray().mean(axis=0) for f in src.decode(ia)]).astype(np.float32)
if LIMITE:
    x = x[:int(LIMITE * r)]
tramos = [0] + [s for c in CORTES for s in c] + [len(x) / r]  # 0, inicio1, fin1, inicio2, fin2, final: se conservan los pares
x = np.concatenate([x[int(tramos[i] * r):int(tramos[i + 1] * r)] for i in range(0, len(tramos), 2)])
print("limpiando ruido...", flush=True)
y = nr.reduce_noise(y=x, sr=r, stationary=False, prop_decrease=0.85)
y = np.clip(y * np.sqrt((x ** 2).mean() / ((y ** 2).mean() + 1e-12)), -0.99, 0.99).astype(np.float32)
del x

# 2) video
src.seek(0)
primero = next(src.decode(iv))
giro = int(getattr(primero, "rotation", 0) or 0)
src.seek(0)
ancho, alto = (iv.height, iv.width) if giro % 180 else (iv.width, iv.height)
escala = 1280 / max(ancho, alto)
ancho, alto = int(ancho * escala) // 2 * 2, int(alto * escala) // 2 * 2
w0, h0 = (alto, ancho) if giro % 180 else (ancho, alto)

foto = Image.open(ruta_img).convert("RGB")
foto = foto.resize((ancho, round(foto.height * ancho / foto.width)), Image.LANCZOS)
lienzo = np.zeros((alto, ancho, 3), np.uint8)
y0 = (alto - foto.height) // 2
lienzo[y0:y0 + foto.height] = np.asarray(foto)

dst = av.open(salida, "w", options={"movflags": "+faststart"})
ov = dst.add_stream("libx264", rate=iv.average_rate)
ov.width, ov.height, ov.pix_fmt, ov.time_base = ancho, alto, "yuv420p", iv.time_base
ov.codec_context.time_base = iv.time_base  # si el codificador usa 1/30 s, cuadros muy juntos del celular chocan en el mismo instante
ov.options = {"crf": "24", "preset": "medium", "profile": "high", "maxrate": "2500k", "bufsize": "5000k", "bf": "0"}  # sin cuadros B: el ritmo variable del celular rompia el orden pts/dts
oa = dst.add_stream("aac", rate=r, layout="mono")
oa.bit_rate = 128_000

hecho = 0  # muestras de audio ya escritas; se intercalan con el video para que la web lo cargue fluido


def audio_hasta(t):
    global hecho
    fin = len(y) if t == float("inf") else min(len(y), int(t * r))
    while hecho + 1024 <= fin or (t == float("inf") and hecho < len(y)):
        f = av.AudioFrame.from_ndarray(y[None, hecho:hecho + 1024], format="fltp", layout="mono")
        f.sample_rate, f.pts, f.time_base = r, hecho, Fraction(1, r)
        hecho += f.samples
        dst.mux(oa.encode(f))


print("video...", flush=True)
ultimo_pts = -1
for c in src.decode(iv):
    if c.time is None:
        continue
    t = float(c.time)
    if int(t) % 60 == 0 and abs(t - int(t)) < 0.04:
        print("min", int(t) // 60, flush=True)
    if LIMITE and t > LIMITE:
        break
    if cortado(t):
        continue
    pts = round(nuevo_t(t) / iv.time_base)
    if pts <= ultimo_pts:  # el original trae algunos cuadros con marca de tiempo repetida: se omiten
        continue
    ultimo_pts = pts
    if IMAGEN[0] <= t < IMAGEN[1]:
        rgb = lienzo
    else:
        rgb = c.reformat(width=w0, height=h0, format="rgb24").to_ndarray()
        if giro:
            rgb = np.ascontiguousarray(np.rot90(rgb, k=giro // 90))
    f = av.VideoFrame.from_ndarray(rgb, format="rgb24").reformat(format="yuv420p")
    tn = nuevo_t(t)
    f.pts, f.time_base = pts, iv.time_base
    dst.mux(ov.encode(f))
    audio_hasta(tn)
dst.mux(ov.encode())
audio_hasta(float("inf"))
dst.mux(oa.encode())
dst.close()
print("listo", ancho, "x", alto, "duracion final", round(len(y) / r / 60, 2), "min")
