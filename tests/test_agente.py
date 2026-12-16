import json
from types import SimpleNamespace

from pydantic import BaseModel

from amaris.agente import completar_con_mensaje
from amaris.modelos import CotizarEntrada


def test_tamano_del_vial_sale_del_mensaje_si_el_llm_lo_olvida():
    entrada = CotizarEntrada(aceite_solo="eucalipto", presentacion="vial")
    assert completar_con_mensaje(entrada, "cuánto me cuesta el eucalipto de 1 ml").envase == "vial 1 ml"


def test_sin_tamano_claro_no_se_adivina():
    entrada = CotizarEntrada(aceite_solo="menta", presentacion="vial")
    assert completar_con_mensaje(entrada, "cotízame un vial de menta").envase == "R10Ca"
    assert completar_con_mensaje(entrada, "vial de 1 ml o de 2 ml de menta").envase == "R10Ca"


def test_touch_y_mezclas_no_se_tocan():
    touch = CotizarEntrada(aceite_solo="lavanda", presentacion="touch")
    assert completar_con_mensaje(touch, "touch de lavanda de 10 ml") == touch
    mezcla = CotizarEntrada(ingredientes=[{"aceite": "lavanda", "gotas": 10}], envase="vial 5 ml")
    assert completar_con_mensaje(mezcla, "lavanda 10 en vial 5 ml") == mezcla


def test_historial_desde_la_bitacora():
    from amaris.agente import MAX_HISTORIAL, armar_historial
    filas = [{"mensaje": "¿cuánta lavanda tengo?",
              "tool_calls": [{"herramienta": "buscar_aceite", "argumentos": '{"nombre":"lavanda"}'}]},
             {"mensaje": "hola", "tool_calls": None}]
    historial = armar_historial(filas)
    assert historial[0] == {"role": "user", "content": "¿cuánta lavanda tengo?"}
    assert historial[1]["content"] == '[Usé buscar_aceite({"nombre":"lavanda"})]'
    assert historial[3]["content"] == "[No respondí]"
    assert len(armar_historial(filas * 5)) == MAX_HISTORIAL


def test_historial_acepta_argumentos_como_diccionario():
    from amaris.agente import armar_historial
    filas = [{"mensaje": "x", "tool_calls": [{"herramienta": "alcanza_receta", "argumentos": {"receta": "apapacho"}}]}]
    assert "alcanza_receta" in armar_historial(filas)[1]["content"]
    assert '"receta": "apapacho"' in armar_historial(filas)[1]["content"]


def test_historial_incluye_lo_que_vio_pau():
    from amaris.agente import armar_historial
    filas = [{"mensaje": "apunta ricino", "tool_calls": [{"herramienta": "proponer_entrada_aceite", "argumentos": "{}"}],
              "respuesta": "No encontré «aceite de ricino» en el catálogo."}]
    assert armar_historial(filas)[1]["content"] == ("[Usé proponer_entrada_aceite({}) → Pau vio: "
                                                    "«No encontré «aceite de ricino» en el catálogo.»]")


def test_resumen_de_respuesta_con_sus_renglones_sin_html():
    from amaris.agente import LARGO_RESPUESTA, Resultado, resumen_respuesta
    r = Resultado(textos=["\n<b>Aceites para Verrugas</b>\n🟢 Árbol de Té (3)\n\n🟢 Clavo (1)"], propuestas=[])
    assert resumen_respuesta(r) == "Aceites para Verrugas | 🟢 Árbol de Té (3) | 🟢 Clavo (1)"
    assert len(resumen_respuesta(Resultado(textos=["x" * 1000]))) == LARGO_RESPUESTA
    assert resumen_respuesta(Resultado()) is None
    assert resumen_respuesta(None) is None


def test_correccion_y_herramienta_anterior():
    from amaris.agente import armar_historial, es_correccion, llamadas_anteriores, repite_llamada
    assert es_correccion("No, aceite de ricino para hacer la mezcla de pestañas")
    assert es_correccion("no era eso") and es_correccion("Nel")
    assert not es_correccion("notifica a Ana") and not es_correccion("¿cuánta lavanda tengo?")
    historial = armar_historial([{"mensaje": "apunta ricino", "respuesta": "No encontré",
                                  "tool_calls": [{"herramienta": "proponer_entrada_aceite",
                                                  "argumentos": '{"aceite":"aceite de ricino"}'}]}])
    anteriores = llamadas_anteriores(historial)
    assert anteriores == [("proponer_entrada_aceite", {"aceite": "aceite de ricino"})]
    assert repite_llamada("proponer_entrada_aceite", '{"aceite": "aceite de ricino"}', anteriores)
    assert not repite_llamada("proponer_lista_compra", '{"producto": "ricino"}', anteriores)
    assert llamadas_anteriores([]) == []


def test_correccion_de_un_dato_deja_la_misma_herramienta():
    """Caso real del 24 nov: «ya no voy a comprar roll on transparentes» → R10Ca → «No, … son R10Tr»."""
    from amaris.agente import armar_historial, llamadas_anteriores, repite_llamada
    historial = armar_historial([
        {"mensaje": "Ya no voy a comprar roll on transparentes",
         "respuesta": "¿Ya no vas a comprar roll on 10 ml café (R10Ca)?",
         "tool_calls": [{"herramienta": "proponer_cambio_envase",
                         "argumentos": '{"envase":"roll on transparent","se_compra":false}'},
                        {"herramienta": "consultar_faltantes", "argumentos": "{}"}]}])
    anteriores = llamadas_anteriores(historial)
    assert [n for n, _ in anteriores] == ["proponer_cambio_envase", "consultar_faltantes"]
    assert not repite_llamada("proponer_cambio_envase", '{"envase":"R10Tr","se_compra":false}', anteriores)
    assert repite_llamada("proponer_cambio_envase", '{"se_compra": false, "envase": "roll on transparent"}',
                          anteriores)


def test_textos_de_incluye_vistas_con_botones():
    from amaris.agente import Resultado, resumen_respuesta, textos_de
    r = Resultado(textos=["uno"], interactivas=[("ver_pedidos", None, "🧪 <b>Mezclas por hacer</b>")],
                  propuestas=[("pedido", None, "tres")])
    assert textos_de(r) == ["uno", "🧪 <b>Mezclas por hacer</b>", "tres"]
    assert resumen_respuesta(Resultado(interactivas=[("ver_pedidos", None, "🟢 No tienes pedidos")])) == \
        "🟢 No tienes pedidos"


# ---------- Ciclo del agente con un LLM falso (sin red ni base) ----------


class MensajeFalso(SimpleNamespace):
    def model_dump(self, exclude_none=True):
        return {"role": "assistant", "tool_calls": [
            {"id": l.id, "type": "function", "function": {"name": l.function.name, "arguments": l.function.arguments}}
            for l in self.tool_calls or []]}


def llamada_falsa(id_, nombre, argumentos):
    return SimpleNamespace(id=id_, function=SimpleNamespace(name=nombre, arguments=json.dumps(argumentos)))


def respuesta_falsa(*llamadas, contenido=None):
    mensaje = MensajeFalso(tool_calls=list(llamadas) or None, content=contenido)
    return SimpleNamespace(usage=SimpleNamespace(prompt_tokens=100, completion_tokens=10),
                           choices=[SimpleNamespace(message=mensaje)])


class EntradaReceta(BaseModel):
    receta: str
    cantidad: int = 1


def preparar(monkeypatch, guion):
    """Reemplaza el LLM por un guion de respuestas y las herramientas por versiones sin base de datos."""
    import amaris.agente as agente
    pedidas = []

    class Completions:
        def create(self, **kwargs):
            pedidas.append({"tool_choice": kwargs["tool_choice"], "mensajes": list(kwargs["messages"])})
            return guion.pop(0)

    monkeypatch.setattr(agente, "OpenAI", lambda **_: SimpleNamespace(chat=SimpleNamespace(completions=Completions())))
    monkeypatch.setattr(agente, "recetas_activas", lambda c: ["Apapacho"])
    ejecutadas = []

    def alcanza(c, e):
        ejecutadas.append(("alcanza_receta", e.cantidad))
        return "🔴 <b>No te alcanza</b>. Falta Arborvitae." if e.cantidad > 18 else "🟢 <b>Sí te alcanza</b>."

    def pedido(c, e):
        ejecutadas.append(("proponer_pedido", e.cantidad))
        return "Pedido de Daniela"

    monkeypatch.setitem(agente.POR_NOMBRE, "alcanza_receta",
                        agente.Herramienta("alcanza_receta", "", EntradaReceta, alcanza, lambda r: r))
    monkeypatch.setitem(agente.POR_NOMBRE, "proponer_pedido",
                        agente.Herramienta("proponer_pedido", "", EntradaReceta, pedido, lambda r: r, "pedido"))
    config = SimpleNamespace(openai_api_key="x", llm_base_url="x", llm_model="x", llm_esfuerzo="low",
                             llm_usd_millon_entrada=0.05, llm_usd_millon_salida=0.40)
    return agente, config, pedidas, ejecutadas


def test_sin_plan_es_una_sola_vuelta(monkeypatch):
    guion = [respuesta_falsa(llamada_falsa("a", "alcanza_receta", {"receta": "apapacho", "cantidad": 3}))]
    agente, config, pedidas, ejecutadas = preparar(monkeypatch, guion)
    resultado = agente.atender(None, config, "¿me alcanza para 3 apapacho?", [])
    assert len(pedidas) == 1 and pedidas[0]["tool_choice"] == "required"
    assert ejecutadas == [("alcanza_receta", 3)]
    assert resultado.textos == ["🟢 <b>Sí te alcanza</b>."]


def test_con_plan_ve_el_resultado_y_decide(monkeypatch):
    guion = [respuesta_falsa(llamada_falsa("a", "alcanza_receta",
                                           {"receta": "apapacho", "cantidad": 3, "luego": "si alcanza: pedido"})),
             respuesta_falsa(llamada_falsa("b", "proponer_pedido", {"receta": "apapacho", "cantidad": 3}))]
    agente, config, pedidas, ejecutadas = preparar(monkeypatch, guion)
    resultado = agente.atender(None, config, "si me alcanza para 3 apapacho apúntaselos a Daniela", [])
    assert ejecutadas == [("alcanza_receta", 3), ("proponer_pedido", 3)]
    visto = pedidas[1]["mensajes"][-1]
    assert visto["role"] == "tool" and "Sí te alcanza" in visto["content"] and "<b>" not in visto["content"]
    assert "si alcanza: pedido" in visto["content"]
    assert [p["tool_choice"] for p in pedidas] == ["required", "auto"]
    assert [t for t, _, _ in resultado.propuestas] == ["pedido"]
    assert resultado.textos == ["🟢 <b>Sí te alcanza</b>."]


def test_con_plan_puede_decidir_no_proponer(monkeypatch):
    guion = [respuesta_falsa(llamada_falsa("a", "alcanza_receta",
                                           {"receta": "apapacho", "cantidad": 500, "luego": "si alcanza: pedido"})),
             respuesta_falsa(llamada_falsa("b", "responder", {"texto": "No alcanza: falta Arborvitae."}))]
    agente, config, pedidas, ejecutadas = preparar(monkeypatch, guion)
    resultado = agente.atender(None, config, "si me alcanza para 500 apapacho apúntaselos a Daniela", [])
    assert ejecutadas == [("alcanza_receta", 500)]
    assert not resultado.propuestas
    assert resultado.textos[-1] == "No alcanza: falta Arborvitae."


def test_no_repite_una_consulta_ya_hecha(monkeypatch):
    consulta = {"receta": "apapacho", "cantidad": 3, "luego": "si alcanza: pedido"}
    guion = [respuesta_falsa(llamada_falsa("a", "alcanza_receta", consulta)),
             respuesta_falsa(llamada_falsa("b", "alcanza_receta", {**consulta, "luego": "otra vez"}))]
    agente, config, pedidas, ejecutadas = preparar(monkeypatch, guion)
    resultado = agente.atender(None, config, "si me alcanza para 3 apapacho apúntaselos a Daniela", [])
    assert ejecutadas == [("alcanza_receta", 3)]
    assert len(resultado.textos) == 1 and len(pedidas) == 2


def test_las_vueltas_tienen_tope(monkeypatch):
    guion = [respuesta_falsa(llamada_falsa(str(i), "alcanza_receta",
                                           {"receta": "apapacho", "cantidad": i + 1, "luego": "ver"}))
             for i in range(10)]
    agente, config, pedidas, ejecutadas = preparar(monkeypatch, guion)
    agente.atender(None, config, "revisa todo y apunta lo que falte", [])
    assert len(pedidas) == agente.MAX_VUELTAS


def test_el_plan_solo_se_ofrece_en_consultas():
    from amaris.agente import CAMPO_LUEGO, definiciones
    por_nombre = {d["function"]["name"]: d["function"]["parameters"]["properties"] for d in definiciones()}
    assert CAMPO_LUEGO in por_nombre["alcanza_receta"] and CAMPO_LUEGO in por_nombre["consultar_faltantes"]
    assert CAMPO_LUEGO not in por_nombre["proponer_pedido"] and CAMPO_LUEGO not in por_nombre["responder"]


def test_el_plan_no_cuenta_para_la_correccion():
    from amaris.agente import repite_llamada
    anteriores = [("alcanza_receta", {"receta": "apapacho", "cantidad": 3})]
    assert repite_llamada("alcanza_receta", '{"receta": "apapacho", "cantidad": 3, "luego": "x"}', anteriores)


def test_condicion_mas_accion():
    from amaris.agente import pide_algo_condicional
    assert pide_algo_condicional("si me alcanza para 3 apapacho apúntaselos a Daniela")
    assert pide_algo_condicional("revisa si me alcanza para 20 apapacho y si no, apunta lo que falte")
    assert pide_algo_condicional("¿tengo lavanda? si no tengo agrégala a la lista")
    assert not pide_algo_condicional("¿me alcanza para 3 apapacho para Daniela?")
    assert not pide_algo_condicional("apunta que tengo que comprar ricino")
    assert not pide_algo_condicional("¿sí me alcanza?")


def test_red_de_seguridad_si_el_llm_no_pone_plan(monkeypatch):
    guion = [respuesta_falsa(llamada_falsa("a", "alcanza_receta", {"receta": "apapacho", "cantidad": 3})),
             respuesta_falsa(llamada_falsa("b", "proponer_pedido", {"receta": "apapacho", "cantidad": 3}))]
    agente, config, pedidas, ejecutadas = preparar(monkeypatch, guion)
    resultado = agente.atender(None, config, "si me alcanza para 3 apapacho apúntaselos a Daniela", [])
    assert ejecutadas == [("alcanza_receta", 3), ("proponer_pedido", 3)]
    assert resultado.llamadas[0]["plan"] == "codigo"
    assert "apúntaselos a Daniela" in pedidas[1]["mensajes"][-1]["content"]


def test_plan_ignorado_si_pau_solo_pregunta(monkeypatch):
    guion = [respuesta_falsa(llamada_falsa("a", "alcanza_receta",
                                           {"receta": "apapacho", "cantidad": 3, "luego": "proponer pedido"})),
             respuesta_falsa(llamada_falsa("b", "proponer_pedido", {"receta": "apapacho", "cantidad": 3}))]
    agente, config, pedidas, ejecutadas = preparar(monkeypatch, guion)
    resultado = agente.atender(None, config, "¿me alcanza para 3 apapacho?", [])
    assert len(pedidas) == 1 and ejecutadas == [("alcanza_receta", 3)]
    assert resultado.llamadas[0]["plan"] == "ignorado" and not resultado.propuestas


def test_sin_nulos_limpia_texto_listas_y_diccionarios():
    from amaris.agente import sin_nulos
    nul = chr(0)
    assert sin_nulos(f"ho{nul}la") == "hola"
    assert sin_nulos([{"argumentos": f"{{\"a\": \"b{nul}\"}}", "n": 1}]) == [{"argumentos": '{"a": "b"}', "n": 1}]
    assert sin_nulos(None) is None
