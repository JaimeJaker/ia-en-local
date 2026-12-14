# -*- coding: utf-8 -*-
"""Genera lotes/*.json leyendo las hojas de contacto con un modelo local.

Habla con un endpoint compatible con OpenAI (llama-server, Ollama, LM Studio).
Una hoja = una petición = 3–6 líneas. Reanuda sin repetir lotes ya hechos.

Uso:
    python guion_lotes.py --proyecto "D:\\videos\\Player 12"
    python guion_lotes.py --proyecto ... --url http://127.0.0.1:8080/v1/chat/completions
    python guion_lotes.py --proyecto ... --desde 3 --hasta 6 --repetir

Requisitos: el servidor local con visión activo. No usa APIs de pago.
"""
import argparse
import base64
import json
import mimetypes
import os
import re
import sys
import time
import urllib.request

from comun import cargar_json, cargar_proyecto, dirs, guardar_json, natural_key

PLANTILLA = """Eres guionista de resúmenes de manhwa en español neutro.

Serie: {serie} · Capítulo {capitulo}
Personajes conocidos: {personajes}
{contexto}

Lee la hoja de contacto adjunta. Cada panel lleva una etiqueta amarilla:
P001, P002, P003/1, P003/2... Usa SIEMPRE el ID base, sin /1 ni /2.

Escribe entre 3 y 6 líneas NUEVAS que continúen el resumen, en orden de
lectura de la hoja.

Devuelve SOLO un objeto JSON válido, sin markdown ni explicaciones:
{{"lineas":[{{"texto":"Frase breve en español.","paneles":["P001"],"pausa":0.25}}]}}

Reglas:
1. Una idea por línea; 1 o 2 paneles por línea.
2. Español neutro, presente narrativo, frases cortas.
3. No inventes hechos que no se vean en la hoja.
4. Conserva los nombres propios.
5. pausa entre 0.2 y 0.8; usa 0.55 al cambiar de escena.
6. Todos los paneles citados deben existir en la hoja.
"""


def data_uri(ruta):
    mime = mimetypes.guess_type(ruta)[0] or "image/jpeg"
    with open(ruta, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def extraer_json(texto):
    ini = texto.find("{")
    fin = texto.rfind("}")
    if ini == -1 or fin == -1 or fin <= ini:
        return None
    try:
        return json.loads(texto[ini:fin + 1])
    except json.JSONDecodeError:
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
            pausa = min(max(float(pausa), 0.1), 1.5)
        except (TypeError, ValueError):
            pausa = 0.25
        limpias.append({"texto": texto, "paneles": pids, "pausa": round(pausa, 3)})
    return {"lineas": limpias} if limpias else None


def ids_validos(cfg, d):
    ids = set()
    meta = os.path.join(d["build"], "paneles_meta.json")
    if os.path.exists(meta):
        try:
            for pid in cargar_json(meta).keys():
                ids.add(str(pid).upper())
        except Exception:
            pass
    paneles_path = os.path.join(cfg["_raiz"], "paneles.json")
    if os.path.exists(paneles_path):
        try:
            for panel in cargar_json(paneles_path):
                pid = panel.get("id") if isinstance(panel, dict) else None
                if pid:
                    ids.add(str(pid).upper())
        except Exception:
            pass
    return ids


def validar_lote(obj, validos):
    if not isinstance(obj, dict):
        return "El JSON no contiene un objeto lineas."
    lineas = obj.get("lineas") or obj.get("lines") or obj.get("guion")
    if not isinstance(lineas, list) or not lineas:
        return "La respuesta no contiene una lista lineas no vacía."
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
        inventados = sorted({
            str(pid).strip().upper().split("/")[0]
            for pid in paneles
            if str(pid).strip().upper().split("/")[0] not in validos
        })
        if inventados:
            return f"Panel(es) inexistente(s): {', '.join(inventados)}. Paneles válidos: {', '.join(sorted(validos))}"
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--url", default="http://127.0.0.1:8080/v1/chat/completions")
    ap.add_argument("--modelo", default="qwen4")
    ap.add_argument("--desde", type=int, default=1)
    ap.add_argument("--hasta", type=int, default=0)
    ap.add_argument("--repetir", action="store_true")
    ap.add_argument("--temperatura", type=float, default=0.2)
    ap.add_argument("--max-tokens", type=int, default=1200)
    args = ap.parse_args()

    cfg = cargar_proyecto(args.proyecto)
    d = dirs(cfg)
    hojas = sorted((f for f in os.listdir(d["hojas"]) if f.lower().endswith(".jpg")),
                   key=natural_key)
    if not hojas:
        raise SystemExit(f"No hay hojas en {d['hojas']}. Ejecuta paneles.py primero.")

    desde = max(1, args.desde)
    hasta = args.hasta or len(hojas)
    ultimas = []
    for n, hoja in enumerate(hojas, 1):
        if n < desde or n > hasta:
            continue
        destino = os.path.join(d["lotes"], f"lote_{n:02d}.json")
        if os.path.exists(destino) and not args.repetir:
            print(f"lote {n:02d}: ya existe, se omite")
            try:
                ultimas = cargar_json(destino).get("lineas", [])[-2:]
            except Exception:
                pass
            continue

        contexto = ""
        if ultimas:
            previas = " ".join(x["texto"] for x in ultimas)
            contexto = f"Contexto (últimas líneas): {previas}"

        prompt = PLANTILLA.format(
            serie=cfg["serie"], capitulo=cfg["capitulo"],
            personajes=cfg.get("personajes") or "(no especificados)",
            contexto=contexto).strip()

        print(f"lote {n:02d}: {hoja} ...", end="", flush=True)
        imagen = data_uri(os.path.join(d["hojas"], hoja))
        validos = ids_validos(cfg, d)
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
        print(f" {len(obj['lineas'])} líneas  {seg:.1f}s  "
              f"out={uso.get('completion_tokens')} tok")

    print("\nLotes listos en", d["lotes"])
    print("Siguiente: python fusionar_guion.py --proyecto \"%s\"" % cfg["_raiz"])


if __name__ == "__main__":
    main()
