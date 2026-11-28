"""Load the supplied disease and symptom snapshot without network access."""

import json
import sqlite3
from pathlib import Path

CATALOG_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "knowledge" / "knowledge-graph.json"


def seed_catalog(connection: sqlite3.Connection) -> None:
    snapshot = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    connection.executemany(
        """
        INSERT INTO diseases (disease_id, disease_name, source_url, source_collected_at)
        VALUES (:disease_id, :disease_name, :source_url, :source_collected_at)
        ON CONFLICT (disease_id) DO NOTHING
        """,
        snapshot["diseases"],
    )
    connection.executemany(
        """
        INSERT INTO symptoms (symptom_id, symptom_name) VALUES (:symptom_id, :symptom_name)
        ON CONFLICT (symptom_id) DO NOTHING
        """,
        snapshot["symptoms"],
    )
    connection.executemany(
        """
        INSERT INTO disease_symptoms (disease_id, symptom_id) VALUES (:disease_id, :symptom_id)
        ON CONFLICT (disease_id, symptom_id) DO NOTHING
        """,
        snapshot["disease_symptoms"],
    )
