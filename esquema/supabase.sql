-- Pegar en Supabase > SQL Editor > Run. Se puede ejecutar más de una vez.
create table if not exists usuarios (
  id serial primary key,
  email varchar(120) unique not null check (email ~ '^[a-z0-9._%+-]+@(gmail\.com|unmsm\.edu\.pe)$'),
  clave varchar(200) not null,
  modelo varchar(10) default 'mlp',
  "R" integer default 14 check ("R" between 0 and 15),
  entrenamiento text
);
create table if not exists sensores (
  id serial primary key,
  usuario_id integer not null references usuarios(id) on delete cascade,
  sid varchar(12) not null,
  ciudad varchar(40) not null,
  lat double precision not null check (lat between -18.4 and -0.03),
  lon double precision not null check (lon between -81.4 and -68.6),
  alt double precision not null check (alt between 0 and 6800),
  rf integer not null check (rf between 1 and 10),
  suelo integer not null check (suelo between 1 and 3),
  unique (usuario_id, sid)
);
create table if not exists simulaciones (
  id serial primary key,
  usuario_id integer not null references usuarios(id) on delete cascade,
  creada timestamp default now(),
  datos text not null
);
-- Seguridad: sin políticas públicas; solo la API (rol de servidor) accede.
alter table usuarios enable row level security;
alter table sensores enable row level security;
alter table simulaciones enable row level security;
