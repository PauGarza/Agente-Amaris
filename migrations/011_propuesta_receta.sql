-- Las propuestas también pueden guardar recetas nuevas.

alter table propuestas drop constraint propuestas_tipo_check;
alter table propuestas add constraint propuestas_tipo_check
    check (tipo in ('venta', 'entrada', 'ajuste', 'envase_se_compra', 'entrada_envase', 'acomodo', 'cliente',
                    'pedido', 'mezcla_hecha', 'pedido_estado', 'mezcla_estado', 'receta'));
