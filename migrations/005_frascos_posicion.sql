-- Lugar de cada frasco dentro de las cajas 1–4 (orden alfabético, 25 espacios). caja5 no lleva posición.
-- La posición inicial sigue el orden del Excel de Pau, que es el orden en que capturó cada caja.

alter table frascos add column posicion integer check (posicion between 1 and 25);

update frascos f
set posicion = r.n
from (select id, row_number() over (partition by ubicacion order by id) as n
      from frascos
      where ubicacion in ('caja1', 'caja2', 'caja3', 'caja4') and estado <> 'vacío') r
where f.id = r.id;

alter table frascos add constraint frascos_lugar_unico unique (ubicacion, posicion) deferrable initially deferred;

create or replace view existencias_frascos with (security_invoker = true) as
select f.id, f.aceite_id, c.nombre as aceite, f.ml_frasco, f.estado, f.ubicacion,
       coalesce(sum(m.delta_ml), 0) as ml_restantes,
       f.posicion
from frascos f
join catalogo c on c.id = f.aceite_id
left join movimientos m on m.frasco_id = f.id
group by f.id, c.nombre;
