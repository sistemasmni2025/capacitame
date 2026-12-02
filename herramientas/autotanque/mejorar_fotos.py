"""Mejora las fotos del PDF x4 con Real-ESRGAN (modelo RealESRGAN_x4plus, local, en CPU) y vuelve a generar
las laminas: el PDF se copia con las fotos reemplazadas y se dibuja a alta resolucion, asi textos y flechas
(vectoriales) siguen nitidos encima de las fotos mejoradas.
Uso: python mejorar_fotos.py archivo.pdf"""
import io
import os
import sys

import numpy as np
import pymupdf
import torch
from PIL import Image
from torch import nn
from torch.nn import functional as F

AQUI = os.path.dirname(os.path.abspath(__file__))
MODELO = os.path.join(AQUI, "modelos", "RealESRGAN_x4plus.pth")
ANCHO_LAMINA = 3840  # suficiente para el zoom maximo (3.2x) sin pixelar


# --- RRDBNet (arquitectura publica de ESRGAN / Real-ESRGAN) ---
class RDB(nn.Module):
    def __init__(self, nf=64, gc=32):
        super().__init__()
        self.conv1 = nn.Conv2d(nf, gc, 3, 1, 1)
        self.conv2 = nn.Conv2d(nf + gc, gc, 3, 1, 1)
        self.conv3 = nn.Conv2d(nf + 2 * gc, gc, 3, 1, 1)
        self.conv4 = nn.Conv2d(nf + 3 * gc, gc, 3, 1, 1)
        self.conv5 = nn.Conv2d(nf + 4 * gc, nf, 3, 1, 1)
        self.lrelu = nn.LeakyReLU(0.2, True)

    def forward(self, x):
        x1 = self.lrelu(self.conv1(x))
        x2 = self.lrelu(self.conv2(torch.cat((x, x1), 1)))
        x3 = self.lrelu(self.conv3(torch.cat((x, x1, x2), 1)))
        x4 = self.lrelu(self.conv4(torch.cat((x, x1, x2, x3), 1)))
        return self.conv5(torch.cat((x, x1, x2, x3, x4), 1)) * 0.2 + x


class RRDB(nn.Module):
    def __init__(self, nf=64, gc=32):
        super().__init__()
        self.rdb1, self.rdb2, self.rdb3 = RDB(nf, gc), RDB(nf, gc), RDB(nf, gc)

    def forward(self, x):
        return self.rdb3(self.rdb2(self.rdb1(x))) * 0.2 + x


class RRDBNet(nn.Module):
    def __init__(self, nb=23, nf=64, gc=32):
        super().__init__()
        self.conv_first = nn.Conv2d(3, nf, 3, 1, 1)
        self.body = nn.Sequential(*[RRDB(nf, gc) for _ in range(nb)])
        self.conv_body = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_up1 = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_up2 = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_hr = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_last = nn.Conv2d(nf, 3, 3, 1, 1)
        self.lrelu = nn.LeakyReLU(0.2, True)

    def forward(self, x):
        f = self.conv_first(x)
        f = f + self.conv_body(self.body(f))
        f = self.lrelu(self.conv_up1(F.interpolate(f, scale_factor=2, mode="nearest")))
        f = self.lrelu(self.conv_up2(F.interpolate(f, scale_factor=2, mode="nearest")))
        return self.conv_last(self.lrelu(self.conv_hr(f)))


def cargar_modelo():
    red = RRDBNet()
    pesos = torch.load(MODELO, map_location="cpu", weights_only=True)  # weights_only: no ejecuta codigo del archivo
    red.load_state_dict(pesos.get("params_ema", pesos), strict=True)
    return red.eval()


@torch.no_grad()
def mejorar(red, im, tile=192, borde=12):
    """x4 por mosaicos (cabe en memoria de CPU); los bordes se traslapan para que no se noten las uniones."""
    x = torch.from_numpy(np.asarray(im.convert("RGB"), np.float32) / 255).permute(2, 0, 1)[None]
    _, _, h, w = x.shape
    out = torch.zeros(1, 3, h * 4, w * 4)
    for y0 in range(0, h, tile):
        for x0 in range(0, w, tile):
            ya, yb = max(y0 - borde, 0), min(y0 + tile + borde, h)
            xa, xb = max(x0 - borde, 0), min(x0 + tile + borde, w)
            r = red(x[:, :, ya:yb, xa:xb])
            oy, ox = (y0 - ya) * 4, (x0 - xa) * 4
            th, tw = (min(y0 + tile, h) - y0) * 4, (min(x0 + tile, w) - x0) * 4
            out[:, :, y0 * 4:y0 * 4 + th, x0 * 4:x0 * 4 + tw] = r[:, :, oy:oy + th, ox:ox + tw]
        print(f"  {min(y0 + tile, h)}/{h} filas", flush=True)
    return Image.fromarray((out[0].clamp(0, 1).permute(1, 2, 0).numpy() * 255).round().astype(np.uint8))


if __name__ == "__main__":
    torch.set_num_threads(max(1, os.cpu_count() - 1))
    red = cargar_modelo()
    doc = pymupdf.open(sys.argv[1])
    for n, pagina in enumerate(doc, 1):
        for img in pagina.get_images(full=True):
            xref = img[0]
            info = doc.extract_image(xref)
            if info["ext"] != "jpeg" or info["width"] < 800:  # solo las fotos grandes (las franjas y logos no)
                continue
            print(f"lamina {n}: foto {info['width']}x{info['height']} -> x4", flush=True)
            grande = mejorar(red, Image.open(io.BytesIO(info["image"])))
            buf = io.BytesIO()
            grande.save(buf, "JPEG", quality=92)
            pagina.replace_image(xref, stream=buf.getvalue())
        w = pagina.rect.width
        pagina.get_pixmap(matrix=pymupdf.Matrix(ANCHO_LAMINA / w, ANCHO_LAMINA / w)).save(os.path.join(AQUI, f"lamina{n}.png"))
        print(f"lamina {n} lista", flush=True)
