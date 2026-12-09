import json

import httpx
import pytest

from services.common import DESTINO_PRUEBA, RESEND_URL, Context

pytestmark = pytest.mark.asyncio


def contexto(tmp_path, respuesta, clave="re_prueba"):
    llamadas = []

    def manejar(request):
        llamadas.append(request)
        return respuesta(request)

    ctx = Context(
        "clients",
        tmp_path,
        {
            "incoming": {},
            "outgoing": {},
            **({"resend_api_key": clave} if clave else {}),
        },
    )
    ctx.initialize()
    ctx.http = httpx.AsyncClient(transport=httpx.MockTransport(manejar))
    return ctx, llamadas


def correo(ctx, id):
    with ctx.read() as db:
        return dict(db.execute("SELECT * FROM correos WHERE id=?", (id,)).fetchone())


async def test_sin_clave_el_correo_queda_simulado(tmp_path):
    ctx, llamadas = contexto(tmp_path, lambda r: httpx.Response(200), clave=None)
    with ctx.transaction() as db:
        assert (
            ctx.message(db, "m1", "ana@fitexpress.test", "Asunto", "Hola") == "simulado"
        )
    assert await ctx.enviar_correos() == []
    assert llamadas == []
    assert correo(ctx, "m1")["estado"] == "simulado"


async def test_con_clave_envia_por_resend_y_redirige_dominios_de_prueba(tmp_path):
    ctx, llamadas = contexto(
        tmp_path, lambda r: httpx.Response(200, json={"id": "prov-1"})
    )
    with ctx.transaction() as db:
        assert (
            ctx.message(db, "m1", "ana@fitexpress.test", "Asunto", "Hola")
            == "pendiente"
        )
        ctx.message(db, "m2", "persona@dominio.cl", "Otro", "<!doctype html><p>x</p>")
    assert sorted(await ctx.enviar_correos()) == ["m1", "m2"]
    cuerpos = {r.headers["Idempotency-Key"]: json.loads(r.content) for r in llamadas}
    assert all(str(r.url) == RESEND_URL for r in llamadas)
    assert all(r.headers["Authorization"] == "Bearer re_prueba" for r in llamadas)
    assert cuerpos["m1"]["to"] == [DESTINO_PRUEBA] and cuerpos["m1"]["text"] == "Hola"
    assert cuerpos["m2"]["to"] == ["persona@dominio.cl"] and "html" in cuerpos["m2"]
    fila = correo(ctx, "m1")
    assert (fila["estado"], fila["proveedor_id"], fila["destino_real"]) == (
        "enviado",
        "prov-1",
        DESTINO_PRUEBA,
    )
    assert await ctx.enviar_correos() == []


async def test_un_fallo_reintenta_y_al_quinto_queda_fallido(tmp_path):
    ctx, llamadas = contexto(tmp_path, lambda r: httpx.Response(503))
    with ctx.transaction() as db:
        ctx.message(db, "m1", "ana@fitexpress.test", "Asunto", "Hola")
    for intento in range(1, 6):
        assert await ctx.enviar_correos() == []
        fila = correo(ctx, "m1")
        assert fila["intentos"] == intento
        assert fila["estado"] == ("fallido" if intento == 5 else "pendiente")
    assert fila["error"] == "HTTP 503"
    assert len(llamadas) == 5
