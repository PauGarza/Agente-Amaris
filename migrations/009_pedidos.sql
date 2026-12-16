-- Pedidos de clientes con sus mezclas (decisiones de Pau, 19 nov 2026):
-- * Un pedido = una clienta, una entrega, un pago; puede llevar varias mezclas.
-- * Puede registrarse "por confirmar" (cotizado/apartado) y luego confirmarse.
-- * Pago: efectivo o transferencia. Entrega con fecha y si ya se hizo.
-- * El inventario se descuenta cuando Pau marca la mezcla como hecha (movimientos tipo 'venta').
-- La tabla ventas se queda con el histórico del Excel.

create table pedidos (
    id            text primary key,
    creado_en     timestamptz not null default now(),
    cliente_id    text not null references clientes (id),
    fecha_entrega date,
    estado        text not null default 'confirmado'
                  check (estado in ('por_confirmar', 'confirmado', 'cancelado')),
    pagado        boolean not null default false,
    metodo_pago   text check (metodo_pago in ('efectivo', 'transferencia')),
    pagado_en     timestamptz,
    entregado     boolean not null default false,
    entregado_en  timestamptz,
    nota          text,
    constraint pago_con_metodo check (not pagado or metodo_pago is not null)
);

create table pedido_mezclas (
    id              bigint generated always as identity primary key,
    pedido_id       text not null references pedidos (id) on delete cascade,
    receta_id       text not null references recetas (id),
    cantidad        integer not null check (cantidad > 0),
    precio_unitario numeric(10, 2) not null check (precio_unitario >= 0),
    hecha           boolean not null default false,
    hecha_en        timestamptz
);

create index pedido_mezclas_pendientes_idx on pedido_mezclas (pedido_id) where not hecha;

alter table movimientos add column pedido_mezcla_id bigint references pedido_mezclas (id);

alter table propuestas drop constraint propuestas_tipo_check;
alter table propuestas add constraint propuestas_tipo_check
    check (tipo in ('venta', 'entrada', 'ajuste', 'envase_se_compra', 'entrada_envase', 'acomodo', 'cliente',
                    'pedido', 'mezcla_hecha', 'pedido_estado'));

alter table pedidos enable row level security;
alter table pedido_mezclas enable row level security;
