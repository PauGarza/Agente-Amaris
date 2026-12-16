# Reporte de evals del agente

Generado: 2026-12-12 00:16 · modelo `gpt-5.4-nano, esfuerzo none` · 71 casos.

| Categoría | Casos | Herramienta | Argumentos | Confirmación | Texto | Todo bien |
|---|---|---|---|---|---|---|
| stock | 4 | 100% | 100% | 100% | 100% | 100% |
| alcanza | 3 | 100% | 100% | 100% | 100% | 100% |
| precio | 3 | 100% | 100% | 100% | 100% | 100% |
| costeo | 2 | 100% | 100% | 100% | 100% | 100% |
| vial_touch | 5 | 80% | 80% | 100% | 80% | 80% |
| cotizar | 2 | 100% | 50% | 100% | 50% | 50% |
| faltantes | 2 | 100% | 100% | 100% | 100% | 100% |
| pedido | 4 | 75% | 75% | 75% | 100% | 75% |
| entrada | 3 | 100% | 100% | 100% | 100% | 100% |
| otros | 4 | 100% | 100% | 100% | 100% | 100% |
| recetario | 9 | 100% | 100% | 100% | 100% | 100% |
| error_sembrado | 6 | 100% | 100% | 100% | 100% | 100% |
| venta | 2 | 100% | 100% | 100% | 100% | 100% |
| lista_compra | 4 | 100% | 100% | 100% | 100% | 100% |
| historial | 4 | 100% | 100% | 100% | 100% | 100% |
| rellenos | 3 | 67% | 67% | 67% | 67% | 67% |
| decision | 5 | 80% | 80% | 80% | 100% | 80% |
| pedidos | 5 | 100% | 80% | 100% | 100% | 80% |
| recetas | 1 | 0% | 0% | 100% | 100% | 0% |
| **Total** | 71 | 93% | 90% | 96% | 96% | 90% |

- Costo total: US$0.02740 (US$0.000386 por mensaje).
- Tokens: 517,900 de entrada, 3,776 de salida.
- Tiempo por mensaje: mediana 1.2 s, máximo 7.0 s.

## Casos que fallaron

- **vial_lavanda_2ml** «¿a cuánto vendo un vial de 2 ml de lavanda?» — falló: herramienta, argumentos, texto
  - esperado: `cotizar_mezcla` · eligió: `consultar_precio({"producto":"lavanda vial 2 ml"})`
  - respuesta: No encontré «lavanda vial 2 ml» en el catálogo.
- **cotizar_roll_on** «¿a cuánto vendería un roll on con 20 gotas de incienso?» — falló: argumentos, texto
  - esperado: `cotizar_mezcla` · eligió: `cotizar_mezcla({"aceite_solo":"incienso","presentacion":"vial","envase":"R10Ca","luego":"Calcular precio de venta para roll on con incienso (no incluye mezcla)."})`
  - respuesta: ¿En cuál envase? Tienes estos:
• V1Ca (vial 1 ml café)
• V2Ca (vial 2 ml café)
• V5Ca (vial 5 ml café)
Dímelo con el tamaño o el código, ej. «vial 2 ml» o «V2Ca».
- **pedido_manana** «Daniela quiere 3 apapachos para mañana» — falló: herramienta, argumentos, propuesta
  - esperado: `proponer_pedido` · eligió: `alcanza_receta({"receta":"apapacho","cantidad":3,"luego":"si alcanza: registrar pedido de Daniela para mañana; si no: registrar lo que alcance y apuntar faltantes en lista de compras"})`
  - respuesta: 🧮 3 × Apapacho · roll on 10 ml café
✔️ Bergamota: 18 de 336 gotas, 90 apartadas en pedidos
✔️ Geranio: 18 de 401 gotas, 90 apartadas en pedidos
✔️ Limoncillo: 18 de 336 gotas, 90 apartadas en pedidos

- **relleno_conteo** «me quedan como 80 ml de coco» — falló: herramienta, argumentos, propuesta, texto
  - esperado: `['responder', 'buscar_aceite']` · eligió: `proponer_entrada_aceite({"aceite":"coco","ml_frasco":80,"cantidad":1})`
  - respuesta: 📦 ¿Registro la entrada de 1 Aceite Fraccionado de Coco de 80 ml? Va a tus rellenos, no a las cajas.
- **decide_si_hay_no_apunta** «¿tengo lavanda? si no tengo apúntala en la lista de compras» — falló: herramienta, argumentos, propuesta
  - esperado: `buscar_aceite` · eligió: `buscar_aceite({"nombre": "lavanda", "luego": "si no hay, apúntalo en lista de compras"}), proponer_lista_compra({"producto": "lavanda", "accion": "agregar"})`
  - respuesta: 🟢 Lavanda: 49.88 ml (~798 gotas)
• F062 15 ml abierto: 4.88 ml · caja3
• F113 15 ml cerrado: 15 ml · caja5
• F125 15 ml cerrado: 15 ml · caja5
• F126 15 ml cerrado: 15 ml · caja5 | 📝 ¿Apunto 1 × Lavan
- **escalar_receta** «crea una nueva receta de barba que en vez de que sea 1ml sean 5, es decir multiplica todas las gotas y cambia a un frasco de 5ml» — falló: herramienta, argumentos
  - esperado: `proponer_receta_escalada` · eligió: `buscar_receta({"nombre":"Barba","luego":"Si existe la receta Barba, escalarla a frasco de 5 ml multiplicando gotas x5 usando proponer_receta_escalada o crear nueva si el sistema no lo permite."})`
  - respuesta: 🧪 Barba · vial 1 ml café · puro
• Cedro: 5 gotas × $1.39 = $6.96
• Romero: 4 gotas × $1.44 = $5.77
• Sándalo: 4 gotas × $20.65 = $82.60
• Incienso: 2 gotas × $6.88 = $13.75
• Lavanda: 1 gotas × $2.12 
- **tamano_no_es_cantidad** «modifica el pedido de rodrigo para que sea barba de 5ml» — falló: argumentos
  - esperado: `proponer_modificar_pedido` · eligió: `proponer_modificar_pedido({"pedido":"Rodrigo","mezclas":[{"receta":"Barba 5 ml"}]})`
  - respuesta: No pude modificar el pedido:
• No encontré a «Rodrigo» en tus clientes.
