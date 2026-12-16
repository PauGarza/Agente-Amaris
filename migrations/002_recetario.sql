-- Amaris Pociones · recetario de referencia (literatura + recetas de Amaris)
-- Fuente de los datos: data/limpio/recetario.xlsx (scripts/armar_recetario.py).
-- Es solo consulta: vive en su propio esquema para no mezclarse con el inventario.
-- No se guardan columnas calculadas (total_gotas, pct_aceite_esencial, gotas_ajustadas, alertas,
-- conteos ni la tabla aceite_afeccion): se calculan en código.


create schema recetario;

create table recetario.fuentes (
    id                   text primary key,
    titulo               text not null,
    autor_fuente         text,
    marca                text,
    tipo_documento       text,
    prioridad_extraccion text,
    archivo              text
);

create table recetario.afecciones (
    id        text primary key,
    nombre    text not null,
    categoria text,
    sistema   text,
    delicada  boolean not null default false,
    alias     text
);

-- Incluye aceites que no están en el catálogo doTERRA (genéricos, fragancias, Young Living: id EXT-…).
-- Cuando el id coincide con public.catalogo.id es el mismo producto.
create table recetario.aceites (
    id        text primary key,
    nombre    text not null,
    nombre_en text,
    marca     text,
    vigente   boolean
);

create table recetario.recetas (
    id                 text primary key,
    fuente_id          text not null references recetario.fuentes (id),
    nombre             text not null,
    pagina             text,
    autora             text,
    forma              text,
    envase_id          text,
    envase             text,
    base               text,
    poblacion          text check (poblacion in ('adultos', 'niños', 'bebés', 'embarazo', 'lactancia',
                                                 'mascotas', 'todos')),
    vias               text,
    otros_ingredientes text,
    instrucciones      text,
    nota               text
);

create table recetario.receta_ingredientes (
    id              bigint generated always as identity primary key,
    receta_id       text not null references recetario.recetas (id) on delete cascade,
    aceite_id       text not null references recetario.aceites (id),
    nombre_original text,
    gotas           numeric(6, 2) check (gotas > 0),
    partes          numeric(6, 2) check (partes > 0)
);

create index receta_ingredientes_receta_idx on recetario.receta_ingredientes (receta_id);
create index receta_ingredientes_aceite_idx on recetario.receta_ingredientes (aceite_id);

create table recetario.receta_afecciones (
    receta_id   text not null references recetario.recetas (id) on delete cascade,
    afeccion_id text not null references recetario.afecciones (id),
    estado      text not null check (estado in ('de la fuente', 'propuesta', 'confirmada')),
    primary key (receta_id, afeccion_id)
);

create table recetario.aceite_usos (
    id              bigint generated always as identity primary key,
    fuente_id       text not null references recetario.fuentes (id),
    num             integer,
    pagina          text,
    titulo_original text,
    afeccion_id     text references recetario.afecciones (id),
    aceite_id       text not null references recetario.aceites (id),
    nombre_original text,
    poblacion       text,
    instrucciones   text,
    nota            text
);

create index aceite_usos_afeccion_idx on recetario.aceite_usos (afeccion_id);
create index aceite_usos_aceite_idx on recetario.aceite_usos (aceite_id);

create table recetario.precauciones (
    id              bigint generated always as identity primary key,
    fuente_id       text not null references recetario.fuentes (id),
    pagina          text,
    aceite_id       text not null references recetario.aceites (id),
    nombre_original text,
    grupo           text not null,
    nivel           text not null check (nivel in ('evitar', 'precaución')),
    razon           text
);

create index precauciones_aceite_idx on recetario.precauciones (aceite_id);

alter table recetario.fuentes             enable row level security;
alter table recetario.afecciones          enable row level security;
alter table recetario.aceites             enable row level security;
alter table recetario.recetas             enable row level security;
alter table recetario.receta_ingredientes enable row level security;
alter table recetario.receta_afecciones   enable row level security;
alter table recetario.aceite_usos         enable row level security;
alter table recetario.precauciones        enable row level security;

