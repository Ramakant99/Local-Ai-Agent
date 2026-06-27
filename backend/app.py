import warnings
warnings.filterwarnings("ignore", category=UserWarning, message=".*flaml.automl.*")

import os
import json
import uuid
import asyncio
from datetime import datetime
from typing import Dict, Any, List, Optional
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Query, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.db import (
    init_db,
    create_session,
    list_sessions,
    delete_session,
    get_session_messages
)
from backend.tools import read_file, write_file, get_workspace_root, set_workspace_root, execute_command, get_staged_edits, accept_staged_edits, reject_staged_edits
from backend.indexer import CodeIndexer
from backend.orchestrator import OrchestrationEngine
from backend.config import LLM_MODEL, LLM_API_BASE, EMBEDDING_MODEL

app = FastAPI(title="Local AI Coding Assistant API")

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize DB on startup
@app.on_event("startup")
def startup_event():
    init_db()

# Websocket manager
class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}

    async def connect(self, session_id: str, websocket: WebSocket):
        await websocket.accept()
        self.active_connections[session_id] = websocket

    def disconnect(self, session_id: str):
        if session_id in self.active_connections:
            del self.active_connections[session_id]

    async def send_personal_message(self, message: dict, session_id: str):
        if session_id in self.active_connections:
            websocket = self.active_connections[session_id]
            try:
                await websocket.send_text(json.dumps(message))
            except Exception:
                # Connection might be closed, discard
                self.disconnect(session_id)

manager = ConnectionManager()

# Data models
class SessionCreate(BaseModel):
    name: str

class FileWriteRequest(BaseModel):
    path: str
    content: str

class ImageUploadRequest(BaseModel):
    filename: str
    base64_content: str

class TerminalRunRequest(BaseModel):
    command: str

class ProjectRootRequest(BaseModel):
    path: str

class AcceptRejectRequest(BaseModel):
    path: Optional[str] = None

# REST API Endpoints
@app.get("/api/config")
def get_config():
    return {
        "llm_model": LLM_MODEL,
        "llm_api_base": LLM_API_BASE,
        "embedding_model": EMBEDDING_MODEL
    }

@app.get("/api/sessions")
def get_sessions():
    return list_sessions()

@app.post("/api/sessions")
def create_new_session(data: SessionCreate):
    session_id = str(uuid.uuid4())
    create_session(session_id, data.name)
    return {"id": session_id, "name": data.name}

@app.post("/api/files/upload_image")
def upload_image(req: ImageUploadRequest):
    import base64
    try:
        abs_path = os.path.join(get_workspace_root(), req.filename)
        header, encoded = req.base64_content.split(",", 1) if "," in req.base64_content else ("", req.base64_content)
        data = base64.b64decode(encoded)
        with open(abs_path, "wb") as f:
            f.write(data)
        return {"status": "success", "path": req.filename}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/api/terminal/run")
def terminal_run(req: TerminalRunRequest):
    output = execute_command(req.command)
    return {"output": output}


@app.get("/api/project_root")
def get_project_root_api():
    return {"path": get_workspace_root()}

@app.post("/api/project_root")
def set_project_root_api(req: ProjectRootRequest, background_tasks: BackgroundTasks):
    normalized = os.path.abspath(req.path)
    if not os.path.exists(normalized):
        raise HTTPException(status_code=400, detail=f"Directory '{req.path}' does not exist.")
    if not os.path.isdir(normalized):
        raise HTTPException(status_code=400, detail=f"'{req.path}' is not a directory.")
    
    set_workspace_root(normalized)
    init_db()
    # Trigger background re-indexing
    background_tasks.add_task(CodeIndexer().index_workspace)
    return {"status": "success", "path": get_workspace_root()}

@app.delete("/api/sessions/{session_id}")
def delete_existing_session(session_id: str):
    delete_session(session_id)
    return {"status": "success"}

@app.post("/api/sessions/{session_id}/cancel")
def cancel_session_task(session_id: str):
    from backend.orchestrator import session_cancellations
    session_cancellations[session_id] = True
    return {"status": "success"}

@app.get("/api/sessions/{session_id}/messages")
def get_messages(session_id: str):
    return get_session_messages(session_id)

@app.get("/api/files/tree")
def file_tree():
    """Generates a recursive folder tree structure of the workspace."""
    def build_tree(path: str) -> List[Dict[str, Any]]:
        tree = []
        try:
            for item in os.listdir(path):
                # Ignore system / cache directories
                if item in ('.git', 'node_modules', '.svelte-kit', '.assistant_index', 'venv', '__pycache__', 'workspace_assistant.db'):
                    continue
                item_path = os.path.join(path, item)
                is_dir = os.path.isdir(item_path)
                rel_path = os.path.relpath(item_path, get_workspace_root()).replace("\\", "/")
                
                node = {
                    "name": item,
                    "path": rel_path,
                    "type": "directory" if is_dir else "file"
                }
                
                if is_dir:
                    node["children"] = build_tree(item_path)
                
                tree.append(node)
        except Exception:
            pass
        # Sort folders first, then files alphabetically
        tree.sort(key=lambda x: (x["type"] != "directory", x["name"].lower()))
        return tree

    return build_tree(get_workspace_root())

@app.get("/api/files/read")
def read_workspace_file(path: str, start_line: Optional[int] = None, end_line: Optional[int] = None):
    res = read_file(path, start_line, end_line)
    if res.startswith("Error:"):
        raise HTTPException(status_code=400, detail=res)
    return {"content": res}

@app.post("/api/files/write")
def write_workspace_file(req: FileWriteRequest, background_tasks: BackgroundTasks):
    res = write_file(req.path, req.content)
    if res.startswith("Error:"):
        raise HTTPException(status_code=400, detail=res)
    # User manually edited and saved - accept the changes directly
    accept_staged_edits(req.path)
    background_tasks.add_task(CodeIndexer().index_workspace)
    return {"status": "success", "message": res}

@app.get("/api/staged_edits")
def get_staged_edits_api():
    return get_staged_edits()

@app.post("/api/staged_edits/accept")
def accept_staged_edits_api(req: AcceptRejectRequest, background_tasks: BackgroundTasks):
    accept_staged_edits(req.path)
    background_tasks.add_task(CodeIndexer().index_workspace)
    return {"status": "success"}

@app.post("/api/staged_edits/reject")
def reject_staged_edits_api(req: AcceptRejectRequest, background_tasks: BackgroundTasks):
    reject_staged_edits(req.path)
    background_tasks.add_task(CodeIndexer().index_workspace)
    return {"status": "success"}

@app.get("/api/indexer/status")
def indexer_status():
    indexer = CodeIndexer()
    res = indexer.index_workspace()
    return {
        "status": "success",
        "message": res,
        "indexed_chunks_count": len(indexer.chunks),
        "symbols_count": len(indexer.symbols.get("classes", {})) + len(indexer.symbols.get("functions", {}))
    }

@app.get("/api/indexer/search")
def indexer_search(query: str = Query(..., min_length=1), top_k: int = 5):
    indexer = CodeIndexer()
    results = indexer.search(query, top_k=top_k)
    return results

@app.get("/api/indexer/graph")
def indexer_graph():
    indexer = CodeIndexer()
    # Ensure symbols are loaded
    indexer.index_workspace()
    return indexer.get_dependency_graph()

# WebSocket for streaming agent conversations
@app.websocket("/api/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    await manager.connect(session_id, websocket)
    
    try:
        while True:
            # Wait for message from client (frontend)
            data_text = await websocket.receive_text()
            data = json.loads(data_text)
            
            # Message expects: { "action": "start_task", "prompt": "build UI..." }
            action = data.get("action")
            prompt = data.get("prompt")
            
            if action == "start_task" and prompt:
                # Custom callback function to bridge orchestrator events to websocket
                def broadcast_cb(event_type: str, payload: Any):
                    asyncio.create_task(manager.send_personal_message({
                        "event": event_type,
                        "data": payload
                    }, session_id))

                # Instantiate orchestration engine
                engine = OrchestrationEngine(session_id=session_id, broadcast_callback=broadcast_cb)
                
                # Start task in background executor to prevent blocking fastapi main loop
                asyncio.create_task(engine.start_task(prompt))

    except WebSocketDisconnect:
        manager.disconnect(session_id)
    except Exception as e:
        print(f"WS error: {e}")
        manager.disconnect(session_id)

class SafeStaticFiles(StaticFiles):
    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1000})
            return
        await super().__call__(scope, receive, send)

# Fallback to serve Web UI static builds
# Check if static directory exists (where we build frontend production static bundles)
# Serve static files from original app installation directory, not dynamic project workspace
app_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
frontend_dist = os.path.join(app_root, "frontend", "dist")
if os.path.exists(frontend_dist):
    app.mount("/", SafeStaticFiles(directory=frontend_dist, html=True), name="static")
else:
    @app.get("/")
    def root_fallback():
        return {"message": "Local Coding Assistant Backend is running! Build the frontend/ folder to serve it here."}

