ALTER TABLE incident_analyses DROP CONSTRAINT incident_analyses_provider_check;
ALTER TABLE incident_analyses ADD CONSTRAINT incident_analyses_provider_check
    CHECK (provider IN ('mock','openai','gemini'));
ALTER TABLE incident_analyses ADD CONSTRAINT incident_analyses_gemini_origin_check
    CHECK (provider <> 'gemini' OR origin = 'simulated');
