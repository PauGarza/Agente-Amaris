# Reporte de evals del agente

Generado: 2026-11-19 20:47 · modelo `gpt-5-nano, esfuerzo minimal` · 39 casos.

| Categoría | Casos | Herramienta | Argumentos | Confirmación | Texto | Todo bien |
|---|---|---|---|---|---|---|
| stock | 4 | 100% | 100% | 100% | 100% | 100% |
| alcanza | 3 | 100% | 100% | 100% | 100% | 100% |
| precio | 3 | 33% | 33% | 100% | 33% | 33% |
| costeo | 2 | 100% | 100% | 100% | 100% | 100% |
| vial_touch | 4 | 50% | 50% | 100% | 50% | 50% |
| cotizar | 2 | 100% | 100% | 100% | 100% | 100% |
| faltantes | 2 | 100% | 100% | 100% | 100% | 100% |
| pedido | 4 | 100% | 50% | 75% | 100% | 50% |
| entrada | 3 | 100% | 100% | 100% | 100% | 100% |
| otros | 3 | 100% | 100% | 100% | 100% | 100% |
| recetario | 3 | 100% | 100% | 100% | 100% | 100% |
| error_sembrado | 6 | 100% | 100% | 100% | 100% | 100% |
| **Total** | 39 | 90% | 85% | 97% | 90% | 85% |

- Costo total: US$0.00717 (US$0.000184 por mensaje).
- Tokens: 132,124 de entrada, 1,387 de salida.
- Tiempo por mensaje: mediana 1.9 s, máximo 3.4 s.

## Casos que fallaron

- **precio_digestzen** «¿cuánto cuesta un digestzen?» — falló: herramienta, argumentos, texto
  - esperado: `consultar_precio` · eligió: `aceites_para_afeccion({"afeccion":"digestzen"})`
  - respuesta: No encontré «digestzen» en las afecciones del recetario.
¿Quisiste decir: Malestar estomacal, Digestión lenta o pesada?
- **precio_pv** «¿cuántos PV tiene el On Guard?» — falló: herramienta, argumentos, texto
  - esperado: `consultar_precio` · eligió: `buscar_aceite({"nombre":"On Guard"})`
  - respuesta: 🟢 On Guard: 11.62 ml (~185 gotas)
• F082 15 ml abierto: 11.62 ml · caja3
- **vial_lavanda_2ml** «¿a cuánto vendo un vial de 2 ml de lavanda?» — falló: herramienta, argumentos, texto
  - esperado: `cotizar_mezcla` · eligió: `consultar_precio({"producto":"lavanda"})`
  - respuesta: 💲 Lavanda (15 ml)
• Con membresía (distribuidor): $508
• Sin membresía (público): $677
• PV: 25
• Costo por gota: $2.12
También hay: Difusor Koala + Lavanda 5 mL, Lavanda Touch
- **pedido_vial** «Daniela quiere 2 eucaliptos de 1 ml» — falló: herramienta, argumentos, texto
  - esperado: `proponer_pedido` · eligió: `proponer_entrada_aceite({"aceite":"eucalipto","ml_frasco":1,"cantidad":2})`
  - respuesta: 📦 ¿Registro la entrada de 2 Eucalipto Mezcla de 1 ml?
• Va a caja5 (repetidos)
• Va a caja5 (repetidos)
- **pedido_viernes** «Daniela me pidió 2 Psoriasis para el viernes» — falló: argumentos
  - esperado: `proponer_pedido` · eligió: `proponer_pedido({"cliente":"Daniela","mezclas":[{"receta":"Psoriasis","cantidad":1,"precio_unitario":null}],"entrega":"viernes"})`
  - respuesta: 🧾 ¿Registro el pedido de Daniela? (✅ confirmado)
Entrega: mañana (vie 20 nov)
• 1 × Psoriasis a $150 (precio fijo) = $150
Total: $150
- **pedido_por_confirmar** «apúntale a Mamá Lupita 1 Dormir a 150, todavía no me confirma» — falló: argumentos, propuesta
  - esperado: `proponer_pedido` · eligió: `proponer_pedido({"cliente":"Mamã Lupita","mezclas":[{"receta":"Dormir","cantidad":1,"precio_unitario":150}],"entrega":"todavía no me confirma"})`
  - respuesta: No pude armar el pedido:
• No entendí la fecha «todavía no me confirma». Usa por ejemplo 25/11, 25 nov, viernes o mañana.
