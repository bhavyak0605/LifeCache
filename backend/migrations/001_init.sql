-- LifeCache Supabase PostgreSQL + pgvector Migration
-- Run this in the Supabase SQL Editor before enabling USE_SUPABASE=true.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. Memories Table
CREATE TABLE IF NOT EXISTS public.memories (
    id VARCHAR(36) PRIMARY KEY DEFAULT gen_random_uuid()::text,
    user_id VARCHAR(128) NOT NULL,
    source_type VARCHAR(32) NOT NULL CHECK (
        source_type IN ('photo', 'screenshot', 'document', 'note', 'audio')
    ),
    file_name VARCHAR(255) NOT NULL,
    file_path VARCHAR(512) NOT NULL,
    mime_type VARCHAR(128) NOT NULL DEFAULT 'application/octet-stream',
    file_size_bytes INTEGER NOT NULL DEFAULT 0 CHECK (file_size_bytes >= 0),
    content TEXT,
    extracted_text TEXT,
    image_description TEXT,
    captured_at TIMESTAMPTZ,
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    text_embedding VECTOR(384),
    image_embedding VECTOR(512),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    processing_status VARCHAR(32) NOT NULL DEFAULT 'pending' CHECK (
        processing_status IN ('pending', 'processing', 'completed', 'failed')
    ),
    processing_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_memories_user_id ON public.memories (user_id);
CREATE INDEX IF NOT EXISTS ix_memories_source_type ON public.memories (source_type);
CREATE INDEX IF NOT EXISTS ix_memories_captured_at ON public.memories (captured_at);
CREATE INDEX IF NOT EXISTS ix_memories_user_captured ON public.memories (user_id, captured_at);
CREATE INDEX IF NOT EXISTS ix_memories_processing_status ON public.memories (processing_status);
CREATE INDEX IF NOT EXISTS ix_memories_metadata_gin ON public.memories USING GIN (metadata);

-- Vector similarity indexes (HNSW for fast cosine similarity search)
CREATE INDEX IF NOT EXISTS ix_memories_text_embedding_hnsw
    ON public.memories USING hnsw (text_embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_memories_image_embedding_hnsw
    ON public.memories USING hnsw (image_embedding vector_cosine_ops);

-- 2. Reconstructed Events Table
CREATE TABLE IF NOT EXISTS public.events (
    id VARCHAR(36) PRIMARY KEY DEFAULT gen_random_uuid()::text,
    user_id VARCHAR(128) NOT NULL,
    title VARCHAR(255) NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    start_time TIMESTAMPTZ,
    end_time TIMESTAMPTZ,
    location VARCHAR(255),
    confidence DOUBLE PRECISION NOT NULL DEFAULT 0.0 CHECK (confidence >= 0.0 AND confidence <= 1.0),
    confidence_label VARCHAR(32) NOT NULL DEFAULT 'low',
    evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_user_edited BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_events_user_id ON public.events (user_id);
CREATE INDEX IF NOT EXISTS ix_events_user_start ON public.events (user_id, start_time);

-- 3. Event-Memory Junction Table
CREATE TABLE IF NOT EXISTS public.event_memories (
    event_id VARCHAR(36) NOT NULL REFERENCES public.events(id) ON DELETE CASCADE,
    memory_id VARCHAR(36) NOT NULL REFERENCES public.memories(id) ON DELETE CASCADE,
    relevance_score DOUBLE PRECISION NOT NULL DEFAULT 1.0 CHECK (relevance_score >= 0.0 AND relevance_score <= 1.0),
    PRIMARY KEY (event_id, memory_id)
);

CREATE INDEX IF NOT EXISTS ix_event_memories_memory_id ON public.event_memories (memory_id);

-- 4. Row Level Security (RLS)
ALTER TABLE public.memories ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.event_memories ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS memories_owner_policy ON public.memories;
CREATE POLICY memories_owner_policy ON public.memories
    FOR ALL
    USING (auth.uid()::text = user_id)
    WITH CHECK (auth.uid()::text = user_id);

DROP POLICY IF EXISTS events_owner_policy ON public.events;
CREATE POLICY events_owner_policy ON public.events
    FOR ALL
    USING (auth.uid()::text = user_id)
    WITH CHECK (auth.uid()::text = user_id);

DROP POLICY IF EXISTS event_memories_owner_policy ON public.event_memories;
CREATE POLICY event_memories_owner_policy ON public.event_memories
    FOR ALL
    USING (
        EXISTS (
            SELECT 1 FROM public.events e
            WHERE e.id = event_memories.event_id AND e.user_id = auth.uid()::text
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM public.events e
            WHERE e.id = event_memories.event_id AND e.user_id = auth.uid()::text
        )
    );

-- 5. Private Supabase Storage Bucket Setup
INSERT INTO storage.buckets (id, name, public)
VALUES ('lifecache-media', 'lifecache-media', FALSE)
ON CONFLICT (id) DO NOTHING;

DROP POLICY IF EXISTS lifecache_storage_owner_policy ON storage.objects;
CREATE POLICY lifecache_storage_owner_policy ON storage.objects
    FOR ALL
    USING (
        bucket_id = 'lifecache-media'
        AND (storage.foldername(name))[1] = auth.uid()::text
    )
    WITH CHECK (
        bucket_id = 'lifecache-media'
        AND (storage.foldername(name))[1] = auth.uid()::text
    );
