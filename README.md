# Amaris Pociones · agente de inventario y recetas

Amaris Pociones es un negocio pequeño de mezclas de aceites esenciales (roll-ons, viales y mezclas para difusor). Todo vivía en un Excel: inventario de aceites y envases, recetas, costos y ventas, y las gotas, la dilución y lo que faltaba comprar se calculaban a mano.

Este proyecto convierte ese Excel en un **agente que se usa desde Telegram**. La dueña escribe en lenguaje natural («¿me alcanza para 3 Apapacho?», «vendí 2 Psoriasis en efectivo», «¿qué me falta?») y el agente consulta y actualiza una base de datos en Supabase.

> **El LLM interpreta, el código calcula, la dueña confirma.**
>
> El modelo solo elige qué herramienta usar y con qué argumentos. Gotas, ml, costos y precios los calcula Python; ningún número de la respuesta sale del modelo. Nada se escribe en la base sin que ella apriete **Confirmar**.

Proyecto final del curso ZEO · ITAM, otoño 2026. Las diapositivas del video están en [presentacion/presentacion_final.html](presentacion/presentacion_final.html) (se abren en el navegador).

---

## Qué sabe hacer

| Pide… | El agente… | ¿Escribe? |
|---|---|---|
| «¿Cuánta lavanda tengo?» | Stock en ml, gotas y frascos, y en qué caja está cada frasco | No |
| «¿Me alcanza para 3 Apapacho?» | Gotas por aceite, envases y relleno de coco contra lo que hay; dice qué falta | No |
| «¿Cuánto cuesta y cuánto gano con Mazamitla?» | Costeo con la lista de precios vigente y margen; avisa si el precio queda debajo del costo | No |
| «Cotízame lavanda 10, menta 5 en vial de 5 ml» · «Touch de lavanda» | Cotiza mezclas libres y las presentaciones de un solo aceite (vial puro o roll-on diluido) | No |
| «¿Qué me falta?» | Lo que está bajo el umbral, la lista de compras y el costo total de reponerlo | No |
| «¿Qué hay para el insomnio?» · «¿Para qué sirve la menta?» | Busca en el recetario de referencia (1,741 recetas de 49 documentos) con sus precauciones | No |
| «¿La lavanda es segura para perros?» · «¿Qué aporta cada aceite de Dormir?» | Advertencias por grupo (bebés, embarazo, mascotas, sol) y propiedades de cada aceite, según el recetario | No |
| «Vendí 2 Psoriasis a Ana, pagó en efectivo» | Registra la venta y descuenta aceites, envases y relleno | Sí, con confirmación |
| «Pedido de Ana: 2 Dormir para el viernes» | Pedidos con mezclas por hacer, entregas y pagos parciales | Sí, con confirmación |
| «Cambia el pedido de Ana: que sean 3» · «Barba en 5 ml» | Modifica un pedido existente o guarda una receta en otro tamaño | Sí, con confirmación |
| «Llegó lavanda 15 ml ×2» · «Apunta aceite de ricino» | Entradas de stock, acomodo en cajas, lista de compras, clientes y recetas nuevas | Sí, con confirmación |
| «Si me alcanza para 3 Apapacho, apúntaselos a Ana para el viernes» | Consulta, ve el resultado y decide el siguiente paso: propone el pedido o dice qué falta | Sí, con confirmación |
| *(automático, lunes 8:00)* | Reporte semanal con los pedidos pendientes y los faltantes con costo | No |

Además hay un **panel web de solo lectura** (Streamlit, con contraseña) para verlo todo como en el Excel: inventario (aceites, frascos por caja, envases, rellenos), qué falta por comprar, pedidos activos, lo que entró y salió en dinero y en especie por mes, y buscadores de recetas, afecciones y aceites.

Todo también existe como comando fijo, sin LLM (`/stock lavanda`, `/alcanza apapacho 3`, `/faltantes`, `/venta …`, `/ayuda` para la lista completa). Sirve para probar sin gastar tokens y como respaldo.

---

## Cómo funciona

```mermaid
flowchart LR
    U["Dueña<br/>Telegram"] <--> B["Bot<br/>python-telegram-bot<br/>(webhook en Modal)"]
    B --> A["Agente<br/>amaris/agente.py"]
    A <--> L["LLM<br/>gpt-5.4-mini"]
    A --> H["Herramientas<br/>amaris/herramientas.py"]
    H --> C["Cálculos puros<br/>amaris/calculos.py"]
    H --> V["Validación<br/>Pydantic"]
    V --> P{"¿Escribe?"}
    P -- No --> R["Respuesta<br/>armada por código"]
    P -- Sí --> Q["Propuesta +<br/>Confirmar / Cancelar"]
    Q --> M[("Supabase Postgres<br/>libro de movimientos")]
    H <--> M
    A --> BI[("bitacora<br/>tokens, costo,<br/>herramienta, plan")]
    CR["Modal cron<br/>lunes 8:00"] --> B
```

1. Llega un mensaje y se verifica que el `chat_id` esté en la lista permitida.
2. El LLM recibe un prompt corto, los últimos turnos del chat (leídos de la tabla `bitacora`) y la definición de las herramientas.
3. Elige herramienta y argumentos. Cada argumento pasa por un modelo Pydantic; si falla, el error vuelve al LLM.
4. **Consultas:** responden directo, con texto armado por código. Si el pedido depende del resultado («si me alcanza…»), el LLM escribe su plan en el campo `luego`, ve el resultado y decide el siguiente paso. Son máximo 4 vueltas por mensaje.
5. **Escrituras** (`proponer_*`): guardan una *propuesta* y el bot muestra Confirmar / Cancelar. Solo el botón escribe; esa función no está expuesta al LLM.
6. Todo queda en `bitacora`: mensaje, herramientas, plan, tokens, costo y la respuesta que vio la usuaria. Si el gasto acumulado pasa `LLM_MAX_USD`, el bot deja de usar el LLM.

La orquestación es propia, sobre el *tool calling* de OpenAI. No se usa ningún framework: el control (validación, confirmación, reintentos, costos) queda en código simple que se puede probar sin LLM.

### Estructura del agente

Así se procesa un mensaje de texto libre en `atender` ([amaris/agente.py](amaris/agente.py)):

```mermaid
flowchart TD
    MSG["Mensaje en Telegram"] --> PERM{"¿chat_id permitido?"}
    PERM -- No --> IGN["Se ignora"]
    PERM -- Sí --> TOPE{"¿Gasto acumulado<br/>menor a LLM_MAX_USD?"}
    TOPE -- No --> AVISO["Avisa el tope y sugiere<br/>comandos fijos"]
    TOPE -- Sí --> CTX["Contexto:<br/>prompt del sistema + recetas activas<br/>+ últimos 3 turnos de la bitácora (30 min)<br/>+ 25 herramientas"]
    CTX --> LLM["LLM elige herramienta(s)<br/>y argumentos"]
    LLM --> VAL{"Validación Pydantic<br/>y reglas del código"}
    VAL -- "Error" --> ERR["El error vuelve al LLM<br/>para que lo corrija"]
    ERR --> LLM
    VAL -- "Válido" --> TIPO{"¿Qué tipo de<br/>herramienta?"}

    TIPO -- "Consulta<br/>(14, solo leen)" --> TXT["Resultado armado por código<br/>(amaris/textos.py)"]
    TXT --> PLAN{"¿El LLM dejó un plan<br/>en «luego»?"}
    PLAN -- "Sí" --> VE["El LLM ve el resultado"]
    VE --> LLM
    PLAN -- "No" --> RESP["Respuesta a la dueña"]

    TIPO -- "Propuesta<br/>(10, proponer_*)" --> PROP["Se guarda la propuesta<br/>y se muestran los botones"]
    PROP --> BTN{"Confirmar / Cancelar"}
    BTN -- "Confirmar" --> ESC["amaris/escritura.py<br/>escribe en una transacción"]
    ESC --> MOV[("movimientos")]
    BTN -- "Cancelar" --> FIN["No se escribe nada"]

    TIPO -- "responder" --> RESP

    LLM -.-> BIT[("bitacora:<br/>mensaje, herramientas, plan,<br/>tokens, costo, respuesta")]
```

- **Máximo 4 vueltas por mensaje** (`MAX_VUELTAS`). La primera obliga al LLM a usar una herramienta; después de ver un resultado ya puede terminar sin llamar otra.
- **Reglas en código, no en el prompt:** una consulta ya hecha en el mismo mensaje no se repite. Si la dueña corrige («no, son los transparentes»), no se acepta la misma llamada con los mismos datos. El plan `luego` solo se sigue si el mensaje pidió una acción. Si el mensaje es condicional y el LLM no dejó plan, el código le muestra el resultado de todos modos.
- **El LLM nunca redacta números:** cada herramienta regresa un modelo Pydantic y `textos.py` lo convierte en el mensaje que se lee en Telegram.
- **Confirmar no es una herramienta:** lo dispara el botón, así que el modelo no puede escribir en la base por su cuenta.

| Grupo | Herramientas |
|---|---|
| Consultas de inventario y precios | `buscar_aceite`, `consultar_faltantes`, `consultar_precio`, `buscar_receta`, `alcanza_receta`, `cotizar_mezcla` |
| Recetario | `usos_aceite`, `propiedades_receta`, `seguridad_aceites`, `aceites_para_afeccion`, `recetas_para_afeccion` |
| Pedidos y clientes | `ver_pedidos`, `ver_pedido`, `listar_clientes` |
| Propuestas (requieren Confirmar) | `proponer_pedido`, `proponer_modificar_pedido`, `proponer_entrada_aceite`, `proponer_entrada_envase`, `proponer_cliente`, `proponer_lista_compra`, `proponer_receta`, `proponer_receta_escalada`, `proponer_cambio_envase`, `proponer_acomodo` |
| Sin herramienta de datos | `responder` (saludos, aclaraciones, preguntas fuera del alcance) |

### Decisiones de diseño

- **El inventario solo cambia por movimientos.** Frascos, envases y rellenos no tienen columna de cantidad: las vistas `existencias_*` suman un libro de `movimientos`. Cada cambio es auditable y reversible.
- **La base guarda solo hechos.** Costo por gota, costo de receta, precio sugerido y alertas se calculan en `amaris/calculos.py`, con pruebas.
- **Regla de precio:** (gotas + relleno + envase + etiqueta) a precio distribuidor × 1.30, redondeado hacia arriba al múltiplo de 5. Una receta puede tener un precio fijo; si queda debajo del costo, el agente avisa.
- **16 gotas = 1 ml.**
- **Seguridad en Supabase:** RLS activo sin políticas, así que la API pública no ve nada. El bot entra con `DATABASE_URL` y el webhook lleva contraseña.

---

## Resultados

**Evals del agente** (`evals/`): 71 casos en 19 categorías. Incluyen errores sembrados (receta inexistente, nombre mal escrito, cantidad absurda, mensaje ambiguo), correcciones («no, son los transparentes») y decisiones en dos pasos. En cada caso se revisa si eligió la herramienta correcta, si los argumentos son correctos, si pidió confirmación cuando debía y si el texto de la respuesta es el esperado.

| Modelo | Casos | Todo bien | Costo por mensaje | Tiempo (mediana / máx.) |
|---|---|---|---|---|
| **`gpt-5.4-mini`**, esfuerzo `none` (en uso) | 71 | **96 %** | US$0.0055 | 2.3 s / 6.6 s |
| `gpt-5.4-nano`, esfuerzo `none` | 71 | 90 % | US$0.0015 | 1.2 s / 7.0 s |
| `gpt-5-nano`, esfuerzo `low` (retirado) | 71 | 100 % | US$0.00045 | 2.7 s / 9.3 s |

El bot usa `gpt-5.4-mini`: unos 180 mensajes por dólar. El 11 de diciembre de 2026 `gpt-5-nano` dejó de responder porque OpenAI lo retiró, y se compararon sus dos sucesores con los mismos 71 casos. `gpt-5.4-nano` es más rápido y barato, pero falló uno de los casos de decidir según el resultado: pidió la compra sin esperar a ver si había. Ninguno de los dos acepta `reasoning_effort` con herramientas en `/v1/chat/completions`, así que van con `none`.

Cada fila es una sola corrida; entre corridas varía uno o dos casos. Los costos usan los precios oficiales de cada modelo. El reporte vigente está en [evals/reporte.md](evals/reporte.md); los de cada modelo, en `evals/reporte_v_gpt5nano.md`, `reporte_v_gpt54nano.md` y `reporte_v_gpt54mini.md`, y las versiones anteriores, en `evals/reporte_v*.md`.

**Pruebas sin LLM:** 142 (`uv run pytest`). Cubren cálculos, herramientas, el ciclo del agente con un LLM falso y los handlers del bot.

**Línea base manual:** en [evals/linea_base.md](evals/linea_base.md) está la guía para cronometrar 5 preguntas típicas con el Excel contra el bot.

---

## De dónde salen los datos

```
data/raw/inventario_Doterra.xlsx ─┐
data/raw/lista_precios_*.pdf ─────┼─> scripts/limpiar_excel.py ─> data/limpio/inventario_limpio.xlsx ─┐
data/captura/captura_inicial.xlsx ┘    (+ reporte_limpieza.md)                                        ├─> scripts/migrar_excel.py ─> Supabase
data/recetario/*.csv, *.json ────────> scripts/armar_recetario.py ─> data/limpio/recetario.xlsx ──────┘
```

- **Excel original:** 10 hojas con nombres inconsistentes, recetas en bloques de columnas, errores `#N/A`/`#REF!` y fórmulas que tomaban el renglón equivocado. Por eso los márgenes negativos que mostraba eran falsos.
- **Lista de precios doTERRA** en PDF: se lee con `amaris/lista_precios.py` (329 productos). Para actualizar precios basta con cambiar el PDF y volver a correr la limpieza.
- **Conteo físico inicial:** cuánto queda en cada frasco abierto, medido con regla y convertido a ml.
- **Recetario de referencia:** recetas, usos y precauciones transcritos de 49 documentos de literatura sobre aceites esenciales, con afecciones normalizadas. Vive en su propio esquema (`recetario`) y es solo de consulta.

> **La carpeta `data/` completa no se sube al repo** (ver `.gitignore`). Ahí viven el Excel, el PDF de precios, la captura, la literatura, el recetario transcrito, los reportes de limpieza y migración, el registro de decisiones y la foto de la base para la demo. Sin esa carpeta, los scripts de limpieza y migración no corren. El bot, las pruebas y las evals no la necesitan: solo usan la base de Supabase.

---

## Estructura

```
amaris/
  agente.py          loop LLM + herramientas, plan «luego», presupuesto
  bot.py             comandos y botones de Telegram
  herramientas.py    consultas y propuestas que ve el LLM
  escritura.py       lo que pasa al apretar Confirmar (movimientos)
  pedidos.py         pedidos, mezclas hechas, entregas, pagos
  calculos.py        cuentas puras: gotas, ml, costos, precios, costo del LLM
  modelos.py         contratos Pydantic de entrada y salida
  textos.py          todo lo que lee la usuaria (el LLM no redacta números)
  cajas.py           acomodo físico de frascos en cajas
  recetario.py       modelos y resolutor del recetario
  normalizar.py      nombres y alias de aceites («arbovitae» → Arborvitae)
  lista_precios.py   lector del PDF de precios doTERRA
  recetas_excel.py   lector de recetas del Excel original
  panel.py           consultas de solo lectura del panel web
  config.py, db.py, fechas.py
panel_web.py         panel web (Streamlit), solo lectura y con contraseña
modal_app.py         webhook, reporte semanal, panel web, mantener Supabase activo, evals en la nube
migrations/          001–018, se aplican en orden y nunca se editan
scripts/             limpieza, migración, recetario, webhook, respaldo de la base
evals/               casos.yaml, correr_evals.py, reportes, línea base
tests/               pruebas sin LLM
presentacion/        diapositivas del video final (HTML autocontenido)
data/                local, no se sube: datos originales, captura, recetario, reportes y decisiones
```

---

## Cómo correrlo

Requisitos: Python 3.12 y [uv](https://docs.astral.sh/uv/). Para producción, una cuenta de Supabase, una de Modal, un bot de Telegram (@BotFather) y una API key de OpenAI (o de otro proveedor compatible).

```bash
uv sync --all-extras
cp .env.example .env          # y llenar los valores
uv run pytest                 # 142 pruebas, sin LLM ni red
uv run streamlit run panel_web.py   # panel web en local
```

Variables de `.env`:

| Variable | Para qué |
|---|---|
| `TELEGRAM_TOKEN`, `ALLOWED_CHAT_IDS`, `TELEGRAM_WEBHOOK_SECRET` | Bot, chats permitidos y contraseña del webhook |
| `DATABASE_URL` | Conexión a Postgres de Supabase |
| `OPENAI_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_ESFUERZO` | Proveedor y modelo (cualquier API compatible con OpenAI) |
| `LLM_MAX_USD`, `LLM_USD_MILLON_ENTRADA`, `LLM_USD_MILLON_SALIDA` | Tope de gasto y precios para calcular el costo de cada llamada |
| `PANEL_CLAVE` | Contraseña del panel web |

En Windows se usa `-X utf8` (o `PYTHONUTF8=1`) para que los acentos salgan bien.

```bash
# Base de datos
uv run python -X utf8 scripts/aplicar_migraciones.py
uv run python -X utf8 scripts/limpiar_excel.py      # requiere los archivos de data/raw
uv run python -X utf8 scripts/migrar_excel.py

# Despliegue en Modal (la imagen instala exactamente lo de uv.lock)
uv run modal secret create amaris-pociones --from-dotenv .env --force
PYTHONUTF8=1 uv run modal deploy modal_app.py
uv run python -X utf8 scripts/configurar_webhook.py

# Evals del agente (corren en Modal)
PYTHONUTF8=1 uv run modal run modal_app.py::evals
PYTHONUTF8=1 uv run modal run modal_app.py::evals --solo decision

# Demo reproducible
uv run python -X utf8 scripts/respaldo_bd.py --guardar          # copia de todas las tablas (reemplaza la anterior)
uv run python -X utf8 scripts/respaldo_bd.py --restaurar --si   # volver a la copia; borra todo lo posterior
uv run python -X utf8 scripts/reset_demo.py --guardar           # foto solo de lo que el bot cambia (deja la bitácora)
uv run python -X utf8 scripts/reset_demo.py --restaurar --si    # regresar la demo a esa foto
```

Reglas para cambiar cosas:
- **Esquema:** siempre un archivo nuevo en `migrations/`; nunca se edita uno ya aplicado.
- **Dependencias:** `uv add …`, `uv run pytest` y volver a desplegar.

---

## Tecnologías

Python 3.12 · uv · python-telegram-bot · OpenAI `gpt-5.4-mini` · Pydantic v2 · Supabase (Postgres) · psycopg 3 · Modal + FastAPI (webhook, cron y panel) · Streamlit · pdfplumber · openpyxl / pandas · pytest.

## Fuera del alcance

Atención directa a clientes, compras en línea, pagos, envíos y búsqueda de recetas en la web. Como trabajo futuro queda que una foto de una receta del libro físico se convierta en una receta estructurada.
