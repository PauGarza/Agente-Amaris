-- Envases que Pau ya no va a comprar: dejan de salir en faltantes, pero se conserva su historial.

alter table envases add column se_compra boolean not null default true;

-- Decisión de Pau (19 nov 2026): las pestañas plateadas de 12 ml ya no se compran.
update envases set se_compra = false where id = 'P12Pl';

create or replace view existencias_envases with (security_invoker = true) as
select e.id, e.tipo, e.ml, e.color, e.umbral,
       coalesce(sum(m.delta_piezas), 0) as cantidad,
       e.se_compra
from envases e
left join movimientos m on m.envase_id = e.id
group by e.id;
