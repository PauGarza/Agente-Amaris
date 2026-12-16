-- Amaris Pociones · esquema del negocio
-- Fuente de los datos: data/limpio/inventario_limpio.xlsx (scripts/limpiar_excel.py).
-- Reglas:
--   * Solo se guardan hechos. Gotas por frasco, costo por gota, costo y precio sugerido de recetas
--     y niveles de alerta se calculan en amaris/calculos.py.
--   * El inventario solo cambia por movimientos: frascos y envases no tienen columna de cantidad;
--     lo que hay se obtiene sumando movimientos (vistas existencias_*).
--   * RLS activo sin políticas: la API pública de Supabase no ve nada. El bot entra con DATABASE_URL.


-- ---------- Catálogo ----------

create table catalogo (
    id                   text primary key,
    sku                  text,
    nombre               text not null,
    nombre_en            text,
    marca                text not null default 'doTERRA',
    secciones            text,
    contenido            numeric(10, 2),
    unidad               text,
    precio_membresia     numeric(10, 2),
    precio_sin_membresia numeric(10, 2),
    pv                   numeric(10, 2),
    precio_anterior      numeric(10, 2),
    vigente              boolean not null default true,
    lto                  boolean not null default false,
    es_aceite            boolean not null default false,
    ya_diluido           boolean not null default false,
    dilucion_topica      text check (dilucion_topica in ('verde', 'morado', 'rosa', 'sin dato')),
    gotas_touch          integer check (gotas_touch > 0),
    fotosensible         text,
    fuente_precio        text,
    nota                 text
);

create table alias (
    alias       text primary key,
    catalogo_id text not null references catalogo (id)
);

-- ---------- Insumos ----------

create table envases (
    id             text primary key,
    tipo           text not null,
    ml             numeric(6, 2),
    color          text,
    umbral         integer check (umbral >= 0),
    costo_paquete  numeric(10, 2) check (costo_paquete >= 0),
    piezas_paquete integer check (piezas_paquete > 0),
    link           text
);

create table portadores (
    id            text primary key,
    nombre        text not null,
    aceite_id     text references catalogo (id),
    ml_paquete    numeric(8, 2) check (ml_paquete > 0),
    costo_paquete numeric(10, 2) check (costo_paquete >= 0),
    fuente        text
);

create table presentaciones (
    id             text primary key,
    nombre         text not null,
    envase_default text not null references envases (id),
    portador_id    text references portadores (id),
    diluir         boolean not null,
    regla_gotas    text not null,
    nota           text
);

-- ---------- Inventario ----------

create table frascos (
    id              text primary key,
    aceite_id       text not null references catalogo (id),
    nombre_original text,
    ml_frasco       numeric(6, 2) not null check (ml_frasco > 0),
    estado          text not null check (estado in ('abierto', 'cerrado', 'vacío')),
    ubicacion       text,
    origen          text,
    nota            text,
    creado_en       timestamptz not null default now()
);

create table otros_productos (
    id          text primary key,
    nombre      text not null,
    producto_id text references catalogo (id),
    contenido   numeric(10, 2),
    unidad      text,
    estado      text check (estado in ('abierto', 'cerrado', 'vacío')),
    origen      text
);

-- ---------- Recetas ----------

create table recetas (
    id              text primary key,
    nombre          text not null,
    tipo            text not null check (tipo in ('mezcla', 'difusor', 'vial_aceite')),
    envase_id       text not null references envases (id),
    portador_id     text references portadores (id),
    diluir          boolean not null,
    escalable       boolean not null default false,
    precio_fijo     numeric(10, 2) check (precio_fijo >= 0),
    activa          boolean not null default true,
    origen          text,
    nombre_original text,
    nota            text
);

create table receta_ingredientes (
    receta_id       text not null references recetas (id) on delete cascade,
    aceite_id       text not null references catalogo (id),
    nombre_original text,
    gotas           numeric(6, 2) not null check (gotas > 0),
    primary key (receta_id, aceite_id)
);

-- ---------- Clientes y ventas ----------

create table clientes (
    id     text primary key,
    nombre text not null,
    activo boolean not null default true,
    notas  text
);

create table ventas (
    id                text primary key,
    fecha             date not null,
    cliente_id        text references clientes (id),
    receta_id         text references recetas (id),
    producto_original text,
    cantidad          integer not null check (cantidad > 0),
    precio_unitario   numeric(10, 2) not null check (precio_unitario >= 0),
    total             numeric(10, 2) not null check (total >= 0),
    nota              text,
    creado_en         timestamptz not null default now()
);

create table lista_compras (
    id          bigint generated always as identity primary key,
    producto    text not null,
    aceite_id   text references catalogo (id),
    cantidad    integer not null default 1 check (cantidad > 0),
    prioridad   integer check (prioridad between 1 and 5),
    agregado_en text,
    nota        text,
    comprado    boolean not null default false
);

create table parametros (
    parametro text primary key,
    valor     text not null,
    fuente    text
);

-- ---------- Escritura con confirmación ----------

create table propuestas (
    id         uuid primary key default gen_random_uuid(),
    creada_en  timestamptz not null default now(),
    chat_id    bigint not null,
    tipo       text not null check (tipo in ('venta', 'entrada', 'ajuste')),
    contenido  jsonb not null,
    estado     text not null default 'pendiente'
               check (estado in ('pendiente', 'confirmada', 'cancelada', 'expirada')),
    resuelta_en timestamptz
);

create table movimientos (
    id           bigint generated always as identity primary key,
    fecha        timestamptz not null default now(),
    tipo         text not null check (tipo in ('conteo_inicial', 'venta', 'compra', 'ajuste',
                                               'regalo', 'uso_personal', 'merma')),
    frasco_id    text references frascos (id),
    envase_id    text references envases (id),
    delta_ml     numeric(8, 2),
    delta_piezas integer,
    venta_id     text references ventas (id),
    propuesta_id uuid references propuestas (id),
    nota         text,
    constraint un_solo_objeto check ((frasco_id is null) <> (envase_id is null)),
    constraint frasco_en_ml check (frasco_id is null or (delta_ml is not null and delta_piezas is null)),
    constraint envase_en_piezas check (envase_id is null or (delta_piezas is not null and delta_ml is null))
);

create index movimientos_frasco_idx on movimientos (frasco_id) where frasco_id is not null;
create index movimientos_envase_idx on movimientos (envase_id) where envase_id is not null;
create index movimientos_venta_idx on movimientos (venta_id) where venta_id is not null;

create table bitacora (
    id           bigint generated always as identity primary key,
    ts           timestamptz not null default now(),
    chat_id      bigint,
    mensaje      text,
    intencion    text,
    modelo       text,
    tool_calls   jsonb,
    propuesta_id uuid references propuestas (id),
    validacion   jsonb,
    confirmado   boolean,
    tokens_in    integer check (tokens_in >= 0),
    tokens_out   integer check (tokens_out >= 0),
    costo_usd    numeric(10, 6) check (costo_usd >= 0),
    error        text
);

create index bitacora_ts_idx on bitacora (ts);

-- ---------- Existencias (suma del libro de movimientos) ----------

create view existencias_frascos with (security_invoker = true) as
select f.id, f.aceite_id, c.nombre as aceite, f.ml_frasco, f.estado, f.ubicacion,
       coalesce(sum(m.delta_ml), 0) as ml_restantes
from frascos f
join catalogo c on c.id = f.aceite_id
left join movimientos m on m.frasco_id = f.id
group by f.id, c.nombre;

create view existencias_envases with (security_invoker = true) as
select e.id, e.tipo, e.ml, e.color, e.umbral,
       coalesce(sum(m.delta_piezas), 0) as cantidad
from envases e
left join movimientos m on m.envase_id = e.id
group by e.id;

-- ---------- Seguridad ----------

alter table catalogo            enable row level security;
alter table alias               enable row level security;
alter table envases             enable row level security;
alter table portadores          enable row level security;
alter table presentaciones      enable row level security;
alter table frascos             enable row level security;
alter table otros_productos     enable row level security;
alter table recetas             enable row level security;
alter table receta_ingredientes enable row level security;
alter table clientes            enable row level security;
alter table ventas              enable row level security;
alter table lista_compras       enable row level security;
alter table parametros          enable row level security;
alter table propuestas          enable row level security;
alter table movimientos         enable row level security;
alter table bitacora            enable row level security;

