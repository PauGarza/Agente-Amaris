-- Un pedido o venta de $0 es un regalo: queda pagado con método «regalo» y no aparece por cobrar.
alter table public.pedidos drop constraint pedidos_metodo_pago_check;
alter table public.pedidos add constraint pedidos_metodo_pago_check
    check (metodo_pago in ('efectivo', 'transferencia', 'regalo'));
