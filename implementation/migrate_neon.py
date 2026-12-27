"""Copy a consistent local SmartPark snapshot into a NEW Neon database."""
from getpass import getpass
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

SCHEMA = """
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE TABLE public.regions(region_id integer PRIMARY KEY, region_name text);
CREATE TABLE public.buildings(fid bigint PRIMARY KEY, region_id integer REFERENCES public.regions, name text, geom geometry);
CREATE TABLE public.parking_lots(lot_id integer PRIMARY KEY, lot_name text, access text, region_id integer REFERENCES public.regions, geom geometry);
CREATE TABLE public.parking_spaces(space_id integer PRIMARY KEY, lot_id integer REFERENCES public.parking_lots, space_type varchar(20), status text, geom geometry);
CREATE TABLE public.parking_events(event_id bigserial PRIMARY KEY, space_id integer REFERENCES public.parking_spaces, event_type text, event_time timestamptz DEFAULT now(), data_source text);
CREATE TABLE public.parking_active_geometry(space_id integer PRIMARY KEY REFERENCES public.parking_spaces, lot_id integer REFERENCES public.parking_lots, aisle_verified boolean, geom geometry);
CREATE VIEW public.parking_spaces_live AS
SELECT g.space_id,g.lot_id,s.space_type,s.status,g.aisle_verified,g.geom
FROM public.parking_active_geometry g JOIN public.parking_spaces s USING(space_id);
CREATE INDEX ON public.buildings(region_id);
CREATE INDEX ON public.parking_lots(region_id);
CREATE INDEX ON public.parking_active_geometry(lot_id);
CREATE INDEX ON public.parking_spaces(lot_id);
CREATE INDEX ON public.parking_events(space_id);
CREATE INDEX ON public.parking_lots USING gist(geom);
CREATE INDEX ON public.buildings USING gist(geom);
CREATE TABLE public.simulation_clock(id integer PRIMARY KEY, last_tick timestamptz NOT NULL);
INSERT INTO public.simulation_clock VALUES (1,'2000-01-01 UTC');
"""
TABLES = [
    ("regions", "region_id,region_name", """SELECT region_id,COALESCE(NULLIF(to_jsonb(r)->>'region_name',''),NULLIF(to_jsonb(r)->>'name',''),'Region '||region_id) FROM public.regions r"""),
    ("buildings", "fid,region_id,name,geom", """SELECT fid,region_id,COALESCE(NULLIF(to_jsonb(b)->>'name:tr',''),NULLIF(to_jsonb(b)->>'name',''),'Building '||fid),ST_AsEWKT(geom) FROM public.buildings b"""),
    ("parking_lots", "lot_id,lot_name,access,region_id,geom", "SELECT lot_id,lot_name,access,region_id,ST_AsEWKT(geom) FROM public.parking_lots"),
    ("parking_spaces", "space_id,lot_id,space_type,status,geom", "SELECT space_id,lot_id,space_type,status,ST_AsEWKT(geom) FROM public.parking_spaces"),
    ("parking_events", "event_id,space_id,event_type,event_time,data_source", "SELECT event_id,space_id,event_type,event_time,data_source FROM public.parking_events"),
    ("parking_active_geometry", "space_id,lot_id,aisle_verified,geom", "SELECT space_id,lot_id,aisle_verified,ST_AsEWKT(geom) FROM public.parking_active_geometry"),
]

def main():
    local_pw = getpass("Yerel PostgreSQL sifresi: ")
    remote_uri = getpass("Neon connection string (kopyala/yapistir): ").strip()
    cfg = conninfo_to_dict(remote_uri)
    if not cfg.get("host","").endswith(".neon.tech"):
        raise ValueError("Neon adresi bekleniyor.")
    # Use direct endpoint for the one-time migration, avoiding transaction pooler limits.
    cfg["host"] = cfg["host"].replace("-pooler.", ".")
    cfg["connect_timeout"] = 20
    cfg["sslmode"] = "require"
    with psycopg.connect(host="localhost", port=5432, dbname="smartpark_qa", user="postgres", password=local_pw, connect_timeout=10) as src:
        src.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        with psycopg.connect(**cfg, prepare_threshold=None) as dst:
            if dst.execute("SELECT to_regclass('public.parking_spaces')").fetchone()[0]:
                raise ValueError("Neon'da SmartPark tablolari zaten var. Guvenlik icin durduruldu.")
            dst.execute(SCHEMA)
            for table, cols, query in TABLES:
                rows = src.execute(query).fetchall()
                with dst.cursor().copy(sql.SQL("COPY public.{} ({}) FROM STDIN").format(sql.Identifier(table), sql.SQL(",").join(map(sql.Identifier, cols.split(","))))) as cp:
                    for row in rows:
                        cp.write_row(row)
                print(f"{table}: {len(rows)} kayit aktarildi", flush=True)
            dst.execute("""SELECT setval(pg_get_serial_sequence('public.parking_events','event_id'), COALESCE(MAX(event_id),1), MAX(event_id) IS NOT NULL) FROM public.parking_events""")
            for signature in ("public.simulate_parking_event()", "public.recommend_parking(bigint,geometry)"):
                definition = src.execute("SELECT pg_get_functiondef(%s::regprocedure)", (signature,)).fetchone()[0]
                dst.execute(definition)
            # Check consistency and exercise both functions; undo the simulated change.
            src_count = src.execute("SELECT COUNT(*) FROM public.parking_spaces_live").fetchone()[0]
            dst_count = dst.execute("SELECT COUNT(*) FROM public.parking_spaces_live").fetchone()[0]
            if src_count != dst_count or dst_count == 0:
                raise ValueError("Park yeri sayilari eslesmedi.")
            with dst.cursor() as cur:
                cur.execute("SAVEPOINT test_sim")
                cur.execute("SELECT * FROM public.simulate_parking_event()")
                if not cur.fetchone():
                    raise ValueError("Simulasyon testi sonuc donmedi.")
                cur.execute("ROLLBACK TO SAVEPOINT test_sim")
                cur.execute("RELEASE SAVEPOINT test_sim")
                cur.execute("SELECT fid FROM public.buildings WHERE geom IS NOT NULL ORDER BY fid LIMIT 1")
                fid = cur.fetchone()[0]
                cur.execute("SELECT * FROM public.recommend_parking(%s, ST_SetSRID(ST_MakePoint(32.73,39.87),4326)) LIMIT 1", (fid,))
            print(f"OK: {dst_count} goruntulenen park yeri; simulasyon ve oneri sorgulari calisti.")
    print("NEON AKTARIMI TAMAMLANDI.")

if __name__ == "__main__":
    try:
        main()
    except (psycopg.Error, ValueError) as exc:
        # Do not print credentials or connection URIs.
        detail = exc.diag.message_primary if isinstance(exc, psycopg.Error) and exc.diag.message_primary else (str(exc) if isinstance(exc, ValueError) and "connection" not in str(exc).lower() else type(exc).__name__)
        print("AKTARIM DURDU:", detail)
        raise SystemExit(1)
