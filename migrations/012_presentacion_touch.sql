-- Presentaciones de un solo aceite (decisión de Pau, 19 nov 2026): Vial y Touch no son recetas, son el aceite
-- envasado. Por dentro se guardan como recetas de tipo vial_aceite / touch_aceite para poder usarlas en pedidos
-- y descontar inventario; el bot no las muestra como recetas.

alter table recetas drop constraint recetas_tipo_check;
alter table recetas add constraint recetas_tipo_check
    check (tipo in ('mezcla', 'difusor', 'vial_aceite', 'touch_aceite'));
