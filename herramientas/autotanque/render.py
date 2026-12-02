"""Arma el video del recorrido por el autotanque: laminas del PDF + guia animado + voz + subtitulos.
Uso: python render.py salida.mp4 salida.vtt [escena_inicial escena_final]   (las escenas son para muestras)"""
import json
import math
import os
import sys
from fractions import Fraction

import av
import numpy as np
from PIL import Image, ImageDraw, ImageFont

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
from personaje import dibujar, HOMBRO, H as GUIA_H  # noqa: E402
ASSETS = os.path.join(AQUI, "..", "..", "assets")
ANCHO, ALTO, FPS = 1280, 720, 30
VISTA_W, VISTA_H = 1456, 816          # escala en que estan las coordenadas del guion
ESCALA_GUIA, GUIA_X = 0.71, -50      # mascota grande, cortada a la cadera por la orilla inferior
NARANJA, AMARILLO = (242, 106, 27), (255, 210, 63)

salida, salida_vtt = sys.argv[1:3]
guion = json.load(open(os.path.join(AQUI, "guion.json"), encoding="utf-8"))
escenas = guion["escenas"]
desde, hasta = (int(sys.argv[3]), int(sys.argv[4])) if len(sys.argv) > 4 else (0, len(escenas) - 1)
indices = list(range(desde, hasta + 1))

laminas = {n: Image.open(os.path.join(AQUI, f"lamina{n}.png")).convert("RGB") for n in (1, 2)}
LW, LH = laminas[1].size
KX, KY = LW / VISTA_W, LH / VISTA_H
fuente = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 34)


def marca(nombre, ancho=190):
    im = Image.open(os.path.join(ASSETS, nombre)).convert("RGBA")
    return im.resize((ancho, round(im.height * ancho / im.width)), Image.LANCZOS)


MARCA_IZQ, MARCA_DER = marca("marca-multiservicios.png"), marca("marca-agua.png")


def leer_audio(ruta):
    c = av.open(ruta)
    rs = av.AudioResampler(format="flt", layout="mono", rate=24000)
    partes = [f2.to_ndarray().reshape(-1) for f in c.decode(audio=0) for f2 in rs.resample(f)]
    return np.concatenate(partes).astype(np.float32)


def camara(e):
    """(zoom, izquierda, arriba) del recorte de la lamina y posicion del objetivo."""
    if not e["r"]:
        return 1.0, 0.0, 0.0
    z = min(max(300 / (e["r"] * KX), 1.0), 3.2)
    cw, ch = LW / z, LH / z
    tx, ty = e["x"] * KX, e["y"] * KY
    izq = min(max(tx - 0.64 * cw, 0), LW - cw)  # el objetivo queda a la derecha del guia
    arr = min(max(ty - 0.5 * ch, 0), LH - ch)
    return z, izq, arr


def suave(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


# ---- linea de tiempo ----
plan, t = [], 0.0
for n, i in enumerate(indices):
    e = escenas[i]
    voz = leer_audio(os.path.join(AQUI, "audio", f"{i:02d}.mp3"))
    previa = escenas[indices[n - 1]] if n else None
    mov = 2.0 if n == 0 else (0.8 if previa["lamina"] != e["lamina"] else 1.0)
    plan.append({"i": i, "e": e, "ini": t, "mov": mov, "voz": voz, "habla": len(voz) / 24000, "cam": camara(e),
                 "cam_prev": camara(previa) if previa else camara(e), "lam_prev": previa["lamina"] if previa else e["lamina"]})
    t += mov + len(voz) / 24000 + 0.6
TOTAL = t
for p in plan:  # volumen de la voz por cuadro, para mover la boca
    v = p["voz"]
    n = max(1, int(p["habla"] * FPS))
    rms = np.array([np.sqrt(np.mean(v[int(k / FPS * 24000):int((k + 1) / FPS * 24000)] ** 2) + 1e-12) for k in range(n)])
    p["rms"] = rms / (np.percentile(rms, 95) + 1e-9)

YY, XX = np.mgrid[0:ALTO, 0:ANCHO].astype(np.float32)


def fondo(lam, cam):
    z, izq, arr = cam
    return laminas[lam].resize((ANCHO, ALTO), Image.BILINEAR, box=(izq, arr, izq + LW / z, arr + LH / z))


def a_pantalla(e, cam):
    z, izq, arr = cam
    s = ANCHO / (LW / z)
    return (e["x"] * KX - izq) * s, (e["y"] * KY - arr) * s, e["r"] * KX * s


def interp(c0, c1, a):
    return (math.exp(math.log(c0[0]) + (math.log(c1[0]) - math.log(c0[0])) * a), c0[1] + (c1[1] - c0[1]) * a, c0[2] + (c1[2] - c0[2]) * a)


def angulo_hacia(x, y, guia_y):
    hx, hy = GUIA_X + HOMBRO[0] * ESCALA_GUIA, guia_y + HOMBRO[1] * ESCALA_GUIA
    return min(max(math.degrees(math.atan2(y - hy, x - hx)), -60), 35)


cache_guia = {}


def guia(boca, gesto, ang, parp):
    clave = (boca, gesto, round(ang / 3) * 3, parp)
    if clave not in cache_guia:
        im = dibujar(*clave)
        cache_guia[clave] = im.resize((round(im.width * ESCALA_GUIA), round(im.height * ESCALA_GUIA)), Image.LANCZOS)
    return cache_guia[clave]


def cuadro(t):
    p = next((p for p in reversed(plan) if t >= p["ini"]), plan[0])
    e, lt = p["e"], t - p["ini"]
    a = suave(lt / p["mov"])
    # fondo: movimiento de camara o fundido al cambiar de lamina
    if p["lam_prev"] != e["lamina"] and lt < p["mov"]:
        img = Image.blend(fondo(p["lam_prev"], p["cam_prev"]), fondo(e["lamina"], p["cam"]), a)
        cam = p["cam"]
    else:
        cam = interp(p["cam_prev"], p["cam"], a)
        img = fondo(e["lamina"], cam)
    hablando = lt - p["mov"]
    guia_alto = round(GUIA_H * ESCALA_GUIA)
    guia_y = ALTO - guia_alto
    # resaltado: oscurece alrededor y anillo pulsante sobre el componente
    if e["r"] and hablando > 0:
        fx, fy, fr = a_pantalla(e, cam)
        R = fr * 1.15 * (1 + 0.04 * math.sin(t * 9.4))
        aparece = suave(hablando / 0.35)
        dist = np.sqrt((XX - fx) ** 2 + (YY - fy) ** 2)
        sombra = np.clip((dist - R) / 18, 0, 1) * 0.5 * aparece
        arr = np.asarray(img).astype(np.float32) * (1 - sombra[..., None])
        img = Image.fromarray(arr.astype(np.uint8))
        d = ImageDraw.Draw(img)
        d.ellipse([fx - R, fy - R, fx + R, fy + R], outline=AMARILLO, width=6)
        objetivo = (fx, fy)
    else:
        objetivo = None
    img = img.convert("RGBA")
    # titulo del componente
    if e["nombre"] and hablando > 0:
        caja = fuente.getbbox(e["nombre"])
        tw = caja[2] - caja[0]
        capa = Image.new("RGBA", img.size, (0, 0, 0, 0))
        dc = ImageDraw.Draw(capa)
        x0 = (ANCHO - tw) / 2 - 24
        dc.rounded_rectangle([x0, 22, x0 + tw + 48, 84], 16, fill=NARANJA + (int(235 * suave(hablando / 0.3)),))
        dc.text((x0 + 24, 30), e["nombre"], font=fuente, fill=(255, 255, 255, int(255 * suave(hablando / 0.3))))
        img.alpha_composite(capa)
    # guia: entra deslizandose, saluda, senala cada componente, pulgar arriba en transiciones, se despide
    gx = GUIA_X
    if p is plan[0] and lt < p["mov"]:
        gx = -520 + (GUIA_X + 520) * suave(lt / p["mov"])
    ultima = p is plan[-1] and indices[-1] == len(escenas) - 1
    ang, gesto = 0, "reposo"
    if objetivo:
        gesto, ang = "apunta", angulo_hacia(*objetivo, guia_y)
    elif hablando > 0 and ((p is plan[0] and indices[0] == 0 and hablando < 2.6) or (ultima and hablando > p["habla"] - 3)):
        gesto, ang = "saluda", 12 * math.sin(t * 9)
    elif hablando > 0 and e["r"] == 0:
        gesto = "pulgar"
    if hablando > 0 and int(hablando * FPS) < len(p["rms"]):
        v = p["rms"][int(hablando * FPS)]
        boca = 2 if v > 0.6 else (1 if v > 0.22 else 0)
    else:
        boca = 0
    parp = (t % 3.7) < 0.12
    bob = int(3 + 3 * math.sin(t * 6)) if hablando > 0 else 0  # solo hacia abajo: no deja hueco en la orilla
    img.alpha_composite(guia(boca, gesto, ang, parp), (int(gx), guia_y + bob))
    img.alpha_composite(MARCA_IZQ, (16, 16))
    img.alpha_composite(MARCA_DER, (ANCHO - MARCA_DER.width - 16, 16))
    return img.convert("RGB")


# ---- audio completo (voz con silencios en los movimientos y pausas) ----
pista = np.zeros(int(TOTAL * 24000) + 24000, np.float32)
for p in plan:
    k = int((p["ini"] + p["mov"]) * 24000)
    pista[k:k + len(p["voz"])] = p["voz"]
pista = pista[:int(TOTAL * 24000)]

dst = av.open(salida, "w", options={"movflags": "+faststart"})
ov = dst.add_stream("libx264", rate=FPS)
ov.width, ov.height, ov.pix_fmt = ANCHO, ALTO, "yuv420p"
ov.codec_context.time_base = Fraction(1, FPS)
ov.options = {"crf": "20", "preset": "medium", "profile": "high"}
oa = dst.add_stream("aac", rate=24000, layout="mono")
oa.bit_rate = 96_000
hecho = 0
for k in range(int(TOTAL * FPS)):
    f = av.VideoFrame.from_image(cuadro(k / FPS))
    f.pts = k
    dst.mux(ov.encode(f))
    fin = min(len(pista), int((k + 1) / FPS * 24000))
    while hecho + 1024 <= fin or (k == int(TOTAL * FPS) - 1 and hecho < len(pista)):
        a = av.AudioFrame.from_ndarray(pista[None, hecho:hecho + 1024], format="fltp", layout="mono")
        a.sample_rate, a.pts, a.time_base = 24000, hecho, Fraction(1, 24000)
        hecho += a.samples
        dst.mux(oa.encode(a))
    if k % (FPS * 10) == 0:
        print(f"{k / FPS:.0f}/{TOTAL:.0f} s", flush=True)
dst.mux(ov.encode())
dst.mux(oa.encode())
dst.close()


# ---- subtitulos: cada frase con su parte proporcional del tiempo de voz ----
def ts(s):
    return f"{int(s // 3600):02d}:{int(s % 3600 // 60):02d}:{s % 60:06.3f}"


with open(salida_vtt, "w", encoding="utf-8", newline="\n") as fv:
    fv.write("WEBVTT\n\n")
    for p in plan:
        trozos, actual = [], []
        for palabra in p["e"]["texto"].split():
            actual.append(palabra)
            if (palabra[-1] in ".,:;!?" and len(actual) >= 5) or len(actual) >= 13:
                trozos.append(" ".join(actual)); actual = []
        if actual:
            trozos.append(" ".join(actual))
        total_chars, t0 = sum(len(x) for x in trozos), p["ini"] + p["mov"]
        for x in trozos:
            dur = p["habla"] * len(x) / total_chars
            fv.write(f"{ts(t0)} --> {ts(t0 + dur)}\n{x}\n\n")
            t0 += dur
print("listo", round(TOTAL, 1), "s")
