-- Las propuestas también pueden agregar algo a la lista de compras (WishList) o marcarlo como comprado.
-- Caso real del 20 nov 2026: «apunta que tengo que comprar aceite de ricino».

alter table propuestas drop constraint propuestas_tipo_check;
alter table propuestas add constraint propuestas_tipo_check
    check (tipo in ('venta', 'entrada', 'ajuste', 'envase_se_compra', 'entrada_envase', 'acomodo', 'cliente',
                    'pedido', 'mezcla_hecha', 'pedido_estado', 'mezcla_estado', 'receta', 'lista_compra'));

alter table lista_compras add column comprado_en timestamptz;
