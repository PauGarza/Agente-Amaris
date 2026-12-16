# Línea base manual: Excel vs. bot

Cuánto tarda Pau en contestar 5 preguntas típicas con el Excel, contra el bot. Es la línea base que pide PROYECTO §7 y con la que abre la demo (§10.1, paso 1).

## Cómo medir

1. **Haz una copia del Excel** (`data/raw/inventario_Doterra.xlsx` → p. ej. `Escritorio/copia_linea_base.xlsx`) y trabaja en la copia. `data/raw/` no se toca.
2. Ten la copia abierta en la primera hoja y el cronómetro del celular listo.
3. **Primero el Excel, después el bot**, para que la respuesta del bot no te ayude.
4. Arranca el cronómetro al leer la pregunta y páralo cuando tengas la respuesta completa (la dirías en voz alta o se la mandarías a la clienta).
5. Contesta como lo harías de verdad: si para saber cuánto queda tienes que ir a la caja a ver el frasco, eso cuenta. Anota qué hojas usaste y si tuviste que salir del Excel.
6. Para el bot, mide igual: desde que empiezas a escribir en Telegram hasta que lees la respuesta (en la 5, hasta que aprietas ✅ Confirmar). Si en la 5 no quieres que se guarde, aprieta Cancelar y para el cronómetro ahí.
7. Anota también si la respuesta del Excel coincide con la del bot. Si no coincide, anota los dos números.

## Las 5 preguntas

| # | Pregunta | Qué tienes que hacer en el Excel (aprox.) | Bot (servidor, evals 1 dic) |
|---|---|---|---|
| 1 | ¿Cuánta lavanda tengo? | Hoja *Inventario*: buscar Lavanda. El Excel guarda el tamaño del frasco, no cuánto queda | 2.2 s |
| 2 | ¿Me alcanza para 3 Apapacho? | Hoja *Mezclas*: gotas de cada aceite × 3; por cada aceite, ml que quedan × 16 gotas; ver cuál no alcanza; roll on y coco | 1.8 s |
| 3 | ¿Cuánto me cuesta y cuánto gano con Mazamitla? | Hoja *Desgloce Precios*: costo, precio y ganancia | 1.9 s |
| 4 | ¿Qué me falta comprar? | Hojas *Inventario* y *WishList*: lo que queda poco y cuánto cuesta reponerlo (precios en *Hoja1*) | 1.8 s |
| 5 | Vendí 2 Psoriasis a Daniela, me pagó en efectivo | Hoja *Registro de Cuentas*: agregar el renglón. ¿Descuentas los aceites usados del inventario? Si no lo haces normalmente, anótalo | 2.0 s + confirmar |

## Resultados

Fecha: ____ · Lugar: ____

| # | Excel (min:seg) | Hojas usadas / salí del Excel | Bot en Telegram (seg) | ¿Coinciden? | Notas |
|---|---|---|---|---|---|
| 1 | | | | | |
| 2 | | | | | |
| 3 | | | | | |
| 4 | | | | | |
| 5 | | | | | |
| **Total** | | | | | |
