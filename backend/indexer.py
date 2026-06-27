import os
import hashlib
import json
import ast
import re
from typing import List, Dict, Any, Tuple
import requests
import numpy as np
import faiss
from backend.db import get_indexed_files, update_file_index, remove_from_file_index

from backend.tools import get_workspace_root

def get_index_dir():
    path = os.path.join(get_workspace_root(), ".assistant_index")
    os.makedirs(path, exist_ok=True)
    return path

def get_faiss_path():
    return os.path.join(get_index_dir(), "index.faiss")

def get_chunks_path():
    return os.path.join(get_index_dir(), "chunks.json")

def get_symbols_path():
    return os.path.join(get_index_dir(), "symbols.json")

from backend.config import EMBEDDING_URL, EMBEDDING_MODEL as MODEL_NAME, EMBEDDING_DIM

def compute_md5(file_path: str) -> str:
    """Compute MD5 hash of a file."""
    hasher = hashlib.md5()
    try:
        with open(file_path, 'rb') as f:
            buf = f.read(65536)
            while len(buf) > 0:
                hasher.update(buf)
                buf = f.read(65536)
        return hasher.hexdigest()
    except Exception:
        return ""

def get_embedding(text: str) -> List[float]:
    """Get vector embedding for text from llama.cpp."""
    try:
        response = requests.post(
            EMBEDDING_URL,
            json={"input": text, "model": MODEL_NAME},
            timeout=30
        )
        if response.status_code == 200:
            return response.json()["data"][0]["embedding"]
    except Exception as e:
        print(f"Error fetching embedding: {e}")
    # Return zero vector in case of failure
    return [0.0] * EMBEDDING_DIM

class CodeIndexer:
    def __init__(self):
        self.index = None
        self.chunks: List[Dict[str, Any]] = []
        self.symbols: Dict[str, Any] = {"classes": {}, "functions": {}, "dependencies": {}}
        self.load_index()

    def load_index(self):
        """Load FAISS index, chunks mapping, and symbols graph from disk."""
        faiss_path = get_faiss_path()
        chunks_path = get_chunks_path()
        if os.path.exists(faiss_path) and os.path.exists(chunks_path):
            try:
                self.index = faiss.read_index(faiss_path)
                with open(chunks_path, 'r', encoding='utf-8') as f:
                    self.chunks = json.load(f)
            except Exception as e:
                print(f"Error loading index: {e}")
                self.index = faiss.IndexFlatIP(EMBEDDING_DIM)
                self.chunks = []
        else:
            self.index = faiss.IndexFlatIP(EMBEDDING_DIM)
            self.chunks = []

        symbols_path = get_symbols_path()
        if os.path.exists(symbols_path):
            try:
                with open(symbols_path, 'r', encoding='utf-8') as f:
                    self.symbols = json.load(f)
            except Exception:
                self.symbols = {"classes": {}, "functions": {}, "dependencies": {}}

    def save_index(self):
        """Save FAISS index, chunks, and symbols to disk."""
        try:
            faiss.write_index(self.index, get_faiss_path())
            with open(get_chunks_path(), 'w', encoding='utf-8') as f:
                json.dump(self.chunks, f, indent=2)
            with open(get_symbols_path(), 'w', encoding='utf-8') as f:
                json.dump(self.symbols, f, indent=2)
        except Exception as e:
            print(f"Error saving index: {e}")

    def chunk_file(self, file_path: str) -> List[Dict[str, Any]]:
        """Split a code file into reasonable chunks (by line boundaries)."""
        rel_path = os.path.relpath(file_path, get_workspace_root())
        chunks = []
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                lines = f.readlines()
            
            # Simple chunking: 30 lines with 10 lines overlap
            chunk_size = 30
            overlap = 10
            i = 0
            while i < len(lines):
                end = min(i + chunk_size, len(lines))
                content = "".join(lines[i:end])
                if content.strip():
                    chunks.append({
                        "path": rel_path.replace("\\", "/"),
                        "start_line": i + 1,
                        "end_line": end,
                        "content": content
                    })
                if end == len(lines):
                    break
                i += (chunk_size - overlap)
        except Exception as e:
            print(f"Error chunking file {file_path}: {e}")
        return chunks

    def parse_python_symbols(self, file_path: str) -> Tuple[Dict[str, Any], Dict[str, Any], List[str]]:
        """Extract classes, functions, and imports from a Python file using AST."""
        rel_path = os.path.relpath(file_path, get_workspace_root()).replace("\\", "/")
        classes = {}
        functions = {}
        imports = []
        
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                tree = ast.parse(f.read(), filename=file_path)
            
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    classes[node.name] = {
                        "file": rel_path,
                        "line": node.lineno,
                        "methods": [n.name for n in node.body if isinstance(n, ast.FunctionDef)]
                    }
                elif isinstance(node, ast.FunctionDef):
                    # Exclude class methods from global functions
                    # A basic heuristic: if it's nested in a class, let's skip or handle separately.
                    functions[node.name] = {
                        "file": rel_path,
                        "line": node.lineno
                    }
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        imports.append(alias.name)
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        imports.append(node.module)
        except Exception as e:
            print(f"Error parsing Python symbols in {file_path}: {e}")
            
        return classes, functions, imports

    def parse_js_ts_symbols(self, file_path: str) -> Tuple[Dict[str, Any], Dict[str, Any], List[str]]:
        """Fallback regex symbol parser for Javascript, Typescript, Svelte, HTML files."""
        rel_path = os.path.relpath(file_path, get_workspace_root()).replace("\\", "/")
        classes = {}
        functions = {}
        imports = []
        
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
                
            lines = content.splitlines()
            
            # Simple regex search
            class_pattern = re.compile(r'class\s+(\w+)')
            func_pattern = re.compile(r'(?:function\s+(\w+)|const\s+(\w+)\s*=\s*(?:\([^)]*\)|_)\s*=>)')
            import_pattern = re.compile(r'(?:import\s+.*\s+from\s+[\'"]([^\'"]+)[\'"]|require\([\'"]([^\'"]+)[\'"]\))')
            
            for idx, line in enumerate(lines, 1):
                c_match = class_pattern.search(line)
                if c_match:
                    classes[c_match.group(1)] = {"file": rel_path, "line": idx, "methods": []}
                    
                f_match = func_pattern.search(line)
                if f_match:
                    name = f_match.group(1) or f_match.group(2)
                    if name:
                        functions[name] = {"file": rel_path, "line": idx}
                        
                i_matches = import_pattern.findall(line)
                for match in i_matches:
                    imp = match[0] or match[1]
                    if imp:
                        imports.append(imp)
        except Exception as e:
            print(f"Error parsing JS/TS symbols in {file_path}: {e}")
            
        return classes, functions, imports

    def index_file(self, file_path: str):
        """Index a single file: extract chunks, calculate embeddings, insert into FAISS and symbols index."""
        rel_path = os.path.relpath(file_path, get_workspace_root()).replace("\\", "/")
        
        # 1. Parse symbols
        if file_path.endswith('.py'):
            classes, functions, imports = self.parse_python_symbols(file_path)
        elif file_path.endswith(('.js', '.ts', '.jsx', '.tsx', '.svelte')):
            classes, functions, imports = self.parse_js_ts_symbols(file_path)
        else:
            classes, functions, imports = {}, {}, []
            
        # Update symbol table
        for name, info in classes.items():
            self.symbols["classes"][name] = info
        for name, info in functions.items():
            self.symbols["functions"][name] = info
        self.symbols["dependencies"][rel_path] = imports
        
        # 2. Chunk and embed
        new_chunks = self.chunk_file(file_path)
        if not new_chunks:
            return
            
        embeddings = []
        for chunk in new_chunks:
            vec = get_embedding(chunk["content"])
            # Normalize vector for Cosine Similarity inside FlatIP index
            norm = np.linalg.norm(vec)
            if norm > 0:
                vec = [x / norm for x in vec]
            chunk["embedding"] = vec
            embeddings.append(vec)
            
        if embeddings:
            embeddings_np = np.array(embeddings).astype('float32')
            # Add to FAISS index
            self.index.add(embeddings_np)
            # Add chunks to chunks listing
            self.chunks.extend(new_chunks)

    def remove_file_from_cache(self, rel_path: str):
        """Remove file chunks from chunks mapping and FAISS index."""
        rel_path = rel_path.replace("\\", "/")
        
        # Keep indexes of chunks to delete
        indices_to_keep = [i for i, chunk in enumerate(self.chunks) if chunk["path"] != rel_path]
        indices_to_delete = [i for i, chunk in enumerate(self.chunks) if chunk["path"] == rel_path]
        
        if indices_to_delete:
            # Rebuild FAISS index from the remaining chunks using cached embeddings to avoid calling embedding LLM
            new_index = faiss.IndexFlatIP(EMBEDDING_DIM)
            remaining_embeddings = []
            
            self.chunks = [self.chunks[i] for i in indices_to_keep]
            
            if self.chunks:
                for chunk in self.chunks:
                    # Fallback in case old chunks do not have embedded vectors cached
                    if "embedding" not in chunk:
                        vec = get_embedding(chunk["content"])
                        norm = np.linalg.norm(vec)
                        if norm > 0:
                            vec = [x / norm for x in vec]
                        chunk["embedding"] = vec
                    remaining_embeddings.append(chunk["embedding"])
                
                embeddings_np = np.array(remaining_embeddings).astype('float32')
                new_index.add(embeddings_np)
                
            self.index = new_index
            
        # Clean symbols
        self.symbols["classes"] = {k: v for k, v in self.symbols["classes"].items() if v["file"] != rel_path}
        self.symbols["functions"] = {k: v for k, v in self.symbols["functions"].items() if v["file"] != rel_path}
        if rel_path in self.symbols["dependencies"]:
            del self.symbols["dependencies"][rel_path]

    def index_workspace(self) -> str:
        """Run incremental indexing on the workspace."""
        indexed_files = get_indexed_files()
        current_files = {}
        
        workspace_root = get_workspace_root()
        # Scan workspace for files
        for root, dirs, files in os.walk(workspace_root):
            # Exclude directories
            dirs[:] = [d for d in dirs if d not in ('.git', 'node_modules', '.svelte-kit', '.assistant_index', 'venv', '__pycache__')]
            
            for file in files:
                if file.endswith(('.py', '.js', '.ts', '.jsx', '.tsx', '.svelte', '.html', '.css', '.md', '.json')):
                    file_path = os.path.join(root, file)
                    rel_path = os.path.relpath(file_path, workspace_root).replace("\\", "/")
                    file_hash = compute_md5(file_path)
                    if file_hash:
                        current_files[rel_path] = (file_path, file_hash)
                        
        changes_detected = False
        
        # Detect deleted files
        for rel_path in list(indexed_files.keys()):
            if rel_path not in current_files:
                print(f"Removing deleted file from index: {rel_path}")
                self.remove_file_from_cache(rel_path)
                remove_from_file_index(rel_path)
                changes_detected = True
                
        # Detect new or modified files
        for rel_path, (file_path, file_hash) in current_files.items():
            if rel_path not in indexed_files or indexed_files[rel_path] != file_hash:
                print(f"Indexing modified/new file: {rel_path}")
                # Remove old reference first
                if rel_path in indexed_files:
                    self.remove_file_from_cache(rel_path)
                
                self.index_file(file_path)
                update_file_index(rel_path, file_hash)
                changes_detected = True
                
        if changes_detected:
            self.save_index()
            return "Workspace index updated successfully."
        return "Workspace index is already up to date."

    def search(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """Search the workspace for code chunks relevant to the query using hybrid search (semantic + symbol + keyword)."""
        if not self.chunks or self.index.ntotal == 0:
            return []
            
        # 1. Get semantic scores for all chunks from FAISS
        vec = get_embedding(query)
        norm = np.linalg.norm(vec)
        if norm > 0:
            vec = [x / norm for x in vec]
            
        query_np = np.array([vec]).astype('float32')
        ntotal = self.index.ntotal
        scores, indices = self.index.search(query_np, ntotal)
        
        # Map indices to scores
        chunk_scores = {}
        for score, idx in zip(scores[0], indices[0]):
            if idx >= 0 and idx < len(self.chunks):
                chunk_scores[idx] = float(score)

        # 2. Extract keywords from query
        cleaned_query = re.sub(r'[^a-zA-Z0-9_]', ' ', query).lower()
        query_words = [w for w in cleaned_query.split() if len(w) > 1]
        
        stop_words = {'the', 'and', 'for', 'in', 'is', 'at', 'of', 'to', 'with', 'a', 'an', 'def', 'class', 'import', 'from', 'return'}
        query_keywords = [w for w in query_words if w not in stop_words]
        
        # 3. Check for symbol matches in query
        matched_symbols = []
        # Look for functions
        for func_name, info in self.symbols.get("functions", {}).items():
            if func_name.lower() in query.lower():
                matched_symbols.append((info["file"], info["line"], "function"))
        # Look for classes
        for class_name, info in self.symbols.get("classes", {}).items():
            if class_name.lower() in query.lower():
                matched_symbols.append((info["file"], info["line"], "class"))
                # Also check methods
                for method in info.get("methods", []):
                    if method.lower() in query.lower():
                        matched_symbols.append((info["file"], info["line"], "method"))

        # 4. Score all chunks
        scored_results = []
        for idx, chunk in enumerate(self.chunks):
            base_score = chunk_scores.get(idx, 0.0)
            boost = 0.0
            
            chunk_content_lower = chunk["content"].lower()
            
            # Exact substring match boost
            if query.lower() in chunk_content_lower:
                boost += 0.4
                
            # Keyword match boost
            keyword_matches = 0
            for kw in query_keywords:
                if re.search(r'\b' + re.escape(kw) + r'\b', chunk_content_lower):
                    keyword_matches += 1
            if keyword_matches > 0:
                boost += 0.20 * keyword_matches
                
            # Symbol match boost
            for sym_file, sym_line, sym_type in matched_symbols:
                if chunk["path"].replace("\\", "/") == sym_file.replace("\\", "/"):
                    if chunk["start_line"] <= sym_line <= chunk["end_line"]:
                        boost += 0.7
                    elif abs(chunk["start_line"] - sym_line) < 15:
                        boost += 0.35
            
            final_score = base_score + boost
            chunk_copy = chunk.copy()
            chunk_copy["score"] = final_score
            scored_results.append(chunk_copy)
            
        scored_results.sort(key=lambda x: x["score"], reverse=True)
        return scored_results[:top_k]

    def get_dependency_graph(self) -> Dict[str, Any]:
        """Generate a nodes and links dictionary for UI rendering of dependency graph."""
        nodes = []
        links = []
        file_set = set()
        
        # Build node registry
        for file in self.symbols["dependencies"].keys():
            file_set.add(file)
            
        for file in file_set:
            nodes.append({"id": file, "label": os.path.basename(file)})
            
        # Resolve imports to workspace files
        for file, imports in self.symbols["dependencies"].items():
            for imp in imports:
                # Basic matching: check if imported module name fits any workspace file path
                for other_file in file_set:
                    other_base = os.path.splitext(os.path.basename(other_file))[0]
                    if other_base == imp or imp.endswith(other_base):
                        links.append({
                            "source": file,
                            "target": other_file
                        })
                        break
                        
        return {"nodes": nodes, "links": links}
