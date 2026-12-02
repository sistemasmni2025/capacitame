"""Capacitame - servidor de capacitacion Gas Express Nieto.
Solo libreria estandar de Python: http.server + sqlite3.
Uso: python server.py [puerto]        |  python server.py --reset-admin
"""
import hashlib, json, math, os, posixpath, re, secrets, sqlite3, sys, time, unicodedata
from datetime import datetime
from urllib.parse import unquote
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "capacitame.db")
CURSO = os.path.join(BASE, "curso.json")
if not os.path.exists(CURSO):  # el curso real (con respuestas) no va en el repositorio publico
    CURSO = os.path.join(BASE, "curso.ejemplo.json")
SESION_HORAS = 12
# carpeta publica, ej. "/capacitame" -> http://servidor/capacitame/ (vacio = en la raiz)
PREFIJO = os.environ.get("PREFIJO", "").rstrip("/")
FALLOS = {}  # ip -> horas de intentos fallidos de login / solicitudes de recuperacion


def db():
    # autocommit: cada cambio queda guardado antes de enviar la respuesta
    c = sqlite3.connect(DB, isolation_level=None, timeout=10)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS usuarios(
          id INTEGER PRIMARY KEY, nombre TEXT, empleado TEXT UNIQUE COLLATE NOCASE, puesto TEXT,
          sucursal TEXT, correo TEXT, hash TEXT, sal TEXT, rol TEXT DEFAULT 'usuario', creado TEXT);
        CREATE TABLE IF NOT EXISTS sesiones(token TEXT PRIMARY KEY, uid INTEGER, creado REAL);
        CREATE TABLE IF NOT EXISTS progreso(
          uid INTEGER, video TEXT, posicion REAL DEFAULT 0, max_visto REAL DEFAULT 0, duracion REAL DEFAULT 0,
          visto INTEGER DEFAULT 0, calificacion INTEGER, aprobado INTEGER DEFAULT 0,
          intentos INTEGER DEFAULT 0, actualizado TEXT, PRIMARY KEY(uid, video));
        CREATE TABLE IF NOT EXISTS notas(id INTEGER PRIMARY KEY, uid INTEGER, video TEXT, t REAL, texto TEXT, creado TEXT);
        CREATE TABLE IF NOT EXISTS preguntas(id INTEGER PRIMARY KEY, uid INTEGER, video TEXT, titulo TEXT, texto TEXT, creado TEXT);
        CREATE TABLE IF NOT EXISTS respuestas(id INTEGER PRIMARY KEY, pregunta INTEGER, uid INTEGER, texto TEXT, creado TEXT);
        CREATE TABLE IF NOT EXISTS anuncios(id INTEGER PRIMARY KEY, titulo TEXT, texto TEXT, creado TEXT);
        CREATE TABLE IF NOT EXISTS solicitudes(id INTEGER PRIMARY KEY, uid INTEGER, creado TEXT, atendida INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS ajustes(clave TEXT PRIMARY KEY, valor TEXT);
        """)
        # migracion: bases creadas antes de existir estos campos
        cols = [r[1] for r in c.execute("PRAGMA table_info(usuarios)")]
        for col, tipo in (("empresa", "TEXT DEFAULT ''"), ("usuario", "TEXT COLLATE NOCASE DEFAULT ''")):
            if col not in cols:
                c.execute(f"ALTER TABLE usuarios ADD COLUMN {col} {tipo}")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS usuarios_usuario ON usuarios(usuario) WHERE usuario != ''")
        if "inicio" not in [r[1] for r in c.execute("PRAGMA table_info(progreso)")]:
            c.execute("ALTER TABLE progreso ADD COLUMN inicio REAL")  # cuando empezo a ver el video (lo pone el servidor)
        # cuentas creadas antes del campo usuario: se les genera uno a partir del nombre ("Juan López" -> juan.lopez)
        for uid, nombre in c.execute("SELECT id, nombre FROM usuarios WHERE usuario='' AND rol!='admin'").fetchall():
            base = re.sub(r"[^a-z0-9]+", ".", unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode().lower()).strip(".")[:26] or "usuario"
            cand, n = base if len(base) >= 3 else f"{base}{uid}", 1
            while c.execute("SELECT 1 FROM usuarios WHERE usuario=? OR empleado=?", (cand, cand)).fetchone():
                n += 1
                cand = f"{base}{n}"
            c.execute("UPDATE usuarios SET usuario=? WHERE id=?", (cand, uid))


def hashpw(pw, sal):
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), sal.encode(), 200_000).hex()


def crear_admin(reset=False):
    with db() as c:
        if c.execute("SELECT 1 FROM usuarios WHERE rol='admin'").fetchone() and not reset:
            return
        pw, sal = secrets.token_urlsafe(9), secrets.token_hex(8)
        c.execute("""INSERT INTO usuarios(nombre,empleado,puesto,sucursal,correo,hash,sal,rol,creado)
                     VALUES('Administrador','admin','Administrador','Corporativo','',?,?,'admin',?)
                     ON CONFLICT(empleado) DO UPDATE SET hash=excluded.hash, sal=excluded.sal, rol='admin'""",
                  (hashpw(pw, sal), sal, ahora()))
    print(f"\n  ADMIN  ->  usuario: admin   contrasena: {pw}\n  (guardala; para generar otra: python server.py --reset-admin)\n")


def ahora():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def curso(con_respuestas=False):
    with open(CURSO, encoding="utf-8") as f:
        data = json.load(f)
    if not con_respuestas:
        for v in data["videos"]:
            v["preguntas"] = [{"p": q["p"], "o": q["o"]} for q in v["preguntas"]]
    return data


def resumen(c, uid, videos):
    filas = {r["video"]: dict(r) for r in c.execute("SELECT * FROM progreso WHERE uid=?", (uid,))}
    aprobados = sum(1 for v in videos if filas.get(v["id"], {}).get("aprobado"))
    vistos = sum(1 for v in videos if filas.get(v["id"], {}).get("visto"))
    califs = [filas[v["id"]]["calificacion"] for v in videos if filas.get(v["id"], {}).get("calificacion") is not None]
    return filas, vistos, aprobados, califs


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=BASE, **k)

    def log_message(self, *a):
        pass

    def end_headers(self):
        if not self.path.startswith(("/videos/", "/assets/")):
            self.send_header("Cache-Control", "no-cache")  # tras actualizar, el navegador no debe quedarse con un index.html viejo
        super().end_headers()

    # --- utilidades ---
    def json(self, obj, code=200, cookie=None):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if cookie is not None:
            seguro = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
            vida = SESION_HORAS * 3600 if cookie else 0
            self.send_header("Set-Cookie", f"tok={cookie}; Path={PREFIJO or '/'}; HttpOnly; SameSite=Strict; Max-Age={vida}{seguro}")
        self.end_headers()
        self.wfile.write(body)

    def cuerpo(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 100_000:
            raise ValueError("cuerpo demasiado grande")
        return json.loads(self.rfile.read(n) or b"{}")

    def ip(self):
        ip = self.client_address[0]
        return self.headers.get("X-Real-IP", ip) if ip == "127.0.0.1" else ip  # detras del proxy (Caddy) llega la IP real aqui

    def frenado(self, sumar=False):
        """Freno contra adivinar contrasenas: maximo 20 intentos fallidos por IP cada 10 minutos."""
        ip, t = self.ip(), time.time()
        FALLOS[ip] = [x for x in FALLOS.get(ip, []) if t - x < 600] + ([t] if sumar else [])
        return len(FALLOS[ip]) > 20

    def token(self):
        # cookie HttpOnly (navegador); el encabezado Authorization queda para pruebas/scripts
        # si llegan dos "tok" (p. ej. Path=/ y Path=/capacitame) el navegador manda primero el de ruta mas especifica
        galleta = re.search(r"(?:^|;)\s*tok=([^;]*)", self.headers.get("Cookie") or "")
        return galleta.group(1) if galleta else (self.headers.get("Authorization") or "").removeprefix("Bearer ").strip()

    def usuario(self, c):
        return c.execute("SELECT u.* FROM sesiones s JOIN usuarios u ON u.id=s.uid WHERE s.token=? AND s.creado>?",
                         (self.token(), time.time() - SESION_HORAS * 3600)).fetchone()

    def sesion(self, c, u):
        tok = secrets.token_urlsafe(24)
        c.execute("DELETE FROM sesiones WHERE creado IS NULL OR creado<?", (time.time() - SESION_HORAS * 3600,))
        c.execute("INSERT INTO sesiones VALUES(?,?,?)", (tok, u["id"], time.time()))
        return self.json({"usuario": publico(u)}, cookie=tok)

    # --- archivos: bloquea db/codigo y soporta Range para poder adelantar/reanudar video ---
    def sin_prefijo(self):
        """Quita PREFIJO de self.path; False si ya respondio (redireccion o 404)."""
        ruta = self.path.split("?")[0]
        if not PREFIJO or ruta.startswith(PREFIJO + "/"):
            self.path = self.path[len(PREFIJO):]
            return True
        if ruta in ("/", PREFIJO):  # http://ip/ y http://ip/capacitame llevan a http://ip/capacitame/
            self.send_response(301)
            self.send_header("Location", PREFIJO + "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self.send_error(404)
        return False

    def do_GET(self):
        if not self.sin_prefijo():
            return
        # normaliza para que /videos/../capacitame.db no escape de las carpetas publicas
        ruta = posixpath.normpath(unquote(self.path.split("?")[0]))
        if ruta.startswith("/api/"):
            return self.api("GET", ruta)
        if ruta == "/" or ruta.startswith(("/assets/", "/videos/")) or ruta == "/index.html":
            if ruta.startswith("/videos/"):
                with db() as c:
                    if not self.usuario(c):
                        return self.send_error(401)
                if self.headers.get("Range"):
                    return self.rango()
            return super().do_GET()
        self.send_error(404)

    def rango(self):
        p = self.translate_path(self.path.split("?")[0])
        if not os.path.isfile(p):
            return self.send_error(404)
        tam = os.path.getsize(p)
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers["Range"])
        ini = int(m.group(1)) if m and m.group(1) else 0
        fin = int(m.group(2)) if m and m.group(2) else tam - 1
        fin = min(fin, tam - 1)
        if ini > fin:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{tam}")
            return self.end_headers()
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(p))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Range", f"bytes {ini}-{fin}/{tam}")
        self.send_header("Content-Length", str(fin - ini + 1))
        self.end_headers()
        with open(p, "rb") as f:
            f.seek(ini)
            restante = fin - ini + 1
            while restante > 0:
                trozo = f.read(min(1 << 16, restante))
                if not trozo:
                    break
                try:
                    self.wfile.write(trozo)
                except (BrokenPipeError, ConnectionResetError):
                    return
                restante -= len(trozo)

    def do_POST(self):
        if self.sin_prefijo():
            self.api("POST", self.path.split("?")[0])

    # --- API ---
    def api(self, metodo, ruta):
        try:
            with db() as c:
                return self.rutas(c, metodo, ruta)
        except (ValueError, KeyError, TypeError) as e:
            self.json({"error": f"Solicitud invalida: {e}"}, 400)

    def rutas(self, c, metodo, ruta):
        if (metodo, ruta) == ("POST", "/api/registro"):
            d = self.cuerpo()
            campos, pw = campos_usuario(d), str(d.get("password", ""))
            error = validar(c, campos, pw)
            if error:
                return self.json({"error": error}, 400)
            sal = secrets.token_hex(8)
            c.execute("""INSERT INTO usuarios(nombre,usuario,empleado,empresa,puesto,sucursal,correo,hash,sal,creado)
                         VALUES(:nombre,:usuario,:empleado,:empresa,:puesto,:sucursal,:correo,:h,:s,:t)""",
                      {**campos, "h": hashpw(pw, sal), "s": sal, "t": ahora()})
            u = c.execute("SELECT * FROM usuarios WHERE empleado=?", (campos["empleado"],)).fetchone()
            return self.sesion(c, u)

        if (metodo, ruta) == ("POST", "/api/login"):
            d = self.cuerpo()
            if self.frenado():
                return self.json({"error": "Demasiados intentos. Espera 10 minutos e intenta de nuevo."}, 429)
            # se puede entrar con nombre de usuario o con numero de empleado
            ident = str(d.get("usuario", "")).strip()
            u = c.execute("SELECT * FROM usuarios WHERE usuario=? OR empleado=?", (ident, ident)).fetchone() if ident else None
            if not u or not secrets.compare_digest(u["hash"], hashpw(str(d.get("password", "")), u["sal"])):
                self.frenado(sumar=True)
                return self.json({"error": "Usuario o contraseña incorrectos"}, 401)
            return self.sesion(c, u)

        if (metodo, ruta) == ("POST", "/api/recuperar"):
            # publico: deja una solicitud para el admin; responde igual exista o no la cuenta (no revela usuarios)
            if self.frenado(sumar=True):
                return self.json({"error": "Demasiados intentos. Espera 10 minutos e intenta de nuevo."}, 429)
            ident = str(self.cuerpo().get("usuario", "")).strip()
            x = c.execute("SELECT id FROM usuarios WHERE (usuario=? OR empleado=?) AND rol!='admin'", (ident, ident)).fetchone() if ident else None
            if x and not c.execute("SELECT 1 FROM solicitudes WHERE uid=? AND atendida=0", (x["id"],)).fetchone():
                c.execute("INSERT INTO solicitudes(uid, creado) VALUES(?,?)", (x["id"], ahora()))
            return self.json({"ok": True})

        if (metodo, ruta) == ("GET", "/api/plantas"):  # publico: para el formulario de registro
            return self.json(curso().get("plantas", []))

        if (metodo, ruta) == ("GET", "/api/portadas"):  # publico: solo titulos/portadas para el fondo del acceso
            return self.json([{"titulo": v["titulo"], "portada": v.get("portada", "")} for v in curso()["videos"]])

        u = self.usuario(c)
        if not u:
            return self.json({"error": "Sesion expirada"}, 401)
        # el jefe de planta solo usa el listado y la gestion de usuarios (y ahi se limita a su planta)
        jefe_ok = u["rol"] == "jefe" and (metodo, ruta) in (("GET", "/api/admin"), ("POST", "/api/admin/usuario"))
        if u["rol"] != "admin" and ((ruta.startswith("/api/admin") and not jefe_ok) or (metodo == "POST" and ruta.startswith("/api/anuncios"))):
            return self.json({"error": "Sin permiso"}, 403)

        if (metodo, ruta) == ("POST", "/api/cambiar-password"):
            d = self.cuerpo()
            if not secrets.compare_digest(u["hash"], hashpw(str(d.get("actual", "")), u["sal"])):
                return self.json({"error": "La contraseña actual no es correcta"}, 400)
            nueva = str(d.get("nueva", ""))
            if len(nueva) < 6:
                return self.json({"error": "La contraseña debe tener al menos 6 caracteres"}, 400)
            sal = secrets.token_hex(8)
            c.execute("UPDATE usuarios SET hash=?, sal=? WHERE id=?", (hashpw(nueva, sal), sal, u["id"]))
            c.execute("DELETE FROM sesiones WHERE uid=? AND token!=?", (u["id"], self.token()))  # cierra sus otras sesiones
            return self.json({"ok": True})

        if (metodo, ruta) == ("POST", "/api/salir"):
            c.execute("DELETE FROM sesiones WHERE token=?", (self.token(),))
            return self.json({"ok": True}, cookie="")

        if (metodo, ruta) == ("GET", "/api/verificar"):  # para comprobar la sesion desde fuera
            return self.json({"ok": True})

        if (metodo, ruta) == ("GET", "/api/yo"):
            data = curso()
            filas, *_ = resumen(c, u["id"], data["videos"])
            return self.json({"usuario": publico(u), "curso": data, "progreso": filas, "fechaLimite": ajuste(c, "fechaLimite")})

        if (metodo, ruta) == ("POST", "/api/progreso"):
            d = self.cuerpo()
            vid, pos = str(d["video"])[:20], numero(d.get("posicion", 0))
            c.execute("""INSERT INTO progreso(uid,video,posicion,max_visto,duracion,inicio,actualizado) VALUES(?,?,?,?,?,?,?)
                         ON CONFLICT(uid,video) DO UPDATE SET posicion=excluded.posicion,
                         max_visto=MAX(max_visto,excluded.max_visto), duracion=excluded.duracion,
                         inicio=COALESCE(inicio, excluded.inicio), actualizado=excluded.actualizado""",
                      (u["id"], vid, pos, numero(d.get("max_visto", pos)), numero(d.get("duracion", 0)), time.time(), ahora()))
            # "visto" no se le cree al navegador: debe haber pasado al menos la mitad de la duracion real (permite velocidad 2x)
            seg = next((v.get("segundos") for v in curso()["videos"] if v["id"] == vid), None)
            inicio = c.execute("SELECT inicio FROM progreso WHERE uid=? AND video=?", (u["id"], vid)).fetchone()["inicio"]
            visto = bool(d.get("visto")) and seg is not None and time.time() - inicio >= seg * 0.45
            if visto:
                c.execute("UPDATE progreso SET visto=1 WHERE uid=? AND video=?", (u["id"], vid))
            return self.json({"ok": True, "visto": visto})

        if (metodo, ruta) == ("POST", "/api/quiz"):
            d = self.cuerpo()
            data = curso(True)
            v = next((x for x in data["videos"] if x["id"] == d["video"]), None)
            fila = c.execute("SELECT visto FROM progreso WHERE uid=? AND video=?", (u["id"], d["video"])).fetchone()
            if not v or not fila or not fila["visto"]:
                return self.json({"error": "Primero termina de ver el video"}, 400)
            resp = list(d["respuestas"])
            ok = [i < len(resp) and resp[i] == q["r"] for i, q in enumerate(v["preguntas"])]
            nota, aprobado = sum(ok), sum(ok) >= data.get("aprobar", 4)
            c.execute("""UPDATE progreso SET calificacion=MAX(COALESCE(calificacion,0),?), aprobado=MAX(aprobado,?),
                         intentos=intentos+1, actualizado=? WHERE uid=? AND video=?""",
                      (nota, int(aprobado), ahora(), u["id"], d["video"]))
            if aprobado:
                return self.json({"correctas": ok, "nota": nota, "total": len(ok), "aprobado": True})
            # al reprobar no se dice cuales fallo (evita adivinar por descarte); cada 3 intentos hay que volver a ver el video
            intentos = c.execute("SELECT intentos FROM progreso WHERE uid=? AND video=?", (u["id"], d["video"])).fetchone()["intentos"]
            repetir = intentos % 3 == 0
            if repetir:
                c.execute("UPDATE progreso SET visto=0, max_visto=0, posicion=0, inicio=? WHERE uid=? AND video=?", (time.time(), u["id"], d["video"]))
            return self.json({"nota": nota, "total": len(ok), "aprobado": False, "repetir": repetir})

        # --- notas personales con marca de tiempo ---
        if (metodo, ruta) == ("GET", "/api/notas"):
            return self.json([dict(r) for r in c.execute("SELECT id, video, t, texto, creado FROM notas WHERE uid=? ORDER BY video, t", (u["id"],))])
        if (metodo, ruta) == ("POST", "/api/notas"):
            d = self.cuerpo()
            c.execute("INSERT INTO notas(uid, video, t, texto, creado) VALUES(?,?,?,?,?)",
                      (u["id"], str(d["video"])[:20], numero(d.get("t", 0)), texto(d, "texto"), ahora()))
            return self.json({"ok": True})
        if (metodo, ruta) == ("POST", "/api/notas/borrar"):
            c.execute("DELETE FROM notas WHERE id=? AND uid=?", (int(self.cuerpo()["id"]), u["id"]))
            return self.json({"ok": True})

        # --- preguntas y respuestas (visibles para todo el personal) ---
        if (metodo, ruta) == ("GET", "/api/preguntas"):
            autor = "COALESCE(u.nombre, 'Usuario eliminado') AS autor, COALESCE(u.rol, '') AS rol"
            resp = {}
            for r in c.execute(f"SELECT r.*, {autor} FROM respuestas r LEFT JOIN usuarios u ON u.id=r.uid ORDER BY r.id"):
                resp.setdefault(r["pregunta"], []).append({k: r[k] for k in ("id", "texto", "autor", "rol", "creado")})
            return self.json([{**{k: q[k] for k in ("id", "uid", "video", "titulo", "texto", "autor", "rol", "creado")}, "respuestas": resp.get(q["id"], [])}
                              for q in c.execute(f"SELECT p.*, {autor} FROM preguntas p LEFT JOIN usuarios u ON u.id=p.uid ORDER BY p.id DESC")])
        if (metodo, ruta) == ("POST", "/api/preguntas"):
            d = self.cuerpo()
            c.execute("INSERT INTO preguntas(uid, video, titulo, texto, creado) VALUES(?,?,?,?,?)",
                      (u["id"], str(d["video"])[:20], texto(d, "titulo", 150), texto(d, "texto"), ahora()))
            return self.json({"ok": True})
        if (metodo, ruta) == ("POST", "/api/respuestas"):
            d = self.cuerpo()
            if not c.execute("SELECT 1 FROM preguntas WHERE id=?", (int(d["pregunta"]),)).fetchone():
                return self.json({"error": "La pregunta ya no existe"}, 404)
            c.execute("INSERT INTO respuestas(pregunta, uid, texto, creado) VALUES(?,?,?,?)", (int(d["pregunta"]), u["id"], texto(d, "texto"), ahora()))
            return self.json({"ok": True})
        if (metodo, ruta) == ("POST", "/api/preguntas/borrar"):
            q = c.execute("SELECT * FROM preguntas WHERE id=?", (int(self.cuerpo()["id"]),)).fetchone()
            if not q or (q["uid"] != u["id"] and u["rol"] != "admin"):
                return self.json({"error": "Sin permiso"}, 403)
            c.execute("DELETE FROM respuestas WHERE pregunta=?", (q["id"],))
            c.execute("DELETE FROM preguntas WHERE id=?", (q["id"],))
            return self.json({"ok": True})

        # --- anuncios (los publica el admin) ---
        if (metodo, ruta) == ("GET", "/api/anuncios"):
            return self.json([dict(r) for r in c.execute("SELECT * FROM anuncios ORDER BY id DESC")])
        if (metodo, ruta) == ("POST", "/api/anuncios"):
            d = self.cuerpo()
            c.execute("INSERT INTO anuncios(titulo, texto, creado) VALUES(?,?,?)", (texto(d, "titulo", 150), texto(d, "texto"), ahora()))
            return self.json({"ok": True})
        if (metodo, ruta) == ("POST", "/api/anuncios/borrar"):
            c.execute("DELETE FROM anuncios WHERE id=?", (int(self.cuerpo()["id"]),))
            return self.json({"ok": True})

        if (metodo, ruta) == ("GET", "/api/admin"):
            videos = curso()["videos"]
            lista = []
            planta = (u["sucursal"],) if u["rol"] == "jefe" else ()
            for x in c.execute("SELECT * FROM usuarios WHERE rol='usuario'" + (" AND sucursal=?" if planta else "") + " ORDER BY creado DESC", planta):
                filas, vistos, aprobados, califs = resumen(c, x["id"], videos)
                sol = c.execute("SELECT creado FROM solicitudes WHERE uid=? AND atendida=0", (x["id"],)).fetchone()
                lista.append({**publico(x), "solicitud": sol["creado"] if sol else None, "vistos": vistos, "aprobados": aprobados, "total": len(videos),
                              "promedio": round(sum(califs) / len(califs), 1) if califs else None,
                              "ultimo": max((f["actualizado"] or "" for f in filas.values()), default=""),
                              "detalle": {k: {"visto": f["visto"], "calificacion": f["calificacion"],
                                              "avance": round(min(f["max_visto"] / f["duracion"], 1) * 100) if f["duracion"] else 0,
                                              "aprobado": f["aprobado"], "intentos": f["intentos"]} for k, f in filas.items()}})
            jefes = [] if planta else [publico(j) for j in c.execute("SELECT * FROM usuarios WHERE rol='jefe' ORDER BY sucursal, nombre")]
            return self.json({"usuarios": lista, "jefes": jefes, "fechaLimite": ajuste(c, "fechaLimite"),
                              "videos": [{"id": v["id"], "titulo": v["titulo"]} for v in videos]})

        if (metodo, ruta) == ("POST", "/api/admin/ajustes"):  # solo admin general
            fecha = str(self.cuerpo().get("fechaLimite", "")).strip()
            if fecha and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha):
                return self.json({"error": "Fecha inválida"}, 400)
            c.execute("INSERT INTO ajustes VALUES('fechaLimite', ?) ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor", (fecha,))
            return self.json({"ok": True})

        if (metodo, ruta) == ("POST", "/api/admin/jefe"):  # alta de jefe de planta (solo admin general)
            d = self.cuerpo()
            usuario = str(d.get("usuario", "")).strip()[:120]
            campos = {**campos_usuario(d), "empleado": usuario, "empresa": "Gas Express Nieto", "puesto": "Jefe de planta", "correo": ""}
            pw = str(d.get("password", ""))
            error = validar(c, campos, pw)
            if error:
                return self.json({"error": error}, 400)
            sal = secrets.token_hex(8)
            c.execute("""INSERT INTO usuarios(nombre,usuario,empleado,empresa,puesto,sucursal,correo,hash,sal,rol,creado)
                         VALUES(:nombre,:usuario,:empleado,:empresa,:puesto,:sucursal,:correo,:h,:s,'jefe',:t)""",
                      {**campos, "h": hashpw(pw, sal), "s": sal, "t": ahora()})
            return self.json({"ok": True})

        if (metodo, ruta) == ("POST", "/api/admin/usuario"):
            d = self.cuerpo()
            x = c.execute("SELECT * FROM usuarios WHERE id=? AND rol!='admin'", (int(d["id"]),)).fetchone()
            if not x:
                return self.json({"error": "Usuario no encontrado"}, 404)
            if u["rol"] == "jefe" and (x["rol"] != "usuario" or x["sucursal"] != u["sucursal"] or d.get("accion") not in ("password", "descartar")):
                return self.json({"error": "Sin permiso"}, 403)
            if d.get("accion") == "editar":
                campos = campos_usuario(d)
                if x["rol"] == "jefe":  # el jefe entra con su usuario; empresa y puesto no se capturan
                    campos.update(empleado=campos["usuario"], empresa=x["empresa"], puesto=x["puesto"], correo="")
                error = validar(c, campos, excluir=x["id"])
                if error:
                    return self.json({"error": error}, 400)
                c.execute("UPDATE usuarios SET nombre=:nombre, usuario=:usuario, empleado=:empleado, empresa=:empresa, puesto=:puesto, sucursal=:sucursal, correo=:correo WHERE id=:id",
                          {**campos, "id": x["id"]})
            elif d.get("accion") == "password":
                pw = str(d.get("password", ""))
                if len(pw) < 6:
                    return self.json({"error": "La contraseña debe tener al menos 6 caracteres"}, 400)
                sal = secrets.token_hex(8)
                c.execute("UPDATE usuarios SET hash=?, sal=? WHERE id=?", (hashpw(pw, sal), sal, x["id"]))
                c.execute("DELETE FROM sesiones WHERE uid=?", (x["id"],))  # cierra sus sesiones abiertas
                c.execute("UPDATE solicitudes SET atendida=1 WHERE uid=?", (x["id"],))
            elif d.get("accion") == "descartar":
                c.execute("UPDATE solicitudes SET atendida=1 WHERE uid=?", (x["id"],))
            elif d.get("accion") == "eliminar":
                for tabla in ("progreso", "sesiones", "notas", "solicitudes"):
                    c.execute(f"DELETE FROM {tabla} WHERE uid=?", (x["id"],))
                c.execute("DELETE FROM usuarios WHERE id=?", (x["id"],))
            else:
                return self.json({"error": "Accion invalida"}, 400)
            return self.json({"ok": True})

        self.json({"error": "No encontrado"}, 404)


def ajuste(c, clave):
    fila = c.execute("SELECT valor FROM ajustes WHERE clave=?", (clave,)).fetchone()
    return fila["valor"] if fila else ""


def numero(x):
    v = float(x)
    if not math.isfinite(v) or v < 0:  # NaN/Infinity llegan a la base y truenan el panel del admin
        raise ValueError("numero invalido")
    return v


def texto(d, k, maximo=2000):
    v = str(d.get(k, "")).strip()[:maximo]
    if not v:
        raise ValueError(f"falta {k}")
    return v


def campos_usuario(d):
    return {k: str(d.get(k, "")).strip()[:120] for k in ("nombre", "usuario", "empleado", "empresa", "puesto", "sucursal", "correo")}


def validar(c, campos, pw=None, excluir=0):
    """Mensaje de error o None. pw=None cuando no se cambia la contraseña."""
    if not all(campos[k] for k in ("nombre", "usuario", "empleado", "empresa", "puesto", "sucursal")):
        return "Completa todos los campos obligatorios"
    plantas = curso().get("plantas")
    if plantas and campos["sucursal"] not in plantas:
        return "Selecciona una sucursal/planta válida"
    if not re.fullmatch(r"[A-Za-z0-9._-]{3,30}", campos["usuario"]):
        return "El usuario debe tener de 3 a 30 letras o números, sin espacios (se permiten . _ -)"
    if pw is not None and len(pw) < 6:
        return "La contraseña debe tener al menos 6 caracteres"
    # usuario y numero de empleado sirven para entrar: ninguno puede chocar con los de otra persona
    for k, msg in (("usuario", "Ese usuario ya existe, elige otro"), ("empleado", "Ese número de empleado ya está registrado")):
        if c.execute("SELECT 1 FROM usuarios WHERE (usuario=? OR empleado=?) AND id!=?", (campos[k], campos[k], excluir)).fetchone():
            return msg


def publico(u):
    return {k: u[k] for k in ("id", "nombre", "usuario", "empleado", "empresa", "puesto", "sucursal", "correo", "rol", "creado")}


if __name__ == "__main__":
    init_db()
    crear_admin(reset="--reset-admin" in sys.argv)
    if "--reset-admin" in sys.argv:
        sys.exit()
    puerto = int(next((a for a in sys.argv[1:] if a.isdigit()), 8000))
    print(f"  Capacitame listo en http://localhost:{puerto}  (en la red: http://<IP-de-esta-PC>:{puerto})")
    # con dominio, systemd pone HOST=127.0.0.1 para que solo Caddy llegue al servidor
    ThreadingHTTPServer((os.environ.get("HOST", "0.0.0.0"), puerto), H).serve_forever()
