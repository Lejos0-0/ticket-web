"""
API REST para Gestor de Tickets de Hotel
FastAPI + SQLite
"""

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Optional, List
import sqlite3
from datetime import datetime
import random
import string
from difflib import SequenceMatcher

app = FastAPI(title="Hotel Tickets API", version="1.0.0")

# Configurar CORS para permitir requests desde el frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # En producción, especifica tu dominio
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DB_FILENAME = "hotel_tickets.db"
SIMILARITY_THRESHOLD = 0.70

# Modelos Pydantic
class TicketCreate(BaseModel):
    room_number: str = Field(..., min_length=1, max_length=20)
    situation: str = Field(..., min_length=1)

class TicketClose(BaseModel):
    resolution: str = Field(..., min_length=1)

class TicketResponse(BaseModel):
    id: int
    code: str
    room_number: str
    situation: str
    resolution: str
    status: str
    created_at: str
    closed_at: Optional[str] = None

class SimilarTicket(BaseModel):
    ticket: TicketResponse
    similarity: float

# Utilidades
def get_connection():
    conn = sqlite3.connect(DB_FILENAME, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def generate_ticket_code() -> str:
    now = datetime.now().strftime("%Y%m%d-%H%M%S")
    suffix = "".join(random.choices(string.digits, k=4))
    return f"T-{now}-{suffix}"

def similar(a: str, b: str) -> float:
    return SequenceMatcher(None, a.lower().strip(), b.lower().strip()).ratio()

def normalize_text(s: str) -> str:
    return " ".join(s.split()).lower()

def init_db():
    conn = get_connection()
    with conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                room_number TEXT NOT NULL,
                situation TEXT NOT NULL,
                resolution TEXT DEFAULT '',
                status TEXT DEFAULT 'abierto',
                created_at TEXT NOT NULL,
                closed_at TEXT
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_room ON tickets(room_number)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_status ON tickets(status)")
    conn.close()

# Endpoints
@app.on_event("startup")
async def startup():
    init_db()

@app.get("/")
async def root():
    return {"message": "Hotel Tickets API", "version": "1.0.0"}

@app.post("/tickets", response_model=TicketResponse)
async def create_ticket(ticket: TicketCreate):
    """Crear un nuevo ticket"""
    conn = get_connection()
    try:
        code = generate_ticket_code()
        created_at = datetime.now().isoformat(sep=" ", timespec="seconds")
        
        cursor = conn.execute(
            "INSERT INTO tickets (code, room_number, situation, resolution, status, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (code, ticket.room_number.strip(), ticket.situation.strip(), "", "abierto", created_at)
        )
        conn.commit()
        
        # Obtener el ticket creado
        row = conn.execute("SELECT * FROM tickets WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return dict(row)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()

@app.get("/tickets", response_model=List[TicketResponse])
async def get_tickets(
    status: Optional[str] = Query(None, regex="^(abierto|cerrado)$"),
    room_number: Optional[str] = None,
    limit: int = Query(50, ge=1, le=500)
):
    """Obtener lista de tickets con filtros opcionales"""
    conn = get_connection()
    try:
        query = "SELECT * FROM tickets WHERE 1=1"
        params = []
        
        if status:
            query += " AND status = ?"
            params.append(status)
        
        if room_number:
            query += " AND room_number = ?"
            params.append(room_number.strip())
        
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        
        rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()

@app.get("/tickets/{ticket_code}", response_model=TicketResponse)
async def get_ticket(ticket_code: str):
    """Obtener un ticket específico por código"""
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM tickets WHERE code = ?", (ticket_code,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Ticket no encontrado")
        return dict(row)
    finally:
        conn.close()

@app.patch("/tickets/{ticket_code}/close", response_model=TicketResponse)
async def close_ticket(ticket_code: str, data: TicketClose):
    """Cerrar un ticket con resolución"""
    conn = get_connection()
    try:
        closed_at = datetime.now().isoformat(sep=" ", timespec="seconds")
        cursor = conn.execute(
            "UPDATE tickets SET resolution = ?, status = 'cerrado', closed_at = ? WHERE code = ?",
            (data.resolution.strip(), closed_at, ticket_code)
        )
        conn.commit()
        
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Ticket no encontrado")
        
        row = conn.execute("SELECT * FROM tickets WHERE code = ?", (ticket_code,)).fetchone()
        return dict(row)
    finally:
        conn.close()

@app.get("/tickets/room/{room_number}/history", response_model=List[TicketResponse])
async def get_room_history(
    room_number: str,
    status: Optional[str] = Query(None, regex="^(abierto|cerrado)$")
):
    """Obtener historial de tickets por habitación"""
    conn = get_connection()
    try:
        if status:
            rows = conn.execute(
                "SELECT * FROM tickets WHERE room_number = ? AND status = ? ORDER BY created_at DESC",
                (room_number.strip(), status)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM tickets WHERE room_number = ? ORDER BY created_at DESC",
                (room_number.strip(),)
            ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()

@app.get("/tickets/search/similar", response_model=List[SimilarTicket])
async def search_similar(
    situation: str = Query(..., min_length=1),
    room_number: Optional[str] = None,
    threshold: float = Query(SIMILARITY_THRESHOLD, ge=0.0, le=1.0)
):
    """Buscar tickets con situaciones similares"""
    conn = get_connection()
    try:
        query = "SELECT * FROM tickets"
        params = []
        
        if room_number:
            query += " WHERE room_number = ?"
            params.append(room_number.strip())
        
        query += " ORDER BY created_at DESC"
        rows = conn.execute(query, params).fetchall()
        
        results = []
        target = normalize_text(situation)
        
        for row in rows:
            sim = similar(target, normalize_text(row["situation"]))
            if sim >= threshold:
                results.append({
                    "ticket": dict(row),
                    "similarity": round(sim, 2)
                })
        
        results.sort(key=lambda x: x["similarity"], reverse=True)
        return results
    finally:
        conn.close()

@app.get("/stats/summary")
async def get_stats():
    """Estadísticas generales del sistema"""
    conn = get_connection()
    try:
        total = conn.execute("SELECT COUNT(*) as count FROM tickets").fetchone()["count"]
        open_tickets = conn.execute("SELECT COUNT(*) as count FROM tickets WHERE status = 'abierto'").fetchone()["count"]
        closed = conn.execute("SELECT COUNT(*) as count FROM tickets WHERE status = 'cerrado'").fetchone()["count"]
        
        # Top 5 habitaciones con más tickets
        top_rooms = conn.execute("""
            SELECT room_number, COUNT(*) as count 
            FROM tickets 
            GROUP BY room_number 
            ORDER BY count DESC 
            LIMIT 5
        """).fetchall()
        
        return {
            "total_tickets": total,
            "open_tickets": open_tickets,
            "closed_tickets": closed,
            "top_rooms": [{"room": r["room_number"], "count": r["count"]} for r in top_rooms]
        }
    finally:
        conn.close()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=True)