"""Ejemplo mínimo de estados HTTP y cabeceras en solo lectura."""

ESTADOS_HTTP = {
    200: "OK — La petición se procesó correctamente.",
    400: "Bad Request — La petición tiene datos vacíos o mal formados.",
    404: "Not Found — La ruta solicitada no existe.",
    429: "Too Many Requests — Se superó el límite de consultas por minuto.",
}
