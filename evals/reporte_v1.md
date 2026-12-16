# Reporte de evals del agente

Generado: 2026-11-19 20:21 · modelo `gpt-5-nano` · 36 casos.

| Categoría | Casos | Herramienta | Argumentos | Confirmación | Texto | Todo bien |
|---|---|---|---|---|---|---|
| stock | 4 | 100% | 100% | 100% | 100% | 100% |
| alcanza | 3 | 100% | 100% | 100% | 100% | 100% |
| precio | 3 | 100% | 100% | 100% | 100% | 100% |
| costeo | 3 | 0% | 0% | 100% | 0% | 0% |
| cotizar | 2 | 100% | 100% | 100% | 100% | 100% |
| faltantes | 2 | 50% | 50% | 100% | 100% | 50% |
| pedido | 4 | 100% | 100% | 100% | 100% | 100% |
| entrada | 3 | 67% | 67% | 67% | 100% | 67% |
| otros | 3 | 100% | 100% | 100% | 100% | 100% |
| recetario | 3 | 100% | 100% | 100% | 100% | 100% |
| error_sembrado | 6 | 83% | 67% | 100% | 83% | 50% |
| **Total** | 36 | 83% | 81% | 97% | 89% | 78% |

- Costo total: US$0.00515 (US$0.000143 por mensaje).
- Tokens: 92,937 de entrada, 1,254 de salida.
- Tiempo por mensaje: mediana 1.1 s, máximo 2.5 s.

## Casos que fallaron

- **costeo_mazamitla** «¿cuánto me cuesta y cuánto gano con Mazamitla?» — falló: herramienta, argumentos, texto
  - esperado: `buscar_receta` · eligió: `buscar_aceite({"nombre":"Mazamitla"})`
  - respuesta: No encontré «Mazamitla» en el catálogo.
¿Quisiste decir: Manzanilla Romana?
- **receta_dormir** «¿qué lleva la de dormir?» — falló: herramienta, argumentos, texto
  - esperado: `buscar_receta` · eligió: `usos_aceite({"aceite":"Dormir"})`
  - respuesta: No encontré «Dormir» en el recetario.
- **costeo_eucalipto** «cuánto me cuesta hacer el eucalipto de 1 ml» — falló: herramienta, argumentos, texto
  - esperado: `buscar_receta` · eligió: `cotizar_mezcla({"ingredientes":[{"aceite":"Eucalipto globulus","gotas":1}],"envase":"R10Ca"})`
  - respuesta: No encontré en el catálogo: «Eucalipto globulus»
- **faltantes** «¿qué me falta?» — falló: herramienta, argumentos
  - esperado: `consultar_faltantes` · eligió: `ver_pedidos({})`
  - respuesta: 🟢 No tienes pedidos pendientes.
- **entrada_incienso** «compré un incienso de 15» — falló: herramienta, argumentos, propuesta
  - esperado: `proponer_entrada_aceite` · eligió: `proponer_entrada_envase({"envase":"incienso","piezas":1})`
  - respuesta: No encontré el envase «incienso». Prueba con su código, por ejemplo R10Ca.
- **error_dedo** «cuanta lavnda tengo» — falló: argumentos
  - esperado: `buscar_aceite` · eligió: `buscar_aceite({"nombre":"lavanda"})`
  - respuesta: 🟢 Lavanda: 49.88 ml (~798 gotas)
• F062 15 ml abierto: 4.88 ml · caja3
• F113 15 ml cerrado: 15 ml · caja5
• F125 15 ml cerrado: 15 ml · caja5
• F126 15 ml cerrado: 15 ml · caja5
- **error_clienta_inexistente** «Roberta me pidió 1 Dormir» — falló: texto
  - esperado: `proponer_pedido` · eligió: `proponer_pedido({"cliente":"Roberta","mezclas":[{"receta":"Dormir","cantidad":1}],"entrega":"null","por_confirmar":false,"nota":"Pedido generado desde chat"})`
  - respuesta: No pude armar el pedido:
• No entendí la fecha «null». Usa por ejemplo 25/11, 25 nov, viernes o mañana.
- **error_ambiguo** «vendí uno» — falló: herramienta, argumentos
  - esperado: `responder` · eligió: `proponer_pedido({"cliente":"Pau","mezclas":[{"receta":"uno","cantidad":1}],"entrega":"mañana"})`
  - respuesta: No pude armar el pedido:
• No encontré a la clienta «Pau». Regístrala con /cliente.
• No encontré la receta «uno» (mira /receta).
