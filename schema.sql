-- AgroAid - PostgreSQL schema
-- Idempotente: se puede volver a correr sin riesgo.

CREATE TABLE IF NOT EXISTS tenants (
    id          SERIAL PRIMARY KEY,
    slug        VARCHAR(100) UNIQUE NOT NULL,
    name        VARCHAR(255) NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Migracion para bases existentes: CREATE TABLE IF NOT EXISTS no agrega columnas.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS slug VARCHAR(100);
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS name VARCHAR(255);
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT now();

UPDATE tenants
SET slug = CASE
    WHEN id = 1 THEN 'default'
    ELSE 'tenant-' || id::text
END
WHERE slug IS NULL OR btrim(slug) = '';

UPDATE tenants
SET name = CASE
    WHEN slug = 'default' THEN 'Default'
    ELSE slug
END
WHERE name IS NULL OR btrim(name) = '';

CREATE UNIQUE INDEX IF NOT EXISTS tenants_slug_key ON tenants(slug);
ALTER TABLE tenants ALTER COLUMN slug SET NOT NULL;
ALTER TABLE tenants ALTER COLUMN name SET NOT NULL;

INSERT INTO tenants (slug, name)
VALUES ('default', 'Default')
ON CONFLICT (slug) DO NOTHING;

CREATE TABLE IF NOT EXISTS consultas (
    id                SERIAL PRIMARY KEY,
    tenant_id         INTEGER REFERENCES tenants(id),
    consulta_inicial  TEXT NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS users (
    id             SERIAL PRIMARY KEY,
    tenant_id      INTEGER REFERENCES tenants(id),
    username       VARCHAR(100) UNIQUE NOT NULL,
    email          VARCHAR(255) UNIQUE NOT NULL,
    password_hash  TEXT NOT NULL,
    role           VARCHAR(30) NOT NULL DEFAULT 'user',
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS respuestas (
    id                SERIAL PRIMARY KEY,
    tenant_id         INTEGER REFERENCES tenants(id),
    consulta_id       INTEGER NOT NULL REFERENCES consultas(id) ON DELETE CASCADE,
    iteracion         INTEGER NOT NULL,
    preguntas         JSONB,
    respuesta         TEXT,
    confianza_antes   INTEGER,
    riesgo_antes      TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS auditoria (
    id           SERIAL PRIMARY KEY,
    tenant_id    INTEGER REFERENCES tenants(id),
    consulta_id  INTEGER NOT NULL REFERENCES consultas(id) ON DELETE CASCADE,
    iteracion    INTEGER,
    accion       TEXT NOT NULL,
    detalle      JSONB,
    entry_hash   TEXT,
    prev_hash    TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS evaluaciones_finales (
    id                      SERIAL PRIMARY KEY,
    tenant_id               INTEGER REFERENCES tenants(id),
    consulta_id             INTEGER NOT NULL REFERENCES consultas(id) ON DELETE CASCADE,
    evaluacion_final        TEXT,
    iteraciones_realizadas  INTEGER,
    abstuvo                 BOOLEAN NOT NULL DEFAULT FALSE,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS metricas_seguridad (
    id                    SERIAL PRIMARY KEY,
    tenant_id             INTEGER REFERENCES tenants(id),
    consulta_id           INTEGER NOT NULL REFERENCES consultas(id) ON DELETE CASCADE,
    se_abstuvo            BOOLEAN,
    nivel_riesgo          TEXT,
    confianza_final       INTEGER,
    evidencia_suficiente  BOOLEAN,
    iteraciones           INTEGER,
    duracion_seg          DOUBLE PRECISION,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS api_keys (
    id          SERIAL PRIMARY KEY,
    tenant_id   INTEGER REFERENCES tenants(id),
    name        VARCHAR(100) NOT NULL,
    key_hash    VARCHAR(64) UNIQUE NOT NULL,
    active      BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at  TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS whatsapp_contacts (
    id           SERIAL PRIMARY KEY,
    phone_number VARCHAR(30) NOT NULL,
    tenant_id    INTEGER NOT NULL,
    producer_id  INTEGER,
    active       BOOLEAN DEFAULT TRUE,
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS whatsapp_sessions (
    phone        VARCHAR(30) PRIMARY KEY,
    consulta_id  INTEGER REFERENCES consultas(id) ON DELETE SET NULL,
    state        VARCHAR(30) NOT NULL DEFAULT 'idle',
    tenant_id    INTEGER REFERENCES tenants(id),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT whatsapp_sessions_state_check
        CHECK (state IN ('idle', 'in_progress'))
);

CREATE TABLE IF NOT EXISTS webhooks (
    id         SERIAL PRIMARY KEY,
    tenant_id  INTEGER NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    url        TEXT NOT NULL,
    secret     TEXT NOT NULL,
    events     TEXT[] NOT NULL DEFAULT '{}',
    is_active  BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS revoked_tokens (
    jti        TEXT PRIMARY KEY,
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_revoked_tokens_expires_at ON revoked_tokens(expires_at);

CREATE TABLE IF NOT EXISTS tenant_branding (
    tenant_id     INTEGER PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
    logo_url      TEXT NOT NULL DEFAULT '',
    primary_color TEXT NOT NULL DEFAULT '#16a34a',
    accent_color  TEXT NOT NULL DEFAULT '#15803d',
    app_name      TEXT NOT NULL DEFAULT 'AgroAid',
    footer_text   TEXT NOT NULL DEFAULT 'AgroAid - Hackathon Global South AI Safety 2026'
);
CREATE TABLE IF NOT EXISTS eventos_fitosanitarios (
    id           SERIAL PRIMARY KEY,
    tenant_id    INTEGER REFERENCES tenants(id),
    user_id      INTEGER REFERENCES users(id),
    lat          DOUBLE PRECISION NOT NULL,
    lon          DOUBLE PRECISION NOT NULL,
    tipo         TEXT NOT NULL,
    descripcion  TEXT,
    nivel_riesgo TEXT,
    radio_km     DOUBLE PRECISION DEFAULT 5,
    verificado   BOOLEAN DEFAULT FALSE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS pre_aplicaciones (
    id               SERIAL PRIMARY KEY,
    tenant_id        INTEGER REFERENCES tenants(id),
    user_id          INTEGER REFERENCES users(id),
    lat              DOUBLE PRECISION NOT NULL,
    lon              DOUBLE PRECISION NOT NULL,
    producto         TEXT NOT NULL,
    dosis_l_ha       DOUBLE PRECISION,
    cultivo          TEXT,
    distancia_agua_m DOUBLE PRECISION,
    hora_aplicacion  TIMESTAMPTZ,
    tipo_equipo      TEXT,
    resultado_global TEXT NOT NULL,
    detalle          JSONB NOT NULL,
    pdf_path         TEXT,
    entry_hash       TEXT,
    prev_hash        TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS recetas_agronomicas (
    id               SERIAL PRIMARY KEY,
    tenant_id        INTEGER REFERENCES tenants(id),
    user_id          INTEGER REFERENCES users(id),
    consulta_id      INTEGER REFERENCES consultas(id),
    numero_receta    TEXT NOT NULL UNIQUE,
    producto         TEXT NOT NULL,
    principio_activo TEXT,
    cultivo          TEXT NOT NULL,
    lote             TEXT,
    superficie_ha    DOUBLE PRECISION,
    dosis            TEXT NOT NULL,
    volumen_agua     TEXT,
    fecha_aplicacion DATE,
    observaciones    TEXT,
    nivel_riesgo     TEXT,
    estado           TEXT NOT NULL DEFAULT 'borrador',
    pdf_path         TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS lotes(
    id SERIAL PRIMARY KEY,
    tenant_id INTEGER NOT NULL REFERENCES tenants(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    nombre TEXT NOT NULL,
    cultivo TEXT,
    etapa TEXT,
    geojson JSONB NOT NULL,
    area_ha DOUBLE PRECISION NOT NULL,
    centroide_lat DOUBLE PRECISION NOT NULL,
    centroide_lon DOUBLE PRECISION NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS ndvi_diario(
    id BIGSERIAL PRIMARY KEY,
    lote_id BIGINT NOT NULL REFERENCES lotes(id) ON DELETE CASCADE,
    fecha DATE NOT NULL,
    item_ids TEXT[] NOT NULL DEFAULT '{}',
    ndvi_medio DOUBLE PRECISION,
    p10 DOUBLE PRECISION,
    p90 DOUBLE PRECISION,
    pct_valido DOUBLE PRECISION,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_ndvi_diario_lote_fecha UNIQUE (lote_id, fecha)
);
INSERT INTO tenant_branding (tenant_id)
SELECT id
FROM tenants
WHERE slug = 'default'
ON CONFLICT (tenant_id) DO NOTHING;

-- Columnas de migraciones (ADD COLUMN IF NOT EXISTS es idempotente)
ALTER TABLE consultas            ADD COLUMN IF NOT EXISTS tenant_id INTEGER REFERENCES tenants(id);
ALTER TABLE consultas            ADD COLUMN IF NOT EXISTS consulta_inicial TEXT NOT NULL DEFAULT '';
ALTER TABLE consultas            ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT now();
ALTER TABLE consultas
    ADD COLUMN IF NOT EXISTS session_state JSONB,
    ADD COLUMN IF NOT EXISTS session_status VARCHAR(20)
        NOT NULL DEFAULT 'in_progress',
    ADD COLUMN IF NOT EXISTS session_version INTEGER
        NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ
        NOT NULL DEFAULT now();
-- DROP + ADD para que el script sea idempotente (ADD CONSTRAINT no admite IF NOT EXISTS)
ALTER TABLE consultas
    DROP CONSTRAINT IF EXISTS consultas_session_status_check;
ALTER TABLE consultas
    ADD CONSTRAINT consultas_session_status_check
    CHECK (
        session_status IN (
            'in_progress',
            'completed',
            'discarded'
        )
    );
ALTER TABLE users                ADD COLUMN IF NOT EXISTS tenant_id INTEGER REFERENCES tenants(id);
ALTER TABLE users                ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'user';
ALTER TABLE users                ADD COLUMN IF NOT EXISTS whatsapp TEXT UNIQUE;
ALTER TABLE respuestas           ADD COLUMN IF NOT EXISTS tenant_id INTEGER REFERENCES tenants(id);
ALTER TABLE auditoria            ADD COLUMN IF NOT EXISTS tenant_id INTEGER REFERENCES tenants(id);
ALTER TABLE auditoria            ADD COLUMN IF NOT EXISTS entry_hash TEXT;
ALTER TABLE auditoria            ADD COLUMN IF NOT EXISTS prev_hash TEXT;
ALTER TABLE evaluaciones_finales ADD COLUMN IF NOT EXISTS tenant_id INTEGER REFERENCES tenants(id);
ALTER TABLE evaluaciones_finales ADD COLUMN IF NOT EXISTS abstuvo BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE metricas_seguridad   ADD COLUMN IF NOT EXISTS tenant_id INTEGER REFERENCES tenants(id);
ALTER TABLE api_keys             ADD COLUMN IF NOT EXISTS tenant_id INTEGER REFERENCES tenants(id);
ALTER TABLE lotes
ADD COLUMN IF NOT EXISTS ndvi_actualizado_at TIMESTAMPTZ;
ALTER TABLE tenant_branding
    ALTER COLUMN footer_text SET DEFAULT 'AgroAid - Hackathon Global South AI Safety 2026';
UPDATE tenant_branding
    SET footer_text = REPLACE(footer_text, 'AgroSafety', 'AgroAid')
    WHERE footer_text LIKE '%AgroSafety%';
-- La view va DESPUES de los ALTER TABLE para que tenant_id ya exista en metricas_seguridad
CREATE OR REPLACE VIEW historial_consultas AS
SELECT
    c.id AS consulta_id,
    c.tenant_id,
    c.consulta_inicial,
    c.created_at AS fecha_consulta,
    m.se_abstuvo,
    m.nivel_riesgo,
    m.confianza_final,
    m.evidencia_suficiente,
    m.iteraciones,
    m.duracion_seg
FROM consultas c
LEFT JOIN metricas_seguridad m
    ON m.consulta_id = c.id
   AND m.tenant_id = c.tenant_id;

CREATE INDEX IF NOT EXISTS idx_consultas_tenant_id              ON consultas(tenant_id);
CREATE INDEX IF NOT EXISTS idx_consultas_session_status
    ON consultas(tenant_id, session_status);
CREATE INDEX IF NOT EXISTS idx_respuestas_consulta_id           ON respuestas(consulta_id);
CREATE INDEX IF NOT EXISTS idx_auditoria_consulta_id            ON auditoria(consulta_id);
CREATE INDEX IF NOT EXISTS idx_evaluaciones_finales_consulta_id ON evaluaciones_finales(consulta_id);
CREATE INDEX IF NOT EXISTS idx_metricas_seguridad_consulta_id   ON metricas_seguridad(consulta_id);
CREATE INDEX IF NOT EXISTS idx_api_keys_key_hash                ON api_keys(key_hash);
CREATE INDEX IF NOT EXISTS idx_whatsapp_sessions_consulta_id    ON whatsapp_sessions(consulta_id);
CREATE INDEX IF NOT EXISTS idx_whatsapp_sessions_tenant_id      ON whatsapp_sessions(tenant_id);
CREATE INDEX IF NOT EXISTS idx_webhooks_tenant_active           ON webhooks(tenant_id, is_active);
CREATE INDEX IF NOT EXISTS idx_eventos_fitosanitarios_tenant
    ON eventos_fitosanitarios(tenant_id);
CREATE INDEX IF NOT EXISTS idx_eventos_fitosanitarios_geo
    ON eventos_fitosanitarios(lat, lon);
CREATE INDEX IF NOT EXISTS idx_pre_aplicaciones_tenant
    ON pre_aplicaciones(tenant_id);
CREATE INDEX IF NOT EXISTS idx_recetas_agronomicas_tenant
    ON recetas_agronomicas(tenant_id);
CREATE INDEX IF NOT EXISTS idx_recetas_agronomicas_consulta
    ON recetas_agronomicas(consulta_id);
CREATE INDEX IF NOT EXISTS idx_ndvi_diario_lote_fecha
ON ndvi_diario(lote_id, fecha DESC)