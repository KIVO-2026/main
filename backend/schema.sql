-- KOL Video Checker: Database Schema (PostgreSQL บน Supabase ส่วนตัวของคุณ)
-- วิธีใช้: Supabase Dashboard > SQL Editor > วางทั้งไฟล์ > Run
--
-- ระบบล็อกอินใช้ตาราง app_users ของระบบเอง (ชื่อผู้ใช้ + รหัสผ่านแบบ hash) ไม่ใช้อีเมล และไม่ใช้ Supabase Auth
-- Backend เชื่อมต่อฐานข้อมูลโดยตรงและกรอง user_id ในโค้ดทุกคำสั่ง
-- RLS เปิดไว้โดยไม่มี policy เพื่อปิดกั้นการเข้าถึงตารางผ่าน Supabase REST API จากภายนอกทั้งหมด

create table if not exists public.app_users (
  id             uuid primary key,
  username       varchar(50)  not null unique,
  password_hash  varchar(255) not null,
  is_admin       boolean not null default false,
  disabled       boolean not null default false,
  created_at     timestamptz not null default now()
);

create table if not exists public.videos (
  id                  uuid primary key,
  user_id             uuid not null references public.app_users(id) on delete cascade,
  kol_name            varchar(200) not null default '',
  campaign_name       varchar(200) not null default '',
  clip_title          varchar(300) not null default '',
  review_date         varchar(10),
  source_type         varchar(20)  not null default 'upload',   -- upload | drive
  source_url          text,
  original_filename   varchar(300),
  file_hash           varchar(64),
  file_size           integer not null default 0,
  duration_sec        double precision,
  language_hint       varchar(10),
  detected_language   varchar(20),
  status              varchar(20) not null default 'queued',    -- queued | processing | done | failed
  stage               varchar(30) not null default 'queued',
  progress            integer not null default 0,
  error_message       text,
  attempts            integer not null default 0,
  transcript          jsonb,
  keywords            jsonb not null default '[]'::jsonb,
  rules               jsonb not null default '[]'::jsonb,
  keyword_results     jsonb,
  compliance_results  jsonb,
  proofread           boolean not null default true,
  ocr_results         jsonb,
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now()
);
create index if not exists videos_user_idx   on public.videos (user_id, created_at desc);
create index if not exists videos_status_idx on public.videos (status, created_at);
create index if not exists videos_hash_idx   on public.videos (user_id, file_hash);

create table if not exists public.keyword_templates (
  id          uuid primary key,
  user_id     uuid not null references public.app_users(id) on delete cascade,
  name        varchar(200) not null,
  keywords    jsonb not null default '[]'::jsonb,
  rules       jsonb not null default '[]'::jsonb,
  created_at  timestamptz not null default now()
);
create index if not exists templates_user_idx on public.keyword_templates (user_id);

alter table public.app_users         enable row level security;
alter table public.videos            enable row level security;
alter table public.keyword_templates enable row level security;

