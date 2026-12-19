-- Single-call durable async admission. Invoker permissions, no dynamic SQL.
-- The caller supplies normalized, deduplicated rows with their original JSON byte sizes.
CREATE FUNCTION admit_telemetry_batch(
    p_origin text, p_job uuid, p_rows jsonb, p_max_jobs bigint,
    p_max_events bigint, p_max_bytes bigint
) RETURNS jsonb LANGUAGE plpgsql VOLATILE
SET search_path TO pg_catalog, public AS $$
DECLARE
    v_fresh jsonb;
    v_bytes bigint;
    v_count integer;
    v_jobs jsonb;
BEGIN
    WITH inserted AS (
        INSERT INTO telemetry_identities (origin, source, event_id, fingerprint, job_id)
        SELECT p_origin, r.source, r.event_id, r.fingerprint, p_job
        FROM jsonb_to_recordset(p_rows) AS r(source text, event_id uuid, fingerprint text)
        ORDER BY r.source, r.event_id
        ON CONFLICT DO NOTHING RETURNING source, event_id
    )
    SELECT coalesce(jsonb_agg(e.value - 'byte_size' ORDER BY i.source, i.event_id), '[]'::jsonb),
           coalesce(sum((e.value->>'byte_size')::bigint + 2), 0)
    INTO v_fresh, v_bytes
    FROM inserted i JOIN jsonb_array_elements(p_rows) AS e(value)
      ON i.source=e.value->>'source' AND i.event_id=(e.value->>'event_id')::uuid;

    v_count := jsonb_array_length(v_fresh);
    IF v_count = jsonb_array_length(p_rows) THEN
        v_jobs := jsonb_build_array(p_job);
    ELSE
        -- Separate statement in this volatile function sees concurrently committed identities
        -- after ON CONFLICT waited. A conflicting fingerprint aborts even newly reserved jobs.
        IF EXISTS (
            SELECT 1 FROM telemetry_identities i
            JOIN jsonb_to_recordset(p_rows) AS r(source text, event_id uuid, fingerprint text)
              ON i.source=r.source AND i.event_id=r.event_id
            WHERE i.origin=p_origin AND i.fingerprint<>r.fingerprint
        ) THEN
            RAISE EXCEPTION USING ERRCODE='P1002', MESSAGE='event identity conflict';
        END IF;
        SELECT coalesce(jsonb_agg(DISTINCT i.job_id), '[]'::jsonb)
        INTO v_jobs
        FROM telemetry_identities i
        JOIN jsonb_to_recordset(p_rows) AS r(source text, event_id uuid)
          ON i.source=r.source AND i.event_id=r.event_id
        WHERE i.origin=p_origin AND i.job_id IS NOT NULL;
    END IF;

    IF v_count > 0 THEN
        -- sum(row JSON bytes + 2) equals the original JSON array representation,
        -- including brackets and comma-space delimiters, even for a partial replay.
        INSERT INTO ingestion_jobs (id, origin, payload, event_count, byte_count)
        VALUES (p_job, p_origin, v_fresh, v_count, v_bytes);
        SET CONSTRAINTS telemetry_identities_job_id_fkey IMMEDIATE;
        UPDATE ingestion_capacity SET jobs=jobs+1, events=events+v_count, bytes=bytes+v_bytes
        WHERE singleton AND jobs+1<=p_max_jobs
            AND events+v_count<=p_max_events AND bytes+v_bytes<=p_max_bytes;
        IF NOT FOUND THEN
            RAISE EXCEPTION USING ERRCODE='P1001', MESSAGE='queue capacity exceeded';
        END IF;
    END IF;
    RETURN jsonb_build_object('queued', v_count, 'job_ids', v_jobs);
END;
$$;
