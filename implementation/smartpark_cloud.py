"""Run SmartPark WebGIS on Render, using Neon and shared on-demand simulation."""
import os
import psycopg
from psycopg.rows import dict_row
from flask import request
import smartpark_web as web

app = web.app

def cloud_db():
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row,
                           connect_timeout=15, prepare_threshold=None)

web.db = cloud_db

@app.before_request
def simulate_on_poll():
    # One shared tick every three seconds at most, regardless of visitor count.
    if request.endpoint != "state":
        return None
    with cloud_db() as conn:
        tick = conn.execute("""
            UPDATE public.simulation_clock SET last_tick=clock_timestamp()
            WHERE id=1 AND last_tick <= clock_timestamp() - interval '3 seconds'
            RETURNING id
        """).fetchone()
        if tick:
            for _ in range(5):
                conn.execute("SELECT * FROM public.simulate_parking_event()").fetchall()
    return None
