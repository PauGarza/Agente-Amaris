-- Rellenos (coco fraccionado, ricino, almendras) en el inventario (23 nov 2026): también se mueven por el libro
-- de movimientos, en ml. Un portador sin movimientos está «sin contar»: no se descuenta hasta el primer /ajuste.

alter table movimientos add column portador_id text references portadores (id);
alter table movimientos drop constraint un_solo_objeto;
alter table movimientos add constraint un_solo_objeto check (num_nonnulls(frasco_id, envase_id, portador_id) = 1);
alter table movimientos add constraint portador_en_ml
    check (portador_id is null or (delta_ml is not null and delta_piezas is null));
create index movimientos_portador_idx on movimientos (portador_id) where portador_id is not null;

-- Aviso de compra (ajustable): coco 30 ml, ricino y almendras 10 ml.
alter table portadores add column umbral_ml numeric(8, 2) check (umbral_ml >= 0);
update portadores set umbral_ml = case id when 'AFC' then 30 else 10 end;

create view existencias_portadores with (security_invoker = true) as
select p.id, p.nombre, p.ml_paquete, p.costo_paquete, p.umbral_ml,
       coalesce(sum(m.delta_ml), 0) as ml,
       count(m.id) > 0 as contado
from portadores p
left join movimientos m on m.portador_id = p.id
group by p.id;
