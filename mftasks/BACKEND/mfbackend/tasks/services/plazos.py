"""Plazos de solicitudes.

Las solicitudes congelan sus plazos al momento de crearse
(``fecha_limite_aprobacion`` y ``horas_confirmacion_snapshot``), por lo que
los cambios de configuracion nunca recalculan solicitudes ya existentes.
"""
