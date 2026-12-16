-- Tipos de propuesta para entradas de stock y para acomodar frascos de caja5 en las cajas 1–4.

alter table propuestas drop constraint propuestas_tipo_check;
alter table propuestas add constraint propuestas_tipo_check
    check (tipo in ('venta', 'entrada', 'ajuste', 'envase_se_compra', 'entrada_envase', 'acomodo'));
