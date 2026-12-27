-- SmartPark QA: imagery-guided approximate layout corrections (10 lots).
-- Coordinates: EPSG:32636. Rectangles: 2.5 x 5 m; aisle check: 6 m.
-- Stop simulator and close QGIS before running. Run the entire script once.
-- Original parking records, events, and cached geometry are preserved.
BEGIN;
SET LOCAL jit = off;
SET LOCAL statement_timeout = '120s';

CREATE TABLE IF NOT EXISTS public.parking_geometry_overrides (
    space_id integer PRIMARY KEY REFERENCES public.parking_spaces(space_id),
    lot_id integer NOT NULL REFERENCES public.parking_lots(lot_id),
    aisle_verified boolean NOT NULL,
    geom geometry(Polygon,4326) NOT NULL,
    layout_source text NOT NULL DEFAULT 'imagery_guided_simulation'
);

DELETE FROM public.parking_geometry_overrides
WHERE lot_id IN (2, 6, 8, 10, 12, 15, 16, 22, 32, 38);

WITH row_specs(lot_id, row_no, x1, y1, x2, y2, side) AS (
VALUES
    (2, 1, 477197.127, 4413534.408, 477193.797, 4413578.761, -1),
    (2, 2, 477194.383, 4413582.729, 477211.565, 4413612.575, -1),
    (2, 3, 477212.977, 4413615.481, 477227.019, 4413629.511, -1),
    (2, 4, 477234.818, 4413535.711, 477232.396, 4413608.071, 1),
    (2, 5, 477230.987, 4413612.182, 477238.776, 4413632.677, 1),
    (2, 6, 477212.734, 4413542.310, 477216.603, 4413596.172, 1),
    (2, 7, 477214.728, 4413542.167, 477218.598, 4413596.028, -1),
    (6, 1, 477502.346, 4413085.288, 477507.775, 4413043.105, 1),
    (6, 2, 477508.484, 4413040.082, 477512.687, 4413016.944, 1),
    (6, 3, 477563.158, 4413081.450, 477562.766, 4413068.456, -1),
    (6, 4, 477561.276, 4413065.499, 477541.497, 4413030.080, -1),
    (6, 5, 477540.107, 4413027.121, 477530.598, 4413010.400, -1),
    (6, 6, 477523.524, 4413024.621, 477525.185, 4413079.595, 1),
    (6, 7, 477527.522, 4413024.500, 477529.183, 4413079.475, -1),
    (6, 8, 477505.390, 4413086.696, 477559.366, 4413085.066, -1),
    (8, 1, 477528.729, 4412906.325, 477528.524, 4412890.325, 1),
    (8, 2, 477528.623, 4412888.325, 477520.716, 4412866.327, 1),
    (8, 3, 477520.116, 4412864.327, 477513.912, 4412852.829, 1),
    (8, 4, 477564.129, 4412906.313, 477565.161, 4412850.313, -1),
    (8, 5, 477544.921, 4412880.319, 477544.929, 4412905.319, 1),
    (8, 6, 477547.921, 4412880.318, 477547.929, 4412905.318, -1),
    (10, 1, 477195.445, 4413303.439, 477228.361, 4413301.075, -1),
    (10, 2, 477194.034, 4413283.790, 477226.949, 4413281.425, 1),
    (12, 1, 477168.830, 4412961.060, 477167.366, 4413022.044, -1),
    (15, 1, 477487.501, 4412871.467, 477440.249, 4412917.546, -1),
    (15, 2, 477504.955, 4412889.366, 477457.703, 4412935.445, 1),
    (16, 1, 477453.880, 4412939.440, 477419.823, 4412971.101, -1),
    (22, 1, 477207.363, 4412679.275, 477207.122, 4412730.276, -1),
    (22, 2, 477241.603, 4412675.638, 477241.105, 4412722.635, 1),
    (22, 3, 477212.977, 4412668.534, 477235.976, 4412668.778, 1),
    (22, 4, 477213.290, 4412733.341, 477235.288, 4412733.574, -1),
    (32, 1, 477254.082, 4412702.307, 477254.154, 4412725.307, -1),
    (38, 1, 477309.815, 4412795.795, 477278.932, 4412828.525, -1),
    (38, 2, 477323.211, 4412801.561, 477288.897, 4412837.927, 1)
),
axes AS MATERIALIZED (
    SELECT r.*,
           sqrt(power(x2-x1,2)+power(y2-y1,2))::double precision AS len,
           atan2((y2-y1)::double precision,(x2-x1)::double precision) AS angle
    FROM row_specs r
),
lots AS MATERIALIZED (
    SELECT lot_id,
           ST_CollectionExtract(ST_MakeValid(ST_Transform(geom,32636)),3) AS geom
    FROM public.parking_lots
    WHERE lot_id IN (2, 6, 8, 10, 12, 15, 16, 22, 32, 38)
),
positions AS (
    SELECT a.*,
           i,
           (len-floor(len/2.5)*2.5)/2 + i*2.5 AS along_m
    FROM axes a
    CROSS JOIN LATERAL generate_series(0,floor(len/2.5)::integer-1) AS g(i)
),
rectangles AS MATERIALIZED (
    SELECT p.lot_id,p.row_no,p.i,
           ST_Translate(ST_Rotate(
               ST_MakeEnvelope(0,LEAST(0,5*side),2.5,GREATEST(0,5*side),32636),
               angle), x1+cos(angle)*along_m, y1+sin(angle)*along_m) AS rect,
           ST_Translate(ST_Rotate(
               ST_MakeEnvelope(0,LEAST(5*side,11*side),2.5,GREATEST(5*side,11*side),32636),
               angle), x1+cos(angle)*along_m, y1+sin(angle)*along_m) AS aisle
    FROM positions p
),
inside_lot AS MATERIALIZED (
    SELECT r.*
    FROM rectangles r
    JOIN lots l USING (lot_id)
    WHERE ST_Covers(l.geom,r.rect)
),
nonoverlapping AS MATERIALIZED (
    SELECT a.*
    FROM inside_lot a
    WHERE NOT EXISTS (
        SELECT 1 FROM inside_lot b
        WHERE b.lot_id=a.lot_id
          AND (b.row_no,b.i)<(a.row_no,a.i)
          AND b.rect && a.rect
          AND ST_Area(ST_Intersection(b.rect,a.rect))>0.02
    )
),
numbered AS (
    SELECT *,
           ROW_NUMBER() OVER (PARTITION BY lot_id ORDER BY i,row_no) AS rn
    FROM nonoverlapping
),
spaces AS (
    SELECT space_id,lot_id,
           ROW_NUMBER() OVER (PARTITION BY lot_id ORDER BY space_id) AS rn
    FROM public.parking_spaces
    WHERE lot_id IN (2, 6, 8, 10, 12, 15, 16, 22, 32, 38)
),
matched AS MATERIALIZED (
    SELECT s.space_id,n.lot_id,n.rect,n.aisle
    FROM numbered n
    JOIN spaces s ON s.lot_id=n.lot_id AND s.rn=n.rn
)
INSERT INTO public.parking_geometry_overrides
    (space_id,lot_id,aisle_verified,geom)
SELECT a.space_id,a.lot_id,
       ST_Covers(l.geom,a.aisle) AND NOT EXISTS (
           SELECT 1 FROM matched b
           WHERE b.lot_id=a.lot_id
             AND b.space_id<>a.space_id
             AND b.rect && a.aisle
             AND ST_Area(ST_Intersection(b.rect,a.aisle))>0.02
       ),
       ST_Transform(a.rect,4326)::geometry(Polygon,4326)
FROM matched a
JOIN lots l USING (lot_id);

-- Fail the transaction rather than blanking a parking lot.
DO $$
BEGIN
    IF (SELECT COUNT(DISTINCT lot_id)
        FROM public.parking_geometry_overrides
        WHERE lot_id IN (2, 6, 8, 10, 12, 15, 16, 22, 32, 38)) <> 10 THEN
        RAISE EXCEPTION 'Not all 10 lots received new geometries. Roll back.';
    END IF;
END; $$;

CREATE INDEX IF NOT EXISTS idx_parking_overrides_geom
    ON public.parking_geometry_overrides USING GIST (geom);

-- Other lots keep the original cached geometry, including previous corrections 18 and 19.
CREATE OR REPLACE VIEW public.parking_active_geometry AS
SELECT space_id,lot_id,aisle_verified,geom
FROM public.parking_geometry_cache
WHERE lot_id NOT IN (2, 6, 8, 10, 12, 15, 16, 22, 32, 38)
UNION ALL
SELECT space_id,lot_id,aisle_verified,geom
FROM public.parking_geometry_overrides
WHERE lot_id IN (2, 6, 8, 10, 12, 15, 16, 22, 32, 38);

-- Same view name and column order, so QGIS styling and existing recommendation function remain.
CREATE OR REPLACE VIEW public.parking_spaces_live AS
SELECT g.space_id,g.lot_id,s.space_type,s.status,g.aisle_verified,g.geom
FROM public.parking_active_geometry g
JOIN public.parking_spaces s ON g.space_id=s.space_id;

-- Simulate only displayed, currently mapped parking spaces.
CREATE OR REPLACE FUNCTION public.simulate_parking_event()
RETURNS TABLE (
    changed_space_id integer,
    event_type text,
    new_status text,
    event_time timestamptz
)
LANGUAGE plpgsql AS $$
DECLARE
    v_space integer;
    v_old text;
    v_new text;
    v_event text;
    v_time timestamptz;
BEGIN
    SELECT s.space_id,s.status INTO v_space,v_old
    FROM public.parking_spaces s
    JOIN public.parking_active_geometry g ON g.space_id=s.space_id
    WHERE s.status IN ('Available','Occupied')
    ORDER BY RANDOM()
    LIMIT 1
    FOR UPDATE OF s SKIP LOCKED;
    IF NOT FOUND THEN RETURN; END IF;
    IF v_old='Available' THEN
        v_new:='Occupied'; v_event:='ENTRY';
    ELSE
        v_new:='Available'; v_event:='EXIT';
    END IF;
    UPDATE public.parking_spaces s SET status=v_new WHERE s.space_id=v_space;
    INSERT INTO public.parking_events (space_id,event_type,data_source)
    VALUES (v_space,v_event,'simulation')
    RETURNING parking_events.event_time INTO v_time;
    RETURN QUERY SELECT v_space,v_event,v_new,v_time;
END; $$;

COMMIT;

-- New capacities and internal 6 m aisle checks; not field-verified capacity.
SELECT lot_id,
       COUNT(*) AS new_layout_spaces,
       COUNT(*) FILTER (WHERE aisle_verified) AS geometry_aisle_ok,
       COUNT(*) FILTER (WHERE status='Available') AS available_spaces
FROM public.parking_spaces_live
WHERE lot_id IN (2, 6, 8, 10, 12, 15, 16, 22, 32, 38)
GROUP BY lot_id ORDER BY lot_id;
