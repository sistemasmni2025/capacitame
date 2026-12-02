"""Agrega los videos del checklist a curso.json (en el orden de checklist_contenido.json) y genera sus portadas.
Se puede volver a correr: reemplaza las entradas cl* y conserva las demas."""
import json
import os

import av
from PIL import Image, ImageFilter

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
os.chdir(RAIZ)
contenido = json.load(open("herramientas/checklist_contenido.json", encoding="utf-8"))
curso = json.load(open("curso.json", encoding="utf-8"))


def portada(video, destino):
    # video vertical en cuadro 16:9: el mismo cuadro desenfocado de fondo y nitido al centro
    c = av.open(video)
    c.seek(int(c.duration * 0.4))
    cuadro = next(c.decode(c.streams.video[0])).to_image().convert("RGB")
    c.close()
    fondo = cuadro.resize((1280, round(cuadro.height * 1280 / cuadro.width))).crop((0, 0, 1280, 720))
    fondo = fondo.filter(ImageFilter.GaussianBlur(28)).point(lambda v: int(v * 0.6))
    frente = cuadro.resize((round(cuadro.width * 720 / cuadro.height), 720), Image.LANCZOS)
    fondo.paste(frente, ((1280 - frente.width) // 2, 0))
    fondo.save(destino, quality=84)


nuevos = []
for x in contenido:
    assert len(x["preguntas"]) == 5 and all(len(q["o"]) == 4 and 0 <= q["r"] < 4 for q in x["preguntas"]), x["id"]
    archivo = f"videos/{x['archivo']}.mp4"
    c = av.open(archivo)
    seg = round(c.duration / 1e6)
    c.close()
    tapa = f"assets/portadas/{x['id']}.jpg"
    if not os.path.exists(tapa):
        portada(archivo, tapa)
    nuevos.append({"id": x["id"], "segundos": seg, "titulo": x["titulo"], "descripcion": x["descripcion"],
                   "resumen": x["resumen"], "archivo": archivo, "transcripcion": f"videos/{x['id']}.vtt",
                   "portada": tapa, "duracionTexto": f"{max(1, round(seg / 60))} min", "preguntas": x["preguntas"]})

curso["videos"] = [v for v in curso["videos"] if not v["id"].startswith("cl")] + nuevos
ids = [v["id"] for v in curso["videos"]]
assert sorted(sum((b["videos"] for b in curso["bloques"]), [])) == sorted(ids), "bloques y videos no coinciden"
# el orden de los bloques manda: los videos quedan en esa misma secuencia
orden = sum((b["videos"] for b in curso["bloques"]), [])
curso["videos"].sort(key=lambda v: orden.index(v["id"]))
json.dump(curso, open("curso.json", "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
print(len(curso["videos"]), "videos,", sum(len(v["preguntas"]) for v in curso["videos"]), "preguntas")
