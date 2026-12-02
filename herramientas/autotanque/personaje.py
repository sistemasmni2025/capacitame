"""Mascota guia de Gas Express Nieto (original), con volumen tipo 3D dibujado con Pillow + numpy.
Se ve de la cadera para arriba, como una mascota de marca.
dibujar(boca, gesto, angulo, parpadeo) -> RGBA de W x H (espacio de diseno).
boca: 0 sonrisa, 1 entreabierta, 2 abierta. gesto: "apunta" (usa angulo, 0 = derecha, negativo = arriba),
"pulgar", "saluda" (angulo mueve la mano), "reposo"."""
import math
import os
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

AQUI = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(AQUI, "..", "..", "assets")
S = 2
W, H = 660, 760  # ancho extra: la mano que senala no se corta
HOMBRO = (372, 448)  # hombro del brazo que gesticula

PIEL = ((236, 178, 140), (196, 128, 92))
CAMISA = ((168, 200, 238), (104, 142, 198))
CHALECO = ((255, 132, 48), (214, 78, 10))
CASCO = ((255, 150, 62), (222, 92, 14))
JEANS = ((76, 110, 168), (44, 66, 110))
NARIZ = ((240, 160, 122), (198, 112, 80))


class _Relleno:
    """ImageDraw que rellena por defecto (sin fill, Pillow solo dibuja el contorno)."""
    def __init__(self, d):
        self.d = d

    def __getattr__(self, nombre):
        f = getattr(self.d, nombre)
        return lambda *a, **k: f(*a, **({"fill": 255} | k))


def mascara(fn):
    m = Image.new("L", (W * S, H * S), 0)
    fn(_Relleno(ImageDraw.Draw(m)), lambda *p: [v * S for v in p])
    return m


def pintar(lienzo, m, colores, luz=(0.35, 0.22), volumen=0.16):
    """Rellena la mascara con degradado vertical, sombra en bordes (volumen) y un brillo suave."""
    caja = m.getbbox()
    if not caja:
        return
    x0, y0, x1, y1 = caja
    sub = np.asarray(m.crop(caja), np.float32) / 255
    h, w = sub.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    t = (yy / max(h - 1, 1))[..., None]
    c1, c2 = np.array(colores[0], np.float32), np.array(colores[1], np.float32)
    color = c1 * (1 - t) + c2 * t
    borde = np.asarray(m.crop(caja).filter(ImageFilter.GaussianBlur(max(w, h) * volumen)), np.float32) / 255
    color *= (0.62 + 0.38 * np.clip(borde * 1.6, 0, 1))[..., None]
    lx, ly = w * luz[0], h * luz[1]
    brillo = np.exp(-(((xx - lx) / (w * 0.32)) ** 2 + ((yy - ly) / (h * 0.28)) ** 2))[..., None]
    color = color + (255 - color) * brillo * 0.35
    capa = np.dstack([np.clip(color, 0, 255), sub * 255]).astype(np.uint8)
    lienzo.alpha_composite(Image.fromarray(capa, "RGBA"), (x0, y0))


def plano(lienzo, m, color):
    capa = Image.new("RGBA", lienzo.size, color)
    capa.putalpha(m)
    lienzo.alpha_composite(capa)


def suave(lienzo, m, color, radio=6):
    plano(lienzo, m.filter(ImageFilter.GaussianBlur(radio * S)), color)


@lru_cache(maxsize=None)
def logo(ancho):
    im = Image.open(os.path.join(ASSETS, "marca-agua.png")).convert("RGBA")
    return im.resize((ancho * S, round(im.height * ancho * S / im.width)), Image.LANCZOS)


def brazo(lienzo, hombro, codo, mano):
    m = mascara(lambda d, s: d.line(s(*hombro, *codo), width=58 * S, joint="curve")
                or d.ellipse(s(hombro[0] - 29, hombro[1] - 29, hombro[0] + 29, hombro[1] + 29))
                or d.ellipse(s(codo[0] - 28, codo[1] - 28, codo[0] + 28, codo[1] + 28)))
    pintar(lienzo, m, CAMISA, volumen=0.08)
    m = mascara(lambda d, s: d.line(s(*codo, *mano), width=52 * S, joint="curve"))
    pintar(lienzo, m, CAMISA, volumen=0.08)
    # puno de la manga
    ux, uy = mano[0] - codo[0], mano[1] - codo[1]
    n = math.hypot(ux, uy) or 1
    px, py = mano[0] - ux / n * 14, mano[1] - uy / n * 14
    m = mascara(lambda d, s: d.ellipse(s(px - 30, py - 30, px + 30, py + 30)))
    pintar(lienzo, m, ((150, 184, 226), (96, 132, 188)), volumen=0.1)


def mano(lienzo, centro, tipo, angulo=0):
    """Mano redondeada: puno con indice ("apunta"), pulgar arriba ("pulgar") o abierta ("saluda")."""
    cx, cy = centro
    a = math.radians(angulo)
    dx, dy = math.cos(a), math.sin(a)

    def dedo(x0, y0, x1, y1, grosor):
        return mascara(lambda d, s: d.line(s(x0, y0, x1, y1), width=grosor * S)
                       or d.ellipse(s(x1 - grosor / 2, y1 - grosor / 2, x1 + grosor / 2, y1 + grosor / 2)))

    if tipo == "saluda":
        for k in range(4):
            ang = a - 0.55 + k * 0.37
            pintar(lienzo, dedo(cx, cy, cx + math.cos(ang) * 58, cy + math.sin(ang) * 58, 20), PIEL, volumen=0.2)
        pintar(lienzo, mascara(lambda d, s: d.ellipse(s(cx - 36, cy - 36, cx + 36, cy + 36))), PIEL)
        pintar(lienzo, dedo(cx, cy, cx - dy * 42 + dx * 10, cy + dx * 42 + dy * 10, 20), PIEL, volumen=0.2)
        return
    pintar(lienzo, mascara(lambda d, s: d.rounded_rectangle(s(cx - 36, cy - 32, cx + 36, cy + 32), radius=26 * S)), PIEL)
    for k in range(3):  # nudillos
        kx = cx - 18 + k * 18
        suave(lienzo, mascara(lambda d, s: d.line(s(kx, cy - 22, kx, cy + 10), width=2 * S)), (150, 92, 64, 120), 1)
    if tipo == "apunta":
        pintar(lienzo, dedo(cx + dx * 20, cy + dy * 20, cx + dx * 78, cy + dy * 78, 22), PIEL, volumen=0.2)
    else:  # pulgar arriba
        pintar(lienzo, dedo(cx - 26, cy - 4, cx - 30, cy - 66, 26), PIEL, volumen=0.2)


@lru_cache(maxsize=768)
def dibujar(boca=0, gesto="reposo", angulo=0, parpadeo=False):
    L = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))

    # brazo de atras: mano en la cintura
    brazo(L, (176, 450), (104, 586), (178, 668))
    pintar(L, mascara(lambda d, s: d.ellipse(s(150, 640, 214, 700))), PIEL)

    # jeans y cuerpo robusto
    pintar(L, mascara(lambda d, s: d.rounded_rectangle(s(150, 640, 410, 800), radius=40 * S)), JEANS, volumen=0.1)
    torso = mascara(lambda d, s: d.rounded_rectangle(s(132, 396, 428, 700), radius=110 * S))
    pintar(L, torso, CAMISA, volumen=0.12)
    chaleco = mascara(lambda d, s: d.rounded_rectangle(s(140, 410, 420, 696), radius=100 * S))
    abertura = mascara(lambda d, s: d.polygon(s(238, 404, 322, 404, 296, 520, 280, 700, 264, 520)))
    pintar(L, Image.fromarray(np.clip(np.asarray(chaleco, np.int16) - np.asarray(abertura, np.int16), 0, 255).astype(np.uint8)),
           CHALECO, volumen=0.1)
    # cuello de la camisa
    pintar(L, mascara(lambda d, s: d.polygon(s(226, 392, 280, 452, 252, 470, 214, 414))), CAMISA, volumen=0.3)
    pintar(L, mascara(lambda d, s: d.polygon(s(334, 392, 280, 452, 308, 470, 346, 414))), CAMISA, volumen=0.3)
    # reflejantes
    for y in (600, 644):
        franja = mascara(lambda d, s: d.rectangle(s(140, y, 420, y + 20)))
        franja = Image.fromarray((np.asarray(franja, np.float32) * np.asarray(chaleco, np.float32) / 255).astype(np.uint8))
        plano(L, franja, (255, 226, 80, 255))
        plata = mascara(lambda d, s: d.rectangle(s(140, y + 7, 420, y + 13)))
        plano(L, Image.fromarray((np.asarray(plata, np.float32) * np.asarray(chaleco, np.float32) / 255).astype(np.uint8)), (226, 230, 236, 255))
    for x in (176, 362):
        plano(L, mascara(lambda d, s: d.rectangle(s(x, 430, x + 18, 600))), (255, 226, 80, 255))
        plano(L, mascara(lambda d, s: d.rectangle(s(x + 6, 430, x + 12, 600))), (226, 230, 236, 255))
    # logo grande en el pecho
    lg = logo(100)
    pintar(L, mascara(lambda d, s: d.rounded_rectangle(s(150, 488, 258, 500 + lg.height / S), radius=12 * S)), ((255, 255, 255), (232, 236, 240)), volumen=0.05)
    L.alpha_composite(lg, (154 * S, 494 * S))

    # cuello y cabeza grande
    pintar(L, mascara(lambda d, s: d.rounded_rectangle(s(226, 340, 334, 420), radius=30 * S)), PIEL, volumen=0.25)
    for ox in (136, 384):
        pintar(L, mascara(lambda d, s: d.ellipse(s(ox, 224, ox + 44, 300))), PIEL)
    pintar(L, mascara(lambda d, s: d.ellipse(s(150, 120, 410, 392))), PIEL, luz=(0.38, 0.3))
    for x0 in (160, 382):  # patillas
        plano(L, mascara(lambda d, s: d.rounded_rectangle(s(x0, 196, x0 + 18, 244), radius=8 * S)), (52, 36, 28, 255))
    # mejillas
    for cx in (200, 362):
        suave(L, mascara(lambda d, s: d.ellipse(s(cx - 30, 286, cx + 30, 322))), (240, 120, 110, 120), 8)

    # ojos y cejas
    for cx in (226, 334):
        plano(L, mascara(lambda d, s: d.rounded_rectangle(s(cx - 30, 196, cx + 30, 210), radius=7 * S)), (46, 32, 26, 255))
        if parpadeo:
            plano(L, mascara(lambda d, s: d.arc(s(cx - 22, 228, cx + 22, 252), 200, 340, width=5 * S)), (60, 40, 32, 255))
        else:
            pintar(L, mascara(lambda d, s: d.ellipse(s(cx - 22, 218, cx + 22, 262))), ((255, 255, 255), (226, 230, 236)), volumen=0.2)
            plano(L, mascara(lambda d, s: d.ellipse(s(cx - 12, 228, cx + 12, 256))), (52, 36, 30, 255))
            plano(L, mascara(lambda d, s: d.ellipse(s(cx - 4, 232, cx + 4, 240))), (255, 255, 255, 255))

    # boca (debajo de la nariz)
    if boca == 0:
        m = mascara(lambda d, s: d.chord(s(222, 286, 338, 352), 15, 165))
        pintar(L, m, ((122, 34, 44), (92, 20, 30)), volumen=0.3)
        dientes = mascara(lambda d, s: d.rectangle(s(222, 300, 338, 314)))
        plano(L, Image.fromarray((np.asarray(dientes, np.float32) * np.asarray(m, np.float32) / 255).astype(np.uint8)), (252, 252, 252, 255))
    else:
        alto = 42 if boca == 1 else 62
        pintar(L, mascara(lambda d, s: d.chord(s(224, 300 - alto * 0.2, 336, 300 + alto), 0, 180)), ((120, 30, 40), (80, 16, 26)), volumen=0.3)
        plano(L, mascara(lambda d, s: d.rectangle(s(236, 312, 324, 324))), (252, 252, 252, 255))
        pintar(L, mascara(lambda d, s: d.ellipse(s(250, 300 + alto * 0.55, 310, 300 + alto * 0.95))), ((236, 120, 120), (200, 80, 90)))
    # nariz grande y redonda
    pintar(L, mascara(lambda d, s: d.ellipse(s(240, 238, 322, 304))), NARIZ, luz=(0.35, 0.25), volumen=0.25)

    # casco con logo al frente
    casco = mascara(lambda d, s: d.pieslice(s(140, 70, 420, 300), 180, 360))
    pintar(L, casco, CASCO, luz=(0.35, 0.3), volumen=0.12)
    pintar(L, mascara(lambda d, s: d.rounded_rectangle(s(266, 76, 294, 186), radius=12 * S)), ((255, 178, 102), (240, 120, 40)), volumen=0.3)
    pintar(L, mascara(lambda d, s: d.rounded_rectangle(s(126, 172, 434, 202), radius=14 * S)), ((236, 110, 30), (196, 74, 8)), volumen=0.2)
    lc = logo(96)
    pintar(L, mascara(lambda d, s: d.rounded_rectangle(s(226, 116, 334, 122 + lc.height / S), radius=10 * S)), ((255, 255, 255), (234, 238, 242)), volumen=0.05)
    L.alpha_composite(lc, (232 * S, 119 * S))

    # brazo que gesticula (al frente)
    hx, hy = HOMBRO
    if gesto == "apunta":
        a = math.radians(angulo)
        codo = (hx + math.cos(a) * 92, hy + math.sin(a) * 92)
        pm = (hx + math.cos(a) * 176, hy + math.sin(a) * 176)
        brazo(L, (hx, hy), codo, pm)
        mano(L, pm, "apunta", angulo)
    elif gesto == "pulgar":
        brazo(L, (hx, hy), (452, 548), (470, 430))
        mano(L, (472, 410), "pulgar")
    elif gesto == "saluda":
        ola = angulo
        brazo(L, (hx, hy), (470, 400), (488 + ola * 0.4, 300))
        mano(L, (490 + ola * 0.5, 276), "saluda", -90 + ola)
    else:
        brazo(L, (hx, hy), (440, 576), (380, 668))
        pintar(L, mascara(lambda d, s: d.ellipse(s(348, 640, 412, 700))), PIEL)

    # sombra suave alrededor (despega del fondo)
    alfa = L.getchannel("A")
    sombra = Image.new("RGBA", L.size, (0, 0, 0, 0))
    sombra.putalpha(alfa.filter(ImageFilter.GaussianBlur(10 * S)).point(lambda v: v * 0.35))
    sombra.alpha_composite(L)
    return sombra.resize((W, H), Image.LANCZOS)


if __name__ == "__main__":
    import sys
    salida = sys.argv[1] if len(sys.argv) > 1 else "personaje.png"
    poses = [(0, "pulgar", 0, False), (2, "apunta", -20, False), (1, "saluda", 10, False), (0, "reposo", 0, True)]
    hoja = Image.new("RGBA", (W * len(poses), H), (255, 214, 60, 255))
    for i, p in enumerate(poses):
        hoja.alpha_composite(dibujar(*p), (i * W, 0))
    hoja.save(salida)
    print("ok")
