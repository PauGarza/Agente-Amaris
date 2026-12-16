# Reporte de evals del agente

Generado: 2026-11-19 20:23 · modelo `gpt-5-nano` · 36 casos.

| Categoría | Casos | Herramienta | Argumentos | Confirmación | Texto | Todo bien |
|---|---|---|---|---|---|---|
| stock | 4 | 100% | 100% | 100% | 100% | 100% |
| alcanza | 3 | 100% | 100% | 100% | 100% | 100% |
| precio | 3 | 100% | 100% | 100% | 100% | 100% |
| costeo | 3 | 67% | 67% | 100% | 67% | 67% |
| cotizar | 2 | 100% | 100% | 100% | 100% | 100% |
| faltantes | 2 | 100% | 100% | 100% | 100% | 100% |
| pedido | 4 | 100% | 100% | 75% | 100% | 75% |
| entrada | 3 | 100% | 100% | 100% | 100% | 100% |
| otros | 3 | 100% | 100% | 100% | 100% | 100% |
| recetario | 3 | 100% | 100% | 100% | 100% | 100% |
| error_sembrado | 6 | 100% | 100% | 100% | 100% | 100% |
| **Total** | 36 | 97% | 97% | 97% | 97% | 94% |

- Costo total: US$0.00611 (US$0.000170 por mensaje).
- Tokens: 112,076 de entrada, 1,275 de salida.
- Tiempo por mensaje: mediana 2.0 s, máximo 3.3 s.

## Casos que fallaron

- **costeo_eucalipto** «cuánto me cuesta hacer el eucalipto de 1 ml» — falló: herramienta, argumentos, texto
  - esperado: `buscar_receta` · eligió: `buscar_aceite({"nombre":"Eucalipto vial 1 ml"})`
  - respuesta: No encontré «Eucalipto vial 1 ml» en el catálogo.
¿Quisiste decir: Eucalipto Limón, Eucalipto Mezcla?
- **pedido_por_confirmar** «apúntale a Mamá Lupita 1 Dormir a 150, todavía no me confirma» — falló: propuesta
  - esperado: `proponer_pedido` · eligió: `proponer_pedido({"cliente":"Mam&aacute; Lupita","mezclas":[{"receta":"Dormir","cantidad":1,"precio_unitario":150}],"entrega":null,"por_confirmar":true})`
  - respuesta: No pude armar el pedido:
• No encontré a la clienta «Mam&amp;aacute; Lupita». ¿Quisiste decir: Mamá Lupita?
