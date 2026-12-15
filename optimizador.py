"""Reparto de trabajos entre trabajadores con OR-Tools (problema VRP)."""

from dataclasses import dataclass

from ortools.constraint_solver import pywrapcp, routing_enums_pb2

PENALIZACION_SIN_ASIGNAR = 1_000_000


@dataclass
class Parada:
    nodo: int  # índice en la matriz (0 es la base)
    llegada: int  # minutos desde el inicio de la jornada


@dataclass
class Ruta:
    paradas: list[Parada]
    fin: int  # minutos desde el inicio hasta terminar (en la base o en la última parada)


def optimizar(
    matriz: list[list[int]],
    servicio: list[int],
    n_trabajadores: int,
    jornada: int,
    volver_a_base: bool = True,
    segundos: int = 10,
) -> tuple[list[Ruta], list[int]] | None:
    """Reparte los nodos 1..n entre los trabajadores, que salen del nodo 0.

    El tiempo de cada tramo es el trabajo en el origen más el viaje al destino.
    Se minimiza el tiempo total de todos los trabajadores (como el tiempo de
    trabajo es fijo, en la práctica se minimiza el tiempo de desplazamiento),
    sin que ninguna ruta pase de la jornada. No se igualan las jornadas: puede
    que un trabajador acabe antes que otro o que no salga. Si algún trabajo no
    cabe en ninguna jornada se deja sin asignar en lugar de fallar.
    """
    manager = pywrapcp.RoutingIndexManager(len(matriz), n_trabajadores, 0)
    routing = pywrapcp.RoutingModel(manager)

    def tiempo(i, j):
        a, b = manager.IndexToNode(i), manager.IndexToNode(j)
        if b == 0 and not volver_a_base:
            return servicio[a]
        return servicio[a] + matriz[a][b]

    cb = routing.RegisterTransitCallback(tiempo)
    routing.SetArcCostEvaluatorOfAllVehicles(cb)
    routing.AddDimension(cb, 0, jornada, True, "Tiempo")
    dim = routing.GetDimensionOrDie("Tiempo")

    for nodo in range(1, len(matriz)):
        routing.AddDisjunction([manager.NodeToIndex(nodo)], PENALIZACION_SIN_ASIGNAR)

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    params.time_limit.seconds = segundos

    sol = routing.SolveWithParameters(params)
    if sol is None:
        return None

    rutas, visitados = [], set()
    for v in range(n_trabajadores):
        i = sol.Value(routing.NextVar(routing.Start(v)))
        paradas = []
        while not routing.IsEnd(i):
            nodo = manager.IndexToNode(i)
            paradas.append(Parada(nodo, sol.Value(dim.CumulVar(i))))
            visitados.add(nodo)
            i = sol.Value(routing.NextVar(i))
        rutas.append(Ruta(paradas, sol.Value(dim.CumulVar(i)) if paradas else 0))

    sin_asignar = [n for n in range(1, len(matriz)) if n not in visitados]
    return rutas, sin_asignar
