"""
Bot de avisos de pisos en alquiler -> Telegram.

Revisa pisos.com (y, si no le bloquean, Idealista) y te manda por Telegram
los pisos NUEVOS que cumplan los filtros. Lo ejecuta GitHub Actions cada 30 min.

Para cambiar los filtros, edita solo la sección "FILTROS" de aquí abajo.
"""

import html
import json
import os
import re
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

# ============================ FILTROS ============================
PRECIO_MAX = 1000      # euros al mes como máximo
HABITACIONES_MIN = 2   # habitaciones mínimas
BANOS_MIN = 2          # baños mínimos

# Zonas en pisos.com (la parte de la dirección web de cada municipio)
ZONAS_PISOSCOM = ["a_coruna_capital", "arteixo", "culleredo", "oleiros"]

# Zonas en Idealista
ZONAS_IDEALISTA = ["a-coruna-a-coruna", "arteixo-a-coruna", "culleredo-a-coruna", "oleiros-a-coruna"]
# =================================================================

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

ESTADO = Path(__file__).with_name("vistos.json")

CABECERAS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-ES,es;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

PALABRAS_TEMPORAL = re.compile(r"tempor|por meses|meses de|hasta junio|curso", re.I)
PALABRAS_LARGA = re.compile(r"larga duraci|m[ií]nim[oa] (de )?(1|un) a[ñn]o|vivienda habitual|residencia habitual", re.I)


def numero(texto):
    """Saca el primer número de un texto ('1.050 €/mes' -> 1050)."""
    if not texto:
        return None
    m = re.search(r"\d[\d.]*", texto)
    return int(m.group(0).replace(".", "")) if m else None


# ---------------------------- pisos.com ----------------------------

def buscar_pisoscom():
    pisos = []
    for zona in ZONAS_PISOSCOM:
        for pagina in (1, 2):
            url = f"https://www.pisos.com/alquiler/pisos-{zona}/fecharecientedesde-desc/"
            if pagina > 1:
                url += f"{pagina}/"
            try:
                r = requests.get(url, headers=CABECERAS, timeout=30)
            except requests.RequestException as e:
                print(f"[pisos.com] Error en {url}: {e}")
                break
            if r.status_code != 200:
                print(f"[pisos.com] {url} -> HTTP {r.status_code}")
                break
            sopa = BeautifulSoup(r.text, "html.parser")
            anuncios = sopa.select(".ad-preview")
            print(f"[pisos.com] {zona} pág. {pagina}: {len(anuncios)} anuncios")
            for a in anuncios:
                enlace = a.get("data-lnk-href") or ""
                if not enlace:
                    continue
                caracts = [c.get_text(" ", strip=True) for c in a.select(".ad-preview__char")]
                habs = banos = m2 = None
                for c in caracts:
                    if "hab" in c:
                        habs = numero(c)
                    elif "baño" in c:
                        banos = numero(c)
                    elif "m²" in c:
                        m2 = numero(c)
                texto = lambda sel: (a.select_one(sel).get_text(" ", strip=True) if a.select_one(sel) else "")
                pisos.append({
                    "id": "pisoscom-" + (a.get("id") or enlace),
                    "portal": "pisos.com",
                    "titulo": texto(".ad-preview__title"),
                    "zona": texto(".ad-preview__subtitle") or texto(".p-sm"),
                    "precio": numero(texto(".ad-preview__price")),
                    "habs": habs,
                    "banos": banos,
                    "m2": m2,
                    "tipo": texto(".ad-preview__type"),
                    "descripcion": texto(".ad-preview__description"),
                    "url": "https://www.pisos.com" + enlace,
                })
            if len(anuncios) < 30:
                break
            time.sleep(2)
        time.sleep(2)
    return pisos


# ---------------------------- Idealista ----------------------------

def descargar_idealista(url):
    """Idealista suele bloquear servidores. Probamos imitando a Chrome."""
    try:
        from curl_cffi import requests as creq
        return creq.get(url, impersonate="chrome", headers={"Accept-Language": "es-ES,es;q=0.9"}, timeout=30)
    except Exception as e:  # sin curl_cffi o fallo de red
        print(f"[idealista] curl_cffi no disponible o falló ({e}); uso requests")
        return requests.get(url, headers=CABECERAS, timeout=30)


def buscar_idealista():
    """Devuelve (lista_de_pisos, bloqueado)."""
    pisos = []
    bloqueado = False
    filtros = (
        f"con-precio-hasta_{PRECIO_MAX},de-dos-dormitorios,de-tres-dormitorios,"
        "de-cuatro-cinco-habitaciones-o-mas,dos-banos,tres-banos-o-mas"
    )
    for zona in ZONAS_IDEALISTA:
        url = f"https://www.idealista.com/alquiler-viviendas/{zona}/{filtros}/?ordenado-por=fecha-publicacion-desc"
        try:
            r = descargar_idealista(url)
        except Exception as e:
            print(f"[idealista] Error en {zona}: {e}")
            bloqueado = True
            continue
        if r.status_code != 200 or "article" not in r.text:
            print(f"[idealista] {zona} -> HTTP {r.status_code} (probablemente bloqueado)")
            bloqueado = True
            continue
        sopa = BeautifulSoup(r.text, "html.parser")
        anuncios = sopa.select("article.item")
        print(f"[idealista] {zona}: {len(anuncios)} anuncios")
        for a in anuncios:
            enlace = a.select_one("a.item-link")
            if not enlace or not enlace.get("href"):
                continue
            href = enlace["href"]
            ident = re.sub(r"\D", "", href)
            detalles = [d.get_text(" ", strip=True) for d in a.select(".item-detail")]
            habs = m2 = None
            for d in detalles:
                if "hab" in d:
                    habs = numero(d)
                elif "m²" in d:
                    m2 = numero(d)
            precio_el = a.select_one(".item-price")
            desc_el = a.select_one(".item-description")
            pisos.append({
                "id": "idealista-" + ident,
                "portal": "Idealista",
                "titulo": enlace.get_text(" ", strip=True),
                "zona": "",
                "precio": numero(precio_el.get_text() if precio_el else ""),
                "habs": habs,
                "banos": BANOS_MIN,  # ya filtrado por la propia búsqueda de Idealista
                "m2": m2,
                "tipo": "",
                "descripcion": desc_el.get_text(" ", strip=True) if desc_el else "",
                "url": "https://www.idealista.com" + href,
            })
        time.sleep(3)
    return pisos, bloqueado


# ---------------------------- Filtros y Telegram ----------------------------

def cumple(p):
    if p["precio"] is None or p["precio"] > PRECIO_MAX:
        return False
    if p["habs"] is None or p["habs"] < HABITACIONES_MIN:
        return False
    if p["banos"] is None or p["banos"] < BANOS_MIN:
        return False
    return True


def formatear(p):
    e = html.escape
    datos = [f"{p['precio']} €/mes"]
    if p["habs"]:
        datos.append(f"{p['habs']} hab.")
    if p["banos"]:
        datos.append(f"{p['banos']} baños")
    if p["m2"]:
        datos.append(f"{p['m2']} m²")
    texto_total = f"{p['tipo']} {p['descripcion']}"
    etiqueta = ""
    if PALABRAS_LARGA.search(texto_total):
        etiqueta = "⚠️ Parece de larga duración"
    elif PALABRAS_TEMPORAL.search(texto_total):
        etiqueta = "✅ Temporal / temporada"
    lineas = [
        f"🏠 <b>{e(p['titulo'])}</b>",
        f"💶 {e(' · '.join(datos))}",
    ]
    if p["zona"]:
        lineas.append(f"📍 {e(p['zona'])}")
    if etiqueta:
        lineas.append(etiqueta)
    if p["descripcion"]:
        lineas.append(f"<i>{e(p['descripcion'][:220])}…</i>")
    lineas.append(f"🔗 {e(p['portal'])}: {e(p['url'])}")
    return "\n".join(lineas)


def enviar(texto):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        print("Faltan TELEGRAM_TOKEN o TELEGRAM_CHAT_ID. Mensaje no enviado:\n" + texto)
        return
    r = requests.post(
        f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
        data={
            "chat_id": TELEGRAM_CHAT_ID,
            "text": texto,
            "parse_mode": "HTML",
            "disable_web_page_preview": "false",
        },
        timeout=30,
    )
    if r.status_code != 200:
        print(f"Error de Telegram: {r.status_code} {r.text[:300]}")
    time.sleep(1)


def buscar_chat_id():
    """Si no hay TELEGRAM_CHAT_ID, lo saca de quien haya pulsado Start en el bot."""
    try:
        me = requests.get(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getMe", timeout=30).json()
        print("Bot:", (me.get("result") or {}).get("username"), "| ok:", me.get("ok"), me.get("description", ""))
        datos = requests.get(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getUpdates", timeout=30).json()
        print("getUpdates ok:", datos.get("ok"), "| mensajes:", len(datos.get("result", [])), datos.get("description", ""))
        for upd in reversed(datos.get("result", [])):
            chat = (upd.get("message") or {}).get("chat") or {}
            if chat.get("type") == "private":
                return str(chat["id"])
    except Exception as e:
        print(f"No pude leer getUpdates: {e}")
    return ""


def main():
    global TELEGRAM_CHAT_ID
    if not TELEGRAM_TOKEN:
        print("Aún no está configurado TELEGRAM_TOKEN en los Secrets. No hago nada.")
        return
    primera_vez = not ESTADO.exists()
    estado = json.loads(ESTADO.read_text()) if not primera_vez else {"vistos": [], "aviso_idealista": False}
    if not TELEGRAM_CHAT_ID:
        TELEGRAM_CHAT_ID = estado.get("chat_id") or buscar_chat_id()
        if not TELEGRAM_CHAT_ID:
            print("No encuentro tu chat. Abre el bot en Telegram, pulsa Start y vuelve a lanzarlo.")
            return
        estado["chat_id"] = TELEGRAM_CHAT_ID
    vistos = set(estado.get("vistos", []))

    candidatos = buscar_pisoscom()
    ide, bloqueado = buscar_idealista()
    candidatos += ide

    buenos = []
    ids_ronda = set()
    for p in candidatos:
        if p["id"] in ids_ronda:
            continue
        ids_ronda.add(p["id"])
        if cumple(p):
            buenos.append(p)

    nuevos = [p for p in buenos if p["id"] not in vistos]
    print(f"Total anuncios leídos: {len(candidatos)} | cumplen filtros: {len(buenos)} | nuevos: {len(nuevos)}")

    if primera_vez:
        cabecera = (
            "🤖 <b>Bot de pisos activado</b>\n"
            f"Filtros: hasta {PRECIO_MAX} €, {HABITACIONES_MIN}+ hab., {BANOS_MIN}+ baños.\n"
            "Zonas: Coruña, Arteixo, Culleredo y Oleiros.\n"
            f"Ahora mismo hay {len(buenos)} pisos que cumplen. Te los mando y a partir de ahora solo te aviso de los nuevos."
        )
        enviar(cabecera)
        for p in buenos:
            enviar(formatear(p))
    else:
        for p in nuevos:
            enviar("🆕 <b>NUEVO</b>\n" + formatear(p))

    if bloqueado and not estado.get("aviso_idealista"):
        enviar("ℹ️ Idealista está bloqueando al bot, así que de momento solo reviso pisos.com. "
               "Para Idealista activa las alertas de búsqueda en su app.")
        estado["aviso_idealista"] = True

    vistos.update(p["id"] for p in buenos)
    estado["vistos"] = sorted(vistos)[-3000:]
    ESTADO.write_text(json.dumps(estado, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
