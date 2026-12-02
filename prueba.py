"""Autoprueba de la API (usa una base temporal). Uso: python prueba.py"""
import json, os, tempfile, threading, urllib.request, urllib.error
import server

server.DB = os.path.join(tempfile.mkdtemp(), "t.db")
server.init_db()
srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_port}"


def pedir(ruta, body=None, tok="", headers=None):
    req = urllib.request.Request(URL + ruta, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


j = lambda r: json.loads(r[1])
reg = {"nombre": "Ana Pérez", "usuario": "ana.perez", "empleado": "1001", "empresa": "Gas Express Nieto", "puesto": "Operador", "sucursal": "MORELIA", "password": "secreta1"}
r = pedir("/api/registro", reg)
assert "HttpOnly" in r[2]["Set-Cookie"], "sesion en cookie HttpOnly"
tok = r[2]["Set-Cookie"].split(";")[0].removeprefix("tok=")
assert pedir("/api/yo", headers={"Cookie": "tok=" + tok})[0] == 200, "cookie autentica"
assert pedir("/api/registro", reg)[0] == 400, "empleado duplicado"
assert pedir("/api/login", {"usuario": "1001", "password": "mala"})[0] == 401
assert pedir("/api/login", {"usuario": "1001", "password": "secreta1"})[0] == 200, "entra con numero de empleado"
assert pedir("/api/login", {"usuario": "ANA.PEREZ", "password": "secreta1"})[0] == 200, "entra con usuario (sin importar mayusculas)"
assert pedir("/api/registro", {**reg, "usuario": "1001", "empleado": "55"})[0] == 400, "usuario no puede ser el numero de otro"
assert pedir("/api/registro", {**reg, "usuario": "con espacio", "empleado": "56"})[0] == 400, "usuario sin espacios"
yo = j(pedir("/api/yo", tok=tok))
assert "r" not in yo["curso"]["videos"][0]["preguntas"][0], "respuestas no deben llegar al navegador"
assert pedir("/api/admin", tok=tok)[0] == 403, "usuario no ve el panel admin"
assert pedir("/api/admin/usuario", {"id": 1, "accion": "eliminar"}, tok)[0] == 403, "usuario no gestiona usuarios"
assert pedir("/api/quiz", {"video": "v01", "respuestas": [1, 1, 2, 0, 1]}, tok)[0] == 400, "quiz sin ver video"
# "visto" lo decide el servidor por tiempo real, no el navegador
assert j(pedir("/api/progreso", {"video": "v01", "posicion": 60, "max_visto": 60, "duracion": 60, "visto": True}, tok))["visto"] is False
assert pedir("/api/quiz", {"video": "v01", "respuestas": [0] * 5}, tok)[0] == 400, "sin tiempo real no hay quiz"
assert pedir("/api/progreso", {"video": "v01", "posicion": 1, "max_visto": float("nan"), "duracion": 10}, tok)[0] == 400, "NaN rechazado"
assert pedir("/api/notas", {"video": "v01", "t": float("inf"), "texto": "x"}, tok)[0] == 400, "Infinity rechazado"
with server.db() as c:
    c.execute("UPDATE progreso SET inicio=0")  # simula que ya paso el tiempo del video
assert j(pedir("/api/progreso", {"video": "v01", "posicion": 392, "max_visto": 392, "duracion": 392, "visto": True}, tok))["visto"] is True
buenas = [q["r"] for q in server.curso(True)["videos"][0]["preguntas"]]
mal = [(x + 1) % 4 for x in buenas]
r1 = j(pedir("/api/quiz", {"video": "v01", "respuestas": mal}, tok))
assert "correctas" not in r1 and not r1["repetir"], "al reprobar no revela cuales fallo"
j(pedir("/api/quiz", {"video": "v01", "respuestas": mal}, tok))
assert j(pedir("/api/quiz", {"video": "v01", "respuestas": mal}, tok))["repetir"] is True, "3 fallos: volver a ver"
assert pedir("/api/quiz", {"video": "v01", "respuestas": buenas}, tok)[0] == 400, "debe volver a ver el video"
with server.db() as c:
    c.execute("UPDATE progreso SET inicio=0")
pedir("/api/progreso", {"video": "v01", "posicion": 392, "max_visto": 392, "duracion": 392, "visto": True}, tok)
r = j(pedir("/api/quiz", {"video": "v01", "respuestas": buenas[:-1] + [(buenas[-1] + 1) % 4]}, tok))  # 4 de 5
assert r["nota"] == 4 and r["aprobado"], r
# cambio de contrasena propio
assert pedir("/api/cambiar-password", {"actual": "mala", "nueva": "otra123"}, tok)[0] == 400
assert pedir("/api/cambiar-password", {"actual": "secreta1", "nueva": "otra123"}, tok)[0] == 200
assert pedir("/api/login", {"usuario": "1001", "password": "otra123"})[0] == 200
assert pedir("/api/yo", tok=tok)[0] == 200, "la sesion actual sigue abierta"
# notas, preguntas y anuncios
assert pedir("/api/notas", {"video": "v01", "t": 12.5, "texto": "Revisar valvula"}, tok)[0] == 200
assert j(pedir("/api/notas", tok=tok))[0]["texto"] == "Revisar valvula"
assert pedir("/api/notas", {"video": "v01", "t": 1, "texto": "  "}, tok)[0] == 400, "nota vacia"
assert pedir("/api/preguntas", {"video": "v01", "titulo": "Duda", "texto": "Como reviso fugas?"}, tok)[0] == 200
qid = j(pedir("/api/preguntas", tok=tok))[0]["id"]
assert pedir("/api/respuestas", {"pregunta": qid, "texto": "Con agua jabonosa"}, tok)[0] == 200
assert j(pedir("/api/preguntas", tok=tok))[0]["respuestas"][0]["autor"] == "Ana Pérez"
assert pedir("/api/anuncios", {"titulo": "x", "texto": "y"}, tok)[0] == 403, "solo admin publica anuncios"
# panel admin
with server.db() as c:
    c.execute("UPDATE usuarios SET rol='admin' WHERE empleado='1001'")
    c.execute("INSERT INTO usuarios(nombre,empleado,puesto,sucursal,correo,hash,sal,creado) VALUES('José Bé','2','x','y','','h','s','t')")
server.init_db()  # migracion: genera usuario a cuentas viejas
with server.db() as c:
    assert c.execute("SELECT usuario FROM usuarios WHERE empleado='2'").fetchone()[0] == "jose.be", "usuario generado del nombre"
lista = j(pedir("/api/admin", tok=tok))["usuarios"]
assert pedir("/api/anuncios", {"titulo": "Nuevo curso", "texto": "Ya disponible"}, tok)[0] == 200
assert j(pedir("/api/anuncios", tok=tok))[0]["titulo"] == "Nuevo curso"
assert len(lista) == 1 and lista[0]["aprobados"] == 0, "admin excluido de la lista"
otro = lista[0]["id"]
assert pedir("/api/recuperar", {"usuario": "2"})[0] == 200 and pedir("/api/recuperar", {"usuario": "noexiste"})[0] == 200
assert j(pedir("/api/admin", tok=tok))["usuarios"][0]["solicitud"], "admin ve la solicitud"
gestion = lambda **d: pedir("/api/admin/usuario", {"id": otro, **d}, tok)[0]
assert gestion(accion="password", password="nueva123") == 200
assert j(pedir("/api/admin", tok=tok))["usuarios"][0]["solicitud"] is None, "al restablecer se atiende la solicitud"
assert pedir("/api/login", {"usuario": "2", "password": "nueva123"})[0] == 200, "nueva contrasena sirve"
datos = {"nombre": "B2", "usuario": "bdos", "empresa": "Otra", "puesto": "x", "sucursal": "URUAPAN"}
assert pedir("/api/registro", {**reg, "empleado": "77", "empresa": ""})[0] == 400, "empresa obligatoria"
assert gestion(accion="editar", empleado="1001", **datos) == 400, "no repite numero de empleado"
assert gestion(accion="editar", empleado="3", **datos) == 200
assert j(pedir("/api/admin", tok=tok))["usuarios"][0]["empresa"] == "Otra"
assert pedir("/api/admin/usuario", {"id": 1, "accion": "eliminar"}, tok)[0] == 404, "no toca al admin"
assert gestion(accion="eliminar") == 200 and j(pedir("/api/admin", tok=tok))["usuarios"] == []
assert pedir("/api/registro", {**reg, "usuario": "zeta", "empleado": "99", "sucursal": "Planta 9"})[0] == 400, "planta fuera de la lista"
# jefe de planta: solo ve y atiende a su planta
jefe = {"nombre": "Jefe Uno", "usuario": "jefe.uno", "sucursal": "MORELIA", "password": "jefe123"}
assert pedir("/api/admin/jefe", jefe, tok)[0] == 200
assert pedir("/api/admin/jefe", {**jefe, "usuario": "jefe.x", "sucursal": "Planta 9"}, tok)[0] == 400, "planta valida"
pedir("/api/registro", {**reg, "usuario": "carlos", "empleado": "300", "sucursal": "MORELIA"})
pedir("/api/registro", {**reg, "usuario": "dora", "empleado": "301", "sucursal": "URUAPAN"})
tj = pedir("/api/login", {"usuario": "jefe.uno", "password": "jefe123"})[2]["Set-Cookie"].split(";")[0].removeprefix("tok=")
vista = j(pedir("/api/admin", tok=tj))
assert [x["usuario"] for x in vista["usuarios"]] == ["carlos"] and vista["jefes"] == [], "jefe solo ve su planta"
dora = next(x["id"] for x in j(pedir("/api/admin", tok=tok))["usuarios"] if x["usuario"] == "dora")
assert pedir("/api/admin/usuario", {"id": vista["usuarios"][0]["id"], "accion": "password", "password": "nueva12"}, tj)[0] == 200
assert pedir("/api/admin/usuario", {"id": vista["usuarios"][0]["id"], "accion": "eliminar"}, tj)[0] == 403, "jefe no elimina"
assert pedir("/api/admin/usuario", {"id": dora, "accion": "password", "password": "nueva12"}, tj)[0] == 403, "jefe no toca otra planta"
assert pedir("/api/admin/jefe", {**jefe, "usuario": "jefe.y"}, tj)[0] == 403 and pedir("/api/anuncios", {"titulo": "x", "texto": "y"}, tj)[0] == 403
assert len(j(pedir("/api/admin", tok=tok))["jefes"]) == 1 and pedir("/api/plantas")[0] == 200
# el admin cambia al jefe de planta y pone fecha limite
jid = j(pedir("/api/admin", tok=tok))["jefes"][0]["id"]
assert pedir("/api/admin/usuario", {"id": jid, "accion": "editar", "nombre": "Jefe Uno", "usuario": "jefe.uno", "sucursal": "URUAPAN"}, tok)[0] == 200
assert [x["usuario"] for x in j(pedir("/api/admin", tok=tj))["usuarios"]] == ["dora"], "jefe ahora ve Planta 2"
assert pedir("/api/admin/ajustes", {"fechaLimite": "30/11/2026"}, tok)[0] == 400
assert pedir("/api/admin/ajustes", {"fechaLimite": "2026-11-30"}, tj)[0] == 403, "jefe no pone fecha"
assert pedir("/api/admin/ajustes", {"fechaLimite": "2026-11-30"}, tok)[0] == 200
assert j(pedir("/api/yo", tok=tj))["fechaLimite"] == "2026-11-30"
# archivos privados y videos con Range
assert pedir("/api/verificar", tok=tok)[0] == 200 and pedir("/api/verificar")[0] == 401
for ruta in ("/capacitame.db", "/server.py", "/videos/../server.py", "/videos/%2e%2e/curso.json"):
    assert pedir(ruta)[0] == 404, ruta
assert pedir("/")[0] == 200 and pedir("/")[2]["Cache-Control"] == "no-cache", "index.html siempre se revalida"
os.makedirs(os.path.join(server.BASE, "videos"), exist_ok=True)
prueba = os.path.join(server.BASE, "videos", "_prueba.bin")
open(prueba, "wb").write(bytes(range(100)))
try:
    assert pedir("/videos/_prueba.bin")[0] == 401, "videos requieren sesion"
    st, cuerpo, _ = pedir("/videos/_prueba.bin", tok=tok, headers={"Range": "bytes=10-19"})
    assert st == 206 and cuerpo == bytes(range(10, 20)), (st, cuerpo)
finally:
    os.remove(prueba)
# sesion caducada
with server.db() as c:
    c.execute("UPDATE sesiones SET creado=0")
assert pedir("/api/yo", tok=tok)[0] == 401, "sesion vieja expira"
# publicado bajo una carpeta: /capacitame/
server.PREFIJO = "/capacitame"
assert pedir("/capacitame")[0] == 200 and b"Capacitame" in pedir("/")[1], "redirige a /capacitame/"
assert pedir("/capacitame/api/portadas")[0] == 200 and pedir("/api/portadas")[0] == 404
assert "Path=/capacitame" in pedir("/capacitame/api/login", {"usuario": "1001", "password": "otra123"})[2]["Set-Cookie"]
server.PREFIJO = ""
# freno de intentos: tras 20 fallos la IP espera 10 minutos
server.FALLOS.clear()
for _ in range(21):
    pedir("/api/login", {"usuario": "1001", "password": "mala"})
assert pedir("/api/login", {"usuario": "1001", "password": "otra123"})[0] == 429, "login frenado"
srv.shutdown()
print("OK - todas las pruebas pasaron")
