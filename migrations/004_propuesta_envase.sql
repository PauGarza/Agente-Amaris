-- Las propuestas también pueden cambiar si un envase se sigue comprando.

alter table propuestas drop constraint propuestas_tipo_check;
alter table propuestas add constraint propuestas_tipo_check
    check (tipo in ('venta', 'entrada', 'ajuste', 'envase_se_compra'));

create index propuestas_pendientes_idx on propuestas (chat_id, creada_en) where estado = 'pendiente';
