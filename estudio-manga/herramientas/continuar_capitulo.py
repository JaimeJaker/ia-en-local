# -*- coding: utf-8 -*-
"""Crea el siguiente capítulo de la misma serie con memoria aislada."""
import argparse
import os
from pathlib import Path

from comun import cargar_json, cargar_proyecto, dirs, guardar_json
from contratos import validar_manifiesto, validar_memoria, validar_serie
from memoria import cargar_memoria, importar_desde
from nuevo_proyecto import crear_contratos, crear_plan


def _cargar_glosario(raiz):
    for ruta in (
        Path(raiz) / "glosario_serie.json",
        Path(raiz).parent / "glosario_serie.json",
    ):
        if not ruta.is_file():
            continue
        datos = cargar_json(str(ruta))
        if not isinstance(datos, dict):
            raise SystemExit(f"{ruta} debe contener un objeto JSON.")
        return datos
    return None


def _verificar_capitulo_anterior(raiz, cfg):
    ruta = os.path.join(raiz, "manifiesto.json")
    if not os.path.isfile(ruta):
        return
    manifiesto = cargar_json(ruta)
    errores = validar_manifiesto(manifiesto)
    if errores:
        raise SystemExit("manifiesto.json inválido:\n  - " + "\n  - ".join(errores))
    if (manifiesto.get("serie") != str(cfg["serie"])
            or manifiesto.get("capitulo") != int(cfg["capitulo"])):
        raise SystemExit("manifiesto.json no coincide con proyecto.json.")
    final = manifiesto.get("etapas", {}).get("final")
    if not isinstance(final, dict) or final.get("estado") not in {"ok", "aprobado"}:
        raise SystemExit(
            "El capítulo anterior no tiene QA final correcto; termina y valida "
            "el final antes de continuar la serie."
        )
    resumen_path = final.get("resumen")
    if not isinstance(resumen_path, str) or not os.path.isfile(resumen_path):
        raise SystemExit("Falta el resumen QA final del capítulo anterior.")
    resumen = cargar_json(resumen_path)
    if resumen.get("schema") != "manga-final-summary/v1":
        raise SystemExit("El resumen QA final no tiene un esquema reconocido.")
    if resumen.get("estado") != "qa_tecnico_aprobado":
        raise SystemExit(
            "El capítulo anterior requiere resolver sus hallazgos de QA "
            "antes de continuar."
        )


def crear_siguiente(origen, destino):
    origen = Path(origen).expanduser().resolve()
    destino = Path(destino).expanduser().resolve()
    if origen == destino:
        raise SystemExit("El destino debe ser otra carpeta, no el capítulo origen.")
    try:
        comun = Path(os.path.commonpath((str(origen), str(destino))))
    except ValueError:
        comun = None
    if comun == origen:
        raise SystemExit("El capítulo nuevo no puede crearse dentro del capítulo origen.")
    if destino.exists() and any(destino.iterdir()):
        raise SystemExit(f"El destino no está vacío; no se sobrescribirá: {destino}")

    cfg_origen = cargar_proyecto(str(origen))
    numero = int(cfg_origen["capitulo"])
    if numero < 1:
        raise SystemExit("El número de capítulo origen debe ser positivo.")
    _verificar_capitulo_anterior(str(origen), cfg_origen)
    memoria_origen = cargar_memoria(str(origen), cfg_origen["serie"])
    errores_memoria = validar_memoria(memoria_origen)
    if errores_memoria:
        raise SystemExit(
            "memoria.json inválida:\n  - " + "\n  - ".join(errores_memoria)
        )
    if str(memoria_origen.get("serie", "")).casefold() != str(
        cfg_origen["serie"]
    ).casefold():
        raise SystemExit("memoria.json pertenece a otra serie; no se copiará.")
    ruta_serie = origen / "serie.json"
    contrato_serie = cargar_json(str(ruta_serie)) if ruta_serie.is_file() else None
    if contrato_serie is not None:
        errores = validar_serie(contrato_serie)
        if errores:
            raise SystemExit("serie.json inválido:\n  - " + "\n  - ".join(errores))
        if str(contrato_serie.get("serie", "")).casefold() != str(
            cfg_origen["serie"]
        ).casefold():
            raise SystemExit("serie.json y proyecto.json pertenecen a series distintas.")
    glosario = _cargar_glosario(origen)

    destino.mkdir(parents=True, exist_ok=True)
    numero_nuevo = numero + 1
    cfg_nuevo = {
        clave: valor for clave, valor in cfg_origen.items()
        if not clave.startswith("_")
    }
    cfg_nuevo.update({
        "capitulo": numero_nuevo,
        "titulo": f"RESUMEN · CAPÍTULO {numero_nuevo}",
        "subtitulo": f"{str(cfg_origen['serie']).upper()} · CAPÍTULO {numero_nuevo}",
        "siguiente": f"CAPÍTULO {numero_nuevo + 1}",
    })
    for clave in ("musica", "sfx", "musica_db", "nombre_salida"):
        cfg_nuevo.pop(clave, None)

    crear_plan(str(destino), cfg_nuevo["serie"], numero_nuevo)
    creados = crear_contratos(
        str(destino),
        serie=cfg_nuevo["serie"],
        capitulo=numero_nuevo,
        personajes=cfg_nuevo.get("personajes"),
    )
    if contrato_serie is not None:
        guardar_json(str(destino / "serie.json"), contrato_serie)
    if glosario is not None:
        guardar_json(str(destino / "glosario_serie.json"), glosario)
    guardar_json(str(destino / "proyecto.json"), cfg_nuevo)
    dirs({**cfg_nuevo, "_raiz": str(destino)})
    memoria_nueva = importar_desde(str(origen), str(destino))
    return {
        "serie": cfg_nuevo["serie"],
        "capitulo_anterior": numero,
        "capitulo": numero_nuevo,
        "destino": str(destino),
        "contratos_creados": creados,
        "personajes_importados": len(
            memoria_nueva.get("contexto_anterior", {}).get("personajes", [])
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--desde", required=True, help="Carpeta del capítulo anterior.")
    parser.add_argument("--destino", required=True, help="Carpeta vacía del capítulo nuevo.")
    args = parser.parse_args()
    resultado = crear_siguiente(args.desde, args.destino)
    print(
        f"Creado {resultado['serie']} · Capítulo {resultado['capitulo']} "
        f"en {resultado['destino']}."
    )
    print(
        "Memoria de la misma serie importada; se inicia sin páginas, cortes, "
        "guion ni voz del capítulo anterior."
    )
    print(f"Personajes en el contexto heredado: {resultado['personajes_importados']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
