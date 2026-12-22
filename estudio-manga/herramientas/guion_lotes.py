# -*- coding: utf-8 -*-
"""Genera lotes/*.json leyendo las hojas de contacto con un modelo local.

Habla con un endpoint compatible con OpenAI (llama-server, Ollama, LM Studio).
Una hoja = una petición = 3–6 líneas. Reanuda sin repetir lotes ya hechos.

Uso:
    python guion_lotes.py --proyecto "D:\\videos\\Player 12"
    python guion_lotes.py --proyecto ...  # usa el proxy local en 127.0.0.1:8082
    python guion_lotes.py --proyecto ... --url http://127.0.0.1:8080/v1/chat/completions
    python guion_lotes.py --proyecto ... --desde 3 --hasta 6 --repetir

Requisitos: el servidor local con visión activo. No usa APIs de pago.
"""
import argparse
import base64
import io
import json
import math
import mimetypes
import os
import time
import urllib.request

from comun import (
    cargar_json,
    cargar_glosario_serie,
    cargar_proyecto,
    dirs,
    guardar_json,
    natural_key,
)
from contratos import MAX_PANELES_SIMULTANEOS
from memoria import (
    actualizar_memoria_corta,
    cargar_memoria,
    contexto_para_prompt,
    guardar_memoria,
)
from guion import descripcion_glosario
from PIL import Image

PLANTILLA = """Eres guionista de resúmenes de manga, manhwa o webtoon en español neutro.

Serie: {serie} · Capítulo {capitulo}
Personajes conocidos: {personajes}
{glosario}
{contexto}

Lee la hoja de contacto adjunta. Cada panel lleva una etiqueta amarilla:
P001, P002, P003/1, P003/2... Usa SIEMPRE el ID base, sin /1 ni /2.

Escribe entre 3 y 6 líneas NUEVAS que continúen el resumen, en orden de
lectura de la hoja. Devuelve SOLO un objeto JSON válido, sin markdown ni
explicaciones:
{{"lineas":[{{"texto":"Frase en español.","paneles":["P001"],"pausa":0.3}}]}}

Estilo (resumen tipo guion manual):
- Narrador de cuentos, tercera persona, pasado, español neutro. Cada línea:
  1–2 frases (10–25 palabras), oración completa con verbo y sentido propio.
- Leídas seguidas, las líneas de la escena deben sonar como un párrafo:
  sujeto → acción → consecuencia → pensamiento o réplica indirecta.
- Claridad antes que lirismo: di quién hace qué y por qué; nombres canónicos
  (sin variantes) según Personajes conocidos, glosario o la hoja; si no está
  claro quién es quién, describe sin inventar el nombre. «Nuestro protagonista»
  con moderación.
- Diálogo o pensamiento en estilo indirecto («le preguntó si…», «pensó que…»);
  entre comillas solo cuando aporte.
- Prohibido: etiquetas de hablante (NOMBRE:), acotaciones ((suspira)),
  descripciones de viñeta («en la imagen se ve», «en este panel»), «Parte 1»,
  números de panel en el texto, frases telegráficas sin verbo que no expliquen
  nada, e inventar hechos, nombres o identidades que no estén en la hoja, la
  premisa o el glosario.
- Continuidad: enlaza con el contexto (últimas líneas) y con la hoja anterior;
  sin repetir ideas ni contradecir lo ya narrado. Cada línea debe tener
  contenido suficiente para dar un WAV de al menos ~1,5 s.

Reglas:
1. Una idea por línea; cita 1 panel por defecto. Se permiten hasta 3 paneles
   en la misma pantalla solo si muestran una acción/reacción simultánea real;
   nunca agrupes momentos distintos como collage. Puedes leer los paneles de solo
   texto, onomatopeya o blanco como contexto, pero no los cites como panel
   visual de una línea (después se excluyen del vídeo): únelos al panel visual
   siguiente.
2. Todos los paneles citados deben existir en la hoja y sin repetir el mismo.
3. Ritmo y pausa: 0.2–0.5 s (0.3 por defecto). Acción/pelea 0.2–0.3; Drama o
   flashback 0.3–0.5; Misterio o revelación 0.5 antes del giro.
4. Fusiona «ADEMÁS», «MIENTRAS TANTO» u otros conectores con el panel visual
   siguiente; no les des una línea sola (conector).
5. Para P003/1 y P003/2, lee ambas partes juntas antes de redactar; cita el ID
   base una sola vez y no repitas el sustituto de otra línea (panel partido).
6. Añade "rotulo" en la primera aparición clara de personaje, lugar o
   habilidad (máximo 64 caracteres).
7. Mal vs Bien: Mal = frase telegráfica («Ella llora.»), nombre inventado o
   asignado a quien no aparece, etiqueta NOMBRE:, descripción de viñeta,
   collage de más de 3 paneles o «Parte 1». Bien = «Al llegar se quitó los zapatos y
   los dejó tirados en el suelo, como si quisiera dejar atrás lo que la
   esperaba.» con un solo panel y nombres canónicos solo si constan.
"""

DEFAULT_URL = "http://127.0.0.1:8082/v1/chat/completions"


def data_uri(ruta, max_px=0):
    mime = mimetypes.guess_type(ruta)[0] or "image/jpeg"
    if max_px and max_px > 0:
        with Image.open(ruta) as original:
            imagen = original.convert("RGB")
        if imagen.width * imagen.height > max_px:
            escala = (max_px / (imagen.width * imagen.height)) ** 0.5
            nuevo = (
                max(1, int(imagen.width * escala)),
                max(1, int(imagen.height * escala)),
            )
            imagen = imagen.resize(nuevo, Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        imagen.save(buffer, format="JPEG", quality=85, optimize=True)
        b64 = base64.b64encode(buffer.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"
    with open(ruta, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def extraer_json(texto):
    decoder = json.JSONDecoder()
    for index, character in enumerate(texto):
        if character != "{":
            continue
        try:
            value, _ = decoder.raw_decode(texto[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return None


def pedir(url, modelo, prompt, imagen, temperatura, max_tokens):
    payload = {
        "model": modelo,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": imagen}},
            ],
        }],
        "max_tokens": max_tokens,
        "temperature": temperatura,
        "top_p": 0.95,
        "stream": False,
        "reasoning_effort": "off",
        "chat_template_kwargs": {
            "reasoning_effort": "off",
            "preserve_thinking": False,
            "enable_thinking": False,
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=1800) as r:
        data = json.load(r)
    return data, time.time() - t0


def normalizar_rotulo(valor):
    """Devuelve un rótulo breve o None; acepta texto o {texto, color}."""
    if isinstance(valor, dict):
        valor = valor.get("texto") or valor.get("text") or valor.get("caption")
    if not isinstance(valor, str):
        return None
    texto = " ".join(valor.split())
    if not texto:
        return None
    return texto[:64]


def normalizar_lote(obj):
    if not isinstance(obj, dict):
        return None
    lineas = obj.get("lineas") or obj.get("lines") or obj.get("guion")
    if not isinstance(lineas, list):
        return None
    limpias = []
    for ln in lineas:
        if not isinstance(ln, dict):
            continue
        texto = str(ln.get("texto") or ln.get("text") or ln.get("narracion") or "").strip()
        if not texto:
            continue
        pids = ln.get("paneles") or ln.get("panels") or ln.get("panel") or []
        if isinstance(pids, str):
            pids = [pids]
        pids = [str(p).strip().upper().split("/")[0] for p in pids]
        pausa = ln.get("pausa", ln.get("pause", 0.25))
        try:
            pausa = min(max(float(pausa), 0.2), 0.5)
        except (TypeError, ValueError):
            pausa = 0.25
        limpia = {"texto": texto, "paneles": pids, "pausa": round(pausa, 3)}
        rotulo = normalizar_rotulo(ln.get("rotulo") or ln.get("caption"))
        if rotulo:
            limpia["rotulo"] = rotulo
        limpias.append(limpia)
    return {"lineas": limpias} if limpias else None


def ids_validos(cfg, d, hoja):
    manifest_path = os.path.join(d["hojas"], "manifest.json")
    if not os.path.isfile(manifest_path):
        raise SystemExit(
            "Falta hojas/manifest.json. Vuelve a ejecutar paneles.py para registrar los IDs por hoja."
        )
    try:
        manifest = cargar_json(manifest_path)
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"No se puede leer {manifest_path}: {exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("schema") != "manga-sheets/v1":
        raise SystemExit(f"Esquema inválido en {manifest_path}; vuelve a ejecutar paneles.py.")
    sheets = manifest.get("sheets")
    ids = sheets.get(hoja) if isinstance(sheets, dict) else None
    if not isinstance(ids, list) or not ids or not all(isinstance(pid, str) for pid in ids):
        raise SystemExit(f"No hay IDs de panel válidos para la hoja {hoja} en {manifest_path}.")
    return {pid.upper() for pid in ids}


def validar_lote(obj, validos):
    if not isinstance(obj, dict):
        return "El JSON no contiene un objeto lineas."
    lineas = obj.get("lineas") or obj.get("lines") or obj.get("guion")
    if not isinstance(lineas, list) or not lineas:
        return "La respuesta no contiene una lista lineas no vacía."
    if not 3 <= len(lineas) <= 6:
        return "El lote debe contener entre 3 y 6 líneas."
    for index, linea in enumerate(lineas, start=1):
        if not isinstance(linea, dict):
            return f"La línea {index} no es un objeto."
        texto = str(linea.get("texto") or linea.get("text") or "").strip()
        if not texto:
            return f"La línea {index} tiene texto vacío."
        paneles = linea.get("paneles") or linea.get("panels") or []
        if isinstance(paneles, str):
            paneles = [paneles]
        if not paneles:
            return f"La línea {index} no referencia ningún panel."
        if (not isinstance(paneles, list)
                or not 1 <= len(paneles) <= MAX_PANELES_SIMULTANEOS):
            return (
                f"La línea {index} debe referenciar entre 1 y "
                f"{MAX_PANELES_SIMULTANEOS} paneles "
                "(1 por defecto; varios solo para acción/reacción simultánea)."
            )
        if any(not isinstance(pid, str) or not pid.strip() for pid in paneles):
            return f"La línea {index} contiene un ID de panel vacío o inválido."
        if len({str(pid).strip().upper().split("/")[0] for pid in paneles}) != len(paneles):
            return f"La línea {index} repite el mismo panel."
        inventados = sorted({
            str(pid).strip().upper().split("/")[0]
            for pid in paneles
            if str(pid).strip().upper().split("/")[0] not in validos
        })
        if inventados:
            return f"Panel(es) inexistente(s): {', '.join(inventados)}. Paneles válidos: {', '.join(sorted(validos))}"
        if "pausa" in linea or "pause" in linea:
            try:
                pause = float(linea.get("pausa", linea.get("pause")))
            except (TypeError, ValueError):
                return f"La línea {index} tiene una pausa inválida."
            if not math.isfinite(pause) or not 0.2 <= pause <= 0.5:
                return f"La línea {index} debe tener una pausa entre 0.2 y 0.5."
        rotulo = linea.get("rotulo") or linea.get("caption")
        if isinstance(rotulo, dict):
            rotulo = rotulo.get("texto") or rotulo.get("text") or rotulo.get("caption")
        if rotulo is not None and (
                not isinstance(rotulo, str) or len(" ".join(rotulo.split())) > 64):
            return f"La línea {index} tiene un rótulo inválido (texto de hasta 64 caracteres)."
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--modelo", default="qwen4")
    ap.add_argument("--desde", type=int, default=1)
    ap.add_argument("--hasta", type=int, default=0)
    ap.add_argument("--repetir", action="store_true")
    ap.add_argument("--temperatura", type=float, default=0.2)
    ap.add_argument("--max-tokens", type=int, default=700)
    ap.add_argument(
        "--max-px", type=int, default=0,
        help="Redimensiona la hoja en memoria para no superar N píxeles totales (0 = sin cambio).",
    )
    args = ap.parse_args()
    if args.max_px < 0:
        raise SystemExit("--max-px debe ser 0 o mayor.")

    cfg = cargar_proyecto(args.proyecto)
    d = dirs(cfg)
    glosario = cargar_glosario_serie(d["raiz"])
    glosario_texto = descripcion_glosario(glosario)
    manifest_path = os.path.join(d["hojas"], "manifest.json")
    try:
        manifest = cargar_json(manifest_path)
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"No se puede leer {manifest_path}: {exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("schema") != "manga-sheets/v1":
        raise SystemExit(f"Esquema inválido en {manifest_path}; vuelve a ejecutar paneles.py.")
    sheets = manifest.get("sheets")
    if not isinstance(sheets, dict):
        raise SystemExit(f"El mapa de hojas de {manifest_path} es inválido.")
    hojas = sorted((name for name in sheets if isinstance(name, str)
                    and name.lower().endswith(".jpg")), key=natural_key)
    if not hojas:
        raise SystemExit(f"No hay hojas registradas en {manifest_path}. Ejecuta paneles.py primero.")
    faltantes = [hoja for hoja in hojas if not os.path.isfile(os.path.join(d["hojas"], hoja))]
    if faltantes:
        raise SystemExit(f"Faltan hojas registradas en {manifest_path}: {', '.join(faltantes)}")

    desde = max(1, args.desde)
    hasta = args.hasta or len(hojas)
    ultimas = []
    memoria = cargar_memoria(d["raiz"], cfg["serie"])
    lineas_memoria = []
    memoria_corta = memoria.get("memoria_corta", {})
    lineas_guardadas = memoria_corta.get("ultimas_lineas", [])
    if isinstance(lineas_guardadas, list):
        lineas_memoria.extend(lineas_guardadas)
    for n, hoja in enumerate(hojas, 1):
        if n < desde or n > hasta:
            continue
        destino = os.path.join(d["lotes"], f"lote_{n:02d}.json")
        validos = ids_validos(cfg, d, hoja)
        if os.path.exists(destino) and not args.repetir:
            try:
                existente = cargar_json(destino)
                error = validar_lote(existente, validos)
                normalizado = normalizar_lote(existente) if error is None else None
                if normalizado:
                    ultimas = normalizado["lineas"][-2:]
                    lineas_memoria.extend(normalizado["lineas"])
                    actualizar_memoria_corta(memoria, lineas_memoria)
                    guardar_memoria(d["raiz"], memoria)
                    print(f"lote {n:02d}: ya existe y es válido para {hoja}, se omite")
                    continue
                print(f"lote {n:02d}: existe pero no valida contra {hoja}; se regenerará ({error or 'sin líneas utilizables'})")
            except (OSError, json.JSONDecodeError) as exc:
                print(f"lote {n:02d}: no se pudo leer; se regenerará ({exc})")

        contexto = contexto_para_prompt(memoria)
        if ultimas:
            previas = " ".join(x["texto"] for x in ultimas)
            contexto = "\n".join(
                parte for parte in (
                    contexto,
                    f"Últimas líneas de este lote: {previas}",
                ) if parte
            )

        prompt = PLANTILLA.format(
            serie=cfg["serie"], capitulo=cfg["capitulo"],
            personajes=cfg.get("personajes") or "(no especificados)",
            glosario=glosario_texto or "(sin glosario canónico)",
            contexto=contexto).strip()

        print(f"lote {n:02d}: {hoja} ...", end="", flush=True)
        imagen = data_uri(os.path.join(d["hojas"], hoja), args.max_px)
        prompt_actual = prompt
        obj = None
        seg = 0.0
        uso = {}
        for intento in range(3):
            try:
                data, seg = pedir(args.url, args.modelo, prompt_actual, imagen,
                                  args.temperatura, args.max_tokens)
            except Exception as e:
                print(f" ERROR de red: {e}")
                break

            contenido = data["choices"][0]["message"].get("content") or ""
            uso = data.get("usage", {})
            crudo = extraer_json(contenido)
            error = None if crudo is not None else "El contenido no contiene JSON válido."
            if crudo is not None:
                error = validar_lote(crudo, validos)
            if error is None:
                obj = normalizar_lote(crudo)
                if obj:
                    break
                error = "El lote no contiene líneas utilizables."

            if intento < 2:
                prompt_actual = (
                    prompt
                    + "\n\nERROR EXACTO DE VALIDACIÓN:\n"
                    + error
                    + "\nCorrige estrictamente la respuesta anterior y devuelve SOLO el JSON."
                )
            else:
                with open(os.path.join(d["lotes"], f"lote_{n:02d}.raw.txt"),
                          "w", encoding="utf-8") as f:
                    f.write(contenido)
                print(f" JSON/IDs inválidos tras 3 intentos ({seg:.1f}s). "
                      f"Crudo guardado. Error: {error}")
                obj = None
        if not obj:
            continue

        guardar_json(destino, obj)
        ultimas = obj["lineas"][-2:]
        lineas_memoria.extend(obj["lineas"])
        actualizar_memoria_corta(memoria, lineas_memoria)
        guardar_memoria(d["raiz"], memoria)
        print(f" {len(obj['lineas'])} líneas  {seg:.1f}s  "
              f"out={uso.get('completion_tokens')} tok")

    print("\nLotes listos en", d["lotes"])
    print("Siguiente: python fusionar_guion.py --proyecto \"%s\"" % cfg["_raiz"])


if __name__ == "__main__":
    main()
