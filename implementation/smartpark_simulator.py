import psycopg
import time
from getpass import getpass

password = getpass("PostgreSQL sifresi: ")

with psycopg.connect(
    host="localhost",
    port=5432,
    dbname="smartpark_qa",
    user="postgres",
    password=password,
    autocommit=True
) as conn:

    print("SmartPark QA Simulation Started")

    try:
        with conn.cursor() as cur:
            while True:
                for _ in range(5):
                    cur.execute(
                        "SELECT * FROM public.simulate_parking_event()"
                    )
                    result = cur.fetchone()

                    if result:
                        print(
                            f"Park ID: {result[0]} | "
                            f"{result[1]} | {result[2]}"
                        )

                time.sleep(3)

    except KeyboardInterrupt:
        print("Simulation Stopped")