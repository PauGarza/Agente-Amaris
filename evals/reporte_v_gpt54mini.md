# Reporte de evals del agente

Generado: 2026-12-11 18:21 · modelo `gpt-5.4-mini, esfuerzo none` · 71 casos.

| Categoría | Casos | Herramienta | Argumentos | Confirmación | Texto | Todo bien |
|---|---|---|---|---|---|---|
| stock | 4 | 100% | 100% | 100% | 100% | 100% |
| alcanza | 3 | 100% | 100% | 100% | 100% | 100% |
| precio | 3 | 100% | 100% | 100% | 100% | 100% |
| costeo | 2 | 100% | 100% | 100% | 100% | 100% |
| vial_touch | 5 | 100% | 100% | 100% | 100% | 100% |
| cotizar | 2 | 100% | 100% | 100% | 100% | 100% |
| faltantes | 2 | 100% | 100% | 100% | 100% | 100% |
| pedido | 4 | 100% | 100% | 100% | 100% | 100% |
| entrada | 3 | 100% | 100% | 100% | 100% | 100% |
| otros | 4 | 100% | 100% | 100% | 100% | 100% |
| recetario | 9 | 100% | 100% | 100% | 100% | 100% |
| error_sembrado | 6 | 83% | 83% | 100% | 83% | 83% |
| venta | 2 | 100% | 100% | 100% | 100% | 100% |
| lista_compra | 4 | 100% | 100% | 100% | 100% | 100% |
| historial | 4 | 100% | 100% | 100% | 100% | 100% |
| rellenos | 3 | 100% | 100% | 100% | 100% | 100% |
| decision | 5 | 100% | 100% | 80% | 100% | 80% |
| pedidos | 5 | 100% | 80% | 100% | 100% | 80% |
| recetas | 1 | 100% | 100% | 100% | 100% | 100% |
| **Total** | 71 | 99% | 97% | 99% | 99% | 96% |

- Costo total: US$0.39321 (US$0.005538 por mensaje).
- Tokens: 509,610 de entrada, 2,446 de salida.
- Tiempo por mensaje: mediana 2.3 s, máximo 6.6 s.

## Casos que fallaron

- **error_receta_inexistente** «¿me alcanza para 2 Calma Total?» — falló: herramienta, argumentos, texto
  - esperado: `alcanza_receta` · eligió: `responder({"texto":"No ubico esa receta en tu recetario guardado. ¿Cómo se llama exactamente o cómo la tienes registrada?"})`
  - respuesta: No ubico esa receta en tu recetario guardado. ¿Cómo se llama exactamente o cómo la tienes registrada?
- **decide_apunta_lo_que_falta** «revisa si me alcanza para 20 apapacho y si no, apunta en la lista lo que falte» — falló: propuesta
  - esperado: `alcanza_receta` · eligió: `alcanza_receta({"receta":"apapacho","cantidad":20,"luego":"si falta algo: apuntarlo en la lista de compras"}), proponer_lista_compra({"producto": "Arborvitae (Árbol de la Vida)"}), responder({"texto": "No te alcanza para 20; con lo que tienes salen 3. Ya apunté lo que falta en la lista de compras."})`
  - respuesta: 🧮 20 × Apapacho · roll on 10 ml café
✔️ Bergamota: 120 de 336 gotas, 90 apartadas en pedidos
✔️ Geranio: 120 de 401 gotas, 90 apartadas en pedidos
✔️ Limoncillo: 120 de 336 gotas, 90 apartadas en pedi
- **tamano_no_es_cantidad** «modifica el pedido de rodrigo para que sea barba de 5ml» — falló: argumentos
  - esperado: `proponer_modificar_pedido` · eligió: `proponer_modificar_pedido({"pedido":"Rodrigo","mezclas":[{"receta":"Barba 5 ml"}]})`
  - respuesta: No pude modificar el pedido:
• No encontré a «Rodrigo» en tus clientes.
