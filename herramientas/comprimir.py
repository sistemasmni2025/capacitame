"""Recomprime un video para web: H.264 a 720p, AAC 128k, 'faststart' (arranca sin descargar todo)
y aplica el giro de los metadatos a los pixeles. Uso: python comprimir.py entrada.mp4 salida.mp4"""
import sys
import av
import numpy as np

entrada, salida = sys.argv[1:3]
src = av.open(entrada)
iv, ia = src.streams.video[0], src.streams.audio[0]

# giro guardado en metadatos (videos de celular): se lee del primer cuadro
primero = next(src.decode(iv))
giro = int(getattr(primero, "rotation", 0) or 0)  # -90 = vertical grabado de lado
src.seek(0)
ancho, alto = (iv.height, iv.width) if giro % 180 else (iv.width, iv.height)
escala = 1280 / max(ancho, alto)
ancho, alto = int(ancho * escala) // 2 * 2, int(alto * escala) // 2 * 2

dst = av.open(salida, "w", options={"movflags": "+faststart"})
ov = dst.add_stream("libx264", rate=iv.average_rate)
ov.width, ov.height, ov.pix_fmt = ancho, alto, "yuv420p"
ov.time_base = iv.time_base
ov.options = {"crf": "24", "preset": "medium", "profile": "high", "maxrate": "2500k", "bufsize": "5000k"}
oa = dst.add_stream("aac", rate=ia.rate)
oa.bit_rate = 128_000
resampler = av.AudioResampler(format="fltp", layout=ia.layout, rate=ia.rate)

# antes de girar, el cuadro llega de lado: se escala con ancho/alto intercambiados
w0, h0 = (alto, ancho) if giro % 180 else (ancho, alto)
limite = float(sys.argv[3]) if len(sys.argv) > 3 else None  # segundos, para pruebas
for paquete in src.demux(iv, ia):
    if limite and paquete.pts is not None and float(paquete.pts * paquete.time_base) > limite:
        break
    for cuadro in paquete.decode():
        if paquete.stream is iv:
            rgb = cuadro.reformat(width=w0, height=h0, format="rgb24").to_ndarray()
            if giro:
                rgb = np.ascontiguousarray(np.rot90(rgb, k=giro // 90))  # rot90 con k negativo = horario
            nuevo = av.VideoFrame.from_ndarray(rgb, format="rgb24").reformat(format="yuv420p")
            nuevo.pts, nuevo.time_base = cuadro.pts, cuadro.time_base
            dst.mux(ov.encode(nuevo))
        else:
            for a in resampler.resample(cuadro):
                dst.mux(oa.encode(a))
dst.mux(ov.encode())
dst.mux(oa.encode())
dst.close()
print("listo", ancho, "x", alto)
