"""NFR-01: explicit local privilege policy; no domain DDL."""

FENCE_SQL = """
-- NFR-01: remove both global and schema-scoped defaults.
REVOKE ALL ON ALL TABLES IN SCHEMA lockin FROM lockin_app, PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA lockin FROM lockin_app, PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA lockin FROM lockin_app, PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE lockin_migrator REVOKE ALL ON TABLES FROM lockin_app, PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE lockin_migrator IN SCHEMA lockin REVOKE ALL ON TABLES FROM lockin_app, PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE lockin_migrator REVOKE ALL ON SEQUENCES FROM lockin_app, PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE lockin_migrator IN SCHEMA lockin REVOKE ALL ON SEQUENCES FROM lockin_app, PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE lockin_migrator REVOKE ALL ON FUNCTIONS FROM lockin_app, PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE lockin_migrator IN SCHEMA lockin REVOKE ALL ON FUNCTIONS FROM lockin_app, PUBLIC;
DO $$ DECLARE r record; BEGIN
  FOR r IN SELECT c.relname, a.attname FROM pg_class c
    JOIN pg_namespace n ON n.oid=c.relnamespace
    JOIN pg_attribute a ON a.attrelid=c.oid
    WHERE n.nspname='lockin' AND c.relkind IN ('r','p','v','m','f')
      AND a.attnum>0 AND NOT a.attisdropped
  LOOP
    EXECUTE format('REVOKE ALL (%I) ON TABLE lockin.%I FROM lockin_app, PUBLIC', r.attname, r.relname);
  END LOOP;
END $$;
"""

CATALOG_READ_TABLES = ("skills", "graph_versions", "skill_edges")
