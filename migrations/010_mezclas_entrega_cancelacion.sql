-- Entregas y cancelaciones parciales (decisión de Pau, 19 nov 2026):
-- * Un pedido solo se entrega completo si todas sus mezclas están hechas.
-- * Si no, se entrega por mezcla (entrega parcial) y se puede cancelar una mezcla sin cancelar el pedido.
-- pedidos.entregado = todas sus mezclas no canceladas ya se entregaron.

alter table pedido_mezclas
    add column entregada    boolean not null default false,
    add column entregada_en timestamptz,
    add column cancelada    boolean not null default false,
    add column cancelada_en timestamptz,
    add constraint entregar_solo_hecha check (not entregada or hecha),
    add constraint entregada_o_cancelada check (not (entregada and cancelada));

alter table propuestas drop constraint propuestas_tipo_check;
alter table propuestas add constraint propuestas_tipo_check
    check (tipo in ('venta', 'entrada', 'ajuste', 'envase_se_compra', 'entrada_envase', 'acomodo', 'cliente',
                    'pedido', 'mezcla_hecha', 'pedido_estado', 'mezcla_estado'));
