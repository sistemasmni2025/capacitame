"""Procesa los videos del CHECK LIST con las instrucciones que venian en cada nombre de archivo.
Se puede volver a correr: salta los que ya estan hechos. Uso: python lote_checklist.py carpeta_origen"""
import os
import subprocess
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
DESTINO = os.path.join(AQUI, "..", "videos")
ORIGEN = sys.argv[1]

# (archivo original, nombre de salida, opciones sacadas del titulo)
LOTE = [
    ("01 INTRODUCCION.mp4", "cl01-introduccion", []),
    ("02 INTRODUCCION LLENADO DE ENCABEZADO.mp4", "cl02-llenado-de-encabezado", []),
    ("03 REVISION DE VALVULA DE RELEVO DE PRESION.mp4", "cl03-valvula-de-relevo-de-presion", []),
    ("04 REVISION VALVULA INTERNA RECORTAR DEL MINUTO 1_17 EN ADDELANTE.mp4", "cl04-valvula-interna", ["--hasta", "77"]),
    ("05 POSICION DEL INDICADOR.mp4", "cl05-posicion-del-indicador", []),
    ("06 REVISION FINAL DEL AUTOTANQUE GIRAR.mp4", "cl06-revision-final-del-autotanque", ["--giro", "-90"]),
    ("07 VALVULA LLENADO, NO RETROCESO MAX LLENADO RECORTAR DESDE LOS ULT 10 SEG.mp4", "cl07-valvula-de-llenado-no-retroceso", ["--quitar-final", "10"]),
    ("08 REVISION DE MAGNETEL.mp4", "cl08-magnetel", []),
    ("09 REVISION DE MANOMETRO.mp4", "cl09a-manometro", []),
    ("09 REVISION DE TERMOMETRO SISTEMA DE MEDICION VALVULA DE RETORNO DE GASES, CARRETE.mp4", "cl09b-termometro-medicion-retorno-carrete", []),
    ("10 ENROLLAR MANGUERA, CINTA ESTATICA, VALVULA DE SUMINISTRO.mp4", "cl10-manguera-cinta-estatica-suministro", []),
    ("11 REVISION DE DOCUMENTOS RECORTAR LOS ULTIMOS 3 SEG.mp4", "cl11-documentos", ["--quitar-final", "3"]),
    ("12 REVISION DE LIQUIDOS INTRODUCCION RECORTAR LOS ULTIMOS 7 SEGUNDOS.mp4", "cl12a-liquidos-introduccion", ["--quitar-final", "7"]),
    ("12 REVISION DE LIQUIDOS FORD.mp4", "cl12b-liquidos-ford", []),
    ("12 REVISION DE NIVELES.mp4", "cl12c-niveles", []),
    ("13 REVISION DE CABINA RECORTAR DEL MINUTO 3-36 EN ADELANTE.mp4", "cl13a-cabina", ["--hasta", "216"]),
    ("13 REVISION DE FRENOS.mp4", "cl13b-frenos", []),
    ("14 REVSION DE LUCES RECORTAR DEL MINUTO 4-50 EN ADELANTE.mp4", "cl14a-luces", ["--hasta", "290"]),
    ("14 LUCES DE ALTURA.mp4", "cl14b-luces-de-altura", []),
    ("14 LUZ DE STOP.mp4", "cl14c-luz-de-stop", []),
    ("15 REVISION DE EXTINTOR.mp4", "cl15-extintor", []),
    ("16 ACEESORIOS DEFENSAS CORTAR HASTA EL MINUTO 6-11.mp4", "cl16-accesorios-defensas", ["--hasta", "371"]),
    ("17 ACCESORIOS FINALES ESCALERA RECORTAR LOS ULTIMOS 3 SEG.mp4", "cl17-accesorios-escalera", ["--quitar-final", "3"]),
    ("18 REVISION DE NEUMATICOS.mp4", "cl18-neumaticos", []),
    ("19 REVISION DEL FORMATO ANTES DE ENTREGAR.mp4", "cl19-formato-antes-de-entregar", []),
    ("20 ENTREGA AL SUPERVISOR.mp4", "cl20-entrega-al-supervisor", []),
]

if __name__ == "__main__":
    for original, nombre, opciones in LOTE:
        salida = os.path.join(DESTINO, nombre + ".mp4")
        if os.path.exists(salida):
            print("ya estaba", nombre, flush=True)
            continue
        print("procesando", nombre, opciones, flush=True)
        temporal = salida + ".tmp.mp4"
        subprocess.run([sys.executable, "-I", os.path.join(AQUI, "procesar.py"), os.path.join(ORIGEN, original), temporal, *opciones], check=True)
        os.replace(temporal, salida)  # solo queda con su nombre final si termino completo
    print("LOTE COMPLETO", flush=True)
