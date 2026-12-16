-- Conteo inicial de los rellenos (Pau, 23 nov 2026; ya estaba en la captura física del 18 nov como otros_productos
-- O001 abierto y O037–O040 cerrados, de 115 ml):
--   * Aceite Fraccionado de Coco: 1 abierto a la mitad (57.5 ml) + 4 cerrados de 115 ml = 517.5 ml.
--   * Aceite Ricino: no tiene (0 ml); frascos de 50 ml a $22.
-- Solo se carga si el relleno todavía no tiene movimientos.

insert into movimientos (tipo, portador_id, delta_ml, nota)
select 'conteo_inicial', 'AFC', 517.5, 'Conteo de Pau 23 nov: 1 abierto a la mitad + 4 cerrados de 115 ml'
where not exists (select 1 from movimientos where portador_id = 'AFC');

insert into movimientos (tipo, portador_id, delta_ml, nota)
select 'conteo_inicial', 'RICINO', 0, 'Conteo de Pau 23 nov: no tiene'
where not exists (select 1 from movimientos where portador_id = 'RICINO');
