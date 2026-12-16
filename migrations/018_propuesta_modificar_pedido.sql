-- Propuesta para modificar un pedido (sus mezclas pendientes, la fecha de entrega o la nota).
alter table propuestas drop constraint propuestas_tipo_check;
alter table propuestas add constraint propuestas_tipo_check
    check (tipo in ('venta', 'entrada', 'ajuste', 'envase_se_compra', 'entrada_envase', 'acomodo', 'cliente',
                    'pedido', 'mezcla_hecha', 'pedido_estado', 'mezcla_estado', 'receta', 'lista_compra',
                    'pedido_modificar'));
