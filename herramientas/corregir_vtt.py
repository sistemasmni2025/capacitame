"""Corrige palabras que Whisper oye mal en los videos del checklist. Uso: python corregir_vtt.py archivo.vtt [...]"""
import re
import sys

CAMBIOS = [
    (r"\bkengward\b", "Kenworth"), (r"\bauto tanque\b", "autotanque"),
    (r"\btras(?:ierro|igo|ero)\b", "trasiego"),
    (r"\b(?:vit|habit|habita )(?:ácora|ácola|ácula|acora)\b", "bitácora"), (r"\bhabitáculo\b", "bitácora"),
    (r"\bcorrupción\b", "corrosión"), (r"\bcaráctula\b", "carátula"),
    (r"\bvalloneta\b", "bayoneta"), (r"\b(?:puercas|torcas)\b", "tuercas"),
    (r"\b(?:virlos|vidros|dirlos)\b", "birlos"), (r"\bpneumáticos\b", "neumáticos"),
    (r"\bconnos\b", "conos"), (r"\bgulpes\b", "golpes"), (r"\bjuga\b", "fuga"), (r"\bcura\b", "fuga"),
    (r"\b(?:revuelvo|relevo) depresión\b", "relevo de presión"),
    (r"\barmético\b", "hermético"), (r"\benrométicamente\b", "herméticamente"),
    (r"\bpolisa\b", "póliza"), (r"\bla cré\b", "la CRE"), (r"\bla crea\b", "la CRE"), (r"\bla cn\b", "la CNE"),
    (r"\btacometo\b", "tacómetro"), (r"\btacometro\b", "tacómetro"), (r"\bpurea\b", "urea"),
    (r"\bluz de stock\b", "luz de stop"), (r"\bsucesión\b", "sujeción"), (r"\bobtivas\b", "óptimas"),
    (r"\bgas lp\b", "gas LP"), (r"\bdel cobre\b", "del cofre"), (r"\bseguros de\s+cobre\b", "seguros del cofre"),
    (r"\breviscina\b", "revisión"), (r"\besta nom 7\b", "NOM-007"), (r"\bnom 7\b", "NOM-007"), (r"\bnorma 7\b", "NOM-007"),
    (r"\bel 10 75\b", "el 1075"), (r"\bpaso hombre\b", "pasa hombre"), (r"\bcopilote\b", "copiloto"),
    (r"\bfiguras\b", "fugas"), (r"\bfico\b", "fijo"), (r"\btijido\b", "fijo"), (r"\blojos\b", "flojos"),
    (r"\bescioramos\b", "cercioramos"), (r"\bsesurándote\b", "cerciorándote"), (r"\bcerciernos\b", "cerciorarnos"),
    (r"\bniveles de la misma unidad\b", "niveles de la misma unidad"),
    (r"\bpuntas a valor\b", "puntos a evaluar"), (r"\banomalias\b", "anomalías"),
    (r"\bboquillet\b", "boquilla"), (r"\bhemachos\b", "remaches"), (r"\bmineral\b", "manómetro"),
]

for ruta in sys.argv[1:]:
    s = open(ruta, encoding="utf-8").read()
    for a, b in CAMBIOS:
        s = re.sub(a, b, s, flags=re.IGNORECASE)
    open(ruta, "w", encoding="utf-8", newline="\n").write(s)
print("corregidos", len(sys.argv) - 1)
