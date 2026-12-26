-- Apply in the Supabase SQL editor. IDs and timestamps are supplied by the API.
create table if not exists public.detections (
    id text primary key,
    created_at timestamptz not null,
    device_id text not null,
    object_class text not null,
    confidence double precision not null check (confidence >= 0 and confidence <= 1),
    metadata jsonb not null default '{}'::jsonb,
    image_path text
);

create index if not exists detections_created_at_idx
    on public.detections (created_at desc);
create index if not exists detections_device_id_idx
    on public.detections (device_id);

create table if not exists public.devices (
    id text primary key,
    device_type text not null,
    name text not null,
    is_active boolean not null default true,
    metadata jsonb not null default '{}'::jsonb,
    updated_at timestamptz not null default now()
);

create table if not exists public.notifications (
    id text primary key,
    created_at timestamptz not null default now(),
    category text not null,
    message text not null,
    metadata jsonb not null default '{}'::jsonb,
    is_read boolean not null default false
);
create index if not exists notifications_created_at_idx
    on public.notifications (created_at desc);

create table if not exists public.speaker_logs (
    id text primary key,
    created_at timestamptz not null,
    speaker_id text not null,
    command text not null check (command in ('ON', 'OFF')),
    message text,
    result text not null
);

create table if not exists public.system_logs (
    id text primary key,
    created_at timestamptz not null,
    category text not null,
    message text not null,
    metadata jsonb not null default '{}'::jsonb
);

create table if not exists public.daily_analytics (
    day date primary key,
    detection_count bigint not null default 0,
    report_count bigint not null default 0,
    updated_at timestamptz not null default now()
);

create table if not exists public.citizen_reports (
    id text primary key,
    created_at timestamptz not null,
    occurred_at timestamptz not null,
    report_type text not null,
    location text not null,
    description text not null,
    evidence jsonb not null default '[]'::jsonb
);
create index if not exists citizen_reports_created_at_idx
    on public.citizen_reports (created_at desc);
