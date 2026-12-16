-- Nombre con el que Pau ordena físicamente el frasco (el de su captura, ej. "Cúrcuma" y no "Tumeric").
-- Se llena con scripts/posiciones_desde_captura.py; los frascos nuevos usan el nombre del catálogo.

alter table frascos add column etiqueta text;
