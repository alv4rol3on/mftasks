"""Jerarquía organizacional dinámica basada en relaciones de aprobación.

El orden jerárquico NO se almacena ni se codifica: se deriva recorriendo la
relación `Nivel.superior`. Cada nivel (salvo la raíz) tiene exactamente un
superior directo; la cadena completa de aprobadores se calcula en código y
nunca se persiste.

Este módulo importa los modelos de forma diferida (dentro de las funciones)
para evitar imports circulares.
"""

# Etiquetas de las fases del flujo de aprobación de una tarea.
NOMBRES_ROL = {
    "APROBADORES": "Aprobadores",
    "LIDER": "Revisión del líder",
    "COMPLETADO": "Completado",
}


def get_nivel(valor):
    """Resuelve un Nivel a partir de un id, nombre, Nivel o None."""
    from .models import Nivel

    if valor is None:
        return None
    if isinstance(valor, Nivel):
        return valor
    if isinstance(valor, int):
        return Nivel.objects.filter(pk=valor).first()
    return Nivel.objects.filter(nombre__iexact=str(valor).strip()).first()


def cadena_aprobacion(nivel):
    """Cadena de superiores de un nivel (directo -> ... -> raíz).

    No incluye al propio nivel. Se calcula en memoria; no se almacena.
    """
    nivel = get_nivel(nivel)
    if nivel is None:
        return []

    cadena = []
    visitados = {nivel.pk}
    actual = nivel.superior
    while actual is not None:
        if actual.pk in visitados:
            # Protección ante datos corruptos (no debería ocurrir por clean()).
            break
        cadena.append(actual)
        visitados.add(actual.pk)
        actual = actual.superior
    return cadena


def niveles_subordinados(nivel):
    """Niveles que dependen transitivamente de `nivel` por `superior`.

    Es el conjunto de niveles cuya `cadena_aprobacion` contiene a `nivel`, es
    decir, los equipos a los que `nivel` puede aprobar. No incluye al propio
    nivel. Se calcula en memoria y protege ante ciclos.
    """
    from .models import Nivel

    nivel = get_nivel(nivel)
    if nivel is None:
        return []

    resultado = []
    visitados = {nivel.pk}
    pendientes = list(Nivel.objects.filter(superior=nivel))

    while pendientes:
        actual = pendientes.pop()
        if actual.pk in visitados:
            continue
        visitados.add(actual.pk)
        resultado.append(actual)
        pendientes.extend(Nivel.objects.filter(superior=actual))

    return resultado


def profundidad(nivel):
    """Número de superiores de un nivel (0 = raíz). Posición derivada."""
    return len(cadena_aprobacion(nivel))


def nivel_efectivo(user):
    """Nivel de mayor rango del usuario (el de menor profundidad).

    Devuelve un objeto Nivel o None si el usuario no posee niveles activos.
    """
    if not user or not user.is_authenticated:
        return None

    niveles = [
        un.nivel
        for un in user.niveles.select_related("nivel").all()
        if un.nivel and un.nivel.activo
    ]
    if not niveles:
        return None

    # Menor profundidad = mayor rango. Desempate determinista por nombre.
    return sorted(niveles, key=lambda n: (profundidad(n), n.nombre.upper()))[0]


def nombre_nivel_efectivo(user):
    """Nombre del nivel de mayor rango del usuario."""
    nivel = nivel_efectivo(user)
    return nivel.nombre if nivel else None


def puede_ser_lider(user):
    """True si el usuario puede liderar un equipo.

    Solo un COLABORADOR cuyo nivel efectivo tenga `puede_liderar=True` puede
    liderar; nunca por nombres codificados. Un administrador gestiona equipos
    pero no es elegible como líder.
    """
    from .models import TipoUsuario

    if not user or not user.is_authenticated:
        return False
    if getattr(user, "tipo_usuario", None) != TipoUsuario.COLABORADOR:
        return False
    nivel = nivel_efectivo(user)
    return bool(nivel and nivel.puede_liderar)


def _nivel_de_equipo(equipo):
    from .models import Equipo

    if equipo is None:
        return None
    if not isinstance(equipo, Equipo):
        return get_nivel(equipo)
    return getattr(equipo, "nivel", None)


def niveles_aprobador_de_equipo(equipo):
    """Niveles de la cadena de aprobación de un equipo (lista de Nivel)."""
    return cadena_aprobacion(_nivel_de_equipo(equipo))


def nivel_es_superior_de_equipo(nivel, equipo):
    """True si `nivel` pertenece a la cadena de aprobación del equipo.

    Es decir, si el nivel está estrictamente por encima del nivel del equipo
    (y por tanto por encima del nivel de su líder).
    """
    nivel = get_nivel(nivel)
    if nivel is None:
        return False
    return nivel.pk in {
        aprobador.pk for aprobador in niveles_aprobador_de_equipo(equipo)
    }


def solicitante_autoaprueba_equipo(solicitante, equipo):
    """True si un solicitante superior puede saltar la fase de aprobadores.

    Requiere que el nivel efectivo del solicitante esté por encima del nivel
    del equipo destino y que ese nivel tenga `auto_aprobar` activo.
    """
    nivel = nivel_efectivo(solicitante)
    if nivel is None or not nivel.auto_aprobar:
        return False
    return nivel_es_superior_de_equipo(nivel, equipo)


def niveles_aprobador_para(valor):
    """Nombres de los niveles aprobadores.

    Acepta un nombre de nivel, un objeto Nivel o un objeto Equipo.
    """
    from .models import Equipo

    if isinstance(valor, Equipo):
        return [n.nombre for n in niveles_aprobador_de_equipo(valor)]
    return [n.nombre for n in cadena_aprobacion(get_nivel(valor))]


def niveles_integrantes_requeridos(equipo):
    """Niveles admitidos como integrantes según la configuración del equipo.

    - solo_inferiores_directos: hijos directos activos del nivel del líder.
    - En caso contrario, se combinan las opciones activas:
      superiores (ancestros), inferiores (descendientes transitivos) y mismo
      nivel. Se excluyen niveles de sistema y se deduplica por pk.
    """
    from .models import Equipo, Nivel

    nivel = _nivel_de_equipo(equipo)
    if nivel is None:
        return []

    if not isinstance(equipo, Equipo):
        return [n for n in Nivel.objects.filter(superior=nivel, activo=True) if not n.es_sistema]

    if equipo.solo_inferiores_directos:
        return [
            n
            for n in Nivel.objects.filter(superior=nivel, activo=True)
            if not n.es_sistema
        ]

    resultado = []
    vistos = set()

    def agregar(niveles):
        for item in niveles:
            if not item.activo or item.es_sistema or item.pk in vistos:
                continue
            vistos.add(item.pk)
            resultado.append(item)

    if equipo.incluye_mismo_nivel:
        agregar([nivel])
    if equipo.incluye_superiores:
        agregar(cadena_aprobacion(nivel))
    if equipo.incluye_inferiores:
        agregar(niveles_subordinados(nivel))

    return resultado


def _ordenar_niveles(niveles):
    """Ordena niveles por jerarquía: raíz primero y desempate por pk desc.

    Las raíces más recientes (pk mayor) quedan primero, de modo que un nivel
    recién creado como superior del tope recibe el número más alto.
    El primer elemento es el nivel de mayor número (mayor jerarquía).
    """
    mapa = {n.pk: n for n in niveles}

    def _profundidad(nivel):
        distancia = 0
        vistos = set()
        actual = nivel
        while actual.superior_id and actual.superior_id in mapa:
            if actual.superior_id in vistos:
                break
            vistos.add(actual.superior_id)
            actual = mapa[actual.superior_id]
            distancia += 1
        return distancia

    return sorted(niveles, key=lambda n: (_profundidad(n), -n.pk))


def niveles_ordenados():
    """Niveles no sistema ordenados de mayor a menor jerarquía."""
    from .models import Nivel

    return _ordenar_niveles(list(Nivel.objects.filter(es_sistema=False)))


def nivel_tope():
    """Nivel de mayor número; recibe los nuevos niveles como superiores.

    Devuelve None si aún no existen niveles jerárquicos.
    """
    ordenados = niveles_ordenados()
    return ordenados[0] if ordenados else None


def renumerar_niveles():
    """Recalcula las etiquetas `NIVEL {n}` de todos los niveles no sistema.

    El número mayor corresponde a la mayor jerarquía. Se ordena por
    profundidad ascendente (raíz primero) y se asignan números de N a 1.
    La actualización se hace en dos pasadas para respetar el nombre único.
    """
    from django.db import transaction

    from .models import Nivel

    with transaction.atomic():
        niveles = list(Nivel.objects.filter(es_sistema=False))
        if not niveles:
            return

        ordenados = _ordenar_niveles(niveles)
        total = len(ordenados)

        for nivel in ordenados:
            nivel.nombre = f"__nivel_tmp_{nivel.pk}"
        Nivel.objects.bulk_update(ordenados, ["nombre"])

        for indice, nivel in enumerate(ordenados):
            nivel.nombre = f"NIVEL {total - indice}"
        Nivel.objects.bulk_update(ordenados, ["nombre"])


def nombre_nivel(nivel):
    """Etiqueta legible de una fase de aprobación."""
    return NOMBRES_ROL.get(nivel, nivel)


def _profundidad_mapa(nivel_id, padres, vistos=None):
    """Profundidad de un nodo usando un mapa id -> superior_id."""
    vistos = vistos or set()
    distancia = 0
    actual = padres.get(nivel_id)
    while actual is not None and actual not in vistos:
        vistos.add(actual)
        distancia += 1
        actual = padres.get(actual)
    return distancia


def _renumeracion_tras_eliminar(nivel):
    """Simula la jerarquía sin `nivel` y devuelve los nombres resultantes.

    Los hijos directos del nivel eliminado pasan a depender de su superior.
    No modifica la base de datos.
    """
    from .models import Nivel

    niveles = list(Nivel.objects.filter(es_sistema=False))
    padres = {n.pk: n.superior_id for n in niveles}

    for hijo in Nivel.objects.filter(superior=nivel):
        padres[hijo.pk] = nivel.superior_id
    padres.pop(nivel.pk, None)

    restantes = [n for n in niveles if n.pk != nivel.pk]
    total = len(restantes)
    ordenados = sorted(
        restantes,
        key=lambda n: (_profundidad_mapa(n.pk, padres), -n.pk),
    )

    nombres = {}
    superiores = {}
    for indice, n in enumerate(ordenados):
        nombres[n.pk] = f"NIVEL {total - indice}"
        superiores[n.pk] = padres.get(n.pk)

    return restantes, nombres, superiores


def previsualizar_eliminacion_nivel(nivel):
    """Resumen de los cambios que produciría eliminar un nivel."""
    from .models import Equipo

    if nivel.es_sistema:
        return {
            "puede_eliminar": False,
            "motivo": "Los niveles de sistema no se pueden eliminar.",
            "usuarios_count": 0,
            "usuarios": [],
            "nivel": {"id": nivel.pk, "nombre": nivel.nombre},
            "niveles_afectados": [],
            "equipos_afectados": [],
        }

    usuarios = list(
        nivel.usuarios.select_related("usuario").all()
    )
    restantes, nombres, superiores = _renumeracion_tras_eliminar(nivel)

    niveles_finales = []
    niveles_afectados = []
    for item in restantes:
        nuevo_nombre = nombres.get(item.pk, item.nombre)
        nuevo_superior = superiores.get(item.pk)
        final = {
            "id": item.pk,
            "nombre_actual": item.nombre,
            "nombre_nuevo": nuevo_nombre,
            "superior_actual": item.superior_id,
            "superior_nuevo": nuevo_superior,
        }
        niveles_finales.append(final)
        if (
            nuevo_nombre != item.nombre
            or nuevo_superior != item.superior_id
        ):
            niveles_afectados.append(final)

    equipos_afectados = []
    for equipo in Equipo.objects.filter(nivel=nivel).select_related("lider"):
        nuevo = None
        if equipo.lider_id:
            try:
                nuevo = nivel_efectivo(equipo.lider)
            except Exception:
                nuevo = None
        if nuevo is None or nuevo.pk == nivel.pk:
            nuevo = nivel.superior
        equipos_afectados.append(
            {
                "id": equipo.pk,
                "nombre": equipo.nombre,
                "nivel_actual": nivel.nombre,
                "nivel_nuevo": (
                    nombres.get(nuevo.pk, nuevo.nombre) if nuevo else None
                ),
            }
        )

    usuarios_data = [
        {
            "id": un.usuario_id,
            "nombre": f"{un.usuario.nombres} {un.usuario.apellidos}".strip(),
            "email": un.usuario.email,
        }
        for un in usuarios
    ]

    puede = not usuarios
    return {
        "puede_eliminar": puede,
        "motivo": (
            None
            if puede
            else f"Hay {len(usuarios)} usuario(s) con este nivel."
        ),
        "usuarios_count": len(usuarios),
        "usuarios": usuarios_data,
        "nivel": {"id": nivel.pk, "nombre": nivel.nombre},
        "nuevo_superior": (
            {
                "id": nivel.superior_id,
                "nombre": nombres.get(
                    nivel.superior_id,
                    nivel.superior.nombre if nivel.superior else None,
                ),
            }
            if nivel.superior_id
            else None
        ),
        "niveles_finales": niveles_finales,
        "niveles_afectados": niveles_afectados,
        "equipos_afectados": equipos_afectados,
    }


def eliminar_nivel(nivel):
    """Elimina un nivel sin usuarios, reasignando su jerarquía.

    Los hijos directos pasan a depender del superior del nivel eliminado y,
    tras borrarlo, se renumeran las etiquetas de todos los niveles.
    """
    from django.db import transaction

    from .models import Equipo, Nivel

    if nivel.es_sistema:
        raise ValueError("Los niveles de sistema no se pueden eliminar.")

    cantidad = nivel.usuarios.count()
    if cantidad:
        raise ValueError(f"Hay {cantidad} usuario(s) con este nivel.")

    resumen = previsualizar_eliminacion_nivel(nivel)

    with transaction.atomic():
        parent = nivel.superior
        Nivel.objects.filter(superior=nivel).update(superior=parent)

        for equipo in Equipo.objects.filter(nivel=nivel).select_related("lider"):
            nuevo = None
            if equipo.lider_id:
                try:
                    nuevo = nivel_efectivo(equipo.lider)
                except Exception:
                    nuevo = None
            if nuevo is None or nuevo.pk == nivel.pk:
                nuevo = parent
            Equipo.objects.filter(pk=equipo.pk).update(nivel=nuevo)

        nivel.delete()
        renumerar_niveles()

    return {
        "detalle": "Nivel eliminado y niveles renumerados.",
        "renombrados": resumen["niveles_afectados"],
    }
