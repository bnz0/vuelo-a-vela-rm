-- Esquema de la base (Supabase) para el registro de pronósticos y la encuesta. Aplicado el 2026-12-14.
create extension if not exists http with schema extensions;
create extension if not exists pg_cron;
create schema if not exists privado;

-- Un pronóstico por despegue y día: el emitido ese mismo día.
create table public.pronosticos (
  fecha    date        not null,
  sitio    text        not null,
  emitido  timestamptz not null,
  datos    jsonb       not null,
  guardado timestamptz not null default now(),
  primary key (fecha, sitio)
);
alter table public.pronosticos enable row level security;
revoke all on public.pronosticos from anon, authenticated;

-- Encuesta anónima: la página solo puede agregar, nunca leer ni modificar.
create table public.encuestas (
  id              bigint generated always as identity primary key,
  creado          timestamptz not null default now(),
  envio           uuid not null unique,
  sitio           text not null check (sitio in ('lonquen','donjoseluis','lagunillas','vizcachas','manzano','barriga','morro','paidahue','provincia','altovizcachas','naranjo','piramide','alamain','pochoco','farellones','blackpark','franciscano','santuario','arqueado','pelados','batuco','colina','mirasol','tunquen','olmue','saavedra','renaca','pataguas','planeadores','lomas2','lomas','maitencillo','entrenamiento','mantos','almendro')),
  fecha           date not null,
  volo            boolean not null,
  nota            smallint not null check (nota between 1 and 5),
  techo           text check (techo in ('menor','igual','mayor')),
  termicas        text check (termicas in ('menor','igual','mayor')),
  viento          text check (viento in ('menor','igual','mayor')),
  sobredesarrollo boolean,
  comentario      text check (char_length(comentario) <= 500)
);
alter table public.encuestas enable row level security;
revoke all on public.encuestas from anon, authenticated;
grant insert (envio, sitio, fecha, volo, nota, techo, termicas, viento, sobredesarrollo, comentario) on public.encuestas to anon;
create policy "cualquiera puede enviar una encuesta reciente" on public.encuestas
  for insert to anon
  with check (fecha between (now() at time zone 'America/Santiago')::date - 14
                        and (now() at time zone 'America/Santiago')::date);

-- Freno contra envíos masivos.
create function privado.limitar_encuestas() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if (select count(*) from public.encuestas where creado > now() - interval '1 day') >= 200 then
    raise exception 'limite diario de encuestas';
  end if;
  return new;
end $$;
revoke execute on function privado.limitar_encuestas() from public, anon, authenticated;
create trigger limitar before insert on public.encuestas
  for each row execute function privado.limitar_encuestas();

-- Sólo entra el pronóstico del mismo día. Una corrida posterior lo reemplaza si se emitió hasta las 18:00 (la última programada es la de las 14:07).
create function privado.aplicar_pronostico(j jsonb) returns int
language plpgsql set search_path = '' as $$
declare e timestamptz := (j->>'emitido')::timestamptz; n int;
begin
  insert into public.pronosticos as p (fecha, sitio, emitido, datos)
  select (x->>'fecha')::date, x->>'sitio', e, x
  from jsonb_array_elements(j->'pronosticos') x
  where (x->>'fecha')::date = (e at time zone 'America/Santiago')::date
  on conflict (fecha, sitio) do update
    set emitido = excluded.emitido, datos = excluded.datos, guardado = now()
    where excluded.emitido > p.emitido
      and (excluded.emitido at time zone 'America/Santiago')::time <= time '18:00';
  get diagnostics n = row_count;
  return n;
end $$;

-- Lee el pronóstico publicado por la página (cada hora, sin claves fuera de la base).
create function privado.guardar_pronostico() returns int
language plpgsql set search_path = '' as $$
declare r extensions.http_response;
begin
  select * into r from extensions.http_get(
    'https://bnz0.github.io/vuelo-a-vela-rm/pronostico.json?t=' || extract(epoch from now())::bigint);
  if r.status <> 200 then raise exception 'pronostico.json: HTTP %', r.status; end if;
  return privado.aplicar_pronostico(r.content::jsonb);
end $$;
revoke execute on function privado.aplicar_pronostico(jsonb) from public, anon, authenticated;
revoke execute on function privado.guardar_pronostico() from public, anon, authenticated;

select cron.schedule('guardar-pronostico', '23 * * * *', 'select privado.guardar_pronostico()');

-- Cifras clave del pronóstico guardado de un día, para mostrarlas en la encuesta (es el mismo pronóstico que
-- ya publica la página; la función no devuelve nada más y sólo mira los últimos 14 días).
create or replace function public.pronostico_dia(p_fecha date, p_sitio text) returns jsonb
language sql stable security definer set search_path = '' as $$
  select jsonb_build_object(
    'veredicto', p.datos->>'veredicto',
    'techo_m', p.datos->'techo_m',
    'termicas_ms', p.datos->'termicas_ms',
    'rachas_kmh', p.datos->'rachas_kmh',
    'viento_kmh', coalesce(p.datos->'viento_kmh', (
      select to_jsonb(round(sum((m->>'viento_superficie_kmh')::numeric * (m->>'peso')::numeric)
                            / nullif(sum((m->>'peso')::numeric), 0), 2))
      from jsonb_each(p.datos->'modelos') e(k, m)
      where m->>'viento_superficie_kmh' is not null)),
    'sobredesarrollo', p.datos->'riesgo'->'sobredesarrollo')
  from public.pronosticos p
  where p.fecha = p_fecha and p.sitio = p_sitio
    and p_fecha between (now() at time zone 'America/Santiago')::date - 14
                    and (now() at time zone 'America/Santiago')::date;
$$;
revoke execute on function public.pronostico_dia(date, text) from public;
grant execute on function public.pronostico_dia(date, text) to anon;
